const $=s=>document.querySelector(s)
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const btn=(action,label,id='',cls='')=>`<button class="${cls}" data-act="${action}" data-id="${esc(id)}">${esc(label)}</button>`
const file=(action,label,accept='image/png,image/jpeg,image/webp')=>`<label class=file>${label}<input type=file data-file="${action}" accept="${accept}"></label>`
const uid=()=>crypto.randomUUID()
const views=['Library','Reader','Storyboard','Scenes','References','Queue','History','Diagnostics','Settings']
let db,p,view='Library',idx=0,books=[],timer,busy=false,dirty=false
function toast(message){
 const el=$('output')
 el.hidden=false;el.textContent=message;clearTimeout(timer)
 timer=setTimeout(()=>el.hidden=true,4600)
}
function request(r){return new Promise((resolve,reject)=>{
 r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)
})}
async function open(){
 const r=indexedDB.open('vn-studio-v1',1)
 r.onupgradeneeded=()=>r.result.createObjectStore('projects',{keyPath:'key'})
 db=await request(r)
 await library()
 if('serviceWorker' in navigator)navigator.serviceWorker.register('./sw.js').catch(()=>toast('Offline installation unavailable'))
}
async function library(){
 books=await request(db.transaction('projects').objectStore('projects').getAll())
 p=null;idx=0;view='Library';draw()
}
function check(q){
 if(q.format!=='vns/1'||typeof q.manuscript!=='string'||typeof q.title!=='string')throw Error('Expected a Studio project')
 for(const items of [q.assets,q.frames]){
  if(!Array.isArray(items)||items.some(x=>!x.id||typeof x.id!=='string')||new Set(items.map(x=>x.id)).size!==items.length)throw Error('Missing or duplicate IDs')
 }
 for(const f of q.frames){
  f.takes??=[];f.prompt??='';f.notes??='';if(typeof f.prompt!=='string'||typeof f.notes!=='string'||!Array.isArray(f.inputs)||!Array.isArray(f.takes)||!Array.isArray(f.source_lines)||f.inputs.some(i=>typeof i.asset!=='string')||f.takes.some(t=>!t.image))throw Error('Invalid frame '+f.id)
 }
 if(!Array.isArray(q.queue))throw Error('Invalid queue')
}
async function save(q){
 check(q)
 const tx=db.transaction('projects','readwrite'),s=tx.objectStore('projects')
 const done=new Promise((ok,fail)=>{tx.oncomplete=ok;tx.onabort=()=>fail(tx.error||Error('Storage full'))})
 const old=await request(s.get(q.key))
 if((old?.rev??0)!==q.rev)throw Error('Changed in another tab. Reload before saving.')
 q.rev++;s.put(q);await done;p=q;dirty=false;toast('Saved on this device')
}
function photo(a,alt='No image yet'){
 if(typeof a?.src==='string'&&/^data:image\/(png|jpeg|webp|svg\+xml);base64,[\w+/=]+$/.test(a.src))
  return `<img class=shot loading=lazy alt="${esc(alt)}" src="${a.src}">`
 if(/^[\w-]+$/.test(a?.drive||''))return `<a class=empty href="https://drive.google.com/file/d/${a.drive}/view" rel=noreferrer target=_blank>Open in Drive</a>`
 return '<div class=empty>'+esc(alt)+'</div>'
}
function refs(f){return '<div class=strip>'+f.inputs.map(i=>{
 const a=p.assets.find(a=>a.id===i.asset)
 return `<figure>${photo(a,i.asset)}<figcaption>@image${esc(i.slot)} · ${esc(i.role)}<br>${esc(a?.label||i.asset)}</figcaption></figure>`
}).join('')+'</div>'}
function label(f){return esc(f.id)+' · '+esc(f.title)}
function card(f){
 return `<article><small>${f.master?'Rendered':'Missing image'} · ${esc(f.id)}</small>${photo(f.master)}<h2>${esc(f.title)}</h2>${refs(f)}<div class=row>${btn('edit','Edit scene',f.id)}${btn('read','Read',f.id)}${btn('history','Takes',f.id)}</div></article>`
}
function problems(f){
 let out=[]
 if(!f.master)out.push('Missing master')
 if(!f.prompt?.trim())out.push('Empty prompt')
 if(f.sync_warning)out.push('Review bindings')
 const tags=new Set(Array.from((f.prompt||'').matchAll(/@image(\d+)/g),x=>+x[1]))
 if(tags.size!==f.inputs.length||f.inputs.some((i,j)=>i.slot!==j+1||!tags.has(i.slot)))out.push('Check @image order')
 if(f.inputs.some(i=>/expression|gaze|eyeline/i.test(i.role)))out.push('Describe expression in text')
 if(f.inputs.some(i=>!p.assets.some(a=>a.id===i.asset&&(a.src||a.drive))))out.push('Unresolved references')
 if(f.inputs.length>10)out.push('More than ten references')
 return out
}
function reader(){
 const lines=p.manuscript.split(/\r?\n/),chars=Array.from(p.manuscript.replaceAll('\r\n','\n'))
 let offset=0,html=''
 for(const f of p.frames){
  const [line,col]=f.insert_after||[f.source_lines[1],null]
  const prefix=p.numbered?(lines[line-1]?.match(/^\s*\d+\s*\|/)?.[0]||''):''
  const pos=lines.slice(0,line-1).reduce((n,l)=>n+Array.from(l).length+1,0)+(col==null?Array.from(lines[line-1]||'').length:col+prefix.length)
  const end=Math.max(offset,Math.min(pos,chars.length))
  html+='<div class=prose>'+esc(chars.slice(offset,end).join(''))+'</div>'+card(f);offset=end
 }
 return '<div class=reader>'+html+'<div class=prose>'+esc(chars.slice(offset).join(''))+'</div></div>'
}
function inputs(f){
 return f.inputs.map((i,j)=>`<div class=row><b>@image${j+1} · ${esc(i.asset)}</b> ${esc(i.role)} ${btn('unbind','Remove',j)}</div>`).join('')+
 '<select id=asset>'+p.assets.map(a=>`<option value="${esc(a.id)}">${esc(a.label||a.id)}</option>`).join('')+'</select><div class=row><select id=role>'+['Identity','Wardrobe','Location','Prop','Pose','Proportions','Lighting'].map(x=>'<option>'+x+'</option>').join('')+'</select>'+btn('bind','Add reference')+'</div>'
}
function scene(f){
 const [a,b]=f.source_lines
 return `<section><small>Manuscript · lines ${esc(a)}–${esc(b)}</small><div class=prose>${esc(p.manuscript.split(/\r?\n/).slice(a-1,b).join('\n'))}</div>
 ${photo(f.master)}${refs(f)}<label>Scene title<input id=title value="${esc(f.title)}"></label>
 <label>Prompt · describe each visible face’s expression<textarea id=prompt>${esc(f.prompt)}</textarea></label>
 <label>Notes<textarea id=notes>${esc(f.notes)}</textarea></label>
 <label>New take · optional, up to 25 MB<input type=file id=image accept="image/png,image/jpeg,image/webp"></label>
 <div class=row>${btn('save','Save scene','','primary')}${btn('copy','Copy prompt')}${btn('queue','Save & queue')}</div>
 <p>First take becomes the master. Later takes stay unselected until you choose one in History.</p></section>
 <section><h2>Reference order</h2>Adding or removing a reference saves the current edits. Update prompt tags to match.${inputs(f)}</section>`
}
function draw(){
 const f=p?.frames[idx]
 $('header span').textContent=p?'Local · v'+p.rev:'Local library'
 $('nav').innerHTML=(p?views:['Library']).map(v=>btn('go',v,v)).join('')
 const active=$('nav button[data-id="'+view+'"]');active.setAttribute('aria-current','true');active.scrollIntoView({block:'nearest',inline:'nearest'})
 let html=p?`<small>${esc(p.title)} / ${p.frames.filter(x=>x.master).length} of ${p.frames.length} rendered</small><h1>${view}</h1>`:'<small>Private workspace</small><h1>Your library</h1>'
 if(!p)html+=`<div class=row>${btn('new','New story','','primary')}${btn('demo','Try demo')}${file('import','Import JSON','.json')}</div>
 <p>Projects stay in this browser. Export a backup before clearing site data.</p>
 <div class=grid>${books.map(b=>`<article>${photo(b.frames.find(x=>x.master)?.master,'Draft')}<h2>${esc(b.title)}</h2><small>${b.frames.length} scenes</small><progress value="${b.frames.filter(x=>x.master).length}" max="${b.frames.length||1}"></progress><div class=row>${btn('open','Open story',b.key)}</div></article>`).join('')}</div>
 <section id=create hidden><h2>Start a manuscript</h2><label>Title<input id=name></label><label>Paste manuscript or load UTF-8 text<textarea id=story></textarea></label><div class=row>${file('text','Load text','.txt,.md')}${btn('create','Plan scenes','','primary')}</div>One draft per nonempty line. Split or group passages before creating.</section>`
 if(view==='Reader')html+=reader()
 if(view==='Storyboard')html+='<div class=grid>'+p.frames.map((x,i)=>card(x).replace('</article>',`<div class=row>${i?btn('up','Move earlier',x.id):''}${i<p.frames.length-1?btn('down','Move later',x.id):''}</div></article>`)).join('')+'</div>'
 if(['Scenes','History'].includes(view)){
  html+='<select aria-label="Choose frame" id=choose>'+p.frames.map((x,i)=>`<option value="${i}" ${idx===i?'selected':''}>${label(x)}</option>`).join('')+'</select>'
  if(!f)html+='No scenes yet. Create a story from the library.'
  else if(view==='Scenes')html+=scene(f)
  else html+='<div class=grid>'+f.takes.map((t,i)=>`<article>${photo(t.image)}<h3>${esc(t.version)}</h3>${f.selected===t.version?'Selected':btn('select','Select master',i)} ${btn('approve','Record approval',i)}<p>${esc(t.approvedAt)}</p></article>`).join('')+'</div>'+(f.takes.length?'':'No recorded takes.')
 }
 if(view==='References')html+='<section><label>Reference name<input id=refname></label>'+file('reference','Add image')+'</section><div class=grid>'+p.assets.map(a=>`<article>${photo(a)}<h3>${esc(a.label||a.id)}</h3>Used in ${p.frames.filter(x=>x.inputs.some(i=>i.asset===a.id)).map(x=>esc(x.id)).join(', ')||'no scenes'}</article>`).join('')+'</div>'
 if(view==='Queue')html+=`<p>${esc(p.provider)} · Local planning only. Export the project and use the CLI to request a quote or render. Adding scenes never incurs a charge.</p><div class=row>${btn('missing','Queue missing')}${btn('export','Export project')}</div>`+p.frames.filter(x=>p.queue.includes(x.id)).map(x=>`<article>${label(x)}<p>${problems(x).join(' · ')}</p><div class=row>${btn('edit','Review',x.id)}${btn('remove','Remove',x.id)}</div></article>`).join('')
 if(view==='Diagnostics')html+=p.frames.map(x=>problems(x).length?'<p>'+btn('edit',x.id,x.id)+' '+problems(x).join(' · ')+'</p>':'').join('')||'No issues detected.'
 if(view==='Settings')html+=`<section><label>Render preference<select id=provider>${['SpicyAPI','NanoGPT','Custom','Manual'].map(v=>`<option ${p.provider===v?'selected':''}>${v}</option>`).join('')}</select></label><p>Keep credentials outside the browser. Use the companion tools to transfer snapshots to private Git or Drive.</p>${btn('export','Export project','','primary')}</section>`
 $('main').innerHTML=html
}
async function imageData(blob){
 if(!['image/png','image/jpeg','image/webp'].includes(blob.type)||blob.size>25000000)throw Error('Use PNG, JPEG or WebP up to 25 MB')
 const bitmap=await createImageBitmap(blob);bitmap.close()
 const reader=new FileReader()
 const src=await new Promise((ok,fail)=>{reader.onload=()=>ok(reader.result);reader.onerror=()=>fail(reader.error);reader.readAsDataURL(blob)})
 const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')
 return {src,sha256,bytes:blob.size}
}
async function install(q){
 if(Array.isArray(q))q={format:'vns/1',title:'Imported manifest',manuscript:'',assets:[],frames:q,queue:[],provider:'SpicyAPI'}
 q.key=uid();q.rev=0
 await save(q);view='Storyboard';idx=0
}
async function act(action,id,blob){
 if(action==='text'){$('#story').value=await blob.text();return}
 if(action==='new'){$('#create').hidden=false;$('#name').focus();return}
 if(action==='copy'){await navigator.clipboard.writeText($('#prompt').value);toast('Copied');return}
 if(action==='export'){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([JSON.stringify(p)],{type:'application/json'}));link.download='project.studio.json';link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);return
 }
 const q=structuredClone(p),f=q?.frames[idx]
 if(['save','queue','bind','unbind'].includes(action)){
  const prompt=$('#prompt').value,notes=$('#notes').value
  if(prompt!==f.prompt||notes!==f.notes)(f.revisions??=[]).push({prompt:f.prompt,notes:f.notes,date:new Date().toISOString()})
  Object.assign(f,{title:$('#title').value,prompt,notes})
  const upload=$('#image').files[0]
  if(upload){
   const image=await imageData(upload)
   if(!f.takes.some(t=>t.image.sha256===image.sha256)){
    let n=1;while(f.takes.some(t=>t.version==='v'+n))n++
    const version='v'+n
    f.takes.push({version,image})
    if(!f.master){f.master=image;f.selected=version;q.queue=q.queue.filter(k=>k!==f.id)}
   }
  }
  if(action==='bind'){
   const asset=$('#asset').value
   if(!asset||f.inputs.some(i=>i.asset===asset))throw Error('Choose an unused reference')
   f.inputs.push({asset,slot:f.inputs.length+1,role:$('#role').value})
  }
  if(action==='unbind'){f.inputs.splice(+id,1);f.inputs.forEach((i,j)=>i.slot=j+1)}
  if(action==='queue'&&!q.queue.includes(f.id))q.queue.push(f.id)
  await save(q)
  if(action==='queue')view='Queue'
 }else{
  if(dirty&&!confirm('Discard unsaved scene changes?')){if($('#choose'))$('#choose').value=idx;return}
  dirty=false
  if(action==='go'){if(id==='Library')return library();view=id}
  if(action==='open'){p=books.find(b=>b.key===id);view='Reader'}
  if(action==='demo')await install(await (await fetch('./example.json')).json())
  if(action==='import')await install(JSON.parse(await blob.text()))
  if(action==='create'){
   const story=await (await fetch('./blank.json')).json()
   story.title=$('#name').value.trim()||story.title;story.manuscript=$('#story').value
   story.manuscript.split(/\r?\n/).forEach((line,i)=>{
    if(line.trim())story.frames.push({id:'F'+String(story.frames.length+1).padStart(3,'0'),source_lines:[i+1,i+1],title:line.slice(0,48),inputs:[],master:null,takes:[],prompt:'',notes:''})
   })
   if(!story.frames.length)throw Error('Enter a manuscript')
   await install(story)
  }
  if(action==='reference'){
   q.assets.push({id:'R'+uid(),label:$('#refname').value||blob.name,...await imageData(blob)})
   await save(q)
  }
  if(['edit','history','read'].includes(action)){
   idx=p.frames.findIndex(x=>x.id===id);view={edit:'Scenes',history:'History',read:'Reader'}[action]
  }
  if(action==='choose')idx=+id
  if(action==='provider'){q.provider=id;await save(q)}
  if(action==='remove'||action==='missing'){
   q.queue=action==='remove'?q.queue.filter(k=>k!==id):q.frames.filter(x=>!x.master||q.queue.includes(x.id)).map(x=>x.id)
   await save(q)
  }
  if(action==='select'||action==='approve'){
   const t=f.takes[+id],date=new Date().toISOString()
   if(action==='approve'){
    if(!confirm('Record your approval of '+f.id+' '+t.version+'?'))return
    t.approvedAt=date
   }else{f.master=t.image;f.selected=t.version}
   ;(f.decisions??=[]).push({action,version:t.version,date})
   await save(q)
  }
  if(['up','down'].includes(action)){
   const i=q.frames.findIndex(x=>x.id===id),j=i+(action==='up'?-1:1)
   if(q.frames[i].source_lines[0]!==q.frames[j].source_lines[0]&&!confirm('Move the illustration and swap manuscript anchors with its neighbor?'))return
   for(const field of ['source_lines','insert_after','order'])[q.frames[i][field],q.frames[j][field]]=[q.frames[j][field],q.frames[i][field]]
   ;[q.frames[i],q.frames[j]]=[q.frames[j],q.frames[i]]
   await save(q)
  }
 }
 draw()
 if(action==='read')document.querySelectorAll('.reader article')[idx].scrollIntoView({block:'center'})
 else if(['go','edit','open','history','queue','choose'].includes(action))scrollTo(0,0)
}
async function run(...args){
 if(busy)return
 busy=true
 try{await act(...args)}catch(e){toast(e.message||'Save failed. Retry.')}finally{busy=false}
}
document.onclick=e=>{const b=e.target.closest('[data-act]');if(b)run(b.dataset.act,b.dataset.id)}
document.oninput=e=>{if(['title','prompt','notes','image'].includes(e.target.id))dirty=true}
document.onchange=e=>{
 const t=e.target
 if(t.dataset.file&&t.files[0])run(t.dataset.file,'',t.files[0])
 if(['choose','provider'].includes(t.id))run(t.id,t.value)
}
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=true}}
open().catch(e=>toast(e.message))
