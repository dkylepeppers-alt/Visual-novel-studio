// Phase 4. Local storyboard planning. Opening, previewing and applying a plan make no provider, server or network calls.
// Inputs are the committed 3C records (project.production), the manuscript outline (project.structure),
// the applied frame list (project.frames) and the bundled illustrator rules resource (web/illustrator-rules.json).
// Proposed changes live in project.storyboard until applied. project.frames stays the one authoritative frame list.
import * as P from './production.js'

export const DENSITIES=['Sparse','Balanced','Detailed','Custom']
export const INPUT_LIMIT=10
// weight = narrative consequence, visual = visible change. densities lists where a type is eligible without a pin.
export const TYPES={
 turning:{label:'Turning point',weight:6,visual:1,in:['Sparse','Balanced','Detailed'],framing:'Medium two-shot, eye level'},
 reveal:{label:'Reveal',weight:5,visual:1,in:['Sparse','Balanced','Detailed'],framing:'Insert close-up on the revealed detail'},
 place:{label:'Change of place',weight:4,visual:2,in:['Sparse','Balanced','Detailed'],framing:'Establishing wide shot'},
 reaction:{label:'Reaction',weight:4,visual:1,in:['Balanced','Detailed'],framing:'Close reaction shot'},
 knowledge:{label:'Change of knowledge',weight:3,visual:1,in:['Balanced','Detailed'],framing:'Medium close-up'},
 action:{label:'Decisive action',weight:3,visual:1,in:['Balanced','Detailed'],framing:'Medium shot, eye level'},
 arrival:{label:'Arrival',weight:3,visual:1,in:['Balanced','Detailed'],framing:'Wide shot from the threshold'},
 outfit:{label:'Wardrobe change',weight:2,visual:2,in:['Balanced','Detailed'],framing:'Knees-up full figure'},
 transfer:{label:'Prop transfer',weight:2,visual:1,in:['Balanced','Detailed'],framing:'Medium shot on the hands and prop'},
 entrance:{label:'Entrance',weight:1,visual:1,in:['Detailed'],framing:'Medium wide shot'},
 insert:{label:'Prop insert',weight:1,visual:1,in:['Detailed'],framing:'Insert close-up'},
 blocking:{label:'Blocking change',weight:1,visual:1,in:['Detailed'],framing:'Medium wide shot'},
 intermediate:{label:'Intermediate action',weight:1,visual:1,in:['Detailed'],framing:'Medium shot'},
 dialogue:{label:'Unchanged dialogue',weight:0,visual:0,in:[],framing:'Held composition'}
}
// Ordered keyword rules. A field that names a type wins. Reaction is checked before reveal so recognition stays a reaction.
const CLASSIFY=[
 ['dialogue',/\b(dialogue|exchange|conversation|talks?|argu\w*|says?|said|asks?|repl\w*|chat\w*)\b/i],
 ['reaction',/\b(react\w*|recogni\w*|realiz\w*|realis\w*|shock\w*|gasp\w*|stares?|flinch\w*|tears?|smil\w*|laugh\w*|freez\w*|froze)\b/i],
 ['reveal',/\b(reveal\w*|discover\w*|opens?|opened|unseal\w*|uncover\w*|finds?|found|letter|signature|secret)\b/i],
 ['turning',/\b(turning|decid\w*|decision|confront\w*|attack\w*|fight\w*|escap\w*|kill\w*|kiss\w*|betray\w*|climax)\b/i],
 ['arrival',/\b(arriv\w*|enters?|entered|entrance|returns?|returned)\b/i],
 ['place',/\b(location|travel\w*|journey|move to|moves to)\b/i],
 ['outfit',/\b(wardrobe|outfit|dress\w*|changes? (?:into|clothes))\b/i],
 ['transfer',/\b(gives?|gave|hands?|handed|pass\w*|transfer\w*|owner)\b/i],
 ['knowledge',/\b(knows?|knew|learns?|learned|learnt|understand\w*)\b/i],
 ['insert',/\b(insert|prop|object|detail|close-?up)\b/i],
 ['blocking',/\b(block\w*|position\w*|sits?|sat|stands?|stood|cross\w*|moves?)\b/i]
]
export function classify(field,value){
 const f=String(field||'').toLowerCase()
 if(TYPES[f])return f
 for(const [type,rx] of CLASSIFY)if(rx.test(f))return type
 for(const [type,rx] of CLASSIFY)if(rx.test(String(value||'')))return type
 return 'action'
}

// Rules resource. Only the bundled web/ copy is loaded, never a project's own files.
export function checkRules(rules){
 const problems=[]
 if(!rules||typeof rules!=='object')return {ok:false,problems:['Rules resource missing'],provenance:null}
 if(rules.format!=='vns-rules/1')problems.push('Unknown rules format')
 if(!/^2\.\d+\.\d+$/.test(rules.version||''))problems.push('Incompatible skill version '+(rules.version||'none'))
 if(!/^[0-9a-f]{64}$/.test(rules.digest||''))problems.push('Missing rules digest')
 for(const key of rules.required?.sections||[])if(typeof rules.sections?.[key]!=='string'||!rules.sections[key].trim())problems.push('Missing section '+key)
 for(const key of rules.required?.templates||[])if(typeof rules.templates?.[key]?.text!=='string'||!rules.templates[key].text.includes('<'))problems.push('Missing template '+key)
 for(const key of ['beat_selection','binding_order','expressions'])if(!rules.required?.sections?.includes(key))problems.push('Missing section '+key)
 for(const key of ['illustration','multi_character','continuity','location','prop'])if(!rules.required?.templates?.includes(key))problems.push('Missing template '+key)
 return {ok:!problems.length,problems,provenance:problems.length?null:{name:rules.skill,version:rules.version,digest:rules.digest}}
}

// Source coordinates. Offsets are UTF-16 into the unmodified manuscript. Reader uses one-based lines and code-point columns.
export function lines(text){
 const starts=[0],ends=[]
 for(const m of text.matchAll(/\r\n|\r|\n/g)){ends.push(m.index);starts.push(m.index+m[0].length)}
 ends.push(text.length)
 return {starts,ends}
}
const prefixOf=(line,numbered)=>numbered?(line.match(/^\s*\d+\s*\|/)?.[0]||''):''
export function toReader(text,offset,numbered=false,map=lines(text)){
 let i=0,hi=map.starts.length-1
 while(i<hi){const mid=(i+hi+1)>>1;if(map.starts[mid]<=offset)i=mid;else hi=mid-1}
 const end=Math.min(Math.max(offset,map.starts[i]),map.ends[i])
 const line=text.slice(map.starts[i],map.ends[i]),prefix=Array.from(prefixOf(line,numbered)).length
 return [i+1,Math.max(0,Array.from(text.slice(map.starts[i],end)).length-prefix)]
}
// The UTF-16 offset where Reader places a frame. Mirrors reader() in studio.js.
export function fromReader(text,frame,numbered=false,map=lines(text)){
 const [line,col]=frame.insert_after||[frame.source_lines?.[1],null]
 const i=Math.min(Math.max((Number.isInteger(line)?line:1)-1,0),map.starts.length-1)
 const content=text.slice(map.starts[i],map.ends[i])
 if(col==null)return map.ends[i]
 const chars=Array.from(content),take=Math.min(chars.length,col+Array.from(prefixOf(content,numbered)).length)
 return map.starts[i]+chars.slice(0,take).join('').length
}
export function nonblank(text,map=lines(text)){
 let n=0
 return map.starts.map((s,i)=>text.slice(s,map.ends[i]).trim()?++n:null)
}
const lineOf=(map,offset)=>{let i=0;while(i+1<map.starts.length&&map.starts[i+1]<=offset)i++;return i+1}

// Sentence around a quote, kept inside its passage.
function sentenceEnd(text,from,limit){
 const rx=/[.!?…]+["'”’»)\]]*(?=\s|$)/g
 rx.lastIndex=from
 const m=rx.exec(text)
 return m&&m.index+m[0].length<=limit?m.index+m[0].length:limit
}
const occurrences=(text,quote,from=0,to=text.length)=>{
 const out=[]
 if(!quote)return out
 for(let i=text.indexOf(quote,from);i>=0&&i+quote.length<=to;i=text.indexOf(quote,i+1))out.push(i)
 return out
}

// A reviewed 3C snapshot for planning. An older project without records can still be planned by hand.
export function snapshot(project){
 const s=project.structure,ws=project.production
 const records=ws?ws.records.filter(P.active):[]
 const unresolved=ws?ws.issues.filter(i=>i.status==='open'&&/ambiguous/i.test(i.reason)):[]
 const stale=ws?ws.records.reduce((n,r)=>n+r.facts.filter(f=>f.stale).length,0):0
 return {sha256:s?.sha256||null,fingerprint:ws?.fingerprint||null,revision:ws?.revision||0,
  passages:s?.passages||[],chapters:s?.chapters||[],scenes:s?.scenes||[],records,issues:ws?ws.issues.filter(i=>['open','stale'].includes(i.status)):[],
  unresolved,stale,plan:ws?P.referencePlan(ws,project.assets):{needs:[],skipped:[],excluded:[]}}
}

export function scopePassages(structure,scope={}){
 const all=structure?.passages||[]
 if(scope.mode==='all')return all
 if(scope.mode==='range'){
  const a=all.findIndex(x=>x.id===scope.from),b=all.findIndex(x=>x.id===scope.to)
  return a<0||b<0?[]:all.slice(Math.min(a,b),Math.max(a,b)+1)
 }
 const chapters=new Set(scope.chapters||[])
 return all.filter(x=>chapters.has(x.chapter))
}

// Candidates come from beats, anchors and explicit changes in cast, place, wardrobe, ownership or knowledge.
export function candidates(project,snap,inScope,edits={}){
 const text=project.manuscript,out=[]
 const live=f=>!f.stale&&inScope.has(f.passage)
 const add=(id,type,r,f,source)=>out.push({id,type,record:r.id,beats:r.kind==='beat'||r.kind==='anchor'?[r.id]:[],source,
  passage:f.passage,chapter:f.chapter,scene:f.scene,quote:f.quote,start:f.start,end:f.end,timeline:f.timeline||'main',
  value:f.value,name:r.name,provenance:f.provenance})
 for(const r of snap.records){
  if(r.kind==='beat'||r.kind==='anchor'){
   const f=r.facts.find(live)
   if(f)add('C-'+r.id,classify(f.field,f.value),r,f,r.kind)
   continue
  }
  r.facts.forEach((f,i)=>{
   if(!live(f))return
   const field=String(f.field).toLowerCase(),change=f.scope==='change'
   if(r.kind==='location'&&change)add('C-'+r.id+'-'+i,'place',r,f,'location change')
   else if(r.kind==='wardrobe'&&change)add('C-'+r.id+'-'+i,'outfit',r,f,'wardrobe change')
   else if(r.kind==='object'&&field==='owner'&&change)add('C-'+r.id+'-'+i,'transfer',r,f,'ownership change')
   else if(r.kind==='character'&&/\b(enter|arriv|exit|leav)/.test(field))add('C-'+r.id+'-'+i,/exit|leav/.test(field)?'blocking':'entrance',r,f,'cast change')
   else if(r.kind==='event'&&/\b(know|learn|realiz|recogni|discover)/.test(field+' '+f.value))add('C-'+r.id+'-'+i,'knowledge',r,f,'knowledge change')
  })
 }
 for(const m of edits.added||[]){
  const p=snap.passages.find(x=>x.id===m.passage)
  if(!p||!inScope.has(p.id))continue
  const hits=occurrences(text,m.quote,p.start,p.end)
  if(hits.length!==1)continue
  out.push({id:m.id,type:TYPES[m.type]?m.type:'action',record:null,beats:[],source:'manual',passage:p.id,chapter:p.chapter,scene:p.scene,
   quote:m.quote,start:hits[0],end:hits[0]+m.quote.length,timeline:m.timeline||'main',value:m.value||m.quote,name:'Manual',provenance:'user-defined',manual:true})
 }
 // Identical anchors from different records are one candidate.
 const seen=new Map()
 return out.sort((a,b)=>a.start-b.start||a.id.localeCompare(b.id)).filter(c=>{
  const key=c.start+':'+c.end+':'+c.type
  if(seen.has(key)){seen.get(key).beats.push(...c.beats);return false}
  seen.set(key,c);return true
 })
}
const compatible=(a,b)=>(a==='reaction')===(b==='reaction')
const sameThread=(a,b)=>(a.timeline||'main')===(b.timeline||'main')
// Group candidates that depict the same visible instant. Cause and reaction stay separate.
export function group(project,list,edits={}){
 const text=project.manuscript,split=new Set(edits.split||[]),groups=[]
 for(const c of list){
  const last=groups.at(-1)
  const end=last&&sentenceEnd(text,last.items[0].start,Number.MAX_SAFE_INTEGER)
  if(last&&!split.has(last.id)&&!split.has(c.id)&&!c.manual&&!last.manual&&last.passage===c.passage&&c.start<end&&compatible(last.type,c.type)&&sameThread(last,c)){
   last.items.push(c)
   if(TYPES[c.type].weight>TYPES[last.type].weight)last.type=c.type
   last.beats=[...new Set([...last.beats,...c.beats])]
  }else groups.push({...c,items:[c],beats:[...c.beats]})
 }
 for(const [a,b] of edits.combine||[]){
  const i=groups.findIndex(g=>g.id===a||g.items.some(x=>x.id===a)),j=groups.findIndex(g=>g.id===b||g.items.some(x=>x.id===b))
  if(i<0||j<0||i===j)continue
  const [x,y]=[groups[Math.min(i,j)],groups[Math.max(i,j)]]
  if(!sameThread(x,y)){x.refused=y.id;x.refusedWhy='They show different timelines.';continue}
  if(!compatible(x.type,y.type)){x.refused=y.id;x.refusedWhy='Cause and reaction stay separate.';continue}
  x.items.push(...y.items);x.beats=[...new Set([...x.beats,...y.beats])]
  if(TYPES[y.type].weight>TYPES[x.type].weight)x.type=y.type
  x.combined=[...(x.combined||[]),y.id]
  groups.splice(groups.indexOf(y),1)
 }
 return groups
}

// Placement after (or before) the anchor sentence. A manual move overrides it.
function placement(project,g,edits){
 const text=project.manuscript,p=project.structure.passages.find(x=>x.id===g.passage)
 const manual=edits.moves?.[g.id]
 if(manual){
  const q=project.structure.passages.find(x=>x.id===manual.passage)
  if(q&&Number.isInteger(manual.start)&&manual.start>=q.start&&manual.start+manual.quote.length<=q.end&&text.slice(manual.start,manual.start+manual.quote.length)===manual.quote)
   return {passage:q.id,quote:manual.quote,start:manual.start,end:manual.start+manual.quote.length,position:manual.position==='before'?'before':'after',manual:true}
 }
 const first=g.items[0],lastItem=g.items.reduce((a,b)=>b.end>a.end?b:a)
 // A frame added by hand goes right after its exact quote.
 if(g.manual)return {passage:p.id,quote:text.slice(first.start,first.end),start:first.start,end:first.end,position:'after'}
 const end=sentenceEnd(text,Math.max(lastItem.end-1,first.start),p.end)
 return {passage:p.id,quote:text.slice(first.start,end),start:first.start,end,position:'after'}
}
export const anchorOffset=pl=>pl.position==='before'?pl.start:pl.end

// Continuity at the insertion point, in the frame's own timeline. Later facts never leak into earlier shots.
function stateAt(records,offset,thread){
 const state=new Map()
 for(const r of records)for(const f of r.facts){
  if(!f.state||f.stale||f.start>=offset||(f.timeline||'main')!==thread)continue
  const key=r.id+'·'+String(f.field).toLowerCase(),prior=state.get(key)
  if(!prior||prior.fact.start<=f.start)state.set(key,{record:r,fact:f})
 }
 // Committed manual edits win, as in production values() and the server's state_at().
 for(const r of records)for(const [field,value] of Object.entries(r.edits||{})){
  const key=r.id+'·'+String(field).toLowerCase(),prior=state.get(key)
  state.set(key,{record:r,fact:{field,value,provenance:'user-defined',state:true,manual:true,start:prior?prior.fact.start:-1,timeline:thread}})
 }
 return state
}
const wordRx=name=>new RegExp('(^|[^\\p{L}\\p{N}])'+name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'(?=$|[^\\p{L}\\p{N}])','iu')
function brief(project,snap,g,pl,previous){
 const text=project.manuscript,offset=anchorOffset(pl),p=snap.passages.find(x=>x.id===pl.passage)
 const upto=text.slice(p.start,Math.max(offset,pl.end)),records=snap.records,thread=g.timeline||'main'
 const state=stateAt(records,offset,thread),flags=[],assumptions=[]
 const chars=records.filter(r=>r.kind==='character')
 const weight=r=>r.facts.filter(f=>!f.stale).length
 const protagonist=[...chars].sort((a,b)=>weight(b)-weight(a)||a.id.localeCompare(b.id))[0]
 const cast=[]
 for(const r of chars){
  let at=-1,label=r.name
  for(const name of [r.name,...r.aliases]){
   const m=name&&upto.match(wordRx(name))
   if(m&&(at<0||m.index<at)){at=m.index;label=name}
  }
  if(at<0&&r.facts.some(f=>!f.stale&&f.passage===p.id&&f.start<offset))at=upto.length
  if(at>=0)cast.push({record:r,at,label})
 }
 cast.sort((a,b)=>a.at-b.at||a.record.id.localeCompare(b.record.id))
 // A visible protagonist holds the first position.
 const lead=cast.findIndex(c=>c.record===protagonist)
 if(lead>0)cast.unshift(...cast.splice(lead,1))
 const positions=cast.length===1?['center']:cast.length===2?['screen left','screen right']:cast.map((_,i)=>i===0?'screen left':i===cast.length-1?'screen right':'center '+i)
 const sceneStart=Math.min(...snap.passages.filter(x=>x.scene===p.scene).map(x=>x.start))
 const local=(r,rx)=>r.facts.filter(f=>!f.stale&&(f.timeline||'main')===thread&&f.scene===p.scene&&f.start<offset&&f.start>=(previous??sceneStart)&&rx.test(String(f.field))).at(-1)
 const people=cast.map(({record:r,label},i)=>{
  const hidden=local(r,/visib|face/i)
  const readable=!(hidden&&/away|mask|hidden|obscur|unseen|turned|covered/i.test(hidden.value))
  const expression=local(r,/expression|emotion|mood|face/i),gaze=local(r,/gaze|look|eyeline|eyes/i),posture=local(r,/posture|pose|gesture|hand/i)
  const outfit=records.filter(w=>w.kind==='wardrobe'&&w.source===r.id).map(w=>({w,f:[...state.values()].filter(s=>s.record===w).map(s=>s.fact).at(-1)}))
   .filter(x=>x.f).sort((a,b)=>a.f.start-b.f.start).at(-1)
  const row={id:r.id,name:label,position:positions[i],readable,wardrobe:outfit?outfit.w.name+' · '+outfit.f.value:'',wardrobeRecord:outfit?.w.id||null,
   expression:readable?expression?.value||'':'',gaze:readable?gaze?.value||'':'',posture:posture?.value||''}
  for(const f of [expression,gaze,posture])if(f&&f.provenance!=='explicit')assumptions.push(label+' '+f.field+' is '+f.provenance)
  if(readable&&!row.expression)flags.push('Write '+label+'’s expression from the passage')
  if(readable&&!row.gaze)flags.push('Write '+label+'’s gaze from the passage')
  if(!readable&&!row.posture)flags.push(label+'’s face is unreadable. Describe supported posture or gesture')
  return row
 })
 const place=records.filter(r=>r.kind==='location').map(r=>({r,f:r.facts.filter(f=>!f.stale&&f.scene===p.scene&&f.start<offset&&(f.timeline||'main')===thread).at(-1)}))
  .filter(x=>x.f).sort((a,b)=>a.f.start-b.f.start).at(-1)
 const light=place&&[...state.values()].filter(s=>s.record===place.r&&/light|time|weather/i.test(s.fact.field)).at(-1)
 const props=records.filter(r=>r.kind==='object'&&(r.facts.some(f=>!f.stale&&f.passage===p.id&&f.start<offset)||[r.name,...r.aliases].some(n=>n&&wordRx(n).test(upto))))
  .map(r=>{const owner=state.get(r.id+'·owner');return {id:r.id,name:r.name,owner:owner?.fact.value||''}})
 if(!place)flags.push('Location not established in this scene')
 for(const i of snap.issues)if(i.passage===p.id)flags.push('Continuity issue '+i.id+' · '+i.reason)
 for(const i of snap.unresolved)if(i.passage===p.id)flags.push('Unresolved identity '+i.id+' · '+i.name)
 if(g.items.some(x=>x.provenance&&!['explicit','user-defined'].includes(x.provenance)))assumptions.push('Beat is '+g.items.map(x=>x.provenance).join(', '))
 const type=TYPES[g.type]
 return {instant:g.items.map(x=>x.value).join('; '),focal:g.items[0].quote,framing:type.framing,
  camera:cast.length>1?'Eye level, axis across the cast':cast.length?'Eye level, facing '+cast[0].label:'Eye level',
  positions:people.map(x=>x.name+' '+x.position).join(', '),cast:people,location:place?{id:place.r.id,name:place.r.name}:null,
  lighting:light?light.fact.value:'',props,flags,assumptions}
}

function template(b,previousFrame){
 if(!b.cast.length)return b.props.length?'prop':'location'
 if(previousFrame)return 'continuity'
 return b.cast.length>1?'multi_character':'illustration'
}

// Ordered inputs. Faces first with a visible protagonist in @image1, then bodies or wardrobes in matching order,
// setting, props and the previous frame. Object-only shots lead with the principal asset.
export function dependencies(project,snap,b,tpl,previousFrame){
 const assets=new Map(project.assets.map(a=>[a.id,a]))
 const needs=new Map(),skipped=new Set(snap.plan.skipped.map(s=>s.record)),excluded=new Set(snap.plan.excluded)
 for(const n of snap.plan.needs)needs.set(n.id,n)
 const record=id=>snap.records.find(r=>r.id===id)
 const required=[],missing=[],conflicts=[],planned=[],bound=[]
 const want=(rec,role,needId,purpose,framing)=>{
  if(!rec||excluded.has(rec.id))return
  if(skipped.has(rec.id)){planned.push({record:rec.id,name:rec.name,role,status:'Describe in text · one-off'});return}
  const link=rec.reference?.asset
  required.push({record:rec.id,name:rec.name,role,need:needId,purpose,framing})
  if(!link){missing.push({record:rec.id,name:rec.name,role,need:needId,purpose,framing});return}
  const a=assets.get(link)
  if(!a){conflicts.push({record:rec.id,name:rec.name,role,asset:link,reason:'Linked asset no longer in the project'});return}
  if(!a.sha256&&!a.drive&&!a.src){conflicts.push({record:rec.id,name:rec.name,role,asset:link,reason:'Linked asset has no image'});return}
  bound.push({asset:a.id,key:a.sha256||a.drive||a.id,role,record:rec.id,name:rec.name})
 }
 if(tpl==='prop'){
  for(const o of b.props)want(record(o.id),'Prop','REQ-'+o.id,'Recurring object','Isolated detail')
  if(b.location)want(record(b.location.id),'Location','REQ-'+b.location.id,'Location plate','Establishing view')
 }else{
  for(const c of b.cast)want(record(c.id),'Identity','REQ-'+c.id+'-FACE','Facial master','Head and bare shoulders')
  for(const c of b.cast)if(c.wardrobeRecord)want(record(c.wardrobeRecord),'Wardrobe','REQ-'+c.wardrobeRecord,'Wardrobe','Knees-up')
  if(b.location)want(record(b.location.id),'Location','REQ-'+b.location.id,'Location plate','Establishing view')
  for(const o of b.props)want(record(o.id),'Prop','REQ-'+o.id,'Recurring object','Isolated detail')
 }
 if(previousFrame)planned.push({frame:previousFrame.id,role:'Previous frame',status:previousFrame.master?'Attach the selected take last for blocking and light':'No render yet · describe the carried state'})
 // One input per image digest. Roles stay explicit.
 const bindings=[]
 for(const x of bound){
  const same=bindings.find(y=>y.key===x.key)
  if(same){if(!same.role.split(' + ').includes(x.role))same.role+=' + '+x.role;same.names.push(x.name);continue}
  bindings.push({...x,names:[x.name]})
 }
 bindings.forEach((x,i)=>x.slot=i+1)
 const limit=bindings.length>INPUT_LIMIT?['More than '+INPUT_LIMIT+' inputs. Combine roles or describe secondary details in text.']:[]
 return {required,masters:bindings.filter(x=>x.role.startsWith('Identity')).map(x=>x.asset),missing,conflicts,planned,
  bindings:bindings.map(({slot,asset,role,record,names})=>({slot,asset,role,record,names})),limits:limit,
  ready:!missing.length&&!conflicts.length&&!limit.length}
}

// Work that planning must never discard.
export function protection(f){
 const reasons=[]
 if(f.pinned)reasons.push('pinned')
 if(f.status==='held')reasons.push('held')
 if(f.master)reasons.push('master')
 if(f.takes?.length)reasons.push('takes')
 if(f.decisions?.length||f.takes?.some(t=>t.approvedAt))reasons.push('approvals')
 if(f.prompt?.trim())reasons.push('prompt')
 if(f.notes?.trim())reasons.push('notes')
 // Inputs attached by a plan are not user work until they differ from its bindings.
 const planned=JSON.stringify((f.plan?.dependencies?.bindings||[]).map(b=>[b.asset,b.slot,b.role]))
 if(f.plan?JSON.stringify((f.inputs||[]).map(i=>[i.asset,i.slot,i.role]))!==planned:f.inputs?.length)reasons.push('references')
 if(f.revisions?.length||f.prompts?.length)reasons.push('history')
 // Phase 6. A brief edited in the scene editor is user work.
 if(f.brief||f.plan?.brief?.manual)reasons.push('brief')
 if(f.locked)reasons.push('locked')
 return reasons
}
export const placeholder=f=>!f.plan&&!protection(f).length

// Permanent IDs. Lettered inserts follow the preceding frame. A frame after the last one takes the next number.
const parseId=id=>String(id).match(/^(.*?)(\d+)([A-Z]*)$/)
const letters=x=>{let s='';x++;while(x>0){x--;s=String.fromCharCode(65+x%26)+s;x=Math.floor(x/26)}return s}
export function allocate(after,taken,isLast,first){
 if(after&&isLast){
  const m=parseId(after)
  if(m){
   let n=Number(m[2])+1,id
   do id=m[1]+String(n++).padStart(m[2].length,'0');while(taken.has(id))
   return id
  }
 }
 if(!after&&!first){
  let n=1,id
  do id='F'+String(n++).padStart(3,'0');while(taken.has(id))
  return id
 }
 // Before the first frame, insert after its zero-numbered stem, e.g. F000A.
 const m=after?parseId(after):(m=>m&&[m[0],m[1],'0'.repeat(m[2].length),''])(parseId(first))
 const stem=m?m[1]+m[2]+(m[3]?m[3].slice(0,-1):''):String(after)
 for(let i=m?.[3]?m[3].charCodeAt(m[3].length-1)-64:0;;i++){
  const id=stem+letters(i)
  if(!taken.has(id))return id
 }
}

const sameBrief=(a,b)=>JSON.stringify([a.brief,a.dependencies,a.template,a.beats])===JSON.stringify([b.brief,b.dependencies,b.template,b.beats])
const coverage=(snap,map,nb,pl,next,scene)=>{
 const list=snap.passages,i=list.findIndex(x=>x.id===pl.passage)
 const ids=[]
 for(let j=i;j<list.length;j++){
  if(j>i&&(list[j].scene!==scene||(next!=null&&list[j].start>=next)))break
  ids.push(list[j].id)
 }
 const first=list[i],last=list.find(x=>x.id===ids.at(-1))
 return {passages:ids,lines:[first.first,last.last],nonblank:[nb[first.first-1],nb[last.last-1]]}
}

function settingsOf(project,run={}){
 const base=project.storyboard?.settings||{density:'Balanced'}
 return {density:DENSITIES.includes(run.density)?run.density:base.density||'Balanced',
  target:Number.isInteger(run.target)?run.target:base.target??null,perChapter:run.perChapter||base.perChapter||{}}
}

// Preview a plan. Pure. Returns proposed changes in reading order and a summary.
export function preview(project,request,rules){
 const text=project.manuscript,s=project.structure
 if(!s?.passages?.length)throw Error('Build the manuscript outline first.')
 const edits=request.edits||{pins:[],excluded:[],combine:[],split:[],moves:{},added:[],briefs:{}}
 const settings=settingsOf(project,request.settings),density=settings.density
 const scope=scopePassages(s,request.scope),inScope=new Set(scope.map(x=>x.id))
 if(!scope.length)throw Error('Choose a chapter or passage range.')
 const ruleCheck=checkRules(rules),snap=snapshot(project)
 const map=lines(text),nb=nonblank(text,map)
 // Manual plans still work without the rules resource. Automatic selection needs it.
 const automatic=ruleCheck.ok
 const pinSet=new Set(edits.pins||[]),excludeSet=new Set(edits.excluded||[])
 // A pin or exclusion on any grouped moment applies to its group.
 const has=set=>({has:id=>{const g=all.find(x=>x.id===id);return set.has(id)||!!g?.items.some(i=>set.has(i.id))}})
 const pins=has(pinSet),excluded=has(excludeSet),unpinned=new Set(edits.unpins||[])
 const all=group(project,candidates(project,snap,inScope,edits),edits)
 const passageOf=offset=>{let best=s.passages[0];for(const x of s.passages)if(x.start<=offset)best=x;return best}
 // Existing frames in reading order with their source positions.
 const frames=project.frames.map((f,index)=>{
  const offset=f.plan?.placement&&text.slice(f.plan.placement.start,f.plan.placement.end)===f.plan.placement.quote?anchorOffset(f.plan.placement):fromReader(text,f,project.numbered,map)
  const passage=f.plan?.placement?.passage&&s.passages.some(x=>x.id===f.plan.placement.passage)?f.plan.placement.passage:passageOf(offset).id
  const unpin=f.pinned&&unpinned.has(f.plan?.candidate)
  return {frame:f,index,offset,passage,unpin,protected:protection(f).filter(r=>!(unpin&&r==='pinned')),inScope:inScope.has(passage)}
 })
 const scoped=frames.filter(x=>x.inScope)
 // Match candidates to frames by stable identity first, then by source position.
 const owner=new Map(),used=new Set()
 for(const g of all){
  const hit=scoped.find(x=>!used.has(x.frame.id)&&x.frame.plan&&(x.frame.plan.candidate===g.id||g.items.some(i=>i.id===x.frame.plan.candidate)||
   x.frame.plan.beats?.some(b=>g.beats.includes(b))))
  if(hit){owner.set(g.id,hit);used.add(hit.frame.id)}
 }
 for(const g of all){
  if(owner.has(g.id))continue
  const p=s.passages.find(x=>x.id===g.passage)
  const hit=scoped.find(x=>!used.has(x.frame.id)&&!x.frame.plan&&x.frame.source_lines?.[0]<=p.last&&x.frame.source_lines?.[1]>=p.first)
  if(hit){owner.set(g.id,hit);used.add(hit.frame.id)}
 }
 const score=g=>TYPES[g.type].weight*10+TYPES[g.type].visual*3+(scoped.some(x=>x.protected.length&&x.frame.plan?.scene===g.scene)?0:2)
 const eligible=g=>!excluded.has(g.id)&&(pins.has(g.id)||(automatic&&(density==='Custom'?TYPES[g.type].weight>0:TYPES[g.type].in.includes(density))))
 const isProtected=g=>owner.get(g.id)?.protected.length>0
 const selected=new Set(),reason=new Map()
 for(const g of all){
  if(excluded.has(g.id)){reason.set(g.id,'Excluded by you');continue}
  if(isProtected(g)){selected.add(g.id);reason.set(g.id,'Protected frame '+owner.get(g.id).frame.id+' · '+owner.get(g.id).protected.join(', '));continue}
  if(pins.has(g.id)){selected.add(g.id);reason.set(g.id,'Pinned by you');continue}
 }
 const protectedFrames=scoped.filter(x=>x.protected.length)
 let pool=all.filter(g=>!selected.has(g.id)&&eligible(g)).sort((a,b)=>score(b)-score(a)||a.start-b.start)
 const notes=[]
 if(density!=='Custom'){
  // Avoid near-duplicates: one frame per type in a passage. Sparse keeps one per type in a narrative scene.
  const taken=new Set([...selected].map(id=>{const g=all.find(x=>x.id===id);return density==='Sparse'?g.scene+g.type:g.passage+g.type}))
  for(const g of pool.sort((a,b)=>a.start-b.start)){
   const key=density==='Sparse'?g.scene+g.type:g.passage+g.type
   if(taken.has(key)){reason.set(g.id,'Near-duplicate of an earlier '+TYPES[g.type].label.toLowerCase());continue}
   taken.add(key);selected.add(g.id);reason.set(g.id,density+' · '+TYPES[g.type].label)
  }
 }else{
  const target=Number.isInteger(settings.target)&&settings.target>=0?settings.target:null
  if(target==null)throw Error('Enter a target frame count for Custom density.')
  const per=settings.perChapter||{},count=new Map()
  const reserved=[...selected].map(id=>all.find(x=>x.id===id))
  const owned=new Set(reserved.map(g=>owner.get(g.id)?.frame.id).filter(Boolean))
  const unmatched=protectedFrames.filter(x=>!owned.has(x.frame.id)),extra=unmatched.length
  for(const g of reserved)count.set(g.chapter,(count.get(g.chapter)||0)+1)
  // Protected frames without a candidate still fill their chapter's allocation.
  for(const x of unmatched){const ch=s.passages.find(y=>y.id===x.passage)?.chapter;if(ch)count.set(ch,(count.get(ch)||0)+1)}
  let total=reserved.length+extra
  for(const g of pool){
   const cap=Number.isInteger(per[g.chapter])?per[g.chapter]:null
   if(total>=target){reason.set(g.id,'Outside the target of '+target);continue}
   if(cap!=null&&(count.get(g.chapter)||0)>=cap){reason.set(g.id,'Chapter allocation of '+cap+' reached');continue}
   selected.add(g.id);total++;count.set(g.chapter,(count.get(g.chapter)||0)+1)
   reason.set(g.id,'Custom · '+TYPES[g.type].label+' · rank '+(total))
  }
  const achievable=reserved.length+extra+pool.length
  if(reserved.length+extra>target)notes.push((reserved.length+extra)+' protected or pinned frames exceed the target of '+target+'. Shortfall against the target · '+(reserved.length+extra-target)+' over. Protected work is never removed silently.')
  else if(achievable<target)notes.push('Target '+target+' is not achievable. '+achievable+' frames are possible from distinct visual moments in this scope. Studio does not invent filler.')
 }
 for(const g of all)if(!reason.has(g.id))reason.set(g.id,eligible(g)?'Not selected':TYPES[g.type].weight?'Not used at '+density+' density':'No visible change · composition held')
 // Selected groups in reading order. Compute placements, briefs and dependencies.
 const chosen=all.filter(g=>selected.has(g.id)).map(g=>({g,pl:placement(project,g,edits)})).sort((a,b)=>anchorOffset(a.pl)-anchorOffset(b.pl)||a.g.start-b.g.start)
 // A merged-away ID stays reserved through its alias, so old receipts never name a new frame.
 const taken=new Set([...project.frames.map(f=>f.id),...(project.storyboard?.retired||[]).map(r=>r.frame.id),
  ...Object.keys(project.storyboard?.aliases||{}),...project.frames.flatMap(f=>(f.merged||[]).map(m=>m.frame))])
 const changes=[]
 // Simulated manifest for ID allocation and previous-frame lookups.
 const ordered=frames.map(x=>({id:x.frame.id,offset:x.offset})).sort((a,b)=>a.offset-b.offset)
 chosen.forEach(({g,pl},k)=>{
  const at=anchorOffset(pl),hit=owner.get(g.id)
  const next=chosen[k+1]?s.passages.find(x=>x.id===chosen[k+1].pl.passage).start:null
  const before=chosen[k-1]&&chosen[k-1].g.scene===g.scene?chosen[k-1]:null
  const prevFrame=before?(owner.get(before.g.id)?.frame||{id:changes.at(-1).frame,plan:changes.at(-1).plan}):null
  const b=brief(project,snap,g,pl,before?anchorOffset(before.pl):null)
  Object.assign(b,edits.briefs?.[g.id]||{})
  const tpl=template(b,prevFrame&&b.location&&prevFrame.plan?.brief?.location?.id===b.location.id?prevFrame:null)
  const deps=dependencies(project,snap,b,tpl,tpl==='continuity'?prevFrame:null)
  let id=hit?.frame.id
  if(!id){
   const prior=ordered.filter(x=>x.offset<=at)
   id=allocate(prior.at(-1)?.id,taken,prior.length===ordered.length,ordered[0]?.id)
   taken.add(id)
   ordered.push({id,offset:at});ordered.sort((a,b)=>a.offset-b.offset)
  }
  const cov=coverage(snap,map,nb,pl,next,g.scene)
  const plan={candidate:g.id,beats:g.beats,scene:g.scene,chapter:g.chapter,timeline:g.timeline||'main',type:g.type,rationale:[...new Set([...reason.get(g.id).split(' · '),TYPES[g.type].label,g.source||'beat'])].join(' · '),
   coverage:cov,placement:pl,brief:b,template:tpl,dependencies:deps}
  let kind='add',briefOnly=false
  if(hit){
   const old=hit.frame.plan?.placement
   const same=old&&old.start===pl.start&&old.end===pl.end&&old.position===pl.position&&text.slice(old.start,old.end)===old.quote
   kind=!hit.frame.plan?(hit.protected.length?'keep':'replace'):same?'keep':hit.protected.length&&!pl.manual?'keep':'move'
   if(kind==='keep'&&same&&!hit.protected.length&&!sameBrief(hit.frame.plan,plan))kind='update'
   if(kind==='keep'&&pins.has(g.id)&&!hit.frame.pinned)kind='pin'
   if(kind==='keep'&&hit.unpin)kind='unpin'
   // An edited brief on protected work is saved on its own. Placement, prompt and media stay.
   if(kind==='keep'&&hit.frame.plan&&edits.briefs?.[g.id]&&!sameBrief(hit.frame.plan,plan)){
    kind='update';briefOnly=true
    Object.assign(plan,{placement:hit.frame.plan.placement,coverage:hit.frame.plan.coverage})
   }
  }
  changes.push({id:'X-'+g.id,kind,frame:id,candidate:g.id,group:g,plan,protected:hit?hit.protected:[],placeholder:hit&&!hit.frame.plan&&!hit.protected.length,
   title:hit?hit.frame.title:g.items[0].value.slice(0,48),reader:briefOnly?[...hit.frame.insert_after||[]]:toReader(text,at,project.numbered,map),offset:briefOnly?hit.offset:at,
   briefOnly,unpin:!!hit?.unpin,pinned:(pins.has(g.id)||!!hit?.frame.pinned)&&!hit?.unpin})
 })
 // Frames in scope with no selected candidate. Protected work stays. Other planned frames retire reversibly.
 const kept=new Set(changes.map(c=>c.frame))
 for(const x of scoped){
  if(kept.has(x.frame.id))continue
  const old=x.frame.plan?.placement
  let relocate=null
  if(old&&text.slice(old.start,old.end)!==old.quote){
   const hits=occurrences(text,old.quote)
   relocate={quote:old.quote,candidates:hits.map(o=>({start:o,passage:passageOf(o).id,reader:toReader(text,o+old.quote.length,project.numbered,map)}))}
  }
  const moved=edits.relocate?.[x.frame.id]
  if(moved&&x.frame.plan){
   const p=s.passages.find(y=>y.id===moved.passage)
   if(p&&text.slice(moved.start,moved.start+moved.quote.length)===moved.quote&&moved.start>=p.start&&moved.start+moved.quote.length<=p.end){
    const pl={passage:p.id,quote:moved.quote,start:moved.start,end:moved.start+moved.quote.length,position:'after',manual:true}
    const at=anchorOffset(pl)
    changes.push({id:'X-'+x.frame.id,kind:'move',frame:x.frame.id,candidate:x.frame.plan.candidate,protected:x.protected,title:x.frame.title,offset:at,
     reader:toReader(text,at,project.numbered,map),plan:{...x.frame.plan,placement:pl,coverage:coverage(snap,map,nb,pl,null,p.scene)},reason:'Relocated by you'})
    continue
   }
  }
  // Applied manual frames outlive the draft that supplied their candidates.
  const candidate=x.frame.plan?.candidate
  if(/^MAN[0-9]+$/.test(candidate)&&!all.some(g=>g.id===candidate)&&!relocate){
   const plan=x.frame.plan,fields=edits.briefs?.[candidate]
   const brief={...plan.brief,...fields}
   const briefOnly=!!fields&&!same(brief,plan.brief)
   const pinned=pins.has(candidate)||!!x.frame.pinned&&!x.unpin
   const kind=briefOnly?'update':x.unpin?'unpin':pinned&&!x.frame.pinned?'pin':x.protected.length?'keep':'retire'
   changes.push({id:'X-'+candidate,kind,frame:x.frame.id,candidate,protected:x.protected,title:x.frame.title,
    offset:x.offset,reader:x.frame.insert_after,plan:{...plan,brief},briefOnly,pinned,unpin:!!x.unpin,manualSaved:true})
   continue
  }
  const kind=x.protected.length?'keep':placeholder(x.frame)?'placeholder':'retire'
  changes.push({id:'X-'+x.frame.id,kind,frame:x.frame.id,candidate:null,protected:x.protected,placeholder:placeholder(x.frame),relocate,
   title:x.frame.title,offset:x.offset,reader:toReader(text,x.offset,project.numbered,map),
   plan:x.frame.plan||null,reason:x.protected.length?'Protected · '+x.protected.join(', ')+(x.frame.plan?.candidate&&!all.some(g=>g.id===x.frame.plan.candidate)?' · its beat is no longer in the production records':''):placeholder(x.frame)?'Untouched import placeholder':'No longer selected'})
 }
 changes.sort((a,b)=>a.offset-b.offset||(a.kind==='add')-(b.kind==='add'))
 // Downstream frames outside the scope whose continuity changed. Flag only.
 const downstream=[]
 for(const x of frames){
  if(x.inScope||!x.frame.plan?.brief)continue
  const g={...x.frame.plan,items:[{value:x.frame.plan.brief.instant,quote:x.frame.plan.placement?.quote||'',provenance:'explicit'}],timeline:'main',type:x.frame.plan.type||'action'}
  if(!x.frame.plan.placement||text.slice(x.frame.plan.placement.start,x.frame.plan.placement.end)!==x.frame.plan.placement.quote)continue
  const now=brief(project,snap,g,x.frame.plan.placement,null),was=x.frame.plan.brief
  const diff=[]
  if((now.location?.id||null)!==(was.location?.id||null))diff.push('location')
  for(const c of now.cast){const o=was.cast?.find(y=>y.id===c.id);if(!o)diff.push(c.name+' now visible');else if(o.wardrobe!==c.wardrobe)diff.push(c.name+' wardrobe')}
  if(diff.length)downstream.push({frame:x.frame.id,changes:diff})
 }
 const omitted=all.filter(g=>!selected.has(g.id)).map(g=>({id:g.id,type:g.type,passage:g.passage,quote:g.items[0].quote,value:g.items.map(i=>i.value).join('; '),reason:reason.get(g.id)}))
 const covered=new Set(changes.filter(c=>c.plan&&c.kind!=='retire'&&c.kind!=='placeholder').flatMap(c=>c.plan.coverage?.passages||[]))
 const unillustrated=scope.filter(x=>!covered.has(x.id)&&!scoped.some(y=>y.passage===x.id&&y.protected.length)).map(x=>x.id)
 const missing=new Map()
 for(const c of changes)for(const m of c.plan?.dependencies?.missing||[])missing.set(m.need,m)
 const proposed=changes.filter(c=>!['retire','placeholder'].includes(c.kind)).length
 return {format:'vns-plan/1',scope:request.scope,settings,edits,source:{sha256:snap.sha256,fingerprint:snap.fingerprint,production:snap.revision},
  base:{rev:project.rev,frames:project.frames.length},skill:ruleCheck.provenance,rulesProblems:ruleCheck.problems,automatic,
  changes,omitted,unillustrated,downstream,notes,refused:all.filter(g=>g.refused).map(g=>[g.id,g.refused,g.refusedWhy]),
  inputs:{unresolved:snap.unresolved.map(i=>i.id),staleEvidence:snap.stale,beats:snap.records.filter(r=>r.kind==='beat'&&r.facts.some(f=>!f.stale&&inScope.has(f.passage))).length},
  totals:{existing:scoped.length,proposed,additions:changes.filter(c=>c.kind==='add').length,moves:changes.filter(c=>c.kind==='move').length,
   preserved:changes.filter(c=>c.kind==='keep'&&c.protected.length).length,replaced:changes.filter(c=>c.kind==='replace').length,
   retired:changes.filter(c=>c.kind==='retire').length,placeholders:changes.filter(c=>c.kind==='placeholder').length,
   omissions:omitted.length,missing:missing.size}}
}
export const actionable=c=>['add','move','replace','update','pin','unpin','retire','placeholder'].includes(c.kind)

// Frames as they would be after applying the selected changes. Used by Apply and Preview in Reader.
export function simulate(project,plan,selected){
 const text=project.manuscript,map=lines(text)
 const pick=new Set(selected)
 const frames=project.frames.map(f=>structuredClone(f)),retire=[]
 const byId=new Map(frames.map(f=>[f.id,f]))
 const placed=[]
 for(const c of plan.changes){
  if(!pick.has(c.id)||!actionable(c))continue
  // Pinning is not a placement change.
  if(c.kind==='pin'){if(byId.get(c.frame))byId.get(c.frame).pinned=true;continue}
  if(c.kind==='unpin'){if(byId.get(c.frame))delete byId.get(c.frame).pinned;continue}
  if(c.kind==='retire'||c.kind==='placeholder'){retire.push(c.frame);continue}
  // Applying an unchanged plan again never duplicates a frame.
  if(c.kind==='add'&&frames.some(f=>f.plan?.candidate===c.candidate&&f.plan.placement?.start===c.plan.placement.start))continue
  const target=c.kind==='add'?{id:c.frame,title:c.title,inputs:c.plan.dependencies.bindings.map(b=>({asset:b.asset,slot:b.slot,role:b.role})),
   master:null,takes:[],prompt:'',notes:''}:byId.get(c.frame)
  if(!target)continue
  const bindings=c.plan.dependencies.bindings.map(b=>({asset:b.asset,slot:b.slot,role:b.role}))
  // Inputs still as the old plan attached them follow the new bindings. Edited references stay.
  if(c.kind!=='add'&&target.plan&&!protection(target).includes('references'))target.inputs=bindings
  if(c.briefOnly){
   if(c.unpin)delete target.pinned
   else if(c.pinned)target.pinned=true
   target.plan={...structuredClone(target.plan),brief:structuredClone(c.plan.brief),template:c.plan.template,dependencies:structuredClone(c.plan.dependencies),
    revision:plan.id||null,skill:plan.skill}
   continue
  }
  target.source_lines=[...c.plan.coverage.lines]
  target.insert_after=[...c.reader]
  const manualBrief=target.plan?.brief?.manual?target.plan.brief:null
  target.plan={...structuredClone(c.plan),revision:plan.id||null,skill:plan.skill}
  // A brief edited in the scene editor survives a replan.
  if(manualBrief)target.plan.brief=manualBrief
  if(c.pinned)target.pinned=true
  if(c.unpin)delete target.pinned
  if(c.kind==='replace'&&!target.inputs?.length)target.inputs=bindings
  delete target.anchor_review
  if(c.kind==='add'){frames.push(target);byId.set(target.id,target)}
  placed.push(target.id)
 }
 const live=frames.filter(f=>!retire.includes(f.id))
 // Moved and new frames take their reading position. Other frames keep manifest order. Ties keep manifest order.
 const fixed=live.filter(f=>!placed.includes(f.id)),moving=placed.map(id=>byId.get(id)).filter(f=>live.includes(f))
 const offset=f=>f.plan?.placement&&placed.includes(f.id)?anchorOffset(f.plan.placement):fromReader(text,f,project.numbered,map)
 for(const f of moving){
  const at=offset(f)
  let i=fixed.findIndex(x=>fromReader(text,x,project.numbered,map)>at)
  if(i<0)i=fixed.length
  fixed.splice(i,0,f)
 }
 return {frames:fixed,retired:retire.map(id=>byId.get(id))}
}

// Apply the selected changes as one save. Returns the new project copy. The caller checks the stored revision.
export function apply(project,plan,selected){
 if(plan.source.sha256!==(project.structure?.sha256||null))throw Error('The manuscript changed. Preview the plan again.')
 if(plan.base.rev!==project.rev)throw Error('This project changed since the preview. Preview the plan again.')
 const q=structuredClone(project)
 const sb=q.storyboard??={version:1,settings:{density:'Balanced'},revisions:[],retired:[],undo:[]}
 sb.revisions??=[];sb.retired??=[];sb.undo??=[]
 const id='PLAN'+String(sb.revisions.length+1).padStart(3,'0')
 const stamped={...plan,id}
 const {frames,retired}=simulate(q,stamped,selected)
 const date=new Date().toISOString()
 sb.undo.push({plan:id,prior:sb.current||null,before:structuredClone(q.frames),after:structuredClone(frames),
  retired:retired.map(f=>f.id),queue:[...q.queue]})
 sb.undo=sb.undo.slice(-10)
 for(const f of retired)sb.retired.push({frame:f,plan:id,retiredAt:date,queued:q.queue.includes(f.id)})
 q.queue=q.queue.filter(k=>!retired.some(f=>f.id===k))
 q.frames=frames
 sb.revisions.push({id,prior:sb.current||null,created:date,...structuredClone({scope:plan.scope,settings:plan.settings,edits:plan.edits}),source:plan.source,base:plan.base,
  skill:plan.skill,decisions:plan.changes.map(c=>({change:c.id,kind:c.kind,frame:c.frame,candidate:c.candidate,applied:selected.includes(c.id)})),
  omitted:plan.omitted.map(o=>({id:o.id,reason:o.reason}))})
 sb.current=id
 delete sb.draft
 const first=frames.find(f=>f.plan?.revision===id&&!f.plan.dependencies?.ready)
 return {project:q,plan:id,changed:selected.length,firstUnresolved:first?{frame:first.id,missing:first.plan.dependencies.missing[0]||first.plan.dependencies.conflicts[0]||{reason:first.plan.dependencies.limits[0]}}:null}
}

// Undo restores plan-owned fields and frame membership. Later edits to prompts, notes, references and takes stay.
const OWNED=['source_lines','insert_after','plan','pinned']
// Later work on a frame the plan added. A pin the plan set is not later work.
const laterWork=(f,a)=>protection(f).filter(r=>!(r==='pinned'&&a?.pinned)).length>0
const same=(a,b)=>JSON.stringify(a??null)===JSON.stringify(b??null)
export function undoPreview(project){
 const entry=project.storyboard?.undo?.at(-1)
 if(!entry)return null
 if(entry.kind==='structure')return structurePreview(project,entry)
 const now=new Map(project.frames.map(f=>[f.id,f])),before=new Map(entry.before.map(f=>[f.id,f]))
 const conflicts=[]
 for(const f of project.frames)if(!before.has(f.id)&&!entry.after.some(a=>a.id===f.id))conflicts.push({frame:f.id,field:'frame',change:'Added or restored since the plan. Undo keeps it'})
 for(const a of entry.after){
  const f=now.get(a.id)
  if(!f){conflicts.push({frame:a.id,field:'frame',change:'Removed since the plan was applied'});continue}
  for(const k of OWNED)if(!same(f[k],a[k]))conflicts.push({frame:a.id,field:k,change:'Changed since the plan was applied'})
  if(!before.has(a.id)&&laterWork(f,a))conflicts.push({frame:a.id,field:'work',change:'Edited after it was added. Undo retires it with its edits instead of deleting it'})
 }
 return {plan:entry.plan,conflicts}
}
export function undo(project){
 const q=structuredClone(project),sb=q.storyboard,entry=sb?.undo?.pop()
 if(!entry)throw Error('Nothing to undo.')
 if(entry.kind==='structure')return structureUndo(q,entry)
 const now=new Map(q.frames.map(f=>[f.id,f])),before=new Map(entry.before.map(f=>[f.id,f])),after=new Map(entry.after.map(f=>[f.id,f]))
 const restored=[]
 for(const b of entry.before){
  let f=now.get(b.id)
  if(!f){
   const i=sb.retired.findIndex(r=>r.frame.id===b.id&&r.plan===entry.plan)
   if(i<0)continue
   f=sb.retired.splice(i,1)[0].frame
   if(entry.queue.includes(f.id)&&!q.queue.includes(f.id))q.queue.push(f.id)
  }
  // Inputs the plan refreshed go back unless they were edited since.
  const a=after.get(b.id)
  if(a&&!same(f.inputs,b.inputs)&&same(f.inputs,a.inputs)){if(b.inputs===undefined)delete f.inputs;else f.inputs=structuredClone(b.inputs)}
  for(const k of OWNED){if(b[k]===undefined)delete f[k];else f[k]=structuredClone(b[k])}
  restored.push(f)
 }
 const date=new Date().toISOString(),map=lines(q.manuscript)
 for(const f of q.frames){
  if(before.has(f.id))continue
  if(after.has(f.id)){
   // Added by the plan. Keep later work by retiring it.
   if(laterWork(f,after.get(f.id)))sb.retired.push({frame:f,plan:entry.plan,retiredAt:date,undone:true})
   continue
  }
  // Restored or added after the plan. It stays at its reading position.
  const at=fromReader(q.manuscript,f,q.numbered,map)
  let j=restored.findIndex(x=>fromReader(q.manuscript,x,q.numbered,map)>at)
  if(j<0)j=restored.length
  restored.splice(j,0,f)
 }
 q.frames=restored
 sb.current=entry.prior
 const rev=sb.revisions.find(r=>r.id===entry.plan)
 if(rev)rev.undone=date
 return q
}
// Phase 6 structural edits (move anchor, split, merge) keep full snapshots of the frames they changed.
// Undo restores the original IDs, takes and links. Frames linked by a previous-frame input get their inputs back.
function structurePreview(project,entry){
 const now=new Map(project.frames.map(f=>[f.id,f])),linked=new Set(entry.linked||[]),conflicts=[]
 for(const a of entry.after){
  const f=now.get(a.id)
  if(!f){conflicts.push({frame:a.id,field:'frame',change:'Removed since the edit'});continue}
  if(linked.has(a.id)){if(!same(f.inputs,a.inputs))conflicts.push({frame:a.id,field:'inputs',change:'References changed since the edit. Undo restores the earlier ones'});continue}
  if(!same(f,a))conflicts.push({frame:a.id,field:'frame',change:'Edited since. Undo restores the earlier placement and keeps later takes, selections, approvals and edits'})
  if(!entry.before.some(b=>b.id===a.id)&&!same(f,a))conflicts.push({frame:a.id,field:'work',change:'Edited after it was created. Undo retires it with its edits instead of deleting it'})
 }
 return {plan:entry.plan,conflicts}
}
// Work done after a structural edit survives its undo. The edit's own fields come back from the snapshot.
// Later takes join the restored frame under fresh versions, and later selections, approvals and edits follow them.
const LATER=['title','prompt','prompt_source','prompts','notes','revisions','render','brief','locked','unlocked','continuity']
function carryLater(b,f,a){
 if(!a||same(f,a))return structuredClone(b)
 const r=structuredClone(b)
 for(const k of LATER)if(!same(f[k],a[k])){if(f[k]===undefined)delete r[k];else r[k]=structuredClone(f[k])}
 if(r.plan&&f.plan&&a.plan&&!same(f.plan.brief,a.plan.brief))r.plan.brief=structuredClone(f.plan.brief)
 if(!same(f.inputs,a.inputs))r.inputs=structuredClone(f.inputs)
 r.takes??=[]
 const sha=t=>t?.image?.sha256,known=new Set((a.takes||[]).map(sha)),version=new Map()
 for(const t of f.takes||[]){
  const mine=r.takes.find(x=>sha(x)&&sha(x)===sha(t))
  if(mine){version.set(t.version,mine.version);if(t.approvedAt&&!mine.approvedAt&&!(a.takes||[]).some(x=>x.version===t.version&&x.approvedAt))mine.approvedAt=t.approvedAt;continue}
  if(known.has(sha(t)))continue
  let n=1;while(r.takes.some(x=>x.version==='v'+n))n++
  r.takes.push({...structuredClone(t),version:'v'+n})
  version.set(t.version,'v'+n)
 }
 const old=new Set((a.decisions||[]).map(d=>JSON.stringify(d)))
 for(const d of f.decisions||[])if(!old.has(JSON.stringify(d)))(r.decisions??=[]).push({...structuredClone(d),...(version.has(d.version)?{version:version.get(d.version)}:{})})
 if((f.selected!==a.selected||sha({image:f.master})!==sha({image:a.master}))&&version.has(f.selected)){
  const t=r.takes.find(x=>x.version===version.get(f.selected))
  r.selected=t.version;r.master=t.image
 }
 for(const flag of f.review||[])if(!(a.review||[]).includes(flag)&&!(r.review||[]).includes(flag))(r.review??=[]).push(flag)
 return r
}
function structureUndo(q,entry){
 const sb=q.storyboard,linked=new Set(entry.linked||[]),before=new Map(entry.before.map(f=>[f.id,f]))
 const touched=new Set([...entry.before,...entry.after].map(f=>f.id))
 const now=new Map(q.frames.map(f=>[f.id,f])),date=new Date().toISOString()
 const out=[]
 for(const id of entry.order){
  const f=now.get(id),b=before.get(id)
  if(b&&linked.has(id)){if(f){f.inputs=structuredClone(b.inputs);out.push(f)}continue}
  if(b)out.push(f?carryLater(b,f,entry.after.find(x=>x.id===id)):structuredClone(b))
  else if(f)out.push(f)
 }
 // A retired frame linked to the merged frame gets its inputs back too.
 for(const r of sb.retired||[])if(linked.has(r.frame.id)&&before.has(r.frame.id))r.frame.inputs=structuredClone(before.get(r.frame.id).inputs)
 for(const f of q.frames){
  if(entry.order.includes(f.id))continue
  if(touched.has(f.id)){
   // Created by the edit. Keep later work by retiring it.
   const made=entry.after.find(a=>a.id===f.id)
   if(made&&!same(f,made))sb.retired.push({frame:f,plan:entry.plan,retiredAt:date,undone:true})
   continue
  }
  const map=lines(q.manuscript),at=fromReader(q.manuscript,f,q.numbered,map)
  let j=out.findIndex(x=>fromReader(q.manuscript,x,q.numbered,map)>at)
  if(j<0)j=out.length
  out.splice(j,0,f)
 }
 q.frames=out
 for(const id of entry.queue)if(before.has(id)&&!q.queue.includes(id))q.queue.push(id)
 if(entry.aliases)sb.aliases=structuredClone(entry.aliases)
 return q
}
// Restore a retired frame at its reading position.
export function restoreRetired(project,id){
 const q=structuredClone(project),sb=q.storyboard
 const i=sb?.retired?.findIndex(r=>r.frame.id===id)
 if(i==null||i<0)throw Error('No retired frame '+id)
 const f=sb.retired.splice(i,1)[0].frame,map=lines(q.manuscript),at=fromReader(q.manuscript,f,q.numbered,map)
 let j=q.frames.findIndex(x=>fromReader(q.manuscript,x,q.numbered,map)>at)
 if(j<0)j=q.frames.length
 q.frames.splice(j,0,f)
 return q
}

// Imported projects are untrusted. Reject storyboard shapes later code would trust.
export function validate(sb){
 if(sb==null)return
 const bad=()=>{throw Error('Invalid storyboard plan')}
 if(typeof sb!=='object'||sb.version!==1)bad()
 for(const k of ['revisions','retired','undo'])if(sb[k]!=null&&!Array.isArray(sb[k]))bad()
 for(const r of sb.retired||[])if(typeof r?.frame?.id!=='string'||!Array.isArray(r.frame.source_lines)||!Array.isArray(r.frame.takes||[])||!Array.isArray(r.frame.inputs||[]))bad()
 for(const u of sb.undo||[]){
  if(!Array.isArray(u?.before)||!Array.isArray(u.after)||!Array.isArray(u.retired)||!Array.isArray(u.queue))bad()
  if(u.kind==='structure'&&(!Array.isArray(u.order)||u.order.some(x=>typeof x!=='string')||[...u.before,...u.after].some(f=>typeof f?.id!=='string'||!Array.isArray(f.inputs)||!Array.isArray(f.takes||[]))))bad()
 }
 if(sb.aliases!=null&&(typeof sb.aliases!=='object'||Array.isArray(sb.aliases)||Object.values(sb.aliases).some(a=>typeof a?.frame!=='string')))bad()
 if(sb.settings!=null&&(typeof sb.settings!=='object'||(sb.settings.density!=null&&!DENSITIES.includes(sb.settings.density))))bad()
 if(sb.draft!=null&&(typeof sb.draft!=='object'||Array.isArray(sb.draft)))bad()
}

// Reader preview markers: the frames after applying, flagged when they come from the plan.
export function markers(plan,selected){
 const pick=new Set(selected)
 return new Map(plan.changes.filter(c=>pick.has(c.id)&&['add','move','replace'].includes(c.kind)).map(c=>[c.frame,c.kind]))
}

// The prose around a placement with the insertion marker. Returns plain text parts for escaping by the caller.
export function context(project,pl,chars=220){
 const text=project.manuscript,at=anchorOffset(pl)
 return {before:text.slice(Math.max(0,at-chars),at),after:text.slice(at,at+chars)}
}

// Placement options for manual moves: sentence ends inside the passage, and the previous and next passage ends.
export function positions(project,passageId){
 const text=project.manuscript,s=project.structure,i=s.passages.findIndex(x=>x.id===passageId)
 const out=[]
 for(const j of [i-1,i,i+1]){
  const p=s.passages[j]
  if(!p)continue
  let start=p.start
  while(start<p.end){
   while(start<p.end&&/\s/.test(text[start]))start++
   if(start>=p.end)break
   const end=sentenceEnd(text,start,p.end)
   out.push({passage:p.id,start,quote:text.slice(start,end),position:'after'})
   start=end
  }
 }
 return out
}
