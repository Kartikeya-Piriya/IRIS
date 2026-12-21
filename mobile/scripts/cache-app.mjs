import { readdirSync,readFileSync,writeFileSync } from 'node:fs';
import { join,relative } from 'node:path';
import { createHash } from 'node:crypto';
const dir='dist';
function walk(p){return readdirSync(p,{withFileTypes:true}).flatMap(e=>e.isDirectory()?walk(join(p,e.name)):[join(p,e.name)])}
const files=walk(dir).filter(p=>!p.endsWith('sw.js'));
const hash=createHash('sha256');for(const f of files.sort()) hash.update(readFileSync(f));
const paths=['./',...files.map(f=>'./'+relative(dir,f).replaceAll('\\','/'))];
writeFileSync(join(dir,'sw.js'),`
const NAME='iris-mobile-shell-${hash.digest('hex').slice(0,12)}';
const FILES=${JSON.stringify(paths)};
self.addEventListener('install',event=>event.waitUntil(caches.open(NAME).then(cache=>cache.addAll(FILES)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil((async()=>{for(const name of await caches.keys())if(name.startsWith('iris-mobile-shell-')&&name!==NAME)await caches.delete(name);await self.clients.claim()})()));
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);
 if(event.request.method!=='GET'||url.origin!==location.origin||!url.pathname.startsWith(new URL(self.registration.scope).pathname)) return;
 event.respondWith((async()=>{const cache=await caches.open(NAME);const hit=await cache.match(event.request,{ignoreSearch:true});if(hit)return hit;try{return await fetch(event.request)}catch(error){if(event.request.mode==='navigate')return await cache.match('./');throw error}})());
});
`);
console.log('Cached mobile app shell:',paths.length,'files');
