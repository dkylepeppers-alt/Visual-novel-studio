// Only server-selected frames and exact local sentence positions are actionable.
import * as S from '../web/storyboard.js'
import * as SC from '../web/scenes.js'
import * as R from '../web/references.js'
import {readFileSync} from 'node:fs'

const fields=new Set(['move','split','merge','insert','remove','repair'])
export const structural=field=>fields.has(field)
const find=(p,id)=>p.frames.find(f=>f.id===id)
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const end=o=>o.start+o.quote.length

function options(p,f){
  if(!p.structure?.passages?.length)return []
  const map=S.lines(p.manuscript)
  const lo=f.sourceStart??map.starts[f.source_lines[0]-1]
  const hi=f.sourceEnd??map.ends[f.source_lines[1]-1]
  const split=new Set(SC.splitOptions(p,f).map(o=>o.start))
  const moves=SC.moveOptions(p,f)
  return [...new Map([...moves,...SC.splitOptions(p,f)].filter(o=>o.start>=lo&&end(o)<=hi)
    .map(o=>[o.start,{...o,split:split.has(o.start),move:moves.some(m=>m.start===o.start&&!m.current)}])).values()]
}

export function choices(p,ids,density){
  const selected=new Set(ids),result=[]
  let plan
  if(p.structure?.passages?.length){
    const rules=JSON.parse(readFileSync(new URL('../web/illustrator-rules.json',import.meta.url)))
    plan=S.preview(p,{scope:{mode:'all'},settings:{density}},rules)
  }
  for(const [i,f] of p.frames.entries()){
    if(!selected.has(f.id))continue
    const next=p.frames[i+1]?.id
    const hints=plan?.changes.filter(c=>c.frame===f.id).map(c=>c.kind)||[]
    result.push({id:f.id,next:selected.has(next)?next:null,density,hints,
      positions:options(p,f).map(({start,quote,move,split})=>({start,quote:quote.slice(0,90),move,split}))})
  }
  return result
}

function repair(p,f,refs){
  const before=structuredClone(f.inputs)
  if(f.plan?.dependencies){
    const {missing}=SC.resolvePlan(p,f)
    if(missing.length)throw Error(missing[0].reason)
  }
  for(const [i,input] of f.inputs.entries()){
    if(!input.asset)continue
    const a=p.assets.find(x=>x.id===input.asset)
    if(!same(input,before[i])||input.digest!==R.masterDigest(a)){
      if(!refs.includes(input.asset)||!R.approved(a)||a.archived)throw Error('Select the approved reference for repair.')
      if(input.digest!==R.masterDigest(a))SC.acceptMaster(p,f,i)
    }
  }
  if(before.some(x=>x.asset&&!f.inputs.some(y=>y.asset===x.asset)))throw Error('Repair would remove a binding.')
  SC.sendable(p,f)
  if(same(before,f.inputs))throw Error('No binding changes needed.')
  return p
}

function change(p,e,ids,refs,now){
  const {id,field,after}=e
  const f=find(p,id),i=p.frames.indexOf(f)
  if(!f||!ids.includes(id)||SC.structuralBlock(f).length)throw Error('Protected or unavailable frame.')
  if(field==='repair')return repair(p,f,refs)
  if(p.queue.includes(id))throw Error('Remove from the CLI queue first.')
  if(field==='remove'||field==='merge'){
    const other=field==='remove'?f:p.frames[i+1]
    if(!other||!ids.includes(other.id)||(field==='merge'&&other.id!==after))throw Error('Select the adjacent frame.')
    if(S.protection(other).length||other.archived||['held','archived'].includes(other.status)||p.queue.includes(other.id))
      throw Error('Cannot retire protected work.')
    if([...p.frames,...(p.storyboard?.retired||[]).map(r=>r.frame)].some(g=>g.inputs.some(x=>x.previous?.frame===other.id)))
      throw Error('Another frame depends on this one.')
    if(field==='merge')return SC.applyMerge(p,id,now)
    if(p.frames.length<2)throw Error('Keep at least one active frame.')
    const plan={base:{rev:p.rev},source:{sha256:p.structure?.sha256||null},scope:{frames:[id]},
      settings:{density:'Custom'},changes:[{id,frame:id,kind:'retire'}],omitted:[]}
    const q=S.apply(p,plan,[id]).project
    if(p.storyboard?.draft)q.storyboard.draft=p.storyboard.draft
    return q
  }
  const option=options(p,f).find(o=>String(o.start)===after)
  if(!option||field!=='insert'&&!option[field])throw Error('Choose an exact available sentence in the selected excerpt.')
  if(field==='move')return SC.applyMove(p,id,option,now)
  if(field==='split')return SC.applySplit(p,id,option,now).project
  const taken=new Set([...p.frames.map(g=>g.id),...(p.storyboard?.retired||[]).map(r=>r.frame.id),
    ...Object.keys(p.storyboard?.aliases||{}),...p.frames.flatMap(g=>(g.merged||[]).map(m=>m.frame))])
  const at=end(option),anchor=S.toReader(p.manuscript,at,p.numbered)
  const added={id:S.allocate(id,taken,false),title:option.quote.slice(0,80),insert_after:anchor,
    sourceStart:option.start,sourceEnd:at,source_lines:[S.toReader(p.manuscript,option.start,p.numbered)[0],anchor[0]],
    inputs:[],takes:[],master:null,prompt:'',notes:''}
  SC.remember(p,'Insert '+added.id,[],[structuredClone(added)])
  const pos=p.frames.findIndex(g=>S.fromReader(p.manuscript,g,p.numbered)>at)
  p.frames.splice(pos<0?p.frames.length:pos,0,added)
  return p
}

export function preview(p,edits,ids,refs,now){
  const used=new Set()
  for(const e of edits.filter(x=>structural(x.field)&&!x.blocked)){
    const touched=e.field==='merge'?[e.id,e.after]:[e.id]
    try{
      if(touched.some(id=>used.has(id)||edits.some(x=>x!==e&&!structural(x.field)&&x.id===id&&x.field!=='referencePrompt'))&&e.field!=='repair')
        throw Error('Separate overlapping edits into another request.')
      const f=find(p,e.id)
      const q=change(structuredClone(p),e,ids,refs,now)
      const g=find(q,e.id)
      const summary=x=>x?{lines:x.source_lines,anchor:x.insert_after,inputs:x.inputs}:null
      e.before=JSON.stringify(summary(f))
      e.comparison=JSON.stringify({frame:summary(g),added:q.frames.filter(x=>!find(p,x.id)).map(x=>x.id),
        retired:p.frames.filter(x=>!find(q,x.id)).map(x=>x.id)})
      e.touched=touched
      for(const id of touched)used.add(id)
    }catch(error){e.blocked=error.message}
  }
  return edits
}

export function apply(p,edits,ids,refs,now){
  for(const e of edits.filter(x=>structural(x.field))){
    const check=preview(p,[{...e}],ids,refs,now)[0]
    if(check.blocked||check.before!==e.before||check.comparison!==e.comparison)throw Error('Storyboard preview changed.')
    p=change(p,e,ids,refs,now)
  }
  return p
}
