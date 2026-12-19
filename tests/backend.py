"""Exercise the actual loopback server with disposable storage and synthetic data."""
import json
import os
from pathlib import Path
import socket
import stat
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
    with patch.dict(os.environ, VNS_KEY_FILE=str(Path(home)/"test-master.key")):
        with serve(home) as url:
            yield url


@contextmanager
def serve(home):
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


def assistant_profile_check():
    """Phase 11A. Older settings keep their analysis model for the Assistant and prompt rewrites."""
    import studio_settings
    with tempfile.TemporaryDirectory() as folder:
        legacy = json.loads(studio_settings.Settings().model_dump_json())
        del legacy["defaults"]["assistant"], legacy["defaults"]["prompts_same"]
        legacy["defaults"]["analysis"].update(provider="grok", model="grok-4")
        legacy["defaults"]["prompts"].update(provider="claude", model="sonnet")
        file = Path(folder)/"providers.json"
        def write(path, data):
            path.write_bytes(data)
            path.chmod(0o600)
        write(file, json.dumps(legacy).encode())
        with patch.dict(os.environ, VNS_KEY_FILE=str(Path(folder)/"master.key")):
            prefs = studio_settings.Preferences(Path(folder), write)
            loaded = prefs.read()
            public = loaded.public()
        assert file.read_bytes().startswith(b"VNS1")
        d = loaded.defaults
        assert (d.assistant.provider, d.assistant.model, d.prompts_same) == ("grok", "grok-4", False)
        assert studio_settings.task_profile(d, "analysis") is d.assistant
        assert studio_settings.task_profile(d, "prompts").model == "sonnet"
        fresh = studio_settings.Defaults()
        assert fresh.prompts_same and studio_settings.task_profile(fresh, "prompts") is fresh.assistant
        assert {"claude", "chatgpt", "grok"} <= set(public["profiles"])
        assert all(public["profiles"][n]["source"] in ("cli", "missing") for n in ("claude", "chatgpt", "grok"))
        assert public["vision"] == studio_settings.VISION
        # A hidden prompts profile on a custom endpoint does not block saving while it follows the Assistant.
        data = json.loads(studio_settings.Settings().model_dump_json())
        data["defaults"]["prompts"]["provider"] = "custom_text"
        studio_settings.Settings.model_validate(data)
        data["defaults"]["prompts_same"] = False
        try:
            studio_settings.Settings.model_validate(data)
            raise AssertionError("custom prompts profile without endpoint accepted")
        except ValueError:
            pass
    print("PASS assistant profile migration, task routing, CLI presence and vision pattern")


def settings_check(base,home):
    assistant_profile_check()
    import studio_settings
    import studio_accounts
    from types import SimpleNamespace

    api=base+"/api/settings"
    call(api,headers={},status=401)
    initial=json.loads(call(api))
    assert initial["profiles"]["nano"]["source"]=="environment"
    assert "keys" not in initial
    payload=dict(revision=0,defaults=initial["defaults"],keys={"custom_text":"demo-secret"},
                 endpoints={"custom_text":"https://example.org/v1","custom_image":""})
    def put(status=200):
        response=call(api,json.dumps(payload).encode(),status,method="PUT")
        assert b"demo-secret" not in response
        return json.loads(response)
    payload["defaults"]["assistant"].update(provider="chatgpt",model="test-model")
    payload["defaults"]["prompts_same"]=False
    payload["defaults"]["prompts"].update(provider="claude",model="sonnet")
    payload["defaults"]["concurrency"]=3
    saved=put()
    assert saved["profiles"]["custom_text"]["stored"]
    assert b"demo-secret" not in (Path(home)/"providers.json").read_bytes()
    assert (Path(home)/"providers.json").read_bytes().startswith(b"VNS1")
    assert stat.S_IMODE((Path(home)/"providers.json").stat().st_mode)==0o600
    assert b"demo-secret" not in call(api)
    put(409)
    payload.update(revision=1,keys={})
    for task in ("assistant", "prompts"):
        with patch.dict(payload["defaults"][task],provider="openai",model="  "):
            put(422)
    for field,value in [("concurrency",0),("retries",999),("reference_limit",11)]:
        with patch.dict(payload["defaults"],{field:value}):
            put(422)
    for bad in ["http://example.org", "https://a:b@example.org","https://example.org?x=y"]:
        with patch.dict(payload["endpoints"],custom_text=bad):
            put(422)

    def check(name,status=200,kind=""):
        result=call(api+"/"+name+"/models?revision=1"+(kind and "&kind="+kind),status=status,method="POST")
        assert b"demo-secret" not in result and b"dummy-key" not in result
        return json.loads(result)

    with patch.object(studio_settings,"HTTPSConnection") as https:
        connection=https.return_value
        response=connection.getresponse.return_value
        response.status=200
        response.read.return_value=b'{"data":[{"id":"demo-secret"},{"id":"fiction-model","context_length":65536}]}'
        assert check("custom_text")["models"]==["fiction-model"]
        assert check("custom_text")["contexts"]=={"fiction-model":65536}
        connection.request.assert_called_with("GET","/v1/models",headers={
            "Accept":"application/json","Authorization":"Bearer demo-secret"})
        # Unsupported output types differ from missing or unrecognized type metadata.
        response.read.return_value=json.dumps({"data":[
            {"id":"vectors","type":"embedding"}, {"id":"index","type":"embeddings"}, {"id":"voice","type":"audio"},
            {"id":"movie","type":"video"}, {"id":"unknown","type":"vendor-specific"},
            {"id":"plain"}, {"id":"writer","type":"chat"}, {"id":"art","type":"image"},
            {"id":"caption","type":"video","output_modalities":["text"]}
        ]}).encode()
        assert check("custom_text")["models"]==["caption","plain","unknown","writer"]
        images=studio_settings.catalog("custom_image","https://example.org/v1","","image")
        assert images["models"]==["art","plain","unknown"]
        response.status=302
        check("nano",502)
        response.status=200
        response.read.return_value=b'{"data":[{"id":"fiction-model"}]}'
        with patch.dict(os.environ,ANTHROPIC_API_KEY="dummy-key",SPICYAPI_API_KEY="dummy-key",
                        OPENAI_API_KEY="dummy-key", XAI_API_KEY="dummy-key"):
            check("anthropic")
            assert connection.request.call_args.kwargs["headers"]["x-api-key"]=="dummy-key"
            for name in ("openai","xai","nano"):
                assert "fiction-model" in check(name)["models"]
            response.read.return_value=b'{"data":{"items":[{"model":"edit","enabled":true,"available":true},{"model":"disabled","enabled":false,"available":true}]}}'
            assert check("spicy")["models"]==["edit"]
            # SpicyAPI tags each row with a modality and tasks; video, audio and non-chat text stay out.
            response.read.return_value=json.dumps({"data":{"items":[dict(r,enabled=True,available=True) for r in (
                {"model":"seedream","modality":"image","tasks":["text-to-image"]},
                {"model":"seedance","modality":"video","tasks":["text-to-video"]},
                {"model":"voice","modality":"audio","tasks":["text-to-speech"]},
                {"model":"grok/chat","modality":"text","tasks":["chat"]},
                {"model":"embed","modality":"text","tasks":["embedding"]})]}}).encode()
            assert check("spicy",kind="image")["models"]==["seedream"]
            connection.request.assert_called_with("GET","/api/v1/models?modality=image",headers=connection.request.call_args.kwargs["headers"])
            text=check("spicy",kind="text")
            assert text["models"]==["grok/chat"] and text["kind"]=="text"
            connection.request.assert_called_with("GET","/api/v1/models?modality=text",headers=connection.request.call_args.kwargs["headers"])
            check("anthropic",422,"image")
            check("nano",422,"video")
            # Each task type lists only its own models.
            response.read.return_value=b'{"data":[{"id":"gpt-6"},{"id":"gpt-image-2"},{"id":"dall-e-3"},{"id":"text-embedding-3"},{"id":"tts-1"}]}'
            assert check("openai",kind="text")["models"]==["gpt-6"]
            image=check("openai",kind="image")
            assert image["models"]==["dall-e-3","gpt-image-2"] and image["kind"]=="image"
            response.read.return_value=b'{"models":[{"id":"grok-imagine","output_modalities":["image"]},{"id":"grok-vision","output_modalities":["text"]}]}'
            assert check("xai",kind="image")["models"]==["grok-imagine"]
            connection.request.assert_called_with("GET","/v1/image-generation-models",headers=connection.request.call_args.kwargs["headers"])
            assert check("xai",kind="text")["models"]==["grok-vision"]
            connection.request.assert_called_with("GET","/v1/language-models",headers=connection.request.call_args.kwargs["headers"])
            # Type matching ignores case and covers rerank too; generic types such as Anthropic's "model" stay.
            response.read.return_value=b'{"data":[{"id":"embed","type":"embedding"},{"id":"voice","type":"audio"},{"id":"clip","type":"Video"},{"id":"ranker","type":"rerank"},{"id":"plain"},{"id":"generic","type":"model"}]}'
            assert check("custom_text")["models"]==["generic","plain"]
            rows=json.loads(response.read.return_value)["data"]
            assert [r["id"] for r in rows if studio_settings.matches("custom_image",r,r["id"],"image")]==["plain","generic"]
            response.read.return_value=b'{"data":[{"id":"claude-demo","type":"model"}]}'
            assert check("anthropic")["models"]==["claude-demo"]
            response.read.return_value=b'{"data":[{"id":"seedream","architecture":{"modality":"text+image->image"}},{"id":"chat","architecture":{"output_modalities":["text"]}}]}'
            assert check("nano",kind="image")["models"]==["seedream"]
            connection.request.assert_called_with("GET","/api/v1/image-models",headers=connection.request.call_args.kwargs["headers"])
            assert check("nano")["models"]==["chat"] and check("nano")["kind"]=="text"

    with patch.dict(os.environ,CODEX_HOME=home),patch.object(studio_accounts.subprocess,"run") as run:
        (Path(home)/"models_cache.json").write_text('{"models":[{"slug":"cached-model"}]}')
        result=SimpleNamespace(returncode=0,stdout=b"",stderr=b"Logged in using ChatGPT")
        run.return_value=result
        assert check("chatgpt")["models"]==["cached-model"]
        check("chatgpt",422,"image")
        assert run.call_args.args[0]==("codex","login","status")
        assert "NANOGPT_API_KEY" not in run.call_args.kwargs["env"]
        result.stderr=b"Logged in using API key"
        check("chatgpt",422)
        result.stdout=b'{"loggedIn":true,"authMethod":"claude.ai","email":"demo-secret"}'
        with patch.dict(os.environ,CLAUDE_CONFIG_DIR=home):
            assert check("claude")["models"]==["sonnet","opus","haiku"]
            catalog=Path(home)/"cache"/"model-catalog"
            catalog.mkdir(parents=True)
            (catalog/"demo-cc.badges.json").write_text('{"catalog":{"config":{"models":[{"id":"badge-only"}]}}}')
            (catalog/"demo-cc.json").write_text('{"catalog":{"config":{"models":[{"id":"demo-large"},{"id":"demo-small"},{"id":"bad id"},{"id":"demo-large"}]}}}')
            data=check("claude")
            assert data["models"]==["demo-large","demo-small"] and "catalog cache" in data["note"]
        result.stdout=b'{"loggedIn":true,"authMethod":"api_key"}'
        check("claude",422)
        result.stdout=b'| grok-test |\n| grok-hidden | unavailable'
        assert check("grok")["models"]==["grok-test"]
        run.side_effect=FileNotFoundError()
        check("grok",422)
    payload["endpoints"]["custom_text"]="https://other.example/v1"
    assert not put()["profiles"]["custom_text"]["stored"]
    assert "demo-secret" not in (Path(home)/"providers.json").read_text()
    print("PASS settings, key isolation, endpoint changes, catalogs and CLI checks")


def check():
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {"NANOGPT_API_KEY": "dummy-key"}):
        with running(home) as base:
            settings_check(base,home)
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
            synced = []
            real_fsync = os.fsync

            def record_sync(fd):
                info = os.fstat(fd)
                if stat.S_ISDIR(info.st_mode):
                    synced.append(info.st_ino)
                real_fsync(fd)

            with patch.object(studio.os, "fsync", side_effect=record_sync):
                entry = json.loads(call(api, raw, 201))
            for name in ("original.md", "project.json"):
                directory = next(Path(home).rglob(name)).parent
                while True:
                    assert directory.stat().st_ino in synced, directory
                    if directory == Path(home):
                        break
                    directory = directory.parent
            key = entry["id"]
            assert entry["revision"] == 1
            assert (Path(home)/"projects"/key/"manuscript/original.md").read_bytes() == data["manuscript"].encode()
            url = api + "/" + key
            assert call(url) == raw
            for field, value in (("prompt", 0), ("notes", False), ("takes", {}), ("takes", "")):
                bad = json.loads(raw)
                bad["frames"][0][field] = value
                payload = json.dumps(bad).encode()
                call(api, payload, 422)
                call(url + "?revision=1", payload, 422, method="PUT")
            assert call(url) == raw
            optional = json.loads(raw)
            optional["frames"][0].update(prompt=None, notes=None, takes=None)
            studio.validate(json.dumps(optional).encode())
            changed = json.dumps(dict(data, title="Revised")).encode()
            with patch.object(studio.os, "replace", side_effect=OSError("simulated interruption")):
                try:
                    studio.Projects(home).save(changed, studio.UUID(key), 1)
                except OSError:
                    pass
                else:
                    raise AssertionError("write failure missing")
            assert call(url) == raw
            def fail_directory_sync(fd):
                if stat.S_ISDIR(os.fstat(fd).st_mode):
                    raise OSError("simulated directory sync failure")
                real_fsync(fd)

            with patch.object(studio.os, "fsync", side_effect=fail_directory_sync):
                try:
                    studio.Projects(home).save(changed, studio.UUID(key), 1)
                except OSError:
                    pass
                else:
                    raise AssertionError("directory sync failure ignored")
            assert call(url) == raw
            saved = json.loads(call(url + "?revision=1", changed, method="PUT"))
            assert saved["revision"] == 2
            call(url + "?revision=1", raw, 409, method="PUT")
            assert json.loads(call(url + "?revision=2", changed, method="PUT")) == saved
        with running(home) as base:
            api = base + "/api/projects"
            assert json.loads(call(base+"/api/settings"))["defaults"]["concurrency"]==3
            assert json.loads(call(api)) == [dict(saved, title="Revised")]
            assert call(api + "/" + key) == changed
            assert len(list(Path(home).rglob("revisions/*/project.json"))) == 2
            # The root copy is a projection of the current revision.
            assert (Path(home) / "projects" / key / "project.json").read_bytes() == changed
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
        def card(brand):
            page.locator(f"details.connection:has(summary b:text-is('{brand}')) > summary").click()

        status = page.locator(".prefFooter [role=status]")
        click("Settings")
        expect(page.locator("#providerSettings #connections")).to_be_visible()
        # Brand-first text providers: Claude, ChatGPT and Grok before the others.
        labels = page.locator("[name=assistant_provider] optgroup").evaluate_all("g=>g.map(x=>x.label)")
        assert labels[:3] == ["Claude", "ChatGPT", "Grok"], labels
        card("Custom endpoint")
        page.fill('[name=custom_text_base]',"https://example.org/v1")
        page.fill('[name=custom_text_key]',"fictional-test-key")
        page.select_option('[name=assistant_provider]',"chatgpt")
        expect(page.locator("[data-task=assistant] [data-capability]")).to_contain_text("subscription CLIs do not accept images")
        page.fill('[name=assistant_model]',"sample-model")
        page.uncheck('[name=prompts_same]')
        page.select_option('[name=prompts_provider]',"claude")
        page.fill('[name=prompts_model]',"sonnet")
        page.select_option('[name=scenes_aspect]',"9:16")
        page.fill('[name=concurrency]',"2")
        click("Save settings")
        expect(status).to_have_text("Settings saved")
        # Open connection cards stay open after saving.
        expect(page.locator('[name=custom_text_key]')).to_have_value("")
        with patch("studio_settings.catalog",return_value=dict(provider="custom_text",kind="text",models=["demo-id"],note="Catalog reached")):
            page.click('[data-test=custom_text]')
            expect(page.locator('[data-catalog=custom_text]')).to_contain_text("1 text model suggestions")
        click("Back to library")
        click("Settings")
        expect(page.locator('[name=assistant_provider]')).to_have_value("chatgpt")
        expect(page.locator('[name=prompts_model]')).to_have_value("sonnet")
        page.select_option('[name=assistant_provider]',"custom_text")
        click("Save settings")
        expect(status).to_contain_text("Enter a model ID")
        picker=page.locator('select#assistant_list')
        assert picker.count()==1, "Missing native model picker"
        with patch("studio_settings.catalog",return_value=dict(provider="custom_text",kind="text",models=["demo-id"],note="Catalog reached")):
            page.click('[data-load="assistant"]')
            picker.select_option("demo-id")
        expect(page.locator('[name=assistant_model]')).to_have_value("demo-id")
        # Leaving with unsaved changes asks first.
        page.once("dialog", lambda d: d.dismiss())
        click("Back to library")
        expect(page.locator('[name=assistant_model]')).to_have_value("demo-id")
        click("Save settings")
        expect(status).to_have_text("Settings saved")
        click("Back to library")
        click("Settings")
        expect(page.locator('[name=assistant_model]')).to_have_value("demo-id")
        expect(page.locator('[name=scenes_aspect]')).to_have_value("9:16")
        page.route("**/api/settings/spicy/models?*",lambda r:r.fulfill(json=dict(provider="spicy",kind="image",models=["image-id"],note="Fixture")))
        page.select_option('[name=scenes_provider]',"spicy")
        page.click('[data-load="scenes"]')
        page.select_option('#scenes_list',"image-id")
        expect(page.locator('[name=scenes_model]')).to_have_value("image-id")
        page.fill('[name=scenes_model]',"manual-id")
        expect(page.locator('#scenes_list')).to_have_value("")
        # A provider with both catalogs keeps text and image suggestions apart.
        kinds=[]
        def nano(route):
            kind=route.request.url.split("kind=")[1]
            kinds.append(kind)
            route.fulfill(json=dict(provider="nano",kind=kind,models=[kind+"-only"],note="Fixture"))
        page.route("**/api/settings/nano/models?*",nano)
        page.select_option('[name=references_provider]',"nano")
        page.click('[data-load="references"]')
        expect(page.locator('#references_list option')).to_have_text(["Choose a model","image-only"])
        page.select_option('[name=prompts_provider]',"nano")
        expect(page.locator('#prompts_list option')).to_have_text(["Load models first"])
        page.click('[data-load="prompts"]')
        expect(page.locator('#prompts_list option')).to_have_text(["Choose a model","text-only"])
        assert kinds==["image","text"], kinds
        page.fill('[name=references_model]',"bytedance/seedream-5.5/text-to-image")
        page.select_option('[name=references_provider]',"spicy")
        page.select_option('[name=prompts_provider]',"claude")
        page.fill('[name=prompts_model]',"sonnet")
        click("Save settings")
        expect(status).to_have_text("Settings saved")
        expect(page.locator('[name=scenes_model]')).to_have_value("manual-id")
        expect(page.locator('[name=concurrency]')).to_have_value("2")
        # Discarding unsaved edits on the way out shows the saved values next time.
        page.fill('[name=concurrency]',"5")
        page.once("dialog", lambda d: d.accept())
        click("Back to library")
        click("Settings")
        expect(page.locator('[name=concurrency]')).to_have_value("2")
        # Appearance moved from the header into Settings.
        page.select_option('#theme',"dark")
        assert page.evaluate("document.documentElement.dataset.theme")=="dark"
        click("Back to library")
        click("Try demo")
        assert TOKEN not in page.url
        click("Settings")
        click("Save to disk")
        expect(page.locator("output")).to_contain_text("revision 1")
        assert all(b"fictional-test-key" not in path.read_bytes() for path in Path(home).rglob("project.json"))
        page.select_option("#provider", "Manual")
        expect(page.locator("output")).to_contain_text("Saved on this device")
        click("Save revision")
        expect(page.locator("output")).to_contain_text("revision 2")
        # Simulate an interrupted disk publication and dismiss the exit confirmation.
        page.evaluate("""() => {
          const key=Object.keys(localStorage).find(k=>k.startsWith('vns.disk.'))
          localStorage.setItem(key.replace('vns.disk.', 'vns.pending.'),localStorage.getItem(key))
        }""")
        click("Settings")
        page.fill('[name=concurrency]',"6")
        assert page.evaluate("!window.dispatchEvent(new Event('beforeunload',{cancelable:true}))")
        page.evaluate("""() => {
          window.warnings=[]
          window.confirm=message=>window.warnings.push(message)===2
        }""")
        click("Reopen published copy")
        page.wait_for_function("window.warnings.length===1")
        assert "unsaved provider settings" in page.evaluate("window.warnings[0]")
        expect(page.locator('[name=concurrency]')).to_have_value("6")
        click("Reopen published copy")
        expect(page.locator("h1")).to_have_text("Storyboard")
        assert page.evaluate("window.dispatchEvent(new Event('beforeunload',{cancelable:true}))")
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/#studio=" + TOKEN)
        page.locator("summary").click()
        click("List disk projects")
        click("Open copy")
        expect(page.locator("h1")).to_have_text("Storyboard")
        expect(page.locator("article > img.shot")).to_have_count(1)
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
