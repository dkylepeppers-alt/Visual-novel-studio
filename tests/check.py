import tempfile,subprocess,sys,json,os
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from studio import overlay
skill=root/'.agents/skills/visual-novel-illustrator'
def run(*args):
    subprocess.run([sys.executable,*args],check=True,stdout=subprocess.PIPE)
with tempfile.TemporaryDirectory() as temp:
    os.chdir(temp)
    Path('source').write_text('Chapter 1\nA gull calls.\nChapter 2\nSilence.')
    run(skill/'repository/init.py','novel','source','A test','folder','source')
    os.chdir('novel')
    run('studio_render.py','--help')
    run('.vn/vn.py','build')
    run('.vn/vn.py','validate')
    run(root/'studio.py','pack','.', '../draft.studio.json')
    project=json.loads(Path('../draft.studio.json').read_text())
    assert len(project['frames'])==2
    overlay(project['frames'],[['F002','','second'],['F001','','first','one\ntwo']])
    assert project['frames'][0]['notes']=='one\ntwo'
    try:overlay(project['frames'],[['F001'],['F001']])
    except ValueError:pass
    else:raise AssertionError('duplicate accepted')
    try:overlay(project['frames'],[['F001'],[],['F002']])
    except ValueError as e:assert 'row 4' in str(e),e
    else:raise AssertionError('blank row accepted')
    overlay(project['frames'],[['F001','',42],['F002','','two']])
    assert project['frames'][0]['prompt']=='42'
    run(root/'studio.py','unpack','../draft.studio.json','../packet')
    subprocess.run(['git','init','-q','../vault'],check=True)
    for name,value in [('user.email','test@example.invalid'),('user.name','Test')]:
        subprocess.run(['git','-C','../vault','config',name,value],check=True)
    run(root/'studio.py','snapshot','../draft.studio.json','../vault')
    assert len(list(Path('../vault').glob('snapshot-*.json')))==1
print('PASS portable project, overlay, export, private Git snapshot')
