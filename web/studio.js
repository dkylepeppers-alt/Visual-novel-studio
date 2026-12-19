import * as assistant from './assistant.js'
import * as external from './external.js'
import * as reading from './reader.js'
import {compare as compareMap,images,allFrames,manifest,portable,report} from './integrity.js'
import * as engine from './analysis.js'
import {combine,normalizeLines,readSources,revise,structure} from './manuscript.js'
import * as production from './production.js'
import * as review from './review.js'
import * as S from './storyboard.js'
import * as planner from './planner.js'
let sources=[]
import {batchRequest,estimate,generateButton,monitor,receipts,submit,submitDraft,submitReference} from './generation.js'
import * as ref from './references.js'
import * as SC from './scenes.js'
import {mountProviders,focusConnection,unsaved,discardProviders} from './providers.js'
import {navigation,compare,previewImage,onSceneSwipe,themeChoice} from './workspace.js'
const $=s=>document.querySelector(s)
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const btn=(action,label,id='',cls='')=>`<button class="${cls}" data-act="${action}" data-id="${esc(id)}">${esc(label)}</button>`
const file=(action,label,accept='image/png,image/jpeg,image/webp')=>`<label class=file>${label}<input type=file ${['text','import'].includes(action)?'multiple':''} data-file="${action}" accept="${accept}"></label>`
const uid=()=>crypto.randomUUID()
let db,p,view='Library',idx=0,books=[],timer,dirty=false
// Story and Assets sections, the record status filter and a citation to highlight.
// Assets opens on Reference images until a project has production records.
const sub={Story:'Manuscript',Assets:null}
let recordFilter='all',focus=null
// Phase 4. The bundled rules resource and the planner screen state. Proposals stay out of p.frames until applied.
let rules=null,planState=null
// Phase 6. Editor panels left open, drafts waiting for Use draft, continuity notes and the open structural edit.
const panels=new Set(['References','Prompt','Render']),drafts=new Map(),continuityNote=new Map()
let struct=null
// Frame IDs repeat across stories, so drafts and notes are keyed by project and frame.
const sceneKey=id=>JSON.stringify([p.key,id])
const workKey=id=>'vns-work-'+sceneKey(id)
function offlineMerge(ids){
 if(server)return []
 if(!localStorage.getItem('vns-local-'+p.key)||ids.some(id=>localStorage.getItem(workKey(id))))
  return ['Reconnect to the local server to check outstanding jobs before merging.']
 return []
}
// The launch secret stays in this tab, outside IndexedDB and project exports.
let server=null,settings=null
function diskLink(project=p){
 if(!server)return null
 return JSON.parse(localStorage.getItem('vns.disk.'+server.library+'.'+project.key)||sessionStorage.getItem('vns.disk.'+project.key)||'null')
}
function linkDisk(link,project=p){
 localStorage.setItem('vns.disk.'+server.library+'.'+project.key,JSON.stringify(link))
 sessionStorage.removeItem('vns.disk.'+project.key)
}
function launchToken(){
 if(!['127.0.0.1','localhost'].includes(location.hostname))return
 const token=new URLSearchParams(location.hash.slice(1)).get('studio')
 if(token){
  history.replaceState(null,'',location.pathname+location.search)
  sessionStorage.setItem('studioToken',token)
 }
 return sessionStorage.getItem('studioToken')
}
const token=launchToken()
window.addEventListener('hashchange',()=>{
 if(location.hash.startsWith('#studio='))location.reload()
})
async function api(path,method='GET',body){
 const response=await fetch('/api/'+path,{method,body,cache:'no-store',redirect:'error',
  headers:{Authorization:'Bearer '+token}})
 if(!response.ok){
  const error=await response.json().catch(()=>null)
  throw Error(typeof error?.detail==='string'?error.detail:'Request failed. Check the local server.')
 }
 return response
}
// Phase 1B. Reserve every image the revision needs, upload only those the server lacks, then publish.
async function diskSave(fork){
 if(!fork&&pendingDisk(p))throw Error('Finish pending verification in Library or reopen the published copy.')
 const link=!fork&&diskLink()
 const pack=await exported(true)
 const saved=await publish(link,pack)
 linkDisk(saved)
 draw()
 showReport('Check export',pack.verification)
 toast('Saved to disk · revision '+saved.revision)
 await scanChanges()
}
async function publish(link,{blob,media},ticket='',incoming=[]){
 const key=link?link.id:uid()
 if(blob.size>server.limit)throw Error('Over the disk snapshot limit. Use Export project.')
 let token=''
 if(media.size){
  const items=await Promise.all([...media].map(async([sha256,bytes])=>({sha256,bytes:bytes??(await request(db.transaction('media').objectStore('media').get(sha256)))?.blob.size})))
  if(items.some(i=>!i.bytes))throw Error('Some images are still downloading. Try again shortly.')
  const reserved=await (await api('projects/'+key+'/media/missing','POST',json({media:items}))).json()
  token=reserved.token
  for(const [i,sha256] of reserved.missing.entries()){
   toast('Uploading images · '+(i+1)+' of '+reserved.missing.length)
   const rec=incoming.find(x=>x.sha256===sha256)||await request(db.transaction('media').objectStore('media').get(sha256))
   if(!rec)throw Error('An image is not on this device yet. Open the project again and wait for its images.')
   await api('projects/'+key+'/media/'+sha256+'?token='+token,'PUT',rec.blob)
  }
 }
 const auth=token?'token='+token:''
 const response=link?await api('projects/'+link.id+(ticket?'/external/'+ticket:'')+'?revision='+link.revision+(auth&&'&'+auth),'PUT',blob)
                    :await api('projects?staging='+key+(auth&&'&'+auth),'POST',blob)
 return response.json()
}
const pendingKey=q=>'vns.pending.'+server.library+'.'+q.key
const pendingDisk=q=>JSON.parse(localStorage.getItem(pendingKey(q))||'null')
function migrationList(){
 const box=$('#migration')
 box.innerHTML=books.map((q,i)=>`<article><label><input type=checkbox value="${i}"> ${esc(q.title)}</label>
  <p>${external.summary(q,images)}</p><b>${pendingDisk(q)?'Published · '+esc(pendingDisk(q).id):diskLink(q)?'Save revision':'New disk project'}</b>
  <p data-result></p></article>`).join('')+btn('previewMove','Preview')+'<span id=moveReady></span>'
 box.onchange=()=>{$('#moveReady').replaceChildren()}
}
async function migrateSelection(move){
 const box=$('#migration')
 const selected=[...box.querySelectorAll('input:checked')]
 if(!selected.length)throw Error('Select at least one project.')
 if(move&&!$('#moveReady button'))throw Error('Preview your selection first.')
 $('#moveReady').replaceChildren()
 box.querySelectorAll('input').forEach(input=>input.disabled=true)
 try{
  for(const input of selected){
   const q=books[+input.value],result=input.closest('article').querySelector('[data-result]')
   try{
    const link=diskLink(q),pending=pendingDisk(q)
    if(pending?.external)throw Error('Reopen the published disk copy from Settings.')
    if(pending&&pending.rev!==q.rev)throw Error('Browser changed. Open disk copy '+pending.id+' separately.')
    if(move&&input.dataset.link!==JSON.stringify(link))throw Error('Link changed. Preview again.')
    result.textContent=move?'Verifying disk copy…':'Checking images…'
    await hydrate(images(q))
    const pack=await exported(true,q)
    if(!pack.verification.ok)throw Error(pack.verification.source+' · '+pack.verification.integrity)
    if(!move){
     input.dataset.link=JSON.stringify(link)
     result.textContent=pending?'Retry verification · '+pending.id:'Ready · '+pack.media.size+' local images · '+pack.blob.size+' snapshot bytes'
     continue
    }
    const saved=pending?.saved||await publish(link,pack)
    if(!pending)localStorage.setItem(pendingKey(q),JSON.stringify({saved,id:saved.id,rev:q.rev}))
    for(const sha of pack.media.keys()){
     const bytes=await (await api('projects/'+saved.id+'/media/'+sha)).blob()
     if(await digest(bytes)!==sha)throw Error('Disk image mismatch · '+saved.id)
    }
    const response=await api('projects/'+saved.id)
    const disk=await response.json(),restored=await prepare(disk,[])
    const expected=await manifest(q)
    const verified=report(expected,restored.parsed,await manifest(restored.q))
    if(Number(response.headers.get('X-Studio-Revision'))!==saved.revision||!verified.ok||
       compareMap(disk.verification,expected).length||String(external.counts(q,images))!==String(external.counts(disk,images)))
     throw Error('Disk verification mismatch · '+saved.id+' · '+verified.source)
    linkDisk(saved,q)
    localStorage.removeItem(pendingKey(q))
    input.checked=false
    input.closest('article').querySelector('b').textContent='Save revision'
    result.textContent='Verified · revision '+saved.revision+' · '+saved.id.slice(0,8)
   }catch(e){result.textContent='Skipped · '+e.message}
  }
  if(!move)$('#moveReady').innerHTML=btn('moveSelected','Move selected','','primary')
 }finally{box.querySelectorAll('input').forEach(input=>input.disabled=false)}
}

let reviewed=null
const mergeDrafts=new Map()
const draftKey=(link,item)=>JSON.stringify([link.id,item.path,item.digest])
async function scanChanges(show=false,full=false){
 const project=p,link=project&&diskLink(project)
 if(!link||!server)return
 const list=await (await api('projects/'+link.id+'/external'+(full?'?full=true':''))).json()
 if(project!==p)return
 $('#changesNotice')?.remove()
 if(list.changes.length&&view!=='Settings'){
  $('main').insertAdjacentHTML('afterbegin','<aside id=changesNotice>'+btn('reviewExternal','External changes · '+list.changes.length)+'</aside>')
 }
 const box=$('#externalReview')
 if(!box)return
 box.innerHTML=list.changes.length?btn('reviewExternal','Review')+' '+list.changes.length+' external changes':'No external changes.'
 if(!show)return
 reviewed={...list,key:p.key,rev:p.rev,id:link.id}
 box.innerHTML=list.changes.map(item=>external.reviewCard(item,btn,esc)).join('')||'No external changes.'
 // Only text survives a refresh. A new comparison always needs a new decision.
 for(const item of list.changes){
  const draft=mergeDrafts.get(draftKey(link,item))
  if(!draft||!item.ticket)continue
  const card=box.querySelector('[data-id="'+item.ticket+'"]').closest('article')
  card.querySelectorAll('textarea').forEach((area,i)=>{
   area.value=draft[Object.keys(item.file)[i]]??area.value
  })
 }
 box.oninput=e=>{
  if(!e.target.matches('textarea'))return
  const card=e.target.closest('article')
  const item=list.changes.find(x=>x.ticket===card.querySelector('[data-act=applyExternal]').dataset.id)
  const draft=Object.fromEntries(Object.keys(item.file).map((key,i)=>[key,card.querySelector('[data-edit="'+i+'"]').value]))
  mergeDrafts.set(draftKey(link,item),draft)
 }
 box.onchange=e=>{
  if(e.target.tagName==='SELECT')for(const label of e.target.closest('article').querySelectorAll('label'))label.hidden=e.target.value!=='edit'
 }
}
async function previewTake(ticket){
 const link=diskLink(),item=reviewed?.changes.find(x=>x.ticket===ticket&&x.kind==='take')
 if(!item||reviewed.id!==link.id)throw Error('Review again.')
 const blob=await (await api('projects/'+link.id+'/external/'+ticket)).blob()
 if(!RASTER.has(blob.type)||await digest(blob)!==item.digest)throw Error('Image changed. Review again.')
 const img=document.createElement('img')
 img.alt='Incoming take'
 img.style.maxWidth='100%'
 img.src=URL.createObjectURL(blob)
 try{await img.decode()}finally{URL.revokeObjectURL(img.src)}
 $('#externalReview [data-id="'+ticket+'"][data-act=previewTake]').replaceWith(img)
}
async function applyExternal(ticket){
 if(pendingDisk(p))throw Error('Resolve the pending disk save first.')
 const link=diskLink(),item=reviewed?.changes.find(x=>x.ticket===ticket)
 const card=$('#externalReview [data-id="'+ticket+'"]')?.closest('article')
 if(!item||!card||reviewed.rev!==p.rev||reviewed.key!==p.key||link.id!==reviewed.id||link.revision!==reviewed.revision)
  throw Error('Project changed. Reopen and review again.')
 const choice=card.querySelector('select').value
 if(!choice)throw Error('Choose a resolution.')
 const path='projects/'+link.id+'/external/'+ticket
 const q=structuredClone(p),media=[]
 let saved
 try{
  if(choice==='keep'){
   saved=await (await api(path+'?revision='+link.revision,'POST')).json()
  }else{
   const current=await (await api('projects/'+link.id)).json()
   if(compareMap(await manifest(p),await manifest(current)).length)throw Error('Save your local revision before applying external changes.')
   let image,values=item.file
   if(item.kind==='take'){
    const blob=await (await api(path)).blob()
    if(await digest(blob)!==item.digest)throw Error('Image changed. Review again.')
    media.push({sha256:item.digest,blob})
    image={sha256:item.digest,bytes:blob.size,type:blob.type}
   }else if(choice==='edit'){
    values=Object.fromEntries(Object.keys(item.file).map((key,i)=>[key,card.querySelector('[data-edit="'+i+'"]').value]))
   }
   external.apply(q,item,values,image)
   check(q)
   const pack=await exported(true,q,true,media)
   if(!pack.verification.ok)throw Error(pack.verification.integrity)
   saved=await publish(link,pack,ticket,media)
   localStorage.setItem(pendingKey(q),JSON.stringify({id:saved.id,revision:saved.revision,external:true}))
   try{await save(q,media)}catch{
    draw()
    throw Error('Disk revision saved. Browser changes kept. Reopen the published copy separately.')
   }
  }
  linkDisk({id:saved.id,revision:saved.revision})
  localStorage.removeItem(pendingKey(q))
  if(saved.resolved)mergeDrafts.delete(draftKey(link,item))
  draw()
  toast(saved.resolved?'Resolution saved':'Disk saved. File changed again. Review it.')
 }finally{await scanChanges(true)}
}
// Download images a disk revision references and this device lacks. The project is already open.
async function diskMedia(id,key){
 const project=books.find(b=>b.key===key)||p
 const listed=images(project).filter(x=>x.sha256&&!x.src&&RASTER.has(x.type)),need=[...new Set(listed.map(x=>x.sha256))]
 // A Drive-linked image may have no file on disk. Missing it is not a failure.
 const required=new Set(listed.filter(x=>!linked(x)).map(x=>x.sha256))
 const store=()=>db.transaction('media').objectStore('media')
 const absent=[]
 for(const sha256 of need){
  const rec=await request(store().get(sha256))
  if(!rec||await digest(rec.blob)!==sha256)absent.push(sha256)
 }
 let failed=0
 for(const sha256 of absent){
  try{
   const blob=await (await api('projects/'+id+'/media/'+sha256)).blob()
   if(!RASTER.has(blob.type)||await digest(blob)!==sha256)throw Error()
   const tx=db.transaction('media','readwrite')
   tx.objectStore('media').put({sha256,blob})
   await new Promise((ok,fail)=>{tx.oncomplete=ok;tx.onabort=()=>fail(tx.error)})
   urls.set(sha256,URL.createObjectURL(blob))
   if(p?.key===key&&!dirty&&!$('dialog[open]')){
    // Reference fields are not tracked by dirty. Keep what is being typed across the redraw.
    const kept=['#refname','#refPrompt','#framing'].map(id=>[id,$(id)?.value])
    redraw()
    for(const [id,value] of kept)if($(id)&&value!=null)$(id).value=value
   }
  }catch{if(required.has(sha256))failed++}
 }
 if(restoreReport?.key===key){
  const result=restoreReport.result
  if(failed){result.ok=false;result.integrity=failed+' disk images unavailable'}
  else result.integrity=restoreReport.integrity
  showRestoreReport()
 }
 if(failed)toast(failed+' image'+(failed===1?'':'s')+' could not be downloaded. Check Disk storage.')
}
// Unused media is listed on the first tap and deleted only on a second, against the revision that was listed.
async function diskStorage(step){
 const link=diskLink(),box=$('#diskStorage')
 if(step==='delete'){
  const result=await (await api('projects/'+link.id+'/media/collect?revision='+box.dataset.revision,'POST')).json()
  toast('Removed '+result.removed.length+' unused file'+(result.removed.length===1?'':'s'))
 }
 const s=await (await api('projects/'+link.id+'/storage')).json()
 if(!box?.isConnected)return
 const mb=n=>(n/1048576).toFixed(1)+' MB',n=s.unused.length,files=n+' unused file'+(n===1?'':'s')
 box.dataset.revision=s.revision
 box.innerHTML=`<p>${s.revisions} revision${s.revisions===1?'':'s'} · ${s.media} image file${s.media===1?'':'s'} · ${mb(s.bytes)} on disk</p>
  ${s.conflicts.length?`<p>Changed outside Studio and left as found:</p><ul>${s.conflicts.map(c=>`<li>${esc(c.path)} · ${esc(c.change)}</li>`).join('')}</ul>`:''}
  ${!n?'<p>No unused media.</p>':step==='list'?`<p>${files} (${mb(s.unused_bytes)}) belong to no revision:</p><ul>${s.unused.map(d=>'<li>'+esc(d.slice(0,16))+'…</li>').join('')}</ul>${btn('diskCollect','Delete '+files,'','primary')}`:btn('diskUnused','Remove unused media')}`
}
async function diskList(){
 const items=await (await api('projects')).json()
 $('#diskList').innerHTML=items.map(item=>`<div class=row>${btn('diskOpen','Open copy',item.id)}
  <span>${esc(item.title)} · v${item.revision} · ${esc(item.id.slice(0,8))}</span></div>`).join('')||'No disk projects yet. Save one from Settings.'
}
// Images live in the media store keyed by SHA-256. Projects hold small references only.
const DATA=/^data:(image\/(?:png|jpeg|webp|svg\+xml));base64,([A-Za-z0-9+/=]+)$/
const RASTER=new Set(['image/png','image/jpeg','image/webp'])
// A Drive ID is a place to view an image whose bytes this file does not carry, as `studio.py pack` writes.
const linked=x=>typeof x?.drive==='string'&&/^[\w-]+$/.test(x.drive)
const urls=new Map()
const hex=buf=>Array.from(new Uint8Array(buf),v=>v.toString(16).padStart(2,'0')).join('')
const digest=async blob=>hex(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer()))
function decode(b64){
 if(Uint8Array.fromBase64)return Uint8Array.fromBase64(b64)
 const s=atob(b64),out=new Uint8Array(s.length)
 for(let i=0;i<s.length;i++)out[i]=s.charCodeAt(i)
 return out
}
async function extract(q){
 const media=new Map()
 for(const x of images(q)){
  const m=typeof x.src==='string'&&x.src.match(DATA)
  if(!m)continue
  const blob=new Blob([decode(m[2])],{type:m[1]}),sha256=await digest(blob)
  if(x.sha256&&x.sha256!==sha256)throw Error('Image hash mismatch · '+x.sha256)
  // CLI asset-map.csv rows carry decimal byte counts as text.
  const bytes=typeof x.bytes==='string'&&/^[0-9]+$/.test(x.bytes)?Number(x.bytes):x.bytes
  if(bytes!=null&&bytes!==blob.size||x.type&&x.type!==blob.type)throw Error('Image size or type mismatch · '+sha256)
  Object.assign(x,{sha256,bytes:blob.size,type:m[1]});delete x.src
  media.set(sha256,{sha256,blob})
 }
 return [...media.values()]
}
async function hydrate(list){
 const need=[...new Set(list.filter(x=>x?.sha256&&!urls.has(x.sha256)).map(x=>x.sha256))]
 if(!need.length)return
 const store=db.transaction('media').objectStore('media')
 const found=await Promise.all(need.map(k=>request(store.get(k))))
 found.forEach((rec,i)=>urls.set(need[i],rec?URL.createObjectURL(rec.blob):null))
}
function toast(message){
 const el=$('output')
 el.hidden=false;el.textContent=message;clearTimeout(timer)
 timer=setTimeout(()=>el.hidden=true,4600)
}
function request(r){return new Promise((resolve,reject)=>{
 r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)
})}
async function open(){
 const r=indexedDB.open('vn-studio-v1',2)
 r.onupgradeneeded=e=>{
  if(e.oldVersion<1)r.result.createObjectStore('projects',{keyPath:'key'})
  if(e.oldVersion<2)r.result.createObjectStore('media',{keyPath:'sha256'})
 }
 r.onblocked=()=>toast('Close other Studio tabs to finish updating')
 db=await request(r)
 db.onversionchange=()=>{db.close();toast('Studio was updated in another tab. Reload this page.')}
 await migrate()
 // Only the copy served from web/ is trusted. A missing or incompatible file leaves manual planning available.
 rules=await fetch('./illustrator-rules.json',{cache:'no-cache'}).then(r=>r.ok?r.json():null).catch(()=>null)
 if(token){
  try{
   const info=await (await api('status')).json()
   if(info.version===1&&info.configured)server=info
  }
  catch{toast('Browser only. Reopen the latest server link to connect.')}
 }
 if(server)await refreshSettings()
 await library()
 if('serviceWorker' in navigator){
  const updating=!!navigator.serviceWorker.controller
  navigator.serviceWorker.addEventListener('controllerchange',()=>{if(updating)toast('A new version is ready. Reload to use it.')})
  navigator.serviceWorker.register('./sw.js').catch(()=>toast('Offline installation unavailable'))
 }
}
async function migrate(){
 // Version 1 stored every image inside the project as a data URL.
 const all=await request(db.transaction('projects').objectStore('projects').getAll())
 for(const q of all){
  if(!images(q).some(x=>typeof x.src==='string'&&DATA.test(x.src)))continue
  try{
   const media=await extract(q)
   const tx=db.transaction(['projects','media'],'readwrite'),s=tx.objectStore('projects')
   const done=new Promise((ok,fail)=>{tx.oncomplete=ok;tx.onabort=()=>fail(tx.error||Error('Storage full'))})
   // Another tab may have converted or edited this project while hashing. Keep its version.
   const current=await request(s.get(q.key))
   if(current?.rev===q.rev&&images(current).some(x=>typeof x.src==='string'&&DATA.test(x.src))){
    media.forEach(x=>tx.objectStore('media').put(x));s.put(q)
   }
   await done
  }catch(e){toast('Could not convert '+(q.title||'a project')+': '+e.message+'. It stays as it was and will retry next time.')}
 }
}
async function library(){
 books=await request(db.transaction('projects').objectStore('projects').getAll())
 await hydrate(books.map(b=>b.frames.find(x=>x.master)?.master))
 p=null;idx=0;view='Library';draw()
}
function check(q){
 if(q.format!=='vns/1'||typeof q.manuscript!=='string'||typeof q.title!=='string')throw Error('Expected a Studio project')
 for(const items of [q.assets,q.frames]){
  if(!Array.isArray(items)||items.some(x=>!x.id||typeof x.id!=='string')||new Set(items.map(x=>x.id)).size!==items.length)throw Error('Missing or duplicate IDs')
 }
 for(const f of q.frames){
  f.takes??=[];f.prompt??='';f.notes??='';if(typeof f.prompt!=='string'||typeof f.notes!=='string'||!Array.isArray(f.inputs)||!Array.isArray(f.takes)||!Array.isArray(f.source_lines)||f.takes.some(t=>!t.image))throw Error('Invalid frame '+f.id)
  SC.validateFrame(f)
 }
 if(!Array.isArray(q.queue))throw Error('Invalid queue')
 const patches=ref.normalize(q).patches
 if(q.production!=null)production.validate(q.production)
 S.validate(q.storyboard)
 if(images(q).some(x=>x.sha256!=null&&!/^[0-9a-f]{64}$/.test(x.sha256)))throw Error('Invalid image hash')
 return patches
}
async function save(q,media=[],preserveDraft=false,background=false){
 const patches=check(q)||[]
 const tx=db.transaction(['projects','media'],'readwrite'),s=tx.objectStore('projects')
 const done=new Promise((ok,fail)=>{tx.oncomplete=ok;tx.onabort=()=>fail(tx.error||Error('Storage full'))})
 const old=await request(s.get(q.key))
 if((old?.rev??0)!==q.rev)throw Error('Changed in another tab. Reload before saving.')
 media.forEach(x=>tx.objectStore('media').put(x))
 q.rev++;s.put(q);await done
 // A background sync must not reopen a project the user has since left.
 if(!background||p?.key===q.key)p=q
 if(!preserveDraft)dirty=false
 for(const x of media)if(!urls.get(x.sha256))urls.set(x.sha256,URL.createObjectURL(x.blob))
 toast('Saved on this device')
 if(patches.length)await syncMirrors(patches)
 if(server&&settings&&p?.key===q.key&&watched.has(q.key)){
  try{await syncBatch(q)}catch{toast('Saved locally. Queue sync failed. Pending requests still use the last synced revision.')}
 }
}
// Face and single-need links are mirrored onto the production record. Build and look links are not.
let mirroring=false
async function syncMirrors(patches){
 if(mirroring||!server||!p)return
 mirroring=true
 try{
  for(const item of patches)await send('entities/'+item.kind+'/'+item.id,'PATCH',{asset:item.asset})
 }finally{mirroring=false}
}
function photo(a,alt='No image yet'){
 // A data URL remains only on a project still waiting to convert.
 const url=a?.sha256&&urls.get(a.sha256)||(typeof a?.src==='string'&&DATA.test(a.src)&&a.src)
 const description=esc(alt==='No image yet'?'Illustration':alt)
 if(url)return `<img class=shot loading=lazy role="button" tabindex="0" aria-label="Enlarge image · ${description}" alt="${description}" src="${esc(url)}">`
 if(/^[\w-]+$/.test(a?.drive||''))return `<a class=empty href="https://drive.google.com/file/d/${a.drive}/view" rel=noreferrer target=_blank>Open in Drive</a>`
 return '<div class=empty>'+esc(alt)+'</div>'
}
function refs(f){return '<div class=strip>'+f.inputs.map(i=>{
 if(i.previous){
  const g=p.frames.find(x=>x.id===i.previous.frame)
  const image=g?.takes.find(t=>t.version===i.previous.version)?.image||{sha256:i.previous.digest}
  return `<figure>${photo(image,i.previous.frame)}<figcaption>@image${esc(i.slot)} · ${esc(i.role)}<br>${esc(i.previous.frame+' '+i.previous.version)}</figcaption></figure>`
 }
 const a=p.assets.find(a=>a.id===i.asset)
 return `<figure>${photo(a,i.asset)}<figcaption>@image${esc(i.slot)} · ${esc(i.role)}<br>${esc(a?.label||i.asset)}</figcaption></figure>`
}).join('')+'</div>'}
function label(f){return esc(f.id)+' · '+esc(f.title)}
function card(f){
 return `<article><small>${f.master?'Rendered':'Missing image'} · ${esc(f.id)}${f.pinned?' · Pinned':''}${f.locked?' · Locked':''}${f.status==='held'?' · Held':''}${f.plan?' · '+esc(f.plan.revision||'Planned'):''}${SC.flags(p,f).map(x=>' · '+esc(SC.FLAG_TEXT[x]||x)).join('')}</small>${photo(f.master,f.title)}<h2>${esc(f.title)}</h2>${refs(f)}<div class=row>${btn('edit','Edit scene',f.id,'primary')}<details class=actions><summary aria-label="Frame actions">⋯</summary>${btn('read','Read',f.id)}${btn('history','Takes',f.id)}</details></div></article>`
}
function problems(f){
 let out=[]
 if(!f.master)out.push('Missing master')
 if(!f.prompt?.trim())out.push('Empty prompt')
 if(f.sync_warning)out.push('Review bindings')
 if(f.anchor_review)out.push('Check anchor after manuscript revision')
 const tags=new Set(Array.from((f.prompt||'').matchAll(/@image(\d+)/g),x=>+x[1]))
 if(tags.size!==f.inputs.length||f.inputs.some((i,j)=>i.slot!==j+1||!tags.has(i.slot)))out.push('Check @image order')
 if(f.inputs.some(i=>/expression|gaze|eyeline/i.test(i.role||'')))out.push('Describe expression in text')
 for(const flag of SC.flags(p,f))out.push(SC.FLAG_TEXT[flag]||flag)
 if(f.inputs.some(i=>i.asset&&!p.assets.some(a=>a.id===i.asset&&(urls.get(a.sha256)||DATA.test(a.src||'')||a.drive))))out.push('Unresolved references')
 if(f.inputs.some(i=>i.previous&&!p.frames.some(g=>g.id===i.previous.frame&&g.selected===i.previous.version&&g.master?.sha256===i.previous.digest)))out.push('Previous frame changed · attach continuity again')
 if(f.inputs.length>10)out.push('More than ten references')
 if(settings){
  const sent=f.inputs.map((i,j)=>({slot:j+1,image:i.previous?p.frames.find(g=>g.id===i.previous.frame)?.master:p.assets.find(a=>a.id===i.asset)}))
  out.push(...SC.limitProblems(settings,SC.renderProfile(settings,f),sent))
 }
 return out
}
function reader(frames=p.frames,marks=null){
 return reading.render(p,frames,(f,i)=>{
  if(marks?.has(f.id))return `<span class=planmark>▲ ${esc(f.id)} · ${esc(planner.KIND[marks.get(f.id)])} · ${esc(f.title)}</span>`
  if(marks)return f.master?photo(f.master,f.title):''
  return reading.illustration(f,i,photo)
 },!marks)
}
// Keep the last loaded settings if a reload fails, so generation controls stay usable.
async function refreshSettings(){
 try{settings=await (await api('settings')).json();return true}
 catch(e){toast(e.message);return false}
}
// Phase 6 scene editor. Header, then Brief, References, Prompt, Render and Takes. Each panel collapses.
const panel=(name,summary,body)=>`<details class=panel data-panel="${name}" ${panels.has(name)?'open':''}><summary>${summary}</summary>${body}</details>`
function scene(f){
 const [a,b]=f.source_lines,lines=SC.excerpt(p,f)
 const at=S.fromReader(p.manuscript,f,p.numbered),near=S.context(p,{position:'after',start:at,end:at},160),place=SC.where(p,f)
 const flags=SC.flags(p,f)
 return `<section class=framehead>${btn('openFrameChat','Ask Assistant',f.id)}<small>${esc(f.id)} · ${esc(place.chapter||'No chapter')}${place.scene?' · '+esc(place.scene):''} · lines ${esc(a)}–${esc(b)}${f.locked?' · Locked':''}</small>
 <div class=prose>${esc(lines.length>600?lines.slice(0,600)+'…':lines)}</div>
 <p class=insertion><span>…${esc(near.before.slice(-120))}</span><mark>▲ ${esc(f.id)}</mark><span>${esc(near.after.slice(0,120))}…</span></p>
 ${flags.length?`<div class=flags>${flags.map(x=>`<p>${esc(SC.FLAG_TEXT[x]||x)} ${x===SC.FLAGS.reference?'':btn('flagClear','Mark reviewed',x)}</p>`).join('')}</div>`:''}
 ${photo(f.master,f.title)}<label>Scene title<input id=title value="${esc(f.title)}"></label></section>
 ${briefPanel(f)}${referencePanel(f)}${promptPanel(f)}${renderPanel(f)}${takesPanel(f)}`
}
function briefPanel(f){
 const b=SC.briefOf(f),d=f.plan?.dependencies,label=id=>esc(p.assets.find(a=>a.id===id)?.label||id)
 const gaps=SC.briefGaps(b)
 const field=(key,name,value)=>`<label>${name}<input data-bf="${key}" value="${esc(value||'')}"></label>`
 const cast=(b?.cast||[]).map((c,i)=>`<fieldset><legend>${esc(c.name)}</legend>${['name','position','wardrobe'].map(k=>`<label>${k[0].toUpperCase()+k.slice(1)}<input data-bc="${i}:${k}" value="${esc(c[k]||'')}"></label>`).join('')}
  ${c.readable===false?`<label>Posture or gesture<input data-bc="${i}:posture" value="${esc(c.posture||'')}"></label>`:`<label>Expression<input data-bc="${i}:expression" value="${esc(c.expression||'')}"></label><label>Gaze<input data-bc="${i}:gaze" value="${esc(c.gaze||'')}"></label>`}</fieldset>`).join('')
 const body=`${f.status==='held'?'<p>Held frame. Its action placeholder stays as written.</p>':''}
 <label>Visible instant<textarea data-bf=instant>${esc(b?.instant||'')}</textarea></label>
 ${field('framing','Framing',b?.framing)}${field('camera','Camera',b?.camera)}${field('lighting','Lighting',b?.lighting)}
 ${field('location','Location',b?.location?.name)}${field('props','Props · comma separated',(b?.props||[]).map(x=>x.name).join(', '))}
 <h3>Visible people</h3>${cast||'<p>No visible people.</p>'}${field('castAdd','Add visible person','')}
 ${gaps.length?`<p>Write in text · ${esc(gaps.join(', '))}</p>`:''}
 ${(b?.flags||[]).length?`<p>${b.flags.map(esc).join('<br>')}</p>`:''}
 ${d?`<h3>Planned dependencies</h3><p>${d.bindings.map(x=>`@image${x.slot} · ${label(x.asset)} · ${esc(x.role)}`).join('<br>')||'No usable inputs yet'}</p>
 ${d.missing.length?`<p>Missing · ${d.missing.map(m=>esc(m.purpose+' · '+m.name)).join(', ')}</p>`:''}${d.planned.length?`<p>Planned · ${d.planned.map(x=>esc((x.frame||x.name)+' · '+x.status)).join(', ')}</p>`:''}`:''}
 <p>Clearing a name removes that person. Expression and gaze stay in text, never in a reference.</p>
 <div class=row>${btn('briefSave','Save brief','','primary')}</div>`
 const note=b?.manual?'Edited by you':f.plan?esc(f.plan.revision||'plan'):'No plan'
 return panel('Brief',`Brief · ${note}${gaps.length?' · '+gaps.length+' to write':''}`,body)
}
function referencePanel(f){
 const rows=f.inputs.map((i,j)=>{
  let what,diff=''
  if(i.previous)what=`Previous frame ${esc(i.previous.frame)} ${esc(i.previous.version)}`
  else{
   const a=p.assets.find(x=>x.id===i.asset),now=ref.masterDigest(a)
   what=esc(a?.label||i.asset)
   if(a&&i.digest&&now&&i.digest!==now){
    const old=(a.takes||[]).find(t=>t.image?.sha256===i.digest)
    diff=`<div class=diff><figure>${photo(old?.image||{sha256:i.digest},'Bound master')}<figcaption>Bound · ${esc(old?.version||i.digest.slice(0,10)+'…')}</figcaption></figure>
     <figure>${photo(a.master||a,'Current master')}<figcaption>Now · ${esc(a.selected||now.slice(0,10)+'…')}</figcaption></figure></div>${btn('acceptMaster','Use new master',j)}`
   }
  }
  return `<div class=inputrow><div class=row><b>@image${j+1} · ${what}</b> <span>${esc(i.role)}</span></div>${diff}
   <div class=row>${j&&!i.previous?btn('inputUp','Move up',j):''}${j<f.inputs.length-1&&!i.previous&&!f.inputs[j+1].previous?btn('inputDown','Move down',j):''}${btn('unbind','Remove',j)}</div></div>`
 }).join('')
 const note=continuityNote.get(sceneKey(f.id))
 const body=`${refs(f)}${rows||'<p>No references attached.</p>'}
 <p>Slots renumber after every change. A repeated image is attached once. Update prompt tags to match.</p>
 <div class=row>${f.plan?.dependencies?btn('resolvePlan','Resolve plan'):''}${f.inputs.some(i=>i.previous)?btn('detachPrevious','Detach previous frame'):btn('attachPrevious','Attach previous frame')}</div>
 ${note?`<div class=note>${note}</div>`:''}
 <label>Reference<select id=asset>${p.assets.filter(a=>!a.archived).map(a=>`<option value="${esc(a.id)}">${esc(a.label||a.id)}</option>`).join('')}</select></label>
 <div class=row><select id=role aria-label="Reference role">${['Identity','Wardrobe','Location','Prop','Pose','Proportions','Lighting'].map(x=>'<option>'+x+'</option>').join('')}</select>${btn('bind','Add reference')}</div>`
 return panel('References',`References · ${f.inputs.length} attached`,body)
}
function draftBox(f){
 const d=drafts.get(sceneKey(f.id))
 if(!d)return '<div id=draftBox></div>'
 return `<div id=draftBox class=draft><h3>${d.mode==='rewrite'?'Rewrite · '+esc(d.instruction):'Draft from brief'}</h3>
 <textarea id=promptDraft aria-label="Prompt draft">${esc(d.edited??d.text)}</textarea><p>The prompt above is unchanged until you tap Use draft.</p>
 <div class=row>${btn('useDraft','Use draft','','primary')}${btn('discardDraft','Discard draft')}</div></div>`
}
function promptPanel(f){
 const info=SC.promptInfo(f)
 const source=info.version?`Version ${info.version} · ${info.provenance==='brief'?'drafted from brief':info.provenance==='rewrite'?'rewrite':'manual'}${info.job?' · job '+esc(info.job.slice(0,8)):''}${info.instruction?' · “'+esc(info.instruction)+'”':''}`:'No prompt yet'
 const earlier=(f.prompts||[]).slice().reverse()
 const body=`<label>Prompt · describe each visible face’s expression<textarea id=prompt>${esc(f.prompt)}</textarea></label><p>${source}</p>
 <label>Notes<textarea id=notes>${esc(f.notes)}</textarea></label>
 ${settings?`<p>Draft prompt and Rewrite send the passage, title, notes, brief and bindings to the text profile. Both return an editable draft.</p>${generateButton('prompts',settings)}
 <label>Rewrite instruction<input id=rewrite placeholder="tighter framing on the envelope"></label><div class=row><button data-act=rewrite>Rewrite</button></div>`:''}
 ${draftBox(f)}
 ${earlier.length?`<details><summary>Earlier versions (${earlier.length})</summary>${earlier.map(x=>`<article><small>Version ${esc(x.version)} · ${esc(x.provenance)}${x.date?' · '+esc(x.date):''}${x.instruction?' · “'+esc(x.instruction)+'”':''}</small><p>${esc(x.text)}</p>${btn('promptRestore','Use this version',x.version)}</article>`).join('')}</details>`:''}
 <div class=row>${btn('save','Save scene','','primary')}${btn('copy','Copy prompt')}${btn('queue','Save & queue')}</div>`
 return panel('Prompt',`Prompt · ${info.version?'v'+info.version:'empty'}${(f.review||[]).includes(SC.FLAGS.prompt)?' · changed since master':''}`,body)
}
function renderPanel(f){
 const r=f.render||{},profile=settings?SC.renderProfile(settings,f):null
 const sent=f.inputs.map((i,j)=>({slot:j+1,image:i.previous?p.frames.find(g=>g.id===i.previous.frame)?.master:p.assets.find(a=>a.id===i.asset)}))
 const problems=profile?SC.limitProblems(settings,profile,sent):[]
 const opt=(list,value,none)=>`<option value="">${none}</option>`+list.map(x=>`<option ${value===x?'selected':''}>${x}</option>`).join('')
 const fixed=(profile?.provider||r.provider)==='openai'
 const size=fixed?({'1:1':'1024x1024','3:2':'1536x1024','2:3':'1024x1536'}[profile?.aspect||r.aspect]||'Choose a supported aspect'):null
 const options=Object.entries(r.options||{}).map(([k,v])=>k+' = '+v).join('\n')
 const body=`${profile?`<p>${esc(profile.provider)} · ${esc(profile.model||'no model')} · ${esc(profile.aspect)} · ${esc(size||profile.resolution)}${Object.keys(profile.options).length?' · '+esc(Object.keys(profile.options).join(', ')):''}</p>`:'<p>Open the local server link to see server defaults. Overrides are saved with the scene.</p>'}
 <label>Provider<select id=rprovider>${opt(SC.IMAGE_PROVIDERS,r.provider,'Server default'+(settings?' · '+settings.defaults.scenes.provider:''))}</select></label>
 <label>Model<input id=rmodel value="${esc(r.model||'')}" placeholder="${esc(settings?.defaults.scenes.model||'Server default')}"></label>
 <label>Aspect ratio<select id=raspect>${opt(SC.ASPECTS,r.aspect,'Server default'+(settings?' · '+settings.defaults.scenes.aspect:''))}</select></label>
 ${fixed?'<p>OpenAI size · '+size+'</p>':`<label>Resolution<select id=rresolution>${opt(SC.RESOLUTIONS,r.resolution,'Server default'+(settings?' · '+settings.defaults.scenes.resolution:''))}</select></label>`}
 <label>Provider options · one key = value per line<textarea id=roptions>${esc(options)}</textarea></label>
 <div class=row>${btn('renderSave','Save settings')}${f.render?btn('renderReset','Use defaults'):''}</div>
 ${problems.length?`<div class=flags>${problems.map(x=>'<p>'+esc(x)+'</p>').join('')}</div>`:''}
 ${settings&&profile?.provider==='spicy'?`<div class=row>${btn('estimate','Get estimate')}<span id=estimate>No estimate yet</span></div><p>An estimate uploads the references to SpicyAPI and creates no task.</p>`:settings?'<p>This provider gives no estimate before submission.</p>':''}
 ${settings?`<p>Generate scene sends the saved prompt, the attached images in slot order and these settings. It adds a take and keeps the master.</p>${generateButton('scenes',settings,f)}`:''}
 <label>Add external render · PNG, JPEG or WebP up to 25 MB<input type=file id=image accept="image/png,image/jpeg,image/webp"></label>
 <p>Saving the scene adds this file as a take. The first take becomes the master. Later takes wait in Takes.</p>`
 return panel('Render',`Render · ${esc(profile?profile.provider+' · '+profile.aspect:r.provider||'defaults')}${problems.length?' · '+problems.length+' to fix':''}`,body)
}
function takeMeta(t){
 const bits=[t.upload?'External render':t.job?'Job '+t.job.slice(0,8):'Recorded',t.cost==null?(t.job?'Cost not reported':''):'Reported cost $'+t.cost,
  t.prompt?'Prompt v'+t.prompt.version:'',t.settings?[t.settings.provider,t.settings.model,t.settings.aspect,t.settings.size||t.settings.resolution].filter(Boolean).join(' · '):'',
  t.inputs?.length?t.inputs.map(x=>'@image'+x.slot+' '+(x.previous?x.previous.frame+' '+x.previous.version:x.asset)).join(', '):'',
  t.origin?'From '+t.origin.frame+' '+t.origin.version:'',t.created||'']
 return bits.filter(Boolean).map(esc).join(' · ')
}
function takesGrid(f){
 return (f.takes.length>1?btn('compare','Compare takes','','primary'):'')+'<div class=grid>'+f.takes.map((t,i)=>`<article>${photo(t.image,t.version)}<h3>${esc(t.version)}</h3>${f.selected===t.version?'Selected':btn('select','Select master',i)} ${btn('approve','Record approval',i)}<p>${esc(t.approvedAt)}</p><p><small>${takeMeta(t)}</small></p></article>`).join('')+'</div>'+(f.takes.length?'':'No recorded takes.')
}
function takesPanel(f){
 return panel('Takes',`Takes · ${f.takes.length}${f.selected?' · master '+esc(f.selected):''}`,`<p>Selecting a take updates Reader. The previous master stays here.</p>${takesGrid(f)}`)
}
// Phase 6 structural edits. Each one is previewed here before it is applied, and can be undone.
function structPanel(){
 const last=p.storyboard?.undo?.at(-1)
 const undo=last?.kind==='structure'?`<div class=row>${btn('structUndo','Undo '+last.plan)}</div>`:''
 if(struct&&(struct.key!==p.key||struct.rev!==p.rev))struct=null
 if(!struct)return undo
 const f=p.frames.find(x=>x.id===struct.id)
 if(!f){struct=null;return undo}
 const title={move:'Move anchor',split:'Split frame',merge:'Merge with next'}[struct.kind]
 let body=''
 if(struct.kind!=='merge'){
  body=`<label>${struct.kind==='move'?'New insertion point · after':'Split after'}<select id=structOption>${struct.options.map((o,i)=>`<option value="${i}" ${struct.choice===i?'selected':''}>${esc(o.passage)} · ${esc(o.quote.slice(0,70))}${o.current?' · current':''}</option>`).join('')}</select></label>`
  if(!struct.options.length)body='<p>No other sentence is available here.</p>'
 }
 const pv=struct.preview
 if(pv&&struct.kind==='move')body+=`<p class=insertion><span>…${esc(pv.to.before.slice(-100))}</span><mark>▲ ${esc(f.id)}</mark><span>${esc(pv.to.after.slice(0,100))}…</span></p><p>${pv.moved?'New reading order · '+esc(pv.order.join(', ')):'Reading order unchanged.'} Takes, master and ID stay. The frame is flagged Anchor moved.</p>`
 if(pv&&struct.kind==='split')body+=`<p class=insertion><span>…${esc(pv.at.before.slice(-100))}</span><mark>▲ ${esc(f.id)} ends · ${esc(pv.insert)} begins</mark><span>${esc(pv.at.after.slice(0,100))}…</span></p><p>${esc(f.id)} keeps its ${esc(pv.takes)} take${pv.takes===1?'':'s'} and master. ${esc(pv.insert)} is a new lettered insert with the same references and an empty prompt.</p>`
 if(pv&&struct.kind==='merge')body+=`<p>${esc(pv.keep)} keeps its ID, takes and master. ${esc(pv.remove)}'s takes become ${Object.entries(pv.versions).map(([a,b])=>esc(a+' → '+b)).join(', ')||'none'}. ${pv.approvals?esc(pv.approvals)+' approval'+(pv.approvals===1?'':'s')+' stay in its history and do not transfer.':''}</p>
  <p>Instants · ${esc(pv.instants[0])} · ${esc(pv.instants[1])}</p><p>Merge only when both show one visible instant.</p>`
 if(pv?.affected?.length)body+='<p>Reattach continuity or describe it in text for '+esc(pv.affected.join(', '))+'. Copied takes do not inherit approval.</p>'
 if(struct.blockers?.length)body+=`<div class=flags>${struct.blockers.map(x=>'<p>'+esc(x)+'</p>').join('')}</div>`
 return `${undo}<section class=struct><h2>${title} · ${esc(f.id)}</h2>${body}
 <div class=row>${struct.kind!=='merge'?btn('structPreview','Preview'):''}<button class=primary data-act=structApply ${!pv||struct.blockers?.length?'disabled':''}>Apply</button>${btn('structCancel','Cancel')}</div></section>`
}
function outline(){
 if(!p.manuscript.trim())return ''
 const data=p.structure
 if(!data)return btn('buildOutline','Build manuscript outline')
 const {chapters,scenes,passages}=data
 if(!passages.length)return ''
 return `<details class=outline id=manuscriptOutline><summary>Manuscript outline</summary>
 <p>${chapters.length} chapters · ${scenes.length} narrative scenes · ${passages.length} passages · ~${Math.ceil(p.manuscript.length/4).toLocaleString()} tokens</p>
 <label>Passage<select id=passage>${passages.map(x=>`<option value="${esc(x.id)}">${esc(x.chapter)} · ${esc(x.id)} · ${esc(p.manuscript.slice(x.start,Math.min(x.end,x.start+45)))}</option>`).join('')}</select></label>
 <p id=sourceRange></p><div class=prose id=excerpt></div>
 <label>Start here<select id=boundary><option value=auto>Automatic</option><option value=chapter>Chapter</option><option value=scene>Narrative scene</option><option value=paragraph>Continue previous</option></select></label>
 ${btn('boundary','Save boundary')}</details>`
}
function excerpt(){
 const row=p.structure.passages[$('#passage').selectedIndex]
 $('#sourceRange').textContent=row.scene+' · Lines '+row.first+'–'+row.last+(row.needsReview?' · Check repeated text':'')
 $('#excerpt').textContent=p.manuscript.slice(row.start,row.end)
 $('#boundary').value=p.structure.overrides[row.id]||'auto'
 $('#boundary').disabled=$('#passage').selectedIndex===0
}
// Manuscript text, with the cited range marked when a citation was opened.
function source(){
 const t=p.manuscript
 if(!focus||focus.end>t.length)return esc(t)
 return esc(t.slice(0,focus.start))+'<mark id=cited>'+esc(t.slice(focus.start,focus.end))+'</mark>'+esc(t.slice(focus.end))
}
const agentRuns=new Map()
function showDraft(box,draft){
 if(!box.isConnected)return
 box.draft=draft
 box.innerHTML=review.draftPanel(p,!!server,draft)
 if(agentRuns.get(draft.run)===p.key&&agentRuns.delete(draft.run)&&draft.entities.length){
  run('autoRecords',draft.run)
 }
}
async function proposalPreview(draft,selected){
 if(!selected.length)throw Error('Accept at least one record before previewing.')
 const fingerprint=await engine.signature(p,digest)
 if(draft.fingerprint!==fingerprint)throw Error('The manuscript or outline changed. Start a fresh analysis.')
 await pull()
 const project=p.key,revision=p.production?.revision||0
 const payload={project,revision,run:draft.run,selected,fingerprint}
 if(draft===p.productionDraft){
  payload.restored={id:draft.run,project,revision,options:draft.options,...await engine.source(p)}
  payload.facts=draft.entities.flatMap(e=>e.facts.map(({start,end,chapter,scene,...f})=>f))
 }
 const result=await (await api('analysis/compare','POST',json(payload))).json()
 if($('#draftRecords')?.draft!==draft)throw Error('Proposals changed. Preview again.')
 $('#draftPreview').innerHTML=review.preview(result,'commit')
 return result
}
// Redraw after a record change without collapsing open records or losing the reading position.
function redraw(){
 const open=[...document.querySelectorAll('details[data-record][open]')].map(x=>x.dataset.record),y=scrollY
 draw()
 for(const id of open)document.querySelector(`details[data-record="${CSS.escape(id)}"]`)?.setAttribute('open','')
 scrollTo(0,y)
}
const json=data=>new Blob([JSON.stringify(data)],{type:'application/json'})
const picked=selector=>[...document.querySelectorAll(selector)].filter(x=>x.checked).map(x=>x.value)
// The server owns production records. The project keeps the committed copy for export and offline reading.
// Responses are bound to the project that asked. Navigation in the meantime discards them.
async function keep(ws,key){
 if(p?.key!==key)return false
 // Another tab may have saved this project since. Build on the stored copy so the save is accepted.
 const stored=await request(db.transaction('projects').objectStore('projects').get(key))
 if(p?.key!==key)return false
 const base=stored&&stored.rev>p.rev?stored:p
 // A slower read that started before a change must not overwrite the newer revision.
 if((ws.revision||0)<(base.production?.revision||0)||(base===p&&JSON.stringify(ws)===JSON.stringify(p.production)))return false
 const q=structuredClone(base)
 q.production=ws
 if(base!==p)await hydrate(images(q))
 await save(q,[],true,true)
 return p?.key===key
}
async function pull(){
 if(!server||!p)return false
 const project=p,key=p.key,query='entities?project='+encodeURIComponent(key)
 let ws=await (await api(query)).json()
 if(p?.key!==key)return false
 // A restored or reopened copy seeds the server once from its own committed records.
 if(!ws.revision&&project.production?.revision)ws=await (await api(query,'PUT',json(project.production))).json()
 return ws.revision?keep(ws,key):false
}
async function send(path,method,body={}){
 if(!server)throw Error('Open the local server link to change production records.')
 const key=p.key
 try{
  const reply=await (await api(path,method,json({project:key,revision:p.production?.revision||0,...body}))).json()
  await keep(reply.production,key)
  return reply.result
 }catch(e){
  // Another tab committed first. Load its records and let the user try again.
  if(/changed/i.test(e.message))await pull().catch(()=>{})
  throw e
 }
}
// Records with unsaved field edits. A redraw rebuilds every open form.
const edited=new Set()
function discard(except){
 if(!dirty){edited.clear();return true}
 const other=[...edited].some(x=>x!==except)||(dirty&&!edited.size)
 if(other&&!confirm('Discard unsaved changes?'))return false
 dirty=false;edited.clear()
 return true
}
const kindOf=id=>production.find(p.production,id)?.kind
const statusWord={approved:'Approve',rejected:'Reject',removed:'Remove',draft:'Restore'}
async function recordOp(op,ids){
 if(!ids.length)throw Error('Select records first.')
 if(!discard())return
 if(op==='merge'){
  if(!confirm('Merge '+ids.slice(1).join(', ')+' into '+ids[0]+'? Undo merge restores them.'))return
  await send('entities/merge','POST',{ids})
 }else{
  const change=statusWord[op]?{status:op}:op==='lock'||op==='unlock'?{locked:op==='lock'}:op==='reviewed'?{reviewed:true}:null
  if(!change)throw Error('Unknown action')
  for(const id of ids)await send('entities/'+kindOf(id)+'/'+id,'PATCH',change)
 }
 redraw()
}
async function analysisStatus(){
 const box=$('#analysisJob')
 if(!box)return
 const version=box.dataset.version=uid()
 try{
  const jobs=await (await api('jobs?project='+encodeURIComponent(p.key)+'&task=analysis')).json()
  if(!box.isConnected||version!==box.dataset.version)return
  const job=jobs.find(j=>j.task==='analysis')
  if(!job){box.replaceChildren();return}
  const running=job.state==='running'
  const control=running?btn('cancelAnalysis','Cancel analysis',job.id):job.state==='complete'?btn('retrieve','Open result',job.id):''
  box.innerHTML='<p>'+esc(job.model)+' · '+esc(job.state)+(running?' · '+Math.max(0,Math.floor(Date.now()/1000-job.created))+'s since submission':'')+'</p>'+esc(job.error||'')+control
  if(running)setTimeout(()=>{if(box.isConnected&&version===box.dataset.version)analysisStatus()},2000)
 }catch(e){
  if(box.isConnected&&version===box.dataset.version)box.innerHTML=esc(e.message)+btn('checkAnalysis','Refresh status')
 }
}

// Scope and consent are resolved locally before invoking the segmented text engine.
async function analysisTurn(){
 const tool=$('#chatTool').value
 if(!$('#engine'))throw Error('Add manuscript text before analysis.')
 $('#engine').open=true
 if(tool==='status')return engine.action('refresh/',p,settings,api,save,digest,showDraft)
 if(dirty||pendingDisk(p)||chatBusy)throw Error('Finish pending work before starting analysis.')
 const message=$('#chatText').value.trim()
 const plan=tool==='plan'
 const chapters=new Set($('#chatMissing').checked?[]:picked('[data-chapter]')),frames=assistant.scope(p)
 const index=p.structure?.passages?p.structure:await structure(p.manuscript)
 const scope=$('#analysisRange').value==='all'?[]:index.passages.filter(x=>chapters.size?
  chapters.has(x.chapter):frames.some(f=>f.source_lines[0]<=x.last&&f.source_lines[1]>=x.first)).map(x=>x.id)
 if(!scope.length&&$('#analysisRange').value!=='all')throw Error('Choose chapters, frames or Whole manuscript.')
 const auto=!plan&&$('#chatMode').value==='Agent'&&$('#commitStory').checked
 if(auto&&!$('#storyPermission').checked)throw Error('Allow Story records before requesting a commit.')
 const instructions=(plan?'Extract beats for illustration as single visible moments and precise anchor facts. ':'')+message
 if(instructions.length>2000)throw Error('Shorten analysis instructions to 2,000 characters including the plan direction.')
 const options={tool,scope,instructions,...(plan?{categories:['beat','anchor']}:{})}
 if(!plan&&!picked('#engine input[name=category]').length)throw Error('Choose at least one category.')
 const original=p,revision=p.rev
 if(!diskLink()){
  const link=await firstSave(p)
  $('#assistant').attach(link)
 }
 const latest=await request(db.transaction('projects').objectStore('projects').get(p.key))
 if(latest?.rev!==revision||original!==p)throw Error('The project changed. Reopen before analyzing.')
 await pull()
 if(original!==p)throw Error('Production records changed. Check the project and send again.')
 const id=await withCurrentProvider(()=>engine.start(p,settings,api,options))
 if(auto)agentRuns.set(id,p.key)
 $('#commitStory').checked=false
 $('#chatText').value=''
 dockDraft=''
 await engine.action('refresh/',p,settings,api,save,digest,showDraft)
 $('#engine').scrollIntoView({block:'start'})
}
async function startScoped(overrides,message){
 if(!settings)throw Error('Open the local server link to analyze.')
 const notice=$('#scopeStatus')||document.createElement('p')
 notice.id='scopeStatus'
 notice.setAttribute('role','status')
 notice.textContent='Submitting selected passages…'
 $('main').prepend(notice)
 try{await pull();await withCurrentProvider(()=>engine.start(p,settings,api,overrides))}
 catch(e){
  notice.textContent=e.message+' Check Assistant → Analysis status for the latest run before retrying.'
  notice.scrollIntoView({block:'center'})
  return
 }
 view='Assistant';focus=null
 draw();scrollTo(0,0)
 $('#engine').open=true
 toast(message)
}
let pendingRevision=null,syncing=false
const spans=s=>s.passages.map(({id,chapter,scene,start,end})=>({id,chapter,scene,start,end}))
async function reviewAction(action,id){
 if(action==='tab'||action==='filter'){
  if(!discard())return true
  const [where,tab]=id.split(':')
  if(action==='filter'){view='Assets';sub.Assets=where;recordFilter=tab}
  else{view=where;sub[where]=tab}
  focus=null
  draw();scrollTo(0,0)
  return true
 }
 if(action==='recordFilter'){
  if(!discard()){$('#recordFilter').value=recordFilter;return true}
  recordFilter=id;draw();return true
 }
 if(action==='cite'){
  let [a,b]=id.split(':').map(Number)
  if(id.startsWith('P')){const x=p.structure?.passages.find(r=>r.id===id);[a,b]=[x?.start,x?.end]}
  if(!Number.isInteger(a)||!Number.isInteger(b)||a<0||b<a||b>p.manuscript.length)throw Error('That citation is not in this manuscript.')
  if(!discard())return true
  focus={start:a,end:b};view='Story';sub.Story='Manuscript'
  draw()
  return true
 }
 if(action==='bulk'){await recordOp(id,picked('.pick'));return true}
 if(action==='record'){const [op,rec]=id.split(':');await recordOp(op,[rec]);return true}
 if(action==='saveRecord'){
  if(!discard(id))return true
  try{await send('entities/'+kindOf(id)+'/'+id,'PATCH',review.form(id))}
  catch(e){edited.add(id);dirty=true;throw e}
  redraw()
  return true
 }
 if(action==='create'){
  const name=$('#newRecord').value.trim()
  if(!name)throw Error('Enter a name first.')
  if(!discard())return true
  const made=await send('entities/'+id,'POST',{name})
  redraw()
  toast('Added '+made)
  return true
 }
 if(action==='unmerge'){
  const [into,merged]=id.split(':')
  if(!discard())return true
  await send('entities/split','POST',{id:into,merged})
  redraw()
  toast('Restored '+merged)
  return true
 }
 if(action==='split'){
  const facts=picked(`.evidence input[data-rec="${CSS.escape(id)}"]`).map(Number)
  const name=prompt('Name for the new record',production.find(p.production,id)?.name||'')
  if(name==null||!discard())return true
  const made=await send('entities/split','POST',{id,facts,name})
  redraw()
  toast('Split into '+made)
  return true
 }
 if(action==='regenerate'){
  const r=production.find(p.production,id)
  const scope=[...new Set(r.facts.filter(f=>!f.stale).map(f=>f.passage))]
  // An empty scope would mean the whole manuscript. A targeted action never sends it.
  if(!scope.length)throw Error(r.id+' has no current citations to reanalyze. Use Analyze selected chapters instead.')
  const focusNames=[...new Set([r.name,...r.aliases])].filter(x=>x.length<=160).slice(0,20)
  const categories=r.kind==='character'?['character','wardrobe','relationship']:[r.kind]
  await startScoped({scope,focus:focusNames,categories},'Targeted analysis started for '+r.id+'. Preview and commit the draft when it completes.')
  return true
 }
 if(action==='scoped'){
  let scope
  if(id==='changed')scope=p.production?.changed||[]
  else{
   const chapters=new Set(picked('.chapterPick'))
   scope=(p.structure?.passages||[]).filter(x=>chapters.has(x.chapter)).map(x=>x.id)
  }
  if(!scope.length)throw Error(id==='changed'?'No changed passages.':'Select chapters first.')
  await startScoped({scope,categories:review.runKinds[$('#runKind').value][1]},'Selected analysis started for '+scope.length+' passages.')
  return true
 }
 if(['pickProposal','rejectProposal','allProposals','previewDraft','autoRecords'].includes(action)){
  const box=$('#draftRecords'),draft=box?.draft
  if(!draft)return true
  if(action==='previewDraft'&&draft.run!==id)throw Error('Proposals changed. Review the current run.')
  const cards=[...box.querySelectorAll('[data-proposal]')]
  if(action==='autoRecords'&&(draft.run!==id||dirty))return true
  if(action!=='previewDraft'){
   $('#draftPreview').replaceChildren()
   for(const card of cards){
    if(action==='allProposals'&&card.dataset.choice==='reject')continue
    if(['allProposals','autoRecords'].includes(action)||card.dataset.proposal===id){
     card.dataset.choice=action==='rejectProposal'?'reject':'accept'
     for(const b of card.querySelectorAll('button'))b.setAttribute('aria-pressed',String((b.dataset.act==='pickProposal')===(card.dataset.choice==='accept')))
    }
   }
   if(action!=='autoRecords')return true
  }
  const selected=cards.filter(c=>c.dataset.choice==='accept').map(c=>c.dataset.proposal)
  const result=await proposalPreview(draft,selected)
  if(action==='autoRecords')await reviewAction('commit',result.id+':'+result.base)
  return true
 }
 if(action==='commit'||action==='commitRevision'){
  const [key,base]=id.split(':')
  if(action==='commit'){
   if(!$('#draftPreview [data-act=commit]')||$('#draftPreview [data-act=commit]').dataset.id!==id)throw Error('Preview the current selection first.')
   if(dirty)throw Error('Save workspace edits before committing records.')
   const draft=$('#draftRecords')?.draft
   const latest=await request(db.transaction('projects').objectStore('projects').get(p.key))
   if(!draft||latest?.rev!==p.rev||draft.fingerprint!==await engine.signature(p,digest))throw Error('Project changed. Preview again.')
  }
  if(action==='commitRevision'&&pendingRevision?.compare!==key)throw Error('Preview the revision again.')
  const reply=await (await api('analysis/'+key+'/commit?revision='+base,'POST')).json()
  if(action==='commitRevision')return applyRevision(reply.production)
  const draft=$('#draftRecords')?.draft
  await keep(reply.production,p.key)
  if(draft?.options?.tool==='plan'){
   if(!p.structure?.passages?.length){
    const q=structuredClone(p);q.structure=await structure(q.manuscript);await save(q)
   }
   view='Plan'
   planState=planner.initial(p,p.frames[idx])
   const scope=draft.options.scope||[]
   planState.scope=scope.length?{mode:'chapters',chapters:[...new Set(p.structure.passages.filter(x=>scope.includes(x.id)).map(x=>x.chapter))]}:{mode:'all'}
   try{planState.plan=S.preview(p,planState,rules)}
   catch(e){draw();toast('Records committed. '+e.message);return true}
  }
  draw()
  toast('Production records updated · revision '+reply.production.revision)
  return true
 }
 if(action==='resolve'){
  const [resolution,issue]=id.split(':')
  await send('entities/conflict/'+issue,'PATCH',{resolution})
  redraw()
  return true
 }
 if(action==='dropStale'){
  for(const r of p.production.records.filter(r=>r.facts.some(f=>f.stale)&&!r.locked&&r.status!=='merged'))
   await send('entities/'+r.kind+'/'+r.id,'PATCH',{stale:'remove'})
  redraw()
  return true
 }
 if(action==='handoff'){
  const data=production.handoff(p),problems=production.checkHandoff(data)
  if(problems.length)throw Error('Fix before export · '+problems.slice(0,3).join(' · '))
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,1)],{type:'application/json'}))
  link.download='handoff.vns.json';link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  return true
 }
 if(action==='revise'){
  let text=$('#revisionText').value
  // A textarea reports LF. Keep the manuscript's own CRLF convention when it used one throughout.
  if(/\r\n/.test(p.manuscript)&&!/(^|[^\r])\n|\r(?!\n)/.test(p.manuscript))text=text.replace(/\n/g,'\r\n')
  if(normalizeLines(text)===normalizeLines(p.manuscript))throw Error('No changes to save.')
  if(!text.trim())throw Error('The manuscript is empty.')
  const before=p.structure||await structure(p.manuscript)
  const after=await revise(p.manuscript,before,text)
  pendingRevision={text,before,after}
  if(!p.production?.records.length)return applyRevision(null)
  // Records cite the manuscript, so the server previews which citations move and which go stale.
  if(!server)throw Error('Open the local server link to revise a manuscript with production records.')
  await pull()
  const result=await (await api('analysis/compare','POST',json({project:p.key,revision:p.production.revision,
   before:{manuscript:p.manuscript,passages:spans(before)},after:{manuscript:text,passages:spans(after)}}))).json()
  pendingRevision.compare=result.id
  $('#revisePreview').innerHTML=review.preview(result,'commitRevision')
  return true
 }
 return false
}
// Save the revised manuscript, its outline and moved illustration anchors with the committed records.
async function applyRevision(ws){
 const {text,before,after}=pendingRevision
 pendingRevision=null
 const q=structuredClone(p)
 const moved=production.remapFrames(q.manuscript,text,q.frames)
 Object.assign(q,{manuscript:text,structure:after},ws?{production:ws}:{})
 await save(q)
 focus=null
 draw()
 const changed=after.passages.filter(x=>!before.passages.some(y=>y.id===x.id)).length
 toast(`Revision saved · ${changed} changed passages · ${moved} anchors to check`)
 return true
}
function captureReferenceForms(){
 const forms=new Map()
 const put=(key,field,value,el)=>{
  if(!key)return
  const row=forms.get(key)||{}
  row[field]=value
  if(field==='prompt'&&el){row.draftJob=el.dataset.draftJob||'';row.draftText=el.dataset.draftText||''}
  forms.set(key,row)
 }
 for(const el of document.querySelectorAll('[data-refprompt]'))put(el.dataset.refprompt,'prompt',el.value,el)
 for(const el of document.querySelectorAll('[data-light]'))put(el.dataset.light,'light',el.value)
 for(const el of document.querySelectorAll('[data-angle]'))put(el.dataset.angle,'angle',el.value)
 for(const el of document.querySelectorAll('[data-preset]'))put(el.dataset.preset,'preset',el.value)
 for(const el of document.querySelectorAll('[data-refdep]'))put(el.dataset.refdep,'dep',el.value)
 return forms
}
function restoreReferenceForms(forms){
 for(const [key,row] of forms){
  const prompt=referenceField(key,'refprompt')
  if(prompt&&row.prompt!=null){
   prompt.value=row.prompt
   if(row.draftJob)prompt.dataset.draftJob=row.draftJob
   if(row.draftText)prompt.dataset.draftText=row.draftText
  }
  const light=referenceField(key,'light'),angle=referenceField(key,'angle'),preset=referenceField(key,'preset'),dep=referenceField(key,'refdep')
  if(light&&row.light!=null)light.value=row.light
  if(angle&&row.angle!=null)angle.value=row.angle
  if(preset&&row.preset)preset.value=row.preset
  if(dep&&row.dep!=null)dep.value=row.dep
 }
}
let returnView='Assistant',collapsed=false,badgeTimer
const wide=matchMedia('(min-width:900px)')
wide.onchange=()=>{if(view!=='Assistant')renderDock()}
async function updateBadge(){
 clearTimeout(badgeTimer)
 const badge=$('#badge')
 try{
  const jobs=await (await api('jobs?project='+encodeURIComponent(p.key))).json()
  if(!badge.isConnected)return
  badge.textContent=jobs.filter(j=>['queued','running','paused','unknown','interrupted','recoverable'].includes(j.state)).length
 }catch{badge.textContent='?'}
 if(badge.isConnected)badgeTimer=setTimeout(updateBadge,10000)
}
let scopeRef='',scopeChapters=[],dockProject=null,dockDraft=''
function followScope(){
 const box=$('#assistant')
 if(!box)return
 const frames=[...box.querySelectorAll('[data-scope]')]
 const refs=[...box.querySelectorAll('[data-reference]')]
 let chapter
 for(const x of box.querySelectorAll('[data-chapter]')){
  x.checked=scopeChapters.includes(x.value)
  if(x.checked)chapter=x
 }
 for(const x of refs)x.checked=p.assets[x.value].id===scopeRef
 for(const x of frames)x.checked=!scopeRef&&!chapter&&+x.value===idx
 box.onchange({target:chapter})
}
function renderDock(){
 const dock=$('#dock')
 if(p?.key!==dockProject||['History','Scenes'].includes(view)){scopeRef='';scopeChapters=[]}
 if(dockProject!==p?.key)dockDraft=''
 else if($('#chatText'))dockDraft=$('#chatText').value
 dockProject=p?.key
 const show=p&&(view==='Assistant'||(wide.matches&&!['Settings','Queue'].includes(view)))
 dock.hidden=!show
 if(!show){dock.replaceChildren();return}
 const rail=wide.matches&&collapsed&&view!=='Assistant'
 dock.classList.toggle('rail',rail)
 dock.innerHTML=btn('dock',rail?'Expand Assistant':'Collapse Assistant')+
  (rail?'':assistant.panel(p,idx,diskLink(),settings,btn,esc,S.checkRules(rules).provenance,photo))
 if(!rail){
  assistant.mount(p,diskLink(),api,btn,esc,settings,next=>{
   settings=next
   engine.updateProvider(next)
  })
  followScope()
  const conversation=$('#chatLog')
  if(conversation)conversation.insertAdjacentHTML('afterend',engine.panel(p,settings))
  else dock.insertAdjacentHTML('beforeend',engine.panel(p,settings))
  if($('#engine'))engine.refresh(p,settings,api,digest,showDraft).catch(e=>toast(e.message))
  if(dockDraft&&$('#chatText'))$('#chatText').value=dockDraft
 }
}
let shown=null
function draw(){
 // Redraws inside Settings keep unsaved provider edits. Leaving Settings drops them.
 if(shown==='Settings'&&view!=='Settings')discardProviders()
 shown=view
 sources=[]
 const openRefs=[...document.querySelectorAll('details[data-ref][open]')].map(x=>x.dataset.ref)
 const keptForms=captureReferenceForms()
 const f=p?.frames[idx]
 const nav=$('nav')
 nav.hidden=!p
 const bar=$('#projectBar')
 bar.hidden=!p
 bar.innerHTML=p?`<details id=switcher><summary>${esc(p.title)} ▾</summary><div>${btn('go','Library','Library')}${books.filter(b=>b.key!==p.key).map(b=>btn('open',b.title,b.key)).join('')}</div></details>
 <button data-act=go data-id=Queue aria-label="Queue">Queue <span id=badge>${p.queue.length}</span></button>${btn('go','Settings','Settings')}`:''
 if(p&&server)updateBadge()
 nav.innerHTML=p?navigation(view):''
 const count=p?.frames.filter(x=>x.master).length
 const title=view==='Scenes'?'Scene editor':view==='Plan'?'Storyboard':view
 let html=!p&&view==='Settings'?'<h1>Settings</h1>'+btn('go','Back to library','Library'):p?`<div class=project><small>${esc(p.title)}</small><span>${count} / ${p.frames.length} rendered</span>
 <progress aria-label="Rendered frames" value="${count}" max="${p.frames.length||1}"></progress></div>
 <h1>${view==='Reader'?esc(p.title):title}</h1>`:'<h1>Your library</h1>'
 if(view==='Assistant')html+='<div class=homeBoard><h2>Storyboard</h2>'+p.frames.map(f=>btn('edit',f.id+' · '+f.title,f.id)).join('')+'</div>'
 if(view==='Story'){
  const words=p.manuscript.match(/\S+/g)?.length||0,t=sub.Story
  html+=`<p>${words.toLocaleString()} words · ${p.frames.length} scenes · ${p.assets.length} assets</p>${review.tabs(review.storyTabs,t,'Story')}`
  if(t==='Manuscript')html+=`${outline()}<details class=outline id=sceneIndex><summary>Scene index</summary>
   ${p.frames.map(x=>btn('edit',x.id+' · '+x.title,x.id)).join('')||'No scenes yet.'}</details>
   <details id=reviseBox><summary>Edit manuscript</summary><p>Saving keeps the original and earlier revisions. Unchanged passages keep their IDs and citations. Changed passages are marked for selective reanalysis.</p>
   <label>Manuscript text<textarea id=revisionText>${esc(p.manuscript)}</textarea></label>${btn('revise','Save manuscript revision','','primary')}<div id=revisePreview></div></details>
   <div class="reader source">${source()}</div>`
  if(t==='Story bible')html+=review.overview(p,!!server)+review.chapters(p,settings)
  if(t==='Timeline')html+=review.timeline(p,!!server)
  if(t==='Issues')html+=review.issues(p,!!server)
  if(t==='Story bible'&&p.analysis)html+='<section><h2>Notes</h2><p class=prose id=legacyNotes>'+esc(p.analysis)+'</p></section>'
 }
 if(['Storyboard','Scenes','Plan','History'].includes(view)){
  html+=`<div class=segments>${btn('go','Frames','Storyboard',['Storyboard','Plan'].includes(view)?'primary':'')}${btn('go','Editor','Scenes',view==='Scenes'?'primary':'')}${btn('go','History','History',view==='History'?'primary':'')}</div>`
 }
 if(view==='Storyboard')html+=batchTools('scenes')+`<div class=row>${btn('planOpen','Plan illustrations','','primary')}</div>`
 if(view==='Plan'&&planState?.reader&&planState.plan){
  const chosen=planState.plan.changes.filter(c=>S.actionable(c)&&!planState.deselected.has(c.id)).map(c=>c.id)
  html+=`<p role=status>Preview only. The saved Reader is unchanged.</p>${btn('planBack','Back to plan','','primary')}`+
   reader(S.simulate(p,planState.plan,chosen).frames,S.markers(planState.plan,chosen))
 }else if(view==='Plan')html+=planner.panel(p,planState,rules,settings,!!server)
 if(!p&&view!=='Settings')html+=btn('go','Settings','Settings')
 if(!p&&view!=='Settings')html+=`<div class=start>
 ${file('text','Import manuscript <span>.md · .txt</span>','.md,.markdown,.txt,text/markdown,text/plain')}
 ${btn('new','New story')}${btn('demo','Try demo')}</div>
 <section id=create hidden><h2>New story</h2><label>Title<input id=name></label>
 <div id=sourceOrder></div><label>Manuscript<textarea id=story placeholder="Paste or edit your story"></textarea></label>
 <label>Start a scene at each<select id=split><option value=paragraph>Paragraph</option><option value=heading>Markdown heading</option><option value=line>Nonempty line</option></select></label>
 <p id=count aria-live=polite></p><div class=row>${btn('create','Plan scenes','','primary')}${btn('cancel','Cancel')}</div></section>
 <div class=backup>${file('import','Restore project (.json)','*/*')}
 <span>Open a Studio backup or frame list as a new copy. Export from Settings before clearing browser data. For a disk snapshot, select its project.json together with every file in the project's media folder.</span></div>
 ${server?`<section>${btn('migration','Move library to disk')}<div id=migration></div></section>
 <details><summary>Disk projects</summary><p>Open a new browser copy. Save changes to disk from Settings.</p>${btn('diskList','List disk projects')}<div id=diskList></div></details>`:''}
 <div class=grid>${books.map(b=>`<article>${photo(b.frames.find(x=>x.master)?.master,'Draft')}<h2>${esc(b.title)}</h2><small>${b.frames.length} scenes</small><progress value="${b.frames.filter(x=>x.master).length}" max="${b.frames.length||1}"></progress><div class=row>${btn('open','Open story',b.key)}</div></article>`).join('')}</div>`
 if(view==='Reader')html=`<h1 class=readingTitle>${esc(p.title)}</h1>`+reading.options(p)+reader()
 if(view==='Storyboard')html+=structPanel()+'<div class=grid>'+p.frames.map((x,i)=>card(x).replace('</details></div></article>',`<div class=row>${i?btn('up','Move earlier',x.id):''}${i<p.frames.length-1?btn('down','Move later',x.id):''}</div>
  <div class=row>${btn('structMove','Move anchor',x.id)}${btn('structSplit','Split frame',x.id)}${i<p.frames.length-1?btn('structMerge','Merge with next',x.id):''}${SC.structuralBlock(x).length?btn('frameUnlock','Unlock',x.id):btn('frameLock','Lock',x.id)}</div></details></div></article>`)).join('')+'</div>'
 if(['Scenes','History'].includes(view)){
  html+='<select aria-label="Choose frame" id=choose>'+p.frames.map((x,i)=>`<option value="${i}" ${idx===i?'selected':''}>${label(x)}</option>`).join('')+'</select>'
  if(f)html+=`<div class=pager><button data-act="choose" data-id="${idx-1}" ${idx===0?'disabled':''}>Previous</button>
   <span>${idx+1} / ${p.frames.length}</span><button data-act="choose" data-id="${idx+1}" ${idx===p.frames.length-1?'disabled':''}>Next</button></div>`
  if(!f)html+='No scenes yet. Create a story from the library.'
  else if(view==='Scenes')html+=scene(f)
  else html+=takesGrid(f)
 }
 const assetTab=sub.Assets||(p?.production?'Characters':'Reference images')
 if(view==='Assets'){
  html+=review.tabs(review.assetTabs,assetTab,'Assets')
  if(assetTab!=='Reference images')html+=review.records(p,assetTab,recordFilter,settings,!!server)
 }
 if(view==='Assets'&&assetTab==='Reference images')html+=batchTools('references')+ref.render(p,{btn,photo})
 if(view==='Queue'&&server)html+='<section><h2>Generation history</h2>'+btn('jobs','Refresh jobs')+'<div id=jobList></div></section>'
 if(view==='Queue')html+=`<h2>Planned frames</h2><p>${esc(p.provider)} · CLI export. Export the project and render with studio_render.py (offline check first, then --action submit). Adding scenes never incurs a charge.</p><div class=row>${btn('missing','Queue missing')}${btn('export','Export project')}</div>`+p.frames.filter(x=>p.queue.includes(x.id)).map(x=>`<article>${label(x)}<p>${esc(problems(x).join(' · '))}</p><div class=row>${btn('edit','Review',x.id)}${btn('remove','Remove',x.id)}</div></article>`).join('')
 if(view==='Queue')html='<div class=queueSheet role=region aria-label="Job queue">'+btn('go','Close queue',returnView)+html+'</div>'
 if(view==='Story'&&sub.Story==='Issues')html+='<h2>Frame diagnostics</h2>'+p.frames.map(x=>problems(x).length?'<p>'+btn('edit',x.id,x.id)+' '+esc(problems(x).join(' · '))+'</p>':'').join('')||'No issues detected.'
 if(view==='Settings'&&server)html+='<div id=providerSettings>Loading provider settings…</div>'
 if(view==='Settings'&&!server)html+='<p>For connections and models, start studio_server.py and open its private link.</p>'
 if(view==='Settings'&&p)html+=`<section><h2>Project</h2><label>Render preference<select id=provider>${['SpicyAPI','NanoGPT','Custom','Manual'].map(v=>`<option ${p.provider===v?'selected':''}>${v}</option>`).join('')}</select></label><p>The command-line renderer uses this choice when you export. Server-wide provider settings are separate.</p>${btn('export','Export project','','primary')} ${btn('readingCopy','Export reading copy')}</section>`
 if(view==='Settings'&&server&&p){
  const link=diskLink()
  html+=`<section><h2>Local server</h2>
   <p>Edits stay in this browser until you save a disk revision. ${link?'Linked to '+esc(link.id.slice(0,8))+' · v'+link.revision:'The first save creates a separate project.'}</p>
   <div class=row>${btn('diskSave',link?'Save revision':'Save to disk','','primary')}${link?btn('diskFork','Save as new project'):''}</div>
   <p>Disk saves upload each new image once and keep it as a separate file. No provider requests are made.</p></section>`
  const pending=pendingDisk(p)
  if(pending)html+=`<section><h2>Published disk copy</h2><p>${pending.external?'Browser changes kept separately.':'Verification pending in Library.'} ${esc(pending.id)}</p>${btn('diskOpen','Reopen published copy',pending.id)}</section>`
  if(link)html+=`<section><h2>Production directory</h2>
   <p>Install assistant instructions and the bundled skill in this disk project. Update skill replaces the bundled files.</p>
   <div class=row>${btn('bundle','Production directory')}${btn('updateSkill','Update skill')}</div><p id=bundleResult></p>
   <h2>External changes</h2>${btn('scanChanges','Check for changes')}<div id=externalReview></div></section>
   <section><h2>Disk storage</h2><p>Revisions and image files kept for this project on the server.</p>${btn('diskStorage','Check disk storage')}<div id=diskStorage></div></section>`
 }
 if(view==='Settings')html+=`<section><h2>Appearance</h2>${themeChoice()}<p>Saved in this browser.</p></section>`
 $('main').innerHTML=html
 if(view==='Reader')reading.connect(p,photo)
 renderDock()
 if(view==='Settings'&&server)mountProviders($('#providerSettings'),api,refreshSettings).catch(e=>toast(e.message))
 showRestoreReport()
 for(const id of openRefs)document.querySelector(`details[data-ref="${CSS.escape(id)}"]`)?.setAttribute('open','')
 restoreReferenceForms(keptForms)
 if($("#passage"))excerpt()
 if($('#analysisJob'))analysisStatus()

 if(view==='Story'&&sub.Story==='Timeline'&&server)review.showState(p,api)
 // Load records committed in another tab or seed the server from a restored copy, then redraw once.
 if(server&&['Story','Assets'].includes(view)&&!syncing){
  syncing=true
  pull().then(changed=>{if(changed&&!dirty)redraw()}).catch(e=>toast(e.message)).finally(()=>{syncing=false})
 }
 $('#cited')?.scrollIntoView({block:'center'})
 if(view==='Queue'&&server)receipts(api,p,btn).catch(e=>toast(e.message))
}
async function imageData(blob){
 if(!['image/png','image/jpeg','image/webp'].includes(blob.type)||blob.size>25000000)throw Error('Use PNG, JPEG or WebP up to 25 MB')
 const bitmap=await createImageBitmap(blob);bitmap.close()
 const sha256=await digest(blob)
 return {ref:{sha256,bytes:blob.size,type:blob.type},media:{sha256,blob:blob.slice(0,blob.size,blob.type)}}
}
function dataURL(blob){
 const reader=new FileReader()
 return new Promise((ok,fail)=>{reader.onload=()=>ok(reader.result);reader.onerror=()=>fail(reader.error);reader.readAsDataURL(blob)})
}
async function exported(disk=false,project=p,edited=false,incoming=[]){
 // Embed each stored digest once, including retired frames and structural undo history.
 // A disk revision lists raster images by digest only. Their bytes go to media files. SVG stays embedded.
 const stored=await request(db.transaction('projects').objectStore('projects').get(project.key))
 const saved=edited?project:stored
 if(!stored||stored.rev!==project.rev)throw Error('Changed in another tab. Reopen this project before exporting.')
 const q=portable(saved,disk),nonce=uid().replaceAll('-',''),seen=new Set(),parts=[],cache=new Map(),media=new Map()
 const expected=await manifest(saved)
 q.verification=expected
 const mark=x=>{
  if(disk&&x?.sha256&&RASTER.has(x.type)){delete x.src;if(!linked(x)||urls.get(x.sha256))media.set(x.sha256,x.bytes);return}
  if(x?.sha256&&urls.get(x.sha256)&&!seen.has(x.sha256)){x.src='__vns_'+nonce+'_'+x.sha256+'__';seen.add(x.sha256)}
 }
 q.assets.forEach(a=>{
  mark(a)
  if(a.master)mark(a.master={...a.master})
  ;(a.takes||[]).forEach(t=>{if(t?.image)mark(t.image={...t.image})})
 })
 // The master may be the same object as its selected take, so mark copies.
 allFrames(q).forEach(f=>{
  if(f.master)mark(f.master={...f.master})
  ;(f.takes||[]).forEach(t=>mark(t.image={...t.image}))
 })
 // A portable file must carry every image it lists. Images still downloading after Open copy are not here yet.
 if(!disk&&images(q).some(x=>x.sha256&&!x.src&&!seen.has(x.sha256)&&RASTER.has(x.type)&&!linked(x)))
  throw Error('Some images are not on this device yet. Wait for Open copy to finish downloading them, then export again.')
 const json=JSON.stringify(q);let last=0
 for(const m of json.matchAll(new RegExp('__vns_'+nonce+'_([0-9a-f]{64})__','g'))){
  if(!cache.has(m[1])){
   const rec=await request(db.transaction('media').objectStore('media').get(m[1]))
   if(!rec||await digest(rec.blob)!==m[1])throw Error('Stored image hash mismatch · '+m[1])
   cache.set(m[1],new Blob([await dataURL(rec.blob)]))
  }
  parts.push(json.slice(last,m.index),cache.get(m[1]));last=m.index+m[0].length
 }
 parts.push(json.slice(last))
 const blob=new Blob(parts,{type:'application/json'})
 // Portable exports must stand alone. Disk snapshots can resolve the reserved local files.
 let verification
 try{
  const serialized=JSON.parse(await blob.text())
  const restored=await prepare(serialized,[],!disk,incoming)
  verification=report(expected,restored.parsed,await manifest(restored.q))
  if(!serialized.verification||compareMap(serialized.verification,expected).length){
   verification.ok=false
   verification.source+=' · Missing or changed verification map'
  }
 }catch(e){verification={ok:false,source:'Could not restore this export',integrity:e.message}}
 if(disk)return {blob,media,verification}
 showReport('Check export',verification)
 return blob
}
// A standalone disk snapshot lists raster images by digest. Take their bytes from the matching media files.
// Only names that are digests count. Check size, type and hash, and report every problem before importing.
async function companion(q,files,media,isolated){
 const have=new Set(media.map(m=>m.sha256)),local=sha256=>request(db.transaction('media').objectStore('media').get(sha256))
 const records=new Map()
 // Drive-linked images are accounted for by their link. Every other listed image must arrive with the file.
 for(const x of images(q))if(x.sha256&&!x.src&&!linked(x)&&!have.has(x.sha256))records.set(x.sha256,x)
 const missing=[],corrupt=[],found=[]
 for(const [sha256,x] of records){
  const rec=!isolated&&await local(sha256)
  if(rec&&await digest(rec.blob)===sha256)continue
  const f=files.find(f=>f.name===sha256)
  if(!f){missing.push(sha256);continue}
  const head=new Uint8Array(await f.slice(0,12).arrayBuffer()),ascii=String.fromCharCode(...head)
  const type=head[0]===0x89&&ascii.slice(1,4)==='PNG'?'image/png':head[0]===0xff&&head[1]===0xd8&&head[2]===0xff?'image/jpeg':ascii.slice(0,4)==='RIFF'&&ascii.slice(8,12)==='WEBP'?'image/webp':null
  if(!type||(x.type&&x.type!==type)||(x.bytes!=null&&x.bytes!==f.size)||f.size>25000000||await digest(f)!==sha256){corrupt.push(sha256);continue}
  found.push({sha256,blob:f.slice(0,f.size,type)})
 }
 if(missing.length||corrupt.length)throw Error(`Nothing imported. ${missing.length} image file${missing.length===1?' is':'s are'} missing and ${corrupt.length} ${corrupt.length===1?'is':'are'} damaged. Select project.json with every file in its media folder.`)
 return found
}
let restoreReport=null
function showRestoreReport(){
 if(p&&view==='Storyboard'&&restoreReport?.key===p.key&&p.rev===restoreReport.rev)showReport('Restore project',restoreReport.result)
}
function showReport(title,result){
 $('#transferReport')?.remove()
 const box=document.createElement('aside')
 box.id='transferReport'
 box.setAttribute('role','status')
 box.className=result.ok?'verified':'mismatch'
 const bold=document.createElement('b')
 bold.textContent=title
 box.append(bold,document.createElement('br'),result.source,document.createElement('br'),result.integrity)
 $('main').prepend(box)
 if(title==='Check export')box.scrollIntoView({block:'start'})
}
async function prepare(input,files,isolated=false,incoming=[]){
 const q=portable(input)
 if(!Array.isArray(q.frames)||!Array.isArray(q.assets))throw Error('Expected a Studio project')
 const media=await extract(q)
 const parsed=await manifest(q)
 check(q)
 q.structure=await structure(q.manuscript,q.structure)
 if(files)media.push(...await companion(q,files,[...media,...incoming],isolated))
 return {q,media,parsed}
}
async function install(input,files=[],verify=false){
 if(Array.isArray(input))input={format:'vns/1',title:'Imported manifest',manuscript:'',assets:[],frames:input,queue:[],provider:'SpicyAPI'}
 const {q,media,parsed}=await prepare(input,files)
 q.key=uid();q.rev=0
 try{localStorage.setItem('vns-local-'+q.key,'1')}catch{/* Unknown history requires a server hold. */}
 await save(q,media);view='Storyboard';idx=0
 if(verify){
  const stored=await request(db.transaction('projects').objectStore('projects').get(q.key))
  const result=report(input.verification,parsed,await manifest(stored))
  restoreReport={key:q.key,rev:q.rev,result,integrity:result.integrity}
  if(!files)result.integrity='Checking disk images…'
 }
 Object.assign(sub,{Story:'Manuscript',Assets:null});recordFilter='all';focus=null
}
const heading=/^\uFEFF? {0,3}#{1,6}[ \t]+(.+?)\s*$/
function passages(){
 const mode=$('#split').value,groups=[]
 let group,title=''
 $('#story').value.split('\n').forEach((line,i)=>{
  const match=line.match(heading)
  if(mode!=='line'&&match){title=match[1];group=null;return}
  if(!line.trim()){if(mode==='paragraph')group=null;return}
  if(!group||mode==='line'){
   group={source_lines:[i+1,i+1],title:(title||line.trim()).slice(0,48)}
   groups.push(group);title=''
  }
  group.source_lines[1]=i+1
 })
 return groups
}
function fillDraft(){
 const text=combine(sources)
 $('#story').value=normalizeLines(text)
 $('#sourceOrder').innerHTML=sources.map((f,i)=>`<div class=row><span>${esc(f.name)}</span>${i?btn('earlier','Move up',i):''}</div>`).join('')
 $('#name').value=text.match(/^\uFEFF? {0,3}#[ \t]+(.+)$/m)?.[1].trim()||sources[0].name.replace(/\.[^.]+$/,'')
 preview()
}
function preview(){
 const n=passages().length
 $('#count').textContent=n?n+' draft scene'+(n===1?'':'s'):'Add story text to plan scenes.'
}
async function assetBytes(asset){
 const rec=await request(db.transaction('media').objectStore('media').get(asset.sha256))
 if(!rec||!['image/png','image/jpeg','image/webp'].includes(rec.blob.type))throw Error('Bind local PNG, JPEG or WebP references first.')
 return {digest:asset.sha256,data:(await dataURL(rec.blob)).split(',')[1]}
}
// Phase 6. Bytes for one input by digest: an asset master or an earlier frame's selected take.
async function mediaBytes(sha256){
 const rec=sha256&&await request(db.transaction('media').objectStore('media').get(sha256))
 if(!rec||!RASTER.has(rec.blob.type))throw Error('Bind local PNG, JPEG or WebP references first.')
 const data=(await dataURL(rec.blob)).split(',')[1]
 if(await digest(rec.blob)!==sha256)throw Error('Reference image hash mismatch.')
 return {digest:sha256,data}
}
function reviewText(result){
 const dialog=document.createElement('dialog')
 dialog.className='draft'
 dialog.innerHTML='<h2>Review draft</h2><textarea aria-label="Generated draft"></textarea><div class=row><button>Close</button><button class=primary>Use draft</button></div>'
 const field=dialog.querySelector('textarea')
 if(result.task==='analysis')dialog.querySelector('.primary').hidden=true
 field.value=result.text
 dialog.querySelector('button').onclick=()=>dialog.close()
 dialog.querySelector('.primary').onclick=()=>{
  const asset=result.task==='prompts'&&p.assets.find(a=>a.id===result.target)
  if(asset){
   const q=structuredClone(p)
   ref.applyText(q.assets.find(a=>a.id===asset.id),field.value,field.value===result.text?result.id:'manual')
   dialog.close()
   run('refApply','',q)
   return
  }
  const index=p.frames.findIndex(f=>f.id===result.target)
  if(result.task==='prompts'&&index<0){dialog.close();toast('Scene no longer available.');return}
  if(result.task==='prompts')idx=index
  view='Scenes'
  draw()
  const target=$('#prompt')
  target.value=field.value
  dirty=true
  dialog.close()
  target.focus()
 }
 dialog.onclose=()=>dialog.remove()
 document.body.append(dialog)
 dialog.showModal()
}
async function registerImage(result){
 const q=structuredClone(p)
 const match=result.image.match(DATA)
 if(!match)throw Error('Invalid generated image.')
 const packed=await imageData(new Blob([decode(match[2])],{type:match[1]}))
 const refImage=packed.ref,media=[packed.media]
 let legacy=false
 if(result.task==='references'){
  const placed=ref.placeJob(q,result,refImage,new Date().toISOString(),'R'+uid())
  if(!placed){toast('Take already saved.');return}
  legacy=placed.created
 }else{
  const frame=q.frames.find(f=>f.id===result.target)
  if(!frame)throw Error('Scene no longer available.')
  const d=result.detail||{}
  const inputs=(d.inputs||[]).map(x=>({slot:x.slot,role:x.role,...(x.source==='previous'?{previous:{frame:x.id,version:x.version,digest:x.digest}}:{asset:x.id}),digest:x.digest}))
  const take=SC.addTake(frame,refImage,{job:result.id,cost:result.cost??null,promptVersion:d.prompt_version,inputs,settings:d.settings||null},new Date().toISOString())
  if(!take){toast('Take already saved.');return}
  // A job submitted before a split lands on the frame that kept the ID, flagged for review.
  if(result.created&&SC.splitSince(frame,result.created))SC.addFlag(frame,SC.FLAGS.split)
 }
 await save(q,media,true)
 if(!dirty&&!$('#batchPicker #batchSummary')&&(view==='History'||view==='Assets'||result.batch&&view==='Storyboard'))draw()
 toast(result.task!=='references'?'New take in History. Master unchanged.':legacy?'Saved as a new manual reference. Master unchanged.':'Take added. Master unchanged.')
}
// Refresh only provider labels. Keep draft inputs intact and never replay the request.
async function withCurrentProvider(send){
 try{return await send()}
 catch(e){
  if(e.message.startsWith('Provider settings changed')){
   if(!await refreshSettings())throw Error('Provider settings changed in another window, but Studio could not load them. Check the connection and try again.')
   engine.updateProvider(settings)
   for(const box of document.querySelectorAll('.generate'))box.outerHTML=generateButton(box.querySelector('button').dataset.id,settings,p?.frames[idx])
  }
  throw e
 }
}

// Phase 4 planner. Planning is local. Beat extraction runs through Assistant.
function planRedraw(){
 const open=[...document.querySelectorAll('.planrow details[open]')].map(x=>x.dataset.change)
 const panels=['planManual'].filter(id=>$('#'+id)?.open),y=scrollY
 draw()
 for(const id of open)document.querySelector(`.planrow details[data-change="${CSS.escape(id)}"]`)?.setAttribute('open','')
 for(const id of panels)$('#'+id)?.setAttribute('open','')
 scrollTo(0,y)
}
function planChange(candidate){
 return planState.plan?.changes.find(c=>c.candidate===candidate)
}
// Save the planner inputs as the project's draft, then preview against the saved revision.
async function planPreview(){
 const draft={scope:planState.scope,settings:planState.settings,edits:planState.edits,instruction:planState.instruction}
 if(JSON.stringify(draft)!==JSON.stringify(p.storyboard?.draft??null)){
  const q=structuredClone(p)
  q.storyboard??={version:1,settings:{density:'Balanced'}}
  q.storyboard.draft=structuredClone(draft)
  await save(q,[],true)
 }
 const plan=S.preview(p,planState,rules)
 const ids=new Set(plan.changes.map(c=>c.id))
 planState.deselected=new Set([...planState.deselected].filter(x=>ids.has(x)))
 planState.plan=plan
 dirty=false
}
async function planAction(action,id){
 if(!action.startsWith('plan'))return false
 if(action==='planOpen'){
  if(!discard())return true
  view='Plan';planState=planner.initial(p,p.frames[idx])
  if(p.structure?.passages?.length)try{planState.plan=S.preview(p,planState,rules)}catch(e){toast(e.message)}
  draw();scrollTo(0,0)
  return true
 }
 if(!planState)return true
 planState=planner.form(planState)
 const edits=planState.edits
 const toggle=(list,x,on)=>{const i=list.indexOf(x);if(on&&i<0)list.push(x);if(!on&&i>=0)list.splice(i,1)}
 if(action==='planForm'){planState.plan=null;planRedraw();return true}
 if(action==='planBack'){planState.reader=false;draw();return true}
 if(action==='planReader'){
  if(!planState.plan)throw Error('Preview the plan first.')
  planState.reader=true;draw();scrollTo(0,0)
  return true
 }
 if(action==='planOutline'){
  const q=structuredClone(p)
  q.structure=await structure(q.manuscript,q.structure)
  await save(q,[],true)
  planState=planner.initial(p,p.frames[idx])
  draw()
  return true
 }
 if(action==='planDefault'){
  const q=structuredClone(p)
  q.storyboard??={version:1}
  q.storyboard.settings={density:planState.settings.density,target:planState.settings.target,perChapter:planState.settings.perChapter}
  await save(q,[],true)
  toast(planState.settings.density+' is now the project default.')
  planRedraw()
  return true
 }
 if(action==='planPin'){
  // Unpin removes a draft pin, or records that an applied pin should be removed.
  const c=planChange(id)
  if(c?.pinned){
   toggle(edits.pins,id,false)
   if(p.frames.some(f=>f.id===c.frame&&f.pinned))toggle(edits.unpins,id,true)
  }
  else if(c?.unpin)toggle(edits.unpins,id,false)
  else{toggle(edits.unpins,id,false);toggle(edits.pins,id,true);toggle(edits.excluded,id,false)}
 }
 if(action==='planExclude'){toggle(edits.excluded,id,true);toggle(edits.pins,id,false)}
 if(action==='planSplit')toggle(edits.split,id,true)
 if(action==='planCombine'){
  const pair=id.split('|')
  edits.combine.push(pair);for(const x of pair)toggle(edits.split,x,false)
 }
 if(action==='planMove'){
  const [candidate,dir]=id.split('|'),c=planChange(candidate),pl=c?.plan?.placement
  if(!pl)throw Error('Preview the plan again.')
  const list=S.positions(p,pl.passage)
  let i=list.findIndex(x=>x.start+x.quote.length>=S.anchorOffset(pl))
  if(i<0)i=list.length-1
  const next=list[i+Number(dir)]
  if(!next)throw Error('No sentence '+(dir<0?'before':'after')+' this one nearby.')
  edits.moves[candidate]=next
 }
 if(action==='planRelocate'){
  const c=planState.plan?.changes.find(x=>x.frame===id)
  if(!c?.relocate)throw Error('Preview the plan again.')
  const choice=planner.relocations(p,c)[+$('#relocate-'+CSS.escape(id)).value]
  edits.relocate[id]={passage:choice.passage,start:choice.start,quote:choice.quote}
 }
 if(action==='planAdd'){
  const passage=p.structure.passages.find(x=>x.id===$('#manPassage').value),quote=$('#manQuote').value
  if(!passage||!quote.trim())throw Error('Choose a passage and enter a quote from it.')
  const text=p.manuscript.slice(passage.start,passage.end)
  if(text.indexOf(quote)<0||text.indexOf(quote)!==text.lastIndexOf(quote))throw Error('The quote must appear exactly once in the passage.')
  // Manual IDs are unique across planner sessions, applied frames and retired frames.
  const sb=p.storyboard||{},used=new Set([...edits.added.map(x=>x.id),...p.frames.map(f=>f.plan?.candidate),...(sb.retired||[]).map(r=>r.frame.plan?.candidate),
   ...(sb.revisions||[]).flatMap(r=>(r.edits?.added||[]).map(x=>x.id))])
  let n=1;while(used.has('MAN'+String(n).padStart(3,'0')))n++
  const made='MAN'+String(n).padStart(3,'0')
  edits.added.push({id:made,passage:passage.id,quote,type:$('#manType').value,value:$('#manValue').value.trim()||quote.slice(0,120)})
  edits.pins.push(made)
 }
 if(action==='planBrief'){
  const fields={}
  for(const x of document.querySelectorAll('[data-brief]'))if(x.dataset.cand===id)fields[x.dataset.brief]=x.value
  edits.briefs[id]=fields
 }
 if(action==='planApply'){
  if(!planState.plan)throw Error('Preview the plan first.')
  // Another tab may have saved. A preview always matches the stored revision and source.
  const stored=await request(db.transaction('projects').objectStore('projects').get(p.key))
  if(!stored||stored.rev!==planState.plan.base.rev||stored.manuscript!==p.manuscript||stored.structure?.sha256!==planState.plan.source.sha256){
   if(stored){await hydrate(images(stored));p=stored}
   planState.plan=null;planRedraw()
   throw Error('The project changed since this preview. Preview the plan again.')
  }
  const chosen=planState.plan.changes.filter(c=>S.actionable(c)&&!planState.deselected.has(c.id)).map(c=>c.id)
  if(!chosen.length)throw Error('Select changes to apply.')
  const out=S.apply(p,planState.plan,chosen)
  await save(out.project)
  // Keep the applied choices so the follow-up preview shows only what is still outstanding.
  planState={...planState,plan:null,deselected:new Set(),reader:false,result:{plan:out.plan,changed:out.changed,firstUnresolved:out.firstUnresolved}}
  try{planState.plan=S.preview(p,planState,rules)}catch{}
  draw();scrollTo(0,0)
  return true
 }
 if(action==='planUndo'){
  const check=S.undoPreview(p)
  if(!check)throw Error('Nothing to undo.')
  const list=check.conflicts.map(c=>c.frame+' '+c.field+' · '+c.change).slice(0,12)
  if(!confirm('Undo '+check.plan+'?'+(list.length?'\n\nChanged since it was applied:\n'+list.join('\n'):'')))return true
  await save(S.undo(p))
  planState={...planState,result:null}
  try{planState.plan=S.preview(p,planState,rules)}catch{planState.plan=null}
  draw()
  toast('Undid '+check.plan)
  return true
 }
 if(action==='planRestore'){
  await save(S.restoreRetired(p,id))
  try{planState.plan=S.preview(p,planState,rules)}catch{planState.plan=null}
  planRedraw()
  toast('Restored '+id)
  return true
 }
 // planPreview and every proposal edit save the draft and preview again.
 planState.result=null
 await planPreview()
 planRedraw()
 return true
}

function referenceField(key,name){
 return document.querySelector(`[data-${name}="${CSS.escape(key)}"]`)
}
function referenceAsset(q,key,apply){
 const plan=ref.listing(q).plan
 const need=plan.needs.find(n=>n.id===key)
 let asset=q.assets.find(a=>a.id===key)||(need&&q.assets.find(a=>a.need===need.id&&!a.archived))
 if(!asset&&need)asset=ref.ensure(q,need,'R'+uid())
 if(!asset)throw Error('Unknown reference')
 if(!apply)return asset
 const prompt=referenceField(key,'refprompt'),light=referenceField(key,'light'),angle=referenceField(key,'angle'),preset=referenceField(key,'preset')
 if(prompt)ref.applyText(asset,prompt.value,prompt.dataset.draftJob&&prompt.value===prompt.dataset.draftText?prompt.dataset.draftJob:'manual')
 if(light)asset.lighting=light.value||null
 if(angle)asset.angle=angle.value||null
 if(preset&&['free','face','figure'].includes(preset.value))asset.preset=preset.value
 return asset
}
async function referenceAction(action,id,blob){
 if(action==='refApply'){await save(blob);view='Assets';sub.Assets='Reference images';draw();return}
 const now=()=>new Date().toISOString()
 if(action==='refManual'){
  const q=structuredClone(p)
  ref.manual(q,$('#refname')?.value,'R'+uid())
  await save(q);draw();return
 }
 if(action==='refCompare'){compare(p.assets.find(a=>a.id===id),photo);return}
 const q=structuredClone(p)
 const key=action==='refUnbind'||action==='refSelect'||action==='refApprove'?id.split(':')[0]:id
 const apply=['refSave','refBind','refUnbind','refUpload','refDraft','refGenerate'].includes(action)
 const asset=referenceAsset(q,key,apply)
 const names=new Map(ref.listing(q).plan.needs.map(n=>[n.id,n.name+' · '+n.purpose]))
 if(action==='refSave'||action==='refBind'||action==='refUnbind'){
  if(action==='refBind')ref.bindDependency(asset,q.assets.find(a=>a.id===referenceField(id,'refdep')?.value))
  if(action==='refUnbind'){
   const need=ref.listing(q).plan.needs.find(n=>n.id===asset.need)
   ref.unbindDependency(asset,+id.split(':')[1],need?.depends||[])
  }
  await save(q);draw();return
 }
 if(action==='refUpload'){
  const packed=await imageData(blob)
  if(!ref.addTake(asset,packed.ref,{upload:true},now()))throw Error('Take already saved.')
  await save(q,[packed.media])
  toast('Take added. Master unchanged.')
  draw();return
 }
 if(action==='refSelect'){
  ref.selectMaster(asset,id.split(':')[1],now())
  await save(q)
  toast('Master selected. Nothing was approved.')
  draw();return
 }
 if(action==='refApprove'){
  const version=id.split(':')[1]
  if(!confirm('Record your approval of '+asset.id+' '+version+'?'))return
  ref.approve(asset,version,now())
  await save(q)
  toast('Approval recorded. The master was not changed.')
  draw();return
 }
 if(action==='refLock'){ref.setLock(asset,!asset.locked,now());await save(q);draw();return}
 if(action==='refArchive'){ref.archive(q,asset);await save(q);draw();return}
 if(action==='refRestore'){ref.restore(asset);await save(q);draw();return}
 if(action==='refDraft'||action==='refGenerate'){
  if(!settings)throw Error('Open the local server link to generate.')
  if(action==='refGenerate'&&!ref.tagsMatch(asset.prompt.text,asset.depends.length))throw Error('Match @image tags to the dependency slots.')
  const preview=action==='refGenerate'?ref.slots(asset.depends,q.assets,names).map(s=>s.digest):null
  const promptText=asset.prompt.text
  await save(q)
  const live=p.assets.find(a=>a.id===asset.id)
  if(action==='refDraft'){
   const text=ref.draftSource(p,live,ref.listing(p).plan.needs.find(n=>n.id===live.need))
   const job=await withCurrentProvider(()=>submitDraft(api,p,live,text,settings))
   toast('Started. Results are available in Queue.')
   draw()
   monitor(api,job,result=>run('received','',{result,key:p.key,field:'[data-refprompt="'+CSS.escape(live.id)+'"]',original:promptText}),toast)
   return
  }
  ref.assertCurrent(live.depends,p.assets,preview,names)
  const job=await withCurrentProvider(()=>submitReference(api,p,live,live.depends,settings,assetBytes,preview,names))
  toast('Started. Results are available in Queue.')
  monitor(api,job,result=>run('received','',{result,key:p.key}),toast)
  return
 }
}
// Selection uses saved prompts only. A quote is optional and never starts generation.
const watched=new Set()
let picking=null,batchTimer
function batchTools(task){
 if(!server||!settings)return ''
 return `<div class=row>${btn('batchSelect','Select',task)}${btn('batchMissing','Select missing',task)}</div><div id=batchPicker></div>`
}
const batchTargets=(q,task)=>task==='scenes'?q.frames:q.assets
const activity=async key=>(await api('batches/activity?project='+encodeURIComponent(key))).json()
async function showSelection(task,missing,retry=null){
 if(dirty)throw Error('Save edits before selecting a batch.')
 const box=$('#batchPicker'),project=p
 const busy=await (await api('jobs?project='+encodeURIComponent(project.key))).json()
 const rows=[]
 const targets=task==='references'?ref.listing(project):null
 const items=targets?[...targets.rows.map(r=>r.asset||{id:r.key,label:r.need.name,unprepared:true}),...targets.manual]:project.frames
 for(const item of items){
  if(item.archived||item.status==='archived')continue
  const profile=task==='scenes'?SC.renderProfile(settings,item):settings.defaults.references
  const row={id:item.id,title:item.title||item.label||'',profile,missing:task==='scenes'?!item.master:!ref.masterDigest(item)}
  try{
   if(busy.some(j=>j.task===task&&j.target===item.id&&['running','queued','paused','unknown','interrupted','recoverable'].includes(j.state)))throw Error('Check the existing job in Queue.')
   if(item.unprepared)throw Error('Save a reference prompt first.')
   const source=settings.profiles[profile.provider]
   if(!source?.base||profile.provider!=='custom_image'&&source.source==='unset')throw Error('Configure this image provider in Settings.')
   const data=await batchRequest(project,item,task,settings,async digest=>{
    const rec=await request(db.transaction('media').objectStore('media').get(digest))
    if(!rec||!RASTER.has(rec.blob.type))throw Error('A local reference image is missing.')
    if(rec.blob.size>settings.limits[profile.provider].bytes)throw Error('Reference exceeds provider limit.')
    return {digest,data:''}
   })
   row.input=JSON.stringify({...data,id:null})
  }catch(e){row.reason=e.message}
  rows.push(row)
 }
 if(!box?.isConnected)return
 picking={task,rows,key:project.key,revision:settings.revision}
 box.innerHTML=`<section><h2>Batch selection</h2>${rows.map((r,i)=>`<label class=batchPick>
 <input type=checkbox data-batch-pick value="${i}" ${(missing&&r.missing)||retry===r.id?'checked':''}>
 <span><b>${esc(r.id)} · ${esc(r.title)}</b><small>${esc(r.profile.provider)} · ${esc(r.profile.model)}</small>
 <small id="quote${i}">${esc(r.reason||'Ready')}</small></span></label>`).join('')||'No items yet.'}
 <div id=batchSummary aria-live=polite></div><div class=row>${btn('batchEstimate','Get estimates')}${btn('batchSubmit','Submit batch','','primary')}${btn('batchClose','Close selection')}</div></section>`
 batchSummary()
}
function selectedRows(){
 return [...document.querySelectorAll('[data-batch-pick]:checked')].map(t=>picking.rows[+t.value])
}
function batchSummary(){
 const rows=selectedRows(),ready=rows.filter(r=>!r.reason),quoted=ready.filter(r=>r.quote!=null)
 $('#batchSummary').textContent=rows.length+' selected · '+ready.length+' ready · '+(rows.length-ready.length)+' blocked'+
  (quoted.length?' · Estimated $'+Number(quoted.reduce((sum,r)=>sum+Number(r.quote),0).toPrecision(12))+' for '+quoted.length+' items':'')
 for(const b of document.querySelectorAll('#batchPicker [data-act=batchSubmit],#batchPicker [data-act=batchEstimate]'))b.disabled=!ready.length
}
async function batchAction(action,id){
 if(action==='batchRetry'){
  const job=await (await api('jobs/'+id)).json()
  if(job.project!==p.key||job.state!=='failed')throw Error('Refresh Queue before retrying.')
  if(!batchTargets(p,job.task).some(x=>x.id===job.target&&!x.archived&&x.status!=='archived'))throw Error('The target is no longer available.')
  view=job.task==='references'?'Assets':'Storyboard'
  if(view==='Assets')sub.Assets='Reference images'
  draw()
  await showSelection(job.task,false,job.target)
  $('#batchPicker')?.scrollIntoView()
  return
 }
 if(action==='batchSelect'||action==='batchMissing')return showSelection(id,action==='batchMissing')
 if(action==='batchClose'){$('#batchPicker').replaceChildren();picking=null;return}
 if(action==='batchWatch')return collectBatch(id)
 const command={batchPause:'pause',batchResume:'resume',batchCancel:'cancel'}[action]
 if(command){
  await api('batches/'+id+'/'+command,'POST')
  watchBatches(p.key)
  return receipts(api,p,btn)
 }
 if(dirty||picking?.key!==p.key||picking.revision!==settings.revision)throw Error('Save changes and select the batch again.')
 const {task,rows}=picking,items=[]
 for(const row of selectedRows().filter(r=>!r.reason)){
  const item=batchTargets(p,task).find(x=>x.id===row.id)
  const data=await batchRequest(p,item,task,settings,mediaBytes)
  const light={...data,id:null,references:data.references.map(r=>({digest:r.digest,data:''}))}
  if(JSON.stringify(light)!==row.input)throw Error(row.id+' changed. Select the batch again.')
  if(action==='batchEstimate'){
   const label=$('#quote'+rows.indexOf(row))
   try{
    row.quote=(await (await api('jobs/estimate','POST',json(data))).json()).estimate
    label.textContent=row.quote==null?'No estimate':'Estimated $'+row.quote
   }catch{row.quote=null;label.textContent='Estimate unavailable'}
  }else items.push(data)
 }
 if(action==='batchEstimate'){batchSummary();return}
 if(!items.length)throw Error('Select at least one ready item.')
 const latest=await request(db.transaction('projects').objectStore('projects').get(p.key))
 if(!latest||latest.rev!==p.rev)throw Error('Project changed in another tab. Reopen it before submitting.')
 const payload=json({revision:p.rev,items,disk:diskLink()})
 if(payload.size>server.limit)throw Error('Batch exceeds 128 MiB. Select fewer items.')
 // A lost response can still mean the server accepted the batch.
 if(task==='scenes')for(const item of items)localStorage.setItem(workKey(item.target),'pending')
 await withCurrentProvider(()=>api('batches','POST',payload))
 picking=null
 view='Queue';draw();scrollTo(0,0)
 watchBatches(p.key)
 toast(items.length+' queued')
}
async function syncBatch(q,rows){
 const items={}
 for(const j of rows||await activity(q.key)){
  if(!['queued','paused'].includes(j.state)||q.rev<=j.synced)continue
  const item=batchTargets(q,j.task).find(i=>i.id===j.target)
  try{
   items[j.id]=await batchRequest(q,item,j.task,settings,async digest=>{
    const rec=await request(db.transaction('media').objectStore('media').get(digest))
    if(!rec)throw Error('Missing media')
    return {digest,data:''}
   })
  }catch{items[j.id]=null}
 }
 if(Object.keys(items).length)await api('batches/sync','POST',json({project:q.key,revision:q.rev,items}))
}
function watchBatches(key,delay=300){
 watched.add(key)
 clearTimeout(batchTimer)
 batchTimer=setTimeout(()=>run('batchWatch',key),delay)
}
async function collectBatch(key){
 if(p?.key!==key||!server)return
 let pending=true // Only a successful activity read can establish that the queue is idle.
 try{
  const rows=await activity(key)
  pending=rows.some(j=>['queued','running'].includes(j.state))
  if(settings)await syncBatch(p,rows)
  const saved=new Set([...p.frames,...p.assets].flatMap(x=>(x.takes||[]).map(t=>t.job)))
  for(const j of rows){
   if(j.state!=='complete'||saved.has(j.id))continue
   if(!batchTargets(p,j.task).some(x=>x.id===j.target))continue
   try{await registerImage(await (await api('jobs/'+j.id)).json())}
   catch{toast('Could not save '+j.target+'. Open its result in Queue.')}
  }
  if(view==='Queue'&&!$('#jobList details[open]'))await receipts(api,p,btn)
  if(!pending&&!rows.some(j=>j.state==='paused'))watched.delete(key)
 }finally{
  if(pending&&p?.key===key)watchBatches(key,2000)
 }
}

// The server answers Send only after every segment and Agent step. That request runs outside the
// action queue so navigation and other actions stay responsive. Its saved revision is applied
// through the queue with the same local revision checks.
let chatBusy=false
async function chatSaved({saved,project,localRevision,link}){
 localStorage.setItem(pendingKey(project),JSON.stringify({id:link.id,revision:saved.revision,external:true}))
 try{
  const response=await api('projects/'+link.id)
  if(Number(response.headers.get('X-Studio-Revision'))!==saved.revision)throw Error()
  const {q,media,parsed}=await prepare(await response.json(),null)
  if(compareMap(parsed,await manifest(q)).length)throw Error()
  if(p!==project||p.rev!==localRevision||dirty)throw Error()
  q.key=project.key;q.rev=localRevision
  await save(q,media)
  idx=Math.max(0,q.frames.findIndex(f=>f.id===project.frames[idx]?.id))
  linkDisk({id:link.id,revision:saved.revision},q)
  localStorage.removeItem(pendingKey(q))
  draw()
  toast('Saved disk revision '+saved.revision)
 }catch{throw Error('Disk saved. Use Settings → Reopen published copy to recover separately.')}
}
async function firstSave(project){
 if(pendingDisk(project)||dirty)throw Error('Finish the pending save first.')
 const create=async()=>{
  if(diskLink(project))throw Error('Another tab saved this project. Reopen Assistant.')
  const saved=await publish(null,await exported(true))
  linkDisk(saved,project)
  return saved
 }
 return navigator.locks? navigator.locks.request(pendingKey(project),create):create()
}
async function chatAction(action,id,blob){
 if(action==='chatSaved')return chatSaved(blob)
 const box=$('#assistant'),project=p
 if(!box)return
 if(dirty&&['chatFrame','chatReference'].includes(action)&&!discard())return
 let link=diskLink(),path=link&&'projects/'+link.id+'/assistant'
 if(!link&&action==='chatDelete')throw Error('No saved conversation yet.')
 const thread=$('#chatThread').value
 if(action==='chatFrame'){
  const i=p.frames.findIndex(f=>f.id===id)
  if(i<0)throw Error('Frame no longer active.')
  idx=i;view='Scenes';draw();return
 }
 if(action==='chatReference'){view='Assets';sub.Assets='Reference images';draw()
  const row=[...document.querySelectorAll('details[data-ref]')].find(x=>x.querySelector('[data-act=openRefChat]')?.dataset.id===id)
  if(row){row.open=true;row.scrollIntoView()}
  return
 }
 if(action==='chatEligible'||action==='chatDeselect'){
  box.querySelectorAll('[data-turn="'+id+'"] [data-accept]').forEach(x=>x.checked=action==='chatEligible')
  return
 }
 if(action==='chatProject'){
  box.querySelectorAll('[data-scope],[data-reference]').forEach(x=>x.checked=true)
  $('#chatMissing').checked=false;box.onchange({});return
 }
 if(action==='chatRefresh')return box.refresh()
 if(action==='chatNew')return box.newChat()
 if(action==='chatDelete'){
  if(thread&&confirm('Delete this conversation? Applied edits and their history remain.')){
   await api(path+'/threads/'+thread,'DELETE')
   await box.newChat()
  }
  return
 }
 if(action==='chatAll'||action==='chatNone'){
  for(const el of box.querySelectorAll('[data-scope]'))el.checked=action==='chatAll'
  box.onchange({})
  return
 }
 const frames=assistant.scope(p)
 if(action==='chatCheck'){
  const assets=assistant.references(project)
  if(!frames.length&&!assets.length)throw Error('Select frames or references to check.')
  const jobs=await (await api('jobs?project='+encodeURIComponent(project.key))).json()
  const now=assistant.scope(project)
  if(!box.isConnected||project!==p||frames.length!==now.length||frames.some((f,i)=>f!==now[i]))return
  const chosen=assistant.references(project)
  if(assets.length!==chosen.length||assets.some((a,i)=>a!==chosen[i]))return
  const report=assistant.diagnostics(frames,jobs,f=>{
   const issues=problems(f)
   try{SC.sendable(project,f)}catch(e){issues.push(e.message)}
   if(f.master?.sha256&&!urls.has(f.master.sha256))issues.push('Missing local master bytes')
   return issues
  })
  for(const asset of assets){
   const issues=[!asset.prompt?.text?.trim()?'Missing reference prompt':'',
    !ref.masterDigest(asset)?'Missing master':!urls.has(ref.masterDigest(asset))?'Missing local master bytes':'',
    ref.dependencyBlock(asset.depends||[],project.assets)].filter(Boolean)
   report.push({id:asset.id,issues,jobs:jobs.filter(j=>j.task==='references'&&j.target===asset.id&&j.state!=='complete')
    .map(j=>[j.state,j.id,j.error].filter(Boolean).join(' · '))})
  }
  $('#chatChecks').innerHTML=report.map(r=>`<article><strong>${esc(r.id)}</strong>
   <p>${esc(r.issues.join(' · ')||'No issues detected')}</p>
   ${r.jobs.map(j=>`<p>${esc(j)}</p>`).join('')}</article>`).join('')+
   (report.some(r=>r.jobs.length)?'<p>Check existing jobs in Queue before retrying. No jobs submitted.</p>'+btn('go','Open Queue','Queue'):'')
  return
 }
 if(action==='chatFind'){
  const asset=p.assets[$('#chatAsset').value]
  if(!asset)throw Error('Choose a reference.')
  const dependents=assistant.references(p).filter(a=>a.depends?.some(i=>ref.resolve(p.assets,i)?.id===asset.id))
  $('#chatMatches').textContent=(dependents.length?'Dependent references · '+dependents.map(a=>a.id).join(', ')+' / ':'')+'Master '+(asset.sha256||'missing')+' · '+(frames.flatMap(f=>f.inputs.filter(i=>i.asset===asset.id)
   .map(i=>f.id+' · @image'+i.slot+' · '+i.role+' · '+(i.digest||'unversioned'))).join(' / ')||'No matches')
  return
 }
 const message=$('#chatText').value.trim(),mode=$('#chatMode').value
 const refs=assistant.references(p).map(a=>a.id)
 if(action==='chatSend'&&box.profileRevision!==settings.revision)throw Error('Provider settings changed. Reopen Assistant before sharing this request.')
 if(action==='chatSend'&&(!(frames.length||refs.length)||!message))throw Error('Select frames or references and enter a request.')
 if(action==='chatSend'&&chatBusy)throw Error('A turn is already running. Stop it or wait for the reply.')
 if(pendingDisk(p)||dirty)throw Error('Finish the pending save first.')
 const fields=mode==='Agent'?[...box.querySelectorAll('[data-field]:checked')].map(x=>x.value):[]
 const renders=mode==='Ask'?[]:[...box.querySelectorAll('[data-render]:checked')].map(x=>JSON.parse(x.value))
 if(action==='chatSend'&&mode==='Agent'&&!fields.length&&!renders.length)throw Error('Choose which fields Agent may edit.')
 const selection={settings:settings.revision,skill:box.querySelector('#chatSkill:checked')?.value||'',
  browser:p.key,density:$('#chatDensity').value,renders,refs,images:[...box.querySelectorAll('[data-picture]:checked')].map(x=>JSON.parse(x.value)),
  guides:Object.fromEntries([...box.querySelectorAll('[data-guide]:checked')].map(x=>[x.dataset.guide,x.value])),
  missing:$('#chatMissing').checked,ids:frames.map(f=>f.id),fields}
 const localRevision=project.rev
 if(!link){
  if(action!=='chatSend')throw Error('Send a request to start a conversation.')
  link=await firstSave(project)
  path='projects/'+link.id+'/assistant'
  box.attach(link)
 }
 const before=await api('projects/'+link.id)
 if(Number(before.headers.get('X-Studio-Revision'))!==link.revision||
    compareMap(await manifest(project),(await prepare(await before.json(),null)).parsed).length)
  throw Error('Project changed locally or in another tab. Save to disk or reopen the latest copy.')
 if(!box.isConnected||p!==project||p.rev!==localRevision||dirty)throw Error('Project changed. Try again.')
 const latest=await request(db.transaction('projects').objectStore('projects').get(project.key))
 if(latest?.rev!==localRevision||p!==project||dirty)throw Error('Changed in another tab. Reopen this project.')
 const turn=uid(),status=$('#chatStatus')
 if(action==='chatSend'){
  box.querySelectorAll('[data-render],[data-picture],[data-guide],#chatSkill').forEach(x=>x.checked=false)
  box.count()
  status.innerHTML='Working… '+btn('chatStop','Stop',turn)
  chatBusy=true
  const timer=setInterval(()=>{const now=$('#assistant');if(now)now.refresh().catch(()=>{})},1500)
  ;(async()=>{
   try{
    const result=await api(path,'POST',json({run:turn,thread,mode,message,revision:link.revision,...selection}))
    if(dockProject===project.key){
     if(dockDraft.trim()===message)dockDraft=''
     if($('#chatText')?.value.trim()===message)$('#chatText').value=''
    }
    const saved=await result.json()
    if(saved.revision)await run('chatSaved','',{saved,project,localRevision,link})
   }catch(e){toast(e.message||'Assistant request failed.')}
   finally{
    chatBusy=false
    clearInterval(timer)
    if(renders.length)watchBatches(project.key)
    if(status.isConnected)status.textContent=''
    const now=$('#assistant')
    if(now)await now.refresh().catch(()=>{})
   }
  })()
  return
 }
 try{
  let result
  if(action==='chatSubmit'){
   const indices=[...box.querySelectorAll('[data-turn="'+id+'"] [data-submit]:checked')].map(x=>+x.value)
   if(!indices.length)throw Error('Choose eligible render targets.')
   result=await api(path+'/'+id+'/submit','POST',json({revision:link.revision,indices}))
  }else if(action==='chatApply'){
   const indices=[...box.querySelectorAll('[data-turn="'+id+'"] [data-accept]:checked')].map(x=>+x.value)
   if(!indices.length)throw Error('Choose at least one edit.')
   result=await api(path+'/'+id+'/apply','POST',json({revision:link.revision,indices}))
  }else if(action==='chatUndo')result=await api(path+'/'+id+'/undo?revision='+link.revision,'POST')
  else return
  const saved=await result.json()
  if(saved.revision)await chatSaved({saved,project,localRevision,link})
 }finally{
  if(action==='chatSubmit')watchBatches(project.key)
  status.textContent=''
  if(box.isConnected)await box.refresh()
 }
}

async function act(action,id,blob){
 if(action==='quick'){
  const text=$('#chatText')
  text.value=id
  const picker=$('#chatTool')
  picker.value=id==='Analyze the story'?'analyze':id==='Plan illustrations'?'plan':'chat'
  picker.dispatchEvent(new Event('change',{bubbles:true}))
  text.focus()
  return
 }
 if(action==='dock'){
  if(view==='Assistant'){view='Storyboard';collapsed=true;draw()}
  else{collapsed=!collapsed;renderDock()}
  return
 }
 const leavingSettings=action==='go'?id!=='Settings':['diskOpen','open','demo','create','import','edit','history','read'].includes(action)
 if(view==='Settings'&&leavingSettings&&unsaved()&&!confirm('Discard unsaved provider settings?'))return
 if(['openRefChat','openChapterChat','openFrameChat'].includes(action)){
  if(!discard())return
  if(server)await refreshSettings()
  scopeRef=action==='openRefChat'?id:''
  scopeChapters=action==='openChapterChat'?[id]:[]
  view='Assistant';draw()
  const box=$('#assistant')
  if(!box)return
  box.querySelectorAll('[data-scope]').forEach(x=>x.checked=action==='openFrameChat'&&p.frames[x.value].id===id)
  box.querySelectorAll('[data-reference]').forEach(x=>x.checked=action==='openRefChat'&&p.assets[x.value].id===id)
  const chapter=[...box.querySelectorAll('[data-chapter]')].find(x=>x.value===id)
  if(action==='openChapterChat'&&chapter){chapter.checked=true;box.onchange({target:chapter})}
  else box.onchange({})
  return
 }
 if(action==='chatSend'&&$('#chatTool')?.value!=='chat')return analysisTurn()
 if(action.startsWith('chat'))return chatAction(action,id,blob)
 if(action.startsWith('batch'))return batchAction(action,id)
 if(action==='swipe'){
  if(!['Scenes','History'].includes(view)||!p.frames[idx+id])return
  action='choose'
  id=String(idx+id)
 }
 if(action==='providers'||action==='connect'){
  if(action==='connect')focusConnection(id)
  view='Settings';draw();scrollTo(0,0)
  return
 }
 if(action==='engine'&&p&&settings){
  const status=$('#runStatus')
  if(id.startsWith('start/'))status.textContent='Submitting structured analysis…'
  try{return await withCurrentProvider(()=>engine.action(id,p,settings,api,save,digest,showDraft))}
  catch(e){if(status?.isConnected)status.innerHTML=esc(e.message)+btn('engine','Refresh analysis','refresh/');throw e}
 }
 if(action==='checkAnalysis')return analysisStatus()
 if(action==='cancelAnalysis'){
  try{await api('jobs/'+id+'/cancel','POST')}
  finally{if(view==='Queue')await receipts(api,p,btn);else await analysisStatus()}
  return
 }
 if(action==='jobs'){watchBatches(p.key);return receipts(api,p,btn)}
 if(action==='generate'||action==='rewrite'){
  if(!settings)return
  const task=action==='rewrite'?'prompts':id,instruction=$('#rewrite')?.value||''
  if(action==='rewrite'&&!instruction.trim())throw Error('Type an instruction for the rewrite.')
  // Scene requests use the saved frame, so the take records the prompt version that was sent.
  const shown=task==='scenes'?blob?.profile:null
  if((task==='prompts'||task==='scenes')&&view==='Scenes'&&dirty)await act('save')
  const key=p.key,frame=p.frames[idx],field=task==='analysis'?'#analysis':null
  if(shown&&shown!==JSON.stringify(SC.renderProfile(settings,frame)))throw Error('Render settings saved. Check the provider shown and tap Generate scene again.')
  // Persist uncertainty before submission, including a lost HTTP response or a reload.
  if(task==='scenes'||task==='prompts')localStorage.setItem(workKey(frame.id),'pending')
  const original=field?$(field).value:null
  const status=field&&$('#analysisJob')
  if(status){status.dataset.version=uid();status.textContent='Submitting manuscript to Studio…'}
  let job
  try{job=await withCurrentProvider(()=>submit(api,p,frame,task,settings,mediaBytes,{mode:action==='rewrite'?'rewrite':'draft',instruction}))}
  catch(e){
   if(status)status.innerHTML=esc(e.message)+btn('checkAnalysis','Check status')
   throw e
  }
  if(status)analysisStatus()
  toast('Started. Results are available in Queue.')
  monitor(api,job,result=>run('received','',{result,key,field,original}),toast)
  return
 }
 if(action==='estimate'){
  if(!settings)return
  if(dirty)await act('save')
  const out=await withCurrentProvider(()=>estimate(api,p,p.frames[idx],settings,mediaBytes))
  const box=$('#estimate')
  if(box)box.textContent=out.estimate==null?out.note:'Estimate $'+out.estimate+(out.maximum?' · up to $'+out.maximum:'')+' · '+out.note
  return
 }
 if(action==='charged'||action==='ended-uncharged'){
  await api('jobs/'+id+'/check/'+action,'POST')
  await receipts(api,p,btn)
  toast(action==='charged'?'Charge recorded. New generation stays blocked.':'Check recorded. You can generate again.')
  return
 }
 if(action==='resume'){
  await api('jobs/'+id+'/resume','POST')
  toast('Resuming the existing task.')
  monitor(api,id,result=>run('received','',{result,key:result.project}),toast)
  return
 }
 if(action==='received'||action==='retrieve'){
  const result=action==='received'?blob.result:await (await api('jobs/'+id)).json()
  if(!p||result.project!==p.key||result.state!=='complete'){toast('Result saved in the original project’s Queue.');return}
  if(view==='Queue')receipts(api,p,btn).catch(e=>toast(e.message))
  if(result.text&&result.task==='prompts'&&p.frames.some(f=>f.id===result.target)){
   // A frame draft waits beside the prompt. Nothing replaces the prompt until Use draft.
   drafts.set(sceneKey(result.target),{text:result.text,job:result.id,mode:result.detail?.mode||'draft',instruction:result.detail?.instruction||''})
   const here=view==='Scenes'&&p.frames[idx]?.id===result.target
   if(here&&$('#draftBox')){$('#draftBox').outerHTML=draftBox(p.frames[idx]);panels.add('Prompt');$('[data-panel=Prompt]')?.setAttribute('open','')}
   else if(action==='retrieve'){
    if(!discard())return
    idx=p.frames.findIndex(f=>f.id===result.target);view='Scenes';panels.add('Prompt');draw();$('#draftBox')?.scrollIntoView({block:'center'})
   }
   toast('Draft ready beside the prompt. Review it, then Use draft.')
   return
  }
  if(result.text){
   const drafted=$(blob?.field)
   const onAsset=result.task==='prompts'&&p.assets.some(a=>a.id===result.target)
   if(drafted&&drafted.value===blob.original&&(result.task==='analysis'||p.frames[idx]?.id===result.target||onAsset)&&!blob.original){
    drafted.value=result.text
    if(onAsset){drafted.dataset.draftJob=result.id;drafted.dataset.draftText=result.text}
    dirty=true
    toast('Draft ready. Review and save it.')
   }else if(action==='retrieve')reviewText(result)
   else toast('Draft ready in Queue. Your edits are unchanged.')
   return
  }
  await registerImage(result)
  return
 }
 if(action==='compare'){compare(p.frames[idx],photo);return}
 if(action==='migration')return migrationList()
 if(action==='previewMove'||action==='moveSelected')return migrateSelection(action==='moveSelected')
 if(action==='scanChanges')return scanChanges(false,true)
 if(action==='previewTake')return previewTake(id)
 if(action==='reviewExternal'){
  if(view!=='Settings'){
   if(dirty&&!confirm('Discard unsaved changes?'))return
   dirty=false;view='Settings';draw()
  }
  await scanChanges(true)
  $('#externalReview').scrollIntoView()
  return
 }
 if(action==='applyExternal')return applyExternal(id)
 if(action==='bundle'||action==='updateSkill'){
  const result=await (await api('projects/'+diskLink().id+'/bundle'+(action==='updateSkill'?'?update=true':''),'POST')).json()
  $('#bundleResult').textContent='Skill '+(result.previous?result.previous+' → ':'')+result.version+' · '+result.directory
  return
 }
 if(action==='diskList')return diskList()
 if(action==='diskStorage')return diskStorage()
 if(action==='diskUnused')return diskStorage('list')
 if(action==='diskCollect')return diskStorage('delete')
 if(action==='diskSave'||action==='diskFork')return diskSave(action==='diskFork')
 if(action==='earlier'){
  if($('#story').value!==normalizeLines(combine(sources)))throw Error('Reorder before editing the draft.')
  const title=$('#name').value
  sources.splice(+id-1,0,sources.splice(+id,1)[0])
  fillDraft()
  $('#name').value=title
  return
 }
 if(action==='boundary'||action==='buildOutline'){
  const q=structuredClone(p),selected=$('#passage')?.value
  q.structure=await structure(q.manuscript,q.structure,selected?{[selected]:$('#boundary').value}:{})
  await save(q,[],true)
  const panel=$('#manuscriptOutline')||$('[data-act=buildOutline]')
  panel.outerHTML=outline()
  if($('#engine')){
   $('#engine').outerHTML=engine.panel(p,settings)
   await engine.refresh(p,settings,api,digest,showDraft)
  }
  if($('#passage')){
   $('#manuscriptOutline').open=true
   if(selected)$('#passage').value=selected
   excerpt()
  }
  return
 }
 if(action==='cancel'){
  sources=[]
  $('#sourceOrder').replaceChildren()
  $('#story').value=$('#name').value=''
  $('#create').hidden=true
  return
 }
 if(action==='text'||action==='new'){
  if(action==='text'){
   const incoming=await readSources(blob)
   if($('#story').value&&!confirm('Replace the current manuscript draft?'))return
   sources=incoming
   fillDraft()
   $('#split').value='paragraph'
  }
  $('#create').hidden=false;preview()
  $('#create').scrollIntoView({block:'start'})
  if(action==='new')$('#name').focus()
  return
 }
 if(action==='copy'){await navigator.clipboard.writeText($('#prompt').value);toast('Copied');return}
 if(action==='export'||action==='readingCopy'){
  const link=document.createElement('a')
  const copy=action==='readingCopy'
  const file=copy?await reading.readingCopy(p,async image=>{
   if(!image.sha256)return null
   const rec=await request(db.transaction('media').objectStore('media').get(image.sha256))
   if(!rec)return null
   if(await digest(rec.blob)!==image.sha256)throw Error('Stored image hash mismatch')
   return dataURL(rec.blob)
  }):await exported()
  link.href=URL.createObjectURL(file);link.download=copy?'reading-copy.html':'project.studio.json';link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);return
 }
 if(p&&await planAction(action,id))return
 if(p&&await reviewAction(action,id))return
 if(p&&(action.startsWith('ref')||action==='refUpload'))return referenceAction(action,id,blob)
 if(p&&await structAction(action,id))return
 const q=structuredClone(p),f=q?.frames[idx]
 if(EDITOR.includes(action)){
  if(view!=='Scenes'||!$('#prompt'))throw Error('Open the scene editor first.')
  const now=new Date().toISOString(),prompt=$('#prompt').value,notes=$('#notes').value
  if(notes!==f.notes)(f.revisions??=[]).push({notes:f.notes,date:now})
  f.title=$('#title').value;f.notes=notes
  let source={provenance:'manual'},text=prompt
  if(action==='useDraft'){
   const d=drafts.get(sceneKey(f.id)),field=$('#promptDraft')
   if(!d||!field)throw Error('No draft to use.')
   text=field.value
   source=text===d.text?{provenance:d.mode==='rewrite'?'rewrite':'brief',job:d.job,instruction:d.instruction||null}:{provenance:'manual',job:d.job,instruction:d.instruction||null}
  }
  if(action==='promptRestore'){
   const old=(f.prompts||[]).find(x=>x.version===+id)
   if(!old)throw Error('That version is no longer kept.')
   text=old.text
  }
  SC.setPrompt(f,text,source,now)
  if(action==='save')delete f.anchor_review
  // Brief and render fields on screen are saved with any editor action.
  const brief={},cast=[]
  for(const el of document.querySelectorAll('[data-bf]'))brief[el.dataset.bf]=el.value
  for(const el of document.querySelectorAll('[data-bc]')){const [i,k]=el.dataset.bc.split(':');(cast[+i]??={})[k]=el.value}
  if(Object.keys(brief).length)SC.editBrief(f,{...brief,cast},now)
  if($('#rprovider')&&action!=='renderReset')SC.setRender(f,{provider:$('#rprovider').value,model:$('#rmodel').value.trim(),aspect:$('#raspect').value,resolution:$('#rresolution')?.value,options:SC.parseOptions($('#roptions').value)})
  if(action==='renderReset')SC.setRender(f,{})
  const upload=$('#image')?.files[0],media=[]
  if(upload){
   const {ref:image,media:m}=await imageData(upload);media.push(m)
   const take=SC.addTake(f,image,{upload:true,inputs:SC.inputRecord(q,f)},now)
   if(take&&!f.master){f.master=image;f.selected=take.version;q.queue=q.queue.filter(k=>k!==f.id)}
  }
  if(action==='bind')SC.bindAsset(q,f,$('#asset').value,$('#role').value)
  if(action==='unbind')SC.unbind(f,+id)
  if(action==='inputUp'||action==='inputDown')SC.moveInput(f,+id,action==='inputUp'?-1:1)
  if(action==='acceptMaster')SC.acceptMaster(q,f,+id)
  if(action==='resolvePlan'){
   const out=SC.resolvePlan(q,f)
   continuityNote.set(sceneKey(f.id),`Attached ${out.attached} planned reference${out.attached===1?'':'s'}.${out.missing.length?' Missing · '+out.missing.map(m=>esc(m.name+' · '+m.reason)).join(', ')+' '+btn('tab','Open Assets','Assets:Reference images'):''}`)
  }
  if(action==='attachPrevious'){
   const out=SC.attachPrevious(q,f)
   const skipped=out.skipped.map(x=>esc(x.frame+' · '+x.reason)).join('<br>')
   continuityNote.set(sceneKey(f.id),out.input?`Attached ${esc(out.frame.id)} ${esc(out.frame.selected)} last, for blocking, lighting and object positions.${skipped?'<br>Skipped · '+skipped:''}`
    :`No reliable previous render in this scene. Describe the carried state in the prompt.${out.carried?'<br>'+esc(out.carried):''}${skipped?'<br>'+skipped:''}`)
  }
  if(action==='detachPrevious'){SC.detachPrevious(f);continuityNote.delete(sceneKey(f.id))}
  if(action==='flagClear')SC.clearFlag(f,id)
  if(action==='queue'&&!q.queue.includes(f.id))q.queue.push(f.id)
  await save(q,media)
  if(action==='useDraft')drafts.delete(sceneKey(f.id))
  if(action==='queue')view='Queue'
 }else if(action==='discardDraft'){
  drafts.delete(sceneKey(p.frames[idx].id))
  $('#draftBox').outerHTML=draftBox(p.frames[idx])
  return
 }else{
  if(dirty&&!confirm('Discard unsaved changes?')){if($('#choose'))$('#choose').value=idx;return}
  dirty=false
  if(action==='go'){if(id==='Assistant')collapsed=false;if(id==='Queue'&&view!=='Queue')returnView=view;if(id==='Library'){await library();scrollTo(0,0);return}view=id
   // Pick up connection and profile changes made in Settings or another tab.
   if(id==='Assistant'&&server)await refreshSettings()}
  if(action==='open'){
  p=await request(db.transaction('projects').objectStore('projects').get(id));if(server)watchBatches(p.key);view='Assistant';sub.Assets=null;sub.Story='Manuscript';recordFilter='all'
  const snap=q=>JSON.stringify([q.assets,(q.frames||[]).map(f=>f.inputs),(q.storyboard?.retired||[]).map(r=>r?.frame?.inputs),(q.production?.records||[]).map(r=>r?.reference)])
  const before=snap(p)
  const patches=ref.normalize(p).patches
  if(before!==snap(p))await save(p)
  if(patches.length)await syncMirrors(patches)
 }
  if(action==='demo')await install(await (await fetch('./example.json')).json())
  if(action==='diskOpen'){
   const response=await api('projects/'+id)
   await install(await response.json(),null,true)
   linkDisk({id,revision:Number(response.headers.get('X-Studio-Revision'))})
   // Images arrive after the text. Editing can start now.
   diskMedia(id,p.key).catch(e=>toast(e.message))
  }
  if(action==='import'){
   const chosen=blob.filter(f=>/\.json$/i.test(f.name)||f.type==='application/json')
   if(chosen.length!==1)throw Error('Select one project .json file, plus its media files for a disk snapshot.')
   await install(JSON.parse(await chosen[0].text()),blob.filter(f=>f!==chosen[0]),true)
  }
  if(action==='create'){
   const story=await (await fetch('./blank.json')).json()
   story.title=$('#name').value.trim()||story.title;story.manuscript=$('#story').value
   const original=combine(sources)
   if(normalizeLines(original)===story.manuscript)story.manuscript=original
   story.structure={sources}
   story.frames=passages().map((group,i)=>({...group,id:'F'+String(i+1).padStart(3,'0'),inputs:[],master:null,takes:[],prompt:'',notes:''}))
   if(!story.frames.length)throw Error('Enter a manuscript')
   await install(story)
  }
  if(['edit','history','read'].includes(action)){
   idx=p.frames.findIndex(x=>x.id===id);view={edit:'Scenes',history:'History',read:'Reader'}[action]
  }
  if(action==='choose'&&q.frames[+id])idx=+id
  if(action==='provider'){q.provider=id;await save(q)}
  if(action==='remove'||action==='missing'){
   q.queue=action==='remove'?q.queue.filter(k=>k!==id):q.frames.filter(x=>!x.master||q.queue.includes(x.id)).map(x=>x.id)
   await save(q)
  }
  if(action==='select'||action==='approve'){
   const t=f.takes[+id],date=new Date().toISOString()
   if(action==='approve'){
    if(!confirm('Record your approval of '+f.id+' '+t.version+'?'))return
    SC.approveTake(f,t.version,date)
   }else{SC.selectTake(f,t.version,date);q.queue=q.queue.filter(key=>key!==f.id)}
   await save(q)
  }
  if(action==='frameLock'||action==='frameUnlock'){
   const g=q.frames.find(x=>x.id===id),date=new Date().toISOString()
   const before=structuredClone(g)
   if(action==='frameUnlock'){
    if(!confirm('Unlock '+id+' for structural edits? A pin is removed. Approvals stay in its history.'))return
    SC.unlock(g,date)
   }else{
    if(!confirm('Lock '+id+' against structural edits?'))return
    SC.lock(g,date)
   }
   SC.remember(q,(action==='frameUnlock'?'Unlock ':'Lock ')+id,[before],[structuredClone(g)])
   await save(q)
  }
  if(['up','down'].includes(action)){
   const i=q.frames.findIndex(x=>x.id===id),j=i+(action==='up'?-1:1)
   if(!q.frames[j]||[q.frames[i],q.frames[j]].some(x=>SC.structuralBlock(x).length))throw Error('Unlock both frames before swapping anchors.')
   if(q.frames[i].source_lines[0]!==q.frames[j].source_lines[0]&&!confirm('Move the illustration and swap manuscript anchors with its neighbor?'))return
   for(const field of ['source_lines','sourceStart','sourceEnd','insert_after','order'])[q.frames[i][field],q.frames[j][field]]=[q.frames[j][field],q.frames[i][field]]
   ;[q.frames[i],q.frames[j]]=[q.frames[j],q.frames[i]]
   await save(q)
  }
 }
 if(p)await hydrate(images(p))
 draw()
 if(p&&server&&diskLink()&&(['open','diskOpen'].includes(action)||action==='go'&&view==='Settings'))await scanChanges()
 if(action==='read')document.querySelectorAll('.reader .anchor')[idx].scrollIntoView({block:'center'})
 else if(['create','import','diskOpen','demo','go','edit','open','history','queue','choose'].includes(action))scrollTo(0,0)
}
const EDITOR=['save','queue','bind','unbind','inputUp','inputDown','acceptMaster','resolvePlan','attachPrevious','detachPrevious',
 'briefSave','renderSave','renderReset','useDraft','promptRestore','flagClear']
// Structural edits from Storyboard. Previewed first. A merge holds both IDs against new jobs while it saves.
async function structAction(action,id){
 if(!action.startsWith('struct'))return false
 const now=new Date().toISOString()
 if(action==='structCancel'){struct=null;draw();return true}
 if(action==='structUndo'){
  const check=S.undoPreview(p)
  if(!check)throw Error('Nothing to undo.')
  const list=check.conflicts.map(c=>c.frame+' '+c.field+' · '+c.change).slice(0,12)
  if(!confirm('Undo '+check.plan+'?'+(list.length?'\n\nChanged since:\n'+list.join('\n'):'')))return true
  await save(S.undo(p))
  struct=null;draw()
  toast('Undid '+check.plan)
  return true
 }
 if(['structMove','structSplit','structMerge'].includes(action)){
  if(!discard())return true
  const f=p.frames.find(x=>x.id===id),kind={structMove:'move',structSplit:'split',structMerge:'merge'}[action]
  const why=SC.structuralBlock(f)
  if(why.length)throw Error(id+' is '+why.join(', ')+'. Unlock it before a structural edit.')
  struct={kind,id,key:p.key,rev:p.rev,options:[],choice:0,preview:null,blockers:[]}
  if(kind==='move'){struct.options=SC.moveOptions(p,f);struct.choice=Math.max(0,struct.options.findIndex(o=>!o.current))}
  if(kind==='split')struct.options=SC.splitOptions(p,f)
  if(kind==='merge'){
   struct.preview=SC.previewMerge(p,id)
   const jobs=server?await (await api('jobs?project='+encodeURIComponent(p.key))).json():[]
   struct.blockers=[...offlineMerge([id,struct.preview.remove]),...SC.mergeBlockers(p,id,jobs)]
  }
  draw();scrollTo(0,0)
  return true
 }
 if(!struct)return true
 if(struct.key!==p.key||struct.rev!==p.rev)throw Error('Project changed. Preview again.')
 if(action==='structPreview'){
  struct.choice=+($('#structOption')?.value??0)
  const option=struct.options[struct.choice]
  if(!option)throw Error('Choose a sentence first.')
  struct.preview=struct.kind==='move'?SC.previewMove(p,struct.id,option):SC.previewSplit(p,struct.id,option)
  draw()
  return true
 }
 if(action==='structApply'){
  if(!struct.preview||struct.blockers.length||($('#structOption')&&+$('#structOption').value!==struct.choice))throw Error('Preview again before applying.')

  const stored=await request(db.transaction('projects').objectStore('projects').get(p.key))
  if(!stored||stored.rev!==p.rev)throw Error('Changed in another tab. Reload before saving.')
  if(struct.kind==='move'){await save(SC.applyMove(p,struct.id,struct.options[struct.choice],now));toast('Anchor moved · '+struct.id)}
  if(struct.kind==='split'){const out=SC.applySplit(p,struct.id,struct.options[struct.choice],now);await save(out.project);toast('Split · '+out.insert+' added after '+struct.id)}
  if(struct.kind==='merge'){
   const next=p.frames[p.frames.findIndex(x=>x.id===struct.id)+1]
   const blocked=offlineMerge([struct.id,next.id])
   if(blocked.length)throw Error(blocked[0])
   let token=null,jobs=[]
   try{
    if(server){
     const hold=await (await api('jobs/hold','POST',json({project:p.key,targets:[struct.id,next.id]}))).json()
     token=hold.token;jobs=hold.jobs
     if(!token||!Array.isArray(jobs))throw Error('Could not verify pending jobs.')
    }
    // Recheck both IDs against the stored copy while new jobs for them are held.
    const latest=await request(db.transaction('projects').objectStore('projects').get(p.key))
    const i=latest?.frames.findIndex(x=>x.id===struct.id)
    if(!latest||latest.rev!==p.rev||i<0||latest.frames[i+1]?.id!==next.id)throw Error('The frames changed. Preview the merge again.')
    await save(SC.applyMerge(p,struct.id,now,jobs))
   }finally{if(token)await api('jobs/hold/'+token,'DELETE').catch(()=>{})}
   toast('Merged '+next.id+' into '+struct.id)
  }
  struct=null;draw()
  return true
 }
 return true
}
// Actions run one at a time in arrival order. Dropping one while a save was running
// left the scene picker on a different frame from the editor.
let queue=Promise.resolve()
function run(...args){
 queue=queue.then(()=>act(...args)).catch(e=>toast(e.message||'Save failed. Retry.'))
 return queue
}
onSceneSwipe(delta=>{
 if(!['Scenes','History'].includes(view))return
 run('swipe',delta)
})
document.onclick=e=>{
 if(e.target.matches('main img.shot')){previewImage(e.target);return}
 const b=e.target.closest('[data-act]')
 if(b?.dataset.act==='chatStop'){
  const link=diskLink()
  if(link)api('projects/'+link.id+'/assistant/'+b.dataset.id+'/stop','POST').then(()=>$('#assistant')?.refresh()).catch(e=>toast(e.message))
  return
 }
 if(['chatSend','chatApply','chatUndo','chatSubmit','batchSubmit','batchEstimate','generate','rewrite','estimate','engine','refGenerate','refDraft','structApply'].includes(b?.dataset.act)){
  b.disabled=true
  const context=b.dataset.act==='generate'&&b.dataset.id==='scenes'?{profile:JSON.stringify(SC.renderProfile(settings,p.frames[idx]))}:null
  run(b.dataset.act,b.dataset.id,context).finally(()=>{b.disabled=false})
 }else if(b)run(b.dataset.act,b.dataset.id)
}
document.onkeydown=e=>{
 if(['Enter',' '].includes(e.key)&&e.target.matches('main img.shot')){
  e.preventDefault()
  previewImage(e.target)
 }
}
function editing(t){
 if(!t.dataset.rec||t.classList.contains('evidence'))return false
 edited.add(t.dataset.rec)
 return true
}
document.oninput=e=>{
 if(e.target.id==='promptDraft'){
  const d=drafts.get(sceneKey(p.frames[idx].id))
  if(d)d.edited=e.target.value
 }
 if(['story','split'].includes(e.target.id))preview()
 if(['analysis','title','prompt','notes','image','revisionText','rmodel','roptions','rprovider','raspect','rresolution'].includes(e.target.id)||e.target.dataset?.bf!=null||e.target.dataset?.bc!=null||e.target.dataset?.brief||e.target.dataset?.refprompt!=null||e.target.dataset?.light!=null||e.target.dataset?.angle!=null||editing(e.target))dirty=true}
document.onchange=e=>{
 const t=e.target
 if(t.hasAttribute('data-batch-pick')){batchSummary();return}
 if(t.id==='structOption'&&struct){
  struct.choice=+t.value;struct.preview=null;draw()
 }
 if(t.matches('.chapterPick')){
  scopeRef=''
  scopeChapters=[...document.querySelectorAll('.chapterPick:checked')].map(x=>x.value)
  followScope()
 }
 if(t.id==='passage')excerpt()
 if(t.dataset.file&&t.files[0]){run(t.dataset.file,t.dataset.id||'',['text','import'].includes(t.dataset.file)?[...t.files]:t.files[0]);t.value=''}
 if(['choose','provider','recordFilter'].includes(t.id))run(t.id,t.value)
 // Any control that changes the plan invalidates the preview, so Apply always matches the visible settings.
 if(['planScope','planDensity','planFrom','planTo'].includes(t.id)||t.classList.contains('planChapter'))run('planForm')
 // Typed counts clear the preview without a redraw, so the next tap still lands.
 if(planState&&(t.id==='planTarget'||t.classList.contains('planAlloc'))){
  planState=planner.form(planState);planState.plan=null
  for(const b of document.querySelectorAll('[data-act=planApply],[data-act=planReader]'))b.disabled=true
 }
 if(t.classList.contains('planPick')){if(t.checked)planState?.deselected.delete(t.value);else planState?.deselected.add(t.value)}
 if(editing(t))dirty=true
}
// Opening a record reads its citations from GET entities/{type}/{id}/evidence.
document.addEventListener('toggle',e=>{
 if(e.target.open&&e.target.matches('details[data-ref]')){
  scopeChapters=[]
  scopeRef=e.target.querySelector('[data-act=openRefChat]')?.dataset.id||''
  followScope()
 }
 if(e.target.dataset?.panel){if(e.target.open)panels.add(e.target.dataset.panel);else panels.delete(e.target.dataset.panel);return}
 const box=e.target
 if(!server||!box.open||!box.dataset?.record||!p)return
 const query='entities/'+box.dataset.kind+'/'+box.dataset.record+'/evidence?project='+encodeURIComponent(p.key)
 api(query).then(r=>r.json()).then(data=>{
  const target=box.querySelector('[data-evidence]')
  if(target&&box.isConnected)target.innerHTML=review.evidence({id:data.id,facts:data.facts})
 }).catch(e=>toast(e.message))
},true)
window.onbeforeunload=e=>{if(dirty||unsaved()){e.preventDefault();e.returnValue=true}}
open().catch(e=>toast(e.message))
