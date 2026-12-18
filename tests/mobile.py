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
        if name in ['History','Diagnostics','Settings','Queue'] and t.locator('#more').is_visible():
            t.locator('#more').click()
        t.get_by_role('button',name=name,exact=True).first.click()
    click('Try demo')
    expect(t.locator('article')).to_have_count(3)
    expect(t.locator('.strip img')).to_have_count(3)
    click('Settings')
    t.select_option('#theme','dark')
    assert t.evaluate("getComputedStyle(document.documentElement).colorScheme") == 'dark'
    click('Reader')
    expect(t.locator('.reader img')).to_have_count(1)
    expect(t.locator('.reader .empty, .reader article')).to_have_count(0)
    picture=t.locator('.reader img')
    description=picture.get_attribute('alt')
    assert description and description in picture.get_attribute('aria-label')
    picture.click()
    expect(t.locator('#preview img')).to_have_attribute('alt',description)
    expect(t.locator('#preview img:is([role],[tabindex],[aria-label])')).to_have_count(0)
    expect(t.locator('#preview')).to_be_visible()
    click('Close')
    click('Story')
    click('Analysis')
    # Production notes are project data, editable without a server or provider settings.
    expect(t.locator('[data-act=generate]')).to_have_count(0)
    t.fill('#analysis','Browser-only notes')
    click('Save analysis')
    click('Reader')
    click('Story')
    expect(t.locator('#analysis')).to_have_value('Browser-only notes')
    click('Manuscript')
    t.locator('#sceneIndex summary').click()
    expect(t.locator('#sceneIndex button')).to_have_count(3)
    click('Scenes')
    click('Edit scene')
    click('Next')
    expect(t.locator('#choose')).to_have_value('1')
    click('Previous')
    expect(t.locator('#choose')).to_have_value('0')
    # Both gestures arrive synchronously while the preceding save is queued.
    t.fill('#notes','two quick swipes')
    t.evaluate('''() => {
      document.querySelector('[data-act=save]').click()
      const main=document.querySelector('main')
      for(let i=0;i<2;i++){
        for(const [type,x] of [['touchstart',250],['touchend',50]]){
          const point=new Touch({identifier:i,target:main,clientX:x,clientY:120})
          main.dispatchEvent(new TouchEvent(type,{touches:[point],changedTouches:[point]}))
        }
      }
    }''')
    expect(t.locator('#choose')).to_have_value('2')
    t.select_option('#choose','0')
    expect(t.locator('#notes')).to_have_value('two quick swipes')
    t.fill('#prompt','@image1 Test <script>alert(1)</script>')
    def upload(color):
        data=io.BytesIO()
        Image.new('RGB',(50,50),color).save(data,format='PNG')
        t.set_input_files('#image',dict(name='one.png',mimeType='image/png',buffer=data.getvalue()))
        click('Save scene')
        expect(t.locator('#image')).to_have_value('')
    upload('red')
    upload('blue')
    # Choosing another scene while a save is running must not be dropped.
    t.fill('#notes','queued edit')
    click('Save scene')
    t.select_option('#choose','1')
    second=t.locator('#choose option').nth(1).inner_text().split(' · ',1)[1]
    expect(t.locator('#title')).to_have_value(second)
    t.select_option('#choose','0')
    expect(t.locator('#notes')).to_have_value('queued edit')
    click('History')
    expect(t.locator('article')).to_have_count(2)
    assert 'Selected' in t.locator('article').first.inner_text()
    click('Compare takes')
    expect(t.locator('#preview img')).to_have_count(2)
    expect(t.locator('#preview img:is([role],[tabindex],[aria-label])')).to_have_count(0)
    expect(t.locator('#preview select')).to_have_count(2)
    assert t.locator('#preview img').first.get_attribute('src') != t.locator('#preview img').last.get_attribute('src')
    t.keyboard.press('Escape')
    expect(t.locator('#preview')).to_be_hidden()
    click('Select master')
    expect(t.locator('article').nth(1)).to_contain_text('Selected')
    stale=c.new_page()
    stale.goto(t.url)
    stale.get_by_text('Open story',exact=True).click()
    stale.get_by_role('button',name='Scenes',exact=True).click()
    stale.get_by_text('Edit scene',exact=True).first.click()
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
    f1=data['frames'][0]
    assert f1['master']['src'].startswith('data:image/png;base64,')
    assert f1['takes'][0]['image']['src'].startswith('data:image/png;base64,')
    assert 'src' not in f1['takes'][1]['image'] and f1['takes'][1]['image']['sha256']==f1['master']['sha256']
    assert all(a['src'].startswith('data:') for a in data['assets'])
    exported=d.value.path().read_bytes()
    stored=t.evaluate('''new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>{
      const tx=r.result.transaction(['projects','media']);const out={};
      tx.objectStore('projects').getAll().onsuccess=e=>out.projects=JSON.stringify(e.target.result);
      tx.objectStore('media').count().onsuccess=e=>out.media=e.target.result;
      tx.oncomplete=()=>{r.result.close();ok(out)}}})''')
    assert 'data:image' not in stored['projects'] and stored['media']==4,stored['media']
    for view in ['Assets','Diagnostics','Settings','Story','Reader','Scenes','Editor','Storyboard','History']:
        click(view)
        assert t.evaluate('document.documentElement.scrollWidth <= innerWidth'),view
    t.evaluate('navigator.serviceWorker.ready.then(()=>true)')
    c.set_offline(True)
    t.reload()
    assert t.evaluate("document.documentElement.dataset.theme") == 'dark'
    click('Open story')
    click('Library')
    click('New story')
    t.fill('#story','First line\n\nNext one')
    click('Plan scenes')
    t.wait_for_selector('article')
    expect(t.locator('article')).to_have_count(2)
    for width in [320,360,390,412,768,951,1280]:
        t.set_viewport_size(dict(width=width,height=800))
        buttons=t.locator('nav button:visible')
        expect(buttons).to_have_count(5)
        assert [
            x.strip() for x in buttons.all_text_contents()]==['Library','Story','Assets','Scenes','Reader']
        assert buttons.evaluate_all('''buttons => buttons.every((b,i) => {
          const box=b.getBoundingClientRect()
          return b.clientWidth && b.scrollWidth <= b.clientWidth && box.right <= innerWidth &&
            box.height >= 44 && box.bottom <= innerHeight &&
            (!i || buttons[i-1].getBoundingClientRect().right <= box.left) &&
            (innerWidth>950 || box.bottom >= innerHeight-10)
        })'''), width
        t.locator('#more').click()
        expect(t.locator('#tools')).to_be_visible()
        expect(t.locator('#tools button')).to_have_count(7)
        expect(t.locator('#tools [data-id=Assistant]')).to_be_visible()
        assert t.evaluate('document.documentElement.scrollWidth <= innerWidth'),width
        t.keyboard.press('Escape')
    t.set_viewport_size(dict(width=390,height=844))
    click('Library')
    manuscript='# North\n\n## Pier\nA gull\ncalls.\n\nSilence.\n## Boat\nWake.'
    t.set_input_files('input[data-file=text]',dict(name='draft.md',mimeType='text/markdown',buffer=manuscript.encode()))
    expect(t.locator('#name')).to_have_value('North')
    expect(t.locator('#count')).to_have_text('3 draft scenes')
    t.select_option('#split','heading')
    expect(t.locator('#count')).to_have_text('2 draft scenes')
    click('Plan scenes')
    expect(t.locator('h1')).to_have_text('Storyboard')
    click('Settings')
    with t.expect_download() as d:click('Export project')
    project=json.loads(d.value.path().read_text())
    assert project['manuscript']==manuscript
    assert [f['source_lines'] for f in project['frames']]==[[4,7],[9,9]]
    # Illustration anchors can split a line just before a literal hash.
    click('Library')
    project['manuscript']='They wrote # North\r\n## South\r\nThen # East'
    project['frames'][0].update(source_lines=[1,1],insert_after=[1,11])
    project['frames'][1].update(source_lines=[3,3],insert_after=[3,5])
    t.set_input_files('input[data-file=import]',dict(name='anchors.json',mimeType='application/json',
                                                     buffer=json.dumps(project).encode()))
    expect(t.locator('h1')).to_have_text('Storyboard')
    click('Reader')
    prose=t.locator('.reader .prose')
    expect(prose).to_have_count(3)
    assert prose.all_text_contents()==['They wrote ', '# North\nSouth\nThen ', '# East']
    expect(prose.locator('strong')).to_have_text(['South'])
    # A blank restore must never display controls from an imported index.
    for blank in ['', ' \r\n\t']:
        click('Library')
        forged=dict(project,manuscript=blank,frames=[],structure=dict(
            chapters=[],scenes=[],passages=[dict(id='"></option></select><button data-act="fake">Bogus</button>',
                                                 chapter='CH001',start=0,end=1)]))
        t.set_input_files('input[data-file=import]',dict(name='blank.json',mimeType='application/json',
                                                        buffer=json.dumps(forged).encode()))
        expect(t.locator('h1')).to_have_text('Storyboard')
        click('Story')
        expect(t.locator('h1')).to_have_text('Story')
        expect(t.locator('#manuscriptOutline, [data-act=fake]')).to_have_count(0)
    # Ordered chapter files, preserved CRLF and non-destructive boundary edits.
    click('Library')
    t.set_input_files('input[data-file=text]',[
        dict(name='second.txt',mimeType='text/plain',buffer=b'Last.'),
        dict(name='first.md',mimeType='text/markdown',buffer='\ufeff# Dawn\r\nBlue 🌊'.encode())])
    click('Move up')
    expect(t.locator('#story')).to_have_value('\ufeff# Dawn\nBlue 🌊\n\nLast.')
    click('Plan scenes')
    click('Story')
    click('Analysis')
    t.fill('#analysis','Unsaved draft')
    click('Save analysis')
    click('Manuscript')
    t.locator('#manuscriptOutline summary').click()
    t.select_option('#passage','P000003')
    expect(t.locator('#excerpt')).to_have_text('Last.')
    t.select_option('#boundary','scene')
    click('Save boundary')
    expect(t.locator('#sourceRange')).to_contain_text('SC003')
    click('Settings')
    with t.expect_download() as d:click('Export project')
    ordered=json.loads(d.value.path().read_text())
    assert ordered['manuscript']=='\ufeff# Dawn\r\nBlue 🌊\n\nLast.'
    assert ordered['frames'][0]['title']=='Dawn'
    click('Reader')
    expect(t.locator('.reader .prose strong')).to_have_text(['Dawn'])
    assert [f['name'] for f in ordered['structure']['sources']]==['first.md','second.txt']
    assert len(ordered['structure']['chapters'])==1
    assert len(ordered['structure']['scenes'])==2
    assert [f['source_lines'] for f in ordered['frames']]==[[2,2],[4,4]]
    assert ordered['analysis']=='Unsaved draft'
    # Fresh origin storage: a version 1 library migrates, and an export imports back with every take.
    c2=b.new_context(viewport={'width':390,'height':844})
    m=c2.new_page()
    m.on('pageerror',lambda e: errors.append(str(e)))
    m.set_default_timeout(10000)
    base='http://127.0.0.1:%s/'%server.server_port
    m.goto(base+'blank.json')
    legacy=json.loads(exported)
    legacy.update(key='legacy',rev=3,title='Legacy library')
    for f in legacy['frames']:
        for x in [f['master'],*[t['image'] for t in f['takes']]]:
            if x and 'src' not in x and x.get('sha256')==f1['master']['sha256']:x['src']=f1['master']['src']
    m.evaluate('''q=>new Promise((ok,fail)=>{const r=indexedDB.open('vn-studio-v1',1);
      r.onupgradeneeded=()=>r.result.createObjectStore('projects',{keyPath:'key'});
      r.onsuccess=()=>{const tx=r.result.transaction('projects','readwrite');tx.objectStore('projects').put(q);
      tx.oncomplete=()=>{r.result.close();ok()};tx.onerror=()=>fail(tx.error)}})''',legacy)
    m.goto(base)
    m.get_by_text('Legacy library').wait_for()
    expect(m.locator('article img.shot')).to_have_count(1)
    m.get_by_role('button',name='Open story',exact=True).click()
    m.locator('#more').click()
    m.get_by_role('button',name='History',exact=True).click()
    expect(m.locator('article img.shot')).to_have_count(2)
    m.get_by_role('button',name='Library',exact=True).click()
    m.set_input_files('input[data-file=import]',dict(name='p.studio.json',mimeType='application/json',buffer=exported))
    m.locator('#more').click()
    m.get_by_role('button',name='History',exact=True).click()
    expect(m.locator('article img.shot')).to_have_count(2)
    after=m.evaluate('''new Promise(ok=>{const r=indexedDB.open('vn-studio-v1');r.onsuccess=()=>{
      const tx=r.result.transaction(['projects','media']);const out={};
      tx.objectStore('projects').getAll().onsuccess=e=>out.projects=e.target.result;
      tx.objectStore('media').count().onsuccess=e=>out.media=e.target.result;
      tx.oncomplete=()=>{r.result.close();ok(out)}}})''')
    assert len(after['projects'])==2 and after['media']==4,after['media']
    assert 'data:image' not in json.dumps(after['projects'])
    assert not errors,errors
    print('PASS mobile, storage, retry, queue, history, stale write, offline, migration, export round trip')
    b.close()

# Run the same mobile user flow against the optional local server in a fresh browser.
import backend
backend.check()
backend.browser_check()
import generation
generation.check()
generation.browser_check()
