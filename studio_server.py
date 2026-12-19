"""Local-only Studio snapshots. Start with python studio_server.py."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import threading
from typing import Literal
from uuid import UUID, uuid4

from studio_settings import Preferences
from studio_jobs import RESERVED, install_jobs
from studio_batches import lifespan
from studio_disk import Disk, MEDIA_LIMIT
import studio_external as external
import studio_assistant

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

ROOT = Path(__file__).resolve().parent
LIMIT = 128 * 1024 * 1024


def invalid_number(value):
    raise ValueError(value)


VERSION = re.compile(r"v[1-9][0-9]{0,6}")
SHA = re.compile(r"[0-9a-f]{64}")
IMAGE_PROVIDERS = {"spicy", "nano", "openai", "xai", "custom_image"}
PROMPT_SOURCES = {"manual", "brief", "rewrite"}
ASPECTS = {"1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "4:5", "5:4", "21:9"}


def check_input(item):
    """Exactly one source: a legacy asset ID or an earlier frame's selected take."""
    if not isinstance(item, dict) or (item.get("asset") is None) == (item.get("previous") is None):
        raise ValueError
    if item.get("asset") is not None and not (isinstance(item["asset"], str) and item["asset"]):
        raise ValueError
    previous = item.get("previous")
    if previous is not None:
        if not (isinstance(previous, dict) and isinstance(previous.get("frame"), str) and previous["frame"]
                and VERSION.fullmatch(str(previous.get("version"))) and SHA.fullmatch(str(previous.get("digest")))):
            raise ValueError
    for field, kind in (("slot", int), ("role", str)):
        if item.get(field) is not None and (not isinstance(item[field], kind) or isinstance(item[field], bool)):
            raise ValueError


def check_frame(frame):
    """Phase 6 frame fields mirror web/scenes.js validateFrame."""
    for item in frame["inputs"]:
        check_input(item)
    source = frame.get("prompt_source")
    if source is not None and not (isinstance(source, dict) and source.get("provenance") in PROMPT_SOURCES
                                   and type(source.get("version")) is int and source["version"] >= 0):
        raise ValueError
    prompts = frame.get("prompts")
    if prompts is not None and not (isinstance(prompts, list) and all(
            isinstance(x, dict) and isinstance(x.get("text"), str) and x.get("provenance") in PROMPT_SOURCES
            and type(x.get("version")) is int for x in prompts)):
        raise ValueError
    render = frame.get("render")
    if render is not None:
        if not isinstance(render, dict) or set(render) - {"provider", "model", "aspect", "resolution", "options"}:
            raise ValueError
        if render.get("provider") is not None and render["provider"] not in IMAGE_PROVIDERS:
            raise ValueError
        if render.get("aspect") is not None and render["aspect"] not in ASPECTS:
            raise ValueError
        if render.get("resolution") is not None and render["resolution"] not in ("1k", "2k", "3k", "4k"):
            raise ValueError
        if render.get("model") is not None and not isinstance(render["model"], str):
            raise ValueError
        options = render.get("options")
        if options is not None and not (isinstance(options, dict) and len(options) <= 12 and all(
                isinstance(k, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,39}", k) and k not in RESERVED
                and isinstance(v, (str, bool, int, float)) and not (isinstance(v, str) and len(v) > 200)
                for k, v in options.items())):
            raise ValueError
    review = frame.get("review")
    if review is not None and not (isinstance(review, list) and all(isinstance(x, str) for x in review)):
        raise ValueError
    if frame.get("locked") is not None and not isinstance(frame["locked"], bool):
        raise ValueError
    for take in frame.get("takes") or []:
        if take.get("inputs") is not None and not isinstance(take["inputs"], list):
            raise ValueError
        if take.get("prompt") is not None and not (isinstance(take["prompt"], dict) and type(take["prompt"].get("version")) is int):
            raise ValueError
    if frame.get("merged") is not None and not isinstance(frame["merged"], list):
        raise ValueError
    for key in ("sourceStart", "sourceEnd"):
        if frame.get(key) is not None and not (type(frame[key]) is int and frame[key] >= 0):
            raise ValueError


def validate(raw):
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=invalid_number)
        if not isinstance(data, dict) or data.get("format") != "vns/1":
            raise ValueError
        if not all(isinstance(data[k], str) for k in ("title", "manuscript")):
            raise ValueError
        if not isinstance(data["queue"], list):
            raise ValueError
        for key in ("assets", "frames"):
            rows = data[key]
            if not isinstance(rows, list):
                raise ValueError
            ids = [row["id"] for row in rows]
            if not all(isinstance(k, str) and k for k in ids) or len(set(ids)) != len(ids):
                raise ValueError
        for frame in data["frames"]:
            if not all(isinstance(frame[k], list) for k in ("source_lines", "inputs")):
                raise ValueError
            # Mirror the browser's nullish defaults without accepting other falsey values.
            for field in ("prompt", "notes"):
                if frame.get(field) is not None and not isinstance(frame[field], str):
                    raise ValueError
            takes = frame.get("takes")
            if takes is not None and (not isinstance(takes, list) or
                                      not all(isinstance(t["image"], dict) for t in takes)):
                raise ValueError
            check_frame(frame)
        data["title"].encode()
        data["manuscript"].encode()
        return data
    except (ValueError, TypeError, KeyError, RecursionError):
        raise HTTPException(422, "Expected a valid Studio vns/1 export.") from None


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# Jobs that may still write to a project or charge for it.
OPEN_JOBS = "'queued','running','paused','unknown','interrupted','recoverable'"
# Server records that belong to one disk project, keyed by its id.
PROJECT_TABLES = {"media_reservations", "project_keys", "media_verified", "integrity_cache", "projection_text",
                  "projection_files", "projection_intents", "key_scans", "projection_conflicts", "assistant_inverse",
                  "assistant_runs", "assistant_ids", "assistant_history", "assistant_batches", "skill_updates",
                  "template_files"}


class Projects:
    """SQLite publishes a revision only after its immutable file is complete."""

    def __init__(self, home):
        self.home = Path(home).expanduser().resolve()
        if self.home.is_relative_to(ROOT):
            raise ValueError("Choose a private Studio home outside the repository.")
        ancestor = self.home
        while not ancestor.exists():
            ancestor = ancestor.parent
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = self.home
        while directory != ancestor:
            directory = directory.parent
            sync_directory(directory)
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, title TEXT, revision INTEGER, digest TEXT)""")
            # Deleted ids stay recorded so an old link cannot recreate the folder. done=0 marks files still to remove.
            db.execute("CREATE TABLE IF NOT EXISTS deleted_projects(id TEXT PRIMARY KEY, done INTEGER NOT NULL DEFAULT 0)")
        self.locks, self.guard = {}, threading.Lock()
        self.disk = Disk(self)
        self.sweep()

    def lock(self, key):
        """One lock per project for reservation, upload, collection, projection and the final save."""
        with self.guard:
            return self.locks.setdefault(str(key), threading.RLock())

    def sync(self, directory):
        for path in (directory, *directory.parents):
            sync_directory(path)
            if path == self.home:
                break

    def connect(self):
        return sqlite3.connect(self.home / "studio.sqlite3", timeout=10)

    def list(self):
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT id,title,revision FROM projects ORDER BY title COLLATE NOCASE,id")]

    def folder(self, key):
        return self.home / "projects" / str(key)

    def delete(self, key, expected):
        """Remove a disk project: its revisions, media, projections and the files added to its folder.

        SQLite commits the removal with a tombstone first. The folder is then renamed out of projects/
        and removed. Startup finishes any removal a crash interrupted. The id stays recorded so a browser
        still linked to it cannot recreate the folder. Job history stays.
        """
        key = str(key)
        with self.lock(key):
            with closing(self.connect()) as db:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    rev, _ = self.current(db, key)
                    if expected != rev:
                        raise HTTPException(409, "Disk copy changed. List disk projects again before deleting.")
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    keys = [key, *(r[0] for r in db.execute("SELECT key FROM project_keys WHERE project=?", (key,)))]
                    marks = ",".join("?" * len(keys))
                    linked = "OR id IN (SELECT id FROM pending_images WHERE disk=?)" if "pending_images" in tables else ""
                    if "jobs" in tables and db.execute(
                            f"SELECT 1 FROM jobs WHERE state IN ({OPEN_JOBS}) AND (project IN ({marks}) {linked})",
                            (*keys, key) if linked else keys).fetchone():
                        raise HTTPException(409, "Finish or cancel this project's jobs in Queue before deleting it.")
                    if "assistant_runs" in tables and db.execute(
                            "SELECT 1 FROM assistant_runs WHERE project=? AND state='running'", (key,)).fetchone():
                        raise HTTPException(409, "Stop the Assistant request on this project before deleting it.")
                    db.execute("INSERT OR REPLACE INTO deleted_projects VALUES (?,0)", (key,))
                    db.execute("DELETE FROM projects WHERE id=?", (key,))
                    for table in PROJECT_TABLES & tables:
                        db.execute(f"DELETE FROM {table} WHERE project=?", (key,))
            try:
                self.remove(key)
            except OSError:
                # Committed. The next startup finishes removing the files.
                pass
        return {"id": key, "deleted": True}

    def remove(self, key):
        folder = self.folder(key)
        trash = self.home / "deleting" / (key + "." + uuid4().hex)
        if folder.is_dir() and not folder.is_symlink():
            trash.parent.mkdir(mode=0o700, exist_ok=True)
            os.replace(folder, trash)
            self.sync(folder.parent)
        for leftover in (self.home / "deleting").glob(key + ".*"):
            shutil.rmtree(leftover)
        with closing(self.connect()) as db, db:
            db.execute("UPDATE deleted_projects SET done=1 WHERE id=?", (key,))

    def sweep(self):
        """Finish deletions interrupted after their SQLite commit."""
        with closing(self.connect()) as db:
            pending = [r[0] for r in db.execute("SELECT id FROM deleted_projects WHERE done=0")]
        for key in pending:
            try:
                self.remove(key)
            except OSError:
                continue

    @staticmethod
    def current(db, key):
        row = db.execute("SELECT revision,digest FROM projects WHERE id=?", (str(key),)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown project.")
        return row

    def read(self, key):
        with closing(self.connect()) as db:
            rev, digest = self.current(db, key)
        path = self.folder(key) / "revisions" / digest / "project.json"
        try:
            with external.regular(path) as stream:
                content = stream.read(LIMIT + 1)
        except OSError:
            content = None
        if content is None or hashlib.sha256(content).hexdigest() != digest:
            raise HTTPException(409, "Disk revision missing or modified. Save a separate copy.")
        return rev, content

    def write(self, path, content):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = path.with_name(uuid4().hex + ".tmp")
        try:
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
            # Persist the rename and each directory entry up to the private home.
            # Include existing parents in case a previous attempt failed mid-sync.
            for directory in path.parents:
                sync_directory(directory)
                if directory == self.home:
                    break
        finally:
            temp.unlink(missing_ok=True)

    def save(self, raw, key=None, expected=None, token=None, staging=None, guard=None, audit=None):
        """Publish a revision. Media first, then the revision file, then SQLite, then projections."""
        data = validate(raw)
        digest = hashlib.sha256(raw).hexdigest()
        new = key is None
        key = staging or key or uuid4()
        with self.lock(key):
            with closing(self.connect()) as db:
                try:
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        if new:
                            rev = 0
                            if db.execute("SELECT 1 FROM projects WHERE id=? UNION SELECT 1 FROM deleted_projects WHERE id=?",
                                          (str(key), str(key))).fetchone():
                                raise HTTPException(409, "Choose a new staging key.")
                        else:
                            rev, current = self.current(db, key)
                            self.read(key)
                            if expected != rev:
                                raise HTTPException(409, "Disk copy changed. Reopen it or save a separate copy.")
                        self.disk.verify(db, key, data, token)
                        self.disk.remember(db, key, data)
                        if guard:
                            guard()
                        if not new and digest == current:
                            # Unchanged revision. Still refresh projections below: jobs and analysis may have moved on.
                            self.disk.release(db, token)
                            result = {"id": str(key), "revision": rev}
                        else:
                            if new:
                                self.write(self.folder(key) / "manuscript/original.md", data["manuscript"].encode())
                            path = self.folder(key) / "revisions" / digest / "project.json"
                            self.write(path, raw)
                            if guard:
                                guard()
                            db.execute("INSERT OR REPLACE INTO projects VALUES (?,?,?,?)",
                                       (str(key), data["title"], rev + 1, digest))
                            db.execute("INSERT OR IGNORE INTO key_scans VALUES (?,?)", (str(key), digest))
                            self.disk.release(db, token)
                            result = {"id": str(key), "revision": rev + 1}
                        if audit:
                            audit(db, result)
                except HTTPException:
                    # An aborted save gives up its reservation. A retry reserves again.
                    with db:
                        self.disk.release(db, token)
                    raise
            if guard:
                return result
            try:
                self.disk.project(key)
            except Exception:
                # Published. Startup and the next save regenerate projections.
                pass
        return result


async def image(request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MEDIA_LIMIT:
            raise HTTPException(413, "Use images up to 25 MB.")
        raw.extend(chunk)
    return bytes(raw)


async def body(request, limit=LIMIT):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Expected JSON.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > min(limit, LIMIT):
            raise HTTPException(413, "Settings too large." if limit < LIMIT else "Snapshot exceeds 128 MiB. Use Export project instead.")
        raw.extend(chunk)
    return raw


def create_app(home, token, port):
    store = Projects(home)
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def local(request, call_next):
        host = request.headers.get("host")
        if host not in hosts or request.headers.get("origin", f"http://{host}") != f"http://{host}":
            return Response(status_code=403)
        if request.url.path.startswith("/api/"):
            auth = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(auth, ("Bearer " + token).encode()):
                return JSONResponse({"detail": "Open the latest startup link to reconnect."}, 401)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    with closing(store.connect()) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS library_identity(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO library_identity SELECT ? WHERE NOT EXISTS (SELECT 1 FROM library_identity)", (uuid4().hex,))
        library = db.execute("SELECT id FROM library_identity").fetchone()[0]

    @app.get("/api/status")
    def status():
        return {"version": 1, "library": library, "limit": LIMIT, "automatic_spending": False,
                "configured": {name: bool(os.getenv(name)) for name in
                               ("SPICYAPI_API_KEY", "NANOGPT_API_KEY")}}

    preferences = Preferences(store.home, store.write)
    install_jobs(app, store, preferences, body)
    # Analysis, production and job tables exist now. Check for external edits, then refresh projections.
    store.disk.project_all()
    studio_assistant.install(app, store, preferences, body)

    @app.get("/api/settings")
    def settings():
        return preferences.read().public()

    @app.put("/api/settings")
    async def save_settings(request: Request):
        return await run_in_threadpool(preferences.update, await body(request, 65536))

    @app.post("/api/settings/{name}/models")
    def discover(name: str, revision: int, kind: Literal["text", "image"] | None = None):
        return preferences.discover(name, revision, kind)

    app.get("/api/projects")(store.list)

    @app.post("/api/projects", status_code=201)
    async def create(request: Request, staging: UUID | None = None, token: str | None = None):
        return await run_in_threadpool(store.save, await body(request), None, None, token, staging)

    @app.put("/api/projects/{key}")
    async def update(key: UUID, revision: int, request: Request, token: str | None = None):
        return await run_in_threadpool(store.save, await body(request), key, revision, token)

    @app.delete("/api/projects/{key}")
    def delete(key: UUID, revision: int):
        return store.delete(key, revision)

    @app.post("/api/projects/{key}/media/missing")
    async def missing(key: UUID, request: Request):
        try:
            data = json.loads(await body(request, 4 * 1024 * 1024))
            items, token = data["media"], data.get("token")
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, "Check the image list.") from None
        return await run_in_threadpool(store.disk.reserve, key, items, token)

    @app.put("/api/projects/{key}/media/{digest}")
    async def upload(key: UUID, digest: str, token: str, request: Request):
        kind = request.headers.get("content-type", "").split(";")[0]
        return await run_in_threadpool(store.disk.upload, key, digest, token, kind, await image(request))

    @app.get("/api/projects/{key}/media/{digest}")
    def media(key: UUID, digest: str):
        content, kind = store.disk.read(key, digest)
        return Response(content, media_type=kind, headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/api/projects/{key}/external")
    def external_changes(key: UUID, full: bool = False):
        return external.review(store, key, full=full)

    @app.post("/api/projects/{key}/bundle")
    def bundle(key: UUID, update: bool = False):
        return external.bundle(store, key, update)

    @app.get("/api/projects/{key}/external/{ticket}")
    def incoming(key: UUID, ticket: str):
        with store.lock(key):
            item = external.match(store, key, ticket)
            if item.get("kind") != "take":
                raise HTTPException(409, external.STALE)
            data = external.payload(store.folder(key), item["path"], MEDIA_LIMIT)
            if external.sha(data) != item["digest"]:
                raise HTTPException(409, external.STALE)
            return Response(data, media_type=external.sniff(data))

    @app.post("/api/projects/{key}/external/{ticket}")
    def keep(key: UUID, ticket: str, revision: int):
        return external.resolve(store, key, revision, ticket)

    @app.put("/api/projects/{key}/external/{ticket}")
    async def apply_file(key: UUID, ticket: str, revision: int, request: Request, token: str | None = None):
        return await run_in_threadpool(external.resolve, store, key, revision, ticket, await body(request), token)

    @app.get("/api/projects/{key}/storage")
    def storage(key: UUID):
        return store.disk.storage(key)

    @app.post("/api/projects/{key}/media/collect")
    def collect(key: UUID, revision: int):
        return store.disk.collect(key, revision)

    @app.get("/api/projects/{key}")
    def read(key: UUID):
        revision, content = store.read(key)
        return Response(bytes(content), media_type="application/json",
                        headers={"X-Studio-Revision": str(revision)})

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return app


def launch_token(path=None):
    """Return a new token for this launch, or the persistent token kept in a private file."""
    if not path:
        return secrets.token_urlsafe(32)
    file = Path(path).expanduser().resolve()
    if file == ROOT or ROOT in file.parents:
        raise SystemExit("The token file must be outside the checkout.")
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as out:
            out.write(secrets.token_urlsafe(32) + "\n")
    if not file.is_file():
        raise SystemExit(f"{file} is not a regular file.")
    if file.stat().st_mode & 0o077:
        raise SystemExit(f"{file} is readable by other users. Run: chmod 600 {file}")
    token = file.read_text().strip()
    if len(token) < 32 or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise SystemExit(f"{file} does not hold a valid token. Delete it to create a new one.")
    return token


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--home", default=os.getenv("VNS_HOME", "~/.local/share/visual-novel-studio"))
    parser.add_argument("--token-file", default=os.getenv("VNS_TOKEN_FILE"),
                        help="keep the launch token in this private file so the link survives restarts")
    args = parser.parse_args()
    os.umask(0o077)
    secret = launch_token(args.token_file)
    application = create_app(args.home, secret, args.port)
    print(f"Open http://127.0.0.1:{args.port}/open.html#studio={secret}", flush=True)
    uvicorn.run(application, host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False)
