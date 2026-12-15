"""Reconcile a values-only Drive export against a trusted v2 repository.
No network credentials. Never evaluate workbook contents or scripts in a downloaded repository.
"""
import sys, re, json, argparse, shutil, hashlib, zipfile, os
from pathlib import Path as P
import vn
from PIL import Image
def sync(data):
 vn.load()
 errors,_=vn.validate(None,True)
 if errors:raise ValueError('Baseline drift '+str(errors[:3]))
 if vn.cfg.get('live_sheet')!=data['sheet'] or data['folder']!=vn.cfg['source_folder']:raise ValueError('Wrong project')
 rows=data['rows'];changes=[];new=[];seen=set()
 if len(rows)!=len(vn.F):raise ValueError('Missing or extra rows')
 for r,x in zip(rows,vn.F):
  if r[0]!=x['id'] or r[0] in seen:raise ValueError('Frame IDs or ordering changed')
  seen.add(r[0]);txt=str(r[2] or '').strip() if len(r)>2 else '';note=str(r[3] or '') if len(r)>3 else ''
  if '```' in txt or '\x00' in txt+note:raise ValueError('Unsupported text for '+x['id'])
  if txt!=x['prompt'] or note!=x.get('notes',''):
   if x['prompt'] and not txt:raise ValueError('Confirm clearing an existing prompt separately '+x['id'])
   changes.append((x,txt,note))
 for k,obj in data.get('new',{}).items():
  if k not in seen:raise ValueError(k)
  x=next(v for v in vn.F if v['id']==k)
  if x['master']:
   if x['master']['drive']==obj['drive'] and x['master']['sha256']==obj['sha256']:continue
   raise ValueError('Master conflict '+k)
  if not re.fullmatch('[A-Za-z0-9_-]+',obj['drive']) or not re.fullmatch('[a-f0-9]{64}',obj['sha256']):raise ValueError(k)
  path=P(data['cache'])/obj['sha256']
  if vn.sha(path)!=obj['sha256']:raise ValueError(k)
  with Image.open(path) as im:
   if im.format not in ('JPEG','WEBP','PNG'):raise ValueError(k)
   im.load();im.thumbnail((480,320));preview=im.convert('RGB')
  new.append((x,dict(source='drive/'+k+'/'+obj['drive'],sha256=obj['sha256'],drive=obj['drive'],bytes=path.stat().st_size),preview))
 alternates=[]
 used={(x['id'],int(g['version'][1:])) for x in vn.F for g in x['takes'] if re.fullmatch(r'v[0-9]+',g['version'])}
 known={v for x in vn.F for g in x['takes'] for v in (g['image']['drive'],g['image']['sha256'])}
 for t in data.get('alternates',[]):
  k,v,d,h=t['id'],t['version'],t['drive'],t['sha256']
  if k not in seen or not re.fullmatch(r'v[0-9]{1,8}',v) or int(v[1:])<1:raise ValueError('Bad take ID')
  if not re.fullmatch(r'[a-zA-Z0-9_-]+',d) or not re.fullmatch('[0-9a-f]{64}',h):raise ValueError('Invalid take metadata')
  if d in known or h in known or (k,int(v[1:])) in used or k in data.get('new',{}):raise ValueError('Duplicate or ambiguous take '+k)
  path=P(data['cache'])/h
  if vn.sha(path)!=h:raise ValueError('Take hash mismatch '+k)
  with Image.open(path) as im:
   if im.format not in ('JPEG','WEBP','PNG'):raise ValueError(k)
   im.load()
  dest=vn.paths[k]/'generations'/(v+'.json')
  if dest.exists():raise ValueError('Take collision')
  used.add((k,int(v[1:])));known.update((d,h))
  alternates.append((k,dest,dict(version=v,image=dict(source='history/'+k+'/'+v,drive=d,sha256=h,bytes=path.stat().st_size),inputs=[],model=None,prompt='',provenance='Alternate imported from Drive. Generation details unverified.')))
 if not changes and not new and not alternates:return []
 for k,dest,obj in alternates:vn.put(dest,obj)
 for x,t,n in changes:
  k=x['id'];f=vn.paths[k];v=vn.read(f/'frame.yaml');v['notes']=n
  if x['prompt']!=t:
   p=f/'prompt.md';vn.put(f/'revisions'/('prompt-'+vn.sha(p)[:16]+'.md'),p.read_text());vn.put(p,'# '+k+vn.bundle(t))
   v['prompt_status']='empty' if not t else 'partial' if re.search(r'\[[A-Z][A-Z ]+\]',t) else 'ready'
   if t and sorted(set(map(int,re.findall(r'@image(\d+)',t))))!=list(range(1,len(v['inputs'])+1)):v['sync_warning']='Review image bindings before generation'
   else:v.pop('sync_warning',None)
   if v['status'] != 'archived':v['status']='revision_required' if v['selected'] else 'prompt_ready' if v['prompt_status']=='ready' else 'planned'
   v['review']=dict.fromkeys(v['review'],'pending')
  vn.put(f/'frame.yaml',v)
 for x,img,preview in new:
  k=x['id'];f=vn.paths[k];v=vn.read(f/'frame.yaml')
  version='drive-'+img['sha256'][:12];v.update(status='generated',image_status='generated',selected=version,review=dict.fromkeys(v['review'],'pending'))
  vn.put(f/'generations'/(version+'.json'),dict(version=version,image=img,inputs=[],model=None,prompt='',provenance='Drive import. Actual generation bindings unknown.'))
  vn.put(f/'master.json',img);vn.put(f/'frame.yaml',v);vn.A[k]=dict(img,role='Frame',label=x['title'],owners=[])
  preview.save('02_References/previews/'+k+'.jpg',quality=79)
 vn.put('02_References/reference-registry.json',vn.A)
 changed=sorted({x['id'] for x,*_ in changes+new}|{k for k,_,_ in alternates})
 a,b,c=vn.cfg['project_version'].split('.');version=f'{a}.{b}.{int(c)+1}'
 vn.cfg['project_version']=version;vn.put('project.yaml',vn.cfg)
 with open('CHANGELOG.md','a') as log:log.write('\n## '+version+' · Drive sync\n\nUpdated '+', '.join(changed)+'\n')
 vn.build(None);vn.load();errors,_=vn.validate(None,True)
 if errors:raise ValueError(errors)
 return changed
if __name__=='__main__':
 print(json.dumps({'changes':sync(vn.read(sys.argv[1]))}))
