// 온라인이면 항상 새 파일, 오프라인이면 마지막으로 받은 파일
const C='pan-app-v2';
const CORE=['./','index.html','data.json','manifest.webmanifest','icons/icon-192.png'];
self.addEventListener('install',e=>e.waitUntil(caches.open(C).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
  if(e.request.method!=='GET'||new URL(e.request.url).origin!==location.origin)return;
  e.respondWith(fetch(e.request,{cache:'no-cache'}).then(r=>{
    if(r.ok){const k=r.clone();e.waitUntil(caches.open(C).then(c=>c.put(e.request,k)))}
    return r;
  }).catch(async()=>(await caches.match(e.request,{ignoreSearch:true}))||(e.request.mode==='navigate'?caches.match('index.html'):Response.error())));
});
