// Transcripts live on the local server. Keep only the current selection in this tab.
import {renderProfile} from './scenes.js'
import {textOptions,connected,readsImages,capability,providerLabel,assistantPayload} from './providers.js'
const current = new Map()
// Cache only successful catalogs for the current server settings revision.
const suggestions = new Map()
const cli = new Set(['claude','chatgpt','grok'])
export function chapterFrames(p,ids){
 const selected=new Set(ids)
 const chapters=p.structure.chapters,passages=p.structure.passages
 const first=new Map(passages.map(x=>[x.id,x.first]))
 const ranges=chapters.map((c,i)=>[first.get(c.first),first.get(chapters[i+1]?.first)??Infinity,c.id])
 return p.frames.map(({source_lines:[a,b]})=>ranges.some(([lo,hi,id])=>selected.has(id)&&a>=lo&&b<hi))
}
export function diagnostics(frames,jobs,problems){
 return frames.map(f=>{
  const assets=new Set(f.inputs.map(x=>x.asset).filter(Boolean))
  const related=jobs.filter(j=>['failed','unknown','interrupted','recoverable','running','queued','paused'].includes(j.state)&&
   ((j.task==='scenes'&&j.target===f.id)||(j.task==='references'&&assets.has(j.target))))
  return {id:f.id,issues:problems(f),jobs:related.map(j=>[j.task,j.target,j.state,j.id].join(' · '))}
 })
}
export function panel(p, index, link, settings, btn, esc, skill, photo){
 if(!settings)return '<section><h2>Assistant</h2><p>Run <code>python studio_server.py</code> and open its private link to use Assistant. Manual editing, reading and export work here.</p></section>'
 link??={revision:0}
 const profile=settings.defaults.assistant
 return `<section id=assistant>
 <div class=quick>${['Analyze the story','Plan illustrations','Check continuity','Write missing prompts','Generate missing references'].map(label=>btn('quick',label==='Plan illustrations'?'Plan illustrations…':label,label)).join('')}</div>
 <p id=firstSave ${link.id?'hidden':''}>First Send saves this project and its media to local disk before contacting the model.</p>
 <div id=chatProfile>
 <label>Assistant model<select id=chatProvider>${textOptions(settings,profile.provider)}</select></label>
 <label>Model ID<input id=chatModel list=chatModels maxlength=256 value="${esc(profile.model)}" placeholder="Provider default" autocapitalize=off spellcheck=false></label>
 <datalist id=chatModels></datalist>
 <div class=row><button type=button id=chatProfileSave disabled>Use this model</button><span id=chatConnect></span></div>
 <p id=chatPick role=status></p>
 <p><small id=chatActive>${esc(providerLabel(profile.provider))} · ${esc(profile.model||'default model')} · ${link.id?'disk revision '+link.revision:'browser copy'}</small></p>
 </div>
 <label>Conversation<select id=chatThread></select></label>
 <div class=row>${btn('chatNew','New conversation')}${btn('chatDelete','Delete conversation')}</div>
 <button id=chatOlder hidden>Load older conversations</button>
 <div id=chatRecovery></div><div id=chatLog></div>
 <label>Mode<select id=chatMode><option>Ask</option><option>Review</option><option>Agent</option></select></label>
 <details id=chatFields hidden open><summary>Permissions · Allow Agent to edit</summary><label><input type=checkbox id=storyPermission> Story records</label>
 ${['prompt','notes','instant','framing','camera','lighting','referencePrompt','repair','insert','move','split','merge','remove'].map(k=>`<label><input type=checkbox data-field value="${k}"> ${k}</label>`).join('')}</details>
 <p>Ask reads. Review previews edits. Agent saves eligible changes immediately and submits checked renders.</p>
 <details id=scopePicker><summary>Frame scope · <span id=chatCount></span></summary>
 <div class=row>${btn('chatAll','All frames')}${btn('chatNone','Clear')}</div>
 ${p.structure?.chapters?.length?`<details><summary>Select by chapter</summary>
 ${p.structure.chapters.map(c=>`<label><input type=checkbox data-chapter value="${esc(c.id)}"> ${esc(c.title)}</label>`).join('')}
 <p>Changing chapters replaces frame selection. Cross-chapter frames require manual selection.</p></details>`:''}
 ${p.frames.map((f,i)=>`<label><input type=checkbox data-scope value="${i}" ${i===index?'checked':''}> ${esc(f.id)} · ${esc(f.title)}</label>`).join('')}
 </details>
 <details><summary>References</summary>
 ${p.assets.map((a,i)=>a.archived?'':`<label><input type=checkbox data-reference value="${i}"> ${esc(a.label||a.id)}</label>`).join('')}
 </details>
 ${btn('chatProject','Whole project')}
 <label><input type=checkbox id=chatMissing> Only frames without masters</label>
 ${skill?`<label><input id=chatSkill type=checkbox value="${esc(skill.digest)}"> Include Illustrator v${esc(skill.version)} rules for bindings, expressions and concise prompts</label>`:''}
 <div id=chatGuides></div>
 <p id=chatCapability>Checking model capabilities…</p>
 <details id=inspectImages><summary>Inspect images this turn</summary>
 <p id=chatDestination></p>
 ${[['scenes',p.frames],['references',p.assets]].flatMap(([task,items])=>items.map((item,i)=>{
  const shots=[['master',item.master||item],...(item.takes||[]).map(t=>[t.version,t.image])]
  return `<div hidden data-owner="${task}" data-index="${i}">${shots.map(([version,image])=>image?.sha256?
   `<label><input type=checkbox disabled data-picture value="${esc(JSON.stringify({task,id:item.id,version,digest:image.sha256}))}"> ${esc(item.id)} · ${esc(version)}<span class=thumb>${photo(image)}</span></label>`:'').join('')}</div>`
 })).join('')}</details>
 <label>Storyboard density<select id=chatDensity><option>Balanced</option><option>Sparse</option><option>Detailed</option></select></label>
 <details id=chatRenders hidden><summary>Generate new takes · this request only</summary>
 <p>Check each requested target. Agent submits immediately after eligible edits. Review waits for Submit batch. Each job sends the saved prompt and bound images to the provider shown.</p>
 ${[['references',p.assets],['scenes',p.frames]].flatMap(([task,items])=>items.map((item,i)=>{
  const profile=task==='scenes'?renderProfile(settings,item):settings.defaults.references
  const inputs=task==='scenes'?item.inputs.map(x=>x.asset||x.previous?.frame):item.depends||[]
  return `<div hidden data-owner="${task}" data-index="${i}"><label><input type=checkbox data-render value="${esc(JSON.stringify({task,id:item.id}))}"> Generate ${esc(item.id)} · ${esc(profile.provider)} · ${esc(profile.model)} · inputs ${esc(inputs.join(', ')||'none')}</label></div>`
 })).join('')}</details>
 <p role=status id=chatAccess></p>
 <label>Assistant tool<select id=chatTool><option value=chat>Conversation</option><option value=analyze>Analyze the story</option><option value=status>Analysis status</option><option value=plan>Plan illustrations</option></select></label>
 <div id=analysisScope hidden>
 <label>Passages<select id=analysisRange><option value=selected>Selected chapters or frames</option><option value=all>Whole manuscript</option></select></label>
 <p>Text only. Choose detail and categories under Analysis status and proposals. Review proposals before committing. Planning opens a storyboard preview.</p>
 <label id=commitRequest hidden><input type=checkbox id=commitStory> Request automatic commit of these story records</label></div>
 <label>Request<textarea id=chatText rows=4 maxlength=6000 placeholder="Check continuity across these frames"></textarea></label>
 <p id=chatDisclosure>Send shares selected reference facts, frame text, source lines, bindings and matching conversation context with the Assistant model. Up to four model calls per segment of 12 frames or 25 references.</p>
 <div class=row>${btn('chatSend','Send','','primary')}${btn('chatRefresh','Refresh')}</div>
 <p role=status id=chatStatus></p>
 ${btn('chatCheck','Check production locally')}<div id=chatChecks role=status></div>
 <details><summary>Reference use · local lookup</summary>
 <label>Reference<select id=chatAsset>${p.assets.map((a,i)=>`<option value="${i}">${esc(a.label||a.id)}</option>`).join('')}</select></label>
 ${btn('chatFind','Find in selected frames')}<div id=chatMatches></div></details></section>`
}

export function scope(p){
 return [...document.querySelectorAll('[data-scope]:checked')].map(x=>p.frames[+x.value])
  .filter(f=>!document.querySelector('#chatMissing').checked||!f.master)
}

export function references(p){
 return [...document.querySelectorAll('[data-reference]:checked')].map(x=>p.assets[+x.value])
}

function comparison(edit,esc){
 const line=(label,text)=>`<p><strong>${label}</strong> · ${esc(text)}</p>`
 if(!edit.comparison)return line('Before',edit.before)+line('After',edit.after)
 const summarize=f=>!f?'Retired':[
  'lines '+f.lines.join('–'),f.anchor?'anchor '+f.anchor.join(', '):'end of excerpt',
  ...f.inputs.map(i=>'@image'+i.slot+' '+(i.asset||i.previous?.frame)+' '+(i.digest||'').slice(0,10))
 ].join(' · ')
 const result=JSON.parse(edit.comparison)
 return line('Before',summarize(JSON.parse(edit.before)))+line('After',summarize(result.frame))+
  (result.added.length?line('Added',result.added.join(', ')):'')+
  (result.retired.length?line('Retired',result.retired.join(', ')):'')
}

export function mount(p,link,api,btn,esc,settings,saved=()=>{}){
 const box=document.querySelector('#assistant')
 if(!box)return
 const $=s=>box.querySelector(s),thread=$('#chatThread')
 link??={revision:0}
 let path='projects/'+link.id+'/assistant'
 box.attach=saved=>{
  Object.assign(link,saved)
  path='projects/'+link.id+'/assistant'
  current.set(link.id,thread.value)
  $('#firstSave').hidden=true
  $('#chatActive').textContent=providerLabel(settings.defaults.assistant.provider)+' · '+(settings.defaults.assistant.model||'default model')+ (link.id?' · disk revision '+link.revision:' · browser copy')
 }
 const choose=id=>{current.set(link.id,id);thread.value=id}
 const count=()=>{
  const frames=scope(p),refs=references(p)
  $('#chatCount').textContent=frames.length+' frames · '+refs.length+' references'
  const conversation=$('#chatTool').value==='chat'
  $('#chatDisclosure').hidden=$('#inspectImages').hidden=$('#chatAccess').hidden=!conversation
  $('#chatRenders').hidden=!conversation||$('#chatMode').value==='Ask'
  for(const row of box.querySelectorAll('[data-owner]')){
   const scene=row.dataset.owner==='scenes'
   row.hidden=($('#chatRenders').hidden&&row.closest('#chatRenders')!==null)||!(scene?frames:refs).includes((scene?p.frames:p.assets)[row.dataset.index])
   if(row.hidden)row.querySelectorAll('input').forEach(x=>x.checked=false)
  }
  const list=selector=>[...box.querySelectorAll(selector)].map(x=>JSON.parse(x.value).id).join(', ')||'none'
  $('#chatAccess').textContent='Inspect images · '+list('[data-picture]:checked')+' / Generate · '+list('[data-render]:checked')
 }
 box.count=count
 count()
 box.onchange=e=>{
  if(e.target===$('#chatMode'))$('#chatFields').hidden=e.target.value!=='Agent'
  if(e.target===$('#chatTool')||e.target===$('#chatMode')){
   const tool=$('#chatTool').value
   $('#analysisScope').hidden=!['analyze','plan'].includes(tool)
   $('#commitRequest').hidden=tool!=='analyze'||$('#chatMode').value!=='Agent'
   $('#commitStory').checked=false
   if(tool!=='chat'){
    box.querySelectorAll('[data-picture],[data-render]').forEach(x=>x.checked=false)
   }
   const engine=document.getElementById('engine')
   if(tool!=='chat'&&engine)engine.open=true
  }
  if(e.target?.matches('[data-chapter]')){
   const mask=chapterFrames(p,[...box.querySelectorAll('[data-chapter]:checked')].map(x=>x.value))
   box.querySelectorAll('[data-scope]').forEach((el,i)=>el.checked=mask[i])
  }else if(!e.target||e.target.matches('[data-scope]')){
   box.querySelectorAll('[data-chapter]').forEach(el=>el.checked=false)
  }
  count()
  if(!e.target||e.target.matches('[data-scope],[data-chapter],[data-reference],#chatMissing,#chatAsset')){
   $('#chatChecks').textContent=''
   $('#chatMatches').textContent=''
  }
  if(e.target===thread){box.querySelectorAll('[data-picture],[data-render]').forEach(x=>x.checked=false);count();choose(thread.value);render()}
 }
 let rows=[]
 function render(){
  const messages=rows.filter(r=>r.thread===thread.value).reverse()
  $('#chatLog').innerHTML=messages.map(r=>{
   const pending=!r.batch&&!r.cancelled&&r.state==='ready'&&r.mode==='Review'&&r.edits?.length&&r.revision===link.revision
   const costs=[...r.usage,...(r.jobs||[])].map(x=>x.cost)
   const submit=r.mode==='Review'&&!r.batch&&!r.cancelled&&['applied','ready'].includes(r.state)&&
    (r.published||r.revision)===link.revision&&r.renders?.length
   const active=r.jobs?.some(j=>['queued','paused','running'].includes(j.state))
   const reported=costs.filter(x=>x!=null)
   const cost=reported.length?'$'+Number(reported.reduce((s,x)=>s+Number(x),0).toPrecision(12))+
    (reported.length<costs.length?' reported · remaining cost unknown':''):'cost unknown'
   const tokens=r.usage.every(x=>x.tokens!=null)&&r.usage.length?r.usage.reduce((s,x)=>s+x.tokens,0)+' tokens':'tokens unknown'
   return `<article data-turn="${esc(r.run)}"><small>${esc(r.mode)}${r.skillVersion?' · Illustrator v'+esc(r.skillVersion):''} · v${r.revision} · ${esc(r.state)} · ${r.usage.length} calls · ${tokens} · ${cost}</small>
    <p><b>${esc(r.message)}</b></p><p style="white-space:pre-wrap">${esc(r.answer||r.progress||'Working…')}</p>
    ${r.state==='failed'&&r.answer?`<p>${esc(r.progress)}</p>`:''}
    ${!r.answer&&r.checkpoints?.length?`<details><summary>Completed segments</summary>${esc(r.checkpoints.join('\n'))}</details>`:''}
    <p>${r.images?.length?esc(r.images.length+' selected images'):'Text only · images not inspected'} · ${esc(r.provider)} · ${esc(r.model)} · ${esc(Object.entries(r.guideVersions||{}).map(([k,v])=>k+' '+v).join(', '))}</p>
    <details><summary>Scope · ${r.ids.length} frames · ${r.refs?.length||0} references${(r.published||r.revision)!==link.revision?' · stale evidence':''}</summary>
    ${(r.evidence||r.ids.map(id=>({id}))).map(f=>btn('chatFrame',f.id+(f.lines?' · lines '+f.lines.join('–'):''),f.id)+
     (f.takes?.length?btn('history','Takes · '+f.takes.join(', '),f.id):'')).join('')}${(r.refs||[]).map(id=>btn('chatReference',id,id)).join('')}
    ${esc((r.images||[]).map(x=>x.id+' '+x.version).join(', ')||'Text only')}</details>
    ${(r.edits||[]).map((x,i)=>`<section><label>${pending&&!x.blocked?`<input type=checkbox value="${i}" data-accept>`:''}
     ${esc(x.id)} · ${esc(x.field)} ${esc(x.blocked||(r.appliedIndices?.includes(i)?'Saved':r.appliedIndices?'Skipped':''))}</label><p>${esc(x.reason)}</p>
     ${comparison(x,esc)}</section>`).join('')}
    ${pending?btn('chatEligible','Select eligible',r.run)+btn('chatDeselect','Select none',r.run)+btn('chatApply','Apply selected',r.run):''}
    ${r.state==='applied'?btn('chatUndo','Undo edits',r.run):''}
    <details><summary>Run · ${esc(r.run)}</summary><p>${esc((r.steps||[]).join(' → '))}</p>
    <p>${esc((r.fields||[]).join(', '))}</p>
    ${(r.evidenceJobs||[]).map(j=>`<p>${esc(j.target)} · ${esc(j.id)} · ${esc(j.state)}</p>`).join('')}</details>
    ${(r.renders||[]).map((t,i)=>{
     const required=t.dependencies?.filter(n=>!r.appliedIndices?.includes(n)).map(n=>r.edits[n].field)||[]
     return `<label>${submit&&!t.blocked&&!required.length?`<input type=checkbox data-submit value="${i}">`:''}
      Generate ${esc(t.id)} · ${esc(t.provider)} · ${esc(t.model)} · ${esc(t.blocked||(required.length?'Apply first · '+required.join(', '):'inputs · '+(t.inputs.join(', ')||'none')))}</label>`
    }).join('')}
    ${submit?btn('chatSubmit','Submit batch',r.run):''}
    ${(r.skipped||[]).map(x=>`<p>Skipped ${esc(x.id)} · ${esc(x.reason)}</p>`).join('')}
    ${r.queueError?`<p>Queue · ${esc(r.queueError)}</p>`:''}
    ${(r.jobs||[]).map(j=>`<p>${esc(j.target)} · ${esc(j.state)} · ${esc(j.id)} ${esc(j.remote||'')} ${esc(j.error||'')}${j.state==='complete'?(j.task==='scenes'?btn('history','Compare takes',j.target):btn('chatReference','View reference',j.target)):''}</p>`).join('')}
    ${r.jobs?.length||r.evidenceJobs?.length?btn('go','Open Queue','Queue'):''}
    ${r.cancelled?'<p>Stopped · check submitted jobs in Queue</p>':''}
    ${r.state==='running'||active?btn('chatStop','Stop',r.run):''}</article>`
  }).join('')||'<p>New conversation</p>'
 }
 let timer,version=0,limit=50
 async function refresh(){
  const seq=++version
  clearTimeout(timer)
  const result=link.id?await (await api(path+'?limit='+limit)).json():[]
  if(!box.isConnected||seq!==version)return
  rows=result
  $('#chatOlder').hidden=rows.length<limit||limit>=500
  const latest=rows.find(r=>Math.max(r.published||0,r.undone||0)>link.revision)
  $('#chatRecovery').innerHTML=latest?`<p>Disk has newer changes. Open them separately to preserve this browser copy.</p>${btn('diskOpen','Reopen published copy',link.id)}`:''
  const checked=[...box.querySelectorAll('article[data-turn] input:checked')].map(x=>[x.closest('article').dataset.turn,x.hasAttribute('data-submit')?'data-submit':'data-accept',x.value])
  if(rows.some(r=>r.state==='running'||r.jobs?.some(j=>['running','queued'].includes(j.state))))
   timer=setTimeout(()=>{if(box.isConnected)refresh().catch(e=>$('#chatStatus').textContent=e.message)},1800)
  const id=current.get(link.id)||rows[0]?.thread||crypto.randomUUID()
  const choices=new Map(rows.map(r=>[r.thread,r.message.slice(0,48)]))
  if(!choices.has(id))choices.set(id,'New conversation')
  thread.replaceChildren(...[...choices].map(([k,v])=>new Option(v,k)))
  choose(id)
  render()
  for(const [run,kind,value] of checked){
   const input=$(`[data-turn="${CSS.escape(run)}"] [${kind}][value="${value}"]`)
   if(input)input.checked=true
  }
 }
 $('#chatOlder').onclick=()=>{limit+=50;refresh().catch(e=>$('#chatStatus').textContent=e.message)}
 box.refresh=refresh
 box.newChat=()=>{box.querySelectorAll('[data-render],[data-picture]').forEach(x=>x.checked=false);count();current.set(link.id,crypto.randomUUID());return refresh()}
 box.querySelector('[data-act=chatSend]').disabled=true
 function applyCapabilities(caps){
  const profile=settings.defaults.assistant
  box.profileRevision=settings.revision
  $('#chatActive').textContent=providerLabel(profile.provider)+' · '+(profile.model||'default model')+ (link.id?' · disk revision '+link.revision:' · browser copy')
  $('#chatDestination').textContent=cli.has(profile.provider)?'Image inspection needs an API connection. Subscription CLIs accept text only.':
   'Checked images go to '+providerLabel(profile.provider)+' · '+settings.profiles[profile.provider].base+' with each call for their segment, up to four.'
  $('#chatCapability').textContent=(caps.warning?caps.warning+' · ':'')+caps.tools+' tools · '+(caps.vision?'Vision available':
   cli.has(profile.provider)?'Text only · subscription CLIs do not accept images':'Text only · vision unavailable or unverified')
  box.querySelectorAll('[data-picture]').forEach(x=>{x.disabled=!caps.vision;x.checked=false})
  count()
 }
 async function capabilities(){
  const revision=settings.revision
  const caps=await (await api(link.id?path+'/capabilities':'assistant/capabilities')).json()
  if(revision===settings.revision)applyCapabilities(caps)
  $('#chatGuides').innerHTML=Object.entries(caps.guides).map(([k,v])=>`<label><input type=checkbox data-guide="${esc(k)}" value="${esc(v.digest)}"> ${esc(v.name)} · ${esc(v.version)}</label>`).join('')
 }
 picker(box,api,btn,settings,next=>{
  settings=next
  saved(next)
  applyCapabilities({tools:'Studio JSON',vision:readsImages(next,next.defaults.assistant)})
 })
 Promise.all([refresh(),capabilities()]).then(()=>{box.querySelector('[data-act=chatSend]').disabled=false}).catch(e=>$('#chatStatus').textContent=e.message)
}

// Change the active profile in place so the composer, scope and permissions survive.
function picker(box,api,btn,settings,saved){
 const $=s=>box.querySelector(s),provider=$('#chatProvider'),model=$('#chatModel'),save=$('#chatProfileSave')
 let loading=0,error='',saving=false
 function cached(name){
  const entry=suggestions.get(name)
  return entry?.revision===settings.revision?entry.models:undefined
 }
 async function load(){
  const name=provider.value,request=++loading,revision=settings.revision
  error=''
  show()
  if(!connected(settings,name)||cached(name))return
  try{
   const data=await (await api('settings/'+name+'/models?revision='+revision+'&kind=text','POST')).json()
   if(request!==loading||!box.isConnected)return
   suggestions.set(name,{revision,models:data.models})
  }catch(e){
   if(request!==loading||!box.isConnected)return
   error='Model list unavailable · '+e.message+' · Enter a model ID.'
  }
  show()
 }
 function show(){
  const name=provider.value,ok=connected(settings,name),stored=settings.defaults.assistant
  const missing=!cli.has(name)&&!model.value.trim()
  model.placeholder=cli.has(name)?'Provider default':'Enter a model ID'
  $('#chatModels').replaceChildren(...(cached(name)||[]).map(x=>new Option(x,x)))
  $('#chatConnect').innerHTML=ok?'':btn('connect','Connect '+providerLabel(name)+'…',name)
  const changed=name!==stored.provider||model.value.trim()!==stored.model
  save.disabled=saving||!ok||!changed||missing
  $('#chatPick').textContent=saving?'Saving…':!ok?providerLabel(name)+' is not connected.':
   error||(missing?'Enter a model ID.':changed?'Not saved · '+capability(settings,{provider:name,model:model.value}):'')
 }
 provider.onchange=()=>{model.value='';load()}
 model.oninput=()=>{error='';show()}
 save.onclick=async()=>{
  if(save.disabled)return
  saving=provider.disabled=model.disabled=true
  show()
  try{
   const payload=assistantPayload(settings,{provider:provider.value,model:model.value.trim()})
   const next=await (await api('settings','PUT',new Blob([JSON.stringify(payload)],{type:'application/json'}))).json()
   if(!box.isConnected)return
   settings=next
   model.value=next.defaults.assistant.model
   saved(next)
   load()
  }catch(e){error=e.message}
  finally{saving=provider.disabled=model.disabled=false;show()}
 }
 load()
}
