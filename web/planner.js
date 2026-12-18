// Phase 4 planner screen. Markup only. studio.js runs the actions and storyboard.js does the planning.
import * as S from './storyboard.js'
import {providerLabel} from './providers.js'
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const btn=(action,label,id='',cls='')=>`<button class="${cls}" data-act="${action}" data-id="${esc(id)}">${esc(label)}</button>`
const plural=(n,word)=>n+' '+word+(n===1?'':'s')
const cut=(x,n=70)=>{x=String(x??'');return x.length>n?x.slice(0,n-1)+'…':x}
export const KIND={add:'New',move:'Move',replace:'Replace placeholder',update:'Update brief',pin:'Pin',unpin:'Unpin',keep:'Keep',retire:'Retire',placeholder:'Retire placeholder'}

export const emptyEdits=()=>({pins:[],unpins:[],excluded:[],combine:[],split:[],moves:{},relocate:{},added:[],briefs:{}})
// Default scope is the chapter of the current frame, else the first chapter.
export function initial(p,frame){
 const draft=p.storyboard?.draft
 // A copy, so later edits never change the saved draft they are compared with.
 if(draft){const d=structuredClone(draft);return {scope:d.scope,settings:d.settings,edits:{...emptyEdits(),...d.edits},instruction:d.instruction||'',plan:null,deselected:new Set(),reader:false,result:null}}
 const s=p.structure,line=frame?.source_lines?.[1]
 const at=s?.passages.find(x=>x.first<=line&&x.last>=line)||s?.passages[0]
 const base=p.storyboard?.settings||{density:'Balanced'}
 return {scope:{mode:'chapters',chapters:at?[at.chapter]:[]},settings:{density:base.density||'Balanced',target:base.target??null,perChapter:{...(base.perChapter||{})}},
  edits:emptyEdits(),instruction:'',plan:null,deselected:new Set(),reader:false,result:null}
}

// Read the scope and density controls.
export function form(state){
 const $=id=>document.getElementById(id)
 if(!$('planScope'))return state
 const scope={mode:$('planScope').value}
 if(scope.mode==='chapters')scope.chapters=[...document.querySelectorAll('.planChapter')].filter(x=>x.checked).map(x=>x.value)
 // The range selectors appear after the redraw that follows switching to Passage range.
 if(scope.mode==='range')Object.assign(scope,{from:$('planFrom')?.value??state.scope.from,to:$('planTo')?.value??state.scope.to})
 const settings={density:$('planDensity').value,target:$('planTarget')?.value===''||!$('planTarget')?null:$('planTarget').valueAsNumber,perChapter:{}}
 for(const x of document.querySelectorAll('.planAlloc'))if(x.value!=='')settings.perChapter[x.dataset.ch]=x.valueAsNumber
 return {...state,scope,settings,instruction:$('planInstruction')?.value??state.instruction}
}

function controls(p,state){
 const s=p.structure,sc=state.scope,set=state.settings
 const chapters=s.chapters.map(ch=>`<label class=check><input type=checkbox class=planChapter value="${esc(ch.id)}" ${sc.chapters?.includes(ch.id)?'checked':''}> <span>${esc(ch.id)} · ${esc(ch.title)}</span></label>`).join('')
 const option=(x,v)=>`<option value="${esc(x.id)}" ${x.id===v?'selected':''}>${esc(x.id)} · ${esc(cut(p.manuscript.slice(x.start,x.end),38))}</option>`
 const scoped=S.scopePassages(s,sc),inScope=[...new Set(scoped.map(x=>x.chapter))]
 return `<label>Scope<select id=planScope><option value=chapters ${sc.mode==='chapters'?'selected':''}>Selected chapters</option>
 <option value=all ${sc.mode==='all'?'selected':''}>Whole manuscript</option><option value=range ${sc.mode==='range'?'selected':''}>Passage range</option></select></label>
 ${sc.mode==='chapters'?`<fieldset class=plain>${chapters}</fieldset>`:''}
 ${sc.mode==='range'?`<label>From<select id=planFrom>${s.passages.map(x=>option(x,sc.from)).join('')}</select></label>
 <label>Through<select id=planTo>${s.passages.map(x=>option(x,sc.to||s.passages.at(-1).id)).join('')}</select></label>`:''}
 <label>Illustration density<select id=planDensity>${S.DENSITIES.map(d=>`<option ${d===set.density?'selected':''}>${d}</option>`).join('')}</select></label>
 <small>Project default · ${esc(p.storyboard?.settings?.density||'Balanced')}</small>
 ${set.density==='Custom'?`<label>Target frames in this scope<input id=planTarget type=number min=0 max=10000 inputmode=numeric value="${esc(set.target??'')}"></label>
  ${inScope.map(ch=>`<label>${esc(ch)} allocation · optional<input class=planAlloc data-ch="${esc(ch)}" type=number min=0 max=10000 inputmode=numeric value="${esc(set.perChapter?.[ch]??'')}"></label>`).join('')}
  <p>Pin a proposal to make it mandatory and exclude one to leave it out. Protected frames count toward the target.</p>`:''}
 <div class=row>${btn('planPreview','Preview plan','','primary')}${btn('planDefault','Save density as project default')}</div>`
}

function manual(p,state){
 const scoped=S.scopePassages(p.structure,state.scope)
 return `<details id=planManual><summary>Add a frame by hand</summary>
 <label>Passage<select id=manPassage>${scoped.map(x=>`<option value="${esc(x.id)}">${esc(x.id)} · ${esc(cut(p.manuscript.slice(x.start,x.end),40))}</option>`).join('')}</select></label>
 <label>Exact quote from the passage · the frame goes after it<input id=manQuote maxlength=600></label>
 <label>Shot purpose<select id=manType>${Object.entries(S.TYPES).filter(([k])=>k!=='dialogue').map(([k,t])=>`<option value="${k}">${esc(t.label)}</option>`).join('')}</select></label>
 <label>Visible instant<input id=manValue maxlength=600></label>${btn('planAdd','Add frame')}</details>`
}

function suggest(settings,connected,instruction){
 return `<details id=planSuggest><summary>Suggest beats</summary>
 <p>Opening, previewing and applying a plan make no provider calls. This action sends the passages in this scope and your instruction to ${esc(settings?providerLabel(settings.defaults.assistant.provider)+' · '+(settings.defaults.assistant.model||'default'):'the Assistant model')}.
 Results arrive in Story → Analysis as a production draft. Preview and commit it, then preview this plan again.</p>
 <label>Instruction · optional<textarea id=planInstruction maxlength=1200 placeholder="For example: fewer frames during the dinner conversation">${esc(instruction)}</textarea></label>
 ${connected&&settings?btn('planSuggest','Suggest beats'):'<p>Open the local server link to suggest beats.</p>'}</details>`
}

function deps(p,d){
 if(!d)return ''
 const label=id=>esc(p.assets.find(a=>a.id===id)?.label||id)
 return `<p><b>Inputs in order</b>${d.bindings.map(b=>`<br>@image${b.slot} · ${label(b.asset)} · ${esc(b.role)} · ${esc(b.names.join(', '))}`).join('')||' · none'}</p>
 ${d.missing.length?`<p><b>Missing</b>${d.missing.map(m=>`<br>${esc(m.purpose)} · ${esc(m.name)} (${esc(m.record)}) · ${esc(m.framing)}`).join('')}</p>`:''}
 ${d.conflicts.length?`<p><b>Conflicts</b>${d.conflicts.map(m=>`<br>${esc(m.name)} · ${esc(m.reason)}`).join('')}</p>`:''}
 ${d.planned.length?`<p><b>Planned, not attached</b>${d.planned.map(x=>`<br>${esc(x.frame||x.name)} · ${esc(x.role)} · ${esc(x.status)}`).join('')}</p>`:''}
 ${d.limits.map(x=>`<p>${esc(x)}</p>`).join('')}`
}

function brief(c){
 const b=c.plan?.brief
 if(!b)return ''
 const id=esc(c.candidate||c.frame)
 const field=(k,label)=>`<label>${label}<input data-brief="${esc(k)}" data-cand="${id}" value="${esc(b[k])}"></label>`
 return `${field('instant','Visible instant')}${field('framing','Framing')}${field('camera','Camera')}${field('lighting','Lighting')}
 <p><b>Cast</b>${b.cast.map(x=>`<br>${esc(x.name)} · ${esc(x.position)}${x.wardrobe?' · '+esc(x.wardrobe):''}<br><small>${x.readable?
  `Expression · ${esc(x.expression||'not in the manuscript yet')} · Gaze · ${esc(x.gaze||'not in the manuscript yet')}`:'Face unreadable · '+esc(x.posture||'describe posture')}</small>`).join('')||' · none'}</p>
 <p>${b.location?'Location · '+esc(b.location.name):'No location established'}${b.props.length?' · Props · '+esc(b.props.map(x=>x.name+(x.owner?' ('+x.owner+')':'')).join(', ')):''}</p>
 ${b.flags.length?`<p><b>Check</b>${b.flags.map(f=>'<br>'+esc(f)).join('')}</p>`:''}
 ${b.assumptions.length?`<p><b>Assumptions</b>${b.assumptions.map(f=>'<br>'+esc(f)).join('')}</p>`:''}
 ${c.candidate?btn('planBrief','Save brief',c.candidate):''}`
}

// Positions offered for a frame whose placement quote moved. Exact matches first, else sentences near its old passage.
export function relocations(p,c){
 if(c.relocate.candidates.length)return c.relocate.candidates.map(x=>({passage:x.passage,start:x.start,quote:c.relocate.quote}))
 const old=c.plan?.placement?.passage
 return S.positions(p,p.structure.passages.some(x=>x.id===old)?old:p.structure.passages[0].id)
}
function row(p,state,c,i,rules){
 const plan=state.plan,next=plan.changes.slice(i+1).find(x=>x.candidate)
 const pick=S.actionable(c),checked=pick&&!state.deselected.has(c.id)
 const d=c.plan?.dependencies
 const ready=d?d.ready?'References ready':plural(d.missing.length+d.conflicts.length,'reference')+' outstanding':''
 const pl=c.plan?.placement,ctx=pl&&S.context(p,pl)
 const tpl=c.plan?.template&&rules?.templates?.[c.plan.template]
 const prot=c.protected?.length?'Protected · '+c.protected.join(', '):c.pinned?'Pinned':'Unprotected'
 const g=c.group
 return `<article class=planrow><label class=check>${pick?`<input type=checkbox class=planPick value="${esc(c.id)}" ${checked?'checked':''}>`:''}
 <span><b>${esc(c.frame)}</b> · ${esc(KIND[c.kind])}${c.plan?.type?' · '+esc(S.TYPES[c.plan.type]?.label):''}</span></label>
 <p class=excerpt>${esc(cut(pl?.quote||c.title,90))}</p><small>${esc(prot)}${ready?' · '+esc(ready):''}</small>
 <details data-change="${esc(c.id)}"><summary>Details for ${esc(c.frame)}</summary>
 ${ctx?`<p class=prose>…${esc(ctx.before)}<mark>▲ ${esc(c.frame)}</mark>${esc(ctx.after)}…</p><small>${esc(pl.passage)} · line ${esc(c.reader[0])}${c.reader[1]!=null?' · column '+esc(c.reader[1]):''}</small>`:''}
 <p>${esc(c.plan?.rationale||c.reason||'')}</p>
 ${c.relocate?`<p>The old placement quote “${esc(cut(c.relocate.quote,120))}” is no longer at its position.</p>
  <label>New position<select id="relocate-${esc(c.frame)}">${relocations(p,c).map((x,j)=>`<option value="${j}">${esc(x.passage)} · ${esc(cut(x.quote,50))}</option>`).join('')}</select></label>
  ${btn('planRelocate','Relocate',c.frame)}`:''}
 ${c.plan?.coverage?`<p>Covers ${esc(c.plan.coverage.passages.join(', '))} · lines ${esc(c.plan.coverage.lines.join('–'))} · nonblank ${esc(c.plan.coverage.nonblank.join('–'))}</p>`:''}
 ${['add','move','replace','update','pin','unpin','keep'].includes(c.kind)&&c.plan?.brief?brief(c):''}
 ${tpl?`<p>Template · ${esc(tpl.heading)}</p>`:''}${deps(p,d)}
 ${c.candidate?`<div class=row>${btn('planPin',c.pinned?'Unpin':'Pin',c.candidate)}${c.manualSaved?'':` ${c.protected?.length?'':btn('planExclude','Exclude',c.candidate)}
  ${g?.items?.length>1?btn('planSplit','Split',c.candidate):''}${next&&!next.manualSaved&&next.plan?.scene===c.plan?.scene&&next.kind!=='keep'?btn('planCombine','Combine with '+next.frame,c.candidate+'|'+next.candidate):''}
  ${btn('planMove','Move earlier',c.candidate+'|-1')}${btn('planMove','Move later',c.candidate+'|1')}`}</div>`:''}</details></article>`
}

export function panel(p,state,rules,settings,connected,frame){
 const ws=p.production,s=p.structure
 const check=S.checkRules(rules)
 if(!s?.passages?.length)return `<section><p>Planning needs the manuscript outline.</p>${btn('planOutline','Build manuscript outline','','primary')}</section>`
 const scoped=S.scopePassages(s,state.scope),chapterIds=[...new Set(scoped.map(x=>x.chapter))]
 const protectedCount=p.frames.filter(f=>S.protection(f).length).length
 const open=ws?ws.issues.filter(i=>i.status==='open').length:0
 const plan=state.plan
 let html=`<section><h2>Plan illustrations</h2>
 <p>${chapterIds.length?esc(chapterIds.map(id=>id+' · '+(s.chapters.find(c=>c.id===id)?.title||'')).join(', ')):'No chapter selected'} · ${plural(p.frames.length,'frame')} · ${protectedCount} protected · ${plural(open,'open continuity issue')}</p>
 ${ws?'':'<p>No production records yet. Plan by hand, or run structured analysis in Story and commit it for automatic proposals.</p>'}
 ${check.ok?`<small>Visual Novel Illustrator ${esc(rules.version)} · ${esc(rules.digest.slice(0,12))}</small>`:
  `<p role=alert>Illustrator rules are unavailable (${esc(check.problems.slice(0,2).join(', '))}). Automatic selection is off. Add frames by hand here, or keep editing in Storyboard and the scene editor.</p>`}
 ${controls(p,state)}</section>${manual(p,state)}${suggest(settings,connected,state.instruction)}`
 if(state.result)html+=`<section role=status><h2>Applied ${esc(state.result.plan)}</h2><p>${plural(state.result.changed,'change')} saved together. Undo restores the previous plan.</p>
  ${state.result.firstUnresolved?`<p>First unresolved dependency · ${esc(state.result.firstUnresolved.frame)} · ${esc(state.result.firstUnresolved.missing?.purpose||state.result.firstUnresolved.missing?.reason||'')} ${esc(state.result.firstUnresolved.missing?.name||'')}</p>
  <div class=row>${btn('tab','Open Assets','Assets:Reference images')}${btn('edit','Open '+state.result.firstUnresolved.frame+' in the editor',state.result.firstUnresolved.frame)}</div>`:'<p>Every applied frame has its references.</p>'}</section>`
 if(plan){
  const t=plan.totals
  const selected=plan.changes.filter(c=>S.actionable(c)&&!state.deselected.has(c.id)).length
  html+=`<section><h2>Preview</h2><p>${t.existing} existing → ${t.proposed} proposed in scope · ${t.additions} new · ${t.moves} moves · ${t.replaced} placeholders replaced · ${t.preserved} preserved · ${t.retired} retired · ${t.omissions} omitted · ${t.missing} missing references</p>
  ${plan.inputs.beats?'':'<p>No reviewed beats in this scope. Add frames by hand or suggest beats.</p>'}
  ${plan.inputs.unresolved.length?`<p>Unresolved identities · ${esc(plan.inputs.unresolved.join(', '))}</p>`:''}${plan.inputs.staleEvidence?`<p>${plural(plan.inputs.staleEvidence,'stale citation')} ignored. Review Story → Issues.</p>`:''}
  ${plan.notes.map(n=>`<p role=alert>${esc(n)}</p>`).join('')}
  ${plan.refused.map(([a,b,why])=>`<p role=alert>${esc(a)} and ${esc(b)} cannot be combined. ${esc(why||'Cause and reaction stay separate.')}</p>`).join('')}
  ${plan.downstream.length?`<p><b>Later frames to recheck</b>${plan.downstream.map(d=>`<br>${esc(d.frame)} · ${esc(d.changes.join(', '))}`).join('')}</p>`:''}
  <div class=row>${btn('planReader','Preview in Reader')}${btn('planApply','Apply selected changes · '+selected,'','primary')}</div></section>
  <div class=planlist>${plan.changes.map((c,i)=>row(p,state,c,i,rules)).join('')||'<p>No frames in this scope.</p>'}</div>
  ${plan.omitted.length?`<details><summary>Omitted moments (${plan.omitted.length})</summary>${plan.omitted.map(o=>`<div class=row><span>${esc(o.id)} · ${esc(S.TYPES[o.type].label)} · ${esc(cut(o.value,60))} · ${esc(o.reason)}</span>${btn('planPin','Include',o.id)}</div>`).join('')}</details>`:''}
  ${plan.unillustrated.length?`<details><summary>Unillustrated passages (${plan.unillustrated.length})</summary><p>These passages stay in Reader without an illustration.</p>${plan.unillustrated.map(id=>btn('cite','Open '+id,id)).join(' ')}</details>`:''}`
 }
 const undo=p.storyboard?.undo?.at(-1),retired=p.storyboard?.retired||[]
 if(undo)html+=`<section>${btn('planUndo','Undo '+undo.plan)}<p>Restores frame placements and membership from before ${esc(undo.plan)}. Later prompt, note, reference and take edits stay.</p></section>`
 if(retired.length)html+=`<details><summary>Retired frames (${retired.length})</summary>${retired.map(r=>`<div class=row><span>${esc(r.frame.id)} · ${esc(r.frame.title)} · ${esc(r.plan)}</span>${btn('planRestore','Restore',r.frame.id)}</div>`).join('')}</details>`
 return html
}
