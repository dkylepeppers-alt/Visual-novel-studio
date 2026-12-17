// Source coordinates are UTF-16 slice offsets into the unmodified manuscript.
// Frame placement is deliberately independent of this narrative index.
export const combine=files=>files.map(f=>f.text).join('\n\n')
export const normalizeLines=text=>text.replace(/\r\n?/g,'\n')
async function digest(text){
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))
 return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('')
}

export async function readSources(files){
 const result=[]
 for(const file of files){
  if(!/\.(md|markdown|txt)$/i.test(file.name))throw Error('Choose a Markdown or text file. Use Restore project for JSON.')
  let text
  const bytes=await file.arrayBuffer()
  try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)}
  catch{throw Error('Save '+file.name+' as UTF-8 and try again.')}
  if(!text.trim())throw Error('The manuscript is empty.')
  result.push({name:file.name,text})
 }
 return result
}

const chapter=/^(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?:\s*[:.\-–—].*)?$|^(?:prologue|epilogue)$/i
function blocks(text,starts){
 const rows=[]
 let group,line=0,offset=0,fileStart=false
 for(const match of text.matchAll(/([^\r\n]*)(?:\r\n?|\n|$)/g)){
  const raw=match[1],value=raw.trim()
  line++
  if(starts.has(offset))fileStart=true
  const heading=value.match(/^#{1,6}[ \t]+(.+)/)
  const kind=heading||chapter.test(value)?'chapter':/^(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/.test(value)?'scene':'paragraph'
  if(!value)group=null
  else{
   if(!group||kind!=='paragraph'||fileStart){
    group={kind,start:offset,first:line,fileStart}
    if(kind==='chapter')group.title=heading?.[1]||value
    rows.push(group)
   }
   group.end=offset+raw.length
   group.last=line
   fileStart=false
   if(kind!=='paragraph')group=null
  }
  offset+=match[0].length
 }
 return rows
}

// Replay source revisions on restore instead of trusting serialized IDs or ranges.
function index(text,starts,previous,oldText,next,overrides){
 const passages=blocks(text,starts),chapters=[],scenes=[]
 const prior=new Map(),counts=new Map(),seen=new Map()
 const key=(s,p)=>normalizeLines(s.slice(p.start,p.end))
 for(const row of previous){
  const k=key(oldText,row)
  if(!prior.has(k))prior.set(k,[])
  prior.get(k).push(row)
 }
 for(const row of passages){
  const k=key(text,row)
  counts.set(k,(counts.get(k)||0)+1)
 }
 const fresh=()=>'P'+String(++next.P).padStart(6,'0')
 let ch,scene
 for(const row of passages){
  const k=key(text,row),matches=prior.get(k)
  // A changed repeat count makes occurrence matching unsafe for citations.
  const ambiguous=matches&&matches.length!==counts.get(k)
  if(ambiguous)row.needsReview=true
  const old=ambiguous?null:matches?.[seen.get(k)||0]
  seen.set(k,(seen.get(k)||0)+1)
  row.id=old?.id||fresh()
  if(old?.fileStart&&!starts.size)row.fileStart=true
  const suffix=String(Number(row.id.slice(1))).padStart(3,'0')
  const boundary=overrides[row.id]||(row.fileStart?'chapter':row.kind)
  if(!ch||boundary==='chapter'){
   ch={id:'CH'+suffix,title:row.title||'Chapter '+(chapters.length+1),first:row.id}
   chapters.push(ch)
   row.startsChapter=ch.id
   scene=null
  }
  if(!scene||boundary==='scene'){
   scene={id:'SC'+suffix,chapter:ch.id,first:row.id}
   scenes.push(scene)
   row.startsScene=scene.id
  }
  row.chapter=ch.id
  row.scene=scene.id
 }
 return {passages,chapters,scenes}
}

export async function structure(text,input={},changes={}){
 const {sources=[],history=[],overrides={}}=input
 if(!Array.isArray(sources)||!Array.isArray(history)||!overrides||typeof overrides!=='object')throw Error('Invalid manuscript data')
 const files=[],starts=new Set()
 let offset=0
 for(const file of sources){
  if(typeof file?.name!=='string'||typeof file.text!=='string')throw Error('Invalid manuscript file')
  const sha256=await digest(file.text)
  if(file.sha256!=null&&file.sha256!==sha256)throw Error('Original manuscript checksum mismatch')
  starts.add(offset)
  files.push({name:file.name,text:file.text,sha256,start:offset,end:offset+file.text.length})
  offset+=file.text.length+2
 }
 const original=combine(files),next={P:0},revisions=[]
 let previous=[],oldText='',result
 // A third-party editor may replace manuscript without updating the index.
 // Never transfer a manual decision by numeric position to unrelated text.
 const stale=input.sha256!=null&&input.sha256!==await digest(text)
 const rules={}
 for(const [id,value] of Object.entries({...(stale?{}:overrides),...changes})){
  if(/^P\d+$/.test(id)&&['chapter','scene','paragraph'].includes(value))rules[id]=value
 }
 const versions=[...history]
 if(!versions.length&&files.length&&original!==text)versions.push({text:original})
 versions.push({text})
 for(const version of versions){
  if(typeof version?.text!=='string')throw Error('Invalid manuscript revision')
  const sha256=await digest(version.text)
  if(version.sha256!=null&&version.sha256!==sha256)throw Error('Manuscript revision checksum mismatch')
  result=index(version.text,version.text===original?starts:new Set(),previous,oldText,next,rules)
  previous=result.passages
  oldText=version.text
  revisions.push({text:oldText,sha256})
 }
 const current=revisions.pop()
 return {version:1,sha256:current.sha256,sources:files,history:revisions,overrides:rules,...result}
}

export function revise(oldText,data,text){
 return structure(text,{...data,sha256:undefined,history:[...data.history,{text:oldText,sha256:data.sha256}]})
}
