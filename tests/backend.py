"""Exercise the actual loopback server with disposable storage and synthetic data."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import studio_server as studio

TOKEN = "test-session"
AUTH = {"Authorization": "Bearer " + TOKEN}


@contextmanager
def running(home):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = studio.create_app(home, TOKEN, port)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", proxy_headers=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.025)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(5)
            assert not thread.is_alive()


def call(url, data=None, status=200, headers=AUTH, method=None):
    req = Request(url, data, {"Content-Type": "application/json", **headers}, method=method)
    try:
        result = urlopen(req, timeout=5)
    except HTTPError as error:
        result = error
    with result:
        raw = result.read()
        assert result.status == status, (result.status, raw[:300])
        return raw


def check():
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {"NANOGPT_API_KEY": "dummy-key"}):
        with running(home) as base:
            api = base + "/api/projects"
            assert b'Visual Novel Studio' in call(base + "/", headers={})
            call(base + "/studio.sqlite3", status=404)
            call(base + "/studio_server.py", status=404)
            call(api, headers={}, status=401)
            call(api, headers={**AUTH, "Origin": "https://example.org"}, status=403)
            call(api, headers={**AUTH, "Host": "example.org"}, status=403)
            info = call(base + "/api/status")
            assert b"dummy-key" not in info and json.loads(info)["configured"]["NANOGPT_API_KEY"]
            for invalid in (b"[]", b"{}", b"null", b"NaN", b"\xff"):
                call(api, invalid, status=422)
            with patch.object(studio, "LIMIT", 1):
                call(api, b"{}", status=413)
            assert json.loads(call(api)) == []
            data = json.loads((ROOT / "web/example.json").read_bytes())
            data["title"] = "../../outside"
            raw = json.dumps(data).encode()
            entry = json.loads(call(api, raw, 201))
            key = entry["id"]
            assert entry["revision"] == 1
            assert (Path(home)/"projects"/key/"manuscript/original.md").read_bytes() == data["manuscript"].encode()
            url = api + "/" + key
            assert call(url) == raw
            changed = json.dumps(dict(data, title="Revised")).encode()
            with patch.object(studio.os, "replace", side_effect=OSError("simulated interruption")):
                try:
                    studio.Projects(home).save(changed, studio.UUID(key), 1)
                except OSError:
                    pass
                else:
                    raise AssertionError("write failure missing")
            assert call(url) == raw
            saved = json.loads(call(url + "?revision=1", changed, method="PUT"))
            assert saved["revision"] == 2
            call(url + "?revision=1", raw, 409, method="PUT")
            assert json.loads(call(url + "?revision=2", changed, method="PUT")) == saved
        with running(home) as base:
            api = base + "/api/projects"
            assert json.loads(call(api)) == [dict(saved, title="Revised")]
            assert call(api + "/" + key) == changed
            assert len(list(Path(home).rglob("project.json"))) == 2
    print("PASS loopback, access controls, persistence, interrupted writes, revision conflicts")


def browser_check():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as home, running(home) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()

        page.goto(base + "/#studio=" + TOKEN)
        click("Try demo")
        assert TOKEN not in page.url
        click("More ▾")
        click("Settings")
        click("Save to disk")
        expect(page.locator("output")).to_contain_text("revision 1")
        page.select_option("#provider", "Manual")
        expect(page.locator("output")).to_contain_text("Saved on this device")
        click("Save revision")
        expect(page.locator("output")).to_contain_text("revision 2")
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/#studio=" + TOKEN)
        page.locator("summary").click()
        click("List disk projects")
        click("Open copy")
        expect(page.locator("h1")).to_have_text("Storyboard")
        expect(page.locator("article > img.shot")).to_have_count(1)
        click("More ▾")
        click("Settings")
        expect(page.locator("#provider")).to_have_value("Manual")
        expect(page.locator("main")).to_contain_text("v2")
        assert not errors, errors
        browser.close()
    print("PASS disk save, revision, clean browser restore with media")


if __name__ == "__main__":
    check()
    if "--browser" in sys.argv:
        browser_check()
