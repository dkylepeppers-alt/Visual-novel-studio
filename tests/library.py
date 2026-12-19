"""Library delete: browser copies with shared media cleanup, job guards and storage keys, and disk projects."""
import json
import tempfile

from playwright.sync_api import sync_playwright, expect
import backend

STORE = """async()=>{const db=await new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>ok(r.result)})
 const all=s=>new Promise(ok=>{const q=db.transaction(s).objectStore(s).getAllKeys();q.onsuccess=()=>ok(q.result)})
 const out={projects:await all('projects'),media:await all('media')};db.close();return out}"""


def run():
    with tempfile.TemporaryDirectory() as home, backend.running(home) as base, sync_playwright() as pw:
        browser = pw.chromium.launch()
        errors = []
        context = browser.new_context(viewport=dict(width=360, height=800))
        t = context.new_page()
        answers, messages = [], []

        def settled(page):
            for _ in range(200):
                if not answers:
                    return
                page.wait_for_timeout(50)
            raise AssertionError("confirmation not shown")

        def answer(d):
            messages.append(d.message)
            d.accept() if answers.pop(0) else d.dismiss()
        t.on("pageerror", lambda e: errors.append(str(e)))
        t.on("dialog", answer)
        t.set_default_timeout(8000)
        t.goto(base + "/")

        def demo():
            t.get_by_role("button", name="Try demo", exact=True).click()
            expect(t.locator("#projectBar")).to_be_visible()
            t.locator("#switcher summary").click()
            t.locator("#switcher").get_by_role("button", name="Library", exact=True).click()
            expect(t.get_by_role("heading", name="Your library")).to_be_visible()

        demo()
        demo()
        cards = t.locator(".grid article")
        expect(cards).to_have_count(2)
        before = t.evaluate(STORE)
        assert len(before["projects"]) == 2 and before["media"], before
        first, second = before["projects"]

        # Dismissing the confirmation keeps the story.
        answers.append(False)
        cards.nth(0).get_by_role("button", name="Delete story").click()
        settled(t)
        expect(cards).to_have_count(2)

        # Outstanding work recorded offline needs the server before deleting.
        marker = "vns-work-" + json.dumps([first, "F001"], separators=(",", ":"))
        t.evaluate("([k,s])=>{localStorage.setItem(k,'pending');localStorage.setItem('vns-local-'+s,'1');localStorage.setItem('vns.disk.lib.'+s,'{}')}", [marker, second])
        t.evaluate("k=>localStorage.setItem('vns-local-'+k,'1')", first)
        row = t.locator(".grid article").filter(has=t.locator(f"button[data-id='{first}']"))
        row.get_by_role("button", name="Delete story").click()
        expect(t.locator("output")).to_contain_text("Reconnect to the local server")
        assert sorted(t.evaluate(STORE)["projects"]) == sorted(before["projects"])
        t.evaluate("k=>localStorage.removeItem(k)", marker)

        # Shared images stay while another story uses them.
        answers.append(True)
        row.get_by_role("button", name="Delete story").click()
        settled(t)
        expect(cards).to_have_count(1)
        assert "Export it from Settings" in messages[-1], messages
        after = t.evaluate(STORE)
        assert after["projects"] == [second] and sorted(after["media"]) == sorted(before["media"]), after
        assert t.evaluate("k=>localStorage.getItem('vns-local-'+k)", first) is None

        # A save from another connection while the dialog is open keeps the story.
        t.evaluate("""async k=>{const db=await new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>ok(r.result)})
         const ask=window.confirm
         window.confirm=()=>{window.confirm=ask
          const s=db.transaction('projects','readwrite').objectStore('projects')
          s.get(k).onsuccess=e=>{const q=e.target.result;q.rev++;q.title='Edited elsewhere';s.put(q)}
          return true}}""", second)
        cards.nth(0).get_by_role("button", name="Delete story").click()
        expect(t.locator("output")).to_contain_text("Changed in another tab")
        assert t.evaluate(STORE)["projects"] == [second]
        t.reload()
        expect(cards).to_have_count(1)
        expect(cards.nth(0)).to_contain_text("Edited elsewhere")

        # The last story takes its images and device keys with it.
        answers.append(True)
        cards.nth(0).get_by_role("button", name="Delete story").click()
        settled(t)
        expect(cards).to_have_count(0)
        assert t.evaluate(STORE) == {"projects": [], "media": []}
        left = t.evaluate("s=>Object.keys(localStorage).filter(k=>k.includes(s))", second)
        assert left == [], left

        # Connected: an open job on the server blocks the delete.
        demo()
        key = t.evaluate(STORE)["projects"][0]
        s = context.new_page()
        s.on("pageerror", lambda e: errors.append(str(e)))
        s.on("dialog", answer)
        s.set_default_timeout(8000)
        s.route("**/api/jobs?project=*", lambda r: r.fulfill(json=[dict(id="J1", project=key, state="paused", task="scenes", target="F001")]))
        s.goto(base + "/#studio=" + backend.TOKEN)
        s.get_by_role("button", name="Delete story").click()
        expect(s.locator("output")).to_contain_text("Finish or cancel")
        assert s.evaluate(STORE)["projects"] == [key]
        s.unroute("**/api/jobs?project=*")
        answers.append(True)
        s.get_by_role("button", name="Delete story").click()
        settled(s)
        expect(s.locator(".grid article")).to_have_count(0)

        # A disk project is deleted from the server. The browser copy stays and loses its link.
        s.get_by_role("button", name="Try demo", exact=True).click()
        s.locator("#projectBar").get_by_role("button", name="Settings", exact=True).click()
        s.get_by_role("button", name="Save to disk", exact=True).click()
        expect(s.locator("output")).to_contain_text("Saved to disk")
        disk = json.loads(backend.call(base + "/api/projects"))
        assert len(disk) == 1, disk
        assert s.evaluate("id=>Object.keys(localStorage).filter(k=>k.startsWith('vns.disk.')&&JSON.parse(localStorage[k]).id===id).length", disk[0]["id"]) == 1
        s.locator("#switcher summary").click()
        s.locator("#switcher").get_by_role("button", name="Library", exact=True).click()
        s.get_by_text("Disk projects", exact=True).click()
        s.get_by_role("button", name="List disk projects").click()
        rows = s.locator("#diskList .row")
        expect(rows).to_have_count(1)
        answers.append(False)
        rows.get_by_role("button", name="Delete", exact=True).click()
        settled(s)
        assert len(json.loads(backend.call(base + "/api/projects"))) == 1
        answers.append(True)
        rows.get_by_role("button", name="Delete", exact=True).click()
        settled(s)
        expect(s.locator("#diskList")).to_contain_text("No disk projects yet")
        assert "cannot be undone" in messages[-1] and "1 browser copy" in messages[-1], messages[-1]
        assert json.loads(backend.call(base + "/api/projects")) == []
        assert s.evaluate("Object.keys(localStorage).filter(k=>/^vns\\.(disk|pending)\\./.test(k))") == []
        expect(s.locator(".grid article")).to_have_count(1)
        assert errors == [] and answers == [], (errors, answers)
        browser.close()
    print("library delete checks passed")


if __name__ == "__main__":
    run()
