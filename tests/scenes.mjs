// Phase 6 scene production. Synthetic fixtures only. No provider, browser, server or network.
import assert from 'node:assert/strict'
import * as R from '../web/references.js'
import * as S from '../web/storyboard.js'
import * as SC from '../web/scenes.js'
import {build,text} from './scenes-fixture.mjs'

globalThis.fetch=()=>{throw Error('Scene helpers must not make network requests')}
const sha=c=>c.repeat(64)
const png=c=>({sha256:sha(c),bytes:8,type:'image/png'})
let tick=0
const now=()=>new Date(Date.UTC(2026,0,2,0,0,tick++)).toISOString()
const DIGEST={'A-ADA':'a','A-BEA':'b','A-HALL':'c'}
const fresh=async()=>{const q=await build(id=>DIGEST[id]?png(DIGEST[id]):{});R.normalize(q);return q}
const frame=(q,id)=>q.frames.find(f=>f.id===id)

// Three frames from brief to selected master: resolve plan, prompt provenance, inputs, previous frame and takes.
const q=await fresh()
const f1=frame(q,'F001')
const resolved=SC.resolvePlan(q,f1)
assert.deepEqual(f1.inputs.map(i=>[i.slot,i.asset,i.role]),[[1,'A-ADA','Identity'],[2,'A-BEA','Identity']])
assert.equal(resolved.attached,2)
assert.deepEqual(resolved.missing.map(m=>[m.name,m.reason]),[['Hall · Location plate','Master not approved']])
// Missing master and no reference are reported, not attached.
const f2=frame(q,'F002')
const r2=SC.resolvePlan(q,f2)
assert.deepEqual(f2.inputs.map(i=>i.asset),['A-BEA','A-ADA'])
assert.deepEqual(r2.missing.map(m=>m.reason),['Missing master'])
// A repeated image is attached once with both roles. Slots renumber contiguously.
const dupe=await fresh()
dupe.assets.push({...structuredClone(dupe.assets[0]),id:'A-ADA-COPY',need:null,label:'Ada copy'})
const fd=frame(dupe,'F001')
fd.inputs=[{asset:'A-ADA',slot:1,role:'Identity'},{asset:'A-BEA',slot:2,role:'Identity'},{asset:'A-ADA-COPY',slot:3,role:'Pose'}]
fd.inputs=SC.dedupe(dupe,fd.inputs)
assert.deepEqual(fd.inputs.map(i=>[i.slot,i.asset,i.role]),[[1,'A-ADA','Identity + Pose'],[2,'A-BEA','Identity']])
assert.throws(()=>SC.bindAsset(dupe,fd,'A-ADA-COPY','Pose'),/already attached/)
assert.throws(()=>SC.bindAsset(dupe,fd,'A-BEA','Expression'),/not as a reference/)

// Prompt provenance and history. Nothing replaces the prompt except setPrompt.
SC.setPrompt(f1,'@image1 Ada at left, wary eyes on Bea. @image2 Bea at right, calm, gaze on Ada.',{provenance:'brief',job:'job-draft'},now())
assert.deepEqual([SC.promptInfo(f1).provenance,SC.promptInfo(f1).version,SC.promptInfo(f1).job],['brief',1,'job-draft'])
SC.setPrompt(f1,'@image1 Ada, wary, eyes on Bea, tight on the door. @image2 Bea, calm, gaze on Ada.',{provenance:'rewrite',job:'job-rw',instruction:'tighter framing on the door'},now())
assert.equal(SC.promptInfo(f1).instruction,'tighter framing on the door')
assert.deepEqual(f1.prompts.map(x=>[x.version,x.provenance,x.job]),[[1,'brief','job-draft']])
assert.equal(SC.promptText(f1,1),'@image1 Ada at left, wary eyes on Bea. @image2 Bea at right, calm, gaze on Ada.')
assert.equal(SC.setPrompt(f1,f1.prompt,{provenance:'manual'},now()),false)
// Takes record prompt version, inputs, settings, job or upload and the reported cost.
const sent=SC.inputRecord(q,f1)
const t1=SC.addTake(f1,png('1'),{job:'job-1',cost:'0.04',promptVersion:2,inputs:sent,settings:{provider:'spicy',model:'m',aspect:'16:9',resolution:'3k',options:{}}},now())
assert.deepEqual([t1.version,t1.prompt.version,t1.cost,t1.inputs[1].asset,t1.settings.provider],['v1',2,'0.04','A-BEA','spicy'])
assert.ok(t1.prompt.text.includes('tight on the door'))
assert.equal(SC.addTake(f1,png('1'),{job:'job-1'},now()),null)
const t2=SC.addTake(f1,png('2'),{upload:true,inputs:sent},now())
assert.deepEqual([t2.version,t2.upload,t2.job],['v2',true,null])
assert.equal(SC.addTake(f1,png('2'),{upload:true},now()),null)
SC.selectTake(f1,'v1',now())
assert.equal(f1.master.sha256,sha('1'))
// Prompt, binding and settings changes keep every take and the master, and flag the frame until a new master.
SC.setPrompt(f1,'@image1 Ada. @image2 Bea, smiling.',{provenance:'manual'},now())
assert.ok(SC.flags(q,f1).includes(SC.FLAGS.prompt))
SC.moveInput(f1,0,1)
assert.deepEqual(f1.inputs.map(i=>[i.slot,i.asset]),[[1,'A-BEA'],[2,'A-ADA']])
SC.moveInput(f1,1,-1)
assert.ok(SC.setRender(f1,{aspect:'3:2',options:{seed:7}}))
assert.deepEqual(f1.render,{aspect:'3:2',options:{seed:7}})
assert.equal(SC.setRender(f1,{aspect:'3:2',options:{seed:7}}),false)
assert.deepEqual([f1.takes.length,f1.selected,f1.master.sha256],[2,'v1',sha('1')])
SC.selectTake(f1,'v2',now())
assert.ok(!SC.flags(q,f1).includes(SC.FLAGS.prompt))
assert.ok(f1.takes.some(t=>t.version==='v1'))
// History keeps at least ten earlier versions.
const h=structuredClone(f1)
for(let i=0;i<70;i++)SC.setPrompt(h,'version '+i,{provenance:'manual'},now())
assert.equal(h.prompts.length,SC.PROMPT_HISTORY)
assert.ok(SC.PROMPT_HISTORY>=10)
assert.equal(h.prompts.at(-1).text,'version 68')

// Previous frame. Only the last reliable selected render in the same continuous scene and timeline.
assert.equal(SC.previousFor(q,f2).frame,null)
assert.match(SC.previousFor(q,f2).skipped[0].reason,/Master review pending/)
SC.approveTake(f1,'v2',now())
const prev=SC.attachPrevious(q,f2)
assert.equal(prev.frame.id,'F001')
assert.deepEqual(f2.inputs.at(-1),{previous:{frame:'F001',version:'v2',digest:sha('2')},role:'Continuity · blocking, lighting and object positions',slot:3})
const out=SC.sendable(q,f2)
assert.deepEqual(out.map(x=>[x.slot,x.source,x.id,x.version]),[[1,'asset','A-BEA','v1'],[2,'asset','A-ADA','v1'],[3,'previous','F001','v2']])
// A changed take on the earlier frame stops the request.
const stale=structuredClone(q)
SC.selectTake(frame(stale,'F001'),'v1',now())
assert.throws(()=>SC.sendable(stale,frame(stale,'F002')),/changed its selected take/)
// Drift and pending reviews are skipped. The carried state is offered in words.
const drift=structuredClone(q)
SC.addFlag(frame(drift,'F001'),SC.FLAGS.anchor)
const none=SC.previousFor(drift,frame(drift,'F002'))
assert.equal(none.frame,null)
assert.match(none.skipped[0].reason,/Anchor moved/)
assert.match(none.carried,/Carry from F001: positions Ada screen left, Bea screen right; lighting lamplight; location Hall/)
assert.throws(()=>SC.sendable(drift,frame(drift,'F002')),/no longer a reliable continuity input/)
// A reset is never crossed.
const reset=SC.previousFor(q,frame(q,'F005'))
assert.equal(reset.frame,null)
assert.match(reset.skipped[0].reason,/Reset/)
// A changed asset master stops the request until it is accepted.
const swapped=structuredClone(q)
const ada=swapped.assets.find(a=>a.id==='A-ADA')
R.addTake(ada,png('9'),{upload:true},now());R.selectMaster(ada,'v2',now())
assert.ok(SC.flags(swapped,frame(swapped,'F001')).includes(SC.FLAGS.reference))
assert.throws(()=>SC.sendable(swapped,frame(swapped,'F001')),/Reference updated/)
SC.acceptMaster(swapped,frame(swapped,'F001'),0)
assert.equal(SC.sendable(swapped,frame(swapped,'F001'))[0].digest,sha('9'))
// Expression or gaze bindings, duplicates and missing masters are refused before any request.
const gaze=structuredClone(q)
frame(gaze,'F002').inputs[0].role='Expression'
assert.throws(()=>SC.sendable(gaze,frame(gaze,'F002')),/not as a reference/)
assert.throws(()=>SC.promptSource(gaze,frame(gaze,'F002'),'draft'),/not as a reference/)
const missing=structuredClone(q)
frame(missing,'F003').inputs=[{asset:'A-KEY',slot:1,role:'Prop'}]
assert.throws(()=>SC.sendable(missing,frame(missing,'F003')),/Missing master · Key/)
assert.equal(R.tagsMatch('@image1 @image3',2),false)

// Draft and rewrite sources carry the brief, bindings and continuity as data.
const draft=JSON.parse(SC.promptSource(q,f2,'draft'))
assert.deepEqual(draft.references,['@image1 Bea · Identity','@image2 Ada · Identity','@image3 previous frame F001 v2 · Continuity · blocking, lighting and object positions'])
assert.equal(draft.brief.instant,'Bea hands Ada the key')
assert.equal(draft.continuity.attached,'F001')
assert.equal(draft.passage,'Bea handed over the key. Ada took it.')
assert.throws(()=>SC.promptSource(q,f1,'rewrite',''),/instruction/)
const rw=JSON.parse(SC.promptSource(q,f1,'rewrite','tighter framing on the envelope'))
assert.deepEqual([rw.mode,rw.instruction,rw.prompt],['rewrite','tighter framing on the envelope',f1.prompt])
// Brief edits save with manual provenance. Gaps for expression and gaze are listed.
assert.deepEqual(SC.briefGaps(SC.briefOf(f2)),['Bea expression','Bea gaze','Ada expression','Ada gaze'])
assert.ok(SC.editBrief(f2,{lighting:'one lamp, warm',cast:[{expression:'steady',gaze:'at Ada'},{expression:'surprised',gaze:'down at the key'}],castAdd:'Cat'},now()))
const b2=SC.briefOf(f2)
assert.deepEqual([b2.lighting,b2.cast[1].gaze,b2.cast.at(-1).name,b2.manual.provenance],['one lamp, warm','down at the key','Cat','manual'])
assert.ok(S.protection(f2).includes('brief'))
assert.equal(SC.editBrief(f2,{lighting:'one lamp, warm'},now()),false)

// Provider limits are flagged, never truncated.
const settings={defaults:{reference_limit:10,scenes:{provider:'openai',model:'img',aspect:'16:9',resolution:'2k'}},
 limits:{openai:{references:10,bytes:25e6,aspects:['1:1','3:2','2:3'],options:false},spicy:{references:10,bytes:1e7,aspects:null,options:true}}}
const profile=SC.renderProfile(settings,{render:{options:{seed:1}}})
const problems=SC.limitProblems(settings,profile,[{slot:1,image:{bytes:3e7}}])
assert.equal(problems.length,3)
assert.match(problems.join(' '),/does not offer 16:9/)
assert.match(problems.join(' '),/takes no extra options/)
assert.deepEqual(SC.limitProblems(settings,SC.renderProfile(settings,{render:{provider:'spicy',model:'s'}}),[]),[])
assert.match(SC.limitProblems(settings,SC.renderProfile(settings,{render:{provider:'spicy'}}),[]).join(),/Set a model/)
assert.throws(()=>SC.parseOptions('prompt = override'),/not allowed/)
assert.deepEqual(SC.parseOptions('seed = 7\nguidance = 2.5\nsafe = true\nstyle = film'),{seed:7,guidance:2.5,safe:true,style:'film'})

// Frame contract. Legacy and previous bindings round-trip. Exactly one source each.
const legacy={id:'L',source_lines:[1,1],inputs:[{asset:'A',slot:1,role:'Identity'}],takes:[{image:{}}],prompt:'',notes:''}
SC.validateFrame(legacy)
SC.validateFrame(JSON.parse(JSON.stringify(f2)))
SC.validateFrame(JSON.parse(JSON.stringify(f1)))
for(const bad of [{slot:1},{asset:'A',previous:{frame:'F',version:'v1',digest:sha('a')},slot:1},{previous:{frame:'F',version:'1',digest:sha('a')}},
 {previous:{frame:'F',version:'v1',digest:'abc'}},{asset:''}])
 assert.throws(()=>SC.validateFrame({...legacy,inputs:[bad]}),/Invalid reference/)
assert.throws(()=>SC.validateFrame({...legacy,render:{provider:'other'}}),/render/)
assert.throws(()=>SC.validateFrame({...legacy,render:{options:{image_urls:'x'}}}),/render/)
assert.throws(()=>SC.validateFrame({...legacy,prompt_source:{provenance:'auto',version:1}}),/prompt provenance/)

// Structural edits: split, move and merge with takes and approvals, previewed and undoable.
const base=await fresh()
for(const id of ['F001','F002','F003']){
 const f=frame(base,id)
 SC.addTake(f,png(id.at(-1)),{job:'job-'+id},now())
 SC.selectTake(f,'v1',now())
}
SC.approveTake(frame(base,'F003'),'v1',now())
frame(base,'F004').inputs=[{previous:{frame:'F003',version:'v1',digest:sha('3')},slot:1,role:'Continuity'}]
base.rev=1
const order=q=>q.frames.map(f=>f.id)
const at=(q,id)=>S.fromReader(q.manuscript,frame(q,id),q.numbered)
// Split keeps the takes on the original ID and allocates a lettered insert at the original anchor.
const options=SC.splitOptions(base,frame(base,'F001'))
assert.deepEqual(options.map(o=>o.quote),['Ada opened the door.'])
assert.equal(SC.previewSplit(base,'F001',options[0]).insert,'F001A')
const split=SC.applySplit(base,'F001',options[0],now())
assert.equal(split.insert,'F001A')
assert.deepEqual(order(split.project),['F001','F001A','F002','F003','F004','F005'])
assert.equal(frame(split.project,'F001').takes.length,1)
assert.equal(frame(split.project,'F001A').takes.length,0)
assert.equal(at(split.project,'F001'),text.indexOf('Ada opened the door.')+'Ada opened the door.'.length)
assert.equal(at(split.project,'F001A'),at(base,'F001'))
assert.ok(SC.flags(split.project,frame(split.project,'F001')).includes(SC.FLAGS.anchor))
assert.equal(frame(split.project,'F001A').plan.candidate,null)
// A job submitted before the split is flagged on the frame that kept the ID.
assert.ok(SC.splitSince(frame(split.project,'F001'),Date.parse('2026-01-01T00:00:00Z')/1000))
assert.ok(!SC.splitSince(frame(split.project,'F001'),Date.parse('2027-01-01T00:00:00Z')/1000))
const unsplit=S.undo(split.project)
assert.deepEqual(order(unsplit),order(base))
assert.deepEqual(frame(unsplit,'F001'),frame(base,'F001'))
// A second split reuses the next free letter, and IDs from retired or merged frames are never reused.
assert.equal(SC.previewSplit(split.project,'F001',options[0]).insert,'F001B')
// Move anchor uses the planner's placement options. The ID, takes and master stay.
const moves=SC.moveOptions(base,frame(base,'F002'))
const target=moves.find(o=>o.quote==='Bea handed over the key.')
assert.ok(moves.some(o=>o.current))
const moved=SC.applyMove(base,'F002',target,now())
assert.equal(at(moved,'F002'),text.indexOf('Bea handed over the key.')+'Bea handed over the key.'.length)
assert.deepEqual([frame(moved,'F002').takes.length,frame(moved,'F002').selected],[1,'v1'])
assert.ok(SC.flags(moved,frame(moved,'F002')).includes(SC.FLAGS.anchor))
assert.deepEqual(frame(S.undo(moved),'F002'),frame(base,'F002'))
// Locked, approved or pinned frames need an explicit unlock.
assert.deepEqual(SC.structuralBlock(frame(base,'F003')),['approved'])
assert.throws(()=>SC.applyMove(base,'F003',moves[0],now()),/Unlock it/)
const pinned=structuredClone(base);frame(pinned,'F002').pinned=true
assert.throws(()=>SC.applySplit(pinned,'F002',moves[0],now()),/pinned/)
const locked=structuredClone(base);SC.lock(frame(locked,'F002'),now())
assert.deepEqual(SC.structuralBlock(frame(locked,'F002')),['locked'])
SC.unlock(frame(locked,'F002'),now())
assert.deepEqual(SC.structuralBlock(frame(locked,'F002')),[])
// Merge two frames that each have v1. Pending work on either frame blocks the merge.
assert.match(SC.mergeBlockers(base,'F002').join(),/F003 is approved/)
const m=structuredClone(base)
SC.unlock(frame(m,'F003'),now())
assert.deepEqual(SC.mergeBlockers(m,'F002'),[])
const job=(state,extra)=>({id:'j-'+state,target:'F003',task:'scenes',state,remote:null,...extra})
assert.match(SC.mergeBlockers(m,'F002',[job('running')]).join(),/active job/)
for(const state of ['interrupted','unknown','recoverable'])assert.match(SC.mergeBlockers(m,'F002',[job(state)]).join(),/uncertain/)
assert.match(SC.mergeBlockers(m,'F002',[job('failed',{remote:'task-1'})]).join(),/uncertain/)
assert.match(SC.mergeBlockers(m,'F002',[job('complete')]).join(),/not registered/)
assert.deepEqual(SC.mergeBlockers(m,'F002',[job('complete',{id:'job-F003'}),job('failed')]),[])
const queued=structuredClone(m);queued.queue.push('F003')
assert.match(SC.mergeBlockers(queued,'F002').join(),/queued/)
assert.match(SC.mergeBlockers(m,'F004').join(),/different narrative scenes/)
assert.throws(()=>SC.applyMerge(m,'F002',now(),[job('running')]),/active job/)
const pv=SC.previewMerge(m,'F002')
assert.deepEqual([pv.keep,pv.remove,pv.versions,pv.master,pv.approvals],['F002','F003',{v1:'v2'},'v1',1])
const merged=SC.applyMerge(m,'F002',now(),[])
const kept=frame(merged,'F002')
assert.deepEqual(order(merged),['F001','F002','F004','F005'])
assert.deepEqual(kept.takes.map(t=>[t.version,t.image.sha256,t.origin?.frame??null,t.origin?.version??null,!!t.approvedAt]),
 [['v1',sha('2'),null,null,false],['v2',sha('3'),'F003','v1',false]])
assert.deepEqual([kept.selected,kept.master.sha256],['v1',sha('2')])
assert.equal(kept.merged[0].frame,'F003')
assert.deepEqual(kept.merged[0].versions,{v1:'v2'})
assert.ok(kept.merged[0].decisions.some(d=>d.action==='approve'&&d.version==='v1'&&d.mapped==='v2'))
assert.ok(!kept.decisions.some(d=>d.action==='approve'))
assert.deepEqual(frame(merged,'F004').inputs[0].previous,{frame:'F002',version:'v2',digest:sha('3')})
assert.deepEqual(merged.storyboard.aliases.F003,{frame:'F002',versions:{v1:'v2'},date:merged.storyboard.aliases.F003.date})
assert.deepEqual(kept.source_lines,[5,7])
assert.equal(at(merged,'F002'),at(base,'F003'))
assert.equal(at(merged,'F004'),at(base,'F004'))
S.validate(merged.storyboard)
// The merged ID is never reallocated.
assert.ok(!['F003'].includes(SC.previewSplit(merged,'F002',SC.splitOptions(merged,kept)[0]).insert))
// Undo restores the original IDs, takes, approvals and links.
assert.match(S.undoPreview(merged).plan,/Merge F003 into F002/)
const back=S.undo(merged)
assert.deepEqual(order(back),order(m))
assert.deepEqual(frame(back,'F003'),frame(m,'F003'))
assert.deepEqual(frame(back,'F002'),frame(m,'F002'))
assert.deepEqual(frame(back,'F004').inputs,frame(m,'F004').inputs)
assert.deepEqual(back.storyboard.aliases,{})
// Later edits are reported before an undo.
const edited=structuredClone(merged)
frame(edited,'F002').notes='later note'
assert.match(S.undoPreview(edited).conflicts[0].change,/Edited since/)
// Review follow-ups.
// Split boundaries are character offsets. Anything else in an import is refused.
for(const bad of [{sourceStart:-1},{sourceEnd:1.5},{sourceStart:'4'}])assert.throws(()=>SC.validateFrame({...legacy,...bad}),/split boundary/)
SC.validateFrame(frame(split.project,'F001A'))
// Saving an untouched frame without a plan creates no brief.
{
 const x={id:'X',source_lines:[1,1],inputs:[],takes:[],prompt:''}
 assert.equal(SC.editBrief(x,{instant:'',framing:'',camera:'',lighting:'',location:'',props:'',cast:[]},now()),false)
 assert.equal(x.brief,undefined)
 assert.equal(S.protection(x).includes('brief'),false)
 assert.ok(SC.editBrief(x,{instant:'A door opens'},now()))
 assert.equal(x.brief.instant,'A door opens')
}
// Timelines separate continuity. A bound previous input from another timeline is refused at submission.
{
 const bound=q=>{frame(q,'F003').inputs=[{previous:{frame:'F001',version:'v2',digest:sha('2')},slot:1,role:'Continuity'}];frame(q,'F003').prompt='@image1';return q}
 SC.sendable(bound(structuredClone(q)),frame(q,'F003'))
 const flash=bound(structuredClone(q));frame(flash,'F002').plan.timeline='flashback'
 assert.throws(()=>SC.sendable(flash,frame(flash,'F003')),/no longer a reliable/)
 assert.equal(SC.previousFor(flash,frame(flash,'F003')).frame,null)
}
// A move into the next narrative scene updates the frame's scene and chapter.
{
 const mv=await fresh(),o=SC.moveOptions(mv,frame(mv,'F004')).find(o=>o.quote==='# Chapter Two')
 const out=frame(SC.applyMove(mv,'F004',o,now()),'F004'),dest=mv.structure.passages.find(x=>x.id===o.passage)
 assert.deepEqual([out.plan.scene,out.plan.chapter],[dest.scene,dest.chapter])
 assert.notEqual(dest.scene,frame(mv,'F004').plan.scene)
}
// Merge history keeps the removed frame's revisions, brief, render, review and selection.
{
 const m3=structuredClone(m),gone=frame(m3,'F003')
 Object.assign(gone,{revisions:[{prompt:'old'}],brief:{instant:'x'},render:{provider:'spicy'},review:['anchor']})
 const h=frame(SC.applyMerge(m3,'F002',now(),[]),'F002').merged.at(-1)
 assert.deepEqual([h.revisions,h.brief,h.render,h.review,h.selected],[[{prompt:'old'}],{instant:'x'},{provider:'spicy'},['anchor'],gone.selected||null])
}
// Unlocking a pinned frame records the removed pin.
{
 const pin=structuredClone(base);frame(pin,'F002').pinned=true
 SC.unlock(frame(pin,'F002'),now())
 assert.equal(frame(pin,'F002').decisions.at(-1).unpinned,true)
}
console.log('PASS Phase 6 scenes: provenance, inputs, dedupe, previous frame, takes, limits, contract, split, move, merge, undo')

// Review regressions. A structural undo owns the edit, not later work.
const late=structuredClone(split.project),survivor=late.frames[0]
SC.setPrompt(survivor,'New words',{provenance:'manual'},now())
SC.addTake(survivor,png('7'),{job:'late'},now())
SC.selectTake(survivor,'v2',now())
SC.approveTake(survivor,'v2',now())
const restored=S.undo(late).frames[0]
assert.equal(restored.prompt,'New words')
assert.equal(restored.selected,'v2')
assert.ok(SC.approvedMaster(restored))
assert.equal(restored.takes[1].job,'late')
assert.equal(SC.excerpt(late,survivor),'Ada opened the door.')
assert.equal(JSON.parse(SC.promptSource(late,late.frames[1],'draft')).passage,'Bea waited by the lamp.')
SC.addTake(edited.frames[1],png('8'),{job:'later'},now())
assert.deepEqual(S.undo(edited).frames[1].takes.map(x=>x.version),['v1','v3'])
assert.deepEqual(pv.affected,['F004'])
assert.deepEqual(SC.mergeBlockers(m,'F002',[job('failed',{remote:'old',terminal:'expired'})]),[])
const anchored=structuredClone(m)
anchored.frames[1].insert_after=[5,2]
anchored.frames[2].insert_after=[7,5]
anchored.frames[2].merged=[{frame:'OLD',prompt:'earlier'}]
const combined=SC.applyMerge(anchored,'F002',now()).frames[1]
assert.deepEqual(combined.insert_after,[7,5])
assert.equal(combined.merged[0].merged[0].prompt,'earlier')
const blank={}
assert.equal(SC.editBrief(blank,{instant:'',cast:[]},now()),false)
assert.ok(!blank.brief)
const chain=structuredClone(q),bound=chain.frames[1]
assert.throws(()=>SC.moveInput(bound,2,-1),/last/)
assert.throws(()=>SC.moveInput(bound,1,1),/last/)
chain.frames.splice(1,0,{...structuredClone(bound),id:'F001A',reset:true})
assert.throws(()=>SC.sendable(chain,bound),/reliable/)
bound.plan.beats=['beat']
chain.production={records:[{id:'beat',facts:[{timeline:'past'}]}]}
assert.equal(SC.where(chain,bound).timeline,'past')
const planned=await fresh(),shot=planned.frames[0]
shot.plan.dependencies.bindings=[{asset:'A-HALL',slot:1,role:'Location'}]
shot.inputs=structuredClone(shot.plan.dependencies.bindings)
assert.throws(()=>SC.sendable(planned,shot),/approving/)
SC.resolvePlan(planned,shot)
assert.ok(!shot.inputs.some(x=>x.asset==='A-HALL'))
SC.bindAsset(planned,shot,'A-HALL','Location')
SC.resolvePlan(planned,shot)
assert.ok(shot.inputs.some(x=>x.asset==='A-HALL'&&x.manual))
