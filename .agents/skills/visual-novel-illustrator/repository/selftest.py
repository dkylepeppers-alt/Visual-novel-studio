"""Run on a disposable fixture, never on a live novel."""
from pathlib import Path
import tempfile, subprocess, sys,json
here=Path(__file__).resolve().parent
def run(*args,expect=True):
 p=subprocess.run([sys.executable,*args],capture_output=True,text=True,cwd=root)
 assert bool(p.returncode)==(not expect),p.stdout+p.stderr
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp)
 original=root/'fixture.txt'
 original.write_text('Sample story\nChapter 1\nA door opens.\nChapter 2\nA door closes.\n')
 run(here/'init.py','Demo',original,'Sample','folder','file')
 root=root/'Demo'
 run('.vn/vn.py','build');run('.vn/vn.py','validate')
 assert original.read_bytes()==(root/'01_Manuscript/original.txt').read_bytes()
 p=root/'03_Chapters/CH01/frames/F001/frame.yaml';x=json.loads(p.read_text());x['status']='approved';p.write_text(json.dumps(x))
 run('.vn/vn.py','validate','--source-only',expect=False)
 x['status']='held';p.write_text(json.dumps(x))
 patch=root.parent/'update.json';patch.write_text(json.dumps({'project':'folder','changes':{'F001':{'base':'','text':'[PENDING]'}}}))
 run('.vn/vn.py','apply',patch);run('.vn/vn.py','validate')
 assert json.loads(p.read_text())['status']=='planned'
 run('.vn/vn.py','apply',patch,expect=False)
 (root/'README.md').write_text('changed')
 run('.vn/vn.py','validate',expect=False)
print('PASS · init, build, validation, approval guard, held edits, conflict guard, checksum drift')
