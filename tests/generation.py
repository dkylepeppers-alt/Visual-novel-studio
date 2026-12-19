"""Real local HTTPS transport, synthetic provider responses and no vendor credentials."""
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
import tempfile
from threading import Thread
import time
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
import backend
import studio_inference
from studio_settings import Settings
import studio_settings


def png():
    buf=BytesIO()
    Image.new("RGB",(48,32),"blue").save(buf,"PNG")
    return buf.getvalue()


@contextmanager
def local_provider():
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path,data,self.headers.get("Authorization")))
            if self.path=="/v1/chat/completions":
                answer="A synthetic chapter."
                if data["messages"][0]["content"].startswith("Extract illustration"):
                    part=json.loads(data["messages"][-1]["content"])["passages"][0]
                    answer=json.dumps({"facts":[dict(kind="location",name="Pond",field="sound",value="quiet",
                        passage=part["id"],quote="pond",provenance="explicit",confidence=1,
                        scope="persistent",timeline="main",time=None)]})
                result={"choices":[{"message":{"content":answer}}],"usage":{"total_tokens":101}}
            else:
                result={"data":[{"b64_json":base64.b64encode(png()).decode()}],"cost":"0.035"}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

    with tempfile.TemporaryDirectory() as folder:
        cert,key=[str(Path(folder)/f) for f in ("cert.pem","key.pem")]
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",key,
                        "-out",cert,"-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1"],
                       capture_output=True,check=True)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert,key)
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server,patch.dict(os.environ,SSL_CERT_FILE=cert):
            server.socket=ctx.wrap_socket(server.socket,server_side=True)
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                yield "https://127.0.0.1:%d/v1"%server.server_port,received
            finally:
                server.shutdown()
                worker.join()


def configure(base,endpoint):
    url=base+"/api/settings"
    data=json.loads(backend.call(url))
    defaults=data["defaults"]
    for key in ("assistant","prompts"):
        defaults[key].update(provider="custom_text",model="fiction-text")
    for key in ("references","scenes"):
        defaults[key].update(provider="custom_image",model="fiction-image")
    payload=dict(revision=data["revision"],defaults=defaults,
                 endpoints={"custom_text":endpoint,"custom_image":endpoint},
                 keys={"custom_text":"test-only","custom_image":"test-only"})
    return json.loads(backend.call(url,json.dumps(payload).encode(),method="PUT"))


def run(base,task,**extra):
    url=base+"/api/jobs"
    payload=dict(id=str(uuid4()),project="fixture",target="demo",task=task,text="Hello",revision=1)
    payload.update(extra)
    body=json.dumps(payload).encode()
    backend.call(url,body,202)
    backend.call(url,body,409)
    for _ in range(200):
        result=json.loads(backend.call(url+"/"+payload["id"]))
        if result["state"]!="running":
            return result
        time.sleep(.03)
    raise AssertionError("No job result")


def adapter_checks():
    from types import SimpleNamespace
    from studio_jobs import Job
    settings=Settings()
    sample=Job(id=str(uuid4()),project="demo",target="frame",task="prompts",text="A pond",revision=0)
    # Fresh settings route prompt rewrites to the Assistant profile.
    assert studio_settings.task_profile(settings.defaults,"prompts") is settings.defaults.assistant
    settings.defaults.prompts_same=False
    profile=settings.defaults.prompts
    profile.model="sample"
    def fake_cli(args,**kwargs):
        command=args[0]
        assert "A pond" not in " ".join(args)
        assert not any(k.endswith("_API_KEY") for k in kwargs["env"])
        if command=="codex":
            assert "read-only" in args and b"A pond" in kwargs["input"]
            Path(args[args.index("--output-last-message")+1]).write_text("Codex result")
            raw=b""
        elif command=="claude":
            assert args[args.index("--tools")+1]=="" and b"A pond" in kwargs["input"]
            raw=b"Claude result"
        else:
            assert "A pond" in Path(args[args.index("--prompt-file")+1]).read_text()
            raw=b'Welcome\n{"text":"Grok result","stopReason":"end"}'
        return SimpleNamespace(returncode=0,stdout=raw)
    with patch.object(studio_inference,"check_account"),patch.object(subprocess,"run",side_effect=fake_cli):
        for name,expected in (("chatgpt","Codex"),("claude","Claude"),("grok","Grok")):
            profile.provider=name
            assert studio_inference.text_result(settings,sample)["text"]==expected+" result"
    for name in ("nano","spicy","openai","anthropic","xai"):
        profile.provider=name
        settings.keys[name]="dummy"
        answer={"content":[{"type":"text","text":"demo"}]} if name=="anthropic" else {
            "choices":[{"message":{"content":"demo"}}]}
        env={k:"" for k in ("OPENAI_API_KEY","ANTHROPIC_API_KEY","NANOGPT_API_KEY","XAI_API_KEY","SPICYAPI_API_KEY")}
        with patch.dict(os.environ,env),patch.object(studio_inference,"transfer",return_value=json.dumps(answer).encode()) as send:
            assert studio_inference.text_result(settings,sample)["text"]=="demo"
            url,method,content,headers=send.call_args.args
            assert method=="POST" and json.loads(content)["model"]=="sample"
            if name=="anthropic":
                assert url.endswith("/messages") and headers["x-api-key"]=="dummy"
            else:
                assert url.endswith("/chat/completions") and headers["Authorization"]=="Bearer dummy"
            if name=="spicy":
                # SpicyAPI chat is OpenAI-compatible at the origin's /v1, not under the native /api/v1 task base.
                assert url=="https://api.spicyapi.ai/v1/chat/completions",url
    from fastapi import HTTPException
    for raw,expected in ((2e-06,"0.000002"),("1E-3","0.001"),(0.035,"0.035"),(3,"3"),("0.50","0.5"),
                         (-1,None),(True,None),("nan",None),("inf",None),("free",None),(None,None),
                         ("1e1000000000",None),("1e-1000000000",None),("1"*40,None),(0,"0"),("0E-1000000",None)):
        assert studio_inference.cost({"cost":raw})==expected,(raw,expected)
    assert studio_inference.cost({"usage":{"cost":1.5e-05}})=="0.000015"
    seen=[]
    studio_inference.cost({"cost":2e-06},lambda *a:seen.append(a))
    assert seen==[("cost","0.000002")]
    untagged=Job(id=str(uuid4()),project="demo",target="Pond",task="references",text="Use @image1 for identity",revision=0)
    settings.defaults.references.provider="nano"
    with patch.object(studio_inference,"call") as send:
        try:
            studio_inference.image_result(settings,untagged,None)
            raise AssertionError("Unresolved reference tag accepted")
        except HTTPException as exc:
            assert exc.status_code==422 and "@image" in exc.detail
        assert not send.called
    ref=dict(digest=hashlib.sha256(png()).hexdigest(),data=base64.b64encode(png()).decode())
    job=Job(id=str(uuid4()),project="demo",target="frame",task="scenes",text="@image1",revision=0,references=[ref])
    image={"data":[{"b64_json":ref["data"]}]}
    # Phase 6. OpenAI offers three sizes. Another aspect is refused before any request, never approximated.
    settings.defaults.scenes.provider="openai"
    with patch.object(studio_inference,"call") as send:
        try:
            studio_inference.image_result(settings,job,None)
            raise AssertionError("Unsupported aspect accepted")
        except HTTPException as exc:
            assert exc.status_code==422 and "16:9" in exc.detail
        assert not send.called
    for name in ("nano","openai","xai"):
        settings.defaults.scenes.provider=name
        settings.defaults.scenes.aspect="3:2" if name=="openai" else "16:9"
        with patch.object(studio_inference,"call",return_value=image) as send:
            result=studio_inference.image_result(settings,job,None)
            assert result["image"].startswith("data:image/png;base64,")
            path,body=send.call_args.args[2:]
            if name=="xai":
                assert body["image"]["url"]==result["image"] and path=="images/edits"
            elif name=="openai":
                assert png() in send.call_args.kwargs["multipart"][0] and path=="images/edits"
                assert b'name="size"\r\n\r\n1536x1024' in send.call_args.kwargs["multipart"][0]
            else:
                assert body["input_references"]==[result["image"]]
    print("PASS CLI invocation, text API, image adapter payloads, cost notation and reference tags")


def check():
    adapter_checks()
    with tempfile.TemporaryDirectory() as home,local_provider() as (endpoint,calls):
        initial=Settings().model_dump()
        initial["keys"]["custom_text"]="old-key"
        initial["endpoints"]["custom_text"]=endpoint
        initial["defaults"].update(session_cents=0,project_cents=0)
        path=Path(home)/"providers.json"
        path.write_text(json.dumps(initial))
        path.chmod(0o600)
        with backend.running(home) as base:
            assert b"old-key" not in path.read_bytes()
            previous=json.loads(backend.call(base+"/api/settings"))
            assert previous["profiles"]["custom_text"]["stored"]
            settings=configure(base,endpoint)
            assert "session_cents" not in settings["defaults"]
            backend.call(base+"/api/jobs",b"{}",401,headers={})
            assert run(base,"analysis")["text"]=="A synthetic chapter."
            assert run(base,"prompts")["text"]=="A synthetic chapter."
            result=run(base,"references",framing="face")
            assert result["image"].startswith("data:image/png;base64,")
            assert "head and bare shoulders" in calls[-1][1]["prompt"]
            ref=dict(digest=hashlib.sha256(png()).hexdigest(),data=base64.b64encode(png()).decode())
            source=dict(slot=1,role="Identity",source="asset",id="A1",version="v1",digest=ref["digest"])
            scene=run(base,"scenes",text="@image1 a scene",references=[ref],inputs=[source])
            assert scene["cost"]=="0.035" and calls[-1][1]["input_references"]==[result["image"]]
            assert scene["detail"]["inputs"]==[source] and scene["detail"]["settings"]["model"]=="fiction-image"
            assert all(auth=="Bearer test-only" for _,_,auth in calls)
            # Phase 6. Unresolved tags, bytes without source identities and gaze bindings stop before a receipt.
            bad=dict(id=str(uuid4()),project="fixture",target="demo",task="scenes",text="@image1",revision=1)
            backend.call(base+"/api/jobs",json.dumps(bad).encode(),422)
            backend.call(base+"/api/jobs",json.dumps(dict(bad,id=str(uuid4()),references=[ref])).encode(),409)
            backend.call(base+"/api/jobs",json.dumps(dict(bad,id=str(uuid4()),references=[ref],inputs=[dict(source,role="Expression")])).encode(),422)
            assert len(calls)==4
        with backend.running(home) as base:
            assert json.loads(backend.call(base+"/api/jobs/"+scene["id"]))["image"]==scene["image"]
            assert len(json.loads(backend.call(base+"/api/jobs?project=fixture")))==4
            assert b"test-only" not in path.read_bytes()
            stale=dict(id=str(uuid4()),project="fixture",target="stale",task="analysis",text="Hello",revision=99)
            assert "another window" in json.loads(backend.call(base+"/api/jobs",json.dumps(stale).encode(),409))["detail"]
            with patch.object(studio_inference,"image_data",side_effect=studio_inference.HTTPException(422,"Bad image.")):
                broken=run(base,"scenes",target="broken",text="A scene")
            assert broken["state"]=="recoverable" and broken["cost"]=="0.035"
            settings=json.loads(backend.call(base+"/api/settings"))
            settings["defaults"]["references"].update(provider="spicy",model="demo/text-to-image")
            backend.call(base+"/api/settings",json.dumps(dict(revision=1,defaults=settings["defaults"],
                         endpoints={"custom_text":endpoint,"custom_image":endpoint},keys={})).encode(),method="PUT")
            with patch.object(studio_inference,"call",side_effect=[{"taskId":"demo-task"},OSError()]) as api:
                failed=run(base,"references",revision=2)
                assert failed["remote"]=="demo-task" and failed["state"]=="interrupted"
                assert api.call_count==2
            with patch.object(studio_inference,"call",side_effect=[{"taskId":"created-task","cost":"0.04"},OSError()]):
                created=run(base,"references",target="created",revision=2)
                assert created["state"]=="recoverable" and created["cost"]=="0.04" and created["remote"]=="created-task"
            from types import SimpleNamespace
            polls=[{"taskId":"poll-task"},{"state":"running","cost":"0.03"},
                   {"state":"succeeded","output":{"assets":[{"url":"https://example.org/test.png"}]}}]
            with patch.object(studio_inference,"call",side_effect=polls),patch.object(studio_inference,"transfer",return_value=png()),\
                 patch.object(studio_inference,"time",SimpleNamespace(sleep=lambda s:None)):
                polled=run(base,"references",target="polled",revision=2)
                assert polled["state"]=="complete" and polled["cost"]=="0.03" and polled["image"].startswith("data:image/png")
            with patch.object(studio_inference,"call",side_effect=[{"taskId":"cost-task"},{"state":"failed","cost":2e-06}]):
                charged=run(base,"references",target="charged",revision=2)
                assert charged["terminal"]=="failed"
                backend.call(base+"/api/jobs/"+charged["id"]+"/resume",status=422,method="POST")
                assert charged["state"]=="recoverable" and charged["cost"]=="0.000002" and charged["remote"]=="cost-task"
            with patch.object(studio_inference,"call",return_value={"state":"succeeded","output":{"assets":[{"url":"https://example.org/test.png"}]}}) as api, patch.object(studio_inference,"transfer",return_value=png()):
                url=base+"/api/jobs/"+failed["id"]
                backend.call(url+"/resume",status=202,method="POST")
                for _ in range(100):
                    job=json.loads(backend.call(url))
                    if job["state"]!="running":
                        break
                    time.sleep(.03)
                assert job["state"]=="complete"
                assert api.call_count==1 and api.call_args.args[2].startswith("jobs/recordInfo")
    print("PASS encrypted migration, local HTTPS inference, ordered references, deduplication, restart, resume, stale settings, costs kept on failure")


if __name__=="__main__":
    check()


def browser_check():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as home,local_provider() as (endpoint,calls),backend.running(home) as base,sync_playwright() as pw:
        configure(base,endpoint)
        browser=pw.chromium.launch()
        page=browser.new_page(viewport={"width":360,"height":800})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(9000)
        page.goto(base+"/#studio="+backend.TOKEN)
        def click(name):
            page.get_by_role("button",name=name,exact=True).first.click()
        click("New story")
        page.fill("#story","The pond was quiet.")
        click("Plan scenes")
        click("Story")
        click("Analysis")
        click("Analyze manuscript")
        expect(page.locator("#analysis")).to_have_value("A synthetic chapter.",timeout=8500)
        expect(page.locator("#analysisJob")).to_contain_text("complete")
        click("Save analysis")
        click("Assets")
        page.fill("#refname","Pond")
        click("New manual reference")
        expect(page.locator("output")).to_contain_text("Saved")
        row=page.locator("details.refrow",has_text="Pond")
        row.locator("summary").click()
        row.locator("textarea").fill("Moonlight")
        row.get_by_role("button",name="Generate reference",exact=True).click()
        expect(page.locator("output")).to_contain_text("Take added",timeout=8500)
        expect(page.locator("article img")).to_have_count(1,timeout=8500)
        click("Scenes")
        click("Edit scene")
        click("Draft prompt")
        # Phase 6. The draft waits beside the prompt. Nothing replaces the prompt until Use draft.
        expect(page.locator("#promptDraft")).to_have_value("A synthetic chapter.",timeout=8500)
        expect(page.locator("#prompt")).to_have_value("")
        click("Use draft")
        expect(page.locator("#prompt")).to_have_value("A synthetic chapter.")
        expect(page.locator("[data-panel=Prompt]")).to_contain_text("drafted from brief")
        click("Save scene")
        # Phase 6 refuses an expression or gaze binding when it is added. Imported ones are covered in tests/scenes.py.
        sent=len(calls)
        expect(page.locator("output")).to_contain_text("Saved")
        # The toast appears before the editor redraws. Let the redraw finish so the injected role survives.
        page.wait_for_timeout(400)
        page.evaluate("""() => {
          const s=document.querySelector('#role'),o=document.createElement('option')
          o.text='Expression';s.add(o);s.value='Expression'
          document.querySelector('[data-act=bind]').click()
        }""")
        expect(page.locator("output")).to_contain_text("not as a reference")
        expect(page.locator(".inputrow")).to_have_count(0)
        assert len(calls)==sent
        # Another window saves provider settings; the next tap reports it and loads them without losing the draft.
        current=json.loads(backend.call(base+"/api/settings"))
        backend.call(base+"/api/settings",json.dumps(dict(revision=current["revision"],defaults=current["defaults"],
                     endpoints={"custom_text":endpoint,"custom_image":endpoint},keys={})).encode(),method="PUT")
        page.fill("#prompt","A synthetic chapter.")
        # A failed reload keeps the loaded settings and the controls usable for a retry.
        page.route("**/api/settings",lambda route:route.abort())
        click("Generate scene")
        expect(page.locator("output")).to_contain_text("could not load them")
        page.unroute("**/api/settings")
        expect(page.locator("[data-act=generate][data-id=scenes]")).to_be_enabled()
        click("Generate scene")
        expect(page.locator("output")).to_contain_text("Studio loaded the new settings")
        expect(page.locator("#prompt")).to_have_value("A synthetic chapter.")
        assert len(calls)==sent
        click("Save scene")
        click("Generate scene")
        expect(page.locator("output")).to_contain_text("New take",timeout=8500)
        click("More ▾")
        click("History")
        expect(page.locator("article img")).to_have_count(1)
        expect(page.get_by_text("Select master",exact=True)).to_have_count(1)
        click("More ▾")
        click("Queue")
        expect(page.locator("#jobList article")).to_have_count(4)
        expect(page.locator("#jobList summary").first).to_contain_text("$0.07 reported")
        page.locator("#jobList summary").first.click()
        expect(page.locator("#jobList")).to_contain_text("Cost not reported")
        for width in (320,360,390,412,1024):
            page.set_viewport_size({"width":width,"height":800})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width":360,"height":800})
        assert len(calls)==4 and not errors,errors
        click("Story")
        page.locator("#engine > summary").click()
        page.fill("#analysis","Preserve these notes")
        page.select_option("#depth","Detailed")
        current=json.loads(backend.call(base+"/api/settings"))
        current["defaults"]["assistant"].update(model="new-fiction-model",tokens=3072)
        backend.call(base+"/api/settings",json.dumps(dict(revision=current["revision"],defaults=current["defaults"],
                     endpoints={"custom_text":endpoint,"custom_image":endpoint},keys={})).encode(),method="PUT")
        click("Start structured analysis")
        expect(page.locator("#engineProvider")).to_contain_text("new-fiction-model")
        expect(page.locator("#engineReserve")).to_have_text("3072")
        expect(page.locator(".generate")).to_contain_text("new-fiction-model")
        expect(page.locator("#analysis")).to_have_value("Preserve these notes")
        expect(page.locator("#depth")).to_have_value("Detailed")
        assert len(calls)==4
        click("Start structured analysis")
        click("Save production draft")
        assert calls[-1][1]["model"]=="new-fiction-model"
        # The saved draft is previewed by the server against committed records, then committed explicitly.
        expect(page.locator("#analysis")).to_have_value("Preserve these notes")
        click("Save analysis")
        click("Preview changes")
        expect(page.locator("#draftPreview")).to_contain_text("1 new record")
        click("Commit to production records")
        expect(page.locator("#draftRecords")).to_contain_text("This draft is committed")
        click("Assets")
        click("Locations")
        expect(page.locator(".record")).to_contain_text("LOC001 · Pond")
        page.locator(".record details summary").click()
        expect(page.locator(".record [data-field=sound]")).to_have_value("quiet")
        click("Open in text")
        expect(page.locator("#cited")).to_have_text("pond")
        click("Timeline")
        expect(page.locator("#state")).to_contain_text("quiet")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert len(calls)==5 and not errors,errors
        # Targeted regeneration sends only the cited passage and the record's name.
        click("Assets")
        click("Locations")
        page.locator(".record details summary").click()
        click("Regenerate from citations")
        expect(page.locator("#runStatus")).to_contain_text("1 selected passage")
        expect(page.locator("#runStatus")).to_be_visible()
        click("Save production draft")
        sent=json.loads(calls[-1][1]["messages"][-1]["content"])
        assert [x["id"] for x in sent["passages"]]==["P000001"]
        assert '["Pond"]' in calls[-1][1]["messages"][0]["content"]
        click("Preview changes")
        expect(page.locator("#draftPreview")).to_contain_text("0 new records")
        click("Commit to production records")
        # A selected chapter run from Chapters, limited to one category.
        click("Chapters")
        page.locator(".chapterPick").first.check()
        page.select_option("#runKind","location")
        click("Analyze selected chapters")
        expect(page.locator("#runStatus")).to_be_visible()
        click("Save production draft")
        click("Preview changes")
        click("Commit to production records")
        click("Overview")
        expect(page.locator(".counts")).to_contain_text("Locations · 1")
        assert len(calls)==7 and not errors,errors
        browser.close()
    print("PASS browser to local HTTPS provider, analysis, prompt, asset, take, receipts")
