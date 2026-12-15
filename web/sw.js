const cache='vns-'+self.registration.scope+'-2'
const assets=['./','index.html','icon.svg','studio.css','studio.js','manifest.webmanifest','example.json','blank.json']
self.oninstall=e=>e.waitUntil(caches.open(cache).then(c=>c.addAll(assets)))
self.onactivate=e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('vns-'+self.registration.scope+'-')&&k!==cache).map(k=>caches.delete(k)))))
self.onfetch=e=>{
 if(assets.some(a=>new URL(a,self.registration.scope).href===e.request.url))
 e.respondWith(caches.open(cache).then(c=>c.match(e.request).then(r=>r||fetch(e.request))))
}
