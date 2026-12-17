// Phase 3C. Reviewed production records live in project.production and travel with vns/1.
// Every function here is pure: it returns a new workspace and never touches the DOM.
export const KINDS=['character','location','wardrobe','object','relationship','event','beat','anchor']
export const PREFIX={character:'CHAR',location:'LOC',wardrobe:'OUTFIT',object:'OBJ',relationship:'REL',event:'EVT',beat:'BEAT',anchor:'ANC'}
export const PRIORITIES=['essential','high','normal','low','excluded']
export const STATUSES=['draft','approved','rejected','removed','merged']
const ACTIVE=new Set(['draft','approved'])
const KEYED=new Set(['relationship','event','beat','anchor'])
const VISUAL=new Set(['character','location','wardrobe','object'])
const fold=x=>String(x??'').toLowerCase()
const clone=x=>structuredClone(x)
const HISTORY=20

export const empty=()=>({version:1,revision:0,fingerprint:null,next:{},records:[],issues:[],runs:[],changed:[],history:[]})
export const active=r=>ACTIVE.has(r.status)

// Imported projects are untrusted. Reject shapes that later code would trust.
export function validate(ws){
 const bad=()=>{throw Error('Invalid production records')}
 if(!ws||typeof ws!=='object'||ws.version!==1||!Number.isInteger(ws.revision)||ws.revision<0)bad()
 for(const key of ['records','issues','runs','changed','history'])if(!Array.isArray(ws[key]))bad()
 if(!ws.next||typeof ws.next!=='object')bad()
 const ids=new Set()
 for(const r of ws.records){
  if(typeof r?.id!=='string'||!/^[A-Z]+\d+$/.test(r.id)||ids.has(r.id)||!KINDS.includes(r.kind)||
     !STATUSES.includes(r.status)||typeof r.name!=='string'||!Array.isArray(r.facts)||!Array.isArray(r.aliases)||
     !Array.isArray(r.locks)||!r.edits||typeof r.edits!=='object')bad()
  for(const f of r.facts)if(typeof f?.field!=='string'||typeof f.value!=='string'||typeof f.passage!=='string'||
     !Number.isInteger(f.start)||!Number.isInteger(f.end)||f.end<f.start)bad()
  ids.add(r.id)
 }
 for(const i of ws.issues)if(typeof i?.id!=='string'||ids.has(i.id)||typeof i.reason!=='string')bad();else ids.add(i.id)
 return ws
}

function allocate(ws,prefix){
 let n=ws.next[prefix]||0
 const taken=new Set([...ws.records,...ws.issues].map(x=>x.id))
 do n++;while(taken.has(prefix+String(n).padStart(3,'0')))
 ws.next[prefix]=n
 return prefix+String(n).padStart(3,'0')
}
function record(ws,kind,name){
 const r={id:allocate(ws,PREFIX[kind]),kind,name,status:'draft',locked:false,locks:[],edits:{},aliases:[],facts:[],
  source:null,target:null,reference:{priority:null,asset:null}}
 ws.records.push(r)
 return r
}
export const find=(ws,id)=>ws.records.find(r=>r.id===id)
function follow(ws,r){
 const seen=new Set()
 while(r?.status==='merged'&&!seen.has(r.id)){seen.add(r.id);r=find(ws,r.into)}
 return r
}
const names=r=>[r.name,...r.aliases].map(fold)
const isLocked=(r,field)=>r.locked||r.locks.map(fold).includes(fold(field))
const sig=f=>[fold(f.field),f.value,f.passage,f.start].join('\u0000')

// Current field values: a manual edit wins, then the latest fact carrying state, then the latest cited fact.
export function values(r){
 const out=new Map()
 for(const f of [...r.facts].sort((a,b)=>a.start-b.start)){
  if(f.stale||fold(f.field)==='alias')continue
  const key=fold(f.field),prior=out.get(key)
  if(!prior||f.state||!prior.state)out.set(key,{field:f.field,value:f.value,provenance:f.provenance,state:!!f.state,passage:f.passage})
 }
 for(const [field,value] of Object.entries(r.edits))out.set(fold(field),{field,value,provenance:'user-defined',state:true,manual:true})
 return [...out.values()].map(v=>({...v,locked:isLocked(r,v.field)}))
}

// Reconcile a server draft with the committed workspace. Scope, focus and categories limit what a run may replace.
// Locked records and fields, manual facts and edits, statuses, references and out-of-scope evidence survive.
export function adopt(ws,draft){
 const out=clone(ws||empty())
 const o=draft.options||{}
 const scope=Array.isArray(o.scope)&&o.scope.length?new Set(o.scope):null
 const focus=Array.isArray(o.focus)&&o.focus.length?new Set(o.focus.map(fold)):null
 const categories=new Set(Array.isArray(o.categories)?o.categories:KINDS)
 const replaces=(r,f)=>categories.has(r.kind)&&(!scope||scope.has(f.passage))&&(!focus||names(r).some(n=>focus.has(n)))&&!f.manual
 const carried=new Set((draft.timeline||[]).map(t=>[t.entity,t.start,t.field,t.value].join('\u0000')))
 const incoming=new Map(),ids=new Map()
 for(const e of draft.entities||[]){
  if(!KINDS.includes(e?.kind)||typeof e.name!=='string'||!Array.isArray(e.facts)||!e.facts.length)continue
  const first=e.facts[0]
  let r=out.records.find(x=>x.kind===e.kind&&x.status!=='merged'&&names(x).includes(fold(e.name))&&
   (!KEYED.has(e.kind)||x.facts.some(f=>f.passage===first.passage&&fold(f.field)===fold(first.field)&&f.value===first.value)))
  r=follow(out,r)||record(out,e.kind,e.name)
  ids.set(e.id,r.id)
  if(!incoming.has(r.id))incoming.set(r.id,[])
  for(const f of e.facts)incoming.get(r.id).push({field:f.field,value:f.value,passage:f.passage,chapter:f.chapter,scene:f.scene,
   quote:f.quote,start:f.start,end:f.end,provenance:f.provenance,confidence:f.confidence,scope:f.scope,timeline:f.timeline,
   time:f.time,name:f.name,model:draft.profile?.model||null,run:draft.run||null,
   state:f.provenance==='explicit'&&carried.has([e.id,f.start,f.field,f.value].join('\u0000'))})
 }
 for(const r of out.records){
  if(r.locked||r.status==='merged')continue
  const before=r.facts.length
  const kept=r.facts.filter(f=>!replaces(r,f)||isLocked(r,f.field))
  const seen=new Set(kept.map(sig))
  for(const f of incoming.get(r.id)||[]){
   if(isLocked(r,f.field)||seen.has(sig(f)))continue
   seen.add(sig(f));kept.push(f)
  }
  kept.sort((a,b)=>a.start-b.start)
  r.facts=kept
  if(before&&!kept.length&&!Object.keys(r.edits).length){
   if(r.status==='approved')r.review=true
   else if(r.status==='draft')r.status='removed'
  }
 }
 for(const e of draft.entities||[]){
  const r=find(out,ids.get(e?.id))
  if(!r||r.locked)continue
  if(e.source&&ids.has(e.source))r.source=ids.get(e.source)
  if(e.target&&ids.has(e.target))r.target=ids.get(e.target)
 }
 const known=new Map(out.issues.map(i=>[[i.reason,i.passage,fold(i.name),fold(i.field)].join('\u0000'),i]))
 for(const c of draft.conflicts||[]){
  const key=[c.reason,c.passage,fold(c.name),fold(c.field)].join('\u0000')
  if(known.has(key)||typeof c.reason!=='string')continue
  const issue={id:allocate(out,'CONFLICT'),reason:c.reason,passage:c.passage,name:c.name,field:c.field,previous:c.previous??null,status:'open'}
  out.issues.push(issue);known.set(key,issue)
 }
 out.changed=out.changed.filter(id=>scope&&!scope.has(id))
 out.runs=[...out.runs.filter(x=>x!==draft.run),draft.run].slice(-50)
 out.fingerprint=draft.fingerprint??out.fingerprint
 return out
}

// Fact-level preview of a proposed workspace.
export function diff(before,after){
 const result={added:[],changed:[],removed:[],stale:[],records:{added:[],removed:[]}}
 const old=new Map((before?.records||[]).map(r=>[r.id,r]))
 for(const r of after.records){
  const prior=old.get(r.id)
  if(!prior&&active(r))result.records.added.push(r.id)
  if(prior&&active(prior)&&!active(r))result.records.removed.push(r.id)
  const was=new Map((prior?.facts||[]).map(f=>[sig(f),f])),now=new Map(r.facts.map(f=>[sig(f),f]))
  const gone=[...was].filter(([k])=>!now.has(k)).map(([,f])=>f)
  const label=f=>({record:r.id,name:r.name,kind:r.kind,field:f.field,value:f.value,passage:f.passage,start:f.start,end:f.end})
  for(const [k,f] of now){
   if(f.stale&&!was.get(k)?.stale)result.stale.push(label(f))
   if(was.has(k))continue
   const match=gone.findIndex(g=>g.passage===f.passage&&fold(g.field)===fold(f.field))
   if(match>=0)result.changed.push({...label(f),previous:gone.splice(match,1)[0].value})
   else result.added.push(label(f))
  }
  for(const f of gone)result.removed.push(label(f))
 }
 return result
}

// Commit with a revision check. History keeps an inverse patch rather than a full snapshot.
export function commit(ws,proposed,base,entry){
 const current=ws||empty()
 if(current.revision!==base)throw Error('Production records changed since this preview. Review the changes again.')
 const out=clone(proposed)
 out.revision=current.revision+1
 const touched=(a,b)=>{
  const was=new Map(a.map(x=>[x.id,x]))
  return {before:b.filter(x=>was.has(x.id)&&JSON.stringify(was.get(x.id))!==JSON.stringify(x)).map(x=>clone(was.get(x.id))),
   created:b.filter(x=>!was.has(x.id)).map(x=>x.id)}
 }
 const records=touched(current.records,out.records),issues=touched(current.issues,out.issues)
 out.history=[...current.history,{revision:out.revision,date:new Date().toISOString(),action:entry.action,summary:entry.summary,
  undoable:entry.undoable!==false,undo:{records,issues,changed:current.changed,runs:current.runs,fingerprint:current.fingerprint}}].slice(-HISTORY)
 return out
}
export function change(ws,base,entry,mutate){
 const proposed=clone(ws||empty())
 mutate(proposed)
 return commit(ws,proposed,base,entry)
}
export function undo(ws,base){
 if(ws.revision!==base)throw Error('Production records changed. Reload before undoing.')
 const last=ws.history.at(-1)
 if(!last?.undoable)throw Error('Nothing to undo.')
 const out=clone(ws),u=last.undo
 for(const [key,patch] of [['records',u.records],['issues',u.issues]]){
  const restore=new Map(patch.before.map(x=>[x.id,x]))
  out[key]=out[key].filter(x=>!patch.created.includes(x.id)).map(x=>restore.get(x.id)||x)
 }
 Object.assign(out,{changed:u.changed,runs:u.runs,fingerprint:u.fingerprint,revision:ws.revision+1,history:ws.history.slice(0,-1)})
 return out
}

// Mutations below operate on a clone inside change().
const need=(ws,id)=>find(ws,id)||(()=>{throw Error('Record '+id+' not found.')})()
export function setStatus(ws,ids,status){
 for(const id of ids){
  const r=need(ws,id)
  if(r.status==='merged')throw Error(r.id+' was merged into '+r.into+'. Undo the merge instead.')
  if(r.locked&&['removed','rejected'].includes(status))throw Error('Unlock '+r.id+' first.')
  r.status=status
 }
}
export function lock(ws,ids,on){for(const id of ids)need(ws,id).locked=on}
export function markReviewed(ws,ids){for(const id of ids)delete need(ws,id).review}
export function edit(ws,id,{name,fields={},locks,priority,asset}){
 const r=need(ws,id)
 if(name!=null&&name.trim()&&name.trim()!==r.name){
  if(r.locked)throw Error('Unlock '+r.id+' before renaming.')
  if(!r.aliases.includes(r.name))r.aliases.push(r.name)
  r.name=name.trim()
 }
 const current=new Map(values(r).map(v=>[fold(v.field),v]))
 for(const [field,raw] of Object.entries(fields)){
  const value=String(raw).trim(),prior=current.get(fold(field))
  if(value===(prior?.value??''))continue
  if(isLocked(r,field))throw Error('Unlock '+field+' on '+r.id+' first.')
  const key=Object.keys(r.edits).find(k=>fold(k)===fold(field))
  if(key)delete r.edits[key]
  if(value)r.edits[prior?.field||field]=value
 }
 if(locks)r.locks=[...new Set(locks)]
 if(priority!==undefined){
  if(priority&&!PRIORITIES.includes(priority))throw Error('Unknown priority')
  r.reference.priority=priority||null
 }
 if(asset!==undefined)r.reference.asset=asset||null
}
export function merge(ws,ids){
 const list=ids.map(id=>need(ws,id))
 if(list.length<2)throw Error('Select at least two records to merge.')
 if(new Set(list.map(r=>r.kind)).size>1||!VISUAL.has(list[0].kind))throw Error('Merge characters, locations, wardrobes or objects of one kind.')
 if(list.some(r=>r.locked||r.status==='merged'))throw Error('Unlock the records and undo earlier merges first.')
 const [target,...rest]=list
 for(const r of rest){
  const seen=new Set(target.facts.map(sig))
  target.facts.push(...r.facts.filter(f=>!seen.has(sig(f))))
  for(const n of [r.name,...r.aliases])if(!names(target).includes(fold(n)))target.aliases.push(n)
  for(const [k,v] of Object.entries(r.edits))if(!(k in target.edits))target.edits[k]=v
  target.reference.asset??=r.reference.asset
  Object.assign(r,{status:'merged',into:target.id})
  for(const x of ws.records){
   if(x.source===r.id)x.source=target.id
   if(x.target===r.id)x.target=target.id
  }
 }
 target.facts.sort((a,b)=>a.start-b.start)
 return target.id
}
export function split(ws,id,indexes,name){
 const r=need(ws,id)
 if(r.locked)throw Error('Unlock '+r.id+' first.')
 const pick=new Set(indexes)
 if(!pick.size||pick.size>=r.facts.length)throw Error('Select some, but not all, evidence to split.')
 const copy=record(ws,r.kind,name?.trim()||r.name+' (split)')
 copy.facts=r.facts.filter((f,i)=>pick.has(i))
 r.facts=r.facts.filter((f,i)=>!pick.has(i))
 copy.source=r.source
 return copy.id
}
export function resolve(ws,id,how){
 const issue=ws.issues.find(i=>i.id===id)
 if(!issue)throw Error('Issue '+id+' not found.')
 if(how==='change'){
  // Accept the later value as an explicit transition so it carries forward from this passage.
  for(const r of ws.records){
   if(r.locked||!names(r).includes(fold(issue.name)))continue
   for(const f of r.facts){
    if(f.passage===issue.passage&&fold(f.field)===fold(issue.field)&&f.provenance==='explicit')Object.assign(f,{scope:'change',state:true})
   }
  }
  issue.status='resolved';issue.resolution='Accepted as a change'
 }else if(how==='open'){issue.status='open';delete issue.resolution}
 else{issue.status=how==='dismiss'?'dismissed':'resolved';issue.resolution=how==='dismiss'?'Dismissed':'Kept earlier state'}
 issue.date=new Date().toISOString()
}
export function dropStale(ws){
 for(const r of ws.records)if(!r.locked)r.facts=r.facts.filter(f=>!f.stale)
}

// Move citations after a manuscript revision. Unchanged passages keep their IDs (3A), so a fact moves with its
// passage. A citation whose passage disappeared or whose quote no longer matches becomes stale, never rewritten.
export function rebase(ws,before,after,text){
 const old=new Map(before.passages.map(p=>[p.id,p])),now=new Map(after.passages.map(p=>[p.id,p]))
 let stale=0
 for(const r of ws.records)for(const f of r.facts){
  if(f.stale)continue
  const a=old.get(f.passage),b=now.get(f.passage)
  const start=a&&b?b.start+f.start-a.start:-1,end=start+f.end-f.start
  if(start<0||text.slice(start,end)!==f.quote){f.stale=true;r.review=true;stale++;continue}
  Object.assign(f,{start,end,chapter:b.chapter,scene:b.scene})
 }
 for(const i of ws.issues)if(i.status==='open'&&!now.has(i.passage))i.status='stale'
 const fresh=after.passages.filter(p=>!old.has(p.id)).map(p=>p.id)
 ws.changed=[...new Set([...ws.changed.filter(id=>now.has(id)),...fresh])]
 return {stale,changed:fresh.length}
}

// Illustration anchors are line based. Shift anchors outside the edited block and flag those inside it.
export function remapFrames(oldText,newText,frames){
 const a=oldText.replace(/\r\n?/g,'\n').split('\n'),b=newText.replace(/\r\n?/g,'\n').split('\n')
 let head=0,tail=0
 while(head<a.length&&head<b.length&&a[head]===b[head])head++
 while(tail<a.length-head&&tail<b.length-head&&a[a.length-1-tail]===b[b.length-1-tail])tail++
 const delta=b.length-a.length,limit=a.length-tail
 let flagged=0
 for(const f of frames){
  const [first,last]=f.source_lines
  if(last<=head)continue
  if(first>limit){
   f.source_lines=[first+delta,last+delta]
   if(f.insert_after)f.insert_after=[f.insert_after[0]+delta,f.insert_after[1]]
   continue
  }
  f.anchor_review=true
  f.source_lines=[Math.min(first,b.length),Math.min(Math.max(last+delta,first),b.length)]
  if(f.insert_after)f.insert_after=[f.source_lines[1],null]
  flagged++
 }
 return flagged
}

// Explicit facts that carry state, then manual values, through a selected offset in one timeline.
export function stateAt(ws,end,thread){
 const state=new Map()
 for(const r of ws.records.filter(active)){
  for(const f of r.facts){
   if(!f.state||f.stale||f.start>=end||f.timeline!==thread||!['persistent','change'].includes(f.scope)||fold(f.field)==='alias')continue
   const key=r.id+'\u0000'+fold(f.field),prior=state.get(key)
   if(!prior||prior.start<=f.start)state.set(key,{record:r.id,name:r.name,field:f.field,value:f.value,passage:f.passage,start:f.start,provenance:f.provenance})
  }
  for(const [field,value] of Object.entries(r.edits))state.set(r.id+'\u0000'+fold(field),{record:r.id,name:r.name,field,value,passage:null,provenance:'user-defined'})
 }
 return [...state.values()]
}
export const threads=ws=>[...new Set(ws.records.flatMap(r=>r.facts.map(f=>f.timeline)).filter(t=>typeof t==='string'))]
export function sequence(ws){
 return ws.records.filter(r=>active(r)&&['event','beat','anchor'].includes(r.kind)&&r.facts.some(f=>!f.stale))
  .map(r=>({record:r,fact:r.facts.find(f=>!f.stale)})).sort((a,b)=>a.fact.start-b.fact.start)
}

// Reference needs. Faces use @image1 and head and bare shoulders, builds knees-up. Expressions and gaze stay in text.
export function referencePlan(ws,assets=[]){
 const rank=Object.fromEntries(PRIORITIES.map((p,i)=>[p,i]))
 const linked=new Set(assets.map(a=>a.id))
 const needs=[],skipped=[],excluded=[]
 const faces=new Map()
 const list=ws.records.filter(r=>active(r)&&VISUAL.has(r.kind))
 const sortKind={character:0,wardrobe:1,location:2,object:3}
 for(const r of [...list].sort((a,b)=>sortKind[a.kind]-sortKind[b.kind])){
  const facts=r.facts.filter(f=>!f.stale)
  const passages=new Set(facts.map(f=>f.passage)).size,chapters=new Set(facts.map(f=>f.chapter)).size
  const auto=chapters>=3||passages>=6?'essential':passages>=3?'high':passages===2?'normal':'low'
  const chosen=r.reference?.priority,priority=chosen||auto
  if(priority==='excluded'){excluded.push(r.id);continue}
  if(!chosen&&passages<=1){skipped.push({record:r.id,name:r.name,reason:'One-off mention'});continue}
  const asset=linked.has(r.reference?.asset)?r.reference.asset:null
  const base={record:r.id,name:r.name,kind:r.kind,priority,mentions:passages,chapters,asset,depends:[]}
  if(r.kind==='character'){
   const face={...base,id:'REQ-'+r.id+'-FACE',purpose:'Facial master',framing:'Head and bare shoulders',slot:'@image1',role:'Identity'}
   faces.set(r.id,face.id)
   needs.push(face,{...base,asset:null,id:'REQ-'+r.id+'-BUILD',purpose:'Build',framing:'Knees-up',slot:null,role:'Proportions',depends:[face.id]})
  }else{
   const wearer=r.kind==='wardrobe'&&faces.get(r.source)
   needs.push({...base,id:'REQ-'+r.id,purpose:{wardrobe:'Wardrobe',location:'Location plate',object:'Recurring object'}[r.kind],
    framing:{wardrobe:'Knees-up',location:'Establishing view',object:'Isolated detail'}[r.kind],slot:null,
    role:{wardrobe:'Wardrobe',location:'Location',object:'Prop'}[r.kind],depends:wearer?[wearer,wearer.replace('-FACE','-BUILD')]:[]})
  }
 }
 needs.sort((a,b)=>rank[a.priority]-rank[b.priority])
 return {needs,skipped,excluded,expression:'Write each visible person’s expression and gaze from the manuscript into the scene text. Never bind them as references.'}
}

// Portable hand-off for Phase 4 frame planning. Never requests a render.
export function handoff(project){
 const ws=project.production,s=project.structure
 if(!ws||!s)throw Error('Commit production records and build the outline first.')
 const live=ws.records.filter(active)
 const fact=f=>({field:f.field,value:f.value,passage:f.passage,chapter:f.chapter,quote:f.quote,start:f.start,end:f.end,
  provenance:f.provenance,scope:f.scope,timeline:f.timeline,time:f.time,carriesState:!!f.state})
 const entry=r=>({id:r.id,kind:r.kind,name:r.name,status:r.status,locked:r.locked,aliases:r.aliases,source:r.source,target:r.target,
  values:values(r).map(({field,value,provenance})=>({field,value,provenance})),facts:r.facts.filter(f=>!f.stale).map(fact)})
 const of=kind=>live.filter(r=>r.kind===kind).map(entry)
 return {format:'vns-handoff/1',title:project.title,created:new Date().toISOString(),
  skill:{name:'visual-novel-illustrator',path:'.agents/skills/visual-novel-illustrator/SKILL.md'},
  manuscript:{sha256:s.sha256,chapters:s.chapters,scenes:s.scenes,
   passages:s.passages.map(({id,chapter,scene,start,end,first,last})=>({id,chapter,scene,start,end,first,last}))},
  production:{revision:ws.revision,fingerprint:ws.fingerprint,stalePassages:ws.changed},
  entities:live.filter(r=>VISUAL.has(r.kind)).map(entry),
  relationships:of('relationship'),
  continuity:{events:of('event'),timeline:live.flatMap(r=>r.facts.filter(f=>f.state&&!f.stale).map(f=>({record:r.id,...fact(f)})))
   .sort((a,b)=>a.start-b.start),issues:ws.issues.filter(i=>i.status==='open')},
  beats:of('beat'),anchors:of('anchor'),
  frames:project.frames.map(f=>({id:f.id,title:f.title,source_lines:f.source_lines,insert_after:f.insert_after??null,rendered:!!f.master})),
  references:referencePlan(ws,project.assets),renders:[]}
}
export function checkHandoff(h){
 const problems=[],ids=new Set(),passages=new Set(h.manuscript.passages.map(p=>p.id))
 const records=[...h.entities,...h.relationships,...h.continuity.events,...h.beats,...h.anchors]
 for(const x of [...records,...h.references.needs,...h.frames]){
  if(ids.has(x.id))problems.push('Duplicate ID '+x.id)
  ids.add(x.id)
 }
 const known=new Set(records.map(r=>r.id))
 for(const r of records){
  for(const link of [r.source,r.target])if(link&&!known.has(link))problems.push(r.id+' links to missing '+link)
  for(const f of r.facts)if(!passages.has(f.passage))problems.push(r.id+' cites missing passage '+f.passage)
 }
 const needs=new Set(h.references.needs.map(n=>n.id))
 for(const n of h.references.needs){
  if(!known.has(n.record))problems.push(n.id+' needs missing '+n.record)
  for(const d of n.depends)if(!needs.has(d))problems.push(n.id+' depends on missing '+d)
 }
 if(h.renders.length)problems.push('Hand-off must not request renders')
 return problems
}
