// Server settings are intentionally separate from the browser project and its export.
// Phase 11A: one Settings page with brand-first connections and an Assistant profile.
export const brands=[
 ['Claude',[['claude','Subscription','Claude Code CLI'],['anthropic','API key','Anthropic API']]],
 ['ChatGPT',[['chatgpt','Subscription','Codex CLI'],['openai','API key','OpenAI API']]],
 ['Grok',[['grok','Subscription','Grok CLI'],['xai','API key','xAI API']]],
 ['NanoGPT',[['nano','API key','NanoGPT API']]],
 ['SpicyAPI',[['spicy','API key','SpicyAPI']]],
 ['Custom endpoint',[['custom_text','Text endpoint','Custom text API'],['custom_image','Image endpoint','Custom image API']]]
]
const brandOf=Object.fromEntries(brands.flatMap(([brand,items])=>items.map(([id,how,what])=>[id,{brand,how,what}])))
const login={chatgpt:'codex login',claude:'claude auth login',grok:'grok login'}
const imageLabels={spicy:'SpicyAPI',nano:'NanoGPT',openai:'OpenAI API',xai:'Grok · xAI API',custom_image:'Custom image API'}
const textProviders=['claude','anthropic','chatgpt','openai','grok','xai','nano','spicy','custom_text']
const imageProviders=['spicy','nano','openai','xai','custom_image']
const tasks={assistant:'Assistant',prompts:'Prompt rewrites',references:'Reference images',scenes:'Scene illustrations'}
const kindOf=task=>['assistant','prompts'].includes(task)?'text':'image'
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const number=(key,label,value,min,max,step=1)=>`<label>${label}<input name="${key}" type=number value="${value}" min="${min}" max="${max}" step="${step}" required></label>`
const select=(key,label,items,value)=>`<label>${label}<select name="${key}">${items.map(v=>`<option ${v===value?'selected':''}>${v}</option>`).join('')}</select></label>`

/** Brand and connection method, e.g. "Claude · Subscription". */
export function providerLabel(id){
 const b=brandOf[id]
 return b?(b.brand==='Custom endpoint'||['NanoGPT','SpicyAPI'].includes(b.brand)?b.brand:b.brand+' · '+b.how):id
}
/** The profile a task runs on. Analysis uses the Assistant profile. Mirrors studio_settings.task_profile. */
export function taskProfile(settings,task){
 const d=settings?.defaults
 if(!d)return undefined
 return task==='analysis'||(task==='prompts'&&d.prompts_same)?d.assistant:d[task]
}
export function connected(settings,id){
 const p=settings?.profiles?.[id]
 if(!p)return false
 if(id.startsWith('custom_'))return !!p.base
 return ['environment','saved','cli'].includes(p.source)
}
/** Reads images: a vision model on an API connection. The server repeats this check before sending. */
export function readsImages(settings,profile){
 return !!settings?.vision&&!login[profile.provider]&&new RegExp(settings.vision,'i').test(profile.model.trim())
}
export function capability(settings,profile){
 if(login[profile.provider])return 'Text only · subscription CLIs do not accept images · Tool use · Studio JSON'
 return (readsImages(settings,profile)?'Reads images':'Text only · vision unavailable or unverified for this model')+' · Tool use · Studio JSON'
}
/** Brand-grouped text provider options. Unconnected options say so. */
export function textOptions(settings,selected){
 return brands.map(([brand,items])=>{
  const opts=items.filter(([id])=>textProviders.includes(id)).map(([id])=>
   `<option value="${id}" ${id===selected?'selected':''}>${esc(providerLabel(id))}${connected(settings,id)?'':' · Connect…'}</option>`).join('')
  return opts?`<optgroup label="${esc(brand)}">${opts}</optgroup>`:''
 }).join('')
}
function imageOptions(settings,selected){
 return imageProviders.map(id=>`<option value="${id}" ${id===selected?'selected':''}>${imageLabels[id]}${connected(settings,id)?'':' · Connect…'}</option>`).join('')
}
/** Settings payload that changes only the Assistant profile. Keys stay as stored. */
export function assistantPayload(settings,profile){
 const defaults=structuredClone(settings.defaults)
 defaults.assistant={...defaults.assistant,...profile}
 return {revision:settings.revision,defaults,keys:{},
  endpoints:{custom_text:settings.profiles.custom_text.base,custom_image:settings.profiles.custom_image.base}}
}

function status(state,ids){
 // An installed CLI is selectable, but only Test sign-in confirms the account.
 const on=ids.filter(id=>connected(state,id)).map(id=>login[id]?'subscription CLI installed':brandOf[id].how+' set')
 return on.length?on.join(' · '):'Not connected'
}
function block(state,name){
 const profile=state.profiles[name],{how,what}=brandOf[name],custom=name.startsWith('custom_')
 const head=`<h4>${esc(how)} · ${esc(what)}</h4>`
 if(login[name])return `<div data-profile="${name}">${head}
  <p>${profile.source==='cli'?'Installed on the server.':'Not found on the server PATH.'} Run <code>${login[name]}</code> in the same environment as Studio, then test the sign-in here.</p>
  <button data-test="${name}">Test sign-in</button><div data-catalog="${name}"></div></div>`
 return `<div data-profile="${name}">${head}
  ${custom?`<label>HTTPS API base URL<input type=url name="${name}_base" placeholder="https://host.example/v1" value="${esc(profile.base)}"></label>
  <p>Use a trusted base URL without keys. Changing it clears the previous key.</p>`:`<p>${esc(profile.base)}</p>`}
  <p>Key source · <b>${profile.source}</b></p>
  ${profile.source==='environment'?'<p>Change the active key in the server environment.</p>':`<label>${profile.stored?'Replace':'Add'} API key<input type=password name="${name}_key" autocomplete="new-password" autocapitalize=off spellcheck=false placeholder="Leave blank to keep current key"></label>`}
  ${profile.stored?`<label><input type=checkbox name="${name}_delete"> Remove stored key on save</label>`:''}
  <button data-test="${name}">Test connection</button><div data-catalog="${name}"></div></div>`
}
function task(state,name){
 const d=state.defaults[name],text=kindOf(name)==='text'
 const same=name==='prompts'?`<label><input type=checkbox name=prompts_same ${state.defaults.prompts_same?'checked':''}> Same as Assistant</label>`:''
 return `<section data-task="${name}"><h3>${tasks[name]}</h3>${same}<div data-fields="${name}">
 <label>Provider<select name="${name}_provider">${text?textOptions(state,d.provider):imageOptions(state,d.provider)}</select></label>
 <p data-connect="${name}" hidden></p>
 <button data-load="${name}">Load models</button>
 <label>Model<select id="${name}_list" data-pick="${name}"></select></label>
 <label>Model ID<input name="${name}_model" maxlength=256 value="${esc(d.model)}" placeholder="Enter ID or choose a suggestion" autocapitalize=off spellcheck=false></label>
 ${name==='assistant'?'<p data-capability></p>':''}
 <div class=prefPair>${text?
 number(name+'_temperature','Temperature',d.temperature,0,2,0.01)+number(name+'_tokens','Max output tokens',d.tokens,1,1000000):
 select(name+'_aspect','Aspect ratio',['1:1','2:3','3:2','3:4','4:3','9:16','16:9','4:5','5:4','21:9'],d.aspect)+select(name+'_resolution','Resolution',['1k','2k','3k','4k'],d.resolution)}
 </div></div></section>`
}

let kept=null,focus=null
/** Open Settings at a provider's connection card. */
export function focusConnection(id){focus=id}
export function unsaved(){return !!kept?.isConnected&&kept.dirty}
/** Forget unsaved edits once the writer leaves Settings. */
export function discardProviders(){if(kept)kept.dirty=false;kept=null}

/** Render the server sections of Settings into container. onSaved runs after each save. */
export async function mountProviders(container,api,onSaved=()=>{}){
 if(kept?.dirty&&kept!==container){container.replaceWith(kept);return}
 const box=container
 kept=box
 box.dirty=false
 const catalogs=new Map()
 let state,busy=false
 const find=s=>box.querySelector(s)
 const input=name=>find('[name="'+name+'"]')
 function render(){
  const d=state.defaults
  box.innerHTML=`<section id=connections><h2>Connections</h2>
  <p>Sign in once on the server or add an API key. Keys are encrypted on disk and never enter a project.</p>
  ${brands.map(([brand,items])=>`<details class=connection id="conn-${brand.replace(/\W/g,'')}"><summary><b>${esc(brand)}</b> <small>${esc(status(state,items.map(x=>x[0])))}</small></summary>
   ${items.map(([id])=>block(state,id)).join('')}</details>`).join('')}
  <p>Save changes before testing. A test checks the CLI sign-in or fetches a model list. It sends no story or generation request.</p></section>
  <section><h2>Assistant and text</h2><p>The Assistant also runs manuscript analysis. CLI defaults apply when no model is specified.</p>
  ${task(state,'assistant')}<details><summary>Advanced · manuscript analysis</summary>
  ${number('analysis_context','Model context (tokens)',d.analysis_context,4096,2000000)}
  ${number('analysis_target','Target segment budget',d.analysis_target,512,16000)}
  ${select('analysis_format','Response format',['Auto','Schema','JSON','Prompt'],d.analysis_format)}
  <small>Loading models fills in the selected model’s reported context when available. Check before saving.</small></details>
  ${task(state,'prompts')}</section>
  <section><h2>Images</h2><p>Load models lists image models only. Use a model ID supported by your provider.</p>
  ${task(state,'references')}${task(state,'scenes')}
  <section><h3>Reference defaults</h3>
  ${select('face','Facial framing',['head and bare shoulders','head and shoulders','close-up'],d.face)}
  ${select('figure','Figure framing',['knees up','waist up','full length'],d.figure)}
  ${number('reference_limit','Maximum reference images',d.reference_limit,1,10)}</section></section>
  <section><h2>Jobs</h2>
  <p>Generate starts a provider request immediately. Costs are informational. Retry settings apply to status checks only.</p>
  ${number('concurrency','Concurrent jobs',d.concurrency,1,16)}
  ${number('retries','Retry limit',d.retries,0,10)}</section>
  <div class=prefFooter><span role=status></span><button id=savePrefs class=primary>Save settings</button></div>`
  for(const name in tasks)refresh(name)
  showSame()
  if(focus){openCard(focus);focus=null}
 }
 function openCard(id){
  const card=[...box.querySelectorAll('details.connection')].find(x=>x.querySelector(`[data-profile="${id}"]`))
  if(card){card.open=true;card.scrollIntoView()}
 }
 function showSame(){find('[data-fields=prompts]').hidden=input('prompts_same').checked}
 function refresh(name){
  const provider=input(name+'_provider').value
  const key=provider+':'+kindOf(name)
  const models=catalogs.get(key)?.models||[]
  const picker=find('#'+name+'_list')
  const id=input(name+'_model').value
  picker.disabled=!models.length
  const hint=models.length?'Choose a model':catalogs.has(key)?'No '+kindOf(name)+' models returned':'Load models first'
  picker.replaceChildren(new Option(hint,''),...models.map(x=>new Option(x,x)))
  picker.value=models.includes(id)?id:''
  picker.options[0].disabled=true
  const note=find(`[data-connect="${name}"]`)
  note.hidden=connected(state,provider)
  note.innerHTML=note.hidden?'':`${esc(providerLabel(provider))} is not connected. <button data-open="${provider}">Connect…</button>`
  const cap=find(`[data-task="${name}"] [data-capability]`)
  if(cap)cap.textContent=capability(state,{provider,model:id})
 }
 function detectContext(){
  const catalog=catalogs.get(input('assistant_provider').value+':text')
  const size=catalog?.contexts?.[input('assistant_model').value]
  if(Number.isInteger(size)&&input('analysis_context').valueAsNumber!==size){
   input('analysis_context').value=size
   changed()
  }
 }
 function showCatalog(name){
  const box2=find(`[data-catalog="${name}"]`)
  box2.textContent=''
  for(const kind of ['text','image']){
   const data=catalogs.get(name+':'+kind)
   if(!data)continue
   const details=document.createElement('details'),summary=document.createElement('summary')
   summary.textContent=data.models.length+' '+kind+' model suggestions'
   const list=document.createElement('pre')
   list.textContent=data.models.join('\n')
   details.append(summary,list)
   if(!box2.childNodes.length)box2.append(data.note)
   box2.append(details)
  }
 }
 function collect(){
  for(const field of box.querySelectorAll('input')){
   if(field.checkValidity())continue
   field.closest('details')?.setAttribute('open','')
   field.reportValidity()
   throw Error('Correct the highlighted value.')
  }
  const defaults=structuredClone(state.defaults),keys={},endpoints={}
  for(const name in state.profiles){
   if(input(name+'_base'))endpoints[name]=input(name+'_base').value.trim()
   const value=input(name+'_key')?.value.trim()
   if(input(name+'_delete')?.checked)keys[name]=''
   else if(value)keys[name]=value
  }
  for(const name in tasks)for(const field in defaults[name]){
   const el=input(name+'_'+field)
   defaults[name][field]=el.type==='number'?el.valueAsNumber:el.value.trim()
  }
  defaults.prompts_same=input('prompts_same').checked
  for(const name of ['assistant','prompts']){
   if(name==='prompts'&&defaults.prompts_same)continue
   const profile=defaults[name],previous=state.defaults[name]
   const activated=name==='prompts'&&state.defaults.prompts_same
   if(!login[profile.provider]&&!profile.model&&(activated||profile.provider!==previous.provider||previous.model.trim())){
    input(name+'_model').focus()
    throw Error('Enter a model ID for '+tasks[name]+'.')
   }
  }
  for(const name of ['face','figure'])defaults[name]=input(name).value
  defaults.analysis_format=input('analysis_format').value
  for(const name of ['analysis_context','analysis_target','reference_limit','concurrency','retries'])defaults[name]=input(name).valueAsNumber
  return {revision:state.revision,defaults,keys,endpoints}
 }
 const message=value=>{find('.prefFooter [role=status]').textContent=value}
 const changed=()=>{box.dirty=true;message('Unsaved changes')}
 box.oninput=e=>{
  if(e.target.name?.endsWith('_model')){
   const name=e.target.name.slice(0,-6),picker=find('#'+name+'_list')
   picker.value=e.target.value
   if(picker.selectedIndex<0)picker.selectedIndex=0
   const cap=find(`[data-task="${name}"] [data-capability]`)
   if(cap)cap.textContent=capability(state,{provider:input(name+'_provider').value,model:e.target.value})
  }
  changed()
 }
 box.onchange=e=>{
  if(e.target.dataset.pick){
   input(e.target.dataset.pick+'_model').value=e.target.value
   refresh(e.target.dataset.pick)
   if(e.target.dataset.pick==='assistant')detectContext()
   return changed()
  }
  if(e.target.name==='assistant_model')detectContext()
  if(e.target.name==='prompts_same')showSame()
  if(e.target.name?.endsWith('_provider')){
   const name=e.target.name.slice(0,-9)
   input(name+'_model').value=''
   refresh(name)
  }
 }
 box.onclick=async e=>{
  const b=e.target.closest('button')
  if(!b||busy)return
  if(b.dataset.open)return openCard(b.dataset.open)
  try{
   busy=true
   if(b.dataset.test||b.dataset.load){
    const provider=b.dataset.test||input(b.dataset.load+'_provider').value
    const base=input(provider+'_base')
    if(input(provider+'_key')?.value||input(provider+'_delete')?.checked||
       (base&&base.value.trim()!==state.profiles[provider].base))
     throw Error('Save connection changes first.')
    message('Checking…')
    const kind=b.dataset.load?'&kind='+kindOf(b.dataset.load):''
    const data=await (await api('settings/'+provider+'/models?revision='+state.revision+kind,'POST')).json()
    catalogs.set(data.provider+':'+(data.kind||'text'),data)
    showCatalog(data.provider)
    if(b.dataset.load==='assistant')detectContext()
    for(const name in tasks)refresh(name)
    message(data.models.length?data.models.length+' '+(data.kind||'text')+' models · '+providerLabel(data.provider):'No models returned. Enter a model ID.')
   }else if(b.id==='savePrefs'){
    const payload=collect(),previous=state
    box.inert=true
    message('Saving…')
    state=await (await api('settings','PUT',new Blob([JSON.stringify(payload)],{type:'application/json'}))).json()
    const forget=name=>{for(const kind of ['text','image'])catalogs.delete(name+':'+kind)}
    for(const name in payload.keys)forget(name)
    for(const name in payload.endpoints)if(payload.endpoints[name]!==previous.profiles[name].base)forget(name)
    box.dirty=false
    const open=[...box.querySelectorAll('details.connection[open]')].map(x=>x.id)
    render()
    for(const id of open)find('#'+id).open=true
    message('Settings saved')
    await onSaved()
   }
  }catch(error){message(error.message)}
  finally{busy=false;box.inert=false}
 }
 state=await (await api('settings')).json()
 if(!box.isConnected)return
 render()
}
