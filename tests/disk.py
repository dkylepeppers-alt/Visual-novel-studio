"""Phase 1B. Media files, reservations, collection and projections against the real loopback server.
Synthetic data only. Run with --browser for the phone workflow."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import backend
from backend import call, running
import studio_disk
import studio_server as studio

sha = lambda b: hashlib.sha256(b).hexdigest()


def png(seed):
    """A valid 1x1 PNG whose colour depends on seed."""
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pixel = bytes([0, seed % 256, (seed * 7) % 256, (seed * 13) % 256])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(pixel)) + chunk(b"IEND", b""))


A, B, C, D, E = (png(i) for i in range(1, 6))
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 3"><path d="M0 0h4v3H0z" fill="#345"/></svg>'
image = lambda b: {"sha256": sha(b), "bytes": len(b), "type": "image/png"}
TEXT = "# One\n\nAda opens the brass box.\n\nBea watches from the lab door.\n"


def fact(field, value, passage, chapter, start, **extra):
    return dict(field=field, value=value, passage=passage, chapter=chapter, scene="SC001", quote=value, start=start,
                end=start + len(value), provenance="explicit", confidence=1, scope="persistent", timeline="main",
                time=None, state=False) | extra


def record(rid, kind, name, facts, **extra):
    return dict(id=rid, kind=kind, name=name, status="draft", locked=False, locks=[], edits={}, aliases=[],
                facts=facts, source=None, target=None, reference=dict(priority=None, asset=None)) | extra


def project():
    """Synthetic project with references, takes, an alternate master, decisions, a retired frame and records."""
    production = dict(version=1, revision=4, fingerprint="fp-1", next={}, changed=["P000002"], runs=["run-1"],
                      history=[dict(revision=4, date="2026-01-01T00:00:00+00:00", action="commit", summary="Synthetic")],
                      issues=[dict(id="CONFLICT001", reason="Coat colour changes", status="open")],
                      records=[
                          record("CHAR001", "character", "Ada", [fact("coat", "red", "P000001", "CH001", 8, state=True),
                                                                 fact("action", "opens", "P000002", "CH001", 30)],
                                 reference=dict(priority=None, asset="R1")),
                          record("CHAR002", "character", "Bea", [fact("seen", "lab door", "P000003", "CH001", 50)]),
                          record("OUTFIT001", "wardrobe", "Red coat", [fact("colour", "red", "P000001", "CH001", 8),
                                                                       fact("colour", "red", "P000002", "CH001", 30)],
                                 source="CHAR001", reference=dict(priority="high", asset=None)),
                          record("LOC001", "location", "Lab", [fact("place", "lab", "P000003", "CH001", 50, time="evening")]),
                          record("REL001", "relationship", "Ada and Bea", [], source="CHAR001", target="CHAR002"),
                          record("EVT001", "event", "Box opened", [fact("event", "opens", "P000002", "CH001", 30, state=True)]),
                          record("BEAT001", "beat", "Reveal", [fact("beat", "opens", "P000002", "CH001", 30)]),
                          record("ANC001", "anchor", "After the box", [fact("anchor", "box", "P000002", "CH001", 40)])])
    structure = dict(version=1, sha256=sha(TEXT.encode()), overrides={},
                     sources=[dict(name="one.md", text=TEXT, sha256=sha(TEXT.encode()), start=0, end=len(TEXT))],
                     history=[dict(text="# One\n\nAda opens the box.\n", sha256=sha(b"# One\n\nAda opens the box.\n"))],
                     passages=[dict(id="P000001", chapter="CH001", scene="SC001", start=0, end=5)],
                     chapters=[dict(id="CH001", title="One")], scenes=[dict(id="SC001", chapter="CH001")])
    return {"format": "vns/1", "title": "Synthetic disk", "key": "browser-key-1", "manuscript": TEXT,
            "queue": ["F002"], "provider": "Manual", "structure": structure, "production": production,
            "assets": [{"id": "R1", "label": "Ada face", **image(A)}, {"id": "R2", "label": "Lab", **image(B)}],
            "frames": [{"id": "F001", "title": "Box", "source_lines": [3, 3],
                        "inputs": [{"slot": 1, "asset": "R1", "role": "Identity"}, {"slot": 2, "asset": "R2", "role": "Location"}],
                        "prompt": "Use @image1 for Ada. She opens the brass box, eyes on the lid.", "notes": "",
                        "takes": [{"version": "v1", "image": image(C), "job": "job-complete"}, {"version": "v2", "image": image(A)}],
                        "master": image(C), "selected": "v1",
                        "decisions": [{"action": "select", "version": "v1", "date": "2026-01-01"},
                                      {"action": "approve", "version": "v1", "date": "2026-01-02"}]},
                       {"id": "F002", "title": "Door", "source_lines": [5, 5], "inputs": [], "prompt": "", "notes": "",
                        "takes": [], "master": None}],
            "storyboard": {"retired": [{"frame": {"id": "F009", "title": "Old", "source_lines": [1, 1], "inputs": [],
                                                  "takes": [{"version": "v1", "image": image(D)}], "master": image(D)}}]}}


def reserve(api, key, blobs, token=None, status=200):
    body = {"media": [{"sha256": sha(b), "bytes": len(b)} for b in blobs]}
    if token:
        body["token"] = token
    return json.loads(call(f"{api}/{key}/media/missing", json.dumps(body).encode(), status))


def put(api, key, blob, token, status=200, kind="image/png", digest=None):
    return call(f"{api}/{key}/media/{digest or sha(blob)}?token={token}", blob, status,
                headers={**backend.AUTH, "Content-Type": kind}, method="PUT")


def save(api, data, blobs, key=None, revision=None, status=None):
    """The browser's sequence: reserve, upload what is missing, publish. Returns (result, uploaded digests)."""
    new = key is None
    key = key or str(__import__("uuid").uuid4())
    reserved = reserve(api, key, blobs)
    for blob in blobs:
        if sha(blob) in reserved["missing"]:
            put(api, key, blob, reserved["token"])
    raw = json.dumps(data).encode()
    url = f"{api}?staging={key}&token={reserved['token']}" if new else f"{api}/{key}?revision={revision}&token={reserved['token']}"
    result = call(url, raw, status or (201 if new else 200), method=None if new else "PUT")
    return json.loads(result), reserved["missing"]


def blobs():
    return [A, B, C, D]


def media_and_reservations(home):
    with running(home) as base:
        api = base + "/api/projects"
        data = project()
        saved, uploaded = save(api, data, blobs())
        key = saved["id"]
        assert saved["revision"] == 1 and sorted(uploaded) == sorted({sha(b) for b in blobs()})
        folder = Path(home) / "projects" / key
        raw = (folder / "revisions" / hashlib.sha256(json.dumps(data).encode()).hexdigest() / "project.json").read_bytes()
        assert b"base64" not in raw and json.loads(raw) == data
        for blob in blobs():
            assert (folder / "media" / sha(blob)).read_bytes() == blob
            assert call(f"{api}/{key}/media/{sha(blob)}") == blob
        # Unchanged media is not uploaded again.
        data["title"] = "Synthetic disk 2"
        saved, uploaded = save(api, data, blobs(), key, 1)
        assert saved["revision"] == 2 and uploaded == []
        # Rejections: wrong digest, unsupported type, sniffed type mismatch, no reservation, missing media.
        token = reserve(api, key, [E])["token"]
        put(api, key, E, token, 422, digest=sha(A))
        put(api, key, SVG, token, 415, kind="image/svg+xml", digest=sha(SVG))
        put(api, key, b"not an image", token, 422, digest=sha(b"not an image"))
        put(api, key, E, "0" * 32, 409)
        withE = dict(data, assets=data["assets"] + [{"id": "R3", "label": "New", **image(E)}])
        call(f"{api}/{key}?revision=2&token={token}", json.dumps(withE).encode(), 409, method="PUT")
        call(f"{api}/{key}?revision=2", json.dumps(withE).encode(), 409, method="PUT")
        inline = dict(data, assets=[{"id": "R9", "src": "data:image/png;base64," + base64.b64encode(A).decode()}])
        call(f"{api}/{key}?revision=2", json.dumps(inline).encode(), 422, method="PUT")
        assert json.loads(call(f"{api}/{key}/storage"))["revision"] == 2
        # A failed save released its reservation, so its token cannot be reused.
        put(api, key, E, token, 409)
        # Corrupt file on disk.
        (folder / "media" / sha(D)).write_bytes(D[:-3] + b"bad")
        call(f"{api}/{key}/media/{sha(D)}", status=409)
        reserved = reserve(api, key, blobs())
        assert reserved["missing"] == [sha(D)]
        put(api, key, D, reserved["token"])
        assert call(f"{api}/{key}/media/{sha(D)}") == D
        # Expired reservations must be renewed before saving.
        reserved = reserve(api, key, [E])
        put(api, key, E, reserved["token"])
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("UPDATE media_reservations SET expires=0 WHERE token=?", (reserved["token"],))
        call(f"{api}/{key}?revision=2&token={reserved['token']}", json.dumps(withE).encode(), 409, method="PUT")
        reserve(api, key, [E], reserved["token"], 409)
        saved, uploaded = save(api, withE, blobs() + [E], key, 2)
        assert saved["revision"] == 3 and uploaded == []
    print("PASS media upload, reuse, digest and type checks, reservations, expiry and corrupt files")
    return key


def collection(home, key):
    with running(home) as base:
        api = base + "/api/projects"
        folder = Path(home) / "projects" / key / "media"
        storage = json.loads(call(f"{api}/{key}/storage"))
        assert storage["revisions"] == 3 and storage["media"] == 5 and storage["unused"] == []
        # An abandoned upload whose reservation expired is the only collectible file.
        stray = png(42)
        token = reserve(api, key, blobs() + [E, stray])["token"]
        put(api, key, stray, token)
        assert json.loads(call(f"{api}/{key}/storage"))["unused"] == []
        assert json.loads(call(f"{api}/{key}/media/collect?revision=3", b"", method="POST"))["removed"] == []
        # Between upload and save the reserved file survives, and the save then succeeds.
        data = json.loads(call(f"{api}/{key}"))
        data["assets"].append({"id": "R4", "label": "Stray", **image(stray)})
        saved = json.loads(call(f"{api}/{key}?revision=3&token={token}", json.dumps(data).encode(), method="PUT"))
        assert saved["revision"] == 4
        # Removing it from the next revision keeps it: an older revision still references it.
        data["assets"].pop()
        saved, _ = save(api, data, blobs() + [E], key, 4)
        assert json.loads(call(f"{api}/{key}/storage"))["unused"] == []
        abandoned = png(43)
        token = reserve(api, key, [abandoned])["token"]
        put(api, key, abandoned, token)
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("UPDATE media_reservations SET expires=0 WHERE token=?", (token,))
        storage = json.loads(call(f"{api}/{key}/storage"))
        assert storage["unused"] == [sha(abandoned)]
        call(f"{api}/{key}/media/collect?revision=4", b"", 409, method="POST")
        assert json.loads(call(f"{api}/{key}/media/collect?revision=5", b"", method="POST"))["removed"] == [sha(abandoned)]
        assert not (folder / sha(abandoned)).exists() and (folder / sha(stray)).exists()
        # Collection during publication waits for the project lock and sees the new revision's media.
        late = png(44)
        token = reserve(api, key, blobs() + [E, stray, late])["token"]
        put(api, key, late, token)
        data["assets"].append({"id": "R5", "label": "Late", **image(late)})
        # Collection started during publication waits for the project lock, then sees the new revision.
        store = studio.Projects(home)
        results, threads = {}, []
        original = studio.Projects.write

        def collect():
            try:
                results["collect"] = store.disk.collect(key, 6)
            except Exception as error:
                results["collect"] = error

        def slow_write(self, path, content):
            if path.name == "project.json" and "revisions" in path.parts:
                threads.append(threading.Thread(target=collect))
                threads[-1].start()
                time.sleep(.3)
                assert "collect" not in results, "collection ran during publication"
            return original(self, path, content)

        with patch.object(studio.Projects, "write", slow_write):
            results["save"] = store.save(json.dumps(data).encode(), studio.UUID(key), 5, token)
        threads[0].join(5)
        assert results["save"]["revision"] == 6 and results["collect"] == {"removed": []}
        assert (folder / sha(late)).exists()
    print("PASS collection keeps reserved, deduplicated and revision media; removes only abandoned files")


def projections(home, key):
    folder = Path(home) / "projects" / key
    with running(home) as base:
        api = base + "/api/projects"
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("INSERT INTO analysis_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                       ("run-1", "browser-key-1", 0, "fp-1", json.dumps({"provider": "fake", "model": "m"}),
                        json.dumps({"categories": ["character"]}), "complete", None, "0.01",
                        json.dumps({"records": [], "conflicts": [{"id": "C1", "reason": "Two coats"}]})))
            db.execute("INSERT INTO analysis_parts VALUES(?,?,?,?,?)", ("run-1", 0, "[]", json.dumps([{"field": "coat"}]), 1))
            db.execute("INSERT INTO analysis_parts VALUES(?,?,?,?,?)", ("run-1", 1, "[]", "[]", 0))
            for job, state, error in (("job-complete", "complete", None), ("job-failed", "failed", "Provider refused")):
                db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,remote,cost,error,profile,inputs)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (job, "browser-key-1", "F001", "scenes", "spicy", "seedream", 1, state, "s", "task-1", "0.04",
                            error, json.dumps({"provider": "spicy"}), json.dumps([sha(A)])))
            db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,cost,profile,inputs)
                       VALUES('job-other','another-key','F001','scenes','spicy','m',1,'complete','s','1','{}','[]')""")
        (Path(home) / "results").mkdir(exist_ok=True)
        (Path(home) / "results" / "job-complete.json").write_text(json.dumps(
            {"task": "scenes", "target": "F001", "cost": "0.04", "image": "data:image/png;base64,AAAA"}))
        data = json.loads(call(f"{api}/{key}"))
        saved, _ = save(api, data | {"title": "Projected"}, blobs() + [E, png(42), png(44)], key, 6)
        revision = saved["revision"]
    current = json.loads((folder / "project.json").read_bytes())
    assert current["title"] == "Projected"
    read = lambda path: json.loads((folder / path).read_text())
    s, ws = current["structure"], current["production"]
    assert read("manuscript/passages.json") == s["passages"]
    assert (folder / f"manuscript/revisions/{s['history'][0]['sha256']}.md").read_text() == s["history"][0]["text"]
    assert "text" not in json.dumps(read("manuscript/structure.json")["sources"])
    assert read("narrative/chapters.json") == s["chapters"] and read("narrative/scenes.json") == s["scenes"]
    assert [r["id"] for r in read("narrative/beats.json")] == ["BEAT001"]
    assert [r["id"] for r in read("narrative/anchors.json")] == ["ANC001"]
    assert [r["id"] for r in read("relationships/relationships.json")] == ["REL001"]
    assert [r["id"] for r in read("continuity/events.json")] == ["EVT001"]
    assert {f["record"] for f in read("continuity/states.json")} == {"CHAR001", "EVT001"}
    timeline = read("continuity/timeline.json")
    assert len(timeline) == sum(len(r["facts"]) for r in ws["records"])
    assert [f["start"] for f in timeline] == sorted(f["start"] for f in timeline)
    for rid, kind in (("CHAR001", "characters"), ("OUTFIT001", "wardrobes"), ("LOC001", "locations")):
        assert read(f"entities/{kind}/{rid}.json") == next(r for r in ws["records"] if r["id"] == rid)
    assert read("analysis/manifest.json") == [{"id": "run-1", "state": "complete", "revision": 0, "fingerprint": "fp-1",
                                              "error": None, "cost": "0.01", "done": 1, "total": 2}]
    assert read("analysis/configuration.json")["options"] == {"categories": ["character"]}
    assert read("analysis/checkpoints/run-1-00000.json")["facts"] == [{"field": "coat"}]
    assert read("analysis/checkpoints/run-1-00001.json")["done"] is False
    assert read("analysis/revisions/run-1.json")["conflicts"][0]["id"] == "C1"
    assert read("analysis/conflicts.json") == {"issues": ws["issues"], "runs": {"run-1": [{"id": "C1", "reason": "Two coats"}]}}
    assert read("analysis/overview.json")["open_issues"] == 1
    # The reference plan matches the browser's referencePlan().
    script = ("import {referencePlan} from './web/production.js';let s='';process.stdin.on('data',d=>s+=d);"
              "process.stdin.on('end',()=>{const x=JSON.parse(s);console.log(JSON.stringify(referencePlan(x.ws,x.assets)))})")
    js = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True, capture_output=True,
                        input=json.dumps({"ws": ws, "assets": current["assets"]}).encode()).stdout
    plan = read("production/reference-plan.json")
    assert plan == json.loads(js) and [n["id"] for n in plan["needs"]] == ["REQ-OUTFIT001", "REQ-CHAR001-FACE", "REQ-CHAR001-BUILD"]
    ref = read("references/R1.json")
    assert ref["sha256"] == sha(A) and ref["roles"] == ["Identity"] and ref["frames"] == ["F001"] and ref["records"] == ["CHAR001"]
    scene = read("scenes/F001/scene.json")
    assert "takes" not in scene and "prompt" not in scene and scene["master"] == image(C)
    assert (folder / "scenes/F001/prompt.md").read_text() == current["frames"][0]["prompt"]
    assert read("scenes/F001/takes/v2.json")["image"] == image(A)
    assert [json.loads(line)["action"] for line in (folder / "history/F001.jsonl").read_text().splitlines()] == ["select", "approve"]
    complete, failed = read("jobs/job-complete.json"), read("jobs/job-failed.json")
    assert complete["result"] == {"task": "scenes", "target": "F001", "cost": "0.04", "image": True, "text": False}
    assert failed["state"] == "failed" and failed["error"] == "Provider refused" and "result" not in failed
    assert not (folder / "jobs/job-other.json").exists() and "session" not in complete
    assert all(b"base64" not in p.read_bytes() for p in folder.rglob("*.json") if "revisions" not in p.parts[-3:-1])
    # A stale or edited root copy cannot change the published project.
    (folder / "project.json").write_text(json.dumps(dict(current, title="Tampered")))
    with running(home) as base:
        assert json.loads(call(f"{base}/api/projects/{key}"))["title"] == "Projected"
    print("PASS projections: manuscript, analysis checkpoints and conflicts, entities, continuity, narrative, "
          "reference plan, references, scenes, history and jobs")
    return revision


def external_edits(home, key, revision):
    folder = Path(home) / "projects" / key
    prompt = folder / "scenes/F001/prompt.md"
    # The root copy edited in the previous step is reported, not overwritten, on startup.
    prompt.write_text("Edited by an outside assistant before restart.")
    (folder / "scenes/F001/notes-from-agent.md").write_text("New file")
    (folder / "scenes/F002/scene.json").unlink()
    with running(home) as base:
        api = base + "/api/projects"
        conflicts = {c["path"]: c["change"] for c in json.loads(call(f"{api}/{key}/storage"))["conflicts"]}
        assert conflicts == {"project.json": "edited", "scenes/F001/prompt.md": "edited",
                             "scenes/F001/notes-from-agent.md": "added", "scenes/F002/scene.json": "deleted"}, conflicts
        assert prompt.read_text() == "Edited by an outside assistant before restart."
        assert not (folder / "scenes/F002/scene.json").exists()
        assert json.loads((folder / "project.json").read_bytes())["title"] == "Tampered"
        data = json.loads(call(f"{api}/{key}"))
        data["frames"][0]["prompt"] = "Studio's newer prompt"
        save(api, data, blobs() + [E, png(42), png(44)], key, revision)
        assert prompt.read_text() == "Edited by an outside assistant before restart."
        assert "scenes/F001/prompt.md" in {c["path"] for c in json.loads(call(f"{api}/{key}/storage"))["conflicts"]}
        # Putting back the bytes Studio wrote clears that conflict on the next save. A deletion stays reported.
        prompt.write_text(project()["frames"][0]["prompt"])
        (folder / "project.json").unlink()
        data["frames"][0]["prompt"] = "Studio again"
        save(api, data, blobs() + [E, png(42), png(44)], key, revision + 1)
        assert prompt.read_text() == "Studio again"
        conflicts = {c["path"]: c["change"] for c in json.loads(call(f"{api}/{key}/storage"))["conflicts"]}
        assert "scenes/F001/prompt.md" not in conflicts and conflicts["project.json"] == "deleted"
        assert not (folder / "project.json").exists()
    # Race: an external writer replaces the file between Studio's check and its replacement.
    store = studio.Projects(home)
    real = studio_disk.Disk.hold

    def racing(self, root, target, baseline):
        if target.name == "prompt.md":
            target.write_text("Written during publication")
        return real(self, root, target, baseline)

    data["frames"][0]["prompt"] = "Studio third"
    every = [{"sha256": sha(b), "bytes": len(b)} for b in blobs() + [E, png(42), png(44)]]
    token = store.disk.reserve(studio.UUID(key), every)["token"]
    with patch.object(studio_disk.Disk, "hold", racing):
        store.save(json.dumps(data).encode(), studio.UUID(key), revision + 2, token)
    assert prompt.read_text() == "Written during publication"
    with closing_db(home) as db:
        assert db.execute("SELECT change FROM projection_conflicts WHERE path='scenes/F001/prompt.md'").fetchone()[0] == "edited"
    print("PASS external edits before restart, before save and during publication are kept and reported")


def interruptions(home, key):
    data = json.loads(studio.Projects(home).read(studio.UUID(key))[1])
    revision = studio.Projects(home).list()[0]["revision"]
    folder = Path(home) / "projects" / key
    data["title"] = data["frames"][0]["title"] = "Interrupted"
    raw = json.dumps(data).encode()
    scene = lambda: json.loads((folder / "scenes/F001/scene.json").read_bytes())["title"]
    store = studio.Projects(home)
    # After media and revision are written but before SQLite publishes.
    every = [{"sha256": i["sha256"], "bytes": i["bytes"]} for i in studio_disk.images(data) if "src" not in i and "sha256" in i]
    reserve_all = lambda: store.disk.reserve(studio.UUID(key), every)["token"]
    with patch.object(studio_disk.Disk, "remember", side_effect=OSError("stop")):
        try:
            store.save(raw, studio.UUID(key), revision, reserve_all())
        except OSError:
            pass
        else:
            raise AssertionError("interruption missing")
    assert json.loads(store.read(studio.UUID(key))[1])["title"] != "Interrupted"
    # After the revision file is written but before SQLite publishes it.
    with patch.object(studio.Projects, "write", side_effect=OSError("stop")):
        try:
            store.save(raw, studio.UUID(key), revision, reserve_all())
        except OSError:
            pass
    assert json.loads(store.read(studio.UUID(key))[1])["title"] != "Interrupted"
    # After publishing but before projections.
    with patch.object(studio_disk.Disk, "project", side_effect=OSError("stop")):
        assert store.save(raw, studio.UUID(key), revision, reserve_all())["revision"] == revision + 1
    assert scene() != "Interrupted"
    with running(home) as base:
        assert json.loads(call(f"{base}/api/projects/{key}"))["title"] == "Interrupted"
    assert scene() == "Interrupted"
    # An unusual older project cannot stop startup or fail a save that already published.
    with patch.object(studio_disk, "build", side_effect=TypeError("odd field")):
        with running(home) as base:
            assert json.loads(call(f"{base}/api/projects/{key}"))["title"] == "Interrupted"
        assert store.save(json.dumps(dict(data, title="Odd")).encode(), studio.UUID(key), revision + 1,
                          reserve_all())["revision"] == revision + 2
    print("PASS interrupted saves keep the published revision; restart regenerates projections")


class closing_db:
    def __init__(self, home):
        self.db = sqlite3.connect(Path(home) / "studio.sqlite3")

    def __enter__(self):
        return self.db

    def __exit__(self, *args):
        self.db.close()


def legacy_svg(home):
    """Existing snapshots keep SVG embedded byte for byte. Digest references to them need no media file."""
    with running(home) as base:
        api = base + "/api/projects"
        demo = json.loads((ROOT / "web" / "example.json").read_bytes())
        svg = demo["assets"][0]["src"]
        payload = base64.b64decode(svg.split(",", 1)[1])
        demo["assets"][0].update(sha256=sha(payload), type="image/svg+xml")
        demo["frames"][1]["master"] = {"sha256": sha(payload), "type": "image/svg+xml", "bytes": len(payload)}
        saved = json.loads(call(api, json.dumps(demo).encode(), 201))
        assert json.loads(call(f"{api}/{saved['id']}"))["assets"][0]["src"] == svg
        bad = json.loads(json.dumps(demo))
        bad["assets"][0]["sha256"] = "0" * 64
        call(api, json.dumps(bad).encode(), 422)
        token = reserve(api, saved["id"], [A])["token"]
        put(api, saved["id"], SVG, token, 415, kind="image/svg+xml", digest=sha(SVG))
    print("PASS legacy SVG stays embedded; new SVG uploads are refused")


def review_fixes(home):
    """Malformed records, mismatched metadata, unchanged saves, older projects and interrupted refreshes."""
    with running(home) as base:
        api = base + "/api/projects"
        data = project()
        data["key"] = "review-key"
        saved, _ = save(api, data, blobs())
        key = saved["id"]
        token = lambda: reserve(api, key, blobs())["token"]
        for bad in ({"sha256": "not-hex", "type": "image/png", "bytes": 1}, {"src": 7}):
            broken = dict(data, assets=data["assets"] + [{"id": "RX", **bad}])
            call(f"{api}/{key}?revision=1&token={token()}", json.dumps(broken).encode(), 422, method="PUT")
        for field, value in (("bytes", len(A) + 1), ("type", "image/jpeg")):
            wrong = json.loads(json.dumps(data))
            wrong["frames"][0]["takes"][1]["image"][field] = value  # a repeated reference to A
            call(f"{api}/{key}?revision=1&token={token()}", json.dumps(wrong).encode(), 422, method="PUT")
        # Saving an unchanged snapshot keeps the revision but refreshes jobs that changed on the server.
        with closing_db(home) as db, db:
            db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,profile,inputs,error)
                       VALUES('job-late','review-key','F001','scenes','spicy','m',2,'failed','s','{}','[]','Refused')""")
        again, _ = save(api, data, blobs(), key, 1)
        assert again["revision"] == 1
        assert json.loads((Path(home) / "projects" / key / "jobs/job-late.json").read_text())["state"] == "failed"
    # A project saved before Phase 1B has no recorded browser key. Startup recovers it from its revisions.
    store = studio.Projects(home)
    old = dict(project(), key="pre-1b-key", assets=[], frames=[], storyboard={})
    raw = json.dumps(old).encode()
    legacy = "00000000-0000-4000-8000-0000000000aa"
    store.write(store.folder(legacy) / "revisions" / sha(raw) / "project.json", raw)
    with closing_db(home) as db, db:
        db.execute("INSERT INTO projects VALUES (?,?,?,?)", (legacy, "Before 1B", 1, sha(raw)))
        db.execute("""INSERT INTO jobs(id,project,target,task,provider,model,created,state,session,profile,inputs)
                   VALUES('job-old','pre-1b-key','F001','scenes','spicy','m',1,'complete','s','{}','[]')""")
    with running(home):
        pass
    assert (store.folder(legacy) / "jobs/job-old.json").exists()
    # A refresh interrupted after some files were replaced resumes on restart without calling them conflicts.
    data["frames"][0]["prompt"] = "Changed before the interruption"
    data["frames"][1]["prompt"] = "Also changed"
    written = []
    real = studio_disk.Disk.replace

    def stop_after_one(self, root, target, content, baseline):
        if written:
            raise OSError("server stopped")
        written.append(target)
        return real(self, root, target, content, baseline)

    tok = store.disk.reserve(studio.UUID(key), [{"sha256": sha(b), "bytes": len(b)} for b in blobs()])["token"]
    with patch.object(studio_disk.Disk, "replace", stop_after_one):
        assert store.save(json.dumps(data).encode(), studio.UUID(key), 1, tok)["revision"] == 2
    assert len(written) == 1
    with running(home) as base:
        conflicts = json.loads(call(f"{base}/api/projects/{key}/storage"))["conflicts"]
    assert conflicts == [], conflicts
    folder = store.folder(key)
    assert (folder / "scenes/F001/prompt.md").read_text() == "Changed before the interruption"
    assert (folder / "scenes/F002/prompt.md").read_text() == "Also changed"
    print("PASS review fixes: malformed records, metadata checks, unchanged-save refresh, key backfill, resumed refresh")


def pack_style():
    """A `studio.py pack` file without --cache lists images by digest with a Drive ID and no bytes."""
    data = project()
    data["key"] = "pack-key"
    absent = png(55)
    data["assets"].append({"id": "RD", "label": "Drive only", "sha256": sha(absent), "drive": "1AbC-d_e", "bytes": str(len(absent))})
    data["frames"][1]["master"] = {"sha256": sha(absent), "drive": "1AbC-d_e", "type": "image/png", "bytes": len(absent)}
    # A Drive-linked repeat of a stored image is not checked against its file.
    data["frames"][1]["takes"] = [{"version": "v1", "image": {"sha256": sha(A), "drive": "2xY", "bytes": 1}}]
    return data, absent


def drive_links(home):
    with running(home) as base:
        api = base + "/api/projects"
        data, absent = pack_style()
        saved, uploaded = save(api, data, blobs())
        assert sha(absent) not in uploaded
        assert not (Path(home) / "projects" / saved["id"] / "media" / sha(absent)).exists()
        # Without its Drive ID the same record needs a media file and a raster type.
        del data["assets"][-1]["drive"]
        reserved = reserve(api, saved["id"], blobs())
        call(f"{api}/{saved['id']}?revision=1&token={reserved['token']}", json.dumps(data).encode(), 422, method="PUT")
    print("PASS Drive-linked images publish without media files")


def deletion(home):
    """Delete a disk project: revision and job guards, folder and records removed, old links refused, crash sweep."""
    with running(home) as base:
        api = base + "/api/projects"
        first, _ = save(api, project(), blobs())
        key = first["id"]
        second, _ = save(api, dict(project(), title="Renamed"), blobs(), key, first["revision"])
        assert second["revision"] == 2
        other, _ = save(api, dict(project(), title="Kept", key="browser-key-2"), blobs())
        store = studio.Projects(home)
        folder = store.folder(key)
        (folder / "notes-from-outside.md").write_text("synthetic")
        assert (folder / "media").is_dir() and (folder / "scenes").is_dir()
        call(f"{api}/{key}?revision=1", status=409, method="DELETE")
        db = sqlite3.connect(Path(home) / "studio.sqlite3")
        with db:
            db.execute("INSERT INTO jobs(id,project,state) VALUES ('job-open','browser-key-1','paused')")
        assert b"jobs in Queue" in call(f"{api}/{key}?revision=2", status=409, method="DELETE")
        with db:
            db.execute("UPDATE jobs SET state='complete' WHERE id='job-open'")
            db.execute("INSERT INTO assistant_runs VALUES (?,?,?,?,?)", (key, "run-1", "t", "running", "{}"))
        assert b"Assistant" in call(f"{api}/{key}?revision=2", status=409, method="DELETE")
        with db:
            db.execute("UPDATE assistant_runs SET state='applied' WHERE project=?", (key,))
        assert folder.is_dir()
        assert json.loads(call(f"{api}/{key}?revision=2", method="DELETE")) == {"id": key, "deleted": True}
        assert not folder.exists() and not any((Path(home) / "deleting").iterdir())
        assert [p["id"] for p in json.loads(call(api))] == [other["id"]]
        call(f"{api}/{key}", status=404)
        call(f"{api}/{key}?revision=2", project_raw := json.dumps(project()).encode(), 404, method="PUT")
        assert b"was deleted" in call(f"{api}/{key}/media/missing", json.dumps({"media": []}).encode(), 410)
        call(f"{api}?staging={key}", project_raw, 409)
        assert not folder.exists()
        for table in ("projection_files", "project_keys", "media_verified", "key_scans", "assistant_runs"):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE project=?", (key,)).fetchone(), table
        assert db.execute("SELECT state FROM jobs WHERE id='job-open'").fetchone() == ("complete",)
        # The other project is untouched and still opens with its images.
        assert json.loads(call(f"{api}/{other['id']}"))["title"] == "Kept"
        assert (store.folder(other["id"]) / "media" / sha(A)).is_file()
        # A crash after the SQLite commit leaves the folder. The next start removes it.
        doomed, _ = save(api, dict(project(), title="Doomed", key="browser-key-3"), blobs())
        with patch.object(studio.Projects, "remove", side_effect=OSError("power cut")):
            call(f"{api}/{doomed['id']}?revision=1", method="DELETE")
        assert store.folder(doomed["id"]).is_dir()
        assert db.execute("SELECT done FROM deleted_projects WHERE id=?", (doomed["id"],)).fetchone() == (0,)
    studio.Projects(home)
    assert not store.folder(doomed["id"]).exists()
    assert db.execute("SELECT done FROM deleted_projects WHERE id=?", (doomed["id"],)).fetchone() == (1,)
    db.close()
    print("PASS disk project deletion: revision and job guards, records and folder removed, old links refused, sweep")


def check():
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, VNS_KEY_FILE=str(Path(home) / "k")):
        key = media_and_reservations(home)
        collection(home, key)
        revision = projections(home, key)
        external_edits(home, key, revision)
        interruptions(home, key)
        legacy_svg(home)
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, VNS_KEY_FILE=str(Path(home) / "k")):
        review_fixes(home)
        drive_links(home)
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, VNS_KEY_FILE=str(Path(home) / "k")):
        deletion(home)


def browser_check():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as home, running(home) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        errors = []

        def page(width=360):
            t = browser.new_page(viewport={"width": width, "height": 800})
            t.set_default_timeout(8000)
            t.on("pageerror", lambda e: errors.append(str(e)))
            t.goto(base + "/#studio=" + backend.TOKEN)
            return t

        click = lambda t, name: t.get_by_role("button", name=name, exact=True).first.click()
        api = base + "/api/projects"
        # A legacy revision written by an earlier server: raster images embedded as data URLs.
        legacy = json.loads((ROOT / "web" / "example.json").read_bytes())
        legacy["title"] = "Legacy raster"
        legacy["assets"].append({"id": "Portrait", "label": "Portrait", "src": "data:image/png;base64," + base64.b64encode(A).decode()})
        legacy["frames"][1]["takes"].append({"version": "v2", "image": {"src": "data:image/png;base64," + base64.b64encode(B).decode()}})
        store = studio.Projects(home)
        raw = json.dumps(legacy).encode()
        key = "00000000-0000-4000-8000-000000000001"
        store.write(store.folder(key) / "revisions" / sha(raw) / "project.json", raw)
        with closing_db(home) as db, db:
            db.execute("INSERT INTO projects VALUES (?,?,?,?)", (key, legacy["title"], 1, sha(raw)))
        t = page()
        t.locator("summary").click()
        click(t, "List disk projects")
        click(t, "Open copy")
        expect(t.locator("h1")).to_have_text("Storyboard")
        click(t, "Settings")
        click(t, "Save revision")
        expect(t.locator("output")).to_contain_text("revision 2")
        current = json.loads(call(f"{api}/{key}"))
        assert b"image/png;base64" not in json.dumps(current).encode()
        assert current["assets"][0]["src"] == legacy["assets"][0]["src"], "SVG changed"
        assert current["frames"][1]["master"].get("src") == legacy["frames"][1]["master"]["src"], "SVG take changed"
        assert {current["assets"][1]["sha256"], current["frames"][1]["takes"][1]["image"]["sha256"]} == {sha(A), sha(B)}
        assert call(f"{api}/{key}/media/{sha(A)}") == A
        # Unchanged media is not uploaded again on the next save.
        uploads = []
        t.on("request", lambda r: uploads.append(r.url) if r.method == "PUT" and "/media/" in r.url else None)
        t.select_option("#provider", "Manual")
        click(t, "Save revision")
        expect(t.locator("output")).to_contain_text("revision 3")
        assert uploads == []
        # Storage: list first, delete only on the second tap.
        stray = png(77)
        token = reserve(api, key, [stray])["token"]
        put(api, key, stray, token)
        with closing_db(home) as db, db:
            db.execute("UPDATE media_reservations SET expires=0")
        click(t, "Check disk storage")
        expect(t.locator("#diskStorage")).to_contain_text("3 revisions · 3 image files")
        click(t, "Remove unused media")
        expect(t.locator("#diskStorage")).to_contain_text("1 unused file")
        assert (store.folder(key) / "media" / sha(stray)).exists()
        click(t, "Delete 1 unused file")
        expect(t.locator("output")).to_contain_text("Removed 1 unused file")
        assert not (store.folder(key) / "media" / sha(stray)).exists()
        for width in (320, 360, 390, 412):
            t.set_viewport_size({"width": width, "height": 800})
            assert not t.evaluate("document.documentElement.scrollWidth>innerWidth"), width
        # A second device opens the copy: text first, then the images download into IndexedDB.
        u = page()
        # Downloads fail on this device, so a portable export must refuse rather than drop images.
        u.route("**/api/projects/*/media/*", lambda r: r.abort() if r.request.method == "GET" else r.continue_())
        u.locator("summary").click()
        click(u, "List disk projects")
        u.get_by_role("button", name="Open copy").first.click()
        expect(u.locator("h1")).to_have_text("Storyboard")
        expect(u.locator("output")).to_contain_text("could not be downloaded")
        click(u, "Settings")
        click(u, "Export project")
        expect(u.locator("output")).to_contain_text("Some images are not on this device yet")
        u.unroute("**/api/projects/*/media/*")
        u.goto(base + "/#studio=" + backend.TOKEN)
        u.locator("summary").click()
        click(u, "List disk projects")
        u.get_by_role("button", name="Open copy").first.click()
        expect(u.locator("h1")).to_have_text("Storyboard")
        click(u, "Storyboard")
        u.wait_for_function("""async()=>{const db=await new Promise(r=>{const q=indexedDB.open('vn-studio-v1');q.onsuccess=()=>r(q.result)})
            const n=await new Promise(r=>{const q=db.transaction('media').objectStore('media').count();q.onsuccess=()=>r(q.result)})
            return n>=3}""")
        # Restore a standalone snapshot on an empty device: absent, corrupt, then matching media.
        snapshot = (store.folder(key) / "project.json").read_bytes()
        fresh = browser.new_context(viewport={"width": 320, "height": 800}).new_page()
        fresh.on("pageerror", lambda e: errors.append(str(e)))
        fresh.goto(base + "/")
        files = lambda *extra: [dict(name="project.json", mimeType="application/json", buffer=snapshot), *extra]
        media = lambda blob, data=None: dict(name=sha(blob), mimeType="", buffer=data or blob)
        fresh.set_input_files("input[data-file=import]", files())
        expect(fresh.locator("output")).to_contain_text("2 image files are missing and 0 are damaged")
        fresh.set_input_files("input[data-file=import]", files(media(A)))
        expect(fresh.locator("output")).to_contain_text("1 image file is missing and 0 are damaged")
        fresh.set_input_files("input[data-file=import]", files(media(A), media(B, B[:-1] + b"x")))
        expect(fresh.locator("output")).to_contain_text("0 image files are missing and 1 is damaged")
        assert fresh.evaluate("""async()=>{const db=await new Promise(r=>{const q=indexedDB.open('vn-studio-v1');q.onsuccess=()=>r(q.result)})
            return await new Promise(r=>{const q=db.transaction('projects').objectStore('projects').count();q.onsuccess=()=>r(q.result)})}""") == 0
        fresh.set_input_files("input[data-file=import]", files(media(A), media(B)))
        expect(fresh.locator("h1")).to_have_text("Storyboard")
        fresh.get_by_role("button", name="Reader", exact=True).first.click()
        expect(fresh.locator(".reader img.shot")).to_have_count(1)
        overflow = fresh.evaluate("document.documentElement.scrollWidth>innerWidth")
        assert not overflow
        # A pack file without --cache restores alone: Drive-linked images need no files.
        pack, absent = pack_style()
        pack["title"] = "Pack metadata"
        del pack["storyboard"]  # The synthetic retired frame is not a full plan.
        for n, record in enumerate(x for x in studio_disk.images(pack) if "drive" not in x):
            record["drive"] = f"drive{n}"  # pack gives every image its Drive ID
        packed = json.dumps(pack).encode()
        v = page()
        v.set_input_files("input[data-file=import]", [dict(name="pack.json", mimeType="application/json", buffer=packed)])
        expect(v.locator("h1")).to_have_text("Storyboard")
        click(v, "Settings")
        with v.expect_download() as download:
            click(v, "Export project")
        exported = json.loads(Path(download.value.path()).read_bytes())
        assert [a for a in exported["assets"] if a["id"] == "RD"][0].get("drive") == "1AbC-d_e"
        click(v, "Save to disk")
        expect(v.locator("output")).to_contain_text("Saved to disk")
        saved = [p for p in json.loads(call(api)) if p["title"] == "Pack metadata"]
        assert len(saved) == 1, saved
        assert not (store.folder(saved[0]["id"]) / "media" / sha(absent)).exists()
        assert not errors, errors
        browser.close()
    print("PASS legacy raster extraction, SVG preserved, no re-upload, two-tap removal, image download, "
          "snapshot restore with media files")


if __name__ == "__main__":
    check()
    if "--browser" in sys.argv:
        browser_check()
