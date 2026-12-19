"""Phase 1B. Content-addressed media files, save reservations and private file projections.

The published revision under revisions/<digest>/project.json stays authoritative. Media bytes live once
under media/<sha256>. Every other file in a project directory is a projection that Studio regenerates,
keeps on conflict, and imports only after explicit review.
"""
import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from uuid import uuid4

from fastapi import HTTPException

MEDIA_LIMIT = 25_000_000
RESERVATION_SECONDS = 15 * 60
RASTER = ("image/png", "image/jpeg", "image/webp")
HEX = re.compile(r"^[0-9a-f]{64}$")
DRIVE = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
DATA = re.compile(r"^data:(image/(?:png|jpeg|webp|svg\+xml));base64,([A-Za-z0-9+/=]+)$")
# Projection roots. revisions/, media/, manuscript/original.md, renders/ and exports/ are never touched.
MANAGED = ("project.json", "manuscript/revisions", "manuscript/passages.json", "manuscript/structure.json",
           "analysis", "entities", "relationships", "continuity", "narrative", "production",
           "references", "scenes", "jobs", "history")
CONFLICTS = ".studio-conflicts"
PLURAL = {"character": "characters", "location": "locations", "wardrobe": "wardrobes", "object": "objects"}
PRIORITIES = ("essential", "high", "normal", "low", "excluded")
ACTIVE = ("draft", "approved")


def sha(content):
    return hashlib.sha256(content).hexdigest()


@contextmanager
def directory_fd(path):
    """Pin every component, starting at the filesystem root (private homes are resolved)."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for name in path.absolute().parts[1:]:
            if name == "..":
                raise ValueError("Unsafe path")
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def regular(path):
    with directory_fd(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("Expected a regular file")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                yield stream
        finally:
            os.close(fd)


def file_digest(path):
    try:
        with regular(path) as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        return None
    except OSError:
        return "unsafe"


def sniff(content):
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(content) > 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def dump(value):
    return (json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()


def frames(data):
    """Active and retired frames. Retired frames keep their media for undo and restore."""
    retired = (data.get("storyboard") or {}).get("retired") or []
    return [*data["frames"], *(r["frame"] for r in retired if isinstance(r, dict) and isinstance(r.get("frame"), dict))]


def extra_image(asset, image):
    """A take or master that is not the asset's own current image."""
    if not isinstance(image, dict) or image is asset:
        return None
    digest = image.get("sha256")
    if digest and digest == asset.get("sha256"):
        return None
    return image


def images(data):
    """Every image record, mirroring images() in web/studio.js."""
    found = []
    for asset in data["assets"]:
        found.append(asset)
        if not isinstance(asset, dict):
            continue
        found.append(extra_image(asset, asset.get("master")))
        found.extend(extra_image(asset, t.get("image")) for t in asset.get("takes") or [] if isinstance(t, dict))
    for frame in frames(data):
        found.append(frame.get("master"))
        found.extend(t.get("image") for t in frame.get("takes") or [] if isinstance(t, dict))
    for entry in (data.get("storyboard") or {}).get("undo") or []:
        if isinstance(entry,dict) and entry.get("kind")=="structure":
            for frame in [*entry["before"], *entry["after"]]:
                found.append(frame.get("master"))
                found.extend(t.get("image") for t in frame.get("takes") or [] if isinstance(t,dict))
    return [x for x in found if isinstance(x, dict)]


def media_digests(data):
    """Validate image records for a disk save and return the media digests they reference.

    Raster images are stored as media files and carry no data. Existing SVG images stay embedded byte for
    byte as data URLs until replaced. Other links such as Drive IDs and URLs are kept as they are.
    """
    needed, embedded, listed = set(), set(), []
    for image in images(data):
        src = image.get("src")
        if src is not None:
            if not isinstance(src, str):
                raise ValueError
            match = DATA.match(src)
            if match and match[1] != "image/svg+xml":
                raise HTTPException(422, "Raster images are saved as separate media files. Reload Studio and save again.")
            if match and image.get("sha256") is not None:
                try:
                    raw = base64.b64decode(match[2], validate=True)
                except binascii.Error:
                    raise ValueError from None
                if sha(raw) != image["sha256"]:
                    raise HTTPException(422, "An embedded image does not match its checksum.")
                embedded.add(image["sha256"])
            continue
        digest = image.get("sha256")
        if digest is None:
            continue
        if not isinstance(digest, str) or not HEX.match(digest):
            raise ValueError
        if not linked(image):
            listed.append(image)
    # A repeated embedded image refers to its first copy by digest, as Export project does.
    for image in listed:
        if image["sha256"] in embedded:
            continue
        if image.get("type") not in RASTER:
            raise HTTPException(422, "Only PNG, JPEG and WebP images can be stored as media files.")
        needed.add(image["sha256"])
    return needed


def linked(image):
    """A Drive ID is a place to view an image whose bytes the snapshot does not carry, as `studio.py pack` writes.

    Such a record needs no media file. Matches linked() in web/studio.js.
    """
    drive = image.get("drive")
    return isinstance(drive, str) and bool(DRIVE.match(drive))


def plain(image):
    """An image record without embedded bytes, for projections."""
    if not isinstance(image, dict):
        return image
    out = {k: v for k, v in image.items() if k != "src"}
    src = image.get("src")
    match = DATA.match(src) if isinstance(src, str) else None
    if match:
        out.setdefault("sha256", sha(base64.b64decode(match[2])))
        out.setdefault("type", match[1])
        out["embedded"] = True
    elif src is not None:
        out["src"] = src
    return out


LOOK = re.compile(r"^(look|disguise|injury|scar|variant)$", re.I)


def look_id(record_id, timeline, name):
    """Same bytes as lookId() in web/production.js: UTF-8 lengths, then the full timeline and name."""
    left, right = str(timeline or "").encode(), str(name or "").encode()
    blob = len(left).to_bytes(4, "big") + left + len(right).to_bytes(4, "big") + right
    return "REQ-" + record_id + "-LOOK-" + hashlib.sha256(blob).hexdigest()


def looks_of(record):
    """Port of looksOf() in web/production.js. A later disguise or injury, not persistent appearance."""
    groups = {}
    for fact in record.get("facts") or []:
        if fact.get("stale") or fact.get("scope") not in ("temporary", "change") or not LOOK.match(str(fact.get("field") or "")):
            continue
        timeline = fact.get("timeline") or "main"
        name = str(fact.get("value") or "").strip()
        key = look_id(record["id"], timeline, name)
        start, end = fact.get("start") or 0, fact.get("end") or 0
        group = groups.get(key)
        if not group:
            groups[key] = {"id": key, "name": name, "timeline": timeline, "start": start, "end": end}
        else:
            group["start"] = min(group["start"], start)
            group["end"] = max(group["end"], end)
    return list(groups.values())


def reference_plan(ws, assets):
    """Port of referencePlan() in web/production.js. tests/disk.py checks both agree."""
    rank = {p: i for i, p in enumerate(PRIORITIES)}
    linked = {a.get("id") for a in assets}
    needs, skipped, excluded, faces = [], [], [], {}
    order = {"character": 0, "wardrobe": 1, "location": 2, "object": 3}
    rows = [r for r in ws.get("records", []) if r.get("status") in ACTIVE and r.get("kind") in order]
    for r in sorted(rows, key=lambda r: order[r["kind"]]):
        facts = [f for f in r.get("facts", []) if not f.get("stale")]
        passages = len({f.get("passage") for f in facts})
        chapters = len({f.get("chapter") for f in facts})
        auto = "essential" if chapters >= 3 or passages >= 6 else "high" if passages >= 3 else "normal" if passages == 2 else "low"
        reference = r.get("reference") or {}
        chosen = reference.get("priority")
        priority = chosen or auto
        if priority == "excluded":
            excluded.append(r["id"])
            continue
        if not chosen and passages <= 1:
            skipped.append({"record": r["id"], "name": r["name"], "reason": "One-off mention"})
            continue
        asset = reference.get("asset") if reference.get("asset") in linked else None
        base = {"record": r["id"], "name": r["name"], "kind": r["kind"], "priority": priority,
                "mentions": passages, "chapters": chapters, "asset": asset, "depends": []}
        if r["kind"] == "character":
            face = {**base, "id": "REQ-" + r["id"] + "-FACE", "purpose": "Facial master",
                    "framing": "Head and bare shoulders", "slot": "@image1", "role": "Identity"}
            faces[r["id"]] = face["id"]
            needs += [face, {**base, "asset": None, "id": "REQ-" + r["id"] + "-BUILD", "purpose": "Build",
                             "framing": "Knees-up", "slot": None, "role": "Proportions", "depends": [face["id"]]}]
            for look in looks_of(r):
                needs.append({**base, "asset": None, "id": look["id"], "purpose": "Alternate look", "framing": "Knees-up",
                              "slot": None, "role": "Identity", "look": look["name"], "timeline": look["timeline"],
                              "range": [look["start"], look["end"]], "depends": [face["id"], face["id"].replace("-FACE", "-BUILD")]})
        else:
            wearer = faces.get(r.get("source")) if r["kind"] == "wardrobe" else None
            needs.append({**base, "id": "REQ-" + r["id"],
                          "purpose": {"wardrobe": "Wardrobe", "location": "Location plate", "object": "Recurring object"}[r["kind"]],
                          "framing": {"wardrobe": "Knees-up", "location": "Establishing view", "object": "Isolated detail"}[r["kind"]],
                          "slot": None, "role": {"wardrobe": "Wardrobe", "location": "Location", "object": "Prop"}[r["kind"]],
                          "depends": [wearer, wearer.replace("-FACE", "-BUILD")] if wearer else []})
    needs.sort(key=lambda n: rank[n["priority"]])
    return {"needs": needs, "skipped": skipped, "excluded": excluded,
            "expression": "Write each visible person’s expression and gaze from the manuscript into the scene text. Never bind them as references."}


def rows(db, sql, args):
    """Read from a table another component owns. It may not exist on a fresh home."""
    try:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, args)]
    except sqlite3.OperationalError:
        return []


def build(store, key, raw, data, db):
    """Every projection file for the published revision, as path -> bytes."""
    files = {"project.json": bytes(raw)}

    def put(path, value):
        files[path] = dump(value)

    s = data.get("structure") if isinstance(data.get("structure"), dict) else {}
    for version in s.get("history") or []:
        if isinstance(version, dict) and isinstance(version.get("text"), str) and HEX.match(str(version.get("sha256"))):
            files[f"manuscript/revisions/{version['sha256']}.md"] = version["text"].encode()
    put("manuscript/passages.json", s.get("passages") or [])
    put("manuscript/structure.json", {
        **{k: v for k, v in s.items() if k not in ("passages", "history", "sources")},
        "sources": [{k: v for k, v in f.items() if k != "text"} for f in s.get("sources") or [] if isinstance(f, dict)],
        "history": [v.get("sha256") for v in s.get("history") or [] if isinstance(v, dict)]})

    ws = data.get("production") if isinstance(data.get("production"), dict) else {}
    records = [r for r in ws.get("records") or [] if isinstance(r, dict)]
    keys = [r["key"] for r in rows(db, "SELECT key FROM project_keys WHERE project=?", (str(key),))]
    marks = ",".join("?" * len(keys))
    runs = rows(db, f"SELECT * FROM analysis_runs WHERE project IN ({marks}) ORDER BY rowid", keys) if keys else []
    manifest = []
    for run in runs:
        parts = rows(db, "SELECT position,facts,done FROM analysis_parts WHERE run=? ORDER BY position", (run["id"],))
        manifest.append({k: run[k] for k in ("id", "state", "revision", "fingerprint", "error", "cost")} |
                        {"done": sum(p["done"] for p in parts), "total": len(parts)})
        if not SAFE.match(run["id"]):
            continue
        for part in parts:
            put(f"analysis/checkpoints/{run['id']}-{part['position']:05d}.json",
                {"run": run["id"], "position": part["position"], "done": bool(part["done"]), "facts": json.loads(part["facts"])})
        if run["state"] == "complete" and run["result"]:
            put(f"analysis/revisions/{run['id']}.json", json.loads(run["result"]))
    put("analysis/manifest.json", manifest)
    latest = runs[-1] if runs else None
    put("analysis/configuration.json", {"run": latest["id"], "profile": json.loads(latest["profile"]),
                                        "options": json.loads(latest["options"])} if latest else None)
    counts = {}
    for r in records:
        counts[r.get("kind")] = counts.get(r.get("kind"), 0) + 1
    put("analysis/overview.json", {k: ws.get(k) for k in ("revision", "fingerprint", "changed", "runs", "history")} |
        {"records": counts, "open_issues": sum(1 for i in ws.get("issues") or [] if i.get("status") == "open")})
    put("analysis/conflicts.json", {"issues": ws.get("issues") or [],
                                    "runs": {r["id"]: json.loads(r["result"]).get("conflicts", [])
                                             for r in runs if r["state"] == "complete" and r["result"]}})

    for r in records:
        if r.get("kind") in PLURAL and SAFE.match(str(r.get("id"))):
            put(f"entities/{PLURAL[r['kind']]}/{r['id']}.json", r)
    of = lambda kind: [r for r in records if r.get("kind") == kind]
    put("relationships/relationships.json", of("relationship"))
    put("continuity/events.json", of("event"))
    facts = [dict(f, record=r["id"]) for r in records for f in r.get("facts") or [] if not f.get("stale")]
    put("continuity/timeline.json", sorted((f for f in facts if f.get("time") is not None or f.get("timeline")),
                                           key=lambda f: f.get("start") or 0))
    put("continuity/states.json", sorted((f for f in facts if f.get("state")), key=lambda f: f.get("start") or 0))
    put("narrative/chapters.json", s.get("chapters") or [])
    put("narrative/scenes.json", s.get("scenes") or [])
    put("narrative/beats.json", of("beat"))
    put("narrative/anchors.json", of("anchor"))
    put("production/reference-plan.json", reference_plan(ws, data["assets"]))

    for asset in data["assets"]:
        if not SAFE.match(asset["id"]):
            continue
        using = [f for f in data["frames"] if any(i.get("asset") == asset["id"] for i in f["inputs"])]
        body = plain(asset)
        if isinstance(body.get("master"), dict):
            body["master"] = plain(body["master"])
        if isinstance(body.get("takes"), list):
            body["takes"] = [{**t, "image": plain(t.get("image"))} if isinstance(t, dict) else t for t in body["takes"]]
        linked = [r["id"] for r in records if (r.get("reference") or {}).get("asset") == asset["id"]]
        extra = [x for x in asset.get("records") or [] if isinstance(x, str) and x not in linked]
        put(f"references/{asset['id']}.json", body | {
            "roles": sorted({i.get("role") for f in using for i in f["inputs"] if i.get("asset") == asset["id"] and isinstance(i.get("role"), str)}),
            "frames": [f["id"] for f in using],
            "records": linked + extra})
    for frame in data["frames"]:
        if not SAFE.match(frame["id"]):
            continue
        folder = f"scenes/{frame['id']}"
        scene = {k: v for k, v in frame.items() if k not in ("takes", "prompt")}
        scene["master"] = plain(frame.get("master"))
        put(f"{folder}/scene.json", scene)
        files[f"{folder}/prompt.md"] = (frame.get("prompt") or "").encode()
        for take in frame.get("takes") or []:
            if isinstance(take, dict) and SAFE.match(str(take.get("version"))):
                put(f"{folder}/takes/{take['version']}.json", take | {"image": plain(take.get("image"))})
        decisions = frame.get("decisions") or []
        if decisions:
            files[f"history/{frame['id']}.jsonl"] = b"".join(
                (json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n").encode() for d in decisions)

    jobs = rows(db, f"SELECT * FROM jobs WHERE project IN ({marks}) ORDER BY created,rowid", keys) if keys else []
    for job in jobs:
        if not SAFE.match(job["id"]):
            continue
        receipt = {k: v for k, v in job.items() if k not in ("session",)}
        for field in ("profile", "inputs", "detail", "checked"):
            receipt[field] = json.loads(receipt[field]) if receipt.get(field) else None
        result = store.home / "results" / (job["id"] + ".json")
        if result.is_file():
            try:
                saved = json.loads(result.read_bytes())
                receipt["result"] = {k: v for k, v in saved.items() if k not in ("image", "text")} | {
                    "image": "image" in saved, "text": "text" in saved}
            except ValueError:
                receipt["result"] = {"unreadable": True}
        put(f"jobs/{job['id']}.json", receipt)
    return files


class Disk:
    """Media, reservations and projections for one Studio home. Projects owns revisions."""

    def __init__(self, store):
        self.store = store
        with closing(store.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS media_reservations(
                token TEXT, project TEXT, digest TEXT, expires REAL, PRIMARY KEY(token, digest))""")
            db.execute("CREATE TABLE IF NOT EXISTS project_keys(project TEXT, key TEXT, PRIMARY KEY(project, key))")
            db.execute("""CREATE TABLE IF NOT EXISTS media_verified(
                project TEXT, digest TEXT, size INTEGER, mtime INTEGER, PRIMARY KEY(project, digest))""")
            db.execute("""CREATE TABLE IF NOT EXISTS integrity_cache(
                project TEXT, path TEXT, stamp TEXT, digest TEXT, original TEXT, PRIMARY KEY(project,path))""")
            db.execute("""CREATE TABLE IF NOT EXISTS projection_text(
                project TEXT, path TEXT, digest TEXT, content BLOB, PRIMARY KEY(project, path))""")
            db.execute("""CREATE TABLE IF NOT EXISTS projection_files(
                project TEXT, path TEXT, digest TEXT, PRIMARY KEY(project, path))""")
            # Digests Studio is about to write, committed before any replacement. After an interrupted refresh,
            # a file that matches its intent is Studio's own write, not an external edit.
            db.execute("""CREATE TABLE IF NOT EXISTS projection_intents(
                project TEXT, path TEXT, digest TEXT, PRIMARY KEY(project, path))""")
            db.execute("CREATE TABLE IF NOT EXISTS key_scans(project TEXT, digest TEXT, PRIMARY KEY(project, digest))")
            db.execute("""CREATE TABLE IF NOT EXISTS projection_conflicts(
                project TEXT, path TEXT, change TEXT, found TEXT, baseline TEXT, detected TEXT,
                PRIMARY KEY(project, path))""")

    def media(self, key, digest):
        return self.store.folder(key) / "media" / digest

    def intact(self, db, key, digest, size=None):
        """True when the media file exists with the right bytes. Hash again only if size or mtime changed."""
        path = self.media(key, digest)
        try:
            info = path.stat()
        except FileNotFoundError:
            return False
        if size is not None and info.st_size != size:
            return False
        seen = db.execute("SELECT size,mtime FROM media_verified WHERE project=? AND digest=?", (str(key), digest)).fetchone()
        if seen and tuple(seen) == (info.st_size, info.st_mtime_ns):
            return True
        if file_digest(path) != digest:
            return False
        db.execute("INSERT OR REPLACE INTO media_verified VALUES (?,?,?,?)", (str(key), digest, info.st_size, info.st_mtime_ns))
        return True

    @staticmethod
    def expire(db):
        db.execute("DELETE FROM media_reservations WHERE expires<?", (time.time(),))

    def reserve(self, key, items, token=None):
        """Reserve every digest a save needs before reporting which are missing."""
        try:
            wanted = {i["sha256"]: i["bytes"] for i in items}
            if not all(HEX.match(d) and isinstance(n, int) and 0 < n <= MEDIA_LIMIT for d, n in wanted.items()):
                raise ValueError
        except (TypeError, KeyError, ValueError):
            raise HTTPException(422, "Check the image list.") from None
        if token is not None and not (isinstance(token, str) and re.fullmatch(r"[0-9a-f]{32}", token)):
            raise HTTPException(422, "Invalid save token.")
        with self.store.lock(key), closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM deleted_projects WHERE id=?", (str(key),)).fetchone():
                raise HTTPException(410, "This disk project was deleted. Save as a new project.")
            self.expire(db)
            if token and not db.execute("SELECT 1 FROM media_reservations WHERE token=? AND project=?",
                                        (token, str(key))).fetchone():
                raise HTTPException(409, "The save reservation expired. Save again.")
            token = token or secrets.token_hex(16)
            expires = time.time() + RESERVATION_SECONDS
            db.execute("UPDATE media_reservations SET expires=? WHERE token=?", (expires, token))
            db.executemany("INSERT OR REPLACE INTO media_reservations VALUES (?,?,?,?)",
                           ((token, str(key), d, expires) for d in wanted))
            missing = [d for d, size in wanted.items() if not self.intact(db, key, d, size)]
        return {"token": token, "expires": int(expires), "missing": missing}

    def live(self, db, token, key):
        self.expire(db)
        return {r[0] for r in db.execute("SELECT digest FROM media_reservations WHERE token=? AND project=?",
                                         (token, str(key)))}

    def upload(self, key, digest, token, kind, content):
        if not HEX.match(digest):
            raise HTTPException(404, "Unknown image.")
        if kind not in RASTER:
            raise HTTPException(415, "Upload PNG, JPEG or WebP images. SVG is kept only as an existing embedded image.")
        if len(content) > MEDIA_LIMIT or sniff(content) != kind:
            raise HTTPException(422, "Use PNG, JPEG or WebP up to 25 MB.")
        if sha(content) != digest:
            raise HTTPException(422, "Image checksum mismatch.")
        path = self.media(key, digest)
        with self.store.lock(key), closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if digest not in self.live(db, token, key):
                raise HTTPException(409, "The save reservation expired. Save again.")
            # Renew the whole reservation while a long upload continues.
            db.execute("UPDATE media_reservations SET expires=? WHERE token=?",
                       (time.time() + RESERVATION_SECONDS, token))
            if not self.intact(db, key, digest, len(content)):
                self.store.write(path, content)
                self.intact(db, key, digest)
        return {"sha256": digest}

    def read(self, key, digest):
        if not HEX.match(digest):
            raise HTTPException(404, "Unknown image.")
        path = self.media(key, digest)
        content = path.read_bytes() if path.is_file() else None
        if content is None:
            raise HTTPException(404, "Image not on disk.")
        if sha(content) != digest or sniff(content) is None:
            raise HTTPException(409, "Image file is corrupt. Save the project again from a device that has it.")
        return content, sniff(content)

    def verify(self, db, key, data, token):
        """Called by Projects.save under the project lock before publishing."""
        try:
            needed = media_digests(data)
        except (ValueError, TypeError, KeyError, AttributeError, binascii.Error):
            raise HTTPException(422, "Check the project's image records.") from None
        if not needed:
            return
        if not token:
            raise HTTPException(409, "Reserve images before saving. Reload Studio and save again.")
        reserved = self.live(db, token, key)
        if not needed <= reserved:
            raise HTTPException(409, "The save reservation expired. Save again.")
        missing = [d for d in needed if not self.intact(db, key, d)]
        if missing:
            raise HTTPException(409, f"{len(missing)} image(s) are not on disk yet. Save again to upload them.")
        # Every record, repeats included, must describe the file it names, or a standalone restore would refuse it.
        for image in images(data):
            digest = image.get("sha256")
            if digest not in needed or "src" in image or linked(image):
                continue
            path = self.media(key, digest)
            with open(path, "rb") as stream:
                kind = sniff(stream.read(16))
            if image.get("bytes") != path.stat().st_size or image.get("type") != kind:
                raise HTTPException(422, "An image's size or type does not match its file.")

    @staticmethod
    def release(db, token):
        if token:
            db.execute("DELETE FROM media_reservations WHERE token=?", (token,))

    def referenced(self, key):
        found = set()
        for path in (self.store.folder(key) / "revisions").glob("*/project.json"):
            try:
                data = json.loads(path.read_bytes())
                found |= {i.get("sha256") for i in images(data) if isinstance(i.get("sha256"), str)}
            except (ValueError, KeyError, TypeError, AttributeError):
                # An unreadable revision could reference anything. Keep every file.
                return None
        return found

    def unused(self, db, key):
        referenced = self.referenced(key)
        if referenced is None:
            return []
        self.expire(db)
        reserved = {r[0] for r in db.execute("SELECT digest FROM media_reservations WHERE project=?", (str(key),))}
        folder = self.store.folder(key) / "media"
        return sorted(p.name for p in folder.glob("*") if HEX.match(p.name) and p.name not in referenced | reserved) \
            if folder.is_dir() else []

    def storage(self, key):
        folder = self.store.folder(key)
        with self.store.lock(key), closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            revision = self.store.current(db, key)[0]
            unused = self.unused(db, key)
            conflicts = self.conflicts(db, key)
            # Collection takes the same lock, so these files stay put while they are measured.
            media = [p for p in (folder / "media").glob("*") if HEX.match(p.name)] if (folder / "media").is_dir() else []
            revisions = list((folder / "revisions").glob("*/project.json"))
            size = sum(p.stat().st_size for p in [*media, *revisions])
            unused_size = sum(self.media(key, d).stat().st_size for d in unused)
        return {"revision": revision, "revisions": len(revisions), "media": len(media), "bytes": size,
                "unused": unused, "unused_bytes": unused_size, "conflicts": conflicts}

    def collect(self, key, revision):
        with self.store.lock(key), closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self.store.current(db, key)[0] != revision:
                raise HTTPException(409, "Disk copy changed. Check storage again.")
            removed = self.unused(db, key)
            for digest in removed:
                self.media(key, digest).unlink(missing_ok=True)
                db.execute("DELETE FROM media_verified WHERE project=? AND digest=?", (str(key), digest))
        return {"removed": removed}

    @staticmethod
    def conflicts(db, key):
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(
            "SELECT path,change,found,baseline,detected FROM projection_conflicts WHERE project=? ORDER BY path", (str(key),))]

    def remember(self, db, key, data):
        if isinstance(data.get("key"), str) and data["key"]:
            db.execute("INSERT OR IGNORE INTO project_keys VALUES (?,?)", (str(key), data["key"]))

    def project(self, key):
        """Regenerate projections for the current revision, keeping any file changed outside Studio."""
        with self.store.lock(key):
            from studio_external import unsafe_paths
            if unsafe_paths(self.store.folder(key)):
                raise HTTPException(409, "Remove links or special files from the project first.")
            revision, raw = self.store.read(key)
            data = json.loads(raw)
            root = self.store.folder(key)
            with closing(self.store.connect()) as db:
                files = build(self.store, key, raw, data, db)
                base = {r[0]: r[1] for r in db.execute(
                    "SELECT path,digest FROM projection_files WHERE project=?", (str(key),))}
                intents = {r[0]: r[1] for r in db.execute(
                    "SELECT path,digest FROM projection_intents WHERE project=?", (str(key),))}
            # Resume an interrupted refresh: a file holding the bytes Studio meant to write is Studio's.
            for path, digest in intents.items():
                current = file_digest(root / path)
                if current is not None and current == digest:
                    base[path] = digest
                elif current is None and digest is None:
                    base.pop(path, None)
            for path in files:
                assert ".." not in path.split("/") and not path.startswith("/")
            found = {}
            for name in MANAGED:
                target = root / name
                if target.is_file():
                    found[name] = target
                elif target.is_dir():
                    for item in target.rglob("*"):
                        if item.is_file() and not item.name.startswith("."):
                            found[item.relative_to(root).as_posix()] = item
            changes = []  # (sql, args) applied after the file system work

            def conflict(path, change, current):
                changes.append(("INSERT OR REPLACE INTO projection_conflicts VALUES (?,?,?,?,?,?)",
                                (str(key), path, change, current, base.get(path), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))))

            def clean(path, digest):
                # A prompt change also changes scene metadata. Keep the last written JSON so
                # an unresolved brief or reference edit can still be compared to its own base.
                if path.endswith("/scene.json") or path.startswith("references/"):
                    changes.append(("INSERT OR REPLACE INTO projection_text VALUES (?,?,?,?)",
                                    (str(key), path, digest, files[path])))
                changes.append(("INSERT OR REPLACE INTO projection_files VALUES (?,?,?)", (str(key), path, digest)))
                changes.append(("DELETE FROM projection_conflicts WHERE project=? AND path=?", (str(key), path)))

            writes, removals = [], []
            for path, content in files.items():
                target, want = root / path, sha(content)
                current = file_digest(target)
                if path in base and current != base[path]:
                    if want == base[path] and (path.endswith("/scene.json") or path.startswith("references/")):
                        changes.append(("INSERT OR REPLACE INTO projection_text VALUES (?,?,?,?)",
                                        (str(key), path, want, content)))
                    conflict(path, "edited" if current else "deleted", current)
                elif path not in base and current is not None and current != want:
                    conflict(path, "unknown", current)
                elif current == want:
                    clean(path, want)
                else:
                    writes.append((path, content, want))
            for path in set(base) - set(files):
                current = file_digest(root / path)
                if current is None:
                    changes.append(("DELETE FROM projection_files WHERE project=? AND path=?", (str(key), path)))
                elif current == base[path]:
                    removals.append(path)
                else:
                    conflict(path, "edited", current)
            with closing(self.store.connect()) as db, db:
                db.execute("DELETE FROM projection_intents WHERE project=?", (str(key),))
                db.executemany("INSERT INTO projection_intents VALUES (?,?,?)",
                               [(str(key), path, want) for path, _, want in writes] +
                               [(str(key), path, None) for path in removals])
            for path, content, want in writes:
                if self.replace(root, root / path, content, base.get(path)):
                    clean(path, want)
                else:
                    conflict(path, "edited", file_digest(root / path))
            for path in removals:
                if self.remove(root, root / path, base[path]):
                    changes.append(("DELETE FROM projection_files WHERE project=? AND path=?", (str(key), path)))
                    changes.append(("DELETE FROM projection_conflicts WHERE project=? AND path=?", (str(key), path)))
                else:
                    conflict(path, "edited", file_digest(root / path))
            for path in set(found) - set(files) - set(base):
                conflict(path, "added", file_digest(found[path]))
            with closing(self.store.connect()) as db, db:
                db.execute("DELETE FROM projection_conflicts WHERE project=?", (str(key),))
                for sql, args in changes:
                    db.execute(sql, args)
                db.execute("DELETE FROM projection_text WHERE project=? AND path NOT IN "
                           "(SELECT path FROM projection_files WHERE project=?)", (str(key), str(key)))
                db.execute("DELETE FROM projection_intents WHERE project=?", (str(key),))
        return revision

    def hold(self, root, target, baseline):
        """Take the current file aside atomically and confirm it is the one Studio wrote."""
        held = target.with_name("." + uuid4().hex + ".hold")
        try:
            os.rename(target, held)
        except FileNotFoundError:
            return None, False
        if file_digest(held) == baseline:
            return held, True
        # Another writer changed the file after the check. Put its bytes back, or keep them aside.
        try:
            os.link(held, target)
            held.unlink()
        except OSError:
            keep = root / CONFLICTS / (uuid4().hex + "-" + target.name)
            keep.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.replace(held, keep)
        return None, False

    def replace(self, root, target, content, baseline):
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = target.with_name("." + uuid4().hex + ".tmp")
        held = None
        try:
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if baseline is not None:
                held, ok = self.hold(root, target, baseline)
                if not ok:
                    return False
            try:
                # link() refuses to overwrite a file that appeared after the check.
                os.link(temp, target)
            except FileExistsError:
                return False
            except OSError:
                if target.exists():
                    return False
                os.replace(temp, target)
            self.store.sync(target.parent)
            return True
        finally:
            temp.unlink(missing_ok=True)
            if held is not None:
                held.unlink(missing_ok=True)

    def remove(self, root, target, baseline):
        held, ok = self.hold(root, target, baseline)
        if held is not None:
            held.unlink(missing_ok=True)
        return ok

    def backfill(self, key):
        """Record browser copy keys from revisions saved before Phase 1B, so their jobs and analysis project too."""
        folder = self.store.folder(key) / "revisions"
        with closing(self.store.connect()) as db, db:
            scanned = {r[0] for r in db.execute("SELECT digest FROM key_scans WHERE project=?", (str(key),))}
            for path in folder.glob("*/project.json") if folder.is_dir() else []:
                digest = path.parent.name
                if digest in scanned or not HEX.match(digest):
                    continue
                try:
                    with regular(path) as stream:
                        found = json.loads(stream.read()).get("key")
                except (ValueError, AttributeError, OSError):
                    found = None
                if isinstance(found, str) and found:
                    db.execute("INSERT OR IGNORE INTO project_keys VALUES (?,?)", (str(key), found))
                db.execute("INSERT OR IGNORE INTO key_scans VALUES (?,?)", (str(key), digest))

    def project_all(self):
        for item in self.store.list():
            try:
                self.backfill(item["id"])
                self.project(item["id"])
            except Exception:
                # A missing or modified revision stays reported by read(), and an unusual older project must not
                # stop the server. Its projections wait for the next good save.
                continue
