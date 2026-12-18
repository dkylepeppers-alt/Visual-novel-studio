// Reuse the browser's versioning and integrity rules. This process never loads Pi.
import {applyText} from '../web/references.js'
import {setPrompt, changed, briefOf, blankBrief} from '../web/scenes.js'
import {images,manifest} from '../web/integrity.js'
import {readFileSync} from 'node:fs'
import {structural,choices,preview,apply} from './storyboard.mjs'
let {project, edits, run, ids, refs, op, density} = JSON.parse(readFileSync(0, 'utf8'))
const now = new Date().toISOString()
if(op==='choices'||op==='preview'){
  const result=op==='choices'?choices(project,ids,density):preview(project,edits,ids,refs,now)
  process.stdout.write(JSON.stringify(result))
}else{
  project=apply(project,edits,ids,refs,now)
  for (const {id,field,after} of edits) {
    if(structural(field))continue
    if(field==='referencePrompt'){
      applyText(project.assets.find(a=>a.id===id),after,run)
      continue
    }
    const frame = project.frames.find(f=>f.id===id)
    if (field==='prompt') setPrompt(frame, after, {provenance:'rewrite',job:run}, now)
    else if (field==='notes') frame.notes=after
    else {
      const brief = briefOf(frame) || (frame.brief=blankBrief())
      brief[field]=after
      brief.manual={fields:[...new Set([...(brief.manual?.fields||[]),field])],provenance:'manual',date:now}
      changed(frame)
    }
  }
  const normalized=structuredClone(project)
  for(const image of images(normalized))if(image.src?.startsWith('data:image/'))delete image.src
  project.verification=await manifest(normalized)
  process.stdout.write(JSON.stringify(project))
}
