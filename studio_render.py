"""Default quote-bound renderer. Optional compatible endpoints require explicit submission."""
import argparse, base64, io, json, os, re, sys
from pathlib import Path
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parent/'.agents/skills/visual-novel-illustrator/scripts'))
import render_scene as engine

def alternate():
    parser=argparse.ArgumentParser()
    parser.add_argument('--provider',choices=['nano','custom'],required=True)
    parser.add_argument('--project',type=Path,required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--submit',action='store_true')
    parser.add_argument('frame')
    a=parser.parse_args()
    project=json.loads(a.project.read_text())
    frame,=[f for f in project['frames'] if f['id']==a.frame]
    refs=[]
    for i,item in enumerate(frame['inputs'],1):
        engine.require(item['slot']==i and not re.search('expression|gaze|eyeline',item['role'],re.I),'Invalid binding')
        asset,=[r for r in project['assets'] if r['id']==item['asset']]
        src=asset['src']
        engine.require(re.match('^data:image/(png|jpeg|webp);base64,',src),'Use embedded raster references')
        raw=base64.b64decode(src.split(',')[1],validate=True)
        engine.require(engine.sha256(raw).hexdigest()==asset['sha256'],'Reference changed')
        refs.append(src)
    prompt=frame['prompt']
    engine.require(prompt.strip() and not frame.get('sync_warning') and frame.get('status')!='archived','Review frame')
    engine.require(set(map(int,re.findall(r'@image(\d+)',prompt)))==set(range(1,len(refs)+1)),'Tag mismatch')
    body=dict(model=a.model,prompt=prompt,n=1)
    if refs:body['input_references']=refs
    print(a.provider,a.model,a.frame,len(refs),'references')
    if not a.submit:return
    nano=a.provider=='nano'
    url='https://nano-gpt.com/api/v1/images' if nano else os.environ['STUDIO_ENDPOINT']
    token=os.environ['NANOGPT_API_KEY' if nano else 'STUDIO_API_KEY']
    receipt=a.output.with_suffix(a.output.suffix+'.request.json')
    engine.require(not a.output.exists(),'Choose a fresh output')
    with receipt.open('x') as r:
        json.dump(dict(hash=engine.sha256(json.dumps(body).encode()).hexdigest(),provider=a.provider),r)
    result=engine.transfer(url,'POST',json.dumps(body).encode(),{'Authorization':'Bearer '+token,'Content-Type':'application/json'},600)
    receipt.with_suffix('.response.json').open('xb').write(result)
    item=json.loads(result)['data'][0]
    raw=base64.b64decode(item['b64_json'],validate=True) if item.get('b64_json') else engine.transfer(item['url'])
    with Image.open(io.BytesIO(raw)) as im:im.verify()
    with a.output.open('xb') as out:out.write(raw)

if __name__=='__main__':
    os.umask(0o077)
    if '--provider' in sys.argv:alternate()
    else:engine.main()
