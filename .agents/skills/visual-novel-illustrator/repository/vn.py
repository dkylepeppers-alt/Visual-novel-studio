"""Portable production repository. Run from its root. YAML files use JSON syntax."""
import sys, csv, json, io, re, hashlib, base64, shutil, argparse, zipfile
from pathlib import Path as P
from collections import Counter
from html import escape
HERE=P(__file__).resolve().parent
def read(p):return json.loads(P(p).read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(P(p).read_bytes()).hexdigest()
def put(p,x):
 p=P(p);p.parent.mkdir(parents=True,exist_ok=True)
 p.write_text(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def table(p,rows,cols):
 s=io.StringIO();w=csv.DictWriter(s,fieldnames=cols.split(),extrasaction='ignore');w.writeheader();w.writerows([{k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for k,v in row.items()} for row in rows]);put(p,'\ufeff'+s.getvalue())
def editlink(x):
 if 'live_sheet' not in cfg:return link(I[x['prompt_source']]['id'])
 return 'https://docs.google.com/spreadsheets/d/%s/edit#gid=%s&range=C%d'%(cfg['live_sheet'],cfg['live_gid'],x['sheet_row'])
def link(k):return 'https://drive.google.com/file/d/'+k+'/view'
def bundle(s):return '\n\n```text\n'+s+'\n```\n'
def load():
 global cfg,A,F,L,I,paths,src
 cfg=read('project.yaml');A=read('02_References/reference-registry.json');I=read('07_Archive/snapshots/drive-import.json')
 src=P('01_Manuscript/original.txt');L=['']+src.read_text(encoding='utf-8-sig').splitlines()
 if cfg['numbered']:L=['']+[x.split('|',1)[1] for x in L[1:]]
 F=[];paths={}
 for p in sorted(P('03_Chapters').glob('*/frames/*/frame.yaml')):
  x=read(p);k=x['id'];paths[k]=p.parent
  x['prompt']=re.search(r'```text\n(.*?)\n```',(p.parent/'prompt.md').read_text(),re.S)[1].strip()
  x['takes']=[read(t) for t in sorted((p.parent/'generations').glob('*.json'))]
  x['master']=read(p.parent/'master.json') if (p.parent/'master.json').exists() else None
  F.append(x)
 F.sort(key=lambda x:x['order'])
def validate(cache=None,checks=False):
 errors=[];warnings=[]
 def check(ok,msg):
  if not ok:errors.append(msg)
 check(cfg['schema_version']=='2.0.0','Unsupported schema')
 check(sha(src)==cfg['manuscript']['sha256'],'Original manuscript has changed')
 for field in ('id','order'):check(len({x[field] for x in F})==len(F),'Duplicate '+field)
 check(len(F)>0,'No frames')
 seen=set();last=(0,0);used=set();imgs={};visited=set()
 def asset(a,msg):
  check(bool(a.get('drive')) and re.fullmatch('[a-f0-9]{64}',a.get('sha256','')),msg+' missing Drive ID or hash')
  if a.get('source') in I:
   v=I[a['source']];check(a['drive']==v['id'] and a['sha256']==v['sha'],msg+' differs from snapshot')
  if not cache or a['sha256'] in visited:return
  visited.add(a['sha256']);p=cache/a['sha256']
  if not p.exists() or sha(p)!=a['sha256']:errors.append(msg+' missing or corrupt media');return
  from PIL import Image
  with Image.open(p) as im:im.load()
 for k,a in A.items():
  asset(a,k)
  if a['sha256'] in imgs:warnings.append('Identical bytes '+k+' and '+imgs[a['sha256']])
  imgs[a['sha256']]=k
 for x in F:
  k=x['id'];a,b=x['source_lines'];i,o=x['insert_after'];t=x['prompt'];s=x['status'];img=x['master'];ins=x['inputs']
  check(paths[k].name==k and paths[k].parent.parent.name=='CH%02d'%x['chapter'],k+' folder mismatch')
  check(1<=x['chapter']<=len(cfg['chapters']) and 1<=a<=i<=b<len(L) and 0<o<=len(L[i]),k+' invalid placement')
  check((i,o)>=last,k+' out of order');last=(i,o);seen.update(range(a,b+1))
  check(s in ['planned','awaiting_references','prompt_ready','held','generated','revision_required','approved','finalized','archived'],k+' invalid status')
  check(bool(img)==(x['image_status']=='generated') and x['image_status'] in ['missing','generated'],k+' image status')
  check(s not in ['generated','approved','finalized'] or img,k+' master missing')
  check(s not in ['approved','finalized'] or (len(x['review'])>=4 and all(v=='passed' for v in x['review'].values())),k+' review incomplete')
  check(x['prompt_status']==('empty' if not t else 'partial' if re.search(r'\[[A-Z][A-Z ]+\]',t) else 'ready'),k+' prompt status mismatch')
  check(s!='prompt_ready' or x['prompt_status']=='ready',k+' incomplete prompt')
  expect=list(range(1,len(ins)+1));check([v['slot'] for v in ins]==expect,k+' input order')
  if t and not x.get('sync_warning'):check(sorted(set(map(int,re.findall(r'@image(\d+)',t))))==expect,k+' missing or unused tags')
  if x.get('sync_warning'):warnings.append(k+' '+x['sync_warning'])
  if len(ins)>cfg['input_limit']:warnings.append(k+' exceeds current input limit')
  for ref in ins:
   check(ref['asset'] in A and ref.get('role'),k+' unknown input '+ref['asset']);used.add(ref['asset'])
  for v in x['location'].split()+x['pool']:check(v in A,k+' unknown continuity asset '+v)
  if img:
   asset(img,k);check(k in A and img['sha256']==A[k]['sha256'] and img['drive']==A[k]['drive'],k+' master registry')
   check(len([v for v in x['takes'] if v['version']==x['selected'] and v['image']['sha256']==img['sha256']])==1,k+' selected take')
  for g in x['takes']:
   asset(g['image'],k+g['version'])
   for z in g['inputs']:check(z['asset'] in A,k+' generation input')
 for n,l in enumerate(L):
  if n>=cfg['first_body_line'] and l.strip() and not l.lower().startswith('chapter ') and n not in seen:errors.append('Unmapped line '+str(n))
 for k in A:
  if k not in used and A[k]['role'] not in ['Frame','Superseded']:warnings.append('No active input binding for '+k)
 if checks:
  for line in P('05_Production/checksums.sha256').read_text().splitlines():
   h,p=line.split('  ',1);check(P(p).is_file() and sha(p)==h,'Changed or absent '+p)
  check(read('05_Production/scene-manifest.json')==F,'Stale manifest')
 return errors,warnings
def stats(g):
 m=sum(bool(x['master']) for x in g);return f'{m}/{len(g)} rendered · {len(g)-m} missing · {sum(x["status"] in ("approved","finalized") for x in g)} reviewed and approved'
def build(cache):
 load();e,w=validate(cache)
 if e:raise SystemExit('\n'.join(e))
 from PIL import Image,ImageOps
 from reportlab.pdfgen import canvas
 from reportlab.lib.utils import ImageReader
 import fitz
 root='05_Production/'
 thumbs={}
 for k,a in A.items():
  p=P('02_References/previews')/(k+'.jpg')
  if a['role'] in ['Body','Superseded'] or 'nude' in a['source'].lower():continue
  if cache:
   with Image.open(cache/a['sha256']) as im:
    im.thumbnail((480,320));p.parent.mkdir(exist_ok=True);im.convert('RGB').save(p,quality=79,optimize=True)
  if p.exists():thumbs[k]='data:image/jpeg;base64,'+base64.b64encode(p.read_bytes()).decode()
 def ids(g):return ', '.join(x['id'] for x in g if not x['master']) or 'None'
 def idx(g):return '\n'.join('- '+x['id']+' · '+x['title']+' — '+x['status']+' · '+x['prompt_status'] for x in g)
 todo=[x for x in F if not x['master']];title=cfg['title']
 put('TODO.md','# Production queue\n\n'+stats(F)+'\n\n## Missing frames\n\n'+idx(todo)+'\n\n## Pending visual review\n\n'+idx([x for x in F if x['status'] in ('generated','revision_required')]))
 put(root+'missing-frames.md','# Missing frames\n\n'+idx(todo))
 put(root+'scene-manifest.json',F)
 table(root+'scene-manifest.csv',[dict(x,drive=link(x['master']['drive']) if x['master'] else '',bindings=' | '.join('@image%d %s'%(i['slot'],i['asset']) for i in x['inputs'])) for x in F],'id legacy_id chapter title status prompt_status image_status source_lines insert_after location cast bindings selected drive')
 table(root+'asset-map.csv',[dict(v,id=k,url=link(v['drive'])) for k,v in A.items()],'id role label owners source url sha256 bytes')
 table(root+'generation-log.csv',[dict(g,id=x['id'],url=link(g['image']['drive']),selected=x['selected']==g['version']) for x in F for g in x['takes']],'id version model cost selected url')
 put('01_Manuscript/indexed.txt',''.join(f'L{j:04} | {s}\n' for j,s in enumerate(L) if j))
 put('04_Continuity/timeline.yaml',[{k:x[k] for k in ['id','cast','location','continuity','source_lines','pool']} for x in F])
 for group,roles in {'wardrobe':['Wardrobe'],'locations':['Location'],'character-states':['Face','Body','Wardrobe','Concealed']}.items():
  put('04_Continuity/'+group+'.yaml',{x['id']:[i['asset'] for i in x['inputs'] if A[i['asset']]['role'] in roles] for x in F})
 put('04_Continuity/continuity-report.md','# Review queue\n\nCheck identity, costume, scale and lighting manually. These are assignments from the source records.\n\n'+'\n'.join('- '+x['id']+' · '+x['location']+' · '+x['continuity'] for x in F))
 for n,name in cfg['characters'].items():
  base='02_References/Characters/'+n+'_'+name.replace(' ','-')+'/'
  assets={k:v for k,v in A.items() if n in v['owners']};appear=[x['id'] for x in F if set(assets).intersection(x['pool']+[i['asset'] for i in x['inputs']])]
  put(base+'character.yaml',dict(id=n,name=name,assets=list(assets),bindings=appear))
  put(base+'README.md','# '+name+'\n\n'+'\n'.join('- ['+k+' · '+v['label']+']('+link(v['drive'])+')' for k,v in assets.items())+'\n\nRelated frames and continuity pools\n\n'+', '.join(appear))
  for k,v in assets.items():put(base+{'Face':'identity','Body':'physique','Wardrobe':'wardrobe','Concealed':'identity'}.get(v['role'],'other')+'/'+k+'.json',v)
 for k,v in A.items():
  if v['role'] in ['Location','Vehicle','Prop','Superseded']:put(('07_Archive/superseded/' if v['role']=='Superseded' else '02_References/Locations/' if v['role']=='Location' else '02_References/Props/')+k+'.json',v)
 summary=[];pdf=canvas.Canvas('START-HERE.pdf',pagesize=(420,720),invariant=True);pdf.setTitle(title)
 def label(y,t,size=12,x=24,color='#143e42',font='Helvetica-Bold',width=370):
  pdf.setFont(font,min(size,width*size/max(1,pdf.stringWidth(t,font,size))));pdf.setFillColor(color);pdf.drawString(x,720-y,t)
 def page(s):
  pdf.setFillColor('#f6f3ec');pdf.rect(0,0,420,720,fill=1,stroke=0);label(32,'PRODUCTION    /    '+title.upper(),10);label(68,s,23);label(700,'V2     /     '+str(pdf.getPageNumber()).zfill(2),9)
 def button(y,t,url,x=24,width=370):
  pdf.setFillColor('#165951');pdf.roundRect(x,720-y-33,width,33,6,fill=1,stroke=0);label(y+21,t,11,x+9,'#ffffff',width=width-18);pdf.linkURL(url,(x,720-y-33,x+width,720-y),relative=0)
 page(title);label(105,stats(F));button(125,'Project folder','https://drive.google.com/drive/folders/'+cfg['source_folder']);button(166,'Open manuscript',link(cfg['manuscript']['drive']))
 label(238,'Chapters and missing frames',15);pg=2
 if cfg.get('live_sheet'):button(555,'Live library and editor','https://docs.google.com/spreadsheets/d/'+cfg['live_sheet']+'/edit')
 for j,ch in enumerate(cfg['chapters'],1):
  g=[x for x in F if x['chapter']==j];base=f'03_Chapters/CH{j:02}/'
  if not g:continue
  y=275+55*(j-1);label(y,f'{j:02}   {ch}   /   p. {pg}',13);label(y+18,'Missing    '+ids(g),11,color='#93451f')
  pg+=(len(g)+5)//6
  summary.append(f'- CH{j:02} · {ch} · {stats(g)} · Missing {ids(g)}')
  put(base+'README.md','# '+ch+'\n\n'+stats(g)+'\n\n'+idx(g));put(base+'chapter.yaml',dict(chapter=j,title=ch,frames=[x['id'] for x in g]))
  put('01_Manuscript/chapters/CH%02d.txt'%j,'\n'.join(L[g[0]['source_lines'][0]:g[-1]['source_lines'][1]+1]))
  from PIL import ImageDraw
  contact=Image.new('RGB',(1080,230*((len(g)+2)//3)),'#153637');draw=ImageDraw.Draw(contact)
  for pos,x in enumerate(g):
   u=(pos%3)*360+8;v=(pos//3)*230+6;k=x['id']
   if k in thumbs:contact.paste(ImageOps.contain(Image.open('02_References/previews/'+k+'.jpg'),(344,194)),(u,v))
   draw.text((u,v+196),k+'   '+x['status'].upper(),fill='white',font_size=18)
  contact.save(base+'contact-sheet.jpg',quality=87)
 label(625,'References    /    p. '+str(pg),14);label(655,'Tap a green button to open the original in Drive.',11);pdf.showPage()
 for j,ch in enumerate(cfg['chapters'],1):
  g=[x for x in F if x['chapter']==j]
  for pos in range(0,len(g),6):
   page(f'{j:02}    {ch}')
   for h,x in enumerate(g[pos:pos+6]):
    y=98+h*97;k=x['id'];label(y,k+'    '+x['title'],13);label(y+17,'L%d    /    %s    /    prompt %s'%(x['insert_after'][0],x['status'],x['prompt_status']),10)
    button(y+26,'Open prompt',editlink(x),24,177)
    if x['master']:button(y+26,'Open image',link(x['master']['drive']),212,182)
   pdf.showPage()
 refs=[k for k in sorted(A) if A[k]['role'] not in ['Frame','Superseded']]
 for pos in range(0,len(refs),12):
  page('Reference library')
  for i,k in enumerate(refs[pos:pos+12]):button(95+i*47,k+'    '+A[k]['label'],link(A[k]['drive']))
  pdf.showPage()
 pdf.save()
 with fitz.open('START-HERE.pdf') as d:
  assert sum(len(p.get_links()) for p in d)==2+len(F)*2-len(todo)+len(refs)+int(bool(cfg.get('live_sheet')))
 put('README.md','# '+title+'\n\n'+stats(F)+(('\n\n[Live library and editor](https://docs.google.com/spreadsheets/d/'+cfg['live_sheet']+'/edit) · Edit prompts and notes in the blue cells. These exports are snapshots. Live sheet changes take priority over local drafts.') if cfg.get('live_sheet') else '')+'\n\nOpen START-HERE.pdf in Drive. Download START-HERE.html and open it in a browser for search, thumbnails, drafts and reader mode. The dashboard works offline except for original file links. Keep downloads private.\n\n## Chapter index\n\n'+'\n'.join(summary)+'\n\n## Maintenance\n\nFrame records track the last synchronized state. Master pointers open full-resolution files in the project. See AGENTS.md and .vn/GUIDE.md. Original image files remain in Drive. Rendered does not imply review.\n')
 put(root+'validation-report.md','# Validation\n\n'+stats(F)+'\n\nStructural checks passed. '+('Decoded and verified media against the import hashes.' if cache else 'Media cache unavailable. Checked pointers against the snapshot.')+' Visual review remains manual.\n\n## Observations\n\n'+'\n'.join('- '+s for s in w))
 data=dict(config=cfg,frames=F,assets=A,lines=L,images=thumbs,files={p:v['id'] for p,v in I.items()})
 html=(HERE/'dashboard.html').read_text().replace('DATA_HERE',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
 put('START-HERE.html',html)
 put('06_Exports/README.md','# Publishing\n\nUse the reader tab for a manuscript preview. Missing frames remain in sequence. No publication is implied.\n')
 put(root+'checksums.sha256',''.join(sha(p)+'  '+str(p)+'\n' for p in sorted(P('.').rglob('*')) if p.is_file() and not any(k in p.parts for k in ['.git','.cache','__pycache__']) and p.name!='checksums.sha256' and p.suffix not in ['.bundle','.zip']))
 print(stats(F),len(w),'observations')
def apply(patch):
 load();d=read(patch)
 if d['project']!=cfg['source_folder']:raise SystemExit('Wrong project')
 edits=[]
 for k,z in d['changes'].items():
  f=paths[k];x=next(x for x in F if x['id']==k);t=z['text'].strip()
  if z['base']!=x['prompt'] or '```' in t:raise SystemExit('Stale or invalid edit '+k)
  if t and sorted(set(map(int,re.findall(r'@image(\d+)',t))))!=list(range(1,len(x['inputs'])+1)):raise SystemExit('Check reference slots '+k)
  edits.append((k,f,t))
 for k,f,t in edits:
  p=f/'prompt.md';put(f/'revisions'/('prompt-'+sha(p)[:16]+'.md'),p.read_text());put(p,'# '+k+bundle(t))
  x=read(f/'frame.yaml');x['prompt_status']='empty' if not t else 'partial' if re.search(r'\[[A-Z][A-Z ]+\]',t) else 'ready'
  if x['status'] != 'archived':x['status']='revision_required' if x['selected'] else 'prompt_ready' if x['prompt_status']=='ready' else 'planned'
  x['review']=dict.fromkeys(x['review'],'pending');put(f/'frame.yaml',x)
 if edits:
  with open('CHANGELOG.md','a') as file:file.write('\nPrompt edits · '+', '.join(k for k,_,_ in edits)+'\n')
  build(None)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['build','validate','apply','inventory']);p.add_argument('patch',nargs='?');p.add_argument('--cache',type=P);p.add_argument('--source-only',action='store_true');args=p.parse_args()
 if args.action=='apply':apply(args.patch)
 elif args.action=='build':build(args.cache)
 else:
  load()
  if args.action=='inventory':print(stats(F));print('Missing',', '.join(x['id'] for x in F if not x['master']))
  else:
   e,w=validate(args.cache,not args.source_only);print(*e,*w,sep='\n');print(len(e),'errors',len(w),'observations');sys.exit(bool(e))
