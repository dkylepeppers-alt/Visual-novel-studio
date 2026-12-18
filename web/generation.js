import {assertCurrent} from './references.js'
import * as R from './references.js'
import * as SC from './scenes.js'
const $=s=>document.querySelector(s)
const active=new Set()
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const label={analysis:'Analyze manuscript',prompts:'Draft prompt',references:'Generate reference',scenes:'Generate scene'}

export function generateButton(task,settings,frame){
 const profile=task==='scenes'&&frame?SC.renderProfile(settings,frame):settings?.defaults[task]
 if(!profile)return ''
 const endpoint=settings.profiles[profile.provider]?.base
 return `<div class=generate><button class=primary data-act=generate data-id="${task}">${label[task]}</button>
 <span>${esc(profile.provider)} · ${esc(profile.model||'default')} ${profile.provider.startsWith('custom')?esc(endpoint):''}</span></div>`
}

// Phase 6. Draft prompt and Rewrite send the brief, bindings and passage to the text profile.
// Generate scene sends the saved prompt, the inputs as resolved in slot order and the frame's render settings.
async function sceneRequest(project,frame,task,settings,bytesOf,extra,data){
 if(frame.status==='archived'||frame.sync_warning)throw Error('Check scene status and bindings before generating.')
 if(frame.anchor_review)throw Error('The manuscript changed around this scene. Check its passage and save the scene before generating.')
 data.target=frame.id
 if(task==='prompts'){
  data.mode=extra.mode==='rewrite'?'rewrite':'draft'
  if(data.mode==='rewrite')data.instruction=extra.instruction.trim()
  data.text=SC.promptSource(project,frame,data.mode,extra.instruction||'')
  return
 }
 const sent=SC.sendable(project,frame)
 const profile=SC.renderProfile(settings,frame)
 const problems=SC.limitProblems(settings,profile,sent)
 if(problems.length)throw Error(problems[0])
 data.text=frame.prompt.trim()
 if(!R.tagsMatch(data.text,sent.length))throw Error('Match @image tags to the bound reference slots.')
 data.prompt_version=SC.promptInfo(frame).version
 if(frame.render)data.render={...frame.render}
 data.references=[];data.inputs=[]
 for(const x of sent){
  data.references.push(await bytesOf(x.digest))
  data.inputs.push({slot:x.slot,role:x.role,source:x.source,id:x.id,version:x.version||null,digest:x.digest})
 }
}

export async function submit(api,project,frame,task,settings,bytesOf,extra={}){
 const data={id:crypto.randomUUID(),project:project.key,task,revision:settings.revision,target:''}
 if(task==='analysis')data.text=project.manuscript
 if(task==='prompts'||task==='scenes')await sceneRequest(project,frame,task,settings,bytesOf,extra,data)
 if(!data.text?.trim())throw Error('Enter text before generating.')
 const result=await api('jobs','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 return (await result.json()).id
}

// An estimate creates no task and no receipt. Only SpicyAPI returns one.
export async function estimate(api,project,frame,settings,bytesOf){
 const data={id:crypto.randomUUID(),project:project.key,task:'scenes',revision:settings.revision,target:''}
 await sceneRequest(project,frame,'scenes',settings,bytesOf,{},data)
 if(!data.text.trim())throw Error('Enter text before generating.')
 return (await api('jobs/estimate','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))).json()
}

// Draft prompt uses the text profile. Generate reference sends the image profile and the approved masters.
export async function submitReference(api,project,asset,depends,settings,assetBytes,preview,names){
 const current=assertCurrent(depends,project.assets,preview,names)
 const data={id:crypto.randomUUID(),project:project.key,task:'references',revision:settings.revision,target:asset.id,
  text:asset.prompt?.text?.trim()||'',framing:asset.preset||'free',references:[],basis:[]}
 if(!data.text)throw Error('Enter text before generating.')
 for(const slot of current){
  const dep=project.assets.find(a=>a.id===slot.asset)
  data.references.push(await assetBytes(dep))
  data.basis.push({asset:slot.asset,version:slot.version,selected:dep.selected,digest:slot.digest})
 }
 const result=await api('jobs','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 return (await result.json()).id
}

export async function submitDraft(api,project,asset,text,settings){
 if(!text.trim())throw Error('Enter text before generating.')
 const data={id:crypto.randomUUID(),project:project.key,task:'prompts',revision:settings.revision,target:asset.id,text}
 const result=await api('jobs','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 return (await result.json()).id
}

// Poll separately from the editor action queue so navigation and saves stay responsive.
export async function monitor(api,id,ready,toast){
 if(active.has(id))return
 active.add(id)
 try{
  for(;;){
   await new Promise(ok=>setTimeout(ok,1500))
   const job=await (await api('jobs/'+id)).json()
   if(job.state==='running')continue
   if(job.state==='complete')ready(job)
   else toast(job.error||'Interrupted. Check Queue.')
   break
  }
 }catch{toast('Connection lost. Check Queue before starting another job.')}
 finally{active.delete(id)}
}

export async function receipts(api,project,button){
 const box=$('#jobList')
 const jobs=await (await api('jobs?project='+encodeURIComponent(project.key))).json()
 if(!box.isConnected)return
 box.innerHTML=jobs.map(j=>`<article><small>${esc(j.state)} · ${esc(j.provider)} · ${esc(new Date(j.created*1000).toLocaleString())}</small>
 <b>${label[j.task]} · ${esc(j.target||'Story')}</b><p>${esc(j.model||'default')} · ${j.cost==null?'Cost not reported':'Reported cost $'+esc(j.cost)}</p>
 ${j.remote?'<p>Task '+esc(j.remote)+'</p>':''}${esc(j.error)}
 <div class=row>${j.task==='analysis'&&j.state==='running'?button('cancelAnalysis','Cancel analysis',j.id):j.state==='complete'?button('retrieve','Open result',j.id):j.remote&&!j.terminal&&j.state!=='running'?button('resume','Resume download',j.id):''}</div></article>`).join('')||'No requests in this project.'
}
