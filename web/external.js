// Project files are untrusted data. Only the listed text fields and new take bytes cross into a project.
import * as scenes from './scenes.js'
import * as references from './references.js'

export function counts(q,images){
 const items=[...q.frames,...q.assets]
 const total=field=>items.reduce((n,item)=>n+(item[field]?.length||0),0)
 return [q.frames.length,total('takes'),q.assets.length,total('decisions'),new Set(images(q).map(x=>x.sha256||x.src).filter(Boolean)).size]
}
export function summary(q,images){
 const [frames,takes,assets,decisions,media]=counts(q,images)
 return [frames+' frames',takes+' takes',assets+' references',decisions+' decisions',media+' images'].join(' · ')
}

export function reviewCard(item,btn,esc){
 const {ticket,kind,studio,file,path,reason}=item
 const text=kind&&kind!=='take'
 const value=x=>esc(typeof x==='string'?x:JSON.stringify(x,null,2)??'Missing')
 const diff=text?Object.keys(file).map((key,i)=>`<div><b>${esc(key)}</b>
  <div class=changes><div>Studio<pre>${value(studio[key])}</pre></div><div>File<pre>${value(file[key])}</pre></div></div>
  <label hidden>Edited ${esc(key)}<textarea data-edit="${i}">${esc(file[key])}</textarea></label></div>`).join(''):
  `<div class=changes><div>Studio<pre>${value(studio)}</pre></div><div>File<pre>${value(file)}</pre></div></div>`
 return `<article class=external><h3>${esc(path)}</h3><small>${esc(item.change)} · ${esc(reason||kind)}</small>
 ${diff}${kind==='take'?btn('previewTake','Preview take',ticket):''}${ticket?`<select aria-label="Resolution"><option value="">Choose resolution</option>
 <option value="keep">Keep Studio</option>${kind?'<option value="use">Use file</option>':''}
 ${text?'<option value="edit">Edit merged</option>':''}</select>${btn('applyExternal','Apply',ticket)}`:''}</article>`
}

export function apply(q,item,values,image){
 const now=new Date().toISOString()
 const target=(item.kind==='reference'?q.assets:q.frames).find(x=>x.id===item.target)
 if(!target)throw Error('Target changed. Review again.')
 if(item.kind==='take'){
  if(!scenes.addTake(target,image,{upload:true},now))throw Error('This take already exists.')
  return
 }
 for(const [key,text] of Object.entries(values)){
  if(typeof text!=='string'||new TextEncoder().encode(text).length>262144)throw Error('Expected text within 256 KiB.')
  if(key==='notes')target.notes=text
  else if(key==='prompt'){
   if(item.kind==='reference')references.applyText(target,text)
   else scenes.setPrompt(target,text,null,now)
  }else if(item.kind==='scene'&&/^brief\.(instant|focal|positions|framing|lighting|camera)$/.test(key)){
   const brief=scenes.briefOf(target)||(target.brief=scenes.blankBrief())
   const name=key.slice(6)
   brief[name]=text
   brief.manual={fields:[...new Set([...(brief.manual?.fields||[]),name])],provenance:'manual',date:now}
   scenes.changed(target)
  }else throw Error('Read-only field.')
 }
}
