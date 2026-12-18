// Presentation preferences belong to this browser, never to the story export.
const paths={
 Library:'M4 4v16M9 4v16M14 5l5-1 3 15-5 1z',
 Story:'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6M9 16h5',
 Assets:'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M16 8h.1',
 Scenes:'M3 5h18v14H3zM9 5v14M15 5v14M3 9h6M15 15h6',
 Reader:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14'
}
const destinations={Library:'Library',Story:'Story',Assets:'Assets',Scenes:'Storyboard',Reader:'Reader'}
export function navigation(view){
 const active=view==='Scenes'||view==='Plan'?'Storyboard':view
 return Object.entries(destinations).map(([label,id])=>
  `<button data-act="go" data-id="${id}" ${id===active?'aria-current="page"':''}>
  <svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[label]}"/></svg>${label}</button>`).join('')
}
export function tools(view,button){
 return ['Queue','History','Diagnostics','Assistant','Settings'].map(v=>button('go',v,v,v===view?'primary':'')).join('')+
  button('export','Export project')+button('readingCopy','Export reading copy')
}

const dialog=document.querySelector('#preview')
const more=document.querySelector('#more')
const menu=document.querySelector('#tools')
const themes={system:'Auto',light:'Light',dark:'Dark'}
const theme=()=>localStorage.getItem('studio.theme')||'system'
document.documentElement.dataset.theme=theme()
// Settings → Appearance. Browser-local, never part of a project.
export function themeChoice(){
 return `<label>Color theme<select id=theme>${Object.entries(themes).map(([v,t])=>`<option value="${v}" ${v===theme()?'selected':''}>${t}</option>`).join('')}</select></label>`
}
document.addEventListener('change',e=>{
 if(e.target.id!=='theme')return
 document.documentElement.dataset.theme=e.target.value
 localStorage.setItem('studio.theme',e.target.value)
})
export function closeTools(){
 more.setAttribute('aria-expanded','false')
 menu.hidden=true
}
document.addEventListener('click',e=>{
 if(more.contains(e.target)&&menu.hidden){
  more.setAttribute('aria-expanded','true')
  menu.hidden=false
 }else closeTools()
})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!menu.hidden){closeTools();more.focus()}
})
document.addEventListener('focusin',e=>{
 if(!menu.hidden&&!menu.contains(e.target)&&e.target!==more)closeTools()
})

function displayOnly(image){
 if(!image)return
 for(const attribute of ['role','tabindex','aria-label'])image.removeAttribute(attribute)
 image.loading='eager'
}
export function previewImage(image){
 const copy=image.cloneNode()
 displayOnly(copy)
 dialog.querySelector('.panes').replaceChildren(copy)
 dialog.showModal()
}
dialog.querySelector('button').onclick=()=>dialog.close()
dialog.onclose=()=>dialog.querySelector('.panes').replaceChildren()

export function compare(frame,photo){
 const panes=dialog.querySelector('.panes')
 panes.replaceChildren()
 const selected=Math.max(0,frame.takes.findIndex(t=>t.version===frame.selected))
 for(const [side,index] of [['A',selected],['B',selected===0?1:0]]){
  const panel=document.createElement('div'),select=document.createElement('select')
  select.setAttribute('aria-label','Take '+side)
  frame.takes.forEach((t,i)=>select.add(new Option(t.version+(frame.selected===t.version?' · Master':''),i)))
  select.selectedIndex=index
  const content=document.createElement('div')
  select.onchange=()=>{
   const take=frame.takes[select.selectedIndex]
   content.innerHTML=photo(take.image,take.version)
   displayOnly(content.querySelector('img'))
  }
  select.onchange()
  panel.append(select,content)
  panes.append(panel)
 }
 dialog.showModal()
}

// Leave horizontal thumbnail strips, form gestures and pinch zoom alone.
export function onSceneSwipe(move){
 let start
 const main=document.querySelector('main')
 main.addEventListener('touchstart',e=>{
  start=e.touches.length===1&&!e.target.closest('button,select,input,textarea,label,a,.strip')?e.touches[0]:null
 },{passive:true})
 main.addEventListener('touchcancel',()=>{start=null})
 main.addEventListener('touchend',e=>{
  if(!start)return
  const dx=e.changedTouches[0].clientX-start.clientX
  const dy=e.changedTouches[0].clientY-start.clientY
  start=null
  if(Math.abs(dx)>68&&Math.abs(dx)>2*Math.abs(dy))move(dx<0?1:-1)
 },{passive:true})
}
