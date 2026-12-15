"""Offline browser integration test. Uses a disposable localhost origin."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from PIL import Image
import io, shutil, json

server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory='web'))
Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as pw:
    b=pw.chromium.launch()
    c=b.new_context(viewport={'width':390,'height':844})
    t=c.new_page()
    errors=[]
    t.on('pageerror',lambda e: errors.append(str(e)))
    t.set_default_timeout(10000)
    t.goto('http://127.0.0.1:%s/'%server.server_port)
    def click(name):
        t.get_by_role('button',name=name,exact=True).first.click()
    click('Try demo')
    expect(t.locator('article')).to_have_count(3)
    click('Reader')
    expect(t.locator('.strip img')).to_have_count(3)
    click('Edit scene')
    t.fill('#prompt','@image1 Test <script>alert(1)</script>')
    def upload(color):
        data=io.BytesIO()
        Image.new('RGB',(50,50),color).save(data,format='PNG')
        t.set_input_files('#image',dict(name='one.png',mimeType='image/png',buffer=data.getvalue()))
        click('Save scene')
        t.wait_for_function("document.querySelector('#image').files.length===0")
    upload('red')
    upload('blue')
    upload('blue')
    click('History')
    expect(t.locator('article')).to_have_count(2)
    assert 'Selected' in t.locator('article').first.inner_text()
    click('Select master')
    expect(t.locator('article').nth(1)).to_contain_text('Selected')
    stale=c.new_page()
    stale.goto(t.url)
    stale.get_by_text('Open story').click()
    stale.get_by_text('Edit scene').first.click()
    click('Queue')
    click('Queue missing')
    t.wait_for_selector('article')
    stale.fill('#notes','must not overwrite')
    stale.get_by_text('Save scene').click()
    stale.get_by_text('Changed in another tab',exact=False).wait_for()
    expect(t.locator('article')).to_have_count(1)
    with t.expect_download() as d:click('Export project')
    data=json.loads(d.value.path().read_text())
    assert data['frames'][0]['selected']=='v2' and data['queue']==['F02']
    for view in ['References','Diagnostics','Settings','Scenes','Reader','Storyboard','History']:
        click(view)
        assert t.evaluate('document.documentElement.scrollWidth <= innerWidth'),view
    t.evaluate('navigator.serviceWorker.ready.then(()=>true)')
    c.set_offline(True)
    t.reload()
    click('Open story')
    click('Library')
    click('New story')
    t.fill('#story','First line\n\nNext one')
    click('Plan scenes')
    t.wait_for_selector('article')
    expect(t.locator('article')).to_have_count(2)
    assert not errors,errors
    print('PASS mobile, storage, retry, queue, history, stale write, offline')
    b.close()
