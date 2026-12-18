// Transcripts live on the local server. Keep only the current selection in this tab.
const current = new Map()
export function panel(p, index, link, settings, btn, esc){
 if(!settings)return '<p>Open the local server link to use Assistant.</p>'
 if(!link)return '<p>Save this project to disk first.</p>'+btn('go','Settings','Settings')
 const profile=settings.defaults.analysis
 return `<section id=assistant>
 <p>Text only · ${esc(profile.provider)} · ${esc(profile.model||'default model')} · disk revision ${link.revision}</p>
 <label>Conversation<select id=chatThread></select></label>
 <div class=row>${btn('chatNew','New conversation')}${btn('chatDelete','Delete conversation')}</div>
 <div id=chatLog></div>
 <label>Mode<select id=chatMode><option>Ask</option><option>Review</option><option>Agent</option></select></label>
 <p>Ask reads. Review previews edits. Agent saves eligible prompt, note and shot brief changes immediately. No renders.</p>
 <details><summary>Frame scope · <span id=chatCount></span></summary>
 <div class=row>${btn('chatAll','All frames')}${btn('chatNone','Clear')}</div>
 ${p.frames.map((f,i)=>`<label><input type=checkbox data-scope value="${i}" ${i===index?'checked':''}> ${esc(f.id)} · ${esc(f.title)}</label>`).join('')}
 </details>
 <label><input type=checkbox id=chatMissing> Only frames without masters</label>
 <label>Request<textarea id=chatText rows=4 maxlength=6000 placeholder="Check continuity across these frames"></textarea></label>
 <p>Send shares selected frame text, source lines, bindings and matching conversation context with the analysis profile. Up to four model calls.</p>
 <div class=row>${btn('chatSend','Send','','primary')}${btn('chatRefresh','Refresh')}</div>
 <p role=status id=chatStatus></p>
 <details><summary>Reference use · local lookup</summary>
 <label>Reference<select id=chatAsset>${p.assets.map((a,i)=>`<option value="${i}">${esc(a.label||a.id)}</option>`).join('')}</select></label>
 ${btn('chatFind','Find in selected frames')}<div id=chatMatches></div></details></section>`
}

export function scope(p){
 return [...document.querySelectorAll('[data-scope]:checked')].map(x=>p.frames[+x.value])
  .filter(f=>!document.querySelector('#chatMissing').checked||!f.master)
}

export function mount(p,link,api,btn,esc){
 const box=document.querySelector('#assistant')
 if(!box)return
 const $=s=>box.querySelector(s),thread=$('#chatThread')
 const path='projects/'+link.id+'/assistant'
 const choose=id=>{current.set(link.id,id);thread.value=id}
 const count=()=>{$('#chatCount').textContent=scope(p).length+' selected'}
 count()
 box.onchange=e=>{
  count()
  if(e.target===thread){choose(thread.value);render()}
 }
 let rows=[]
 function render(){
  const messages=rows.filter(r=>r.thread===thread.value).reverse()
  $('#chatLog').innerHTML=messages.map(r=>{
   const pending=r.state==='ready'&&r.mode==='Review'&&r.edits?.length&&r.revision===link.revision
   const costs=r.usage.map(x=>x.cost)
   const cost=costs.length&&costs.every(x=>x!=null)?'$'+costs.reduce((s,x)=>s+Number(x),0):'cost unknown'
   const tokens=r.usage.every(x=>x.tokens!=null)&&r.usage.length?r.usage.reduce((s,x)=>s+x.tokens,0)+' tokens':'tokens unknown'
   return `<article data-turn="${esc(r.run)}"><small>${esc(r.mode)} · v${r.revision} · ${esc(r.state)} · ${r.usage.length} calls · ${tokens} · ${cost}</small>
    <p><b>${esc(r.message)}</b></p><p style="white-space:pre-wrap">${esc(r.answer||r.progress||'Working…')}</p>
    <details><summary>Scope · ${r.ids.length} frames</summary>${esc(r.ids.join(', '))}</details>
    ${(r.applied||r.edits||[]).map((x,i)=>`<section><label>${pending&&!x.blocked?`<input type=checkbox value="${i}" data-accept>`:''}
     ${esc(x.id)} · ${esc(x.field)} ${esc(x.blocked)}</label><p>${esc(x.reason)}</p>
     <p>Before · ${esc(x.before)}</p><p>After · ${esc(x.after)}</p></section>`).join('')}
    ${pending?btn('chatApply','Apply selected',r.run):''}
    ${r.state==='applied'?btn('chatUndo','Undo edits',r.run):''}
    ${r.state==='running'?btn('chatStop','Stop',r.run):''}</article>`
  }).join('')||'<p>New conversation</p>'
 }
 async function refresh(){
  rows=await (await api(path)).json()
  if(!box.isConnected)return
  const id=current.get(link.id)||rows[0]?.thread||crypto.randomUUID()
  const choices=new Map(rows.map(r=>[r.thread,r.message.slice(0,48)]))
  if(!choices.has(id))choices.set(id,'New conversation')
  thread.replaceChildren(...[...choices].map(([k,v])=>new Option(v,k)))
  choose(id)
  render()
 }
 box.refresh=refresh
 box.newChat=()=>{current.set(link.id,crypto.randomUUID());return refresh()}
 box.querySelector('[data-act=chatSend]').disabled=true
 refresh().then(()=>{box.querySelector('[data-act=chatSend]').disabled=false}).catch(e=>$('#chatStatus').textContent=e.message)
}
