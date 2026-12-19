// Phase 3C review screens. Markup only. studio.js sends every change to the local server routes.
// Without a connection the committed copy in the project is shown read-only.
import * as P from './production.js'
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const btn=(action,label,id='',cls='')=>`<button class="${cls}" data-act="${action}" data-id="${esc(id)}">${esc(label)}</button>`
const plural=(n,word)=>n+' '+word+(n===1?'':'s')
export const storyTabs=['Manuscript','Story bible','Timeline','Issues']
export const assetTabs=['Characters','Locations','Wardrobes','Objects','Reference images']
export const tabKind={Characters:'character',Locations:'location',Wardrobes:'wardrobe',Objects:'object'}
const tabOf=Object.fromEntries(Object.entries(tabKind).map(([t,k])=>[k,t]))
export const runKinds={all:['All categories',P.KINDS],character:['Characters and relationships',['character','relationship']],
 wardrobe:['Wardrobe',['wardrobe']],continuity:['Continuity',['event','object','wardrobe','relationship']],
 location:['Locations',['location']],object:['Objects',['object']]}

export function tabs(list,current,view){
 return `<div class=tabs role=group aria-label="${esc(view)} sections">${list.map(t=>
  `<button class="${t===current?'primary':''}" data-act=tab data-id="${esc(view+':'+t)}" aria-pressed="${t===current}">${esc(t)}</button>`).join('')}</div>`
}
const none=`<p>No production records yet. Run structured analysis, preview the changes, then commit them.</p>${btn('go','Open Assistant','Assistant')}`
const offline='<p>Read only. Open the local server link to review and change records.</p>'
const cite=f=>btn('cite','Open in text',f.start+':'+f.end)

export function overview(p,connected){
 const ws=p.production
 if(!ws)return none
 const live=ws.records.filter(P.active)
 const count=k=>live.filter(r=>r.kind===k).length
 const stale=ws.records.reduce((n,r)=>n+r.facts.filter(f=>f.stale).length,0)
 const open=ws.issues.filter(i=>['open','stale'].includes(i.status)).length
 const waiting=live.filter(r=>r.status==='draft'&&tabOf[r.kind]).length
 return `<p>Production revision ${ws.revision} · ${plural(live.length,'record')}</p><div class=counts>
 ${Object.entries(tabKind).map(([tab,k])=>btn('filter',tab+' · '+count(k),tab+':all')).join('')}
 ${btn('filter','Relationships · '+count('relationship'),'Characters:all')}
 ${btn('tab','Events, beats and anchors · '+(count('event')+count('beat')+count('anchor')),'Story:Timeline')}
 ${btn('tab','Open issues · '+open,'Story:Issues')}
 ${btn('filter','Awaiting approval · '+waiting,'Characters:draft')}
 ${btn('tab','Stale citations · '+stale,'Story:Issues')}
 ${btn('tab','Changed passages · '+ws.changed.length,'Story:Story bible')}</div>
 ${connected?'':offline}
 <section><h2>Recent changes</h2>${ws.history.slice(-5).reverse().map(h=>`<p>r${esc(h.revision)} · ${esc(h.summary)}</p>`).join('')||'None yet.'}</section>
 <section><h2>Phase 4 hand-off</h2><p>Exports reviewed records, continuity, beats, anchors, frames and reference needs. It never starts a render.</p>
 ${btn('handoff','Export hand-off','','primary')}</section>`
}

export function chapters(p,settings){
 const s=p.structure,ws=p.production
 if(!s?.passages.length)return '<p>Build the manuscript outline in Manuscript first.</p>'
 const changed=new Set(ws?.changed||[])
 const cited=new Map()
 for(const r of ws?.records.filter(P.active)||[])for(const f of r.facts)if(!f.stale){
  if(!cited.has(f.chapter))cited.set(f.chapter,new Set())
  cited.get(f.chapter).add(r.id)
 }
 const rows=s.chapters.map(ch=>{
  const list=s.passages.filter(x=>x.chapter===ch.id)
  const moved=list.filter(x=>changed.has(x.id)).length
  return `<label class=check><input type=checkbox class=chapterPick value="${esc(ch.id)}"> <span>${esc(ch.id)} · ${esc(ch.title)} · ${plural(list.length,'passage')}${moved?' · '+moved+' changed':''} · ${plural(cited.get(ch.id)?.size||0,'record')}</span></label><button data-act=openChapterChat data-id="${esc(ch.id)}">Ask Assistant</button>`
 }).join('')
 return `<section><h2>Chapters</h2>${rows}
 ${settings?`<label>Analyze<select id=runKind>${Object.entries(runKinds).map(([k,[label]])=>`<option value="${k}">${esc(label)}</option>`).join('')}</select></label>
 <div class=row>${btn('scoped','Analyze selected chapters','chapters')}${changed.size?btn('scoped','Analyze changed passages','changed'):''}</div>
 <p>Selected runs replace evidence only inside their scope and categories. Locked records, manual values and approvals stay.</p>`
 :'<p>Open the local server link to analyze selected chapters.</p>'}</section>`
}

export function timeline(p,connected){
 const ws=p.production
 if(!ws)return none
 const threads=P.threads(ws),passages=p.structure?.passages||[]
 const events=P.sequence(ws)
 return `${threads.length&&passages.length?`<section><h2>Continuity by passage</h2>
 <label>Timeline<select id=thread>${threads.map(t=>`<option>${esc(t)}</option>`).join('')}</select></label>
 <label>Through<select id=through>${passages.map(x=>`<option>${esc(x.id)} · ${esc(p.manuscript.slice(x.start,Math.min(x.start+38,x.end)))}</option>`).join('')}</select></label>
 <div id=state>${connected?'':'Open the local server link to compute continuity state.'}</div></section>`:''}
 <section><h2>Events, beats and anchors</h2>${events.map(({record:r,fact:f})=>`<p>${esc(r.id)} · ${esc(r.kind)} · ${esc(r.name)} · ${esc(f.value)}
 <br><small>${esc(f.chapter)} · ${esc(f.passage)} · ${esc(f.timeline)}</small>${cite(f)}</p>`).join('')||'None recorded.'}</section>`
}
// Continuity state comes from GET continuity/state.
export function showState(p,api){
 const $=id=>document.getElementById(id)
 if(!$('through'))return
 const show=async()=>{
  const end=p.structure.passages[$('through').selectedIndex].end
  const query=new URLSearchParams({project:p.key,end,timeline:$('thread').value})
  try{
   const rows=await (await api('continuity/state?'+query)).json()
   if($('state'))$('state').innerHTML=rows.map(x=>`<p>${esc(x.name)} · ${esc(x.field)} · ${esc(x.value)} (${esc(x.passage||x.provenance)})</p>`).join('')||'No ongoing facts here.'
  }catch(e){if($('state'))$('state').textContent=e.message}
 }
 $('through').onchange=$('thread').onchange=show
 show()
}

export function issues(p,connected){
 const ws=p.production
 if(!ws)return none
 const where=id=>p.structure?.passages.some(x=>x.id===id)?btn('cite','Open passage',id):''
 const open=ws.issues.filter(i=>['open','stale'].includes(i.status))
 const closed=ws.issues.filter(i=>!['open','stale'].includes(i.status))
 const stale=ws.records.flatMap(r=>r.facts.filter(f=>f.stale).map(f=>({r,f})))
 const flagged=ws.records.filter(r=>r.review&&r.status!=='merged')
 return `<section><h2>Open issues</h2>${open.map(i=>`<article><b>${esc(i.id)} · ${esc(i.reason)}</b>
 <p>${esc(i.name)} / ${esc(i.field)} · ${esc(i.passage)}${i.previous?' · earlier '+esc(i.previous):''}${i.status==='stale'?' · passage revised':''}</p>
 <div class=row>${where(i.passage)}${connected?(i.reason==='Unexplained change'?btn('resolve','Accept as change','change:'+i.id):'')+
 btn('resolve','Keep earlier state','keep:'+i.id)+btn('resolve','Dismiss','dismiss:'+i.id):''}</div></article>`).join('')||'<p>No open issues.</p>'}</section>
 ${connected?'':offline}
 ${flagged.length?`<section><h2>Records to recheck</h2>${flagged.map(r=>`<div class=row><span>${esc(r.id)} · ${esc(r.name)}</span>${connected?btn('record','Mark reviewed','reviewed:'+r.id):''}</div>`).join('')}</section>`:''}
 ${stale.length?`<section><h2>Stale citations</h2><p>The manuscript changed under ${plural(stale.length,'citation')}. They no longer affect continuity.</p>
 ${stale.slice(0,100).map(({r,f})=>`<p>${esc(r.id)} · ${esc(f.field)} · ${esc(f.value)} · “${esc(f.quote)}”</p>`).join('')}
 ${connected?btn('dropStale','Remove stale citations'):''}</section>`:''}
 ${closed.length?`<details><summary>Resolved (${closed.length})</summary>${closed.map(i=>`<div class=row><span>${esc(i.id)} · ${esc(i.reason)} · ${esc(i.resolution)}</span>${connected?btn('resolve','Reopen','open:'+i.id):''}</div>`).join('')}</details>`:''}`
}

// The saved draft goes to POST analysis/compare. The preview commits with POST analysis/{id}/commit.
export function draftPanel(p,connected,draft=p.productionDraft){
 if(p.production?.runs.includes(draft.run))return `<p>This draft is committed. Production revision ${esc(p.production.revision)}.</p>`
 const groups=new Map()
 for(const e of draft.entities||[]){
  if(!groups.has(e.kind))groups.set(e.kind,[])
  groups.get(e.kind).push(e)
 }
 const cards=[...groups].map(([kind,items])=>`<h3>${esc(kind)}</h3>`+items.map(e=>
  `<article data-proposal="${esc(e.id)}"><b>${esc(e.name)}</b>
  ${e.facts.map(f=>`<p>${esc(f.field)} · ${esc(f.value)} <small>${esc(f.provenance)} · ${esc(f.passage)}</small><br>“${esc(f.quote)}” ${cite(f)}</p>`).join('')}
  <div class=row>${btn('pickProposal','Accept',e.id)}${btn('rejectProposal','Reject',e.id)}</div></article>`).join('')).join('')
 return `<h3>Analysis proposals</h3><small>${esc(draft.profile?.model)} · ${draft.options?.scope?.length||'All'} passages</small>
 ${cards||'<p>No records proposed.</p>'}
 ${(draft.conflicts||[]).map(c=>`<p>Continuity · ${esc(c.name)} · ${esc(c.reason)} · ${esc(c.passage)}</p>`).join('')}
 ${connected&&cards?btn('allProposals','Accept all eligible')+btn('previewDraft','Preview changes',draft.run,'primary'):''}<div id=draftPreview></div>`
}
export function preview(result,action){
 const d=result.preview
 const line=x=>`<p>${esc(x.record)} · ${esc(x.name)} · ${esc(x.field)} · ${x.previous!=null?esc(x.previous)+' → ':''}${esc(x.value)} <small>${esc(x.passage)}</small></p>`
 const group=(title,list)=>list.length?`<details><summary>${esc(title)} (${list.length})</summary>${list.slice(0,200).map(line).join('')}</details>`:''
 return `<p>${esc(result.summary)} · from revision ${esc(result.base)}</p>
 <p>${plural(d.records.added.length,'new record')} · ${d.added.length} added · ${d.changed.length} changed · ${d.stale.length} stale · ${d.removed.length} removed facts${d.locked.length?' · '+plural(d.locked.length,'locked record')+' unchanged':''}${d.changed_passages.length?' · '+plural(d.changed_passages.length,'changed passage'):''}</p>
 ${group('Added',d.added)}${group('Changed',d.changed)}${group('Stale',d.stale)}${group('Removed',d.removed)}
 ${group('Records removed',d.records.removed.map(id=>({record:id,name:'',field:'record',value:'removed'})))}
 ${btn(action,'Commit to production records',result.id+':'+result.base,'primary')}`
}

// Evidence for one record, from the committed copy or GET entities/{type}/{id}/evidence.
export function evidence(r){
 const id=esc(r.id)
 return r.facts.map((f,i)=>`<div class=evidence><label class=check><input type=checkbox class=evidence data-rec="${id}" value="${i}">
 <span>${esc(f.field)} · ${esc(f.value)}</span></label><small>${esc(f.provenance)} · ${esc(f.scope)} · ${esc(f.timeline)} · ${esc(f.passage)}${f.stale?' · stale':''}${f.state?'':' · not carried'}</small>
 <p class=prose>“${esc(f.quote)}”</p>${f.stale?'':cite(f)}</div>`).join('')||'<p>No citations.</p>'
}
function field(r,v){
 const id=esc(r.id),f=esc(v.field)
 return `<div class=field><label>${f}<input data-rec="${id}" data-field="${f}" value="${esc(v.value)}" ${v.locked?'disabled':''}></label>
 <label class=check><input type=checkbox data-rec="${id}" data-lock="${f}" ${r.locks.includes(v.field)?'checked':''} ${r.locked?'disabled':''}> Lock ${f}</label>
 <small>${esc(v.provenance)}${v.passage?' · '+esc(v.passage):''}</small></div>`
}
function card(p,r,settings,connected){
 const id=esc(r.id),ws=p.production,merged=r.status==='merged'
 const links=[r.source,r.target].filter(Boolean).map(x=>esc(x)+' '+esc(P.find(ws,x)?.name||'missing')).join(' → ')
 const undo=connected?[...(merged?[[r.into,r.id,'Undo merge into '+r.into]]:[]),...(r.merges||[]).map(m=>[r.id,m.record.id,'Undo merge of '+m.record.id])]
  .map(([into,from,label])=>btn('unmerge',label,into+':'+from)).join(''):''
 return `<article class=record id="rec-${id}"><label class=check><input type=checkbox class=pick value="${id}"> <b>${id} · ${esc(r.name)}</b></label>
 <small>${esc(r.status)}${r.into?' into '+esc(r.into):''} · ${plural(r.facts.length,'citation')}${r.locked?' · locked':''}${r.review?' · recheck':''}</small>
 ${r.aliases.length?`<p>Also ${esc(r.aliases.join(', '))}</p>`:''}${links?`<p>${links}</p>`:''}${undo?`<div class=row>${undo}</div>`:''}
 <details data-record="${id}" data-kind="${esc(r.kind)}"><summary>Review ${id}</summary>
 <fieldset class=plain ${connected&&!merged?'':'disabled'}>
 <label>Name<input data-rec="${id}" data-name value="${esc(r.name)}" ${r.locked?'disabled':''}></label>
 ${P.values(r).map(v=>field(r,v)).join('')}
 ${r.locked?'':`<div class=field><label>New field<input data-rec="${id}" data-newfield></label><label>Value<input data-rec="${id}" data-newvalue></label></div>`}
 ${tabOf[r.kind]?`<label>Reference priority<select data-rec="${id}" data-priority><option value="">Automatic</option>${P.PRIORITIES.map(x=>
  `<option ${r.reference.priority===x?'selected':''}>${x}</option>`).join('')}</select></label>
 <label>Linked master<select data-rec="${id}" data-asset><option value="">None</option>${p.assets.map(a=>
  `<option value="${esc(a.id)}" ${r.reference.asset===a.id?'selected':''}>${esc(a.label||a.id)}</option>`).join('')}</select></label>`:''}
 </fieldset>
 ${connected&&!merged?`<div class=row>${btn('saveRecord','Save record',r.id,'primary')}</div>`:''}
 <h3>Evidence</h3><div data-evidence="${id}">${evidence(r)}</div>
 ${connected&&!merged?`<div class=row>${btn('record','Approve','approved:'+r.id)}${btn('record','Reject','rejected:'+r.id)}
 ${r.status==='removed'||r.status==='rejected'?btn('record','Restore','draft:'+r.id):btn('record','Remove','removed:'+r.id)}
 ${btn('record',r.locked?'Unlock':'Lock',(r.locked?'unlock:':'lock:')+r.id)}${btn('split','Split selected evidence',r.id)}
 ${settings&&!r.locked?btn('regenerate','Regenerate from citations',r.id):''}</div>`:''}</details></article>`
}
export function records(p,tab,filter,settings,connected){
 const ws=p.production
 if(!ws)return none
 const kind=tabKind[tab]
 const pick=r=>filter==='all'?r.status!=='merged':r.status===filter
 const list=ws.records.filter(r=>r.kind===kind&&pick(r))
 const relations=kind==='character'?ws.records.filter(r=>r.kind==='relationship'&&pick(r)):[]
 return `<label>Show<select id=recordFilter>${['all',...P.STATUSES].map(s=>`<option ${s===filter?'selected':''}>${s}</option>`).join('')}</select></label>
 ${connected?`<div class=row>${btn('bulk','Approve selected','approved')}${btn('bulk','Reject selected','rejected')}${btn('bulk','Remove selected','removed')}
 ${btn('bulk','Restore selected','draft')}${btn('bulk','Lock selected','lock')}${btn('bulk','Merge selected','merge')}</div>
 <div class=row><label>New ${esc(kind)} name<input id=newRecord maxlength=160></label>${btn('create','Add record',kind)}</div>`:offline}
 ${list.map(r=>card(p,r,settings,connected)).join('')||`<p>No ${esc(tab.toLowerCase())} with this status.</p>`}
 ${relations.length?`<h2>Relationships</h2>${relations.map(r=>card(p,r,settings,connected)).join('')}`:''}`
}

export function plan(p){
 const ws=p.production
 if(!ws)return none
 const {needs,skipped,excluded,expression}=P.referencePlan(ws,p.assets)
 const label=id=>esc(p.assets.find(a=>a.id===id)?.label||id)
 return `<section><h2>Reference plan</h2><p>${esc(expression)}</p>
 ${needs.map(n=>`<p><b>${esc(n.priority)}</b> · ${esc(n.purpose)} · ${esc(n.name)} (${esc(n.record)}) · ${esc(n.framing)}${n.slot?' · '+esc(n.slot):''}
 · ${n.asset?'Linked '+label(n.asset):'No linked master'}${n.depends.length?' · after '+esc(n.depends.join(', ')):''}</p>`).join('')||'<p>No reference needs.</p>'}
 ${skipped.length?`<details><summary>Skipped one-offs (${skipped.length})</summary>${skipped.map(s=>`<p>${esc(s.record)} · ${esc(s.name)}</p>`).join('')}</details>`:''}
 ${excluded.length?`<p>Excluded · ${esc(excluded.join(', '))}</p>`:''}</section>`
}

// Collect one record's form for PATCH entities/{type}/{id}. The server ignores unchanged values.
export function form(id){
 const scope=[...document.querySelectorAll('[data-rec]')].filter(x=>x.dataset.rec===id)
 const get=attr=>scope.find(x=>attr in x.dataset)
 const fields={}
 for(const x of scope)if('field' in x.dataset&&!x.disabled)fields[x.dataset.field]=x.value
 const extra=get('newfield')?.value.trim()
 if(extra)fields[extra]=get('newvalue').value
 return {name:get('name')?.value,fields,locks:scope.filter(x=>'lock' in x.dataset&&x.checked).map(x=>x.dataset.lock),
  priority:get('priority')?.value,asset:get('asset')?.value}
}
