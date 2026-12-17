"""Phase 5 reference workspace. Synthetic records, a fake provider, and a phone-sized browser."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import backend
import generation
import studio_disk

ROOT = Path(__file__).resolve().parents[1]


def png(color):
    buf = BytesIO()
    Image.new("RGB", (32, 24), color).save(buf, "PNG")
    return buf.getvalue()


def data_url(raw):
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def fact(field, value, **extra):
    row = dict(field=field, value=value, passage="P000001", chapter="CH001", scene="SC001", quote=value,
               start=1, end=1 + len(value), provenance="explicit", confidence=1, scope="persistent",
               timeline="main", time=None, state=False)
    row.update(extra)
    return row


def rec(rid, kind, name, facts, **extra):
    row = dict(id=rid, kind=kind, name=name, status="approved", locked=False, locks=[], edits={}, aliases=[],
               facts=facts, source=None, target=None, reference=dict(priority="essential", asset=None))
    row.update(extra)
    return row


def workspace():
    ada = rec("CHAR001", "character", "Ada", [fact("hair", "black"), fact("build", "slight"),
              fact("injury", "scarred brow", scope="change", start=40, end=52, passage="P000004")])
    bea = rec("CHAR002", "character", "Bea", [fact("hair", "brown")])
    coat = rec("OUTFIT001", "wardrobe", "Red coat", [fact("coat", "wool")], source="CHAR001")
    lab = rec("LOC001", "location", "Lab", [fact("light", "evening")])
    key = rec("OBJ001", "object", "Key", [fact("material", "brass")])
    return dict(version=1, revision=1, fingerprint="fp", next={}, changed=[], runs=[], history=[], issues=[],
                records=[ada, bea, coat, lab, key])


def plan_matches():
    ws, assets = workspace(), []
    script = ("import {referencePlan} from './web/production.js';let s='';process.stdin.on('data',d=>s+=d);"
              "process.stdin.on('end',()=>console.log(JSON.stringify(referencePlan(JSON.parse(s).ws,[]))))")
    js = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True,
                                   capture_output=True, input=json.dumps({"ws": ws}).encode()).stdout)
    py = studio_disk.reference_plan(ws, assets)
    assert py == js
    assert [n["id"] for n in py["needs"] if "-LOOK-" not in n["id"]] == [
        "REQ-CHAR001-FACE", "REQ-CHAR001-BUILD", "REQ-CHAR002-FACE",
        "REQ-CHAR002-BUILD", "REQ-OUTFIT001", "REQ-LOC001", "REQ-OBJ001"]
    assert __import__("re").fullmatch(r"REQ-CHAR001-LOOK-[0-9a-f]{64}", py["needs"][2]["id"])
    assert py["needs"][2]["depends"] == ["REQ-CHAR001-FACE", "REQ-CHAR001-BUILD"]
    assert py["needs"][5]["depends"] == ["REQ-CHAR001-FACE", "REQ-CHAR001-BUILD"]
    assert py["needs"][6]["depends"] == []


def post(base, status=202, **extra):
    settings = json.loads(backend.call(base + "/api/settings"))
    payload = dict(id=str(uuid4()), project="fixture", target="R1", task="references", text="A reference",
                   framing="figure", revision=settings["revision"])
    payload.update(extra)
    raw = backend.call(base + "/api/jobs", json.dumps(payload).encode(), status)
    return payload, json.loads(raw)


def server_gate(base, calls):
    raw = png("blue")
    digest = hashlib.sha256(raw).hexdigest()
    ref = dict(digest=digest, data=base64.b64encode(raw).decode())
    basis = dict(asset="R1", version="v1", selected="v1", digest=digest)
    before = len(calls)
    payload, body = post(base, 409, references=[ref])
    assert body["detail"] == "A dependency is missing approval."
    backend.call(base + "/api/jobs/" + payload["id"], status=404)
    _, body = post(base, 409, references=[ref], basis=[dict(basis, selected="v2")])
    assert body["detail"] == "Accept only approval of the current take."
    _, body = post(base, 409, references=[ref], basis=[dict(basis, digest="ab" * 32)])
    assert "changed" in body["detail"]
    _, body = post(base, 422, references=[dict(ref, digest="00" * 32)], basis=[dict(basis, digest="00" * 32)])
    assert "hash" in body["detail"]
    assert len(calls) == before
    settings = json.loads(backend.call(base + "/api/settings"))
    stale = dict(id=str(uuid4()), project="fixture", target="R1", task="references", text="Hello",
                 revision=settings["revision"] + 9)
    assert "another window" in json.loads(backend.call(base + "/api/jobs", json.dumps(stale).encode(), 409))["detail"]
    assert len(calls) == before
    result = generation.run(base, "references", target="R-COAT", text="Use @image1.", framing="figure",
                            revision=settings["revision"], references=[ref], basis=[basis])
    assert result["state"] == "complete" and result["image"].startswith("data:image/png")
    assert calls[-1][1]["input_references"]
    # The same receipt is refused and does not call the provider again.
    sent = len(calls)
    backend.call(base + "/api/jobs", json.dumps(dict(
        id=result["id"], project="fixture", target="R-COAT", task="references", text="Use @image1.",
        framing="figure", revision=settings["revision"], references=[ref], basis=[basis])).encode(), 409)
    assert len(calls) == sent


def browser(base):
    from playwright.sync_api import sync_playwright, expect
    face, second, build = png("red"), png("navy"), png("green")
    ws = workspace()
    ws["records"][0]["reference"]["asset"] = "R-FACE"
    frames = []
    for i, title in enumerate(("One", "Two", "Three"), 1):
        frames.append(dict(id="F00%d" % i, title=title, source_lines=[1, 1],
                           inputs=[dict(asset="R-FACE", slot=1, role="Identity")], takes=[], master=None,
                           prompt="Scene %d prompt" % i, notes=""))
    project = dict(format="vns/1", title="Reference cast", manuscript="Ada met Bea in the lab.\n", assets=[
        dict(id="R-FACE", label="Ada", src=data_url(face))], frames=frames, queue=[], provider="Manual", production=ws)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        c = b.new_context(viewport={"width": 390, "height": 844})
        t = c.new_page()
        errors = []
        t.on("pageerror", lambda e: errors.append(str(e)))
        t.on("dialog", lambda d: d.accept())
        t.set_default_timeout(15000)
        t.goto(base + "/#studio=" + backend.TOKEN)

        def click(name, scope=None):
            box = scope or t
            if name in ["History", "Diagnostics", "Settings", "Queue"] and t.locator("#more").is_visible():
                t.locator("#more").click()
            box.get_by_role("button", name=name, exact=True).first.click()

        def wide():
            assert t.evaluate("document.documentElement.scrollWidth <= innerWidth")

        def open_row(row):
            if not row.evaluate("el => el.open"):
                row.locator("summary").click()

        t.set_input_files("input[data-file=import]", dict(name="cast.json", mimeType="application/json",
                                                          buffer=json.dumps(project).encode()))
        expect(t.locator("h1")).to_have_text("Storyboard")
        with t.expect_response(lambda r: "/api/entities" in r.url and r.ok):
            click("Assets")
        t.wait_for_load_state("networkidle")
        click("Reference images")
        text = t.locator("main").inner_text()
        order = [text.index(label) for label in ("Facial master · Ada", "Build · Ada", "Alternate look · Ada",
                                                  "Facial master · Bea", "Wardrobe · Red coat", "Location plate · Lab",
                                                  "Recurring object · Key")]
        assert order == sorted(order), text
        face_row = t.locator("details.refrow", has_text="Facial master · Ada")
        face_row.locator("summary").click()
        expect(face_row).to_contain_text("Selected")
        build_row = t.locator("details.refrow", has_text="Build · Ada")
        coat = t.locator("details.refrow", has_text="Wardrobe · Red coat")
        expect(build_row.locator("[data-act=refGenerate]")).to_be_disabled()
        expect(coat.locator("[data-act=refGenerate]")).to_be_disabled()
        expect(build_row).to_contain_text("Unapproved")
        click("Record approval", face_row)
        expect(t.locator("output")).to_contain_text("Approval recorded")
        expect(build_row.locator("[data-act=refGenerate]")).to_be_enabled()
        expect(coat.locator("[data-act=refGenerate]")).to_be_disabled()
        build_row.locator("summary").click()
        t.set_input_files("details.refrow:has-text('Build · Ada') input[type=file]",
                          dict(name="build.png", mimeType="image/png", buffer=build))
        expect(t.locator("output")).to_contain_text("Master unchanged")
        build_row = t.locator("details.refrow", has_text="Build · Ada")
        expect(build_row).to_contain_text("v1")
        expect(build_row).not_to_contain_text("Selected")
        open_row(build_row)
        click("Select master", build_row)
        expect(t.locator("output")).to_contain_text("Nothing was approved")
        expect(build_row).to_contain_text("Selected")
        expect(coat.locator("[data-act=refGenerate]")).to_be_disabled()
        click("Record approval", build_row)
        coat.locator("summary").click()
        coat.locator("textarea").fill("Use @image1 and @image2. Wool coat, knees up.")
        click("Save reference", coat)
        expect(t.locator("output")).to_contain_text("Saved on this device")
        coat = t.locator("details.refrow", has_text="Wardrobe · Red coat")
        open_row(coat)
        click("Generate reference", coat)
        expect(t.locator("output")).to_contain_text("Take added")
        coat = t.locator("details.refrow", has_text="Wardrobe · Red coat")
        open_row(coat)
        expect(coat).to_contain_text("v1")
        expect(coat).not_to_contain_text("Selected")
        # A second face take, then selecting it flags the three scenes and leaves their prompts alone.
        face_row = t.locator("details.refrow", has_text="Facial master · Ada")
        open_row(face_row)
        t.set_input_files("details.refrow:has-text('Facial master · Ada') input[type=file]",
                          dict(name="face.png", mimeType="image/png", buffer=second))
        expect(t.locator("output")).to_contain_text("Master unchanged")
        face_row = t.locator("details.refrow", has_text="Facial master · Ada")
        open_row(face_row)
        click("Compare takes", face_row)
        expect(t.locator("#preview img")).to_have_count(2)
        t.keyboard.press("Escape")
        click("Select master", face_row)
        click("Lock", face_row)
        click("Select master", face_row)
        expect(t.locator("output")).to_contain_text("Unlock")
        click("Scenes")
        assert t.locator("text=Reference updated · review").count() == 3
        with t.expect_download() as download:
            click("Settings")
            click("Export project")
        saved = json.loads(download.value.path().read_text())
        assert [f["prompt"] for f in saved["frames"]] == ["Scene 1 prompt", "Scene 2 prompt", "Scene 3 prompt"]
        assert all(f["master"] is None and f["takes"] == [] for f in saved["frames"])
        ada = next(a for a in saved["assets"] if a.get("need") == "REQ-CHAR001-FACE")
        assert len(ada["takes"]) == 2 and ada["locked"] is True and any(d["action"] == "approve" for d in ada["decisions"])
        assert saved["production"]["records"][0]["reference"]["asset"] == ada["id"]
        build_asset = next(a for a in saved["assets"] if a.get("need") == "REQ-CHAR001-BUILD")
        assert saved["production"]["records"][0]["reference"]["asset"] != build_asset["id"]
        for width in (320, 360, 390, 412):
            t.set_viewport_size(dict(width=width, height=800))
            click("Assets")
            click("Reference images")
            wide()
            click("Scenes")
            click("Editor")
            wide()
        click("Assets")
        click("Reference images")
        face_row = t.locator("details.refrow", has_text="Facial master · Ada")
        open_row(face_row)
        face_row.locator("textarea").fill("keep this face note")
        build_row = t.locator("details.refrow", has_text="Build · Ada")
        open_row(build_row)
        click("Lock", build_row)
        expect(t.locator("output")).to_contain_text("Saved")
        expect(face_row.locator("textarea")).to_have_value("keep this face note")
        lab = t.locator("details.refrow", has_text="Location plate · Lab")
        open_row(lab)
        click("Draft prompt", lab)
        expect(lab.locator("textarea")).to_have_value("A synthetic chapter.")
        t.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        c.set_offline(True)
        t.reload()
        click("Open story")
        click("Assets")
        click("Reference images")
        face_row = t.locator("details.refrow", has_text="Facial master · Ada")
        open_row(face_row)
        click("Compare takes", face_row)
        expect(t.locator("#preview img")).to_have_count(2)
        t.keyboard.press("Escape")
        wide()
        assert not errors, errors
        b.close()
    print("PASS reference browser workflow, widths and offline compare")


if __name__ == "__main__":
    plan_matches()
    with tempfile.TemporaryDirectory() as home, generation.local_provider() as (endpoint, calls), backend.running(home) as base:
        generation.configure(base, endpoint)
        server_gate(base, calls)
        browser(base)
    print("PASS reference plan parity and server dependency check")
