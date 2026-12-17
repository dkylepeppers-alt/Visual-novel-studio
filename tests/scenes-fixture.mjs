// Synthetic Phase 6 fixture shared by tests/scenes.mjs and tests/scenes.py. Run directly with a JSON file that maps
// asset IDs to image records ({sha256, bytes, type, src}) to print a vns/1 project.
import {readFileSync} from 'node:fs'
import {structure} from '../web/manuscript.js'

export const text=['# Chapter One','','Ada opened the door. Bea waited by the lamp.','','Bea handed over the key. Ada took it.','',
 'Ada turned the key. The lock clicked.','','Bea laughed. Ada bowed.','','# Chapter Two','','Ada left at dawn.'].join('\n')

const person=(id,name,position,extra={})=>({id,name,position,readable:true,wardrobe:'',wardrobeRecord:null,expression:'',gaze:'',posture:'',...extra})
const need=(record,name,role,id,purpose)=>({record,name,role,need:id,purpose,framing:''})
const plan=(scene,chapter,instant,cast,required,template='multi_character')=>({scene,chapter,template,candidate:null,beats:[],
 brief:{instant,focal:'',framing:'Medium two-shot',camera:'Eye level',positions:cast.map(c=>c.name+' '+c.position).join(', '),cast,
  location:{id:'LOC001',name:'Hall'},lighting:'lamplight',props:[],flags:[],assumptions:[]},
 dependencies:{required,bindings:[],missing:[],planned:[],conflicts:[],limits:[],masters:[],ready:false}})
const frame=(id,lines,title,p)=>({id,title,source_lines:lines,inputs:[],master:null,takes:[],prompt:'',notes:'',plan:p})

// image(name) returns an image record. Approved masters carry a decision for their exact take and digest.
export async function build(image){
 const asset=(id,label,needId,role,approved=true)=>{
  const img=image(id)
  return {id,label,need:needId,role,...img,decisions:approved?[{action:'approve',date:'2026-01-01T00:00:00.000Z',asset:id,version:'v1',digest:img.sha256}]:[]}
 }
 const ada=need('CHAR001','Ada','Identity','REQ-CHAR001-FACE','Facial master'),bea=need('CHAR002','Bea','Identity','REQ-CHAR002-FACE','Facial master')
 const hall=need('LOC001','Hall','Location','REQ-LOC001','Location plate'),key=need('OBJ001','Key','Prop','REQ-OBJ001','Recurring object')
 return {format:'vns/1',title:'Phase 6 fixture',manuscript:text,provider:'SpicyAPI',queue:[],
  structure:await structure(text),
  assets:[asset('A-ADA','Ada','REQ-CHAR001-FACE','Identity'),asset('A-BEA','Bea','REQ-CHAR002-FACE','Identity'),
   asset('A-HALL','Hall','REQ-LOC001','Location',false),{id:'A-KEY',label:'Key',need:'REQ-OBJ001',role:'Prop',decisions:[]}],
  frames:[
   frame('F001',[3,3],'The door',plan('SC001','CH001','Ada opens the door to Bea',[person('CHAR001','Ada','screen left'),person('CHAR002','Bea','screen right',{expression:'calm',gaze:'at Ada'})],[ada,bea,hall])),
   frame('F002',[5,5],'The key',plan('SC001','CH001','Bea hands Ada the key',[person('CHAR002','Bea','screen left'),person('CHAR001','Ada','screen right')],[bea,ada,key],'continuity')),
   frame('F003',[7,7],'The lock',plan('SC001','CH001','Ada turns the key',[person('CHAR001','Ada','center')],[ada])),
   frame('F004',[9,9],'The bow',plan('SC001','CH001','Ada bows to Bea',[person('CHAR001','Ada','screen left'),person('CHAR002','Bea','screen right')],[ada,bea])),
   frame('F005',[13,13],'Dawn',plan('SC002','CH002','Ada leaves at dawn',[person('CHAR001','Ada','center')],[ada]))]}
}

if(process.argv[1]?.endsWith('scenes-fixture.mjs')){
 const images=JSON.parse(readFileSync(process.argv[2],'utf8'))
 console.log(JSON.stringify(await build(name=>images[name])))
}
