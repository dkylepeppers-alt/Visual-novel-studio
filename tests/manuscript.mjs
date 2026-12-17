import {stateAt} from '../web/analysis.js'
import assert from 'node:assert/strict'
import {submit} from '../web/generation.js'
import {createHash} from 'node:crypto'
import {readSources,combine,structure,revise} from '../web/manuscript.js'

const first='\uFEFF# Harbor\r\nBlue 🌊\r\n潮\r\n\r\n***\r\nWait.'
const sources=await readSources([new File([first],'one.md'),new File(['Again.'],'two.txt')])
const text=combine(sources)
const initial=await structure(text,{sources})
assert.equal(initial.sources[0].sha256,createHash('sha256').update(first).digest('hex'))
assert.equal(text.slice(initial.sources[1].start),'Again.')
assert.equal(initial.chapters.length,2)
assert.equal(initial.scenes.length,3)
const blue=initial.passages[1]
assert.equal(text.slice(blue.start,blue.end),'Blue 🌊\r\n潮')
assert.deepEqual([blue.first,blue.last],[2,3])
const updated='Intro\n\n'+text
const shifted=await revise(text,initial,updated)
assert.equal(shifted.passages[2].id,blue.id)
assert.equal(shifted.passages.at(-1).chapter,initial.passages.at(-1).chapter)
assert.deepEqual(await structure(updated,JSON.parse(JSON.stringify(shifted))),shifted)
const corrected=await structure(text,initial,{P000003:'paragraph'})
assert.equal(corrected.scenes.length,2)
assert.deepEqual(corrected.passages.map(p=>p.id),initial.passages.map(p=>p.id))
assert.deepEqual(await structure(text,corrected,{P000003:'auto'}),initial)
assert.deepEqual((await structure('Other text',corrected)).overrides,{})
assert.deepEqual((await revise(text,corrected,updated)).overrides,corrected.overrides)
const repeated='Wait.\n\nWait.'
const old=await structure(repeated)
const changed=await revise(repeated,old,'Wait.')
assert.equal(changed.passages[0].needsReview,true)
assert.equal(changed.passages[0].id,'P000003')
const legacy=await structure('Chapter 1\r\n\r\nChapter 2\nEnd.')
assert.equal(legacy.chapters.length,2)
assert.equal(legacy.passages[2].first,4)
await assert.rejects(readSources([new File([new Uint8Array([255])],'bad.txt')]),/UTF-8/)
await assert.rejects(structure(text,{sources:[{...sources[0],sha256:'bad'}]}),/checksum/)
assert.deepEqual(await structure(text,{...initial,passages:[{start:-1}]}),initial)
// Inspect the actual serialized prompt body without contacting a provider.
globalThis.document={querySelector:()=>({value:''})}
for(const newline of ['\r','\r\n','\n']){
 const manuscript=['First.','','Second.'].join(newline)
 const project={key:'test',manuscript}
 const sent=[]
 const capture=async(path,method,body)=>{
  sent.push(JSON.parse(JSON.parse(await body.text()).text).passage)
  return {json:async()=>({id:'fixture'})}
 }
 for(const line of [1,3]){
  await submit(capture,project,{id:'F'+line,inputs:[],source_lines:[line,line]},'prompts',{})
 }
 assert.deepEqual(sent,['First.','Second.'])
 assert.equal(project.manuscript,manuscript)
}
delete globalThis.document
console.log('PASS manuscript ingestion, evidence offsets, revisions, boundaries and restore')

const timeline=['coat','shoes','coat','coat','coat'].map((field,i)=>({
 entity:'OUTFIT001',field,start:i*2,timeline:i===3?'dream':'main',
 scope:['persistent','persistent','change','change','temporary'][i],value:i
}))
assert.deepEqual(stateAt({timeline},4,'main').map(x=>x.value),[0,1])
assert.deepEqual(stateAt({timeline},10,'main').map(x=>x.value),[2,1])
assert.deepEqual(stateAt({timeline},10,'dream').map(x=>x.value),[3])
