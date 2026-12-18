"""Private snapshot bridge. Imports never modify their source."""
import argparse, base64, csv, hashlib, io, json, os, re, subprocess, uuid
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from PIL import Image

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def save(path, obj):
    with Path(path).open('x', encoding='utf8') as out:
        json.dump(obj, out, ensure_ascii=False)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def google(url):
    header = {'Authorization':'Bearer '+os.environ['GOOGLE_ACCESS_TOKEN']}
    with urlopen(Request('https://'+url, headers=header), timeout=90) as response:
        return response.read()

def drive(file_id):
    require(re.fullmatch(r'[\w-]+',file_id),'Invalid Drive ID')
    return google('www.googleapis.com/drive/v3/files/'+file_id+'?alt=media')

def overlay(frames, rows):
    def text(v):
        # UNFORMATTED_VALUE returns numbers for numeric cells.
        require(isinstance(v,(str,int,float)) and not isinstance(v,bool),'Expected plain text')
        return v if isinstance(v,str) else str(v)
    values = {}
    for n,r in enumerate(rows,3):
        require(r and str(r[0]).strip(),'Blank sheet row %d. Remove it or restore the frame ID.' % n)
        require(r[0] not in values,'Duplicate frame ID %s in sheet row %d' % (r[0],n))
        values[r[0]] = [text(v) for v in (r+['','',''])[2:4]]
    ids = {x['id'] for x in frames}
    require(set(values)==ids,'Sheet and project frames differ. Missing: %s. Unknown: %s.' % (
        ', '.join(sorted(ids-set(values))) or 'none', ', '.join(sorted(map(str,set(values)-ids))) or 'none'))
    for f in frames:
        f['prompt'],f['notes']=values[f['id']]

def pack(args):
    root=args.checkout
    config=read(root/'project.yaml')
    production=root/'05_Production'
    frames=read(production/'scene-manifest.json')
    with (production/'asset-map.csv').open(encoding='utf-8-sig',newline='') as file:
        assets=list(csv.DictReader(file))
    original=(root/'01_Manuscript/original.txt').read_bytes()
    require(sha(original)==config['manuscript']['sha256'],'Manuscript changed')
    if args.sheet:
        sheet,tab=args.sheet
        require(re.fullmatch(r'[\w-]+',sheet),'Invalid Sheet ID')
        name="'"+tab.replace("'","''")+"'!A3:D"+str(len(frames)+2)
        url='sheets.googleapis.com/v4/spreadsheets/'+sheet+'/values/'+quote(name,safe='')
        overlay(frames,json.loads(google(url+'?valueRenderOption=UNFORMATTED_VALUE')).get('values',[]))
    images=assets+[f['master'] for f in frames if f.get('master')]
    if args.history:
        images.extend(t['image'] for f in frames for t in f['takes'])
    loaded={}
    for item in images:
        if 'drive' not in item:
            m=re.search(r'/d/([\w-]+)',item.get('url',''))
            if m:item['drive']=m[1]
        digest=item['sha256']
        require(re.fullmatch('[0-9a-f]{64}',digest),'Invalid digest')
        if not args.drive and not args.cache:continue
        if digest not in loaded:
            data=(args.cache/digest).read_bytes() if args.cache else drive(item['drive'])
            require(sha(data)==digest,'Media hash mismatch')
            with Image.open(io.BytesIO(data)) as im:
                require(im.format in ('PNG','JPEG','WEBP'),'Unsupported media')
                mime=Image.MIME[im.format]
                im.verify()
            loaded[digest]='data:'+mime+';base64,'+base64.b64encode(data).decode()
        item['src']=loaded[digest]
    save(args.output,dict(format='vns/1',title=config['title'],manuscript=original.decode('utf-8-sig'),
                          numbered=config.get('numbered',False),frames=frames,assets=assets,queue=[],provider='SpicyAPI'))

def unpack(project, target):
    require(project['format']=='vns/1','Unknown format')
    target.mkdir(mode=0o700,parents=True,exist_ok=False)
    cache=target/'cache'
    cache.mkdir()
    rows=[]
    from studio_providers import embedded_images
    sources={x['sha256']:x['src'] for x in embedded_images(project) if x.get('sha256') and x.get('src')}
    for asset in project['assets']:
        src=asset.get('src') or sources.get(asset.get('sha256'))
        if not src:continue
        raw=base64.b64decode(src.split(',',1)[1],validate=True)
        digest=sha(raw)
        require(asset.get('sha256',digest)==digest,'Reference hash mismatch')
        (cache/digest).write_bytes(raw)
        rows.append(dict(id=asset['id'],sha256=digest))
    save(target/'scene-manifest.json',project['frames'])
    with (target/'asset-map.csv').open('x',newline='',encoding='utf8') as stream:
        w=csv.DictWriter(stream,fieldnames=['id','sha256'])
        w.writeheader()
        w.writerows(rows)

def snapshot(project, repo):
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()
    require(Path(git('rev-parse','--show-toplevel')).resolve()==repo.resolve(),'Use the private checkout root')
    require(repo.resolve()!=Path(__file__).resolve().parent,'Use a separate private repository')
    require(not git('status','--porcelain'),'Private checkout has uncommitted changes')
    name='snapshot-'+uuid.uuid4().hex+'.json'
    save(repo/name,project)
    git('add','--',name)
    git('commit','-m','Save private Studio snapshot','--',name)
    print(git('rev-parse','HEAD'),name)

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='op',required=True)
    p=subs.add_parser('pack')
    p.add_argument('checkout',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--sheet',nargs=2,metavar=('ID','TAB'))
    p.add_argument('--history',action='store_true')
    g=p.add_mutually_exclusive_group()
    g.add_argument('--cache',type=Path)
    g.add_argument('--drive',action='store_true')
    for command in ('unpack','snapshot'):
        p=subs.add_parser(command)
        p.add_argument('project',type=Path)
        p.add_argument('destination',type=Path)
    for command in ('status','skill-update'):
        subs.add_parser(command).add_argument('directory',type=Path)
    args=parser.parse_args()
    if args.op in ('status','skill-update'):
        from studio_external import cli
        cli(args.directory,args.op=='skill-update')
    elif args.op=='pack':pack(args)
    else:
        project=read(args.project)
        require(project.get('format')=='vns/1','Expected an exported project')
        (snapshot if args.op=='snapshot' else unpack)(project,args.destination)

if __name__=='__main__':main()
