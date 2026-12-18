"""Exercise the real Pi loop and loopback server with synthetic data and no provider traffic."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import uuid4

import backend
from backend import call
import disk


def reply(edits=()):
    return dict(answer="Checked F002", edits=list(edits))


def edit(field="prompt", after="A blue door", target="F002"):
    return dict(id=target, field=field, after=after, reason="Matches the passage")


def mock(value):
    return dict(text=json.dumps(value), cost="0.01")


def check():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model:
        api = base + "/api/projects"
        saved, _ = disk.save(api, disk.project(), disk.blobs())
        project = api + "/" + saved["id"]
        url = project + "/assistant"
        thread = str(uuid4())

        def ask(mode, value, status=200, revision=1, ids=None):
            run = str(uuid4())
            data = dict(run=run, thread=thread, mode=mode, message="Check the door", ids=ids or ["F002"],
                        revision=revision, settings=0)
            model.side_effect = [mock(v) for v in value]
            call(url, json.dumps(data).encode(), status)
            return url + "/" + run

        before = call(project)
        ask("Ask", [dict(inspect=["F002"]), reply()])
        assert model.call_count == 2
        assert "F001" not in model.call_args.args[1].text
        ask("Ask", [reply([edit()])], 422)
        ask("Review", [dict(inspect=["F001"])], 422)
        ask("Review", [reply([edit(target="F001")])], 422)
        ask("Agent", [reply([edit(target="F001")])], ids=["F001"])
        assert "Checked F002" not in model.call_args.args[1].text
        assert json.loads(call(url))[0]["edits"][0]["blocked"] == "Approved"
        preview = ask("Review", [reply([edit(), edit("notes", "skip this")])])
        stale = ask("Review", [reply([edit()])])
        assert call(project) == before
        selected = b'{"revision":1,"indices":[0]}'
        call(preview + "/apply", selected)
        call(stale + "/apply", selected, 409)
        after = json.loads(call(project))
        assert after["frames"][1]["prompt"] == "A blue door" and not after["frames"][1]["notes"]
        assert after["frames"][0] == json.loads(before)["frames"][0]
        agent = ask("Agent", [reply([edit("lighting", "sunrise")])], revision=2)
        call(preview + "/undo?revision=3", b"")
        frame = json.loads(call(project))["frames"][1]
        assert frame["prompt"] == "" and frame["brief"]["lighting"] == "sunrise"
        call(agent + "/undo?revision=4", b"")
        path = Path(home) / "projects" / saved["id"] / "scenes/F002/prompt.md"
        path.write_text("editor draft")
        ask("Agent", [reply([edit()])], 409, revision=5)
        assert path.read_text() == "editor draft"
        call(url + "/threads/" + thread, method="DELETE")
        assert json.loads(call(url)) == []
        print("PASS Pi tools, scopes, approvals, partial apply, stale previews, Agent, undo, external edits and deletion")


def browser():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, patch("studio_inference.text_result") as model, sync_playwright() as pw:
        chrome = pw.chromium.launch()
        page = chrome.new_page(viewport={"width": 360, "height": 800})
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.set_default_timeout(6000)
        page.goto(base + "/#studio=" + backend.TOKEN)

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()

        def more(name):
            page.locator("#more").click()
            click(name)

        click("Try demo")
        more("Settings")
        click("Save to disk")
        expect(page.locator("[data-act=diskSave]")).to_have_text("Save revision")
        more("Assistant")
        page.locator("#chatMode").select_option("Review")
        page.locator("#chatText").fill("Revise this prompt")
        model.return_value = mock(reply([edit(target="F01")]))
        click("Send")
        card = page.locator("#chatLog article").last
        try:
            expect(card).to_contain_text("A blue door")
            for width in (320, 360, 390, 412, 1080):
                page.set_viewport_size({"width": width, "height": 800})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            card.locator("[data-accept]").check()
            click("Apply selected")
            expect(card).to_contain_text("Undo edits")
            click("Undo edits")
            expect(card).to_contain_text("undone")
            page.locator("#chatMode").select_option("Agent")
            page.locator("#chatText").fill("Update notes")
            model.return_value = mock(reply([edit("notes", "<b>note</b>", "F01")]))
            click("Send")
            expect(card).to_contain_text("<b>note</b>")
            expect(card).to_contain_text("Undo edits")
            assert not errors, errors
        except Exception:
            print(page.locator("main").inner_text()[-800:], page.locator("output").inner_text(), errors)
            raise
        chrome.close()
        print("PASS Assistant phone layouts, preview, linked save, undo and Agent")


if __name__ == "__main__":
    check()
    browser()
