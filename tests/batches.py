"""Local-only Phase 7 acceptance checks. Never contact a vendor."""
import json
import tempfile
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import backend
import generation
import studio_inference


def item(i,task="scenes",project="batch"):
    return dict(id=str(uuid4()),project=project,task=task,target=f"T{i}",text=f"Room {i}",revision=2)


def post(base,path,data=None,status=200):
    return json.loads(backend.call(base+"/api/"+path,json.dumps(data).encode(),status,method="POST"))


def receipts(base):
    return json.loads(backend.call(base+"/api/jobs?project=batch"))


def until(test):
    for _ in range(300):
        if test():
            return
        time.sleep(.05)
    raise AssertionError("Timed out waiting for queue")



def crash_worker(home,port):
    """A disposable real server with a transport blocked after dispatch, task creation and download start."""
    import os
    from pathlib import Path
    import uvicorn
    import studio_server
    os.environ["VNS_KEY_FILE"]=str(Path(home)/"test-master.key")
    def transfer(url,method="GET",payload=None,headers=None,external=False):
        if method=="POST":
            prompt=json.loads(payload)["prompt"]
            (Path(home)/prompt).write_text("submitted")
            if prompt!="Room 30":
                return json.dumps({"task_id":prompt.replace(" ","-")}).encode()
        elif url.endswith("Room-32"):
            return json.dumps({"status":"succeeded","data":[{"url":"https://example.invalid/image"}]}).encode()
        (Path(home)/("download" if external else "poll" if method=="GET" else "sending")).touch()
        threading.Event().wait(60)
        raise TimeoutError
    studio_inference.transfer=transfer
    uvicorn.run(studio_server.create_app(home,backend.TOKEN,port),host="127.0.0.1",port=port,log_level="error")


def crash():
    import base64
    import multiprocessing
    from pathlib import Path
    import socket
    with tempfile.TemporaryDirectory() as home:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        process=multiprocessing.get_context("spawn").Process(target=crash_worker,args=(home,port))
        process.start()
        try:
            base=f"http://127.0.0.1:{port}"
            def ready():
                try:
                    return backend.call(base+"/api/status")
                except OSError:
                    return False
            until(ready)
            endpoint="https://example.invalid/v1"
            settings=generation.configure(base,endpoint)
            settings["defaults"]["concurrency"]=3
            backend.call(base+"/api/settings",json.dumps(dict(revision=1,defaults=settings["defaults"],
                endpoints={"custom_image":endpoint,"custom_text":endpoint},keys={})).encode(),method="PUT")
            post(base,"batches",dict(revision=1,items=[item(i) for i in (30,31,32)]),202)
            until(lambda:all((Path(home)/stage).exists() for stage in ("sending","poll","download")))
        finally:
            process.kill()
            process.join(5)
        calls=[]
        def resume(url,method="GET",payload=None,headers=None,external=False):
            calls.append((method,url.rsplit("/",1)[-1]))
            return json.dumps({"status":"succeeded","data":[{"b64_json":base64.b64encode(generation.png()).decode()}]}).encode()
        with patch.object(studio_inference,"transfer",side_effect=resume),backend.running(home) as base:
            until(lambda:sum(j["state"]=="complete" for j in receipts(base))==2)
            assert sorted(calls)==[("GET","Room-31"),("GET","Room-32")]
            unknown=next(j for j in receipts(base) if j["target"]=="T30")
            assert unknown["state"]=="unknown"
            post(base,"jobs",item(30),409)
            post(base,"batches",dict(revision=1,items=[item(30)]),409)
            post(base,"jobs/"+unknown["id"]+"/check/charged")
            post(base,"jobs",item(30),409)
            post(base,"batches",dict(revision=2,items=[item(30)]),409)
            post(base,"jobs/"+unknown["id"]+"/check/ended-uncharged",status=409)
            assert len(calls)==2
    print("PASS process kill across dispatch, polling and download with zero repeat submissions")


def server():
    with tempfile.TemporaryDirectory() as home, generation.local_provider() as (endpoint,calls):
        started=[]
        release=threading.Event()
        original=studio_inference.transfer
        def slow(url,method="GET",payload=None,headers=None,external=False):
            if url.endswith("images/generations"):
                started.append(json.loads(payload)["prompt"])
                release.wait(6)
            return original(url,method,payload,headers,external)
        with patch.object(studio_inference,"transfer",slow),backend.running(home) as base:
            settings=generation.configure(base,endpoint)
            settings["defaults"]["concurrency"]=2
            backend.call(base+"/api/settings",json.dumps(dict(revision=1,defaults=settings["defaults"],
                endpoints={"custom_image":endpoint,"custom_text":endpoint},keys={})).encode(),method="PUT")
            jobs=[item(i,"references" if i%2 else "scenes") for i in range(8)]
            def enqueue(items,status=202):
                return post(base,"batches",dict(revision=5,items=items),status)
            enqueue([jobs[0],item(0)],422)
            assert not receipts(base)
            batch=enqueue(jobs)["batch"]
            until(lambda:len(started)==2)
            prefix="batches/"+batch+"/"
            assert post(base,prefix+"pause")["changed"]==6
            assert started==["Room 0","Room 1"]
            post(base,"jobs",item(0),409)
            enqueue([item(0)],409)
            post(base,"jobs",item(2),409)
            enqueue([item(9),item(2)],409)
            assert len(receipts(base))==8
            assert len(started)==2
            release.set()
            until(lambda:sum(j["state"]=="complete" for j in receipts(base))==2)
            assert post(base,prefix+"resume")["changed"]==6
            until(lambda:all(j["state"]=="complete" for j in receipts(base)))
            assert started==[j["text"] for j in jobs]
            assert sorted(j["position"] for j in receipts(base))==list(range(1,9))
            costs=json.loads(backend.call(base+"/api/jobs/costs?project=batch"))
            assert costs["batches"][batch]["reported"]=="0.28"
            release.clear()
            extra=[item(i) for i in range(10,16)]
            other=enqueue(extra)["batch"]
            until(lambda:len(started)==10)
            assert post(base,"batches/"+other+"/pause")["changed"]==4
            release.set()
            until(lambda:all(j["state"]!="running" for j in receipts(base)))
            sync={extra[2]["id"]:None,extra[3]["id"]:dict(extra[3],text="Edited"),extra[4]["id"]:extra[4]}
            result=post(base,"batches/sync",dict(project="batch",revision=6,items=sync))
            assert set(result["invalidated"])==set(list(sync)[:2])
            assert post(base,"batches/"+other+"/cancel")["changed"]==2
            assert len(started)==10
            assert {j["state"] for j in receipts(base) if j["target"] in ("T12","T13")}=={"failed"}
            # Leave a committed, unsent batch for startup with no tab.
            with patch("studio_batches.Scheduler.claim",return_value=None):
                persisted=enqueue([item(20),item(21)])["batch"]
        with backend.running(home) as base:
            until(lambda:all(j["state"]=="complete" for j in receipts(base) if j["batch"]==persisted))
            # The two blocked sockets may reach the HTTPS fixture in either order after release.
            # The transport entry order above is the dispatch order.
            assert sorted(c[1]["prompt"] for c in calls)==sorted(f"Room {i}" for i in [*range(8),10,11,20,21])
            assert not any("Room" in json.dumps(j) for j in receipts(base))
            quote=item(22)
            quote["render"]=dict(provider="spicy",model="demo/text-to-image")
            with patch.object(studio_inference,"call",side_effect=[{"estimatedCost":"0.15"},{"taskId":"synth"},
                    {"state":"succeeded","cost":"0.11","output":{"assets":[{"url":"https://example.invalid/result"}]}}]), \
                 patch.object(studio_inference,"transfer",return_value=generation.png()):
                post(base,"jobs/estimate",quote)
                quoted=post(base,"batches",dict(revision=7,items=[quote]),202)["batch"]
                until(lambda:receipts(base)[0]["state"]=="complete")
                summary=json.loads(backend.call(base+"/api/jobs/costs?project=batch"))
                assert summary["estimate"]=="0.15" and summary["batches"][quoted]["reported"]=="0.11"
            with patch("studio_batches.Scheduler.claim",return_value=None):
                post(base,"batches",dict(revision=8,items=[item(25)]),202)
                generation.configure(base,endpoint)
            until(lambda:receipts(base)[0]["state"]=="failed")
            assert "settings" in receipts(base)[0]["error"] and len(calls)==12
            retry=dict(item(25),revision=3)
            post(base,"batches",dict(revision=9,items=[retry]),202)
            until(lambda:receipts(base)[0]["state"]=="complete")
            assert len(calls)==13
            # Linked project publications invalidate the old revision before dispatch.
            project=dict(format="vns/1",title="Demo",frames=[],assets=[],queue=[],manuscript="Demo",provider="Custom")
            link=post(base,"projects",project,201)
            with patch("studio_batches.Scheduler.claim",return_value=None):
                post(base,"batches",dict(revision=9,disk=link,items=[dict(item(26),revision=3)]),202)
                backend.call(base+"/api/projects/"+link["id"]+"?revision=1",json.dumps(dict(project,title="Changed")).encode(),method="PUT")
            until(lambda:receipts(base)[0]["state"]=="failed")
            assert "Disk revision changed" in receipts(base)[0]["error"] and len(calls)==13
    print("PASS two slots, FIFO, pause/resume/cancel, duplicates, edits, restart, estimates and charges")


def browser():
    from playwright.sync_api import sync_playwright,expect
    with tempfile.TemporaryDirectory() as home,generation.local_provider() as (endpoint,calls),backend.running(home) as base,sync_playwright() as pw:
        generation.configure(base,endpoint)
        browser=pw.chromium.launch()
        page=browser.new_page(viewport={"width":320,"height":800})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(8000)
        page.goto(base+"/#studio="+backend.TOKEN)
        project=dict(format="vns/1",title="Batch",manuscript="Room.",assets=[dict(id="R1",label="Lamp",prompt="Lamp")],queue=[],provider="Custom",frames=[
            dict(id=f"F{i:03}",title="Room",source_lines=[1,1],takes=[],master=None,notes="",inputs=[],prompt="Room "+str(i) if i<9 else "")
            for i in range(1,10)])
        page.set_input_files("input[data-file=import]",dict(name="batch.json",mimeType="application/json",buffer=json.dumps(project).encode()))
        def click(name):
            page.get_by_role("button",name=name,exact=True).first.click()
        def widths():
            for w in (320,360,390,412,1024):
                page.set_viewport_size({"width":w,"height":800})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        click("Select missing")
        expect(page.locator("#batchSummary")).to_contain_text("8 ready · 1 blocked")
        widths()
        click("Get estimates")
        expect(page.locator("#quote0")).to_have_text("No estimate")
        # Fail activity until a second picker is open, then let the automatic retry collect.
        activity="**/api/batches/activity?*"
        page.route(activity,lambda route:route.fulfill(status=503,json={"detail":"Temporary outage"}))
        with page.expect_response(lambda r:"/api/batches/activity?" in r.url and r.status==503):
            click("Submit batch")
        markers=page.evaluate("""()=>Object.keys(localStorage).filter(k=>k.startsWith('vns-work-'))
            .map(k=>JSON.parse(k.slice('vns-work-'.length))[1]).sort()""")
        assert markers==[f"F{i:03}" for i in range(1,9)]
        click("Assets")
        click("Select missing")
        click("Get estimates")
        expect(page.locator("#quote0")).to_have_text("No estimate")
        choice=page.locator("[data-batch-pick]").first
        choice.uncheck()
        page.unroute(activity)
        def saved():
            return page.evaluate("""async()=>{const db=await new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>ok(r.result)})
              return new Promise(ok=>{const r=db.transaction('projects').objectStore('projects').getAll();r.onsuccess=()=>ok(r.result[0])})}""")
        until(lambda: [len(f["takes"]) for f in saved()["frames"]]==[1]*8+[0])
        expect(choice).not_to_be_checked()
        expect(page.locator("#quote0")).to_have_text("No estimate")
        click("Close selection")
        if page.locator("#more").is_visible():
            page.locator("#more").click()
        click("Queue")
        expect(page.locator("#jobList .batch")).to_contain_text("8 / 8 complete",timeout=20000)
        widths()
        assert len(calls)==8 and not errors,errors
        click("Open result")
        expect(page.locator("output")).to_contain_text("already saved")
        assert len(saved()["frames"][7]["takes"])==1
        click("Assets")
        click("Select missing")
        expect(page.locator("#batchSummary")).to_contain_text("1 ready")
        click("Submit batch")
        expect(page.locator("#jobList .batch").first).to_contain_text("Generate reference")
        page.reload()
        click("Open story")
        until(lambda: len(saved()["assets"][0]["takes"])==1)
        if page.locator("#more").is_visible():
            page.locator("#more").click()
        click("Queue")
        expect(page.locator("#jobList .batch").first).to_contain_text("1 / 1 complete",timeout=15000)
        until(lambda: len(saved()["assets"][0]["takes"])==1)
        assert len(calls)==9
        browser.close()
    print("PASS phone selection, readiness, eight registered takes, duplicate recovery and widths")


if __name__=="__main__":
    crash()
    server()
    browser()
