// One placement path for Reader, storyboard previews and the script-free reading copy.
import {lines,fromReader} from './storyboard.js'
import {normalizeLines} from './manuscript.js'

const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const heading=/^\uFEFF? {0,3}#{1,6}[ \t]+(.+?)\s*$/

export function chapters(project){
 const starts=new Map(project.structure?.passages?.map(row=>[row.id,row.start]))
 return (project.structure?.chapters||[]).map(c=>({title:c.title,start:starts.get(c.first)}))
}

// Source offsets are UTF-16 into the unmodified manuscript. Normalize newlines for display only.
export function render(project,frames,illustration,jumps=false){
 const text=project.manuscript,map=lines(text)
 const links=new Map(jumps?chapters(project).map((chapter,i)=>[chapter.start,i]):[])
 function prose(start,end){
  let offset=start
  const content=text.slice(start,end).split(/(\r\n|\r|\n)/).map((line,i)=>{
   const at=offset
   offset+=line.length
   if(i%2)return normalizeLines(line)
   const chapter=at<end&&links.has(at)?'<span id="readerChapter'+links.get(at)+'"></span>':''
   const match=(!at||/[\r\n]/.test(text[at-1]))&&line.match(heading)
   return chapter+(match?'<strong>'+esc(match[1])+'</strong>':esc(line))
  }).join('')
  return '<span class=prose>'+content+'</span>'
 }
 let offset=0,html=''
 for(const [index,frame] of frames.entries()){
  const end=Math.max(offset,fromReader(text,frame,project.numbered,map))
  html+=prose(offset,end)+'<span class=anchor></span>'+illustration(frame,index)
  offset=end
 }
 return '<div class=reader>'+html+prose(offset,text.length)+'</div>'
}

const sizes={small:'Small',normal:'Default',large:'Large',extra:'Extra large'}
export function options(project){
 const size=localStorage.getItem('studio.reader.size')||'normal'
 return `<details class=readingOptions><summary>Options</summary>
 <label>Chapter<select id=readerJump><option value="">Go to chapter</option>
 ${chapters(project).map((c,i)=>`<option value="${i}">${esc(c.title)}</option>`).join('')}</select></label>
 <label>Font size<select id=readerSize>${Object.entries(sizes).map(([k,v])=>`<option value="${k}" ${k===size?'selected':''}>${v}</option>`).join('')}</select></label>
 <label class=alternate><input type=checkbox id=readerAlternates>Show alternate takes</label></details>`
}

export function illustration(frame,index,photo){
 if(!frame.master)return ''
 const image=photo(frame.master,frame.title)
 if(frame.takes.length<2)return image
 return `<span class=readerArt><span class=shown>${image}</span>
 <label hidden>View take<select data-take-view="${index}"><option value="">Selected master</option>
 ${frame.takes.map((t,i)=>`<option value="${i}">${esc(t.version||'Take '+(i+1))}</option>`).join('')}</select></label></span>`
}

export function connect(project,photo){
 const reader=document.querySelector('main .reader')
 const size=document.querySelector('#readerSize')
 reader.dataset.size=size.value
 size.onchange=()=>{
  reader.dataset.size=size.value
  localStorage.setItem('studio.reader.size',size.value)
 }
 const jump=document.querySelector('#readerJump')
 jump.onchange=()=>{
  document.getElementById('readerChapter'+jump.value)?.scrollIntoView()
  jump.value=''
 }
 const switches=reader.querySelectorAll('[data-take-view]')
 for(const select of switches){
  const frame=project.frames[+select.dataset.takeView]
  select.onchange=()=>{
   const image=select.value===''?frame.master:frame.takes[+select.value].image
   select.closest('.readerArt').querySelector('.shown').innerHTML=photo(image,frame.title)
  }
 }
 document.querySelector('#readerAlternates').onchange=e=>{
  for(const select of switches){
   select.parentElement.hidden=!e.target.checked
   if(!e.target.checked){select.value='';select.onchange()}
  }
 }
}

export async function readingCopy(project,load){
 const sources=new Map()
 for(const frame of project.frames){
  if(!frame.master||sources.has(frame.master.sha256))continue
  const src=await load(frame.master)
  if(!/^data:image\/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$/.test(src||''))
   throw Error('Download the selected image for '+frame.id+' before exporting a reading copy.')
  sources.set(frame.master.sha256,src)
 }
 const title=esc(project.title)
 const story=render(project,project.frames,f=>f.master?'<img alt="" src="'+sources.get(f.master.sha256)+'">':'')
 return new Blob([`<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<title>${title}</title><style>
:root{color-scheme:light dark}body{max-width:36em;margin:auto;padding:6vh 5% 14vh;font:clamp(18px,3vw,22px)/1.7 Georgia,serif;overflow-wrap:anywhere;background:#faf7ef;color:#202e2a}
h1{font-weight:400;line-height:1.15;letter-spacing:-.03em;margin:0 0 1em}
.prose{white-space:pre-wrap}strong{font-size:1.2em}img{display:block;max-width:100%;max-height:88vh;margin:1.5em auto}
@media(prefers-color-scheme:dark){body{color:#f4f0e6;background:#13201d}}
</style></head><body><h1>${title}</h1>${story}</body></html>`],{type:'text/html;charset=utf-8'})
}
