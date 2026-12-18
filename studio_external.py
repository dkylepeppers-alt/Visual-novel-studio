"""Review private project files as data. Only Studio's own templates supply instructions."""
from contextlib import closing
from io import BytesIO
import json
import hashlib
import os
from pathlib import Path
import re
import time
from uuid import UUID

from fastapi import HTTPException
from PIL import Image

from studio_disk import build, dump, file_digest, sha, sniff, MEDIA_LIMIT, SAFE, MANAGED, regular
import studio_skill

TEXT_LIMIT = 256 * 1024
SKILL = Path(".agents/skills/visual-novel-illustrator")
STALE = "File or revision changed. Review again."


def safe(root, path):
    for item in (path, *path.parents):
        if item.is_symlink():
            return False
        if item == root:
            return not path.exists() or path.is_file()
    return False


def bundle(store, key, update=False):
    """Install trusted files only. Never interpret or follow project-supplied instructions."""
    with store.lock(key), closing(store.connect()) as db, db:
        if unsafe_paths(store.folder(key)):
            raise HTTPException(409, "Remove links and special files before updating.")
        store.read(key)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS skill_updates(project TEXT, previous TEXT, version TEXT, updated REAL)")
        last = db.execute("SELECT version FROM skill_updates WHERE project=? ORDER BY rowid DESC LIMIT 1",
                          (str(key),)).fetchone()
        version = studio_skill.build()["version"]
        root = store.folder(key)
        if last and not update:
            return dict(previous=None, version=last[0], directory=str(root))
        db.execute("CREATE TABLE IF NOT EXISTS template_files(project TEXT, path TEXT, digest TEXT, PRIMARY KEY(project,path))")
        templates = dict(db.execute("SELECT path,digest FROM template_files WHERE project=?", (str(key),)))
        source = studio_skill.ROOT
        files = {SKILL / p.relative_to(source / SKILL): p for p in (source / SKILL).rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and not p.is_symlink() and p.suffix != ".pyc"}
        for name in ("AGENTS.md", "START-HERE-AI.md"):
            files[Path(name)] = source / "templates" / name
        for name, src in files.items():
            dest = root / name
            if not safe(root, dest):
                raise HTTPException(409, "Unsafe bundle path. Remove links before updating.")
            digest = file_digest(dest)
            if (not last or len(name.parts) == 1) and digest not in (None, sha(src.read_bytes()), templates.get(str(name))):
                raise HTTPException(409, f"Preserve or relocate the existing {name} before installing.")
        for name, src in files.items():
            content = src.read_bytes()
            store.write(root / name, content)
            if len(name.parts) == 1:
                db.execute("INSERT OR REPLACE INTO template_files VALUES (?,?,?)", (str(key), str(name), sha(content)))
        previous = last[0] if last else None
        db.execute("INSERT INTO skill_updates VALUES (?,?,?,?)", (str(key), previous, version, time.time()))
        return dict(previous=previous, version=version, directory=str(root))


def strict_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def fields(original, edited, kind):
    """Extract editable leaves only. Reject changes to any other metadata."""
    if not isinstance(edited, dict):
        raise ValueError("Expected a JSON object")
    allowed = {"notes"}
    if kind == "reference":
        allowed.add("prompt")
    else:
        allowed.add("plan" if (original.get("plan") or {}).get("brief") else "brief")
    before, after = {}, {}

    def compare(a, b, keys, prefix=""):
        if not isinstance(b, dict):
            raise ValueError("Expected an object for " + prefix)
        for k in sorted(a.keys() | b.keys()):
            if k in a and k in b and dump(a[k]) == dump(b[k]):
                continue
            if k not in keys or k not in b:
                raise ValueError("Read-only or removed field: " + prefix + k)
            old, new = a.get(k), b[k]
            if k == "plan":
                compare(old, new, {"brief"}, "plan.")
            elif k == "brief":
                compare(old or {}, new, {"instant", "framing", "camera", "lighting", "focal", "positions"}, "brief.")
            elif k == "prompt" and isinstance(new, dict):
                compare(old if isinstance(old, dict) else {}, new, {"text"}, "prompt.")
            else:
                if not isinstance(new, str):
                    raise ValueError("Expected text for " + k)
                name = "prompt" if prefix == "prompt." else prefix + k
                before[name] = old.get("text", "") if isinstance(old, dict) else old or ""
                after[name] = new
    compare(original, edited, allowed)
    return before, after


def payload(root, path, limit):
    target = root / path
    if not safe(root, target):
        raise ValueError("Links and special files are not accepted")
    with regular(target) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"File exceeds {limit} bytes")
    return raw


def review_ticket(revision, row):
    return sha(dump([revision, row["path"], row["found"], row["baseline"]]))


def describe(root, row, files, data, revision, db, key):
    path = row["path"]
    parts = path.split("/")
    result = dict(path=path, digest=row["found"], change=row["change"], studio=row["baseline"], file=row["found"])
    if row["found"] == "unsafe":
        return dict(result, reason="Expected a regular file", change="unsafe")
    expected = files.get(path)
    take = (len(parts) == 4 and parts[0] == "scenes" and parts[2] == "takes"
            and SAFE.fullmatch(parts[3]) and Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
    if expected is None and not take:
        return dict(result, reason="Read-only or unrecognized file")
    result["ticket"] = review_ticket(revision, row)
    if row["found"] is None:
        return dict(result, reason="File deleted. Keep Studio to restore it.")
    try:
        if take:
            frame = next((f for f in data["frames"] if f["id"] == parts[1]), None)
            if not frame:
                raise ValueError("Unknown frame")
            raw = payload(root, path, MEDIA_LIMIT)
            if not sniff(raw):
                raise ValueError("Expected a PNG, JPEG or WebP image")
            with Image.open(BytesIO(raw)) as image:
                if image.width * image.height > 40000000:
                    raise ValueError("Image exceeds 40 megapixels")
                image.verify()
            with Image.open(BytesIO(raw)) as image:
                image.load()
            if any(t["image"].get("sha256") == sha(raw) for t in frame.get("takes") or []):
                raise ValueError("Already registered")
            kind, before, after = "take", [t.get("version") for t in frame.get("takes") or []], sha(raw)
        elif len(parts) == 3 and parts[0] == "scenes" and parts[2] == "prompt.md":
            raw = payload(root, path, TEXT_LIMIT)
            kind, before, after = "prompt", {"prompt": expected.decode()}, {"prompt": raw.decode()}
        elif (len(parts) == 3 and parts[0] == "scenes" and parts[2] == "scene.json") or (
                len(parts) == 2 and parts[0] == "references"):
            raw = payload(root, path, TEXT_LIMIT)
            kind = "reference" if parts[0] == "references" else "scene"
            base = db.execute("SELECT content FROM projection_text WHERE project=? AND path=? AND digest=?",
                              (str(key), path, row["baseline"])).fetchone()
            current = json.loads(expected)
            source = json.loads(base[0]) if base else current
            before, after = fields(source, json.loads(raw.decode(), object_pairs_hook=strict_object), kind)
            for name in after:
                if name.startswith("brief."):
                    brief = (current.get("plan") or {}).get("brief") or current.get("brief") or {}
                    before[name] = brief.get(name.split(".")[1], "")
                else:
                    value = current.get(name, "")
                    before[name] = value.get("text", "") if isinstance(value, dict) else value
            if not after:
                raise ValueError("No editable differences")
        else:
            return dict(result, reason="Read-only projection")
        dump(after).decode()
        if sha(raw) != row["found"]:
            raise ValueError(STALE)
        return dict(result, kind=kind, target=parts[1][:-5] if kind == "reference" else parts[1],
                    studio=before, file=after)
    except (ValueError, OSError, TypeError, RecursionError, Image.DecompressionBombError, SyntaxError) as exc:
        return dict(result, reason="Invalid file: " + str(exc)[:150])


def protected(db, key, root, full):
    """Reuse checks only for the same open file identity and unchanged metadata."""
    def inspect(name, initial=False):
        try:
            with regular(root / name) as stream:
                info = os.fstat(stream.fileno())
                stamp = str((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
                row = db.execute("SELECT digest,original FROM integrity_cache WHERE project=? AND path=? AND stamp=?",
                                 (str(key), name, stamp)).fetchone()
                if row and not full and (not initial or row[1]):
                    return tuple(row)
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                original = None
                if initial and digest == expected[name]:
                    stream.seek(0)
                    original = sha(json.loads(stream.read())["manuscript"].encode())
                db.execute("INSERT OR REPLACE INTO integrity_cache VALUES (?,?,?,?,?)",
                           (str(key), name, stamp, digest, original))
                return digest, original
        except FileNotFoundError:
            return None, None
        except OSError:
            return "unsafe", None

    revisions = [d for d, in db.execute("SELECT digest FROM key_scans WHERE project=? ORDER BY rowid", (str(key),))]
    expected = {"revisions/" + d + "/project.json": d for d in revisions}
    expected.update({"media/" + d: d for d, in db.execute(
        "SELECT digest FROM media_verified WHERE project=?", (str(key),))})
    seen = {p.relative_to(root).as_posix() for folder in ("media", "revisions")
            for p in (root / folder).rglob("*") if p.is_file()}
    initial = next(iter(expected), None) if revisions else None
    names = sorted(seen | expected.keys())
    for name in names:
        actual, original = inspect(name, name == initial)
        if original:
            expected["manuscript/original.md"] = original
            names.append("manuscript/original.md")
        if expected.get(name) != actual:
            yield dict(path=name, reason="Read-only file", studio=expected.get(name), file=actual,
                       change="unsafe" if actual == "unsafe" else "deleted" if not actual else "edited" if name in expected else "added")


def observations(db, root, key):
    """Compare without publishing projections, including for the terminal status command."""
    base = dict(db.execute("SELECT path,digest FROM projection_files WHERE project=?", (str(key),)))
    names = set(base)
    for name in MANAGED:
        target = root / name
        if target.is_file():
            names.add(name)
        elif target.is_dir():
            names.update(p.relative_to(root).as_posix() for p in target.rglob("*")
                         if p.is_file() and not p.name.startswith("."))
    for path in sorted(names):
        found = file_digest(root / path)
        if found != base.get(path):
            yield dict(path=path, baseline=base.get(path), found=found,
                       change="deleted" if found is None else "edited" if path in base else "added")


def review(store, key, ticket=None, full=False):
    with store.lock(key), closing(store.connect()) as db:
        root = store.folder(key)
        revision = store.current(db, key)[0]
        unsafe = unsafe_paths(root)
        if unsafe:
            return dict(revision=revision, changes=[dict(path=p, reason="Remove link or special file", change="unsafe") for p in unsafe])
        with db:
            changes = [] if ticket else list(protected(db, key, root, full))
        try:
            _, raw = store.read(key)
        except HTTPException:
            if changes:
                return dict(revision=revision, changes=changes)
            raise
        data = json.loads(raw)
        files = build(store, key, raw, data, db)
        for row in observations(db, root, key):
            if ticket and ticket != review_ticket(revision, row):
                continue
            changes.append(describe(root, row, files, data, revision, db, key))
        return dict(revision=revision, changes=changes)


def unsafe_paths(root):
    if root.is_symlink():
        return ["."]
    return [str(p.relative_to(root)) for p in root.rglob("*")
            if p.is_symlink() or not (p.is_dir() or p.is_file())]


def match(store, key, ticket):
    for item in review(store, key, ticket)["changes"]:
        if ticket and item.get("ticket") == ticket:
            return item
    raise HTTPException(409, STALE)


def validate_change(original, candidate, item):
    """The browser generates prompt history and verification. Scope the save to the reviewed target."""
    def require(condition):
        if not condition:
            raise HTTPException(422, "Change exceeds the reviewed fields.")

    def text(value):
        require(isinstance(value, str) and len(value.encode()) <= TEXT_LIMIT)

    for obj in (original, candidate):
        for name in ("verification", "key", "rev"):
            obj.pop(name, None)
    kind = item["kind"]
    collection = "assets" if kind == "reference" else "frames"
    index = next(i for i, row in enumerate(original[collection]) if row["id"] == item["target"])
    require(index < len(candidate[collection]))
    old, new = original[collection][index], candidate[collection][index]
    if kind == "take":
        takes = new.get("takes") or []
        require(len(takes) == len(old.get("takes") or []) + 1)
        take = takes.pop()
        require(take["image"].get("sha256") == item["digest"] and take.get("upload") is True)
        require(set(take) <= {"version","image","upload","created","inputs","prompt","job","cost","settings"})
        require(not any(take.get(k) for k in ("job","cost","settings","inputs")))
        require(re.fullmatch(r"v[1-9][0-9]*", str(take.get("version"))) and
                all(t.get("version") != take["version"] for t in takes))
    else:
        def mark_changed():
            flag = "prompt-changed-since-master"
            if old.get("master") is not None and flag not in (old.get("review") or []):
                old["review"] = [*(old.get("review") or []), flag]

        def date(record):
            stamp = record["date"]
            require(isinstance(stamp, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", stamp))
            return stamp

        for field in item["file"]:
            if field.startswith("brief."):
                name = field.split(".")[1]
                holder, edited = old, new
                if (old.get("plan") or {}).get("brief") is not None:
                    holder, edited = old["plan"], new["plan"]
                if holder.get("brief") is None:
                    holder["brief"] = dict(instant="", focal="", framing="", camera="", positions="", cast=[],
                                           location=None, lighting="", props=[], flags=[], assumptions=[])
                previous, changed = holder["brief"], edited["brief"]
                text(changed[name])
                previous[name] = changed[name]
                names = list(dict.fromkeys([*(previous.get("manual") or {}).get("fields", []), name]))
                previous["manual"] = dict(fields=names, provenance="manual", date=date(changed["manual"]))
                mark_changed()
                continue
            value = new[field]
            if kind == "reference" and field == "prompt":
                text(value["text"])
                old[field] = dict(text=value["text"], provenance="manual")
                continue
            text(value)
            if kind == "prompt" and old.get("prompt") != value:
                # Mirror scenes.setPrompt, including its 50-entry history and take version references.
                prompt = old.get("prompt") or ""
                info = old.get("prompt_source") or dict(version=int(bool(prompt.strip())), provenance="manual")

                def next_version():
                    return max([0, info["version"], *(x["version"] for x in old.get("prompts") or [])]) + 1

                if prompt.strip():
                    prior = dict(text=prompt, version=info["version"] or next_version(), provenance=info["provenance"],
                                 job=info.get("job") or None, instruction=info.get("instruction") or None,
                                 date=info.get("date") or None)
                    old["prompts"] = [*(old.get("prompts") or []), prior][-50:]
                old["prompt_source"] = dict(provenance="manual", version=next_version(), job=None,
                                            instruction=None, date=date(new["prompt_source"]))
                mark_changed()
            old[field] = value
    require(dump(original) == dump(candidate))


def resolve(store, key, revision, ticket, raw=None, token=None):
    """A normal save preserves conflicts. Only replace the one file explicitly reviewed."""
    root = store.folder(key)
    with store.lock(key), closing(store.connect()) as db:
        item = match(store, key, ticket)
        path = item["path"]
        target = root / path
        found = item["digest"]
        check_file(root, path, found)
        if revision != store.current(db, key)[0]:
            raise HTTPException(409, STALE)
        if raw is not None:
            if not item.get("kind"):
                raise HTTPException(422, "Only editable fields can be imported.")
            from studio_server import validate
            try:
                validate_change(json.loads(store.read(key)[1]), validate(raw), item)
            except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
                raise HTTPException(422, "Invalid reviewed change.") from None
        # Claim the exact file before publication. A later writer owns the newly created path.
        held = None
        if found is not None:
            held, ok = store.disk.hold(root, target, found)
            if not ok:
                raise HTTPException(409, STALE)

        def guard():
            check_file(root, path, None)
            if held and file_digest(held) != found:
                raise HTTPException(409, STALE)

        try:
            guard()
            result = (store.save(raw, key, revision, token, guard=guard) if raw is not None
                      else dict(id=str(key), revision=revision))
            _, current = store.read(key)
            files = build(store, key, current, json.loads(current), db)
            if path in files:
                ok = store.disk.replace(root, target, files[path], None)
                if ok:
                    with db:
                        db.execute("INSERT OR REPLACE INTO projection_files VALUES (?,?,?)",
                                   (str(key), path, sha(files[path])))
            else:
                ok = file_digest(target) is None
            if held:
                if path in files and file_digest(held) == found:
                    held.unlink()
                else:
                    archive = root / ".studio-inbox"
                    archive.mkdir(mode=0o700, exist_ok=True)
                    held.replace(archive / (held.name + target.suffix))
            store.disk.project(key)
            result["resolved"] = ok
            return result
        finally:
            if held and held.exists():
                try:
                    os.link(held, target)
                except FileExistsError:
                    # Retain displaced bytes if a writer already recreated the path.
                    keep = root / ".studio-conflicts"
                    keep.mkdir(mode=0o700, exist_ok=True)
                    held.replace(keep / (held.name + "-" + target.name))
                else:
                    held.unlink()


def check_file(root, path, digest):
    if not safe(root, root / path) or file_digest(root / path) != digest:
        raise HTTPException(409, STALE)


def cli(directory, update):
    from studio_server import Projects
    path = directory.expanduser().resolve()
    if path.parent.name != "projects" or not (path.parent.parent / "studio.sqlite3").is_file():
        raise SystemExit("Use a Studio disk project directory.")
    store = Projects(path.parent.parent)
    key = UUID(path.name)
    if update:
        print(json.dumps(bundle(store, key, update=True)))
    else:
        for item in review(store, key, full=True)["changes"]:
            print(json.dumps({k: item[k] for k in ("path", "change", "reason") if k in item}))
