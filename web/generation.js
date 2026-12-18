import {assertCurrent} from './references.js'
import * as R from './references.js'
import * as SC from './scenes.js'
import {taskProfile,providerLabel} from './providers.js'
const $=s=>document.querySelector(s)
const active=new Set()
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const label={analysis:'Analyze manuscript',prompts:'Draft prompt',references:'Generate reference',scenes:'Generate scene'}

export function generateButton(task,settings,frame){
 const profile=task==='scenes'&&frame?SC.renderProfile(settings,frame):taskProfile(settings,task)
 if(!profile)return ''
 const endpoint=settings.profiles[profile.provider]?.base
 return `<div class=generate><button class=primary data-act=generate data-id="${task}">${label[task]}</button>
 <span>${esc(['analysis','prompts'].includes(task)?providerLabel(profile.provider):profile.provider)} · ${esc(profile.model||'default')} ${profile.provider.startsWith('custom')?esc(endpoint):''}</span></div>`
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
async function referenceRequest(project,asset,depends,settings,assetBytes,preview,names){
 const current=assertCurrent(depends,project.assets,preview,names)
 const data={id:crypto.randomUUID(),project:project.key,task:'references',revision:settings.revision,target:asset.id,
  text:asset.prompt?.text?.trim()||'',framing:asset.preset||'free',references:[],basis:[]}
 if(!data.text)throw Error('Enter text before generating.')
 for(const slot of current){
  const dep=project.assets.find(a=>a.id===slot.asset)
  data.references.push(await assetBytes(dep))
  data.basis.push({asset:slot.asset,role:slot.role,version:slot.version,selected:dep.selected,digest:slot.digest})
 }
 return data
}

export async function submitReference(api,project,asset,depends,settings,assetBytes,preview,names){
 const data=await referenceRequest(project,asset,depends,settings,assetBytes,preview,names)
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
 const query='?project='+encodeURIComponent(project.key)
 const [jobs,costs]=await Promise.all(['jobs','jobs/costs'].map(async path=>(await api(path+query)).json()))
 if(!box?.isConnected)return
 const money=value=>value==null?'Cost not reported':'$'+esc(value)
 const date=t=>esc(new Date(t*1000).toLocaleString())
 const summary=costs.models.length?`<details><summary>Project jobs · ${costs.reported==null?'Cost not reported':money(costs.reported)+' reported'}</summary>
 ${costs.estimate!=null?'<p>Estimated · '+money(costs.estimate)+'</p>':''}
 ${costs.models.map(m=>`<p>${esc(m.provider)} · ${esc(m.model||'default')} · ${money(m.reported)}
 ${m.estimate!=null?' · Estimated '+money(m.estimate):''}
 ${m.missing?' · Cost not reported for '+m.missing+' of '+m.count:''}</p>`).join('')}</details>`:''
 function actions(j){
  if(j.task==='analysis'&&j.state==='running')return button('cancelAnalysis','Cancel analysis',j.id)
  if(j.state==='failed'&&['references','scenes'].includes(j.task))return button('batchRetry','Review retry',j.id)
  if(j.state==='complete')return button('retrieve','Open result',j.id)
  if(!['scenes','references'].includes(j.task)||!['unknown','interrupted','recoverable'].includes(j.state))return ''
  const poll=j.remote&&!j.terminal&&['custom_image','spicy'].includes(j.provider)
  return (poll||j.local_result?button('resume',j.state==='recoverable'?'Recover result':'Check provider',j.id):'')+
   (j.state==='recoverable'?'':`<details><summary>Record provider check</summary>
    <p>Check your provider account first. An active task can still incur a charge.</p>
    ${button('charged','I checked: charged',j.id)}
    ${button('ended-uncharged','I checked: ended without charge',j.id)}</details>`)
 }
 const receipt=j=>`<article><small>${esc(j.state)} · ${esc(j.provider)} · ${date(j.created)}</small>
 <b>${label[j.task]} · ${esc(j.target||'Story')}</b><p>${esc(j.model||'default')} · ${money(j.cost)}${j.quote!=null?' · Estimated '+money(j.quote):''}</p>
 ${j.remote?'<p>Task '+esc(j.remote)+'</p>':''}
 ${j.submitted?'<small>Submitted '+date(j.submitted)+'</small>':''}
 ${j.finished?'<small> Finished '+date(j.finished)+'</small>':''}
 ${j.checked?'<p>Checked '+date(j.checked.time)+' · '+esc(j.checked.disposition)+'</p>':''}
 ${esc(j.error)}<div class=row>${actions(j)}</div></article>`
 const groups=new Map()
 for(const j of jobs){
  const key=j.batch||j.id
  if(!groups.has(key))groups.set(key,[])
  groups.get(key).push(j)
 }
 box.innerHTML=summary+([...groups.values()].map(rows=>{
  if(!rows[0].batch)return receipt(rows[0])
  rows.sort((a,b)=>a.position-b.position)
  const id=rows[0].batch,totals=costs.batches[id]||{}
  const count=state=>rows.filter(j=>j.state===state).length
  const pending=count('queued')+count('paused')
  return `<section class=batch><h3>Batch ${esc(id.slice(0,8))} · revision ${rows[0].snapshot}</h3>
  <p>${count('complete')} / ${rows.length} complete · ${pending} pending · ${count('running')} running</p>
  <progress value="${count('complete')}" max="${rows.length}"></progress>
  <p>${totals.reported==null?'Cost not reported':'Reported '+money(totals.reported)} · ${totals.estimate==null?'No estimate':'Estimated '+money(totals.estimate)}
  ${totals.missing&&totals.reported!=null?' · '+totals.missing+' costs missing':''}
  ${totals.unquoted&&totals.estimate!=null?' ('+totals.unquoted+' unquoted)':''}</p>
  <div class=row>${count('queued')?button('batchPause','Pause batch',id):''}
  ${count('paused')?button('batchResume','Resume',id):''}
  ${pending?button('batchCancel','Cancel pending',id):''}</div>
  ${rows.map(receipt).join('')}</section>`
 }).join('')||'No requests in this project.')
}

// Use the single-image builders for both the preview and the private queue snapshot.
export async function batchRequest(project,item,task,settings,bytesOf){
 if(!item||item.archived)throw Error('Target unavailable.')
 if(task==='references'){
  const data=await referenceRequest(project,item,item.depends||[],settings,a=>bytesOf(a.sha256),null,new Map())
  if(!R.tagsMatch(data.text,data.references.length))throw Error('Match @image tags to dependencies.')
  const problems=SC.limitProblems(settings,settings.defaults.references,data.references)
  if(problems.length)throw Error(problems[0])
  return data
 }
 const data={id:crypto.randomUUID(),project:project.key,task,revision:settings.revision}
 await sceneRequest(project,item,task,settings,bytesOf,{},data)
 if(!data.text)throw Error('Save a scene prompt first.')
 return data
}
