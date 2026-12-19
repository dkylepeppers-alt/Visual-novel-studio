"""Phase 6 scene production. Synthetic fixture, a local HTTPS adapter and a phone-sized browser. No vendor credentials."""
import base64
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import backend
import generation
import studio_inference
import studio_server

ROOT = Path(__file__).resolve().parents[1]


def png(color):
    buf = BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, "PNG")
    return buf.getvalue()


def record(raw):
    return dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw), type="image/png",
                src="data:image/png;base64," + base64.b64encode(raw).decode())


RESULT = png("purple")


@contextmanager
def adapter():
    """A custom text and image adapter. The prompt picks the path: direct, POLL, DOWN (task polling fails) or ERROR."""
    calls, state = [], dict(down=True, polls=0)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            calls.append(("GET", self.path, None))
            task = self.path.rsplit("/", 1)[-1]
            if task == "t-fail":
                return self.reply(200, dict(task_id=task, status="failed"))
            if task == "t-down" and state["down"]:
                return self.reply(503, {})
            state["polls"] += 1
            if task == "t-poll" and state["polls"] == 1:
                return self.reply(200, dict(task_id=task, status="running", cost="0.03"))
            self.reply(200, dict(task_id=task, status="succeeded", data=[{"b64_json": base64.b64encode(RESULT).decode()}]))

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("POST", self.path, data))
            if self.path.endswith("/chat/completions"):
                system = data["messages"][0]["content"]
                source = json.loads(data["messages"][-1]["content"])
                tags = " ".join("@image%d" % (i + 1) for i in range(len(source.get("references", []))))
                answer = tags + (" rewritten tighter" if system.startswith("Rewrite") else " drafted from the brief")
                return self.reply(200, {"choices": [{"message": {"content": answer}}]})
            prompt = data["prompt"]
            if prompt == "MALFORMED":
                return self.reply(200, {"data": [{"b64_json": base64.b64encode(b"bad image").decode()}]})
            if "ERROR" in prompt:
                return self.reply(500, {"error": "synthetic"})
            if "FAIL" in prompt:
                return self.reply(200, dict(task_id="t-fail"))
            if "POLL" in prompt:
                return self.reply(200, dict(task_id="t-poll"))
            if "DOWN" in prompt:
                return self.reply(200, dict(task_id="t-down", cost="0.02"))
            self.reply(200, {"data": [{"b64_json": base64.b64encode(RESULT).decode()}], "cost": "0.04"})

    with tempfile.TemporaryDirectory() as folder:
        cert, key = [str(Path(folder) / f) for f in ("cert.pem", "key.pem")]
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                        "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"],
                       capture_output=True, check=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, patch.dict(os.environ, SSL_CERT_FILE=cert):
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield "https://127.0.0.1:%d/v1" % server.server_port, calls, state
            finally:
                server.shutdown()
                worker.join()


def node(script, data=None):
    out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True, capture_output=True,
                         input=json.dumps(data).encode() if data is not None else b"")
    return json.loads(out.stdout)


IMAGES = {"A-ADA": png("red"), "A-BEA": png("navy"), "A-HALL": png("green")}


def fixture(extra=""):
    """The shared synthetic fixture, then optional edits in JavaScript on `q`."""
    images = {k: record(v) for k, v in IMAGES.items()}
    script = ("import {build} from './tests/scenes-fixture.mjs';import * as SC from './web/scenes.js';"
              "import * as R from './web/references.js';let s='';process.stdin.on('data',d=>s+=d);"
              "process.stdin.on('end',async()=>{const images=JSON.parse(s);const q=await build(id=>images[id]||{});"
              + extra + ";console.log(JSON.stringify(q))})")
    return node(script, images)


# The browser and the server accept and refuse the same frames.
def contract():
    now = "'2026-01-02T00:00:00.000Z'"
    q = fixture(f"""R.normalize(q);const f=q.frames[0],g=q.frames[1];SC.resolvePlan(q,f);
      SC.setPrompt(f,'@image1 Ada. @image2 Bea.',{{provenance:'brief',job:'job-1'}},{now});
      SC.addTake(f,{{sha256:'1'.repeat(64),bytes:4,type:'image/png'}},{{job:'job-1',promptVersion:1,inputs:SC.inputRecord(q,f)}},{now});
      SC.selectTake(f,'v1',{now});SC.approveTake(f,'v1',{now});SC.attachPrevious(q,g);SC.setRender(g,{{aspect:'3:2',options:{{seed:7}}}});
      SC.lock(q.frames[2],{now});SC.editBrief(g,{{lighting:'warm'}},{now})""")
    raw = json.dumps(q).encode()
    assert studio_server.validate(raw)["frames"][1]["inputs"][-1]["previous"] == dict(frame="F001", version="v1", digest="1" * 64)
    bad = [
        ("inputs", [dict(asset="A-ADA", previous=dict(frame="F001", version="v1", digest="1" * 64), slot=1)]),
        ("inputs", [dict(previous=dict(frame="F001", version="1", digest="1" * 64), slot=1)]),
        ("inputs", [dict(previous=dict(frame="F001", version="v1", digest="abc"), slot=1)]),
        ("inputs", [dict(slot=1)]),
        ("render", dict(provider="other")),
        ("render", dict(options=dict(image_urls="x"))),
        ("prompt_source", dict(provenance="auto", version=1)),
    ]
    script = ("import * as SC from './web/scenes.js';let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>"
              "console.log(JSON.stringify(JSON.parse(s).map(f=>{try{SC.validateFrame(f);return true}catch{return false}}))))")
    frames = []
    for field, value in bad:
        copy = json.loads(raw)
        copy["frames"][1][field] = value
        frames.append(copy["frames"][1])
        try:
            studio_server.validate(json.dumps(copy).encode())
            raise AssertionError("Server accepted " + field)
        except HTTPException as exc:
            assert exc.status_code == 422
    assert node(script, frames + [q["frames"][1]]) == [False] * len(bad) + [True]
    print("PASS frame contract matches in browser and server, previous inputs round-trip")


def job(base, status=202, **extra):
    settings = json.loads(backend.call(base + "/api/settings"))
    payload = dict(id=str(uuid4()), project="fixture", target="F001", task="scenes", revision=settings["revision"])
    payload.update(extra)
    raw = backend.call(base + "/api/jobs", json.dumps(payload).encode(), status)
    if status != 202:
        return json.loads(raw)
    return wait(base, payload["id"])


def wait(base, key):
    for _ in range(300):
        result = json.loads(backend.call(base + "/api/jobs/" + key))
        if result["state"] != "running":
            return result
        time.sleep(.03)
    raise AssertionError("No job result")


def scene(text, slot_color="red", **extra):
    raw = IMAGES["A-ADA"] if slot_color == "red" else png(slot_color)
    digest = hashlib.sha256(raw).hexdigest()
    ref = dict(digest=digest, data=base64.b64encode(raw).decode())
    source = dict(slot=1, role="Identity", source="asset", id="A-ADA", version="v1", digest=digest)
    data = dict(task="scenes", text=text, references=[ref], inputs=[source], prompt_version=3)
    data.update(extra)
    return data


def recovery():
    """Simulate a stopped process at receipt, dispatch, poll and publication boundaries."""
    import sqlite3
    with tempfile.TemporaryDirectory() as home, adapter() as (endpoint, calls, state), patch.object(studio_inference, "POLL", 0):
        with backend.running(home) as base:
            generation.configure(base, endpoint)
            saved = job(base, target="saved", text="Room")
            assert saved["submitted"] <= saved["finished"]
            lost = job(base, target="lost", text="ERROR")
            assert lost["state"] == "unknown"
            with patch.object(studio_inference, "image_data", side_effect=ValueError()):
                invalid = job(base, target="validation", text="Room")
            assert invalid["state"] == "recoverable" and invalid["local_result"]
            original = studio_server.Projects.write
            def fail_publish(store, path, content):
                if path.suffix == ".json" and path.parent.name == "results":
                    raise OSError("synthetic storage failure")
                original(store, path, content)
            with patch.object(studio_server.Projects, "write", fail_publish):
                storage = job(base, target="storage", text="Room")
            assert storage["state"] == "recoverable" and storage["local_result"]
            pending = job(base, target="poll", text="POLL")
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("UPDATE jobs SET state='running',finished=NULL")
            db.execute("UPDATE jobs SET cost=NULL WHERE target='poll'")
            (Path(home) / "results" / (pending["id"] + ".json")).unlink()
            db.execute("""INSERT INTO jobs(id,project,target,task,state,created)
                          VALUES('unsent','fixture','unsent','references','running',1)""")
            db.executemany("""INSERT INTO jobs(id,project,target,task,state,created,cost,provider,model)
                VALUES(?, 'fixture','other','references','complete',9999999999,'0.000002','fake','test')""",
                [(str(uuid4()),) for _ in range(101)])
        sent = len(calls)
        with backend.running(home) as base:
            url = base + "/api/jobs/"
            read = lambda key: json.loads(backend.call(url + key))
            assert read("unsent")["state"] == "failed"
            assert read(saved["id"])["image"] == saved["image"]
            assert read(lost["id"])["state"] == "unknown"
            # Startup polls the original ID without a browser or a new submission.
            # Staged direct responses have no provider ID. Startup must finish them locally.
            for item in (pending, invalid, storage):
                for _ in range(300):
                    if read(item["id"])["state"] == "complete":
                        break
                    time.sleep(.03)
                assert read(item["id"])["image"] == saved["image"]
            assert len(json.loads(backend.call(base + "/api/jobs?project=fixture"))) == 101
            totals = read("costs?project=fixture")
            assert totals["reported"] == "0.120202" and read("costs?project=other")["reported"] is None
            job(base, 409, target=lost["target"], text="Duplicate")
            backend.call(url + lost["id"] + "/check/charged", method="POST")
            backend.call(url + lost["id"] + "/check/ended-uncharged", status=409, method="POST")
            assert read(lost["id"])["checked"]["disposition"] == "charged"
            job(base, 409, target="lost", text="Duplicate")
            for item in (invalid, storage):
                backend.call(url + item["id"] + "/resume", status=422, method="POST")
            backend.call(url + pending["id"] + "/resume", status=422, method="POST")
            assert wait(base, pending["id"])["state"] == "complete"
            assert [c[0] for c in calls[sent:]] == ["GET"]
    print("PASS crash recovery, duplicate protection, manual checks, local bytes and full-history costs")


def server():
    fast = SimpleNamespace(sleep=lambda s: None, time=time.time)
    with tempfile.TemporaryDirectory() as home, adapter() as (endpoint, calls, state):
        # A jobs table from before Phase 6 has no detail column. It is added and the old row still loads.
        import sqlite3
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("""CREATE TABLE jobs(id TEXT PRIMARY KEY, project TEXT, target TEXT, task TEXT, provider TEXT,
                model TEXT, created INTEGER, state TEXT, session TEXT, remote TEXT, cost TEXT, error TEXT, profile TEXT, inputs TEXT)""")
            db.execute("INSERT INTO jobs VALUES('old-job','fixture','F001','scenes','spicy','m',1,'complete','s',NULL,'0.01',NULL,NULL,NULL)")
        with backend.running(home) as base, patch.object(studio_inference, "time", fast):
            old = json.loads(backend.call(base + "/api/jobs?project=fixture"))
            assert [(j["id"], j["detail"], j["cost"]) for j in old] == [("old-job", None, "0.01")]
            generation.configure(base, endpoint)
            malformed = job(base, target="bad", text="MALFORMED")
            assert malformed["state"] == "unknown"
            job(base, 409, target="bad", text="Duplicate")
            backend.call(base + "/api/jobs/" + malformed["id"] + "/check/ended-uncharged", method="POST")
            assert wait(base, malformed["id"])["state"] == "failed"
            posts = lambda: [c for c in calls if c[0] == "POST" and c[1].endswith("/images/generations")]
            # Direct result. The body follows the adapter contract in TOOLS.md.
            done = job(base, **scene("@image1 Ada at the door.", render=dict(aspect="3:2", options=dict(seed=7))))
            body = posts()[-1][2]
            assert done["state"] == "complete" and done["cost"] == "0.04" and done["image"].startswith("data:image/png")
            assert body["model"] == "fiction-image" and body["n"] == 1 and body["aspect_ratio"] == "3:2"
            assert body["options"] == {"seed": 7} and len(body["input_references"]) == 1
            assert body["input_references"][0].startswith("data:image/png;base64,")
            assert done["detail"]["prompt_version"] == 3 and done["detail"]["inputs"][0]["id"] == "A-ADA"
            assert done["detail"]["settings"]["aspect"] == "3:2" and done["detail"]["settings"]["options"] == {"seed": 7}
            with patch("studio_jobs.image_result", return_value={"image": done["image"]}):
                fixed = job(base, **scene("@image1 fixed", render=dict(provider="openai", model="fixture", aspect="3:2", resolution="4k")))
                effective = fixed["detail"]["settings"]
                assert effective["size"] == "1536x1024" and "resolution" not in effective
            # A polled task.
            polled = job(base, target="F002", **scene("@image1 POLL"))
            assert polled["state"] == "complete" and polled["remote"] == "t-poll" and polled["cost"] == "0.03"
            # Polling fails after the task exists. Resume polls the same task and never submits again.
            down = job(base, target="F003", **scene("@image1 DOWN"))
            assert down["state"] == "recoverable" and down["remote"] == "t-down" and down["cost"] == "0.02"
            sent = len(posts())
            # An ID alone cannot authorize polling another adapter.
            with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
                db.execute("UPDATE jobs SET detail='{}' WHERE id=?", (down["id"],))
            backend.call(base + "/api/jobs/" + down["id"] + "/resume", status=422, method="POST")
            with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
                db.execute("UPDATE jobs SET detail=? WHERE id=?", (json.dumps(down["detail"]), down["id"]))
            state["down"] = False
            # A task belongs to the endpoint that issued it. After a URL change, Resume is refused until it is restored.
            generation.configure(base, endpoint.replace("127.0.0.1", "localhost"))
            body = json.loads(backend.call(base + "/api/jobs/" + down["id"] + "/resume", status=422, method="POST"))
            assert "original custom image endpoint" in body["detail"]
            generation.configure(base, endpoint)
            backend.call(base + "/api/jobs/" + down["id"] + "/resume", status=202, method="POST")
            resumed = wait(base, down["id"])
            assert resumed["state"] == "complete" and len(posts()) == sent
            # A terminal failure cannot resume. Missing billing information still needs a check.
            final = job(base, target="F003", **scene("@image1 FAIL"))
            assert final["state"] == "unknown" and final["remote"] == "t-fail" and final["terminal"] == "failed"
            body = json.loads(backend.call(base + "/api/jobs/" + final["id"] + "/resume", status=422, method="POST"))
            assert "already ended" in body["detail"]
            assert "Unresolved" in job(base, 409, target="F003", **scene("@image1 duplicate"))["detail"]
            backend.call(base + "/api/jobs/" + final["id"] + "/check/ended-uncharged", method="POST")
            # OpenAI sends a fixed size. The job records it instead of a resolution that was not sent.
            image = {"data": [{"b64_json": base64.b64encode(RESULT).decode()}]}
            with patch.object(studio_inference, "call", return_value=image) as api:
                sized = job(base, target="F004", **scene("@image1 sized", render=dict(provider="openai", model="image-test", aspect="3:2", resolution="4k")))
            assert sized["state"] == "complete" and b'1536x1024' in api.call_args.kwargs["multipart"][0]
            assert sized["detail"]["settings"]["size"] == "1536x1024" and "resolution" not in sized["detail"]["settings"]
            # An HTTP error fails the job with no task receipt.
            error = job(base, target="F004", **scene("@image1 ERROR"))
            assert error["state"] == "unknown" and error["remote"] is None and "HTTP 500" in error["error"]
            # Provider limits are refused before any request, never truncated or approximated.
            sent = len(calls)
            body = job(base, 422, **scene("@image1 wide", render=dict(provider="openai", model="image-test", aspect="16:9")))
            assert "16:9" in body["detail"]
            body = job(base, 422, **scene("@image1 seed", render=dict(provider="openai", model="image-test", aspect="3:2", options=dict(seed=1))))
            assert "option" in body["detail"]
            job(base, 422, **scene("@image1 reserved", render=dict(options=dict(image_urls="x"))))
            job(base, 422, **scene("@image1 gaze", inputs=[dict(scene("")["inputs"][0], role="Gaze")]))
            job(base, 409, **scene("@image1 swapped", inputs=[dict(scene("")["inputs"][0], digest="0" * 64)]))
            assert len(calls) == sent
            # Estimates create no job. Only SpicyAPI returns one.
            settings = json.loads(backend.call(base + "/api/settings"))
            ask = lambda **extra: json.loads(backend.call(base + "/api/jobs/estimate", json.dumps(dict(
                id=str(uuid4()), project="fixture", target="F001", task="scenes", text="A quiet hall",
                revision=settings["revision"], **extra)).encode()))
            assert ask()["estimate"] is None and "no estimate" in ask()["note"]
            count = len(json.loads(backend.call(base + "/api/jobs?project=fixture")))
            quote = {"estimatedCost": "0.05", "maxCharge": "0.08"}
            with patch.object(studio_inference, "call", return_value=quote) as api:
                out = ask(render=dict(provider="spicy", model="demo/text-to-image"))
            assert out["estimate"] == "0.05" and out["maximum"] == "0.08" and api.call_args.args[2] == "jobs/quote"
            assert api.call_args.args[3]["input"]["prompt"] == "A quiet hall"
            assert len(json.loads(backend.call(base + "/api/jobs?project=fixture"))) == count
            # Rewrite uses its own system prompt and needs an instruction.
            rewrite = job(base, task="prompts", text=json.dumps(dict(references=["@image1 Ada"], prompt="@image1 Ada")),
                          mode="rewrite", instruction="tighter framing")
            assert rewrite["text"] == "@image1 rewritten tighter" and rewrite["detail"]["instruction"] == "tighter framing"
            assert calls[-1][2]["messages"][0]["content"].startswith("Rewrite the supplied image prompt")
            job(base, 422, task="prompts", text="{}", mode="rewrite", instruction=" ")
            job(base, 422, task="analysis", text="Hello", render=dict(aspect="1:1"))
            # A merge hold blocks new jobs for both frames until it is released.
            hold = json.loads(backend.call(base + "/api/jobs/hold", json.dumps(
                dict(project="fixture", targets=["F002", "F003"])).encode()))
            assert {j["target"] for j in hold["jobs"]} == {"F002", "F003"}
            sent = len(calls)
            assert "merged" in job(base, 409, target="F003", **scene("@image1 held"))["detail"]
            assert len(calls) == sent
            assert job(base, target="F001", **scene("@image1 other frame"))["state"] == "complete"
            backend.call(base + "/api/jobs/hold/" + hold["token"], method="DELETE")
            assert job(base, target="F003", **scene("@image1 after"))["state"] == "complete"
            backend.call(base + "/api/jobs/hold", b'{"project":"fixture","targets":[]}', 422)
        # After a restart the request detail is still on every job.
        with backend.running(home) as base:
            again = json.loads(backend.call(base + "/api/jobs/" + done["id"]))
            assert again["detail"]["inputs"] == done["detail"]["inputs"] and again["image"] == done["image"]
            assert json.loads(backend.call(base + "/api/jobs/" + resumed["id"]))["state"] == "complete"
    print("PASS custom adapter direct, polled, resume, HTTP error, limits, estimate, rewrite, merge hold, restart")


def browser():
    from playwright.sync_api import sync_playwright, expect
    # F004 arrives with an imported expression binding, to be refused before any request.
    project = fixture("q.frames[3].inputs=[{asset:'A-ADA',slot:1,role:'Expression'}];q.frames[3].prompt='@image1 Ada bows.';")
    with tempfile.TemporaryDirectory() as home, adapter() as (endpoint, calls, _), backend.running(home) as base, \
            sync_playwright() as pw:
        generation.configure(base, endpoint)
        b = pw.chromium.launch()
        c = b.new_context(viewport={"width": 390, "height": 844})
        t = c.new_page()
        errors = []
        t.on("pageerror", lambda e: errors.append(str(e)))
        t.on("dialog", lambda d: d.accept())
        t.set_default_timeout(15000)
        t.goto(base + "/#studio=" + backend.TOKEN)

        def click(name, scope=None):
            if scope and scope.locator(".actions:not([open])").count() and name!="Edit scene":
                scope.locator(".actions summary").click()
            (scope or t).get_by_role("button", name=name, exact=True).first.click()

        def wide():
            assert t.evaluate("document.documentElement.scrollWidth <= innerWidth")

        def card(frame):
            return t.locator(".grid article", has=t.locator("small", has_text=frame + " ")).first

        def board():
            t.locator("nav button[data-id=Storyboard]").click()
            expect(t.locator("h1")).to_have_text("Storyboard")

        def edit(frame):
            board()
            click("Edit scene", card(frame))
            expect(t.locator(".framehead small")).to_contain_text(frame)

        def panel(name):
            box = t.locator("[data-panel=%s]" % name)
            if not box.evaluate("el => el.open"):
                box.locator("summary").first.click()
            return box

        def images():
            return [c for c in calls if c[1].endswith("/images/generations")]

        project["frames"][-1]["review"] = ["<b id=fixtureflag>review</b>"]
        project["queue"] = ["F005"]
        t.set_input_files("input[data-file=import]", dict(name="scenes.json", mimeType="application/json",
                                                          buffer=json.dumps(project).encode()))
        expect(t.locator("h1")).to_have_text("Storyboard")
        click("Queue")
        expect(t.locator("main")).to_contain_text("<b id=fixtureflag>review</b>")
        expect(t.locator("#fixtureflag")).to_have_count(0)
        edit("F001")
        head = t.locator(".framehead")
        expect(head).to_contain_text("CH001 · SC001 · lines 3–3")
        expect(head.locator(".insertion mark")).to_have_text("▲ F001")
        # Brief. Expression and gaze are written in text and saved with manual provenance.
        brief = panel("Brief")
        expect(brief.locator("summary")).to_contain_text("to write")
        brief.locator("[data-bc='0:expression']").fill("wary")
        brief.locator("[data-bc='0:gaze']").fill("at Bea")
        click("Save brief", brief)
        expect(t.locator("output")).to_contain_text("Saved")
        expect(panel("Brief").locator("summary")).to_contain_text("Edited by you")
        expect(panel("Brief").locator("[data-bc='0:expression']")).to_have_value("wary")
        # Resolve plan attaches approved masters in dependency order and lists what is missing.
        refs = panel("References")
        click("Resolve plan", refs)
        expect(t.locator(".inputrow")).to_have_count(2)
        expect(t.locator(".note")).to_contain_text("Missing · Hall · Location plate · Master not approved")
        expect(t.locator(".inputrow b").first).to_have_text("@image1 · Ada")
        click("Move down", t.locator(".inputrow").first)
        expect(t.locator(".inputrow b").first).to_have_text("@image1 · Bea")
        click("Move up", t.locator(".inputrow").nth(1))
        expect(t.locator(".inputrow b").first).to_have_text("@image1 · Ada")
        # Draft and Rewrite return a draft beside the prompt. Only Use draft replaces it.
        click("Draft prompt")
        expect(t.locator("#promptDraft")).to_have_value("@image1 @image2 drafted from the brief")
        expect(t.locator("#prompt")).to_have_value("")
        draft = json.loads([c for c in calls if c[1].endswith("/chat/completions")][-1][2]["messages"][-1]["content"])
        assert draft["brief"]["cast"][0]["expression"] == "wary" and draft["references"][0].startswith("@image1 Ada")
        click("Use draft")
        expect(t.locator("#prompt")).to_have_value("@image1 @image2 drafted from the brief")
        expect(panel("Prompt")).to_contain_text("Version 1 · drafted from brief")
        t.fill("#rewrite", "tighter framing")
        click("Rewrite")
        expect(t.locator("#draftBox h3")).to_have_text("Rewrite · tighter framing")
        expect(t.locator("#promptDraft")).to_have_value("@image1 @image2 rewritten tighter")
        t.fill("#promptDraft", "Edited locally")
        original_draft = t.locator("#promptDraft").element_handle()
        click("Save settings", panel("Render"))
        original_draft.wait_for_element_state("hidden")
        expect(t.locator("#promptDraft")).to_have_value("Edited locally")
        click("Discard draft")
        expect(t.locator("#promptDraft")).to_have_count(0)
        t.fill("#rewrite", "tighter framing")
        click("Rewrite")
        click("Use draft")
        expect(t.locator("#prompt")).to_have_value("@image1 @image2 rewritten tighter")
        expect(panel("Prompt")).to_contain_text("Version 2 · rewrite")
        expect(panel("Prompt")).to_contain_text("“tighter framing”")
        expect(panel("Prompt")).to_contain_text("Earlier versions (1)")
        # Render settings are saved with the scene and sent with the request.
        render = panel("Render")
        render.locator("#rprovider").select_option("openai")
        render.locator("#rmodel").fill("fixture")
        render.locator("#raspect").select_option("3:2")
        sent = len(images())
        click("Generate scene")
        expect(render.locator(".generate")).to_contain_text("openai · fixture")
        expect(render).to_contain_text("1536x1024")
        assert len(images()) == sent
        click("Use defaults", render)
        expect(render.locator(".generate")).to_contain_text("custom_image")
        render.locator("#raspect").select_option("3:2")
        render.locator("#roptions").fill("seed = 7")
        click("Save settings", render)
        expect(panel("Render").locator("summary")).to_contain_text("custom_image · 3:2")
        expect(panel("Render").locator(".generate span")).to_contain_text("custom_image · fiction-image")
        # The button names the scene's own provider. Unsaved overrides are saved and shown before anything is sent.
        sent = len(calls)
        render = panel("Render")
        render.locator("#rprovider").select_option("nano")
        render.locator("#rmodel").fill("nano-model")
        click("Generate scene")
        expect(t.locator("output")).to_contain_text("Check the provider shown")
        expect(panel("Render").locator(".generate span")).to_contain_text("nano · nano-model")
        assert len(calls) == sent
        render = panel("Render")
        render.locator("#rprovider").select_option("")
        render.locator("#rmodel").fill("")
        click("Save settings", render)
        expect(panel("Render").locator(".generate span")).to_contain_text("custom_image · fiction-image")
        sent = len(images())
        click("Generate scene")
        expect(t.locator("output")).to_contain_text("New take", timeout=12000)
        body = images()[-1][2]
        assert len(images()) == sent + 1 and body["aspect_ratio"] == "3:2" and body["options"] == {"seed": 7}
        assert body["prompt"] == "@image1 @image2 rewritten tighter" and len(body["input_references"]) == 2
        assert body["input_references"][0] == record(IMAGES["A-ADA"])["src"]
        click("History")
        take = t.locator(".grid article").first
        expect(take).to_contain_text("Prompt v2")
        expect(take).to_contain_text("Reported cost $0.04")
        expect(take).to_contain_text("custom_image · fiction-image · 3:2")
        expect(take).to_contain_text("@image1 A-ADA, @image2 A-BEA")
        click("Select master", take)
        expect(t.locator(".grid article").first).to_contain_text("Selected")
        click("Record approval", t.locator(".grid article").first)
        expect(t.locator("output")).to_contain_text("Saved")
        # F002 takes F001's approved selected take as its last input.
        edit("F002")
        refs = panel("References")
        click("Resolve plan", refs)
        click("Attach previous frame", refs)
        expect(t.locator(".note")).to_contain_text("Attached F001 v1 last")
        expect(t.locator(".inputrow").last).to_contain_text("Previous frame F001 v1")
        expect(t.locator(".inputrow").last).to_contain_text("Continuity")
        # A prompt edit after the master flags F001. Mark reviewed clears it.
        edit("F001")
        t.fill("#prompt", "@image1 @image2 Ada, wary, eyes on Bea.")
        click("Save scene")
        expect(t.locator(".framehead .flags")).to_contain_text("Prompt changed since master")
        click("Mark reviewed", t.locator(".framehead"))
        expect(t.locator(".framehead .flags")).to_have_count(0)
        # Every panel fits at phone widths and on desktop.
        for name in ("Brief", "References", "Prompt", "Render", "Takes"):
            panel(name)
        for width in (320, 360, 412, 1280):
            t.set_viewport_size({"width": width, "height": 844})
            wide()
        t.set_viewport_size({"width": 390, "height": 844})
        # An imported expression binding is refused before any request.
        edit("F004")
        sent = len(calls)
        click("Generate scene")
        expect(t.locator("output")).to_contain_text("not as a reference")
        assert len(calls) == sent
        # Structural edits. An approved frame needs an explicit unlock.
        board()
        click("Move anchor", card("F001"))
        expect(t.locator("output")).to_contain_text("Unlock it")
        click("Split frame", card("F003"))
        click("Preview")
        expect(t.locator(".struct")).to_contain_text("F003A is a new lettered insert")
        click("Apply")
        expect(t.locator("output")).to_contain_text("Split · F003A added after F003")
        expect(card("F003A")).to_be_visible()
        click("Undo Split F003")
        expect(t.locator("output")).to_contain_text("Undid Split F003")
        expect(t.locator(".grid article small", has_text="F003A ")).to_have_count(0)
        click("Move anchor", card("F003"))
        choice = [o for o in t.locator("#structOption option").all_inner_texts() if "Ada turned the key." in o]
        click("Preview")
        t.locator("#structOption").select_option(index=0)
        t.locator("#structOption").select_option(label=choice[0])
        expect(t.locator("[data-act=structApply]")).to_be_disabled()
        click("Preview")
        expect(t.locator(".struct")).to_contain_text("Takes, master and ID stay")
        # Choosing another sentence after the preview needs a new preview before Apply.
        t.locator("#structOption").select_option(index=0)
        expect(t.get_by_role("button", name="Apply", exact=True)).to_be_disabled()
        t.locator("#structOption").select_option(label=choice[0])
        click("Preview")
        click("Apply")
        expect(t.locator("output")).to_contain_text("Anchor moved · F003")
        expect(card("F003")).to_contain_text("Anchor moved · review")
        click("Merge with next", card("F003"))
        expect(t.locator(".struct")).to_contain_text("F003 keeps its ID, takes and master")
        click("Apply")
        expect(t.locator("output")).to_contain_text("Merged F004 into F003")
        expect(t.locator(".grid article small", has_text="F004 ")).to_have_count(0)
        click("Undo Merge F004 into F003")
        expect(t.locator("output")).to_contain_text("Undid")
        expect(card("F004")).to_be_visible()
        wide()
        # Offline after reload: the editor, takes and metadata stay readable.
        t.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        c.set_offline(True)
        t.reload()
        click("Open story")
        edit("F001")
        expect(panel("Takes")).to_contain_text("Prompt v2")
        expect(panel("Prompt")).to_contain_text("Earlier versions")
        wide()
        board()
        click("Unlock", card("F001"))
        expect(card("F001").locator("[data-act=frameLock]")).to_have_count(1)
        click("Merge with next", card("F001"))
        expect(t.locator(".struct")).to_contain_text("Reconnect")
        expect(t.locator("[data-act=structApply]")).to_be_disabled()
        click("Undo Unlock F001")
        expect(card("F001").locator("[data-act=frameUnlock]")).to_have_count(1)
        card("F001").locator(".actions summary").click()
        expect(card("F001").get_by_role("button", name="Unlock", exact=True)).to_be_visible()
        assert not errors, errors
        b.close()
    print("PASS scene editor browser workflow: brief, resolve, reorder, draft, rewrite, render, take, previous frame, flags, structure, widths, offline")


if __name__ == "__main__":
    contract()
    recovery()
    server()
    browser()
