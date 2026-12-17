// Phase 4 storyboard planner. Synthetic fixtures only. No provider, browser, server or network.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {structure,normalizeLines} from '../web/manuscript.js'
import * as S from '../web/storyboard.js'

globalThis.fetch=()=>{throw Error('Planning must not make network requests')}
const rules=JSON.parse(readFileSync(new URL('../web/illustrator-rules.json',import.meta.url)))
assert.deepEqual(S.checkRules(rules).problems,[])
assert.equal(S.checkRules(rules).provenance.version,'2.3.2')
assert.equal(S.checkRules(null).ok,false)
assert.equal(S.checkRules({...rules,version:'3.0.0'}).ok,false)
assert.equal(S.checkRules({...rules,templates:{...rules.templates,prop:{text:''}}}).ok,false)

import {base,text,s,ws} from './storyboard-fixture.mjs'
const one={scope:{mode:'chapters',chapters:['CH001']}}
const adds=plan=>plan.changes.filter(c=>c.kind==='add')

// Balanced proposes three frames. Exchanges add no visible change.
const project=base()
const balanced=S.preview(project,{...one,settings:{density:'Balanced'}},rules)
assert.deepEqual(adds(balanced).map(c=>c.group.beats[0]),['BEAT001','BEAT006','BEAT007'])
assert.deepEqual(adds(balanced).map(c=>c.frame),['F001','F002','F003'])
assert.equal(balanced.omitted.filter(o=>o.type==='dialogue').length,4)
assert.match(balanced.omitted.find(o=>o.id==='C-BEAT002').reason,/composition held/)
// Phase 6. Plans keep the group's timeline, and a merged-away ID stays reserved through its alias.
assert.deepEqual(adds(balanced).map(c=>c.plan.timeline),['main','main','main'])
const aliased=base()
aliased.storyboard={version:1,settings:{density:'Balanced'},revisions:[],retired:[],undo:[],aliases:{F001:{frame:'F000',versions:{},date:'2026-01-01'}}}
assert.ok(!adds(S.preview(aliased,{...one,settings:{density:'Balanced'}},rules)).some(c=>c.frame==='F001'))
// The witness reaction sits after the recognition.
const reaction=adds(balanced)[2].plan.placement,recognized=text.indexOf('Wren recognized the signature')
assert.ok(S.anchorOffset(reaction)>=recognized+'Wren recognized the signature'.length)
assert.equal(text.slice(reaction.start,reaction.end),reaction.quote)
// Reviewed inputs and provenance.
assert.equal(balanced.skill.version,'2.3.2')
assert.equal(balanced.skill.digest,rules.digest)
assert.equal(balanced.source.sha256,s.sha256)
assert.deepEqual(balanced.totals,{existing:0,proposed:3,additions:3,moves:0,preserved:0,replaced:0,retired:0,placeholders:0,omissions:4,missing:1})
// Deterministic local selection.
assert.equal(JSON.stringify(S.preview(project,{...one,settings:{density:'Balanced'}},rules)),JSON.stringify(balanced))
// Chapter Two stays out of scope.
assert.ok(!balanced.changes.some(c=>c.group?.beats.includes('BEAT008')))

// Densities.
const sparse=S.preview(project,{...one,settings:{density:'Sparse'}},rules)
assert.deepEqual(adds(sparse).map(c=>c.group.beats[0]),['BEAT006'])
const detailed=S.preview(project,{...one,settings:{density:'Detailed'}},rules)
assert.ok(adds(detailed).length>=3)
assert.ok(!adds(detailed).some(c=>c.group.type==='dialogue'))
// Custom two keeps the reveal and reaction and lists the omitted arrival.
const custom=S.preview(project,{...one,settings:{density:'Custom',target:2}},rules)
assert.deepEqual(adds(custom).map(c=>c.group.beats[0]),['BEAT006','BEAT007'])
assert.match(custom.omitted.find(o=>o.id==='C-BEAT001').reason,/Outside the target of 2/)
const many=S.preview(project,{...one,settings:{density:'Custom',target:9}},rules)
assert.match(many.notes[0],/not achievable\. 3 frames/)
assert.throws(()=>S.preview(project,{...one,settings:{density:'Custom'}},rules),/target frame count/)
const perChapter=S.preview(project,{scope:{mode:'all'},settings:{density:'Custom',target:3,perChapter:{CH001:1}}},rules)
assert.deepEqual(adds(perChapter).map(c=>c.group.beats[0]),['BEAT006','BEAT008'])
// Exclusions and pins.
const edited=S.preview(project,{...one,settings:{density:'Sparse'},edits:{pins:['C-BEAT007'],excluded:['C-BEAT006']}},rules)
assert.deepEqual(adds(edited).map(c=>c.group.beats[0]),['BEAT007'])
assert.equal(adds(edited)[0].pinned,true)

// Shot brief and continuity at the insertion point.
const last=adds(balanced)[2].plan
assert.deepEqual(last.brief.cast.map(c=>c.name),['Wren','Hale'])
const wren=last.brief.cast[0]
assert.deepEqual([wren.expression,wren.gaze,wren.wardrobe],['eyes widening, lips parted','fixed on the signature','Wren · rain-dark coat'])
assert.equal(last.brief.location.id,'LOC001')
assert.equal(last.brief.lighting,'candlelight')
assert.ok(last.brief.flags.some(f=>/Hale’s expression/.test(f)))
assert.equal(last.template,'continuity')
// The arrival comes before any expression fact. Later revelations never leak backwards.
const first=adds(balanced)[0].plan
assert.equal(first.brief.cast.find(c=>c.id==='CHAR001').expression,'')
// Dependencies: Wren's face in @image1, the coat shares its digest so the roles merge, then the inn. Hale's face is missing.
assert.deepEqual(last.dependencies.bindings.map(b=>[b.slot,b.asset,b.role]),[[1,'A-WREN','Identity + Wardrobe'],[2,'A-INN','Location']])
assert.deepEqual(last.dependencies.missing.map(m=>m.need),['REQ-CHAR002-FACE'])
assert.equal(last.dependencies.ready,false)
assert.ok(last.dependencies.planned.some(x=>x.role==='Previous frame'))
assert.ok(!JSON.stringify(last.dependencies).match(/expression|gaze/i))
const reveal=adds(balanced)[1].plan
assert.deepEqual(reveal.brief.cast.map(c=>c.name),['Hale'])
assert.equal(reveal.coverage.passages[0],reveal.placement.passage)
// Source coverage keeps physical lines and the skill's nonblank numbering apart.
assert.deepEqual(first.coverage.lines,[3,11])
assert.deepEqual(first.coverage.nonblank,[2,6])

// Apply writes the accepted changes together, retains an undo snapshot and never touches the prose.
const applied=S.apply(project,balanced,balanced.changes.map(c=>c.id))
const q=applied.project
assert.equal(q.manuscript,text)
assert.deepEqual(q.frames.map(f=>f.id),['F001','F002','F003'])
assert.deepEqual(q.frames[2].insert_after,S.toReader(text,S.anchorOffset(reaction)))
assert.deepEqual(q.frames[2].inputs,[{planned:true,asset:'A-WREN',slot:1,role:'Identity + Wardrobe'},{planned:true,asset:'A-INN',slot:2,role:'Location'}])
assert.equal(q.frames[2].prompt,'')
assert.equal(q.frames[2].plan.skill.digest,rules.digest)
assert.equal(q.storyboard.current,'PLAN001')
assert.equal(applied.firstUnresolved.frame,'F001')
// A preview is bound to the project revision.
assert.throws(()=>S.apply({...q,rev:4},balanced,[]),/changed since the preview/)
// Applying an unchanged plan twice creates no duplicates.
q.rev=4
const again=S.preview(q,{...one,settings:{density:'Balanced'}},rules)
assert.equal(adds(again).length,0)
assert.ok(again.changes.every(c=>c.kind==='keep'))
assert.equal(S.simulate(q,balanced,balanced.changes.map(c=>c.id)).frames.length,3)

// Pinned frames are protected. Custom two shows three protected frames and the shortfall.
for(const f of q.frames)f.pinned=true
const pinned=S.preview(q,{...one,settings:{density:'Custom',target:2}},rules)
assert.equal(pinned.totals.preserved,3)
assert.equal(pinned.totals.retired,0)
assert.match(pinned.notes[0],/3 protected or pinned frames exceed the target of 2/)

// Undo restores the preceding plan without discarding later edits.
const later=structuredClone(q)
later.frames[1].prompt='Use @image1 for Hale.'
later.frames[1].notes='Kept'
const check=S.undoPreview(later)
assert.equal(check.plan,'PLAN001')
assert.ok(check.conflicts.some(c=>c.frame==='F002'&&c.field==='work'))
assert.ok(check.conflicts.some(c=>c.field==='pinned'))
const undone=S.undo(later)
assert.deepEqual(undone.frames,[])
// Pins added after the plan are later work too, so every frame retires with its edits.
assert.deepEqual(undone.storyboard.retired.map(r=>r.frame.id),['F001','F002','F003'])
assert.equal(undone.storyboard.retired[1].frame.prompt,'Use @image1 for Hale.')
assert.equal(undone.storyboard.current,null)
assert.equal(S.restoreRetired(undone,'F002').frames[0].notes,'Kept')

// Existing projects: lettered inserts, untouched import placeholders previewed separately, scoped replans.
const legacy=base()
legacy.frames=[{id:'F001',title:'Arrival',source_lines:[3,3],inputs:[],takes:[],master:null,prompt:'Edited',notes:''},
 {id:'F002',title:'Table',source_lines:[5,5],inputs:[],takes:[],master:null,prompt:'',notes:''},
 {id:'F003',title:'Dawn',source_lines:[19,19],inputs:[],takes:[],master:{sha256:'d'.repeat(64)},prompt:'',notes:'',
  takes:[{version:'v1',image:{sha256:'d'.repeat(64)},approvedAt:'2026-01-01'}],selected:'v1'}]
legacy.frames.splice(1,0,{id:'F001H',title:'Held',source_lines:[7,7],status:'held',inputs:[],takes:[],master:null,prompt:'',notes:'[ACTION: writer to fill]'})
const held=S.preview(legacy,{...one,settings:{density:'Balanced'}},rules)
assert.equal(held.changes.find(c=>c.frame==='F001H').kind,'keep')
assert.deepEqual(S.protection(legacy.frames[1]),['held','notes'])
assert.equal(S.simulate(legacy,held,held.changes.map(c=>c.id)).frames.find(f=>f.id==='F001H').notes,'[ACTION: writer to fill]')
legacy.frames.splice(1,1)
const replan=S.preview(legacy,{...one,settings:{density:'Balanced'}},rules)
const kinds=Object.fromEntries(replan.changes.map(c=>[c.frame,c.kind]))
assert.deepEqual(kinds,{F001:'keep',F002:'placeholder',F002A:'add',F002B:'add'})
assert.equal(replan.changes.find(c=>c.frame==='F002').reason,'Untouched import placeholder')
const rq=S.apply(legacy,replan,replan.changes.filter(c=>c.kind==='add').map(c=>c.id)).project
assert.deepEqual(rq.frames.map(f=>f.id),['F001','F002','F002A','F002B','F003'])
assert.equal(rq.frames.find(f=>f.id==='F003').takes.length,1)
// Retiring the placeholder is reversible and keeps its ID out of reuse.
rq.rev=4
const tidy=S.preview(rq,{...one,settings:{density:'Balanced'}},rules)
const placeholderChange=tidy.changes.find(c=>c.frame==='F002')
assert.equal(placeholderChange.kind,'placeholder')
const tq=S.apply(rq,tidy,[placeholderChange.id]).project
assert.deepEqual(tq.frames.map(f=>f.id),['F001','F002A','F002B','F003'])
assert.equal(tq.storyboard.retired.at(-1).frame.id,'F002')
assert.deepEqual(S.undo(tq).frames.map(f=>f.id),['F001','F002','F002A','F002B','F003'])
// Chapter Two keeps its approved frame and is untouched by a Chapter One replan.
assert.deepEqual(tq.frames.at(-1),rq.frames.at(-1))

// A replaced skill package affects future proposals only. Applied frames keep their provenance.
const upgraded={...rules,version:'2.4.0',digest:'f'.repeat(64)}
const later2=S.preview(q,{...one,settings:{density:'Balanced'}},upgraded)
assert.equal(later2.skill.version,'2.4.0')
assert.equal(q.frames[0].plan.skill.version,'2.3.2')
assert.equal(q.storyboard.revisions[0].skill.digest,rules.digest)
// Portable export and restore keep the storyboard and its retired frames.
const round=JSON.parse(JSON.stringify(tq))
S.validate(round.storyboard)
assert.deepEqual(round.storyboard.retired.map(r=>r.frame.id),['F002'])
assert.deepEqual(S.undo(round).frames.map(f=>f.id),['F001','F002','F002A','F002B','F003'])

// IDs never renumber neighbors.
const taken=new Set(['F013','F014','F013A'])
assert.equal(S.allocate('F013',taken,false,'F013'),'F013B')
assert.equal(S.allocate('F013A',new Set(['F013A']),false,'F001'),'F013B')
assert.equal(S.allocate('F014',taken,true,'F013'),'F015')
assert.equal(S.allocate(undefined,new Set(),false,undefined),'F001')
assert.equal(S.allocate(undefined,new Set(['F01']),false,'F01'),'F00A')

// Relocation after an external edit shows the old quote and candidate positions.
const moved=structuredClone(q)
moved.manuscript=text.replace('Hale opened the sealed envelope.','Hale tore open the sealed envelope.')
moved.structure=await structure(moved.manuscript)
for(const f of moved.frames)delete f.pinned
moved.frames[1].prompt='Keep me'
moved.production.records=moved.production.records.filter(r=>r.id!=='BEAT006')
const relocation=S.preview(moved,{...one,settings:{density:'Balanced'}},rules)
const lost=relocation.changes.find(c=>c.frame==='F002')
assert.equal(lost.kind,'keep')
assert.equal(lost.relocate.quote,'Hale opened the sealed envelope.')
assert.deepEqual(lost.relocate.candidates,[])
const target=S.positions(moved,moved.structure.passages.find(p=>moved.manuscript.slice(p.start,p.end).startsWith('Hale tore')).id)
  .find(x=>x.quote.startsWith('Hale tore'))
const fixed=S.preview(moved,{...one,settings:{density:'Balanced'},edits:{relocate:{F002:target}}},rules)
assert.equal(fixed.changes.find(c=>c.frame==='F002').kind,'move')

// Exact Reader positions across encodings. Reader counts code points per normalized line.
function readerPos(text,frame,numbered=false){
 const lines=normalizeLines(text).split('\n'),chars=Array.from(normalizeLines(text)),starts=[0]
 for(const line of lines)starts.push(starts.at(-1)+Array.from(line).length+1)
 const [line,col]=frame.insert_after
 const prefix=numbered?(lines[line-1]?.match(/^\s*\d+\s*\|/)?.[0]||''):''
 return Math.min((starts[line-1]??chars.length)+(col==null?Array.from(lines[line-1]||'').length:col+prefix.length),chars.length)
}
const tricky='\uFEFF# Café 😀\r\nThe e\u0301clair 👩🏽‍🔬 said "go" and "go".\rLone CR line.\nLast "go" here.'
for(let o=0;o<=tricky.length;o++){
 if(tricky[o-1]==='\r'&&tricky[o]==='\n')continue
 if(/[\uDC00-\uDFFF]/.test(tricky[o]||''))continue
 const pos=S.toReader(tricky,o)
 assert.equal(readerPos(tricky,{insert_after:pos}),Array.from(normalizeLines(tricky.slice(0,o))).length,'offset '+o)
 assert.equal(S.fromReader(tricky,{insert_after:pos}),o,'round trip '+o)
}
const numbered='1 | First line.\n2 | Second line.'
assert.deepEqual(S.toReader(numbered,numbered.indexOf('line.')+5,true),[1,12])
assert.equal(readerPos(numbered,{insert_after:[1,12]},true),Array.from('1 | First line.').length)
// Repeated quotes and mid-line placement on the tricky text stay exact through apply.
const ts=await structure(tricky)
const tp=ts.passages.find(p=>tricky.slice(p.start,p.end).includes('éclair'.normalize('NFD')))
const trick={format:'vns/1',title:'T',manuscript:tricky,structure:ts,production:null,assets:[],frames:[],queue:[],rev:1,
 storyboard:{version:1,settings:{density:'Balanced'}}}
const manual=S.preview(trick,{scope:{mode:'all'},settings:{density:'Balanced'},
 edits:{added:[{id:'MAN001',passage:tp.id,quote:'said "go"',type:'action',value:'Mid-line beat'}],pins:['MAN001']}},null)
assert.equal(manual.automatic,false)
assert.deepEqual(adds(manual).map(c=>c.candidate),['MAN001'])
const mid=adds(manual)[0]
assert.equal(readerPos(tricky,{insert_after:mid.reader}),Array.from(normalizeLines(tricky.slice(0,S.anchorOffset(mid.plan.placement)))).length)
const ambiguous=S.preview(trick,{scope:{mode:'all'},settings:{density:'Balanced'},edits:{added:[{id:'MAN002',passage:tp.id,quote:'"go"',type:'action'}],pins:['MAN002']}},null)
assert.equal(adds(ambiguous).length,0)
const tq2=S.apply(trick,manual,manual.changes.map(c=>c.id)).project
assert.equal(tq2.manuscript,tricky)
assert.equal(tq2.frames[0].plan.skill,null)

// Imported storyboard shapes are untrusted.
S.validate(q.storyboard)
for(const broken of [{version:2},{version:1,retired:{}},{version:1,retired:[{frame:{}}]},{version:1,undo:[{before:[]}]},
 {version:1,settings:{density:'Heavy'}},{version:1,draft:[]}])assert.throws(()=>S.validate(broken),/Invalid storyboard plan/)

// Classification keeps recognition a reaction and dialogue held.
assert.equal(S.classify('beat','The witness recognizes the signature'),'reaction')
assert.equal(S.classify('beat','She opens the letter'),'reveal')
assert.equal(S.classify('dialogue','x'),'dialogue')

// A second chapter: several speakers, a flashback, a prop transfer and an outfit change.
{
 const t=['# Hall','','Mara stepped into the hall in a grey travel cloak.','','"Who sent you?" Ivo asked.','','"Nobody," Mara said.','',
  '"Liar," Tess said from the stairs.','','Years earlier, Mara had danced here in a red festival dress.','',
  'Ivo handed Mara the brass key.','','Mara changed into a black coat.','','Mara unlocked the cellar door.'].join('\n')
 const st=await structure(t)
 const at=(quote,field,value,extra={})=>{const start=t.indexOf(quote),p=st.passages.find(x=>x.start<=start&&start<x.end)
  return {field,value,passage:p.id,chapter:p.chapter,scene:p.scene,quote,start,end:start+quote.length,provenance:'explicit',confidence:1,
   scope:'event',timeline:'main',time:null,state:false,...extra}}
 const rec=(id,kind,name,facts,extra={})=>({id,kind,name,status:'approved',locked:false,locks:[],edits:{},aliases:[],facts,source:null,
  target:null,reference:{priority:null,asset:null},...extra})
 const change={scope:'change',state:true}
 const records=[
  rec('CHAR001','character','Mara',[at('Mara stepped','presence','in the hall',{scope:'persistent',state:true}),at('Mara said','speech','denies'),
   at('Mara had danced','action','dances',{timeline:'past'}),at('Mara unlocked','action','unlocks')]),
  rec('CHAR002','character','Ivo',[at('Ivo asked','speech','asks')]),
  rec('CHAR003','character','Tess',[at('Tess said','speech','accuses')]),
  rec('LOC001','location','Hall',[at('into the hall','setting','stone hall',{scope:'persistent',state:true})]),
  rec('W001','wardrobe','Mara',[at('grey travel cloak','cloak','grey travel cloak',change),
   at('red festival dress','dress','red festival dress',{...change,timeline:'past'}),
   at('Mara changed into a black coat','coat','black coat',change)],{source:'CHAR001'}),
  rec('OBJ001','object','brass key',[at('Ivo handed Mara the brass key','owner','Mara',change)]),
  rec('BEAT001','beat','Arrival',[at('Mara stepped into the hall','arrival','Mara arrives')]),
  rec('BEAT002','beat','Question',[at('"Who sent you?"','dialogue','Question')]),
  rec('BEAT003','beat','Denial',[at('"Nobody,"','dialogue','Denial')]),
  rec('BEAT004','beat','Accusation',[at('"Liar," Tess','dialogue','Accusation')]),
  rec('BEAT005','beat','Memory',[at('Mara had danced here','action','Mara dances at the festival',{timeline:'past'})]),
  rec('BEAT006','beat','Unlock',[at('Mara unlocked the cellar door','action','Mara unlocks the cellar door')])]
 const hall={format:'vns/1',title:'Hall',manuscript:t,structure:st,assets:[],frames:[],queue:[],rev:1,
  production:{version:1,revision:1,fingerprint:'fp2',next:{},records,issues:[],runs:[],changed:[],history:[]}}
 const run=density=>S.preview(hall,{scope:{mode:'all'},settings:{density,target:3}},rules)
 for(const d of S.DENSITIES){
  const a=run(d),b=run(d)
  assert.equal(JSON.stringify(a),JSON.stringify(b),d+' is deterministic')
  for(const c of adds(a))assert.ok(c.plan.rationale.startsWith(d),d+' explains '+c.group.id)
  // Placement follows manuscript order even for the flashback.
  const offsets=adds(a).map(c=>S.anchorOffset(c.plan.placement))
  assert.deepEqual(offsets,[...offsets].sort((x,y)=>x-y))
  // Dialogue between several speakers holds one composition.
  assert.ok(!adds(a).some(c=>c.group.type==='dialogue'))
  assert.equal(S.preview(hall,{scope:{mode:'all'},settings:{density:d,target:3}},rules).source.sha256,st.sha256)
 }
 const bal=run('Balanced'),by=id=>adds(bal).find(c=>c.group.id===id).plan
 assert.deepEqual(adds(bal).map(c=>[c.group.id,c.group.type]),
  [['C-BEAT001','arrival'],['C-BEAT005','action'],['C-OBJ001-0','transfer'],['C-W001-2','outfit'],['C-BEAT006','action']])
 assert.equal(by('C-BEAT001').rationale,'Balanced · Arrival · beat')
 // Wardrobe follows the frame's own timeline. The later coat never leaks into earlier shots.
 const coat=id=>by(id).brief.cast.find(c=>c.id==='CHAR001').wardrobe
 assert.deepEqual(['C-BEAT001','C-BEAT005','C-OBJ001-0','C-W001-2','C-BEAT006'].map(coat),
  ['Mara · grey travel cloak','Mara · red festival dress','Mara · grey travel cloak','Mara · black coat','Mara · black coat'])
 // The transfer shows the new owner and both people in the exchange.
 assert.deepEqual(by('C-OBJ001-0').brief.props,[{id:'OBJ001',name:'brass key',owner:'Mara'}])
 assert.deepEqual(by('C-OBJ001-0').brief.cast.map(c=>c.name),['Mara','Ivo'])
 assert.equal(run('Sparse').omitted.filter(o=>o.type==='dialogue').length,3)
 assert.match(run('Custom').omitted.find(o=>o.id==='C-OBJ001-0').reason,/Outside the target of 3/)
 assert.equal(adds(run('Custom')).length,3)

 // Review fixes.
 const all={scope:{mode:'all'}},bal2=(extra={})=>S.preview(hall,{...all,settings:{density:'Balanced'},...extra},rules)
 // Combine refuses proposals from different timelines.
 const mixed=bal2({edits:{combine:[['C-BEAT001','C-BEAT005']]}})
 assert.deepEqual(mixed.refused,[['C-BEAT001','C-BEAT005','They show different timelines.']])
 // A frame added by hand goes right after its quote, even mid-sentence.
 const manualPlan=bal2({edits:{added:[{id:'MAN001',passage:st.passages.find(x=>t.slice(x.start,x.end).includes('brass key')).id,quote:'Ivo handed Mara',type:'action',value:'Hand-off'}],pins:['MAN001']}})
 const man=adds(manualPlan).find(c=>c.candidate==='MAN001').plan.placement
 assert.equal(S.anchorOffset(man),t.indexOf('Ivo handed Mara')+'Ivo handed Mara'.length)
 // Committed manual edits win over extracted facts.
 const corrected=structuredClone(hall)
 corrected.production.records.find(r=>r.id==='OBJ001').edits={owner:'Ivo'}
 assert.equal(adds(S.preview(corrected,{...all,settings:{density:'Balanced'}},rules)).find(c=>c.group.id==='C-OBJ001-0').plan.brief.props[0].owner,'Ivo')
 // Facial state from a flashback never reaches a present-day shot.
 const faces=structuredClone(hall),mara=faces.production.records.find(r=>r.id==='CHAR001')
 mara.facts.push(at('Mara had danced here','expression','laughing',{timeline:'past'}))
 const fb=adds(S.preview(faces,{...all,settings:{density:'Balanced'}},rules))
 assert.equal(fb.find(c=>c.group.id==='C-BEAT005').plan.brief.cast[0].expression,'laughing')
 assert.equal(fb.find(c=>c.group.id==='C-OBJ001-0').plan.brief.cast[0].expression,'')

 // Apply, then exercise protection, briefs, pins, inputs and undo.
 const assets=[{id:'A-MARA',label:'Mara',sha256:'e'.repeat(64)}]
 const linked=structuredClone(hall);linked.assets=assets
 const plan1=S.preview(linked,{...all,settings:{density:'Balanced'}},rules)
 const done=S.apply(linked,plan1,plan1.changes.map(c=>c.id)).project
 done.rev++
 // The audit record keeps its own copy of the edits.
 plan1.edits.pins?.push('X')
 assert.ok(!done.storyboard.revisions[0].edits.pins?.includes('X'))
 // Removing every planned input is a reference edit.
 const bare=structuredClone(done),f1=bare.frames[0]
 assert.ok(!S.protection(f1).includes('references'))
 f1.plan.dependencies.bindings=[{asset:'A-MARA',slot:1,role:'Identity'}];f1.inputs=[]
 assert.ok(S.protection(f1).includes('references'))
 // Linking a master refreshes inputs that still match the old plan. Undo puts them back.
 const link=structuredClone(done)
 link.production.records.find(r=>r.id==='CHAR001').reference={priority:'essential',asset:'A-MARA'}
 const plan2=S.preview(link,{...all,settings:{density:'Balanced'}},rules)
 const upd=plan2.changes.find(c=>c.frame==='F001')
 assert.equal(upd.kind,'update')
 const linkedDone=S.apply(link,plan2,[upd.id]).project
 assert.deepEqual(linkedDone.frames.find(f=>f.id==='F001').inputs.map(i=>i.asset),['A-MARA'])
 linkedDone.rev++
 assert.deepEqual(S.undo(linkedDone).frames.find(f=>f.id==='F001').inputs,done.frames.find(f=>f.id==='F001').inputs)
 // A brief edit on protected work is saved without moving it.
 const held=structuredClone(done)
 held.frames[0].prompt='Kept prompt'
 const briefPlan=S.preview(held,{...all,settings:{density:'Balanced'},edits:{briefs:{'C-BEAT001':{instant:'Mara pauses at the door'}}}},rules)
 const bc=briefPlan.changes.find(c=>c.frame==='F001')
 assert.deepEqual([bc.kind,bc.briefOnly],['update',true])
 const briefed=S.apply(held,briefPlan,[bc.id]).project.frames[0]
 assert.deepEqual([briefed.plan.brief.instant,briefed.prompt,briefed.insert_after,briefed.plan.placement],
  ['Mara pauses at the door','Kept prompt',held.frames[0].insert_after,held.frames[0].plan.placement])
 // An applied pin can be removed.
 const pinnedDone=structuredClone(done);pinnedDone.frames[0].pinned=true
 const unpinPlan=S.preview(pinnedDone,{...all,settings:{density:'Balanced'},edits:{unpins:['C-BEAT001']}},rules)
 const uc=unpinPlan.changes.find(c=>c.frame==='F001')
 assert.deepEqual([uc.kind,uc.pinned],['unpin',false])
 assert.equal(S.apply(pinnedDone,unpinPlan,[uc.id]).project.frames[0].pinned,undefined)
 // Undo retires a plan frame whose only later edit is a reference, and keeps a frame restored later.
 const later2=structuredClone(done)
 later2.frames[1].inputs=[{asset:'A-MARA',slot:1,role:'Identity'}]
 later2.frames.push({id:'F900',title:'Restored',source_lines:[17,17],insert_after:[17,null],inputs:[],takes:[],master:null,prompt:'',notes:''})
 assert.ok(S.undoPreview(later2).conflicts.some(c=>c.frame==='F900'))
 const undone2=S.undo(later2)
 assert.deepEqual(undone2.frames.map(f=>f.id),['F900'])
 assert.deepEqual(undone2.storyboard.retired.map(r=>r.frame.id),[later2.frames[1].id])
 // Unmatched protected frames fill their chapter's allocation.
 const kept=structuredClone(hall)
 kept.frames=[{id:'F001',title:'Held',source_lines:[3,3],insert_after:[3,null],status:'held',inputs:[],takes:[],master:null,prompt:'',notes:'',
  plan:{candidate:'C-GONE',beats:[]}}]
 const alloc=S.preview(kept,{...all,settings:{density:'Custom',target:5,perChapter:{[st.chapters[0].id]:1}}},rules)
 assert.equal(adds(alloc).length,0)
}
console.log('PASS storyboard planner: densities, placements, IDs, apply, undo, rules fallback')

// After Apply clears the draft, a manual frame has no production beat to match.
{
 const reopen=edits=>S.preview(tq2,{scope:{mode:'all'},edits},null)
 const saved=tq2.frames[0]
 assert.equal(reopen({}).changes[0].candidate,'MAN001')
 const edit=reopen({briefs:{MAN001:{instant:'Revised instant'}},unpins:['MAN001']})
 const row=edit.changes[0]
 assert.equal(row.briefOnly,true)
 const result=S.apply(tq2,edit,[row.id]).project.frames[0]
 assert.equal(result.plan.brief.instant,'Revised instant')
 assert.equal(result.pinned,undefined)
 assert.deepEqual(result.insert_after,saved.insert_after)
 assert.deepEqual(result.inputs,saved.inputs)
 const remove=reopen({unpins:['MAN001']})
 assert.equal(remove.changes[0].kind,'unpin')
 assert.equal(S.apply(tq2,remove,[remove.changes[0].id]).project.frames.length,1)
}

const reservedProject=base()
reservedProject.storyboard={aliases:{F002:{frame:'F001'}}}
const reservedPlan=S.preview(reservedProject,{...one,settings:{density:'Balanced'}},rules)
assert.ok(!adds(reservedPlan).some(c=>c.frame==='F002'))
for(const c of adds(reservedPlan))assert.equal(c.plan.timeline,c.group.timeline||'main')
