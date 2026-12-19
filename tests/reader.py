"""Phase 8 browser tests with synthetic media, a fresh store, disk snapshots and no providers."""
import base64
from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile

from PIL import Image
from playwright.sync_api import sync_playwright, expect
import backend


def image(color):
    out=BytesIO()
    Image.new("RGB",(32,18),color).save(out,"PNG")
    return {"src":"data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()}


def frame(key,master):
    takes=[dict(version="v1",image=master,job="PRIVATE-JOB",cost="0.02")] if master else []
    return dict(id=key,title="PRIVATE-FRAME",prompt="PRIVATE-PROMPT",notes="PRIVATE-NOTE",inputs=[],
                source_lines=[2,2],insert_after=[2,2],master=master,takes=takes,selected="v1" if master else None)


def fixture():
    f=frame("F01",image("red"))
    f["takes"].append(dict(version="v2",image=image("blue")))
    f.update(locked=True,decisions=[dict(action="approve",version="v1",date="2026-01-01")])
    history=dict(kind="structure",before=[frame("F03",image("cyan"))],after=[],retired=[],queue=[],order=["F03"])
    return dict(format="vns/1",title="River <script>test</script>",provider="Manual",
                manuscript="\ufeff# One\r\nA🌊e\u0301 <script>fake()</script>\r# Two\nLast.",
                frames=[f,frame("F01A",image("green")),frame("F02",None)],queue=["F02","F01A"],
                assets=[dict(id="R1",src=image("orange")["src"]),dict(id="R2",src=image("orange")["src"])],
                storyboard=dict(version=1,draft=dict(description="PRIVATE-DRAFT"),undo=[history],
                                retired=[dict(frame=frame("F04",image("yellow")))]),
                production=dict(version=1,revision=0,records=[],issues=[],runs=[],changed=[],history=[],next={}),
                extra=dict(custom="PRIVATE-METADATA"),token="PRIVATE-TOKEN",providerSettings={"key":"PRIVATE-KEY"})


def run():
    with tempfile.TemporaryDirectory() as home,backend.running(home) as base,sync_playwright() as pw:
        browser=pw.chromium.launch()
        errors=[]
        def page(server=False):
            t=browser.new_context(viewport=dict(width=360,height=800)).new_page()
            t.on("pageerror",lambda e:errors.append(str(e)))
            t.set_default_timeout(8000)
            t.goto(base+"/#studio="+backend.TOKEN if server else base+"/")
            return t

        def restore(t,obj,files=()):
            data=dict(name="project.json",mimeType="application/json",buffer=json.dumps(obj).encode())
            t.set_input_files("input[data-file=import]",[data,*files])
            expect(t.locator("#transferReport")).to_be_visible()
            return t.locator("#transferReport")

        def click(t,label):
            t.get_by_role("button",name=label,exact=True).first.click()

        def more(t,label):
            click(t,"Settings")
            click(t,label)

        def export(t):
            with t.expect_download() as download:
                more(t,"Export project")
            expect(t.locator("#transferReport")).to_contain_text("Check export")
            assert "Source matches" in t.locator("#transferReport").inner_text(),t.locator("#transferReport").inner_text()
            return json.loads(download.value.path().read_bytes())

        def widths(t):
            for w in (320,360,390,412,1080):
                t.set_viewport_size(dict(width=w,height=720))
                assert t.evaluate("document.documentElement.scrollWidth<=innerWidth"),w

        t=page()
        data=fixture()
        asset=data["assets"][0]
        raw=base64.b64decode(asset["src"].split(",")[1])
        asset.update(bytes=str(len(raw)),sha256=hashlib.sha256(raw).hexdigest())
        for invalid in (str(len(raw)+1),str(len(raw))+"px"):
            bad=deepcopy(data)
            bad["assets"][0]["bytes"]=invalid
            rejected=page()
            rejected.set_input_files("input[data-file=import]",dict(name="bad.json",mimeType="application/json",
                                                                   buffer=json.dumps(bad).encode()))
            expect(rejected.locator("output")).to_contain_text("Image size or type mismatch")
            expect(rejected.locator("[data-act=open]")).to_have_count(0)
            rejected.context.close()
        expect(restore(t,data)).to_contain_text("Source comparison unavailable")
        click(t,"Reader")
        expect(t.locator(".reader img")).to_have_count(2)
        expect(t.locator(".reader .empty,.project,.reader script")).to_have_count(0)
        expect(t.locator(".reader .prose")).to_have_count(4)
        assert t.locator(".reader .prose").all_text_contents()==["One\nA🌊","","","e\u0301 <script>fake()</script>\nTwo\nLast."]
        t.locator(".readingOptions summary").click()
        expect(t.locator("#readerJump option")).to_have_count(3)
        t.select_option("#readerJump","1")
        expect(t.locator("#readerChapter1")).to_be_attached()
        t.select_option("#readerSize","extra")
        assert t.locator(".prose").first.evaluate("x=>getComputedStyle(x).fontSize")=="28px"
        switch=t.locator("[data-take-view]")
        expect(switch).to_be_hidden()
        t.check("#readerAlternates")
        expect(switch).to_have_count(1)
        master=t.locator(".reader img").first.get_attribute("src")
        switch.select_option("1")
        assert t.locator(".reader img").first.get_attribute("src")!=master
        widths(t)
        with t.expect_download() as download:
            more(t,"Export reading copy")
        html=download.value.path().read_text()
        assert "PRIVATE-" not in html and "data:image/png" in html and image("blue")["src"] not in html
        copy=browser.new_page()
        copy.context.set_offline(True)
        reading=Path(home)/download.value.suggested_filename
        download.value.save_as(reading)
        copy.goto(reading.as_uri())
        expect(copy.locator("script,button,input,select,a")).to_have_count(0)
        click(t,"Reader")
        assert copy.locator(".reader .prose").all_text_contents()==t.locator(".reader .prose").all_text_contents()
        assert copy.locator("img").evaluate_all("a=>a.map(i=>i.src)")==[image("red")["src"],image("green")["src"]]
        widths(copy)
        t.uncheck("#readerAlternates")
        assert t.locator(".reader img").first.get_attribute("src")==master
        original=export(t)
        assert original["assets"][0]["bytes"]==len(raw)
        assert original["manuscript"]==data["manuscript"]
        assert original["frames"][0]["selected"]=="v1" and original["frames"][0]["locked"]
        assert original["frames"][0]["decisions"]==data["frames"][0]["decisions"]
        assert not {"token","providerSettings","key","rev"}.intersection(original)
        assert json.dumps(original).count("data:image/")==6
        assert original["structure"]["sha256"]==hashlib.sha256(data["manuscript"].encode()).hexdigest()
        # Check independently of the browser serializer.
        expected=hashlib.sha256(json.dumps(data["manuscript"],ensure_ascii=False).encode()).hexdigest()
        assert original["verification"]["sections"]["manuscript"]==expected
        print("PASS exact anchors, alternate view, private data exclusions, reading copy, phone widths")
        t.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        t.context.set_offline(True)
        t.reload()
        click(t,"Open story")
        click(t,"Reader")
        expect(t.locator(".reader img")).to_have_count(2)
        assert export(t)["verification"]==original["verification"]

        for key,change in (("queue",lambda q:q["queue"].clear()),("metadata",lambda q:q.pop("extra")),
                           ("frames",lambda q:q["frames"].reverse()),("storyboard",lambda q:q["storyboard"]["undo"].clear()),
                           ("frame F01",lambda q:q["frames"][0].update(locked=False)),
                           ("production",lambda q:q["production"].update(revision=2))):
            bad=deepcopy(original)
            change(bad)
            fresh=page()
            result=restore(fresh,bad)
            expect(result).to_contain_text("Source mismatch")
            expect(result).to_contain_text(key)
            fresh.context.close()
        corrupt=deepcopy(original)
        corrupt["frames"][0]["master"]["src"]=image("black")["src"]
        rejected=page()
        rejected.set_input_files("input[data-file=import]",dict(name="bad.json",mimeType="application/json",
                                                               buffer=json.dumps(corrupt).encode()))
        expect(rejected.locator("output")).to_contain_text("Image hash mismatch")
        expect(rejected.locator("[data-act=open]")).to_have_count(0)
        rejected.context.close()
        legacy=deepcopy(original)
        del legacy["verification"]
        result=restore(page(),legacy)
        expect(result).to_contain_text("Source comparison unavailable")
        expect(result).to_contain_text("Import integrity passed")
        print("PASS offline reload, independent SHA-256, legacy import and six altered sections")

        server=page(True)
        expect(restore(server,original)).to_contain_text("Source matches")
        more(server,"Settings")
        click(server,"Save to disk")
        expect(server.locator("output")).to_contain_text("Saved to disk")
        expect(server.locator("#transferReport")).to_contain_text("Source matches")
        directory=next((Path(home)/"projects").iterdir())
        snapshot=json.loads((directory/"project.json").read_bytes())
        assert snapshot["verification"]==original["verification"]
        files=[dict(name=f.name,mimeType="",buffer=f.read_bytes()) for f in (directory/"media").iterdir() if f.is_file()]
        assert len(files)==6
        # Finish media downloads after a saved edit invalidates the source comparison.
        delayed=page(True)
        delayed.evaluate("""() => {
            const fetchOriginal=window.fetch
            const gate=new Promise(resolve=>window.releaseMedia=resolve)
            window.fetch=async (url,options)=>{
                if (!String(url).includes('/media/')) return fetchOriginal(url,options)
                await gate
                return new Response('',{status:503})
            }
        }""")
        delayed.locator("summary").click()
        click(delayed,"List disk projects")
        click(delayed,"Open copy")
        report=delayed.locator("#transferReport")
        expect(report).to_contain_text("Checking disk images")
        delayed.once("dialog",lambda d:d.accept())
        delayed.locator(".actions",has=delayed.locator("[data-act=frameUnlock]")).first.locator("summary").click()
        click(delayed,"Unlock")
        expect(report).to_have_count(0)
        delayed.evaluate("window.releaseMedia()")
        expect(delayed.locator("output")).to_contain_text("could not be downloaded")
        expect(report).to_have_count(0)
        delayed.context.close()
        empty=page()
        expect(restore(empty,snapshot,files)).to_contain_text("Source matches")
        restored=export(empty)
        assert restored==original
        again=page(True)
        expect(restore(again,restored)).to_contain_text("Source matches")
        more(again,"Settings")
        click(again,"Save to disk")
        expect(again.locator("output")).to_contain_text("Saved to disk")
        assert len(list((Path(home)/"projects").iterdir()))==2
        assert not errors,errors
        print("PASS clean browser, disk snapshot with hashed media, browser-only restore and return to disk")
        browser.close()


if __name__=="__main__":
    run()
