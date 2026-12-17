import {normalizeLines} from './manuscript.js'
import {assertCurrent} from './references.js'
const $=s=>document.querySelector(s)
const active=new Set()
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const label={analysis:'Analyze manuscript',prompts:'Draft prompt',references:'Generate reference',scenes:'Generate scene'}

export function generateButton(task,settings){
 const profile=settings?.defaults[task]
 if(!profile)return ''
 const endpoint=settings.profiles[profile.provider]?.base
 return `<div class=generate><button class=primary data-act=generate data-id="${task}">${label[task]}</button>
 <span>${esc(profile.provider)} · ${esc(profile.model||'default')} ${profile.provider.startsWith('custom')?esc(endpoint):''}</span></div>`
}

export async function submit(api,project,frame,task,settings,assetBytes){
 const data={id:crypto.randomUUID(),project:project.key,task,revision:settings.revision,target:''}
 if(task==='analysis')data.text=project.manuscript
 if(task==='references'){
  const field=document.querySelector('[data-refprompt]')
  data.target=$('#refname')?.value.trim()||field?.dataset.refprompt||'Generated reference'
  data.text=field?.value.trim()||''
  data.framing=document.querySelector('[data-preset]')?.value||'free'
 }
 if(task==='prompts'||task==='scenes'){
  if(frame.status==='archived'||frame.sync_warning)throw Error('Check scene status and bindings before generating.')
  if(frame.anchor_review)throw Error('The manuscript changed around this scene. Check its passage and save the scene before generating.')
  data.target=frame.id
  const bindings=frame.inputs.map((i,j)=>{
   const asset=project.assets.find(a=>a.id===i.asset)
   if(i.slot!==j+1||!asset)throw Error('Check reference order before generating.')
   if(/expression|gaze|eyeline/i.test(i.role||''))throw Error('Describe expression and gaze in the prompt, not as a reference. Remove that binding before generating.')
   return asset
  })
  if(task==='prompts'){
   const [a,b]=frame.source_lines
   const passage=normalizeLines(project.manuscript).split('\n').slice(a-1,b).join('\n')
   data.text=JSON.stringify({passage,title:$('#title').value,notes:$('#notes').value,
    references:bindings.map((asset,j)=>`@image${j+1} ${asset.label||asset.id} · ${frame.inputs[j].role}`)})
  }else{
   data.text=$('#prompt').value.trim()
   data.references=[]
   for(const asset of bindings)data.references.push(await assetBytes(asset))
  }
 }
 if(!data.text.trim())throw Error('Enter text before generating.')
 const result=await api('jobs','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 return (await result.json()).id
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
 <div class=row>${j.state==='complete'?button('retrieve','Open result',j.id):j.remote&&j.state!=='running'?button('resume','Resume download',j.id):''}</div></article>`).join('')||'No requests in this project.'
}
