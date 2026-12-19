"""Synthetic library migration, file reconciliation and bundled assistant instructions."""
import json
import sqlite3
import hashlib
from unittest.mock import patch
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright
import backend
from backend import call
import disk
import reader


def server_checks():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base:
        api = base + "/api/projects"
        saved, _ = disk.save(api, disk.project(), disk.blobs())
        folder = Path(home) / "projects" / saved["id"]
        url = api + "/" + saved["id"]
        prompt = folder / "scenes/F001/prompt.md"
        original = prompt.read_bytes()

        def scan():
            return {x["path"]: x for x in json.loads(call(url + "/external"))["changes"]}

        def choice():
            row = scan()["scenes/F001/prompt.md"]
            return url + "/external/" + row["ticket"] + "?revision=1"

        assert not scan()
        with patch.object(hashlib, "file_digest", wraps=hashlib.file_digest) as hashes:
            assert not scan()
            cached = hashes.call_count
            hashes.reset_mock()
            call(url + "/external?full=true")
            assert hashes.call_count > cached
        prompt.write_text("first")
        old = choice()
        prompt.write_text("second")
        call(old, b"", 409)
        assert prompt.read_text() == "second"
        changed = choice()
        prompt.unlink()
        call(changed, call(url), 409, method="PUT")
        assert not prompt.exists()
        missing = choice()
        prompt.write_text("third")
        call(missing, b"", 409)
        assert prompt.read_text() == "third"
        call(choice(), b"")
        assert prompt.read_bytes() == original and not scan()
        # A simultaneous brief survives a prompt update that changes scene metadata.
        scene = folder / "scenes/F001/scene.json"
        scene.write_text(json.dumps(dict(json.loads(scene.read_bytes()),brief={"lighting":"warm"})))
        # Simulate opening a Phase 8 project with an outstanding edit.
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("DELETE FROM projection_text")
        backend.studio.Projects(home).disk.project_all()
        prompt.write_text("first proposal")
        proposal = json.loads(call(url))
        frame = proposal["frames"][0]
        frame.update(prompts=[dict(text=frame["prompt"],version=1,provenance="manual",job=None,instruction=None,date=None)],
                     prompt="first proposal",review=["prompt-changed-since-master"],
                     prompt_source=dict(version=2,provenance="manual",job=None,instruction=None,date="2026-12-18T00:00:00.000Z"))
        frame["selected"] = "v2"
        call(choice(), json.dumps(proposal).encode(), 422, method="PUT")
        frame["selected"] = json.loads(call(url))["frames"][0]["selected"]
        for field, value in (("prompts", []), ("review", []), ("prompt_source", dict(frame["prompt_source"], provenance="agent"))):
            previous, frame[field] = frame[field], value
            call(choice(), json.dumps(proposal).encode(), 422, method="PUT")
            frame[field] = previous
        hold = disk.studio_disk.Disk.hold

        def race(self, root, target, baseline):
            target.write_text("later edit")
            return hold(self, root, target, baseline)

        with patch.object(disk.studio_disk.Disk, "hold", race):
            call(choice(), json.dumps(proposal).encode(), 409, method="PUT")
        assert prompt.read_text() == "later edit" and json.loads(call(url))["frames"][0]["prompt"] != "first proposal"
        prompt.write_text("first proposal")
        reserved = disk.reserve(api, saved["id"], disk.blobs())
        applied = json.loads(call(choice()+"&token="+reserved["token"], json.dumps(proposal).encode(), method="PUT"))
        assert applied["resolved"] and applied["revision"] == 2
        pending = scan()["scenes/F001/scene.json"]
        assert pending["file"] == {"brief.lighting":"warm"}, pending
        frame["brief"] = dict(lighting="warm", camera="unreviewed",
                              manual=dict(fields=["lighting"], provenance="manual", date=frame["prompt_source"]["date"]))
        call(url+"/external/"+pending["ticket"]+"?revision=2", json.dumps(proposal).encode(), 422, method="PUT")
        call(url+"/external/"+pending["ticket"]+"?revision=1", b"", 409)
        call(url+"/external/"+pending["ticket"]+"?revision=2", b"")
        assert not scan()
        prompt.write_bytes(b"a"*262145)
        scene = folder / "scenes/F001/scene.json"
        scene.unlink()
        scene.mkdir()
        unsafe = scan()
        assert "reason" in unsafe["scenes/F001/scene.json"] and "scenes/F001/prompt.md" in unsafe
        scene.rmdir()
        scene.write_text('{"id":"F001","master":true}')
        (folder / "history/F001.jsonl").write_text("never apply")
        (folder / "manuscript/original.md").write_text("edit")
        media = folder / "media" / disk.sha(disk.A)
        media.write_bytes(b"damaged")
        changes = scan()
        assert "exceeds" in changes["scenes/F001/prompt.md"]["reason"]
        assert all("reason" in row and "kind" not in row for row in changes.values())
        assert {"history/F001.jsonl","manuscript/original.md","media/"+media.name} <= changes.keys()
        scene.write_text("not JSON")
        assert "Invalid file" in scan()["scenes/F001/scene.json"]["reason"]
        assert call(url) == (folder / "project.json").read_bytes()
        cli = [sys.executable, str(backend.ROOT / "studio.py")]
        assert b"prompt.md" in subprocess.check_output([*cli, "status", folder])
        before = call(url)
        first = json.loads(call(url + "/bundle", b""))
        skill = folder / ".agents/skills/visual-novel-illustrator/SKILL.md"
        assert (folder / "AGENTS.md").exists() and (folder / "START-HERE-AI.md").exists()
        skill.write_text("stale")
        call(url + "/bundle", b"")
        assert skill.read_text() == "stale"
        template = folder / "AGENTS.md"
        stock = template.read_bytes()
        template.write_bytes(b"old")
        with sqlite3.connect(Path(home) / "studio.sqlite3") as db:
            db.execute("UPDATE template_files SET digest=? WHERE path='AGENTS.md'", (disk.sha(b"old"),))
        update = json.loads(subprocess.check_output([*cli, "skill-update", folder]))
        assert update["previous"] == first["version"] and update["version"] in skill.read_text()
        assert template.read_bytes() == stock
        template.write_text("custom")
        call(url + "/bundle?update=true", b"", 409)
        assert template.read_text() == "custom"
        assert before == call(url)
        prompt.unlink()
        prompt.symlink_to(folder / "project.json")
        assert disk.studio_disk.file_digest(prompt) == "unsafe"
        assert scan()["scenes/F001/prompt.md"]["change"] == "unsafe"
        print("PASS stale review, deletion, malformed, oversized and read-only files, CLI and skill update")


def browser_checks():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width":360, "height":800})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.set_default_timeout(8000)
        page.goto(base + "/#studio=" + backend.TOKEN)

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()

        def widths():
            for width in (320,360,390,412,1080):
                page.set_viewport_size({"width":width,"height":800})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width

        for name in ("Alpha", "Broken", "Omega"):
            project = reader.fixture()
            project["title"] = name
            if name == "Broken":
                project["frames"][1]["master"] = reader.image("purple")
            page.set_input_files("input[data-file=import]",dict(name="project.json",mimeType="application/json",
                                                                buffer=json.dumps(project).encode()))
            expect(page.locator("#transferReport")).to_be_visible()
            page.locator("#switcher summary").click()
            click("Library")
        copies = """async remove=>{
            const db=await new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>ok(r.result)})
            const projects=await new Promise(ok=>{const r=db.transaction('projects').objectStore('projects').getAll();r.onsuccess=()=>ok(r.result)})
            if(remove)await new Promise(ok=>{
                const tx=db.transaction('media','readwrite')
                tx.objectStore('media').delete(projects.find(q=>q.title==='Broken').frames[1].master.sha256)
                tx.oncomplete=ok
            })
            db.close()
            return projects
        }"""
        before = page.evaluate(copies, True)
        click("Move library to disk")
        items = page.locator("#migration article")
        expect(items).to_have_count(3)
        for box in items.locator("input").all():
            box.check()
        click("Preview")
        expect(page.locator("#migration")).to_contain_text("Skipped")
        assert not json.loads(call(base + "/api/projects"))
        widths()
        page.evaluate("""() => {
          const original = window.fetch
          window.fetch = (path, opts) => {
            if (opts?.method === 'GET' && String(path).includes('/media/')) {
              window.fetch = original
              return Promise.resolve(new Response('', {status:503}))
            }
            return original(path,opts)
          }
        }""")
        click("Move selected")
        expect(items.filter(has_text="Request failed")).to_have_count(1)
        expect(items.locator("input").first).to_be_enabled()
        click("Preview")
        click("Move selected")
        expect(items.filter(has_text="Verified")).to_have_count(2)
        assert page.evaluate(copies, False) == before
        projects = json.loads(call(base + "/api/projects"))
        assert [q["title"] for q in projects] == ["Alpha","Omega"]
        key = projects[0]["id"]
        folder = Path(home) / "projects" / key
        assert len(list((folder / "media").iterdir())) == 6
        page.reload()
        click("Move library to disk")
        alpha = items.filter(has_text="Alpha")
        expect(alpha).to_contain_text("Save revision")
        alpha.locator("input").check()
        click("Preview")
        click("Move selected")
        expect(alpha).to_contain_text("Verified")
        assert len(json.loads(call(base + "/api/projects"))) == 2
        prompt = folder / "scenes/F01/prompt.md"
        prompt.write_text("outside")
        scene = folder / "scenes/F01/scene.json"
        scene.write_text(json.dumps(dict(json.loads(scene.read_text()),brief={"camera":"wide"})))
        reference = folder / "references/R1.json"
        reference.write_text(json.dumps(dict(json.loads(reference.read_text()),notes="agent notes")))
        take = folder / "scenes/F01/takes/incoming.png"
        take.write_bytes(disk.png(31))
        page.locator("article").filter(has_text="Alpha").get_by_role("button",name="Open story").click()
        click("External changes · 4")
        click("Preview take")
        expect(page.locator("article.external img")).to_be_visible()
        draft = page.locator("article.external").filter(has_text="scene.json")
        draft.locator("select").select_option("edit")
        draft.locator("textarea").fill("draft")
        widths()

        def resolve(path, choice, merged=None):
            card = page.locator("article.external").filter(has_text=path)
            expect(card.locator("select")).to_be_visible()
            assert card.locator(f'option[value="{choice}"]').count(), card.inner_text()
            card.locator("select").select_option(choice)
            if merged:
                card.locator("textarea").fill(merged)
            card.get_by_role("button",name="Apply").click()
            try:
                expect(card).to_have_count(0)
            except AssertionError:
                print("Apply failed", path, page.locator("output").inner_text())
                raise

        resolve("prompt.md","edit","merged")
        expect(draft.locator("textarea")).to_have_value("draft")
        expect(draft.locator("select")).to_have_value("")
        resolve("scene.json","use")
        resolve("R1.json","use")
        resolve("incoming.png","use")
        expect(page.locator("#externalReview")).to_contain_text("No external changes")
        current = json.loads(call(base + "/api/projects/" + key))
        frame = current["frames"][0]
        assert frame["prompt"] == "merged" and frame["brief"]["camera"] == "wide"
        assert current["assets"][0]["notes"] == "agent notes"
        assert frame["selected"] == "v1" and len(frame["takes"]) == 3
        assert frame["locked"] and frame["decisions"] == project["frames"][0]["decisions"]
        assert frame["takes"][-1]["image"]["sha256"] == disk.sha(disk.png(31))
        prompt.write_text("discard")
        click("Check for changes")
        click("Review")
        resolve("prompt.md","keep")
        assert prompt.read_text() == "merged" and not errors, errors
        prompt.write_text("published before local failure")
        click("Check for changes")
        click("Review")
        page.evaluate("""() => {
          const put = IDBObjectStore.prototype.put
          IDBObjectStore.prototype.put = function(...args) {
            IDBObjectStore.prototype.put = put
            throw Error("Simulated local failure")
          }
        }""")
        resolve("prompt.md","use")
        expect(page.get_by_role("button", name="Reopen published copy")).to_be_visible()
        assert json.loads(call(base + "/api/projects/" + key))["frames"][0]["prompt"] == prompt.read_text()
        assert not errors, errors
        browser.close()
        print("PASS verified browser migration, missing media isolation, linked save, review choices and alternate take")


if __name__ == "__main__":
    server_checks()
    browser_checks()
