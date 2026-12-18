"""Review private project files as data. Only Studio's own templates supply instructions."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import re
import time
from uuid import UUID

from fastapi import HTTPException
from PIL import Image

from studio_disk import build, dump, file_digest, sha, sniff, MEDIA_LIMIT, SAFE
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


def bundle(store, key):
    """Install trusted files only. Never interpret or follow project-supplied instructions."""
    with store.lock(key), closing(store.connect()) as db, db:
        store.read(key)
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS skill_updates(project TEXT, previous TEXT, version TEXT, updated REAL)")
        last = db.execute("SELECT version FROM skill_updates WHERE project=? ORDER BY rowid DESC LIMIT 1",
                          (str(key),)).fetchone()
        version = studio_skill.build()["version"]
        root = store.folder(key)
        source = studio_skill.ROOT
        files = {SKILL / p.relative_to(source / SKILL): p for p in (source / SKILL).rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and not p.is_symlink() and p.suffix != ".pyc"}
        for name in ("AGENTS.md", "START-HERE-AI.md"):
            files[Path(name)] = source / "templates" / name
        for name, src in files.items():
            dest = root / name
            if not safe(root, dest):
                raise HTTPException(409, "Unsafe bundle path. Remove links before updating.")
            if dest.exists() and (not last or name in (Path("AGENTS.md"), Path("START-HERE-AI.md"))) and dest.read_bytes() != src.read_bytes():
                raise HTTPException(409, f"Preserve or relocate the existing {name} before installing.")
        for name, src in files.items():
            store.write(root / name, src.read_bytes())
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
    with target.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"File exceeds {limit} bytes")
    return raw


def describe(root, row, files, data, revision):
    path = row["path"]
    parts = path.split("/")
    result = dict(path=path, digest=row["found"], change=row["change"], studio=row["baseline"], file=row["found"])
    expected = files.get(path)
    take = (len(parts) == 4 and parts[0] == "scenes" and parts[2] == "takes"
            and SAFE.fullmatch(parts[3]) and Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
    if expected is None and not take:
        return dict(result, reason="Read-only or unrecognized file")
    result["ticket"] = sha(dump([revision, path, row["found"], row["baseline"]]))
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
            before, after = fields(json.loads(expected), json.loads(raw.decode(), object_pairs_hook=strict_object), kind)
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


def protected(db, key, root):
    """Immutable files live outside the projection tree."""
    expected = {"revisions/" + d + "/project.json": d for d, in db.execute(
        "SELECT digest FROM key_scans WHERE project=?", (str(key),))}
    expected.update({"media/" + d: d for d, in db.execute(
        "SELECT digest FROM media_verified WHERE project=?", (str(key),))})
    first = db.execute("SELECT digest FROM key_scans WHERE project=? ORDER BY rowid LIMIT 1", (str(key),)).fetchone()
    if first:
        initial = root / "revisions" / first[0] / "project.json"
        if file_digest(initial) == first[0]:
            expected["manuscript/original.md"] = sha(json.loads(initial.read_bytes())["manuscript"].encode())
    seen = {p.relative_to(root).as_posix() for folder in ("media", "revisions")
            for p in (root / folder).rglob("*") if p.is_file()}
    for name in sorted(seen | expected.keys()):
        actual = file_digest(root / name)
        if expected.get(name) != actual:
            yield dict(path=name, reason="Read-only file", studio=expected.get(name), file=actual,
                       change="deleted" if not actual else "edited" if name in expected else "added")


def review(store, key):
    with store.lock(key), closing(store.connect()) as db:
        root = store.folder(key)
        revision = store.current(db, key)[0]
        unsafe = unsafe_paths(root)
        if unsafe:
            return dict(revision=revision, changes=[dict(path=p, reason="Remove link or special file", change="unsafe") for p in unsafe])
        changes = list(protected(db, key, root))
        try:
            _, raw = store.read(key)
        except HTTPException:
            if changes:
                return dict(revision=revision, changes=changes)
            raise
        store.disk.project(key)
        data = json.loads(raw)
        files = build(store, key, raw, data, db)
        for row in store.disk.conflicts(db, key):
            changes.append(describe(root, row, files, data, revision))
        return dict(revision=revision, changes=changes)


def unsafe_paths(root):
    if root.is_symlink():
        return ["."]
    return [str(p.relative_to(root)) for p in root.rglob("*")
            if p.is_symlink() or not (p.is_dir() or p.is_file())]


def match(store, key, ticket):
    for item in review(store, key)["changes"]:
        if ticket and item.get("ticket") == ticket:
            return item
    raise HTTPException(409, STALE)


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
            result = store.save(raw, key, revision, token, guard=lambda: check_file(root, path, found))
        else:
            result = dict(id=str(key), revision=revision)
        _, current = store.read(key)
        files = build(store, key, current, json.loads(current), db)
        if path in files:
            ok = store.disk.replace(root, target, files[path], found)
            if ok:
                with db:
                    db.execute("INSERT OR REPLACE INTO projection_files VALUES (?,?,?)",
                               (str(key), path, sha(files[path])))
        else:
            # Retain incoming files outside the projection, even when declining a take.
            held, ok = store.disk.hold(root, target, found)
            if ok:
                archive = root / ".studio-inbox"
                archive.mkdir(mode=0o700, exist_ok=True)
                held.replace(archive / (found + target.suffix))
        store.disk.project(key)
        result["resolved"] = ok
        return result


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
        print(json.dumps(bundle(store, key)))
    else:
        for item in review(store, key)["changes"]:
            print(json.dumps({k: item[k] for k in ("path", "change", "reason") if k in item}))
