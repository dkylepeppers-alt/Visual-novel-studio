// Synthetic Phase 4 fixture shared by tests/storyboard.mjs and tests/storyboard.py. Run directly to print a vns/1 project.
import {structure} from '../web/manuscript.js'
// The acceptance chapter: arrival, four exchanges across a table, an envelope opening and a witness recognizing the signature.
export const text=['# Chapter One','','Wren arrived at the inn, where Hale waited.','','"You came," Hale said across the table.','',
 '"I had to," Wren replied.','','"Then sit," Hale said.','','"I will," Wren said.','','Hale opened the sealed envelope.','',
 'Hale watched as Wren recognized the signature at once.','','# Chapter Two','','Wren left the inn before dawn.'].join('\n')
export const s=await structure(text)
const at=(quote,field,value,extra={})=>{
 const start=text.indexOf(quote),p=s.passages.find(x=>x.start<=start&&start<x.end)
 return {field,value,passage:p.id,chapter:p.chapter,scene:p.scene,quote,start,end:start+quote.length,provenance:'explicit',
  confidence:1,scope:'event',timeline:'main',time:null,state:false,...extra}
}
const rec=(id,kind,name,facts,extra={})=>({id,kind,name,status:'approved',locked:false,locks:[],edits:{},aliases:[],facts,source:null,target:null,
 reference:{priority:null,asset:null},...extra})
const persistent={scope:'persistent',state:true}
const records=[
 rec('CHAR001','character','Wren',[at('Wren arrived','presence','at the inn',persistent),at('Wren replied','speech','replies'),
  at('Wren recognized','expression','eyes widening, lips parted'),at('Wren recognized the signature','gaze','fixed on the signature'),
  at('Wren said','speech','agrees')],{reference:{priority:'essential',asset:'A-WREN'}}),
 rec('CHAR002','character','Hale',[at('Hale waited','presence','at the inn',persistent),at('Hale said across','speech','greets'),
  at('Hale opened','action','opens envelope')],{reference:{priority:'essential',asset:null}}),
 rec('LOC001','location','Inn',[at('the inn, where','setting','candlelit inn',persistent),at('across the table','layout','long table',persistent),
  at('Hale watched','light','candlelight',persistent)],{reference:{priority:'high',asset:'A-INN'}}),
 rec('OUTFIT001','wardrobe','Wren',[at('Wren arrived at','coat','rain-dark coat',{scope:'change',state:true})],{source:'CHAR001',reference:{priority:'high',asset:'A-WREN-COAT'}}),
 rec('BEAT001','beat','Arrival',[at('Wren arrived at the inn','arrival','Wren arrives at the inn')]),
 rec('BEAT002','beat','Exchange',[at('"You came," Hale said','dialogue','Greeting across the table')]),
 rec('BEAT003','beat','Exchange',[at('"I had to,"','dialogue','Reply')]),
 rec('BEAT004','beat','Exchange',[at('"Then sit,"','dialogue','Invitation')]),
 rec('BEAT005','beat','Exchange',[at('"I will,"','dialogue','Agreement')]),
 rec('BEAT006','beat','Envelope',[at('Hale opened the sealed envelope','reveal','Hale opens the sealed envelope')]),
 rec('BEAT007','beat','Recognition',[at('Wren recognized the signature','reaction','Wren recognizes the signature')]),
 rec('BEAT008','beat','Departure',[at('Wren left the inn','action','Wren leaves before dawn')])]
export const ws={version:1,revision:4,fingerprint:'fp',next:{},records,issues:[],runs:[],changed:[],history:[]}
const assets=[{id:'A-WREN',label:'Wren face',sha256:'a'.repeat(64)},{id:'A-WREN-COAT',label:'Wren coat',sha256:'a'.repeat(64)},
 {id:'A-INN',label:'Inn',sha256:'c'.repeat(64)}]
export const base=()=>({format:'vns/1',title:'Fixture',manuscript:text,structure:s,production:structuredClone(ws),assets:structuredClone(assets),
 frames:[],queue:[],provider:'SpicyAPI',key:'k',rev:3})

if(import.meta.url===`file://${process.argv[1]}`){
 const {key,rev,structure:_,...project}=base()
 // Restore refuses images it cannot find, so the printed copy embeds real ones. Assets that share a
 // placeholder digest above share image bytes here, which keeps reference deduplication under test.
 const svg=fill=>'data:image/svg+xml;base64,'+Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 3"><path d="M0 0h4v3H0z" fill="${fill}"/></svg>`).toString('base64')
 const art={},colours=['#345','#a63','#365']
 for(const a of project.assets){art[a.sha256]??=svg(colours[Object.keys(art).length]);a.src=art[a.sha256];delete a.sha256}
 process.stdout.write(JSON.stringify(project))
}
