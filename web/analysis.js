import {structure} from './manuscript.js'

const kinds=['character','location','wardrobe','object','relationship','event','beat','anchor']
const $=id=>document.getElementById(id)
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const select=(id,title,list,value)=>`<label>${title}<select id="${id}">${list.map(x=>
 `<option ${x===value?'selected':''}>${x}</option>`).join('')}</select></label>`
const button=(action,label,id='')=>`<button data-act="engine" data-id="${action}/${esc(id)}">${label}</button>`
const number=(id,label,min,max,value)=>`<label>${label}<input type=number id="${id}" min="${min}" max="${max}" value="${esc(value)}"></label>`

function providerLabel(settings){
 const profile=settings.defaults.analysis
 const endpoint=profile.provider==='custom_text'?' · '+settings.profiles.custom_text.base:''
 return profile.provider+' · '+(profile.model||'default')+endpoint
}

export function updateProvider(settings){
 if(!$('engineProvider'))return
 $('engineProvider').textContent=providerLabel(settings)
 $('engineReserve').textContent=settings.defaults.analysis.tokens
}

export function panel(project,settings){
 const draft=project.productionDraft
 if(!project.manuscript.trim()||(!settings&&!draft))return ''
 const profile=settings?.defaults.analysis
 const o=draft?.options||{}
 return `<details id=engine><summary>Structured analysis</summary>
 ${profile?`<p>Send the manuscript in segments to <span id=engineProvider>${esc(providerLabel(settings))}</span>. One run can make multiple requests, including repairs.</p>
 <div id=engineOptions hidden>
 ${select('depth','Detail',['Quick','Standard','Detailed','Custom'],o.mode||'Standard')}
 ${select('gaps','Missing details',['Strict','Assisted','Automatic','Manual'],o.gaps||'Assisted')}
 <details><summary>Analysis settings</summary>
 <label>Instructions for Custom mode<textarea id=directives maxlength=2000>${esc(o.instructions)}</textarea></label>
 <fieldset><legend>Extract</legend>${kinds.map(k=>`<label><input type=checkbox name=category value="${k}" ${!Array.isArray(o.categories)||o.categories.includes(k)?'checked':''}> ${k}</label>`).join('')}</fieldset>
 ${number('contextSize','Model context (tokens)',4096,2000000,o.context??32768)}
 ${number('chunkSize','Target segment budget',512,16000,o.target??8000)}
 ${select('outputMode','Response format',['Auto','Schema','JSON','Prompt'],o.format||'Auto')}
 <small>Output reserve · <span id=engineReserve>${esc(profile.tokens)}</span> tokens</small></details>
 ${button('start','Start structured analysis')}</div>
 <div id=runStatus aria-live=polite></div>`:''}
 <div id=draftRecords></div></details>`
}

async function source(project){
 const index=project.structure||await structure(project.manuscript)
 return {manuscript:project.manuscript,passages:index.passages.map(({id,chapter,scene,start,end})=>({id,chapter,scene,start,end}))}
}

async function signature(project,digest){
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

function records(project,draft,box){
 const {entities,conflicts,timeline}=draft
 if(!Array.isArray(entities)||!Array.isArray(conflicts)||!Array.isArray(timeline))return
 const threads=[...new Set(timeline.map(f=>f?.timeline).filter(t=>typeof t==='string'))]
 box.innerHTML=`<h3>Production draft</h3><p>${entities.length} records · ${conflicts.length} issues · ${esc(draft.profile?.model)}</p>
 ${conflicts.map(x=>`<p>${esc(x?.reason)} · ${esc(x?.name)} / ${esc(x?.field)} · ${esc(x?.passage)}</p>`).join('')}
 ${entities.length?`<label>Record<select id=entityPick>${entities.map(e=>`<option>${esc(e?.id)} · ${esc(e?.name)}</option>`).join('')}</select></label>
 <div id=facts></div>`:''}
 ${threads.length&&project.structure?.passages.length?`<details><summary>Continuity by passage</summary>
 <label>Timeline<select id=thread>${threads.map(t=>`<option>${esc(t)}</option>`).join('')}</select></label>
 <label>Through<select id=through>${project.structure.passages.map(p=>`<option>${esc(p.id)} · ${esc(project.manuscript.slice(p.start,Math.min(p.start+38,p.end)))}</option>`).join('')}</select></label>
 <div id=state></div></details>`:''}`
 if($('entityPick')){
  const show=()=>{
   const entity=entities[$('entityPick').selectedIndex]
   $('facts').innerHTML=Array.isArray(entity?.facts)?entity.facts.map(f=>`<p><b>${esc(f?.field)}</b> · ${esc(f?.value)}<br>
    ${esc(f?.provenance)} · ${esc(f?.timeline)} · ${esc(f?.scope)}</p>
    <details><summary>${esc(f?.chapter)} · ${esc(f?.passage)} · Evidence</summary>
    <p class=prose>${esc(project.manuscript.slice(f?.start,f?.end))}</p></details>`).join(''):''
  }
  $('entityPick').onchange=show
  show()
 }
 if($('through')){
  const show=()=>{
   const end=project.structure.passages[$('through').selectedIndex].end
   $('state').innerHTML=stateAt(draft,end,$('thread').value).map(f=>`<p>${esc(f.name)} · ${esc(f.field)} · ${esc(f.value)} (${esc(f.passage)})</p>`).join('')||'No persistent facts here.'
  }
  $('through').onchange=$('thread').onchange=show
  show()
 }
}

export async function refresh(project,settings,api,digest){
 const box=$('draftRecords'),status=$('runStatus')
 if(!box)return
 if(project.productionDraft){
  const current=await signature(project,digest)
  if(!box.isConnected)return
  if(current===project.productionDraft.fingerprint)records(project,project.productionDraft,box)
  else box.textContent='Saved draft belongs to an earlier manuscript or outline.'
 }
 if(!settings||!status)return
 async function poll(){
  if(!status.isConnected)return
  try{
   const job=await (await api('analysis?project='+encodeURIComponent(project.key))).json()
   if(!status.isConnected)return
   $('engineOptions').hidden=!!job&&!['complete','cancelled'].includes(job.state)
   if(!job){status.replaceChildren();return}
   const {id,state,done,total,error,cost}=job
   const active=['running','pausing','cancelling'].includes(state)
   const retry=['interrupted','failed'].includes(state)
   status.innerHTML=`<p>${esc(state)} · ${done} / ${total} segments · ${cost==null?'Cost not reported':'Reported $'+esc(cost)}</p>
    ${job.tokens==null?'':`<small>${job.tokens.toLocaleString()} reported tokens</small>`}
    <progress aria-label="Analysis progress"  value="${done}" max="${total}"></progress>
    ${error?`<p>${esc(error)}</p>`:''}<div class=row>
    ${state==='running'?button('pause','Pause analysis',id):''}
    ${state==='paused'?button('resume','Resume analysis',id):''}
    ${retry?button('retry','Retry unfinished segment',id):''}
    ${(active&&state!=='cancelling')||state==='paused'||retry?button('cancel','Cancel analysis',id):''}
    ${state==='complete'&&project.productionDraft?.run!==id?button('save','Save production draft',id):''}</div>`
   if(active)setTimeout(poll,1500)
  }catch{
   if(status.isConnected)status.innerHTML=button('refresh','Refresh analysis')
  }
 }
 await poll()
}

export async function action(command,project,settings,api,save,digest){
 const [op,id]=command.split('/')
 if(op==='start'){
  const options={mode:$('depth').value,gaps:$('gaps').value,context:$('contextSize').valueAsNumber,
   target:$('chunkSize').valueAsNumber,format:$('outputMode').value,instructions:$('directives').value,
   categories:[...document.querySelectorAll('#engine input:checked')].map(x=>x.value)}
  if(!options.categories.length)throw Error('Choose at least one category.')
  const data={id:crypto.randomUUID(),project:project.key,revision:settings.revision,options,...await source(project)}
  await api('analysis','POST',new Blob([JSON.stringify(data)],{type:'application/json'}))
 }else if(op==='save'){
  const draft=await (await api('analysis/'+id)).json()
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
 await refresh(project,settings,api,digest)
}
