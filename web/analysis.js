import {structure} from './manuscript.js'
import {providerLabel as brand} from './providers.js'

const kinds=['character','location','wardrobe','object','relationship','event','beat','anchor']
const $=id=>document.getElementById(id)
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const select=(id,title,list,value)=>`<label>${title}<select id="${id}">${list.map(x=>
 `<option ${x===value?'selected':''}>${x}</option>`).join('')}</select></label>`
const button=(action,label,id='')=>`<button data-act="engine" data-id="${action}/${esc(id)}">${label}</button>`
function providerLabel(settings){
 const profile=settings.defaults.assistant
 const endpoint=profile.provider==='custom_text'?' · '+settings.profiles.custom_text.base:''
 return brand(profile.provider)+' · '+(profile.model||'default')+endpoint
}

export function updateProvider(settings){
 if(!$('engineProvider'))return
 $('engineProvider').textContent=providerLabel(settings)
 $('engineReserve').textContent=settings.defaults.assistant.tokens
}

export function panel(project,settings){
 const draft=project.productionDraft
 if(!project.manuscript.trim()||(!settings&&!draft))return ''
 const profile=settings?.defaults.assistant
 const o=draft?.options||{}
 // Open when a saved draft still waits for review.
 const waiting=draft&&!project.production?.runs?.includes(draft.run)
 return `<details id=engine ${waiting?'open':''}><summary>Analysis status and proposals</summary>
 ${profile?`<p>Selected manuscript passages go to <span id=engineProvider>${esc(providerLabel(settings))}</span> in segments. Output reserve · <span id=engineReserve>${profile.tokens}</span> tokens.</p>
 <div id=engineOptions>
 ${select('depth','Detail',['Quick','Standard','Detailed'],o.mode==='Custom'?'Standard':o.mode||'Standard')}
 ${select('gaps','Missing details',['Strict','Assisted','Automatic','Manual'],o.gaps||'Assisted')}
 <fieldset><legend>Extract</legend>${kinds.map(k=>`<label><input type=checkbox name=category value="${k}" checked> ${k}</label>`).join('')}</fieldset>
 </div><div id=runStatus aria-live=polite></div>`:''}
 <div id=draftRecords></div></details>`
}

export async function source(project){
 const index=project.structure||await structure(project.manuscript)
 return {manuscript:project.manuscript,passages:index.passages.map(({id,chapter,scene,start,end})=>({id,chapter,scene,start,end}))}
}

export async function signature(project,digest){
 return digest(new Blob([JSON.stringify(await source(project))]))
}

// Resolve only explicit, persistent facts in the selected narrative thread.
export function stateAt(draft,end,thread){
 const state=new Map()
 for(const f of draft.timeline){
  if(typeof f?.field!=='string'||f.start>=end||f.timeline!==thread||!['persistent','change'].includes(f.scope)||f.field.toLowerCase()==='alias')continue
  state.set(f.entity+' · '+f.field.toLowerCase(),f)
 }
 return [...state.values()]
}

const scopeLabel=o=>o?.scope?.length?o.scope.length+' selected passage'+(o.scope.length===1?'':'s'):'Whole manuscript'

export async function refresh(project,settings,api,digest,review=()=>{}){
 const box=$('draftRecords'),status=$('runStatus')
 if(!box)return
 if(project.productionDraft){
  const current=await signature(project,digest)
  if(!box.isConnected)return
  if(current===project.productionDraft.fingerprint)review(box,project.productionDraft)
  else box.textContent='Saved draft belongs to an earlier manuscript or outline. Start a fresh analysis.'
 }
 if(!settings||!status)return
 async function poll(){
  if(!status.isConnected)return
  try{
   const job=await (await api('assistant/analysis-status?project='+encodeURIComponent(project.key))).json()
   if(!status.isConnected)return
   $('engineOptions').hidden=!!job&&!['complete','cancelled'].includes(job.state)
   if(!job){status.replaceChildren();return}
   const {id,state,done,total,error,cost}=job
   const active=['running','pausing','cancelling'].includes(state)
   if(!status.dataset.loaded&&(active||state==='failed'||state==='paused'||state==='interrupted'))$('engine').open=true
   status.dataset.loaded='true'
   $('engine').querySelector('summary').textContent='Analysis · '+state
   const retry=['interrupted','failed'].includes(state)
   const request=job.options?.instructions||''
   status.innerHTML=`<p><b>${job.options?.tool==='plan'?'Plan illustrations':'Analyze the story'}</b> · ${job.options?.thread===document.getElementById('chatThread')?.value?'This conversation':'Project run'}</p>
    ${request?'<p class=prose>'+esc(request)+'</p>':''}<p>${esc(state)} · ${esc(scopeLabel(job.options))} · ${done} / ${total} segments · ${cost==null?'Cost not reported':'Reported $'+esc(cost)}</p>
    ${job.tokens==null?'':`<small>${job.tokens.toLocaleString()} reported tokens</small>`}
    <progress aria-label="Analysis progress"  value="${done}" max="${total}"></progress>
    ${error?`<p>${esc(error)}</p>`:''}<div class=row>
    ${state==='running'?button('pause','Pause analysis',id):''}
    ${state==='paused'?button('resume','Resume analysis',id):''}
    ${retry?button('retry','Retry unfinished segment',id):''}
    ${(active&&state!=='cancelling')||state==='paused'||retry?button('cancel','Cancel analysis',id):''}
    ${state==='complete'&&project.productionDraft?.run!==id?button('save','Save production draft',id):''}</div>`
   if(active){
    box.replaceChildren()
    box.draft=null
    setTimeout(poll,1500)
   }
   if(state==='complete'&&job.id!==project.productionDraft?.run){
    const draft=await (await api('analysis/'+job.id+'/results')).json()
    const current=await signature(project,digest)
    if(!status.isConnected)return
    if(draft.fingerprint!==current){
     status.append(' Source has changed. Start a fresh analysis.')
     return
    }
    $('engine').open=true
    review(box,draft)
   }
  }catch(e){
   if(status.isConnected){$('engine').open=true;status.innerHTML=esc(e.message)+button('refresh','Refresh analysis')}
  }
 }
 await poll()
}

// Detail belongs to the request. Context, segment budget and format come from Settings.
export async function start(project,settings,api,overrides={}){
 const d=settings.defaults
 const options={mode:$('depth')?.value||'Standard',gaps:$('gaps')?.value||'Assisted',
   context:d.analysis_context,target:d.analysis_target,format:d.analysis_format,
   base_revision:project.production?.revision||0,thread:$('chatThread')?.value||'',
   categories:$('depth')?[...document.querySelectorAll('#engine input[name=category]:checked')].map(x=>x.value):kinds}
 Object.assign(options,overrides)
 if(!options.categories.length)throw Error('Choose at least one category.')
 const data={id:crypto.randomUUID(),project:project.key,revision:settings.revision,options,...await source(project)}
 await api('assistant/analyze','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 return data.id
}

export async function action(command,project,settings,api,save,digest,review){
 const [op,id]=command.split('/')
 if(op==='start')await start(project,settings,api)
 else if(op==='save'){
  const draft=await (await api('analysis/'+id+'/results')).json()
  if(draft.fingerprint!==await signature(project,digest))throw Error('The manuscript or outline changed. Start a fresh analysis.')
  const copy=structuredClone(project)
  copy.structure??=await structure(copy.manuscript)
  copy.productionDraft=draft
  await save(copy,[],true)
  project=copy
 }else if(op!=='refresh'){
  await api('analysis/'+id+'/'+op,'POST')
 }
 // Retire the previous poll loop without redrawing unsaved notes.
 $('runStatus').replaceWith($('runStatus').cloneNode(false))
 await refresh(project,settings,api,digest,review)
}
