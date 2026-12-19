"""Phone checks for Debian PRoot on Android. Synthetic data and mock providers only. No network, no charges.

CI already runs every suite on x86 Ubuntu. This script covers what only the phone shows: the ARM64 PRoot
toolchain, SQLite and file writes through PRoot, the Pi worker process and real SIGKILL recovery.

    python tests/proot.py                 # everything
    python tests/proot.py --skip-suites   # environment and kill checks only
    python tests/proot.py --report FILE   # default ~/vns-proot-<time>.md, outside the checkout

Run the README setup first, including npm ci --prefix assistant --ignore-scripts. Exit status 1 means a
check failed. The report ends with the manual checks a person must still do on the phone.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SLOW = 8  # seconds a mock analysis call holds the Pi worker open
results = []


def note(status, name, detail=""):
    results.append((status, name, detail))
    print(f"{status:4} {name}" + (f" · {detail}" if detail else ""), flush=True)


def run(cmd, timeout=30):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (out.stdout + out.stderr).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable ({exc.__class__.__name__})"


# 1. Environment --------------------------------------------------------------------------------------

def environment():
    note("INFO", "Machine", f"{platform.machine()} · {platform.release()}")
    release = Path("/etc/os-release")
    if release.exists():
        pretty = next((l.split("=", 1)[1].strip('"') for l in release.read_text().splitlines() if l.startswith("PRETTY_NAME=")), "")
        note("INFO", "Distribution", pretty)
    tracer = next((l.split()[1] for l in Path("/proc/self/status").read_text().splitlines() if l.startswith("TracerPid")), "0")
    proot = tracer != "0" or any(k.startswith("PROOT") for k in os.environ)
    note("PASS" if proot else "WARN", "Running under PRoot", "yes" if proot else "not detected; results describe this host")
    py = sys.version_info
    note("PASS" if py >= (3, 11) else "FAIL", "Python", platform.python_version())
    note("INFO", "SQLite", sqlite3.sqlite_version)
    node = run(["node", "--version"])
    try:
        parts = tuple(int(x) for x in node.lstrip("v").split(".")[:2])
        note("PASS" if parts >= (22, 19) else "FAIL", "Node 22.19+", node)
    except ValueError:
        note("FAIL", "Node 22.19+", node)
    note("PASS" if (ROOT / "assistant/node_modules").is_dir() else "FAIL", "Assistant dependencies",
         "assistant/node_modules" if (ROOT / "assistant/node_modules").is_dir() else "run npm ci --prefix assistant --ignore-scripts")
    note("PASS" if shutil.which("openssl") else "FAIL", "openssl", run(["openssl", "version"]))
    for module in ("fastapi", "uvicorn", "pydantic", "starlette"):
        try:
            mod = __import__(module)
            note("PASS", f"import {module}", getattr(mod, "__version__", ""))
        except ImportError as exc:
            note("FAIL", f"import {module}", str(exc))
    try:
        import playwright  # noqa: F401
        note("PASS", "import playwright", "package only; browser binaries are not needed here")
    except ImportError:
        note("FAIL", "import playwright", "some suites import it at load time; pip install playwright (no browser install needed)")
    mem = {l.split(":")[0]: l.split()[1] for l in Path("/proc/meminfo").read_text().splitlines() if ":" in l}
    note("INFO", "Memory available", f"{int(mem.get('MemAvailable', 0)) // 1024} MiB")
    note("INFO", "Free space in temp", f"{shutil.disk_usage(tempfile.gettempdir()).free // 2**20} MiB")


# 2. Server suites without a browser ------------------------------------------------------------------

REFERENCES = """
import tempfile, backend, generation, references as r
r.plan_matches()
with tempfile.TemporaryDirectory() as home, generation.local_provider() as (endpoint, calls), backend.running(home) as base:
    generation.configure(base, endpoint)
    r.server_gate(base, calls)
"""
SUITES = [
    ("launch token and token file", ["tests/launch.py"]),
    ("analysis", ["tests/analysis.py"]),
    ("production", ["tests/production.py"]),
    ("providers (loopback HTTPS)", ["tests/providers.py"]),
    ("disk storage", ["tests/disk.py"]),
    ("generation adapters", ["-c", "import generation; generation.check()"]),
    ("references server gate", ["-c", REFERENCES]),
    ("scenes", ["-c", "import scenes; scenes.contract(); scenes.recovery(); scenes.server()"]),
    ("batches crash and server", ["-c", "import batches; batches.crash(); batches.server()"]),
    ("external changes", ["-c", "import external; external.server_checks()"]),
    ("assistant", ["-c", "import assistant as t\nfor f in (t.check, t.visual, t.generation, t.storyboard, "
                         "t.capacity, t.boundaries, t.recovery, t.chapters): f()"]),
]


def suites():
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(TESTS), str(ROOT)]))
    for name, args in SUITES:
        start = time.monotonic()
        try:
            out = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=1200)
            ok, text = out.returncode == 0, out.stdout + out.stderr
        except subprocess.TimeoutExpired as exc:
            ok, text = False, f"timed out after 1200 s\n{exc.stdout or ''}{exc.stderr or ''}"
        took = f"{time.monotonic() - start:.0f} s"
        if ok:
            note("PASS", f"Suite {name}", took)
        else:
            tail = "\n".join(text.strip().splitlines()[-15:])
            note("FAIL", f"Suite {name}", f"{took}\n```\n{tail}\n```")


# 3. Real process kills -------------------------------------------------------------------------------

def serve(home, port, mode, calls):
    """Child server with mock providers. Runs until killed."""
    sys.path[:0] = [str(TESTS), str(ROOT)]
    os.environ["VNS_KEY_FILE"] = str(Path(home) / "test-master.key")
    from unittest.mock import patch
    import uvicorn
    import backend
    import disk
    import studio_inference
    import studio_server

    def text(*args, **kwargs):
        if mode == "slowtext":
            time.sleep(SLOW)
        return dict(text=json.dumps(dict(answer="Checked", edits=[])), cost="0.01")

    def image(settings, job, report):
        with open(calls, "a") as f:
            f.write(job.id + "\n")
        if mode == "hang":
            report("submitted", True)
            time.sleep(3600)
        return dict(image=studio_inference.image_data(disk.E), cost="0.02")

    with patch("studio_inference.text_result", text), patch("studio_jobs.image_result", image):
        app = studio_server.create_app(home, backend.TOKEN, port)
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="error", proxy_headers=False, access_log=False)


class Server:
    def __init__(self, home):
        self.home, self.proc = home, None
        self.calls = Path(home) / "image-calls.txt"
        self.calls.touch()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def start(self, mode):
        log = open(Path(self.home) / "server.log", "a")
        self.proc = subprocess.Popen([sys.executable, __file__, "--serve", self.home, str(self.port), mode, str(self.calls)],
                                     cwd=ROOT, stdout=log, stderr=log)
        for _ in range(240):
            try:
                get(self.base + "/api/status")
                return
            except OSError:
                if self.proc.poll() is not None:
                    raise AssertionError("Server exited at startup. See server.log.")
                time.sleep(.25)
        raise AssertionError("Server did not start within 60 s")

    def kill(self, sig=signal.SIGKILL, wait=20):
        self.proc.send_signal(sig)
        try:
            self.proc.wait(wait)
            return True
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            return False

    def image_calls(self):
        return len(self.calls.read_text().split())


def get(url, timeout=10):
    import backend
    with urlopen(Request(url, headers=backend.AUTH), timeout=timeout) as response:
        return response.read(), response.headers


def workers(parent):
    """Pi workers started by this test server only. Other Studio servers are never touched."""
    found = []
    for proc in Path("/proc").iterdir():
        if proc.name.isdigit():
            try:
                cmd = (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
                ppid = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            if ppid == parent and "worker.mjs" in cmd and str(ROOT / "assistant") in cmd:
                found.append(int(proc.name))
    return found


def alive(pids):
    """PIDs still running. A recorded PID is checked by its command line, so a reused PID is not killed."""
    left = []
    for pid in pids:
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            continue
        if b"worker.mjs" in cmd and Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
            left.append(pid)
    return left


def wait(test, seconds, step=.25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(step)
    return test()


def check(name, fn):
    try:
        detail = fn()
        note("PASS", name, detail or "")
    except Exception as exc:  # report every check, then continue
        note("FAIL", name, f"{exc.__class__.__name__}: {exc}")


def killed_submission():
    """SIGKILL while a mock image request is in flight. Restart must keep one receipt and never resend."""
    import disk
    from backend import call
    with tempfile.TemporaryDirectory() as home:
        server = Server(home)
        server.start("hang")
        try:
            api = server.base + "/api/projects"
            fixture = disk.project()
            fixture["frames"][1]["prompt"] = "Open door"
            saved, _ = disk.save(api, fixture, disk.blobs())
            url = f"{api}/{saved['id']}/assistant"
            data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Agent", settings=0, browser=fixture["key"],
                        ids=["F002"], renders=[dict(task="scenes", id="F002")], revision=1, message="Generate door")
            call(url, json.dumps(data).encode())
            state = lambda: (json.loads(call(url))[0].get("jobs") or [{}])[0].get("state")
            assert wait(lambda: server.image_calls() == 1 and state() == "running", 60), "Mock submission never started"
            server.kill()
            server.start("count")
            assert wait(lambda: state() not in ("running", "queued"), 60), f"Job still {state()} after restart"
            time.sleep(5)
            final = state()
            assert server.image_calls() == 1, f"Request sent again: {server.image_calls()} calls"
            with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
                count = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
            assert count == 1, f"{count} job receipts"
            call(url, json.dumps(data).encode(), 409)
            return f"receipt kept as {final}, one provider call, replay refused"
        finally:
            server.kill()


def worker_exit():
    """The Pi worker must exit when the server is SIGKILLed, after Stop and at a normal shutdown."""
    import disk
    from backend import call
    with tempfile.TemporaryDirectory() as home:
        server = Server(home)
        server.start("slowtext")
        details, owned = [], []
        try:
            api = server.base + "/api/projects"
            saved, _ = disk.save(api, disk.project(), disk.blobs())
            url = f"{api}/{saved['id']}/assistant"

            def turn():
                data = dict(run=str(uuid4()), thread=str(uuid4()), mode="Ask", message="Check the door", ids=["F002"],
                            revision=1, settings=0)
                threading.Thread(target=lambda: _quiet(call, url, json.dumps(data).encode()), daemon=True).start()
                assert wait(lambda: workers(server.proc.pid), 30), "Pi worker never started"
                return data["run"], workers(server.proc.pid)

            def gone(pids, seconds, problem):
                if not wait(lambda: not alive(pids), seconds):
                    left = alive(pids)
                    for pid in left:
                        os.kill(pid, signal.SIGKILL)
                    raise AssertionError(f"{problem}: {left}")

            _, pids = turn()
            owned.extend(pids)
            server.kill()
            gone(pids, 15, "Worker outlived a killed server")
            details.append("exits after SIGKILL")
            server.start("count")
            state = json.loads(call(url))[0]["state"]
            assert state.startswith("Interrupted"), f"Turn left as {state!r}"
            details.append("turn marked interrupted")
            server.kill()
            server.start("slowtext")
            run_id, pids = turn()
            owned.extend(pids)
            call(f"{url}/{run_id}/stop", b"")
            gone(pids, SLOW + 20, "Worker still running after Stop")
            details.append("exits after Stop")
            _, pids = turn()
            owned.extend(pids)
            assert server.kill(signal.SIGTERM, SLOW + 30), "Server ignored SIGTERM during a turn"
            gone(pids, 15, "Worker left after shutdown")
            details.append("exits at shutdown during a turn")
            return ", ".join(details)
        finally:
            if server.proc.poll() is None:
                server.kill()
            for pid in alive(owned):
                os.kill(pid, signal.SIGKILL)


def _quiet(fn, *args):
    try:
        fn(*args)
    except Exception:
        pass


def interrupted_saves():
    """SIGKILL at several points of a disk save. The published revision must open with every image intact."""
    import hashlib
    import disk
    import studio_disk
    with tempfile.TemporaryDirectory() as home:
        server = Server(home)
        server.start("count")
        outcomes = []
        try:
            api = server.base + "/api/projects"
            fixture = disk.project()
            saved, _ = disk.save(api, fixture, disk.blobs())
            key, revision, title = saved["id"], 1, fixture["title"]
            published = disk.blobs()
            for i, delay in enumerate((0.0, 0.05, 0.15, 0.4, 0.8)):
                blob = disk.png(100 + i)
                data = dict(fixture, title=f"Save {i}",
                            assets=fixture["assets"] + [dict(id=f"N{i}", label=f"New {i}", **disk.image(blob))])
                outcome = {}

                def save():
                    try:
                        disk.save(api, data, published + [blob], key, revision)
                        outcome["saved"] = True
                    except Exception as exc:
                        outcome["error"] = exc

                saver = threading.Thread(target=save, daemon=True)
                saver.start()
                time.sleep(delay)
                finished = not saver.is_alive()
                server.kill()
                saver.join(10)
                # A save that ended before the kill must have succeeded. Otherwise the check proves nothing.
                assert not (finished and "error" in outcome), f"Save {i} failed before the kill: {outcome['error']}"
                server.start("count")
                raw, headers = get(f"{api}/{key}")
                project = json.loads(raw)
                current = int(headers["X-Studio-Revision"])
                assert project["title"] in (title, data["title"]), f"Unexpected title {project['title']!r}"
                digests = {i["sha256"] for i in studio_disk.images(project) if isinstance(i, dict) and i.get("sha256")}
                for digest in digests:
                    body, _ = get(f"{api}/{key}/media/{digest}")
                    assert hashlib.sha256(body).hexdigest() == digest, f"Damaged media {digest[:12]}"
                storage = json.loads(get(f"{api}/{key}/storage")[0])
                assert storage["revision"] == current and not storage["conflicts"], f"Storage report {storage}"
                assert (Path(home) / "projects" / key / "scenes" / "F001").is_dir(), "Scene projection missing"
                outcomes.append("new" if project["title"] == data["title"] else "old")
                if project["title"] == data["title"]:
                    title = data["title"]
                    published.append(blob)
                revision = current
                fixture = dict(fixture, assets=project["assets"], title=title)
                checked = len(digests)
            return ("after each kill the project opened at the " + "/".join(outcomes) +
                    f" revision with all {checked} images verified")
        finally:
            server.kill()


MANUAL = """## Manual checks on the phone

These need a person and the real Android browser. Use the demo project, a disk save and a local mock or no provider.

- [ ] Start the server in Debian PRoot, open the printed link and save the demo to disk.
- [ ] Assistant: send an Ask turn, switch to another app for 30 s, return. The turn finishes or shows its progress and usage after Refresh.
- [ ] Close the browser tab during a turn, reopen the link, open Assistant. The turn and its usage appear without a resend.
- [ ] Swipe Termux away or let Android stop it, restart the server, reopen the new link. Queue shows earlier receipts unchanged.
- [ ] Tap through Library, Story, Assets, Storyboard, Editor, Reader, Queue and Assistant at the phone's width. No sideways scrolling.
- [ ] Rotate to landscape in History and compare two takes.
- [ ] Reload once online, then turn on airplane mode and reload again. Reader and the scene editor still open.
- [ ] Record device model, Android version and the browser version below.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, default=Path.home() / time.strftime("vns-proot-%Y%m%d-%H%M.md"))
    parser.add_argument("--skip-suites", action="store_true")
    parser.add_argument("--skip-kill", action="store_true")
    args = parser.parse_args()
    if ROOT in args.report.resolve().parents:
        parser.error("Write the report outside the checkout.")
    sys.path[:0] = [str(TESTS), str(ROOT)]
    os.environ.setdefault("VNS_KEY_FILE", str(Path(tempfile.mkdtemp()) / "test-master.key"))
    commit = run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"])
    note("INFO", "Commit", commit)
    print("== Environment")
    environment()
    if not args.skip_suites:
        print("== Server suites")
        suites()
    if not args.skip_kill:
        print("== Process kills")
        check("SIGKILL during a mock image submission", killed_submission)
        check("Pi worker exit", worker_exit)
        check("SIGKILL during disk saves", interrupted_saves)
    failed = [r for r in results if r[0] == "FAIL"]
    lines = [f"# Studio Debian PRoot report · {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Commit `{commit}`. Synthetic data and mock providers only.", "",
             f"**{'FAILED' if failed else 'PASSED'}** · {len(failed)} failed of {sum(r[0] in ('PASS', 'FAIL') for r in results)} checks", "",
             "| Result | Check | Detail |", "| --- | --- | --- |"]
    blocks = []
    for status, name, detail in results:
        first, _, rest = detail.partition("\n")
        lines.append(f"| {status} | {name} | {first.replace('|', '/')} |")
        if rest:
            blocks += [f"### {name}", rest, ""]
    args.report.write_text("\n".join(lines + [""] + blocks + [MANUAL, "Device and browser: ", ""]))
    print(f"\nReport: {args.report}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--serve":
        serve(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5])
    else:
        main()
