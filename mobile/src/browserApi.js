import { MODELS, SYSTEM } from './model.js';
import { readDocument } from './documents.js';
import { retrieve, makePrompt } from './retrieval.js';

export const browserApi = {
  async health() { return { local: true, runtime: 'WebGPU', model_ready: Boolean(engine) }; },
  async models() { return { models: MODELS.map(m => ({ id: m.id, name: m.name, ready: true, capabilities: ['chat','documents'] })) }; },
  async audit() { return null; },
  async upload(file, signal) {
    signal?.throwIfAborted();
    const doc = await readDocument(file);
    signal?.throwIfAborted();
    const document_id = crypto.randomUUID();
    docs.set(document_id, doc);
    return { document_id, status: 'ready', pages: Math.max(...doc.chunks.map(c => c.page)) };
  },
  chat(message, model, history, signal, onProgress) {
    return generate(message, model, history, [], signal, onProgress);
  },
  query(id, question, model, signal, onProgress) {
    const doc = docs.get(id);
    if (!doc) throw new Error('File is no longer available. Attach it again.');
    const sources = retrieve([doc], question, 4);
    if (!sources.length) throw new Error('No matching text found. Try rephrasing the question or ask for an overview.');
    return generate(makePrompt(question,sources), model, [], sources, signal, onProgress);
  },
  removeDocument(id) { docs.delete(id); }
};
const docs = new Map();
let engine = null, worker = null, activeModel = null;
function reset() {
  worker?.terminate(); worker = null; engine = null; activeModel = null;
}
async function generate(message, model, history, sources, signal, onProgress) {
  const started = Date.now();
  signal?.throwIfAborted();
  const abort = () => reset();
  signal?.addEventListener('abort', abort, { once: true });
  try {
    if (activeModel !== model || !engine) {
      reset();
      onProgress?.({ phase: 'loading', loadText: 'Checking your graphics hardware…', progress: 0 });
      if (!navigator.gpu || !await navigator.gpu.requestAdapter()) throw new Error('WebGPU is unavailable. Try current Chrome or Edge with hardware acceleration enabled.');
      signal?.throwIfAborted();
      const { CreateWebWorkerMLCEngine } = await import('@mlc-ai/web-llm');
      signal?.throwIfAborted();
      worker = new Worker(new URL('./model.worker.js', import.meta.url), { type: 'module' });
      const loading = CreateWebWorkerMLCEngine(worker, model, {
        initProgressCallback: p => onProgress?.({ phase: 'loading', loadText: p.text, progress: p.progress })
      }, { context_window_size: 4096 });
      // A terminated worker may never resolve its pending promises.
      engine = await interruptible(loading, signal);
      activeModel = model;
    }
    onProgress?.({ phase: 'working' });
    let budget = 2200;
    const context = [];
    for (const m of [...history].reverse()) {
      if (budget <= 0 || context.length >= 6) break;
      const content = String(m.content || '').slice(-Math.min(1000,budget));
      if (!content) continue;
      context.unshift({role:m.role,content}); budget -= content.length;
    }
    while (context[0]?.role === 'assistant') context.shift();
    const stream = await interruptible(engine.chat.completions.create({
      messages: [{role:'system',content:SYSTEM},...context,{role:'user',content:message}],
      temperature: 0.4, max_tokens: 512, stream: true
    }), signal);
    const iter = stream[Symbol.asyncIterator]();
    let answer = '';
    for (;;) {
      const {done,value} = await interruptible(iter.next(),signal);
      if (done) break;
      answer += value.choices?.[0]?.delta?.content || '';
      onProgress?.({phase:'working', partial:answer});
    }
    if (!answer) throw new Error('No response generated. Please retry.');
    return {response:answer, model, duration_ms:Date.now()-started, sources:sources.map(s=>({page:s.page,snippet:s.text}))};
  } catch (e) { reset(); throw e; }
  finally { signal?.removeEventListener('abort',abort); }
}
function interruptible(promise, signal) {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(signal.reason);
  return new Promise((resolve,reject)=>{
    const cancel = () => reject(signal.reason);
    signal.addEventListener('abort',cancel,{once:true});
    Promise.resolve(promise).then(resolve,reject).finally(()=>signal.removeEventListener('abort',cancel));
  });
}
