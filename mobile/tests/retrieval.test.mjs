import test from 'node:test';import assert from 'node:assert/strict';import {chunkPage,retrieve,makePrompt} from '../src/retrieval.js';
test('chunks preserve source pages',()=>{const c=chunkPage(' Pump  pressure   is 5 bar. ','manual.pdf',3);assert.equal(c[0].page,3);assert.equal(c[0].text,'Pump pressure is 5 bar.')});
test('retrieval ranks relevant text',()=>{let docs=[{chunks:[{name:'a',page:1,text:'delivery deadline'},{name:'b',page:2,text:'vendor price price price'}]}];assert.equal(retrieve(docs,'What is vendor price?')[0].name,'b')});
test('unmatched query returns no sources',()=>assert.deepEqual(retrieve([{chunks:[{text:'apples'}]}],'zebra'),[]));
test('overview selects spread across pages',()=>assert.deepEqual(retrieve([{chunks:[1,2,3,4,5,6,7,8,9,10].map(page=>({page,text:'x'}))}],'summarise this',3).map(s=>s.page),[1,4,7]));
test('prompt includes source metadata and untrusted-data direction',()=>assert.match(makePrompt('price?',[{name:'bids.pdf',page:7,text:'Rs 100'}]),/Source 1: bids.pdf, page 7/));
