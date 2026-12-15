"""Register a new Drive take from a local image. Never modifies an existing take."""
import argparse, re, shutil
from pathlib import Path as P
import vn
from PIL import Image
def record(a):
 vn.load()
 errors,_=vn.validate(None,True)
 if errors:raise SystemExit('\n'.join(errors))
 if not re.fullmatch('[a-zA-Z0-9_-]+',a.drive):raise SystemExit('Use a bare Drive file ID')
 k=a.frame;x=next(x for x in vn.F if x['id']==k)
 if x['status']=='archived':raise SystemExit('Restore the archived frame first')
 if a.select and x['status'] in ['approved','finalized']:raise SystemExit('Record a revision decision before changing the selected master')
 d=vn.paths[k];f=P(a.image);sha=vn.sha(f)
 if any(g['image']['drive']==a.drive or g['image']['sha256']==sha for g in x['takes']):raise SystemExit('Duplicate take')
 with Image.open(f) as im:
  im.load();im.thumbnail((480,320));preview=im.convert('RGB')
 version='v%03d'%(1+max([int(g['version'][1:]) for g in x['takes'] if re.fullmatch('v[0-9]+',g['version'])]+[0]))
 p=d/'generations'/(version+'.json')
 if p.exists():raise SystemExit('Version collision')
 img=dict(source='new/'+k+'/'+version+'/'+f.name,bytes=f.stat().st_size,sha256=sha,drive=a.drive)
 vn.put(p,dict(version=version,image=img,model=a.model,inputs=x['inputs'],prompt=x['prompt']))
 if a.select:
  if x['master']:vn.put(d/'revisions'/('before-'+version+'.json'),vn.read(d/'frame.yaml'))
  v=vn.read(d/'frame.yaml');v.update(status='generated',selected=version,image_status='generated',review=dict.fromkeys(x['review'],'pending'))
  vn.put(d/'frame.yaml',v);vn.put(d/'master.json',img)
  vn.A[k]=dict(img,role='Frame',label=x['title'],owners=[])
  vn.put('02_References/reference-registry.json',vn.A)
  dest=P('02_References/previews');dest.mkdir(exist_ok=True,parents=True);preview.save(dest/(k+'.jpg'),quality=79,optimize=True)
 with open('CHANGELOG.md','a') as out:out.write(f'\n{k} · {version} · '+('selected, awaiting review' if a.select else 'alternate take')+'\n')
 vn.build(None)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('frame');a.add_argument('image');a.add_argument('drive');a.add_argument('--model',required=True);a.add_argument('--select',action='store_true');record(a.parse_args())
