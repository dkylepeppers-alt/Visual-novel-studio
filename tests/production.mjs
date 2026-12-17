// Phase 3C workspace logic with a synthetic manuscript. No provider, browser or network.
import assert from 'node:assert/strict'
import {structure,revise} from '../web/manuscript.js'
import * as P from '../web/production.js'

const text='# One\n\nAda wore a red coat. Her hair was black.\n\nBea held the brass key.\n\n# Two\n\nAda gave the brass key to Bea.\n\nA gull called once.'
const s1=await structure(text)
const at=(s,t,quote,field,value,extra={})=>{
 const p=s.passages.find(x=>t.slice(x.start,x.end).includes(quote))
 const start=t.indexOf(quote,p.start)
 return {kind:'character',name:'Ada',field,value,passage:p.id,chapter:p.chapter,scene:p.scene,quote,start,end:start+quote.length,
  provenance:'explicit',confidence:1,scope:'persistent',timeline:'main',time:null,...extra}
}
function draft(entities,options={},run='run-1'){
 const timeline=entities.flatMap(e=>e.facts.filter(f=>f.provenance==='explicit').map(f=>({entity:e.id,...f})))
 return {version:1,run,fingerprint:'fp-'+run,profile:{model:'fixture'},options,entities,conflicts:[],timeline}
}
const ada=(s,t)=>({id:'CHAR001',kind:'character',name:'Ada',facts:[
 at(s,t,'red coat','coat','red'),at(s,t,'hair was black','hair','black'),at(s,t,'Ada gave','action','gave key',{scope:'event'})]})
const bea=(s,t)=>({id:'CHAR002',kind:'character',name:'Bea',facts:[at(s,t,'Bea held','pose','holding key',{name:'Bea'})]})
const key=(s,t)=>({id:'OBJ001',kind:'object',name:'Key',facts:[at(s,t,'brass key','material','brass',{name:'Key'}),
 at(s,t,'to Bea','owner','Bea',{name:'Key',scope:'change'})]})
const gull={id:'OBJ002',kind:'object',name:'Gull',facts:[at(s1,text,'A gull','sound','call',{name:'Gull'})]}
const first=draft([ada(s1,text),bea(s1,text),key(s1,text),gull])
first.conflicts=[{reason:'Unexplained change',passage:first.entities[2].facts[1].passage,name:'Key',field:'owner',previous:null}]

// Preview, then commit against the revision the preview showed.
let ws=P.adopt(null,first)
const preview=P.diff(null,ws)
assert.deepEqual(preview.records.added,['CHAR001','CHAR002','OBJ001','OBJ002'])
assert.equal(preview.added.length,7)
ws=P.commit(null,ws,0,{action:'apply',summary:'first'})
assert.equal(ws.revision,1)
assert.equal(ws.issues[0].id,'CONFLICT001')
assert.throws(()=>P.commit(ws,P.adopt(ws,first),0,{action:'apply',summary:'stale'}),/changed since this preview/)
// Reapplying the same draft is idempotent.
assert.equal(JSON.stringify(P.adopt(ws,first).records),JSON.stringify(ws.records))

// Edits, locks and approvals.
ws=P.change(ws,ws.revision,{action:'edit',summary:'Edit'},w=>{
 P.edit(w,'CHAR001',{fields:{coat:'green',eyes:'grey'},locks:['hair']})
 P.setStatus(w,['CHAR001'],'approved')
})
const adaValues=Object.fromEntries(P.values(P.find(ws,'CHAR001')).map(v=>[v.field,v]))
assert.equal(adaValues.coat.value,'green')
assert.equal(adaValues.coat.provenance,'user-defined')
assert.equal(adaValues.hair.locked,true)
assert.throws(()=>P.change(ws,ws.revision,{},w=>P.edit(w,'CHAR001',{fields:{hair:'blond'}})),/Unlock hair/)

// A mistaken merge is undone exactly, including links and statuses.
const beforeMerge=JSON.stringify(ws.records)
ws=P.change(ws,ws.revision,{action:'merge',summary:'Merge CHAR002 into CHAR001'},w=>P.merge(w,['CHAR001','CHAR002']))
assert.equal(P.find(ws,'CHAR002').status,'merged')
assert.ok(P.find(ws,'CHAR001').aliases.includes('Bea'))
assert.throws(()=>P.undo(ws,ws.revision-1),/Reload/)
ws=P.undo(ws,ws.revision)
assert.equal(JSON.stringify(ws.records),beforeMerge)
assert.throws(()=>P.change(ws,ws.revision,{},w=>P.merge(w,['CHAR001','OBJ001'])),/one kind/)

// Resolve a conflict by accepting the transition.
ws=P.change(ws,ws.revision,{action:'resolve',summary:'r'},w=>P.resolve(w,'CONFLICT001','change'))
assert.equal(ws.issues[0].status,'resolved')
const owner=P.stateAt(ws,text.length,'main').find(x=>x.field==='owner')
assert.equal(owner.value,'Bea')
assert.equal(P.stateAt(ws,text.length,'main').find(x=>x.field==='coat').value,'green')

// Split two citations into a new record with a fresh ID. IDs are never recycled.
ws=P.change(ws,ws.revision,{action:'split',summary:'s'},w=>P.split(w,'OBJ001',[0],'Brass'))
assert.equal(P.find(ws,'OBJ003').name,'Brass')
ws=P.undo(ws,ws.revision)
ws=P.change(ws,ws.revision,{action:'split',summary:'s'},w=>P.split(w,'OBJ001',[0],'Brass'))
assert.equal(P.find(ws,'OBJ004').name,'Brass')
ws=P.undo(ws,ws.revision)

// Revise: insert a paragraph in chapter one and change Bea's passage. Unchanged citations move with their passage.
const edited=text.replace('# One\n\n','# One\n\nMorning came.\n\n').replace('Bea held the brass key.','Bea dropped the brass key.')
const s2=await revise(text,s1,edited)
const rebased=structuredClone(ws)
const report=P.rebase(rebased,s1,s2,edited)
assert.equal(report.changed,2)
for(const f of P.find(rebased,'CHAR001').facts)assert.equal(edited.slice(f.start,f.end),f.quote)
assert.ok(P.find(rebased,'CHAR002').facts.every(f=>f.stale))
assert.equal(P.find(rebased,'CHAR002').review,true)
ws=P.commit(ws,rebased,ws.revision,{action:'revise',summary:'Manuscript revision',undoable:false})
assert.throws(()=>P.undo(ws,ws.revision),/Nothing to undo/)
assert.deepEqual(P.diff(null,ws).stale.map(x=>x.record),["CHAR002","OBJ001"])

// Selective reanalysis of the changed passages only.
const second=draft([{id:'CHAR001',kind:'character',name:'Ada',facts:[at(s2,edited,'Morning','hair','silver')]},
 {id:'CHAR002',kind:'character',name:'Bea',facts:[at(s2,edited,'Bea dropped','pose','dropping key',{name:'Bea'})]}],
 {scope:ws.changed,categories:['character']},'run-2')
const base=ws.revision
const proposed=P.adopt(ws,second)
const change=P.diff(ws,proposed)
assert.deepEqual(change.added.map(x=>x.value),['dropping key'])
assert.equal(change.records.added.length,0)
const adaAfter=P.find(proposed,'CHAR001')
assert.equal(adaAfter.status,'approved')
assert.equal(adaAfter.edits.coat,'green')
assert.ok(!adaAfter.facts.some(f=>f.value==='silver'),'locked field kept')
assert.equal(adaAfter.facts.length,3,'out-of-scope evidence kept')
assert.deepEqual(proposed.changed,[])
// Another commit lands first: the preview is stale and must be rejected.
const concurrent=P.change(ws,ws.revision,{action:'edit',summary:'other tab'},w=>P.edit(w,'OBJ001',{fields:{size:'small'}}))
assert.throws(()=>P.commit(concurrent,proposed,base,{action:'apply',summary:'late'}),/changed since this preview/)
ws=P.commit(ws,proposed,base,{action:'apply',summary:'selected'})
ws=P.change(ws,ws.revision,{action:'stale',summary:'drop'},w=>P.dropStale(w))
assert.ok(ws.records.every(r=>r.facts.every(f=>!f.stale)))

// Reference plan: facial master in @image1 head and bare shoulders, knees-up build after it, one-offs skipped.
ws=P.change(ws,ws.revision,{action:'edit',summary:'link'},w=>P.edit(w,'CHAR001',{asset:'R1',priority:'essential'}))
const plan=P.referencePlan(ws,[{id:'R1',label:'Ada face'}])
const face=plan.needs.find(n=>n.id==='REQ-CHAR001-FACE')
assert.deepEqual([face.slot,face.framing,face.asset,face.priority],['@image1','Head and bare shoulders','R1','essential'])
assert.deepEqual(plan.needs.find(n=>n.id==='REQ-CHAR001-BUILD').depends,[face.id])
assert.equal(plan.needs.find(n=>n.id==='REQ-CHAR001-BUILD').framing,'Knees-up')
assert.ok(plan.skipped.some(x=>x.record==='OBJ002'))
assert.match(plan.expression,/expression and gaze/)
const excluded=P.change(ws,ws.revision,{},w=>P.edit(w,'CHAR001',{priority:'excluded'}))
assert.deepEqual(P.referencePlan(excluded).excluded,['CHAR001'])

// Hand-off: no duplicate IDs, no missing links, no renders. Rejected records are left out.
const project={title:'Fixture',manuscript:edited,structure:s2,production:ws,assets:[{id:'R1'}],
 frames:[{id:'F001',title:'One',source_lines:[3,3],master:null}]}
const h=P.handoff(project)
assert.deepEqual(P.checkHandoff(h),[])
assert.equal(h.renders.length,0)
assert.ok(h.entities.some(e=>e.id==='CHAR001'&&e.values.some(v=>v.field==='coat'&&v.value==='green')))
const rejected=P.change(ws,ws.revision,{},w=>P.setStatus(w,['CHAR002'],'rejected'))
assert.ok(!P.handoff({...project,production:rejected}).entities.some(e=>e.id==='CHAR002'))
h.relationships.push({id:'REL001',source:'CHAR404',target:null,facts:[]})
assert.match(P.checkHandoff(h).join(),/missing CHAR404/)

// Untrusted imports.
P.validate(JSON.parse(JSON.stringify(ws)))
const dup=structuredClone(ws);dup.records.push(structuredClone(dup.records[0]))
assert.throws(()=>P.validate(dup),/Invalid production/)
assert.throws(()=>P.validate({version:1,revision:0,records:'x'}),/Invalid production/)

// Line anchors: before the edit stay, after it shift, inside it are flagged.
const frames=[{source_lines:[1,1]},{source_lines:[3,3],insert_after:[3,4]},{source_lines:[9,9],insert_after:[9,null]}]
assert.equal(P.remapFrames('a\nb\nc\nd\ne\nf\ng\nh\ni','a\nb\nC\nx\nd\ne\nf\ng\nh\ni',frames),1)
assert.deepEqual(frames.map(f=>[f.source_lines,!!f.anchor_review]),[[[1,1],false],[[3,4],true],[[10,10],false]])
assert.deepEqual(frames[2].insert_after,[10,null])
console.log('PASS production review, locks, merge undo, conflicts, selective revision, stale commits, reference plan, hand-off')
