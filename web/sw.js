const cache='vns-'+self.registration.scope+'-41'
const assets=['./','index.html','icon.svg','studio.css','studio.js','reader.js','external.js','assistant.js','integrity.js','manuscript.js','workspace.js','providers.js','generation.js','analysis.js','production.js','review.js','storyboard.js','planner.js','references.js','scenes.js','illustrator-rules.json','manifest.webmanifest','example.json','blank.json']
self.oninstall=e=>e.waitUntil(caches.open(cache).then(c=>c.addAll(assets.map(a=>new Request(a,{cache:'reload'})))).then(()=>self.skipWaiting()))
self.onactivate=e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('vns-'+self.registration.scope+'-')&&k!==cache).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))
self.onfetch=e=>{
 if(assets.some(a=>new URL(a,self.registration.scope).href===e.request.url))
 e.respondWith(caches.open(cache).then(c=>c.match(e.request).then(r=>r||fetch(e.request))))
}
