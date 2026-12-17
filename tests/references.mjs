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
assert.deepEqual(ids.filter(id=>!id.includes('-LOOK-')),['REQ-CHAR001-FACE','REQ-CHAR001-BUILD','REQ-CHAR002-FACE','REQ-CHAR002-BUILD','REQ-OUTFIT001','REQ-LOC001','REQ-OBJ001'])
assert.match(ids.find(id=>id.startsWith('REQ-CHAR001-LOOK-')),/^REQ-CHAR001-LOOK-[0-9a-f]{64}$/)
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

// Distinct looks keep distinct ids when the visible text shares a prefix or is not Latin.
const twins=cast()
twins.production.records[0].facts.push(fact('injury','scarred brow and a much longer description of the same wound',{scope:'change',timeline:'main'}))
twins.production.records[0].facts.push(fact('disguise','瘢痕',{scope:'temporary',timeline:'dream'}))
twins.production.records[0].facts.push(fact('disguise','伤疤',{scope:'temporary',timeline:'dream'}))
const lookIds=P.referencePlan(twins.production).needs.filter(n=>n.purpose==='Alternate look').map(n=>n.id)
assert.equal(new Set(lookIds).size,lookIds.length)
assert.equal(lookIds.length,4)

// A merged character's dependencies, including a manual reference, follow the surviving need.
const moved=cast()
moved.production.records[1].status='merged'
moved.production.records[1].into='CHAR001'
moved.production.records[0].reference.asset='R-FACE'
moved.assets.push({id:'R-FACE',label:'Ada',need:'REQ-CHAR001-FACE',records:['CHAR001'],sha256:'a'.repeat(64),bytes:4,type:'image/png',
 takes:[{version:'v1',image:png('a'.repeat(64)),job:null,upload:null,cost:null,inputs:[],created:now}],
 master:png('a'.repeat(64)),selected:'v1',locked:false,decisions:[{action:'approve',date:now,asset:'R-FACE',version:'v1',digest:'a'.repeat(64)}],
 prompt:{text:'face',provenance:'manual'},depends:[]})
moved.assets.push({id:'R-BUILD2',label:'Bea build',need:'REQ-CHAR002-BUILD',records:['CHAR002'],depends:['REQ-CHAR002-FACE'],
 takes:[],master:null,selected:null,locked:false,decisions:[],prompt:{text:'',provenance:'manual'}})
moved.assets.push({id:'R-MANUAL',label:'Note',need:null,records:[],depends:['REQ-CHAR002-FACE','R-KEEP'],
 takes:[],master:null,selected:null,locked:false,decisions:[],prompt:{text:'',provenance:'manual'}})
R.normalize(moved)
assert.deepEqual(moved.assets.find(a=>a.id==='R-BUILD2').depends,['REQ-CHAR001-FACE'])
assert.deepEqual(moved.assets.find(a=>a.id==='R-MANUAL').depends,['REQ-CHAR001-FACE','R-KEEP'])
assert.equal(R.dependencyBlock(['REQ-CHAR001-FACE'],moved.assets),null)

// Archiving releases the plan row. A new upload stays on that row, and the archived takes remain.
const shelf=cast()
const oldLoc={id:'R-LAB',label:'Lab',need:'REQ-LOC001',records:['LOC001'],archived:true,takes:[{version:'v1',image:png('b'.repeat(64))}],
 master:png('b'.repeat(64)),selected:'v1',locked:false,decisions:[],prompt:{text:'old',provenance:'manual'},depends:[]}
shelf.assets.push(oldLoc)
shelf.production.records.find(r=>r.id==='LOC001').reference.asset='R-LAB'
const fresh=R.ensure(shelf,P.referencePlan(shelf.production,shelf.assets).needs.find(n=>n.id==='REQ-LOC001'),'R-LAB2')
R.addTake(fresh,png('c'.repeat(64)),{upload:true},now)
R.normalize(shelf)
assert.equal(fresh.need,'REQ-LOC001')
assert.equal(fresh.takes.length,1)
assert.equal(oldLoc.need,null)
assert.equal(oldLoc.takes.length,1)
assert.equal(shelf.production.records.find(r=>r.id==='LOC001').reference.asset,'R-LAB2')

// An explicit linked master is kept. Clearing it is not undone. A build cannot take the face link.
const relink=cast()
const faceA={id:'A',label:'A',need:'REQ-CHAR001-FACE',records:['CHAR001'],takes:[{version:'v1',image:png('a'.repeat(64))}],
 master:png('a'.repeat(64)),selected:'v1',locked:false,decisions:[],prompt:{text:'',provenance:'manual'},depends:[]}
const faceB={id:'B',label:'B',need:null,records:[],takes:[],master:null,selected:null,locked:false,decisions:[],prompt:{text:'',provenance:'manual'},depends:[]}
relink.assets.push(faceA,faceB)
relink.production.records[0].reference.asset='B'
R.normalize(relink)
assert.equal(faceB.need,'REQ-CHAR001-FACE')
assert.equal(faceA.need,null)
assert.equal(faceA.takes.length,1)
assert.equal(relink.production.records[0].reference.asset,'B')
relink.production.records[0].reference.asset=null
R.normalize(relink)
assert.equal(relink.production.records[0].reference.asset,null)
const buildOnly={id:'BUILD',label:'Build',need:'REQ-CHAR001-BUILD',purpose:'Build',records:['CHAR001'],takes:[],master:null,selected:null,locked:false,decisions:[],prompt:{text:'',provenance:'manual'},depends:['REQ-CHAR001-FACE']}
relink.assets.push(buildOnly)
relink.production.records[0].reference.asset='BUILD'
R.normalize(relink)
assert.equal(relink.production.records[0].reference.asset,'B')
assert.equal(buildOnly.need,'REQ-CHAR001-BUILD')

// Draft evidence uses a saved correction, keeps a scoped look, and still includes location and object facts.
legacy.production.records[0].edits={hair:'brown'}
const shown=R.evidenceFor(legacy,legacy.assets.find(a=>a.need==='REQ-CHAR001-FACE'),plan.needs.find(n=>n.id.startsWith('REQ-CHAR001-LOOK-')))
assert.equal(shown.appearance.find(f=>f.field==='hair').value,'brown')
assert.equal(shown.appearance.find(f=>f.field==='hair').provenance,'user-defined')
assert.equal(shown.looks.find(f=>f.field==='injury').provenance,'explicit')
const lab=R.evidenceFor(legacy,{records:['LOC001']}, {record:'LOC001'})
const keyEv=R.evidenceFor(legacy,{records:['OBJ001']},{record:'OBJ001'})
assert.equal(lab.appearance.find(f=>f.field==='light').value,'evening')
assert.equal(keyEv.appearance.find(f=>f.field==='material').value,'brass')
const express={...legacy.assets.find(a=>a.id==='R-FACE'),role:'Expression',depends:[]}
legacy.assets.find(a=>a.need==='REQ-CHAR001-BUILD').depends=['R-FACE']
legacy.assets.find(a=>a.id==='R-FACE').role='Expression'
assert.throws(()=>R.draftSource(legacy,legacy.assets.find(a=>a.need==='REQ-CHAR001-BUILD'),null),/expression and gaze/)

// An older receipt addressed by name becomes a new manual take and is not selected.
const recovered=R.placeJob(legacy,{id:'job-old-name',target:'Moonlight',inputs:[]},png('d'.repeat(64)),now,'R-OLD')
assert.equal(recovered.created,true)
assert.equal(recovered.asset.need,null)
assert.equal(recovered.asset.selected,null)
assert.equal(recovered.take.job,'job-old-name')
assert.equal(R.placeJob(legacy,{id:'job-old-name',target:'Moonlight'},png('d'.repeat(64)),now,'R-OLD2'),null)

console.log('PASS reference records, plan order, dependencies, migration, lock, approval and frame flags')
