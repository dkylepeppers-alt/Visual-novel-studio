// Compact JSON with recursively sorted keys. Preserve ordered arrays and exact strings.
function canonical(value){
 if(Array.isArray(value))return '['+value.map(x=>canonical(x)??'null').join(',')+']'
 if(!value||typeof value!=='object')return JSON.stringify(value)
 return '{'+Object.keys(value).sort().filter(k=>value[k]!==undefined)
  .map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}'
}
async function hash(value){
 const bytes=new TextEncoder().encode(canonical(value))
 const digest=await crypto.subtle.digest('SHA-256',bytes)
 return Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('')
}

// Keep unknown portable fields in metadata. Device identities are used only by local disk snapshots.
export function portable(project,disk=false){
 const copy=structuredClone(project)
 delete copy.verification
 if(!disk){delete copy.key;delete copy.rev}
 for(const key of ['credentials','token','launchToken','providerSettings','serverPath','serverPaths','apiKey','keys','receipts','serverReceipts'])delete copy[key]
 return copy
}

// Call after media extraction. Image positions retain their digest, type and length.
export async function manifest(project){
 const {manuscript,structure,assets,frames,queue,production,storyboard,...metadata}=portable(project)
 const sections={metadata,manuscript,structure,queue,production,storyboard,
  frames:frames.map(f=>f.id),assets:assets.map(a=>a.id)}
 for(const [name,value] of Object.entries(metadata))sections['metadata · '+name]=value
 for(const [kind,items] of [['frame',frames],['asset',assets]]){
  for(const item of items)sections[kind+' '+item.id]=item
 }
 const entries=await Promise.all(Object.entries(sections).filter(([,v])=>v!==undefined)
  .map(async ([name,value])=>[name,await hash(value)]))
 return {version:1,algorithm:'SHA-256',sections:Object.fromEntries(entries)}
}

export function compare(expected,actual){
 if(expected?.version!==1||expected.algorithm!=='SHA-256'||!expected.sections||typeof expected.sections!=='object')return ['verification map']
 const keys=new Set([...Object.keys(expected.sections),...Object.keys(actual.sections)])
 return [...keys].filter(k=>expected.sections[k]!==actual.sections[k])
}

export function report(source,parsed,restored){
 const changed=compare(parsed,restored)
 const mismatch=source===undefined?null:[...new Set([...compare(source,parsed),...compare(source,restored)])]
 return {
  ok:!changed.length&&!mismatch?.length,
  source:mismatch===null?'Source comparison unavailable':mismatch.length?'Source mismatch · '+mismatch.join(', '):'Source matches',
  integrity:changed.length?'Restore changed · '+changed.join(', '):'Import integrity passed'
 }
}
