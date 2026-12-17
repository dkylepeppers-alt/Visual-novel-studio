// Server settings are intentionally separate from the browser project and its export.
const profiles={
 chatgpt:'ChatGPT · Codex CLI',claude:'Claude · Claude Code',grok:'Grok · Grok CLI',
 nano:'NanoGPT',spicy:'SpicyAPI',openai:'OpenAI API',anthropic:'Anthropic API',
 xai:'xAI API',custom_text:'Custom text API',custom_image:'Custom image API'
}
const login={chatgpt:'codex login',claude:'claude auth login',grok:'grok login'}
const textProviders=['chatgpt','claude','grok','nano','spicy','openai','anthropic','xai','custom_text']
const imageProviders=['spicy','nano','openai','xai','custom_image']
const tasks={analysis:'Manuscript analysis',prompts:'Prompt writing',references:'Reference images',scenes:'Scene illustrations'}
const kindOf=task=>['analysis','prompts'].includes(task)?'text':'image'
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const choices=(items,selected)=>items.map(id=>`<option value="${id}" ${id===selected?'selected':''}>${profiles[id]||id}</option>`).join('')
const number=(key,label,value,min,max,step=1)=>`<label>${label}<input name="${key}" type=number value="${value}" min="${min}" max="${max}" step="${step}" required></label>`
const select=(key,label,items,value)=>`<label>${label}<select name="${key}">${choices(items,value)}</select></label>`

function connection(name,profile){
 const custom=name.startsWith('custom_')
 const info=login[name]?`<p>Run <code>${login[name]}</code> in the same environment as Studio, then check the account here.</p>`:
 `${custom?`<label>HTTPS API base URL<input type=url name="${name}_base" placeholder="https://host.example/v1" value="${esc(profile.base)}"></label>
 <p>Use a trusted base URL without keys. Changing it clears the previous key.</p>`:`<p>${esc(profile.base)}</p>`}
 <p>Key source · <b>${profile.source}</b></p>
 ${profile.source==='environment'?'Change the active key in the server environment.':`<label>${profile.stored?'Replace':'Add'} API key<input type=password name="${name}_key" autocomplete="new-password" autocapitalize=off spellcheck=false placeholder="Leave blank to keep current key"></label>`}
 ${profile.stored?`<label><input type=checkbox name="${name}_delete"> Remove stored key on save</label>`:''}`
 return `<div data-profile="${name}">${info}</div>`
}
function task(name,d){
 const text=['analysis','prompts'].includes(name)
 return `<section><h3>${tasks[name]}</h3>
 ${select(name+'_provider','Provider',text?textProviders:imageProviders,d.provider)}
 <button data-load="${name}">Load models</button>
 <label>Model<select id="${name}_list" data-pick="${name}"></select></label>
 <label>Model ID<input name="${name}_model" maxlength=256 value="${esc(d.model)}" placeholder="Enter ID or choose a suggestion" autocapitalize=off spellcheck=false></label>

 <div class=prefPair>${text?
 number(name+'_temperature','Temperature',d.temperature,0,2,0.01)+number(name+'_tokens','Max output tokens',d.tokens,1,1000000):
 select(name+'_aspect','Aspect ratio',['1:1','2:3','3:2','3:4','4:3','9:16','16:9','4:5','5:4','21:9'],d.aspect)+select(name+'_resolution','Resolution',['1k','2k','3k','4k'],d.resolution)}
 </div></section>`
}
export async function showProviders(api){
 const dialog=document.createElement('dialog')
 dialog.id='providers'
 dialog.setAttribute('aria-label','Provider settings')
 const catalogs=new Map()
 let state,dirty=false,busy=false,current='nano',tab='Connections'
 const find=s=>dialog.querySelector(s)
 function render(){
  const d=state.defaults
  dialog.innerHTML=`<div class=prefBar><h2>Providers</h2><button id=leave>Close</button></div>
  <div class=prefTabs>${['Connections','Text','Images','Jobs'].map(x=>`<button data-tab="${x}">${x}</button>`).join('')}</div>
  <div class=prefScroll>
  <div data-pane=Connections>
  ${select('connection','Connection',Object.keys(profiles),current)}
  ${Object.keys(profiles).map(n=>connection(n,state.profiles[n])).join('')}
  <button id=checkConnection>Test connection</button>
  <p>Save changes first. A test checks the CLI session or fetches a model list. It sends no story or generation request.</p>
  <div id=catalog></div>
  </div>
  <div data-pane=Text><p>Load models lists text models only, or enter a model ID. CLI defaults apply when no model is specified.</p>
  ${task('analysis',d.analysis)}${task('prompts',d.prompts)}</div>
  <div data-pane=Images><p>Load models lists image models only. Use a model ID supported by your provider.</p>
  ${task('references',d.references)}${task('scenes',d.scenes)}
  <section><h3>Reference defaults</h3>
  ${select('face','Facial framing',['head and bare shoulders','head and shoulders','close-up'],d.face)}
  ${select('figure','Figure framing',['knees up','waist up','full length'],d.figure)}
  ${number('reference_limit','Maximum reference images',d.reference_limit,1,10)}</section></div>
  <div data-pane=Jobs>
  <p>Generate starts a provider request immediately. Costs are informational. Retry settings apply to status checks only.</p>
  ${number('concurrency','Concurrent jobs',d.concurrency,1,16)}
  ${number('retries','Retry limit',d.retries,0,10)}
  </div>
  <p>Defaults apply across this server. Saved API keys are encrypted on disk.</p>
  </div><div class=prefFooter><span role=status></span><button id=savePrefs class=primary>Save settings</button></div>`
  showTab(tab)
  showConnection()
  for(const name in tasks)suggest(name)
 }
 const input=name=>find('[name="'+name+'"]')
 function showTab(value){
  tab=value
  for(const pane of dialog.querySelectorAll('[data-pane]'))pane.hidden=pane.dataset.pane!==tab
  for(const b of dialog.querySelectorAll('[data-tab]'))b.setAttribute('aria-pressed',String(b.dataset.tab===tab))
  find('.prefScroll').scrollTop=0
 }
 function suggest(name){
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
 }
 function showConnection(){
  current=input('connection').value
  for(const item of dialog.querySelectorAll('[data-profile]'))item.hidden=item.dataset.profile!==current
  const catalog=find('#catalog')
  catalog.textContent=''
  for(const kind of ['text','image']){
   const data=catalogs.get(current+':'+kind)
   if(!data)continue
   const details=document.createElement('details'),summary=document.createElement('summary')
   summary.textContent=data.models.length+' '+kind+' model suggestions'
   const list=document.createElement('pre')
   list.textContent=data.models.join('\n')
   details.append(summary,list)
   if(!catalog.childNodes.length)catalog.append(data.note)
   catalog.append(details)
  }
 }
 function collect(){
  for(const field of dialog.querySelectorAll('input')){
   if(field.checkValidity())continue
   showTab(field.closest('[data-pane]').dataset.pane)
   if(field.closest('[data-profile]')){
    input('connection').value=field.closest('[data-profile]').dataset.profile
    showConnection()
   }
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
  for(const [name,task] of Object.entries(defaults)){
   if(name in tasks){
    for(const field in task){
     const el=input(name+'_'+field)
     task[field]=el.type==='number'?el.valueAsNumber:el.value.trim()
    }
   }else{
    const el=input(name)
    defaults[name]=el.type==='number'?el.valueAsNumber:el.value
   }
  }
  return {revision:state.revision,defaults,keys,endpoints}
 }
 function message(value){find('[role=status]').textContent=value}
 function close(){
  if(!busy&&(!dirty||confirm('Discard unsaved provider settings?')))dialog.close()
 }
 dialog.oncancel=e=>{e.preventDefault();close()}
 const closed=new Promise(resolve=>{dialog.onclose=()=>{dialog.remove();resolve()}})
 dialog.oninput=e=>{
  if(e.target.name==='connection')return
  if(e.target.name?.endsWith('_model')){
   const picker=find('#'+e.target.name.split('_')[0]+'_list')
   picker.value=e.target.value
   if(picker.selectedIndex<0)picker.selectedIndex=0
  }
  dirty=true
  message('Unsaved changes')
 }
 dialog.onchange=e=>{
  if(e.target.dataset.pick){
   input(e.target.dataset.pick+'_model').value=e.target.value
   dirty=true
   message('Unsaved changes')
   return
  }
  const name=e.target.name
  if(name==='connection'){showConnection();message(dirty?'Unsaved changes':'');return}
  if(name?.endsWith('_provider')){
   const task=name.split('_')[0]
   input(task+'_model').value=''
   suggest(task)
  }
 }
 dialog.onclick=async e=>{
  const b=e.target.closest('button')
  if(!b||busy)return
  if(b.id==='leave')return close()
  if(b.dataset.tab)return showTab(b.dataset.tab)
  try{
   busy=true
   if(b.id==='checkConnection'||b.dataset.load){
    const provider=b.dataset.load?input(b.dataset.load+'_provider').value:current
    const base=input(provider+'_base')
    if(input(provider+'_key')?.value||input(provider+'_delete')?.checked||
       (base&&base.value.trim()!==state.profiles[provider].base))
     throw Error('Save connection changes first.')
    message('Checking…')
    const kind=b.dataset.load?'&kind='+kindOf(b.dataset.load):''
    const data=await (await api('settings/'+provider+'/models?revision='+state.revision+kind,'POST')).json()
    catalogs.set(data.provider+':'+data.kind,data)
    showConnection()
    for(const name in tasks)suggest(name)
    message(data.models.length?data.models.length+' '+data.kind+' models · '+profiles[data.provider]:'No '+data.kind+' models returned. Enter a model ID.')
   }else if(b.id==='savePrefs'){
    const payload=collect(),previous=state
    find('.prefScroll').inert=true
    message('Saving…')
    state=await (await api('settings','PUT',new Blob([JSON.stringify(payload)],{type:'application/json'}))).json()
    const forget=name=>{for(const kind of ['text','image'])catalogs.delete(name+':'+kind)}
    for(const name in payload.keys)forget(name)
    for(const name in payload.endpoints)if(payload.endpoints[name]!==previous.profiles[name].base)forget(name)
    dirty=false
    render()
    message('Settings saved')
   }
  }catch(error){message(error.message)}
  finally{busy=false;find('.prefScroll').inert=false}
 }
 state=await (await api('settings')).json()
 render()
 document.body.append(dialog)
 dialog.showModal()
 return closed
}
