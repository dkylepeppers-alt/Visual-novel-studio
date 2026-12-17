"""Phase 3C browser-only review on a phone viewport. Synthetic project, no provider, disposable origin."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
from hashlib import sha256
from threading import Thread
import json
from playwright.sync_api import sync_playwright, expect

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory='web'))
Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:%s/'%server.server_port
text='# One\n\nAda wore a red coat.\n\nBea held the brass key.\n\n# Two\n\nAda gave the brass key to Bea.'
project=dict(format='vns/1',title='Review fixture',manuscript=text,assets=[],queue=[],provider='Manual',
             frames=[dict(id='F001',title='Coat',source_lines=[3,3],inputs=[],takes=[],master=None,prompt='',notes=''),
                     dict(id='F002',title='Key',source_lines=[5,5],inputs=[],takes=[],master=None,prompt='',notes='')])

with sync_playwright() as pw:
    b=pw.chromium.launch()
    c=b.new_context(viewport={'width':360,'height':780})
    t=c.new_page()
    errors=[]
    t.on('pageerror',lambda e:errors.append(str(e)))
    t.on('dialog',lambda d:d.accept())
    t.set_default_timeout(10000)
    t.goto(base)
    def click(name,scope=None):
        if name in ['Diagnostics','Settings'] and t.locator('#more').is_visible():
            t.locator('#more').click()
        (scope or t).get_by_role('button',name=name,exact=True).first.click()
    def restore(data,name):
        if t.locator('nav').is_visible():click('Library')
        t.set_input_files('input[data-file=import]',dict(name=name,mimeType='application/json',buffer=json.dumps(data).encode()))
        expect(t.locator('h1')).to_have_text('Storyboard')
    def export():
        click('Settings')
        with t.expect_download() as d:click('Export project')
        return json.loads(d.value.path().read_text())
    def wide():
        assert t.evaluate('document.documentElement.scrollWidth <= innerWidth')

    # Build the outline in the browser, then attach a synthetic draft whose fingerprint matches it.
    restore(project,'fixture.json')
    s=export()['structure']
    passages=[{k:p[k] for k in ('id','chapter','scene','start','end')} for p in s['passages']]
    fingerprint=sha256(json.dumps(dict(manuscript=text,passages=passages),separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    def fact(name,quote,field,value,**extra):
        p=next(x for x in s['passages'] if quote in text[x['start']:x['end']])
        start=text.index(quote,p['start'])
        return dict(dict(kind='character',name=name,field=field,value=value,passage=p['id'],chapter=p['chapter'],scene=p['scene'],
                    quote=quote,start=start,end=start+len(quote),provenance='explicit',confidence=1,scope='persistent',
                    timeline='main',time=None),**extra)
    entities=[dict(id='CHAR001',kind='character',name='Ada',facts=[fact('Ada','red coat','coat','red'),fact('Ada','Ada gave','action','gives key',scope='event')]),
              dict(id='CHAR002',kind='character',name='Bea',facts=[fact('Bea','Bea held','pose','holding the key')]),
              dict(id='OBJ001',kind='object',name='Key',facts=[fact('Key','brass key','material','brass'),
                   fact('Key','held the brass','owner','Ada'),fact('Key','to Bea','owner','Bea')]),
              dict(id='EVT001',kind='event',name='Handover',facts=[fact('Handover','gave the brass','event','Ada hands Bea the key',scope='event')])]
    for e in entities:
        for f in e['facts']:f['kind']=e['kind']
    timeline=[dict(entity=e['id'],**f) for e in entities for f in e['facts'] if f['value']!='Bea']
    draft=dict(version=1,run='fixture-run',fingerprint=fingerprint,profile=dict(model='fixture-model'),options=dict(categories=[]),
               entities=entities,timeline=timeline,
               conflicts=[dict(id='CONFLICT001',reason='Unexplained change',passage='P000005',name='Key',field='owner',previous='P000003')])
    draft['options']['categories']=['character','object','event']
    restore(dict(project,title='Reviewed copy',structure=s,productionDraft=draft),'draft.json')

    # Preview, then apply with the revision check.
    click('Story')
    for tab in ['Manuscript','Overview','Chapters','Timeline','Issues','Analysis']:
        click(tab)
        wide()
    expect(t.locator('#draftRecords')).to_contain_text('4 new records')
    click('Apply to production records')
    expect(t.locator('#draftRecords')).to_contain_text('This draft is applied')
    click('Overview')
    expect(t.locator('.counts')).to_contain_text('Open issues · 1')
    click('Characters · 2')
    expect(t.locator('h1')).to_have_text('Assets')
    expect(t.locator('.record')).to_have_count(2)
    wide()

    # Undo a mistaken merge.
    for box in t.locator('.pick').all():box.check()
    click('Merge selected')
    expect(t.locator('.record')).to_have_count(1)
    expect(t.locator('.record')).to_contain_text('Also Bea')
    click('Undo · Merge CHAR002 into CHAR001')
    expect(t.locator('.record')).to_have_count(2)
    expect(t.locator('#rec-CHAR002')).to_contain_text('draft')

    # Edit, lock and approve one record.
    ada=t.locator('#rec-CHAR001')
    ada.locator('summary').click()
    ada.locator('[data-field=coat]').fill('green')
    ada.locator('[data-lock=coat]').check()
    click('Save record',ada)
    expect(ada.locator('[data-field=coat]')).to_be_disabled()
    expect(ada.locator('[data-field=coat]')).to_have_value('green')
    click('Approve',ada)
    expect(ada).to_contain_text('approved')
    t.select_option('#recordFilter','approved')
    expect(t.locator('.record')).to_have_count(1)
    t.select_option('#recordFilter','all')

    # Citations open the exact source text.
    click('Objects')
    key=t.locator('#rec-OBJ001')
    key.locator('summary').click()
    click('Open in text',key)
    expect(t.locator('#cited')).to_have_text('held the brass')
    wide()

    # Resolve the ownership conflict and see the state carry forward.
    click('Issues')
    click('Accept as change')
    expect(t.locator('main')).to_contain_text('No open issues')
    click('Timeline')
    t.select_option('#through',index=len(passages)-1)
    expect(t.locator('#state')).to_contain_text('owner · Bea')
    expect(t.locator('#state')).to_contain_text('coat · green')
    expect(t.locator('main')).to_contain_text('Ada hands Bea the key')

    # Phase 4 hand-off.
    click('Overview')
    with t.expect_download() as d:click('Export hand-off')
    handoff=json.loads(d.value.path().read_text())
    assert handoff['format']=='vns-handoff/1' and handoff['renders']==[]
    ids=[x['id'] for k in ('entities','relationships','beats','anchors') for x in handoff[k]]+[x['id'] for x in handoff['continuity']['events']]
    assert len(ids)==len(set(ids))
    assert any(v['value']=='green' for e in handoff['entities'] if e['id']=='CHAR001' for v in e['values'])
    assert {n['id'] for n in handoff['references']['needs']}>={'REQ-CHAR001-FACE','REQ-CHAR001-BUILD'}
    assert handoff['frames'][0]['id']=='F001' and handoff['skill']['name']=='visual-novel-illustrator'

    # Revise the manuscript: Bea's passage changes, Ada's citations move, the second anchor needs review.
    click('Manuscript')
    t.locator('#reviseBox summary').click()
    t.fill('#revisionText',text.replace('Bea held the brass key.','Bea dropped the brass key.'))
    click('Save manuscript revision')
    expect(t.locator('output')).to_contain_text('3 stale citations')
    click('Issues')
    expect(t.locator('main')).to_contain_text('Stale citations')
    click('Chapters')
    expect(t.locator('main')).to_contain_text('1 changed')
    click('Diagnostics')
    expect(t.locator('main')).to_contain_text('Check anchor after manuscript revision')
    revised=export()
    assert revised['manuscript'].count('dropped')==1 and revised['structure']['history'][0]['text']==text
    assert revised['production']['records'][0]['edits']=={'coat':'green'}
    assert revised['frames'][1].get('anchor_review') and not revised['frames'][0].get('anchor_review')

    # Reopen offline with every edit intact.
    t.evaluate('navigator.serviceWorker.ready.then(()=>true)')
    c.set_offline(True)
    t.reload()
    # The library also holds the outline-only copy. Open the reviewed one by title.
    click('Open story',t.locator('article',has_text='Reviewed copy'))
    click('Assets')
    expect(t.locator('#rec-CHAR001')).to_contain_text('approved')
    t.locator('#rec-CHAR001 summary').click()
    expect(t.locator('#rec-CHAR001 [data-field=coat]')).to_have_value('green')
    for width in [320,360,412]:
        t.set_viewport_size(dict(width=width,height=780))
        for tab in ['Characters','Objects','Reference images']:
            click(tab)
            wide()
        assert t.locator('nav').evaluate('n=>n.getBoundingClientRect().bottom<=innerHeight')
    assert not errors,errors
    print('PASS phone review, merge undo, locks, citations, conflict, revision, hand-off, offline reopen')
    b.close()
