// Phase 3C read-only helpers for committed records. Synthetic workspace. No provider, browser, server or network.
import assert from 'node:assert/strict'
import {structure} from '../web/manuscript.js'
import * as P from '../web/production.js'

const text='# One\n\nAda wore a red coat.\n\nBea held the brass key.\n\n# Two\n\nAda gave the brass key to Bea.'
const s=await structure(text)
const at=(name,quote,field,value,extra={})=>{
 const p=s.passages.find(x=>text.slice(x.start,x.end).includes(quote))
 const start=text.indexOf(quote,p.start)
 return {name,field,value,passage:p.id,chapter:p.chapter,scene:p.scene,quote,start,end:start+quote.length,
  provenance:'explicit',confidence:1,scope:'persistent',timeline:'main',time:null,state:true,...extra}
}
const rec=(id,kind,name,facts,extra={})=>({id,kind,name,status:'draft',locked:false,locks:[],edits:{},aliases:[],facts,source:null,target:null,
 reference:{priority:null,asset:null},...extra})
const ws={version:1,revision:3,fingerprint:'fp',next:{CHAR:3,OBJ:2,REL:2,CONFLICT:2},changed:[],runs:['run-1'],history:[],
 issues:[{id:'CONFLICT001',reason:'Unexplained change',status:'open'}],
 records:[
  rec('CHAR001','character','Ada',[at('Ada','red coat','coat','red'),at('Ada','Ada gave','action','gives key',{scope:'event',state:false})],
   {status:'approved',edits:{coat:'green'},locks:['coat']}),
  rec('CHAR002','character','Bea',[at('Bea','Bea held','pose','holding key')]),
  rec('OBJ001','object','Key',[at('Key','brass key','material','brass'),at('Key','to Bea','owner','Bea',{scope:'change'})],{reference:{priority:'essential',asset:null}}),
  rec('REL001','relationship','Ada and Bea',[at('Ada','Ada gave','trust','high')],{source:'CHAR001',target:'CHAR002'})]}

// Shape checks for imported copies.
assert.equal(P.validate(structuredClone(ws)).revision,3)
for(const broken of [{...ws,revision:-1},{...ws,records:[{...ws.records[0],kind:'monster'}]},
 {...ws,records:[ws.records[0],ws.records[0]]},{...ws,issues:[{id:'CHAR001',reason:'x'}]},
 {...ws,records:[{...ws.records[1],reference:undefined}]},{...ws,records:[{...ws.records[1],locked:undefined}]},
 {...ws,records:[{...ws.records[1],reference:{priority:'urgent',asset:null}}]},
 {...ws,records:[{...ws.records[1],merges:[{record:{id:'CHAR009'}}]}]}])
 assert.throws(()=>P.validate(broken),/Invalid production records/)

// A manual edit wins over cited facts and reports its lock.
const ada=Object.fromEntries(P.values(ws.records[0]).map(v=>[v.field,v]))
assert.deepEqual([ada.coat.value,ada.coat.provenance,ada.coat.locked],['green','user-defined',true])
assert.equal(ada.action.value,'gives key')
assert.equal(P.values({...ws.records[2],facts:ws.records[2].facts.map(f=>({...f,stale:true}))}).length,0)

// Faces first in @image1 with head and bare shoulders, builds knees-up. One-off mentions are skipped.
const plan=P.referencePlan(ws)
assert.deepEqual(plan.needs.map(n=>n.id),['REQ-OBJ001','REQ-CHAR001-FACE','REQ-CHAR001-BUILD'])
const face=plan.needs[1]
assert.deepEqual([face.slot,face.framing,face.role],['@image1','Head and bare shoulders','Identity'])
assert.deepEqual(plan.needs[2].depends,['REQ-CHAR001-FACE'])
assert.deepEqual(plan.skipped.map(x=>x.record),['CHAR002'])
assert.match(plan.expression,/expression and gaze/)
const excluded=structuredClone(ws);excluded.records[2].reference.priority='excluded'
assert.deepEqual(P.referencePlan(excluded).excluded,['OBJ001'])

// The hand-off carries stable IDs, never requests renders and checks its own links.
const frames=[{id:'F001',title:'Coat',source_lines:[3,3]},{id:'F002',title:'Key',source_lines:[5,5]}]
const h=P.handoff({title:'Fixture',production:ws,structure:s,frames,assets:[]})
assert.equal(h.format,'vns-handoff/1')
assert.deepEqual(h.renders,[])
assert.deepEqual(P.checkHandoff(h),[])
assert.equal(h.relationships[0].source,'CHAR001')
assert.equal(h.continuity.issues[0].id,'CONFLICT001')
const broken=structuredClone(h);broken.relationships[0].target='CHAR404';broken.renders=[{}]
assert.deepEqual(P.checkHandoff(broken),['REL001 links to missing CHAR404','Hand-off must not request renders'])
assert.throws(()=>P.handoff({production:ws,frames}),/build the outline/)

// Line anchors after the edited block shift. Anchors inside it are flagged for review.
const moved=structuredClone(frames)
assert.equal(P.remapFrames(text,text.replace('Bea held the brass key.','Bea held\nthe brass key.'),moved),1)
assert.deepEqual(moved[0],frames[0])
assert.equal(moved[1].anchor_review,true)
const later=[{id:'F003',title:'End',source_lines:[9,9]}]
assert.equal(P.remapFrames(text,text.replace('# One','# One\n\nPrologue.'),later),0)
assert.deepEqual(later[0].source_lines,[11,11])
const after=[{id:'F003',title:'End',source_lines:[9,9]}]
assert.equal(P.remapFrames(text,text.replace('Bea held','Bea held\n'),after),0)
assert.deepEqual(after[0].source_lines,[10,10])
// The placement line moves on its own when it sits after the edit, apart from its source lines.
const placed=[{id:'F004',title:'Late',source_lines:[3,3],insert_after:[9,null]}]
assert.equal(P.remapFrames(text,text.replace('Bea held the brass key.','Bea held the brass key.\n\nA pause.'),placed),0)
assert.deepEqual([placed[0].source_lines,placed[0].insert_after],[[3,3],[11,null]])
const inside=[{id:'F005',title:'Late',source_lines:[3,3],insert_after:[5,null]}]
assert.equal(P.remapFrames(text,text.replace('Bea held','Bea dropped'),inside),1)
assert.equal(inside[0].anchor_review,true)

// Narrative threads named by the cited facts.
assert.deepEqual(P.threads(ws),['main'])
console.log('PASS production helpers: validate, values, reference plan, hand-off, anchor remap')
