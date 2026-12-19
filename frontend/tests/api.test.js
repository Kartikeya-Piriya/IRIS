import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createApi,normalizeBase,validateFile} from '../src/api.js';
import {mockApi} from '../src/mock.js';
const file = new File(['sample'], 'report.pdf', {type:'application/pdf'});
function setup(result = {response:'hello'}, status=200) {
  const calls=[];
  const api=createApi('http://localhost:8000/', async (url,options) => {
    calls.push({url,...options});
    return new Response(JSON.stringify(result),{status,headers:{'Content-Type':'application/json'}});
  });
  return {api,calls};
}
test('base normalization rejects credentials and invalid protocols',()=> {
  assert.equal(normalizeBase('http://localhost:8000/'),'http://localhost:8000');
  assert.equal(normalizeBase(''),'');
  assert.throws(()=>normalizeBase('ftp://example.com'));
  assert.throws(()=>normalizeBase('http://user:pass@example.com'));
});
test('all seven API endpoints match v1 contract',async()=> {
  const {api,calls}=setup();
  await api.health(); await api.models(); await api.chat('hi','model',[]);
  await api.upload(file); await api.query('doc','question','model');
  await api.analyze(new File(['x'],'photo.png',{type:'image/png'}),'describe','vision');
  await api.runAgent('task','model',['doc']);
  assert.deepEqual(calls.map(c=>c.url.replace('http://localhost:8000','')), ['/health','/api/models','/api/chat','/api/documents/upload','/api/documents/query','/api/images/analyze','/api/agents/run']);
  assert.deepEqual(JSON.parse(calls[2].body),{message:'hi',model:'model',history:[]});
  assert.equal(calls[3].body.get('file').name,'report.pdf');
  assert.equal(calls[3].headers,undefined);
  assert.deepEqual(JSON.parse(calls[4].body),{document_id:'doc',question:'question',model:'model'});
  assert.equal(calls[5].body.get('prompt'),'describe');
  assert.deepEqual(JSON.parse(calls[6].body),{task:'task',model:'model',document_ids:['doc']});
});
test('HTTP failures surface backend detail without mock fallback',async()=> {
  const {api}=setup({detail:'Model not ready'},503);
  await assert.rejects(api.chat('hi','x',[]),/Model not ready/);
});
test('network error is surfaced',async()=> {
 const api=createApi('',async()=>{throw new TypeError('offline')});
 await assert.rejects(api.health(),/Cannot reach FastAPI/);
});
test('validation accepts valid file and rejects invalid/oversized files',()=>{
 assert.equal(validateFile(file,'documents'),null);
 assert.match(validateFile(file,'vision'),/PNG/);
 assert.match(validateFile(new File([],'empty.pdf'),'documents'),/empty/);
 assert.match(validateFile({name:'huge.pdf',size:26*1024*1024,type:'application/pdf'},'documents'),/limit/);
});
test('mock response labels fixture and does not claim local inference',async()=>{
 assert.equal((await mockApi.health()).model_ready,false);
 assert.match((await mockApi.chat('hi','mock-ui',[])).response,/UI preview only/);
});
test('cancelled mock request rejects',async()=>{
 const ctrl=new AbortController();ctrl.abort(new Error('Cancelled'));
 await assert.rejects(mockApi.chat('hi','mock-ui',[],ctrl.signal),/Cancelled/);
});

test('extension supports audit and optional agent output format',async()=>{
 const {api,calls}=setup();await api.audit();await api.runAgent('make deck','auto',[],undefined,'pptx');
 assert.equal(calls[0].url,'http://localhost:8000/api/audit');assert.equal(JSON.parse(calls[1].body).output_format,'pptx');
});
test('artifact download uses encoded ID and configured API base',async()=>{
 const {api,calls}=setup();const blob=await api.artifact('file/123');assert.ok(blob instanceof Blob);assert.equal(calls[0].url,'http://localhost:8000/api/artifacts/file%2F123');
});

test('file validation matches the FastAPI parser formats',()=>{
  assert.equal(validateFile(new File(['x'],'vendor_bids.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}),'documents'),null);
  assert.equal(validateFile(new File(['x'],'purchase_sop.docx',{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}),'documents'),null);
  assert.equal(validateFile(new File(['x'],'bids.csv',{type:'text/csv'}),'documents'),null);
  assert.equal(validateFile(new File(['x'],'scan.png',{type:'image/png'}),'documents'),null);
  assert.equal(validateFile(new File(['x'],'image.webp',{type:'image/webp'}),'vision'),null);
  for(const name of ['deck.pptx','old.doc','notes.rtf','main.py','page.html','photo.heic','README'])assert.equal(validateFile(new File(['x'],name),'documents'),null,name);
  for(const name of ['setup.exe','files.zip','song.mp3'])assert.match(validateFile(new File(['x'],name),'documents'),/cannot read/,name);
  assert.match(validateFile(new File(['x'],'deck.pptx'),'vision'),/image/);
});
test('agent sends all selected document IDs and requested format',async()=>{
  const {api,calls}=setup();await api.runAgent('Compare bids','auto',['sop','bids'],undefined,'docx');
  assert.deepEqual(JSON.parse(calls[0].body),{task:'Compare bids',model:'auto',document_ids:['sop','bids'],output_format:'docx'});
});
