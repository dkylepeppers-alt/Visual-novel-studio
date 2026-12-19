"""Check the launch token, the persistent token file and the open.html refresh page."""
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import backend
import studio_server as studio

LINK = re.compile(r"^Open http://127\.0\.0\.1:(\d+)/open\.html#studio=([A-Za-z0-9_-]{32,})$")


def refused(path, text):
    try:
        studio.launch_token(path)
    except SystemExit as error:
        assert text in str(error), error
    else:
        raise AssertionError(f"accepted {path}")


def token_checks():
    a, b = studio.launch_token(), studio.launch_token(None)
    assert a != b and len(a) >= 32
    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp, "private", "token")
        first = studio.launch_token(str(file))
        assert oct(file.stat().st_mode & 0o777) == "0o600"
        assert oct(file.parent.stat().st_mode & 0o777) == "0o700"
        assert studio.launch_token(str(file)) == first
        file.chmod(0o644)
        refused(file, "chmod 600")
        file.chmod(0o600)
        file.write_text("short\n")
        refused(file, "Delete it")
        file.write_text("")
        refused(file, "Delete it")
        refused(temp, "not a regular file")
    refused(ROOT / "web" / "token", "outside the checkout")
    refused(ROOT / ".git" / "token", "outside the checkout")
    print("PASS launch token: random per launch, persistent file is private and reused, unsafe files refused")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def launch(home, port, args=(), env=None):
    inherited = {k: v for k, v in os.environ.items() if k != "VNS_TOKEN_FILE"}
    env = {**inherited, "VNS_KEY_FILE": str(Path(home, "test-master.key")), **(env or {})}
    proc = subprocess.Popen([sys.executable, str(ROOT / "studio_server.py"), "--port", str(port), "--home", home, *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=Path(home).parent)
    line = proc.stdout.readline().strip()
    match = LINK.match(line)
    if not match:
        proc.kill()
        raise AssertionError((line, proc.stderr.read()[-2000:]))
    token = match.group(2)
    for _ in range(200):
        try:
            with urlopen(Request(f"http://127.0.0.1:{port}/api/status", headers={"Authorization": "Bearer " + token}), timeout=2) as r:
                assert r.status == 200
                break
        except OSError:
            time.sleep(.05)
    else:
        proc.kill()
        raise AssertionError("server did not answer")
    return proc, token


def stop(proc):
    proc.terminate()
    proc.wait(20)


def process_checks():
    with tempfile.TemporaryDirectory() as temp:
        home, file = str(Path(temp, "home")), Path(temp, "config", "token")
        port = free_port()
        proc, first = launch(home, port)
        stop(proc)
        proc, second = launch(home, port)
        stop(proc)
        assert first != second, "default launch reused its token"
        proc, kept = launch(home, port, ["--token-file", str(file)])
        stop(proc)
        assert kept == file.read_text().strip()
        proc, again = launch(home, port, env={"VNS_TOKEN_FILE": str(file)})
        try:
            assert again == kept, "token changed across restarts"
            with urlopen(f"http://127.0.0.1:{port}/open.html", timeout=5) as r:
                page = r.read()
                assert r.status == 200 and b"unregister" in page and r.headers["Cache-Control"] == "no-store"
        finally:
            stop(proc)
        file.chmod(0o640)
        result = subprocess.run([sys.executable, str(ROOT / "studio_server.py"), "--port", str(port), "--home", home,
                                 "--token-file", str(file)], capture_output=True, text=True, timeout=60, cwd=temp)
        assert result.returncode != 0 and "chmod 600" in result.stderr and not result.stdout, result
    print("PASS launch: new link per start by default, --token-file and VNS_TOKEN_FILE keep it, open.html is served")


def browser_checks():
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/")
        page.wait_for_function("navigator.serviceWorker.getRegistration().then(r=>!!r?.active)")
        scope = base + "/"
        page.evaluate("""async scope=>{
          await (await caches.open('vns-'+scope+'-stale')).put(scope+'studio.js',new Response('stale'))
          await (await caches.open('unrelated')).put(scope+'x',new Response('x'))
        }""", scope)
        page.goto(base + "/open.html#studio=" + backend.TOKEN)
        page.wait_for_url(base + "/")
        page.wait_for_function("sessionStorage.getItem('studioToken')")
        assert page.evaluate("sessionStorage.getItem('studioToken')") == backend.TOKEN
        assert page.evaluate("location.hash") == ""
        keys = page.evaluate("caches.keys()")
        assert "vns-" + scope + "-stale" not in keys and "unrelated" in keys, keys
        assert page.evaluate("fetch('/api/status',{headers:{Authorization:'Bearer '+sessionStorage.getItem('studioToken')}}).then(r=>r.status)") == 200
        page.wait_for_function("navigator.serviceWorker.getRegistration().then(r=>!!r?.active)")
        assert not errors, errors
        browser.close()
    print("PASS open.html clears this Studio's caches and worker, keeps other caches and signs in")


if __name__ == "__main__":
    token_checks()
    process_checks()
    if "--browser" in sys.argv:
        browser_checks()
