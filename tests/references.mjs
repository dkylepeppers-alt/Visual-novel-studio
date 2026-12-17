// Phase 5 reference records. Synthetic project only. No provider and no browser.
import assert from 'node:assert/strict'
import * as P from '../web/production.js'
import * as R from '../web/references.js'

const png=sha=>({sha256:sha,bytes:8,type:'image/png'})
const fact=(field,value,extra)=>({field,value,passage:'P000001',chapter:'CH001',scene:'SC001',quote:value,start:1,end:1+value.length,
 provenance:'explicit',confidence:1,scope:'persistent',timeline:'main',time:null,state:false,...extra})
const rec=(id,kind,name,facts,extra)=>({id,kind,name,status:'approved',locked:false,locks:[],edits:{},aliases:[],facts,
 source:null,target:null,reference:{priority:'essential',asset:null},...extra})

function cast(){
 const ada=rec('CHAR001','character','Ada',[
  fact('hair','black'),fact('eyes','grey'),fact('build','slight'),
  fact('injury','scarred brow',{scope:'change',start:40,end:52,timeline:'main',passage:'P000004'})])
 const bea=rec('CHAR002','character','Bea',[fact('hair','brown'),fact('physique','tall')])
 const coat=rec('OUTFIT001','wardrobe','Red coat',[fact('coat','wool')],{source:'CHAR001'})
 const lab=rec('LOC001','location','Lab',[fact('light','evening')])
 const key=rec('OBJ001','object','Key',[fact('material','brass')])
 const ws={version:1,revision:1,fingerprint:'fp',next:{},changed:[],runs:[],history:[],issues:[],records:[ada,bea,coat,lab,key]}
 const project={format:'vns/1',title:'Cast',manuscript:'Ada.',assets:[],frames:[
  {id:'F001',title:'A',source_lines:[1,1],inputs:[],takes:[],master:null,prompt:'one',notes:''},
  {id:'F002',title:'B',source_lines:[1,1],inputs:[],takes:[],master:null,prompt:'two',notes:''},
  {id:'F003',title:'C',source_lines:[1,1],inputs:[],takes:[],master:null,prompt:'three',notes:''}],queue:[],production:ws}
 return project
}

const plan=P.referencePlan(cast().production,[])
const ids=plan.needs.map(n=>n.id)
assert.deepEqual(ids,['REQ-CHAR001-FACE','REQ-CHAR001-BUILD','REQ-CHAR001-LOOK-main-scarred-brow','REQ-CHAR002-FACE','REQ-CHAR002-BUILD','REQ-OUTFIT001','REQ-LOC001','REQ-OBJ001'])
const look=plan.needs.find(n=>n.purpose==='Alternate look')
assert.equal(look.framing,'Knees-up')
assert.deepEqual(look.depends,['REQ-CHAR001-FACE','REQ-CHAR001-BUILD'])
assert.deepEqual(look.range,[40,52])
assert.equal(plan.needs.find(n=>n.id==='REQ-CHAR001-BUILD').depends[0],'REQ-CHAR001-FACE')
assert.deepEqual(plan.needs.find(n=>n.id==='REQ-OUTFIT001').depends,['REQ-CHAR001-FACE','REQ-CHAR001-BUILD'])
assert.deepEqual(plan.needs.find(n=>n.id==='REQ-LOC001').depends,[])
assert.match(plan.expression,/Never bind/)

// A pre-Phase 5 asset becomes one take and that take is the master. The legacy link is the face.
const legacy=cast()
legacy.assets.push({id:'R-FACE',label:'Ada',sha256:'a'.repeat(64),bytes:8,type:'image/png',job:'job-old'})
legacy.production.records[0].reference.asset='R-FACE'
legacy.frames.forEach(f=>f.inputs.push({asset:'R-FACE',slot:1,role:'Identity'}))
const beforeFrames=JSON.parse(JSON.stringify(legacy.frames))
R.normalize(legacy)
const face=legacy.assets.find(a=>a.need==='REQ-CHAR001-FACE')
assert.equal(face.id,'R-FACE')
assert.equal(face.takes.length,1)
assert.equal(face.selected,'v1')
assert.equal(face.master.sha256,'a'.repeat(64))
assert.equal(face.takes[0].job,'job-old')
assert.equal(face.locked,false)
assert.equal(legacy.production.records[0].reference.asset,'R-FACE')
assert.equal(legacy.frames[0].inputs[0].digest,'a'.repeat(64))
assert.deepEqual(legacy.frames.map(f=>({prompt:f.prompt,takes:f.takes,master:f.master})),beforeFrames.map(f=>({prompt:f.prompt,takes:f.takes,master:f.master})))
const again=JSON.stringify(legacy.assets)
R.normalize(legacy)
assert.equal(JSON.stringify(legacy.assets),again)
const embedded={assets:[{id:'R',label:'L',sha256:'a'.repeat(64),src:'data:image/svg+xml;base64,QQ==',type:'image/svg+xml',bytes:2,
 master:{sha256:'a'.repeat(64),type:'image/svg+xml',bytes:2},selected:'v1',
 takes:[{version:'v1',image:{sha256:'a'.repeat(64),type:'image/svg+xml',bytes:2},job:null,upload:null,cost:null,inputs:[],created:null}]}],frames:[]}
R.normalize(embedded)
assert.equal(embedded.assets[0].src,'data:image/svg+xml;base64,QQ==')

// Build and look links never replace the face link. A second normalize keeps the face.
const build=R.ensure(legacy,plan.needs.find(n=>n.id==='REQ-CHAR001-BUILD'),'R-BUILD')
const lookAsset=R.ensure(legacy,look,'R-LOOK')
R.normalize(legacy)
assert.equal(legacy.production.records[0].reference.asset,'R-FACE')
assert.equal(build.need,'REQ-CHAR001-BUILD')
assert.ok(build.records.includes('CHAR001'))
assert.equal(lookAsset.depends[0],'REQ-CHAR001-FACE')

// No upload or generation selects or approves. Lock blocks selection until unlock.
const now='2026-06-01T00:00:00.000Z'
const uploaded=R.addTake(face,png('b'.repeat(64)),{upload:true},now)
assert.equal(uploaded.upload,true)
assert.equal(face.selected,'v1')
assert.equal(face.master.sha256,'a'.repeat(64))
assert.equal(R.approved(face),null)
assert.equal(face.decisions.some(d=>d.action==='approve'),false)
const generated=R.addTake(face,png('c'.repeat(64)),{job:'job-new',cost:'0.035',inputs:[]},now)
assert.equal(generated.job,'job-new')
assert.equal(generated.cost,'0.035')
assert.equal(face.selected,'v1')
assert.equal(R.addTake(face,png('d'.repeat(64)),{job:'job-new'},now),null)
assert.equal(face.takes.length,3)
R.selectMaster(face,'v2',now)
assert.equal(face.selected,'v2')
assert.equal(face.master.sha256,'b'.repeat(64))
assert.equal(R.approved(face),null)
assert.equal(face.decisions.at(-1).action,'select')
R.setLock(face,true,now)
assert.throws(()=>R.selectMaster(face,'v1',now),/Unlock/)
assert.equal(face.selected,'v2')
R.setLock(face,false,now)
R.selectMaster(face,'v1',now)
assert.equal(face.selected,'v1')

// Only an approval of the current take and digest unlocks a dependency.
assert.equal(R.dependencyBlock(build.depends,legacy.assets).startsWith('Unapproved'),true)
R.approve(face,'v2',now)
assert.equal(R.approved(face),null)
R.approve(face,'v1',now)
assert.equal(R.approved(face).version,'v1')
assert.equal(R.approved(face).digest,'a'.repeat(64))
const names=new Map([['REQ-CHAR001-FACE','Ada · Facial master']])
assert.equal(R.dependencyBlock(['REQ-CHAR001-FACE'],legacy.assets,names),null)
const preview=R.slots(['REQ-CHAR001-FACE'],legacy.assets,names).map(s=>s.digest)
R.selectMaster(face,'v3',now)
assert.throws(()=>R.assertCurrent(['REQ-CHAR001-FACE'],legacy.assets,preview,names),/dependency changed/i)
assert.equal(R.approved(face),null)
assert.throws(()=>R.slots(build.depends,legacy.assets,names),/Unapproved/)

// Replacing a master used by three frames flags them and leaves their own data alone.
R.selectMaster(face,'v1',now)
R.approve(face,'v1',now)
for(const frame of legacy.frames)frame.inputs=[...frame.inputs]
const frozen=JSON.parse(JSON.stringify(legacy.frames))
R.selectMaster(face,'v2',now)
assert.equal(face.locked,false)
for(const frame of legacy.frames){
 assert.equal(R.flagged(frame,legacy.assets),true)
 assert.equal(frame.inputs[0].digest,'a'.repeat(64))
}
assert.deepEqual(legacy.frames.map(f=>({prompt:f.prompt,notes:f.notes,takes:f.takes,master:f.master,inputs:f.inputs})),
 frozen.map(f=>({prompt:f.prompt,notes:f.notes,takes:f.takes,master:f.master,inputs:f.inputs})))
R.setLock(face,true,now)
assert.throws(()=>R.selectMaster(face,'v3',now),/Unlock/)
assert.equal(face.selected,'v2')
R.setLock(face,false,now)

// A reference with no bindings can be archived. One that is bound cannot.
const loose=R.manual(legacy,'Prop','R-LOOSE')
R.archive(legacy,loose)
assert.equal(loose.archived,true)
R.restore(loose)
assert.equal(loose.archived,false)
assert.throws(()=>R.archive(legacy,face),/used by a scene/)
assert.equal(face.archived,false)

// Merge keeps the surviving record's face link and the takes on that asset.
const merged=cast()
const survivor=merged.production.records[0]
const absorbed=merged.production.records[1]
absorbed.status='merged'
absorbed.into='CHAR001'
merged.assets.push({id:'R-BEA',label:'Bea',need:'REQ-CHAR002-FACE',records:['CHAR002'],sha256:'e'.repeat(64),bytes:4,type:'image/png',
 takes:[{version:'v1',image:png('e'.repeat(64)),job:null,upload:null,cost:null,inputs:[],created:now}],
 master:png('e'.repeat(64)),selected:'v1',locked:false,decisions:[],prompt:{text:'bea',provenance:'manual'},depends:[]})
survivor.reference.asset='R-BEA'
R.normalize(merged)
const kept=merged.assets.find(a=>a.id==='R-BEA')
assert.equal(kept.need,'REQ-CHAR001-FACE')
assert.equal(kept.takes.length,1)
assert.equal(kept.prompt.text,'bea')
assert.equal(survivor.reference.asset,'R-BEA')
assert.ok(!merged.assets.some(a=>a.need==='REQ-CHAR002-FACE'))

// Slot order of a wardrobe is face then build, and expression is refused.
R.selectMaster(face,'v1',now)
const ordered=R.slots(legacy.assets.find(a=>a.need==='REQ-OUTFIT001')?[]:['REQ-CHAR001-FACE'],legacy.assets,names)
assert.deepEqual(ordered.map(s=>s.slot),[1])
const wardrobe=R.ensure(legacy,plan.needs.find(n=>n.id==='REQ-OUTFIT001'),'R-COAT')
assert.deepEqual(wardrobe.depends,['REQ-CHAR001-FACE','REQ-CHAR001-BUILD'])
face.role='Expression'
assert.throws(()=>R.slots(wardrobe.depends,legacy.assets,names),/expression and gaze/)
face.role='Identity'
assert.equal(R.tagsMatch('Use @image1 and @image2',2),true)
assert.equal(R.tagsMatch('Use @image1',2),false)
assert.equal(R.tagsMatch('A face',0),true)
assert.equal(R.tagsMatch('Use @image1',0),false)

console.log('PASS reference records, plan order, dependencies, migration, lock, approval and frame flags')
