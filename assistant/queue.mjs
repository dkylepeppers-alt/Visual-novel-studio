// Build the same request as Queue. Only the host can resolve the validated digests.
import {readFileSync} from 'node:fs'
import {batchRequest} from '../web/generation.js'
import {listing} from '../web/references.js'
import {resolvePlan} from '../web/scenes.js'

const {project,settings,targets}=JSON.parse(readFileSync(0,'utf8'))
const rows=[]
const priority=new Map()
if(targets.some(t=>t.task==='references')&&project.production?.records?.length){
  listing(project).rows.forEach(({asset},i)=>{if(asset)priority.set(asset.id,i)})
}
const rank=t=>t.task==='scenes'?Infinity:priority.get(t.id)??Number.MAX_SAFE_INTEGER
for(const {id,task} of targets.sort((a,b)=>rank(a)-rank(b))){
  const item=(task==='scenes'?project.frames:project.assets).find(x=>x.id===id)
  try{
    if(task==='scenes'&&item.plan?.dependencies?.required?.length){
      const copy=structuredClone(item)
      const {missing}=resolvePlan(project,copy)
      if(missing.length)throw Error(missing[0].reason+' · '+missing[0].name)
      if(copy.inputs.some(x=>x.planned&&!item.inputs.some(y=>y.asset===x.asset&&y.slot===x.slot)))
        throw Error('Resolve plan before generating.')
    }
    const job=await batchRequest(project,item,task,settings,async digest=>({digest,data:''}))
    rows.push({id,task,job})
  }catch(e){rows.push({id,task,blocked:e.message})}
}
process.stdout.write(JSON.stringify(rows))
