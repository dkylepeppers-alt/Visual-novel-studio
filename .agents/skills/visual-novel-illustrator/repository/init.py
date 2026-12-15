"""Initialize a new novel from a UTF-8 manuscript already in Drive."""
import sys, re, shutil, os
from pathlib import Path as P
from vn import HERE,put,sha,bundle
def init(dest,src,title,folder,drive):
 src=P(src).resolve();dest=P(dest).resolve()
 lines=src.read_text(encoding='utf-8-sig').splitlines()
 ix=[i for i,v in enumerate(lines,1) if re.match(r'^chapter\s+\d+',v.strip(),re.I)] or [0]
 groups=[[n for n in range(i+1,j) if lines[n-1].strip()] for i,j in zip(ix,ix[1:]+[len(lines)+1])]
 if not all(groups):raise ValueError('Empty chapter')
 dest.mkdir(parents=True,exist_ok=False);os.chdir(dest)
 shutil.copytree(HERE,'.vn',ignore=shutil.ignore_patterns('__pycache__','.git'));shutil.copy('.vn/AGENTS.md','AGENTS.md')
 P('01_Manuscript').mkdir();shutil.copyfile(src,'01_Manuscript/original.txt')
 ch=[lines[n-1].strip() if n else title for n in ix]
 put('project.yaml',dict(title=title,source_folder=folder,schema_version='2.0.0',skill_version='2.3.2',project_version='0.1.0',manuscript=dict(sha256=sha(src),drive=drive),numbered=False,chapters=ch,characters={},input_limit=10,first_body_line=groups[0][0]))
 put('07_Archive/snapshots/drive-import.json',{'manuscript':dict(id=drive,sha=sha(src),size=src.stat().st_size)})
 put('02_References/reference-registry.json',{});put('CHANGELOG.md','# 0.1.0 · Initial plan\n')
 put('.gitignore','__pycache__/\n.cache/\n*.bundle\n*.zip\n')
 for j,g in enumerate(groups,1):
  k=f'F{j:03}';p=P(f'03_Chapters/CH{j:02}/frames/{k}');r=__import__('json').loads((HERE/'templates/frame.yaml').read_text())
  r.update(id=k,legacy_id=k,order=100*j,chapter=j,title=ch[j-1],source_lines=[g[0],g[-1]],insert_after=[g[-1],len(lines[g[-1]-1])])
  put(p/'frame.yaml',r);put(p/'prompt.md','# '+k+bundle(''))
 from portable import install
 install(dest)
if __name__=='__main__':init(*sys.argv[1:])
