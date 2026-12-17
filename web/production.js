// Phase 3C. Read-only helpers for committed production records.
// The local server owns every change (studio_production.py). The project keeps a copy for export and offline reading.
export const KINDS=['character','location','wardrobe','object','relationship','event','beat','anchor']
export const PREFIX={character:'CHAR',location:'LOC',wardrobe:'OUTFIT',object:'OBJ',relationship:'REL',event:'EVT',beat:'BEAT',anchor:'ANC'}
export const PRIORITIES=['essential','high','normal','low','excluded']
export const STATUSES=['draft','approved','rejected','removed','merged']
const ACTIVE=new Set(['draft','approved'])
const VISUAL=new Set(['character','location','wardrobe','object'])
const fold=x=>String(x??'').toLowerCase()

export const active=r=>ACTIVE.has(r.status)

// Imported projects are untrusted. Reject shapes that later code would trust. Mirrors validate() on the server.
const str=x=>typeof x==='string',maybe=x=>x==null||str(x)
function shape(r){
 return str(r?.id)&&/^[A-Z]+\d+$/.test(r.id)&&KINDS.includes(r.kind)&&STATUSES.includes(r.status)&&str(r.name)&&
  typeof r.locked==='boolean'&&maybe(r.source)&&maybe(r.target)&&maybe(r.into)&&
  [r.facts,r.aliases,r.locks].every(Array.isArray)&&[...r.aliases,...r.locks].every(str)&&
  r.edits&&typeof r.edits==='object'&&!Array.isArray(r.edits)&&Object.values(r.edits).every(str)&&
  r.reference&&typeof r.reference==='object'&&(r.reference.priority==null||PRIORITIES.includes(r.reference.priority))&&maybe(r.reference.asset)&&
  (r.merges===undefined||Array.isArray(r.merges))&&
  r.facts.every(f=>['field','value','passage','quote','provenance','scope','timeline'].every(k=>str(f?.[k]))&&
   Number.isInteger(f.start)&&Number.isInteger(f.end)&&f.start>=0&&f.end>=f.start)
}
export function validate(ws){
 const bad=()=>{throw Error('Invalid production records')}
 if(!ws||typeof ws!=='object'||ws.version!==1||!Number.isInteger(ws.revision)||ws.revision<0)bad()
 for(const key of ['records','issues','runs','changed','history'])if(!Array.isArray(ws[key]))bad()
 if(!ws.next||typeof ws.next!=='object')bad()
 const ids=new Set()
 for(const r of ws.records){
  if(!shape(r)||ids.has(r.id))bad()
  for(const m of r.merges||[])if(!shape(m?.record)||typeof m.asset!=='boolean'||
   !['facts','aliases','edits','links'].every(k=>Array.isArray(m[k])))bad()
  ids.add(r.id)
 }
 for(const i of ws.issues)if(typeof i?.id!=='string'||ids.has(i.id)||typeof i.reason!=='string')bad();else ids.add(i.id)
 return ws
}

export const find=(ws,id)=>ws.records.find(r=>r.id===id)
const isLocked=(r,field)=>r.locked||r.locks.map(fold).includes(fold(field))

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
  let review=false
  if(last>head){
   if(first>limit)f.source_lines=[first+delta,last+delta]
   else{
    review=true
    f.source_lines=[Math.min(first,b.length),Math.min(Math.max(last+delta,first),b.length)]
    if(f.insert_after)f.insert_after=[f.source_lines[1],null]
   }
  }
  // Reader places the illustration after insert_after, which can sit apart from the source lines.
  const at=f.insert_after?.[0]
  if(!review&&Number.isInteger(at)&&at>head){
   if(at>limit)f.insert_after=[at+delta,f.insert_after[1]]
   else{review=true;f.insert_after=[Math.min(Math.max(at+delta,head+1),b.length),null]}
  }
  if(review){f.anchor_review=true;flagged++}
 }
 return flagged
}

export const threads=ws=>[...new Set(ws.records.flatMap(r=>r.facts.map(f=>f.timeline)).filter(t=>typeof t==='string'))]
export function sequence(ws){
 return ws.records.filter(r=>active(r)&&['event','beat','anchor'].includes(r.kind)&&r.facts.some(f=>!f.stale))
  .map(r=>({record:r,fact:r.facts.find(f=>!f.stale)})).sort((a,b)=>a.fact.start-b.fact.start)
}

// A later disguise or injury is its own reference. Persistent appearance stays on the facial master.
const LOOK=/^(look|disguise|injury|scar|variant)$/i
const slug=s=>String(s??'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,40)
export function looksOf(r){
 const groups=new Map()
 for(const f of r.facts||[]){
  if(f.stale||(f.scope!=='temporary'&&f.scope!=='change')||!LOOK.test(f.field||''))continue
  const timeline=f.timeline||'main',name=String(f.value??'').trim()
  const id='REQ-'+r.id+'-LOOK-'+(slug(timeline+'-'+name)||'look')
  const g=groups.get(id)||{id,name,timeline,start:f.start??0,end:f.end??0}
  g.start=Math.min(g.start,f.start??0);g.end=Math.max(g.end,f.end??0)
  groups.set(id,g)
 }
 return [...groups.values()]
}

// Reference needs. Faces use @image1 and head and bare shoulders, builds knees-up. Expressions and gaze stay in text.
// Alternate looks follow that character's build. Priority sort is stable, so kind order survives inside a priority.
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
   for(const look of looksOf(r))needs.push({...base,asset:null,id:look.id,purpose:'Alternate look',framing:'Knees-up',slot:null,role:'Identity',
    look:look.name,timeline:look.timeline,range:[look.start,look.end],depends:[face.id,face.id.replace('-FACE','-BUILD')]})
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
