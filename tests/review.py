"""Phase 3C review through the local server routes on a phone viewport. Synthetic project, fake transport, disposable home."""
import json
import os
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))
import backend
import generation
from playwright.sync_api import sync_playwright, expect

text = '# One\n\nAda wore a red coat.\n\nBea held the brass key.\n\n# Two\n\nAda gave the brass key to Bea.'
project = dict(format='vns/1', title='Reviewed copy', manuscript=text, assets=[], queue=[], provider='Manual',
               frames=[dict(id='F001', title='Coat', source_lines=[3, 3], inputs=[], takes=[], master=None, prompt='', notes=''),
                       dict(id='F002', title='Key', source_lines=[5, 5], inputs=[], takes=[], master=None, prompt='', notes='')])


def fact(kind, name, field, value, quote, scope='persistent'):
    return dict(kind=kind, name=name, field=field, value=value, quote=quote, provenance='explicit', confidence=1,
                scope=scope, timeline='main', time=None)


FACTS = [fact('character', 'Ada', 'coat', 'red', 'red coat'),
         fact('character', 'Ada', 'action', 'gives the key', 'Ada gave', 'event'),
         fact('character', 'Bea', 'pose', 'holding the key', 'Bea held'),
         fact('object', 'Key', 'material', 'brass', 'held the brass'),
         fact('object', 'Key', 'owner', 'Bea', 'Bea held'),
         fact('object', 'Key', 'owner', 'Ada', 'Ada gave'),
         fact('event', 'Handover', 'event', 'Ada hands Bea the key', 'gave the brass', 'event')]


# The synthetic model reports every fact whose quote occurs in a sent passage.
def transport(settings, job, note, **kw):
    sent = json.loads(job.text)['passages']
    return dict(text=json.dumps(dict(facts=[dict(f, passage=p['id']) for p in sent for f in FACTS if f['quote'] in p['text']])))


with tempfile.TemporaryDirectory() as home, backend.running(home) as base, \
        patch('studio_analysis.text_result', transport), sync_playwright() as pw:
    generation.configure(base, 'https://example.invalid/v1')
    b = pw.chromium.launch()
    c = b.new_context(viewport={'width': 360, 'height': 780})
    t = c.new_page()
    errors = []
    t.on('pageerror', lambda e: errors.append(str(e)))
    dialogs = []
    t.on('dialog', lambda d: (dialogs.append(d.message), d.accept()))
    t.set_default_timeout(10000)
    t.goto(base + '/#studio=' + backend.TOKEN)

    def click(name, scope=None):
        if name=='Library':t.locator('#switcher summary').click()
        (scope or t).get_by_role('button', name=name, exact=True).first.click()

    def export():
        click('Settings')
        with t.expect_download() as d:
            click('Export project')
        return json.loads(d.value.path().read_text())

    def wide():
        assert t.evaluate('document.documentElement.scrollWidth <= innerWidth')

    t.set_input_files('input[data-file=import]', dict(name='fixture.json', mimeType='application/json', buffer=json.dumps(project).encode()))
    expect(t.locator('h1')).to_have_text('Storyboard')

    # The server runs the analysis. The saved draft is previewed against committed records, then committed.
    click('Assistant')
    click('Analyze the story')
    t.select_option('#analysisRange','all')
    click('Send')
    click('Save production draft')
    click('Story')
    for tab in ['Manuscript', 'Story bible', 'Timeline', 'Issues']:
        click(tab)
        wide()
    click('Assistant')
    expect(t.locator('[data-proposal]')).to_have_count(4)
    click('Reject')
    click('Accept all eligible')
    click('Preview changes')
    expect(t.locator('#draftPreview')).to_contain_text('3 new records')
    click('Accept')
    expect(t.locator('#draftPreview')).to_be_empty()
    click('Preview changes')
    expect(t.locator('#draftPreview')).to_contain_text('4 new records')
    click('Commit to production records')
    expect(t.locator('#draftRecords')).to_contain_text('This draft is committed')
    click('Story')
    click('Story bible')
    expect(t.locator('.counts')).to_contain_text('Open issues · 1')
    click('Characters · 2')
    expect(t.locator('h1')).to_have_text('Assets')
    expect(t.locator('.record')).to_have_count(2)
    wide()

    # Undo a mistaken merge through entities/split.
    for box in t.locator('.pick').all():
        box.check()
    click('Merge selected')
    expect(t.locator('.record')).to_have_count(1)
    expect(t.locator('.record')).to_contain_text('Also Bea')
    t.locator('[data-act=unmerge]').first.click()
    expect(t.locator('.record')).to_have_count(2)
    expect(t.locator('#rec-CHAR002')).to_contain_text('draft')

    # Edit, lock and approve one record through PATCH.
    ada = t.locator('#rec-CHAR001')
    ada.locator('summary').click()
    ada.locator('[data-field=coat]').fill('green')
    ada.locator('[data-lock=coat]').check()
    click('Save record', ada)
    expect(ada.locator('[data-field=coat]')).to_be_disabled()
    expect(ada.locator('[data-field=coat]')).to_have_value('green')
    click('Approve', ada)
    expect(ada).to_contain_text('approved')
    t.select_option('#recordFilter', 'approved')
    expect(t.locator('.record')).to_have_count(1)
    t.select_option('#recordFilter', 'all')

    # Citations come from GET entities/{type}/{id}/evidence and open the exact source text.
    click('Objects')
    key = t.locator('#rec-OBJ001')
    key.locator('summary').click()
    click('Open in text', key.locator('div.evidence', has_text='material · brass'))
    expect(t.locator('#cited')).to_have_text('held the brass')
    wide()

    # Resolve the ownership conflict and read the state from GET continuity/state.
    click('Story')
    click('Issues')
    click('Accept as change')
    expect(t.locator('main')).to_contain_text('No open issues')
    click('Timeline')
    t.select_option('#through', index=t.locator('#through option').count() - 1)
    expect(t.locator('#state')).to_contain_text('owner · Ada')
    expect(t.locator('#state')).to_contain_text('coat · green')
    expect(t.locator('main')).to_contain_text('Ada hands Bea the key')

    # Phase 4 hand-off.
    click('Story bible')
    with t.expect_download() as d:
        click('Export hand-off')
    handoff = json.loads(d.value.path().read_text())
    assert handoff['format'] == 'vns-handoff/1' and handoff['renders'] == []
    ids = [x['id'] for k in ('entities', 'relationships', 'beats', 'anchors') for x in handoff[k]] + [x['id'] for x in handoff['continuity']['events']]
    assert len(ids) == len(set(ids))
    assert any(v['value'] == 'green' for e in handoff['entities'] if e['id'] == 'CHAR001' for v in e['values'])
    assert {n['id'] for n in handoff['references']['needs']} >= {'REQ-CHAR001-FACE', 'REQ-CHAR001-BUILD'}
    assert handoff['frames'][0]['id'] == 'F001' and handoff['skill']['name'] == 'visual-novel-illustrator'

    # Revise the manuscript: the server previews moved and stale citations before the commit.
    click('Manuscript')
    t.locator('#reviseBox summary').click()
    t.fill('#revisionText', text.replace('Bea held the brass key.', 'Bea dropped the brass key.'))
    click('Save manuscript revision')
    expect(t.locator('#revisePreview')).to_contain_text('stale')
    click('Commit to production records', t.locator('#revisePreview'))
    expect(t.locator('output')).to_contain_text('Revision saved')
    click('Issues')
    expect(t.locator('main')).to_contain_text('Stale citations')
    click('Story bible')
    expect(t.locator('main')).to_contain_text('1 changed')
    click('Issues')
    expect(t.locator('main')).to_contain_text('Check anchor after manuscript revision')
    revised = export()
    assert revised['manuscript'].count('dropped') == 1 and revised['structure']['history'][0]['text'] == text
    ada_record = next(r for r in revised['production']['records'] if r['id'] == 'CHAR001')
    assert ada_record['edits'] == {'coat': 'green'} and ada_record['status'] == 'approved'
    assert revised['production']['changed'] and any(f.get('stale') for r in revised['production']['records'] for f in r['facts'])
    assert revised['frames'][1].get('anchor_review') and not revised['frames'][0].get('anchor_review')

    # Approving a record with an unsaved field asks before the redraw discards it.
    click('Assets')
    click('Characters')
    ada = t.locator('#rec-CHAR001')
    ada.locator('details').evaluate('d=>d.open=true')
    ada.locator('[data-field=action]').fill('waves')
    dialogs.clear()
    click('Approve', ada)
    expect(ada.locator('[data-field=action]')).to_have_value('gives the key')
    assert 'Discard unsaved changes?' in dialogs, dialogs

    # A record without current citations is never reanalyzed as the whole manuscript.
    click('Locations')
    t.fill('#newRecord', 'Harbor')
    click('Add record')
    harbor = t.locator('.record', has_text='Harbor')
    harbor.locator('summary').click()
    click('Regenerate from citations', harbor)
    expect(t.locator('output')).to_contain_text('no current citations')

    # A sync response that arrives after switching projects is discarded.
    click('Library')
    t.set_input_files('input[data-file=import]', dict(name='other.json', mimeType='application/json',
                      buffer=json.dumps(dict(project, title='Other copy', analysis='Older notes')).encode()))
    expect(t.locator('.project small')).to_have_text('Other copy')
    click('Library')
    click('Open story', t.locator('article', has_text='Reviewed copy'))
    held = []
    t.route('**/api/entities?project=*', lambda route: held.append(route))
    click('Story')
    for _ in range(100):
        if held:
            break
        t.wait_for_timeout(50)
    assert held
    click('Library')
    click('Open story', t.locator('article', has_text='Other copy'))
    expect(t.locator('.project small')).to_have_text('Other copy')
    expect(t.locator('h1')).to_have_text('Assistant')
    for route in held:
        route.continue_()
    t.unroute('**/api/entities?project=*')
    t.wait_for_timeout(1000)
    click('Story')
    click('Story bible')
    expect(t.locator('#legacyNotes')).to_have_text('Older notes')
    assert 'production' not in export(), 'records leaked into another project'

    # A scoped Review survives a reload. Restore the portable draft under a fresh key.
    click('Assistant')
    t.select_option('#chatMode','Review')
    click('Analyze the story')
    click('Send')
    click('Save production draft')
    expect(t.locator('[data-proposal]')).to_have_count(1)
    portable = export()
    assert 'production' not in portable
    assert portable['productionDraft']['options']['scope'] == ['P000002']
    click('Library')
    t.set_input_files('input[data-file=import]',dict(name='restored.json',mimeType='application/json',
                      buffer=json.dumps(dict(portable,title='Restored proposals')).encode()))
    click('Assistant')
    click('Accept all eligible')
    click('Preview changes')
    expect(t.locator('#draftPreview')).to_contain_text('1 new record')
    click('Commit to production records')
    expect(t.locator('#draftRecords')).to_contain_text('This draft is committed')
    # Agent may only commit on a separate, explicit request with permission.
    t.select_option('#chatMode','Agent')
    click('Analyze the story')
    t.select_option('#analysisRange','all')
    t.check('#commitStory')
    click('Send')
    expect(t.locator('output')).to_contain_text('Allow Story records')
    t.check('#storyPermission')
    click('Send')
    expect(t.locator('#draftRecords')).to_contain_text('Production revision 2',timeout=12000)
    # Planning extracts only beats. Commit opens a preview, leaving the frame set intact.
    FACTS.append(fact('beat','Arrival','arrival','Ada at the door','red coat','event'))
    click('Plan illustrations…')
    t.select_option('#analysisRange','all')
    click('Send')
    expect(t.locator('[data-proposal]')).to_have_count(1)
    expect(t.locator('[data-proposal]')).to_contain_text('Ada at the door')
    click('Accept all eligible')
    click('Preview changes')
    click('Commit to production records')
    expect(t.locator('#planScope')).to_be_visible()
    expect(t.locator('[data-act=planApply]')).to_be_visible()
    assert len(export()['frames'])==2

    # Reopen offline: committed records stay readable, and review controls are disabled without the server.
    t.evaluate('navigator.serviceWorker.ready.then(()=>true)')
    c.set_offline(True)
    t.reload()
    click('Open story', t.locator('article', has_text='Reviewed copy'))
    click('Assets')
    expect(t.locator('main')).to_contain_text('Read only')
    expect(t.locator('#rec-CHAR001')).to_contain_text('approved')
    t.locator('#rec-CHAR001 summary').click()
    expect(t.locator('#rec-CHAR001 [data-field=coat]')).to_have_value('green')
    expect(t.locator('#rec-CHAR001 [data-field=coat]')).to_be_disabled()
    for width in [320, 360, 412]:
        t.set_viewport_size(dict(width=width, height=780))
        for tab in ['Characters', 'Objects', 'Reference images']:
            click(tab)
            wide()
        assert t.locator('nav').evaluate('n=>n.getBoundingClientRect().bottom<=innerHeight')
    assert not errors, errors
    print('PASS server review, preview and commit, merge undo, locks, evidence, conflict, revision, hand-off, offline read-only')
    b.close()
