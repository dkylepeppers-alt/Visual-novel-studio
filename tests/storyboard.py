"""Phase 4 planner in the browser. Synthetic fixture, browser-only origin, no provider and no server API."""
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
import subprocess
from threading import Thread
from playwright.sync_api import sync_playwright, expect

fixture = subprocess.run(['node', 'tests/storyboard-fixture.mjs'], check=True, capture_output=True).stdout
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory='web'))
Thread(target=server.serve_forever, daemon=True).start()
origin = 'http://127.0.0.1:%s' % server.server_port


def open_planner(t):
    t.goto(origin + '/')
    t.set_input_files('input[data-file=import]', dict(name='fixture.studio.json', mimeType='application/json', buffer=fixture))
    expect(t.get_by_role('button', name='Plan illustrations')).to_be_visible()
    t.get_by_role('button', name='Plan illustrations').click()


def no_overflow(t, where):
    width = t.evaluate('[document.documentElement.scrollWidth, innerWidth]')
    assert width[0] <= width[1], (where, width)


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width in (320, 360, 390, 412, 1280):
        c = browser.new_context(viewport={'width': width, 'height': 800}, has_touch=width < 950)
        t = c.new_page()
        t.set_default_timeout(10000)
        errors, requests = [], []
        t.on('pageerror', lambda e: errors.append(str(e)))
        t.on('request', lambda r: requests.append(r.url))
        t.on('dialog', lambda d: d.accept())
        tap = (lambda loc: loc.tap()) if width < 950 else (lambda loc: loc.click())
        open_planner(t)
        # Opening the planner previews Balanced for the current chapter: arrival, reveal and reaction.
        expect(t.get_by_role('button', name='Apply selected changes · 3')).to_be_visible()
        expect(t.locator('.planrow')).to_have_count(3)
        expect(t.get_by_text('Visual Novel Illustrator 2.3.2', exact=False)).to_be_visible()
        assert t.locator('nav button').count() == 5
        expect(t.locator('nav [aria-current=page]')).to_have_text('Storyboard')
        no_overflow(t, width)
        # Expand a row by tap. The insertion marker sits in the prose.
        tap(t.locator('.planrow summary').nth(2))
        expect(t.locator('.planrow details[open] mark')).to_have_text('▲ F003')
        expect(t.locator('.planrow details[open]')).to_contain_text('eyes widening, lips parted')
        expect(t.locator('.planrow details[open]')).to_contain_text('@image1 · Wren face · Identity + Wardrobe')
        no_overflow(t, width)
        # Temporary markers in Reader without changing the saved Reader.
        tap(t.get_by_role('button', name='Preview in Reader'))
        expect(t.locator('.reader .planmark')).to_have_count(3)
        tap(t.get_by_role('button', name='Back to plan'))
        # Custom density with a target of two keeps the reveal and the reaction.
        t.select_option('#planDensity', 'Custom')
        t.fill('#planTarget', '2')
        tap(t.get_by_role('button', name='Preview plan'))
        expect(t.get_by_role('button', name='Apply selected changes · 2')).to_be_visible()
        expect(t.locator('.planrow > label b')).to_have_text(['F001', 'F002'])
        t.select_option('#planDensity', 'Balanced')
        tap(t.get_by_role('button', name='Preview plan'))
        # Exclude the arrival, then deselect nothing and apply.
        tap(t.locator('.planrow summary').first)
        tap(t.locator('.planrow details[open]').get_by_role('button', name='Exclude'))
        expect(t.get_by_role('button', name='Apply selected changes · 2')).to_be_visible()
        if width == 412:
            # Another tab saved after the preview. Apply refuses and asks for a new preview.
            t.evaluate('''() => new Promise(ok => {
              const r = indexedDB.open('vn-studio-v1'); r.onsuccess = () => {
                const s = r.result.transaction('projects', 'readwrite').objectStore('projects'), g = s.getAll()
                g.onsuccess = () => { const q = g.result[0]; q.rev++; s.put(q).onsuccess = ok }}})''')
            tap(t.get_by_role('button', name='Apply selected changes · 2'))
            expect(t.locator('output')).to_have_text('The project changed since this preview. Preview the plan again.')
            # The exclusion was saved with the draft, so the new preview keeps it.
            tap(t.get_by_role('button', name='Preview plan'))
        tap(t.get_by_role('button', name='Apply selected changes · 2'))
        expect(t.get_by_text('Applied PLAN001')).to_be_visible()
        expect(t.get_by_text('First unresolved dependency', exact=False)).to_be_visible()
        expect(t.locator('.project span')).to_have_text('0 / 2 rendered')
        # A second preview proposes no duplicates.
        expect(t.get_by_role('button', name='Apply selected changes · 0')).to_be_visible()
        no_overflow(t, width)
        tap(t.get_by_role('button', name='Storyboard').first)
        expect(t.locator('.grid article')).to_have_count(2)
        if width == 1280:
            # Portable export and restore keep the applied plan.
            with t.expect_download() as download:
                t.locator('header [data-id=Settings]').click()
                t.get_by_role('button', name='Export project').click()
            exported = open(download.value.path(), 'rb').read()
            data = json.loads(exported)
            assert [f['id'] for f in data['frames']] == ['F001', 'F002'] and data['storyboard']['current'] == 'PLAN001'
            assert data['frames'][0]['plan']['skill']['version'] == '2.3.2'
            t.locator('#switcher summary').click()
            t.get_by_role('button', name='Library').click()
            t.set_input_files('input[data-file=import]', dict(name='copy.studio.json', mimeType='application/json', buffer=exported))
            expect(t.locator('h1')).to_have_text('Storyboard')
            expect(t.locator('.grid article')).to_have_count(2)
            # The restored copy continues below, including Undo PLAN001.
        tap(t.get_by_role('button', name='Plan illustrations'))
        tap(t.get_by_role('button', name='Undo PLAN001'))
        expect(t.locator('.project span')).to_have_text('0 / 0 rendered')
        # Manual insertion by tap, with the prose unchanged.
        tap(t.locator('#planManual summary'))
        t.select_option('#manPassage', index=2)
        t.fill('#manQuote', 'Hale said across the table.')
        tap(t.get_by_role('button', name='Add frame'))
        expect(t.locator('.planrow').filter(has_text='Unchanged dialogue')).to_have_count(0)
        expect(t.locator('.planrow')).to_have_count(4)
        manuscript = t.evaluate('''() => new Promise(ok => {
          const r = indexedDB.open('vn-studio-v1'); r.onsuccess = () => {
            const q = r.result.transaction('projects').objectStore('projects').getAll()
            q.onsuccess = () => ok(q.result[0].manuscript)}})''')
        assert manuscript == json.loads(fixture)['manuscript']
        if width == 1280:
            # The suggestion instruction survives a redraw.
            tap(t.locator('#planSuggest summary'))
            t.fill('#planInstruction', 'Fewer frames at the table')
            tap(t.get_by_role('button', name='Preview plan'))
            expect(t.locator('#planInstruction')).to_have_value('Fewer frames at the table')
            # Manual IDs stay unique after the draft is applied and the planner reopens.
            tap(t.get_by_role('button', name='Apply selected changes', exact=False))
            expect(t.get_by_text('Applied PLAN002')).to_be_visible()
            tap(t.get_by_role('button', name='Storyboard').first)
            tap(t.get_by_role('button', name='Plan illustrations'))
            manual = t.locator('.planrow').filter(has=t.locator('[data-act=planPin][data-id=MAN001]'))
            tap(manual.locator('summary'))
            expect(manual.get_by_role('button', name='Unpin')).to_be_visible()
            expect(manual.get_by_role('button', name='Save brief')).to_be_visible()
            tap(t.locator('#planManual summary'))
            t.select_option('#manPassage', index=4)
            t.fill('#manQuote', '"Then sit," Hale said.')
            tap(t.get_by_role('button', name='Add frame'))
            added = t.evaluate('''() => new Promise(ok => {
              const r = indexedDB.open('vn-studio-v1'); r.onsuccess = () => {
                const q = r.result.transaction('projects').objectStore('projects').getAll()
                q.onsuccess = () => ok(q.result.map(x => x.storyboard?.draft?.edits?.added?.map(m => m.id)).filter(Boolean))}})''')
            assert ['MAN002'] in added, added
            # Changing the chapters clears the preview, so Apply cannot use the old scope.
            tap(t.locator('.planChapter').nth(1))
            expect(t.get_by_role('button', name='Apply selected changes', exact=False)).to_have_count(0)
            # Switching to a passage range shows its selectors.
            t.select_option('#planScope', 'range')
            expect(t.locator('#planFrom')).to_be_visible()
            expect(t.locator('#planTo')).to_be_visible()
        if width == 390:
            # Offline after reload. The rules resource comes from the worker cache.
            t.evaluate('navigator.serviceWorker.ready')
            t.reload()
            t.wait_for_function('navigator.serviceWorker.controller')
            c.set_offline(True)
            t.reload()
            t.get_by_role('button', name='Open story').click()
            tap(t.locator('nav').get_by_role('button', name='Storyboard'))
            tap(t.get_by_role('button', name='Plan illustrations'))
            expect(t.get_by_text('Visual Novel Illustrator 2.3.2', exact=False)).to_be_visible()
            expect(t.locator('.planrow')).to_have_count(4)
            c.set_offline(False)
        assert not errors, errors
        assert not [u for u in requests if not u.startswith(origin) and not u.startswith('blob:') and not u.startswith('data:')], requests
        assert not [u for u in requests if '/api/' in u], requests
        c.close()

    # A missing rules resource leaves manual planning available.
    c = browser.new_context(viewport={'width': 360, 'height': 800}, service_workers='block')
    c.route('**/illustrator-rules.json', lambda route: route.fulfill(status=404, body=''))
    t = c.new_page()
    t.set_default_timeout(10000)
    open_planner(t)
    expect(t.get_by_role('alert').first).to_contain_text('Illustrator rules are unavailable')
    expect(t.get_by_role('button', name='Apply selected changes · 0')).to_be_visible()
    t.locator('#planManual summary').click()
    t.select_option('#manPassage', index=1)
    t.fill('#manQuote', 'Wren arrived at the inn')
    t.get_by_role('button', name='Add frame').click()
    expect(t.get_by_role('button', name='Apply selected changes · 1')).to_be_visible()
    c.close()
    browser.close()
print('PASS storyboard planner on 320–412 px phones, desktop, offline reload and without the rules resource')
