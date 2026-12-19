// Explicit interface fixtures for design/testing only. No inference or document parsing.
const delay = (signal, ms = 500) => new Promise((resolve, reject) => {
  if (signal?.aborted) return reject(signal.reason);
  const done = () => { signal?.removeEventListener('abort', cancel); resolve(); };
  const timer = setTimeout(done, ms);
  function cancel() { clearTimeout(timer); reject(signal.reason); }
  signal?.addEventListener('abort', cancel, {once:true});
});
export const mockModels = [{id:'mock-ui',name:'UI preview fixture',capabilities:['chat','documents','vision','agents'],ready:true}];
export const mockApi = {
  health: async () => ({status:'preview',runtime:'none',model_ready:false,local:false}),
  models: async () => ({models:mockModels}),
  audit: async () => {throw new Error('Audit evidence is unavailable in preview mode.');},
  artifact: async () => {throw new Error('No artifacts are generated in preview mode.');},
  chat: async (_message, model, _history, signal) => {
    await delay(signal); return {model,response:'**UI preview only.** This is a fixed interface fixture. Connect your local FastAPI backend to receive a genuine AI response.'};
  },
  upload: async (file, signal) => { await delay(signal); return {document_id:'mock-preview-'+globalThis.crypto.randomUUID(),filename:file.name,status:'ready',pages:null,chunks:null}; },
  query: async (_id,_question,model,signal) => {
    await delay(signal); return {model,response:'**UI preview only.** No PDF text was extracted or analyzed. A real backend will return an answer and its retrieved citations here.',sources:[]};
  },
  analyze: async (_file,_prompt,model,signal) => {
    await delay(signal); return {model,response:'**UI preview only.** Image analysis requires a compatible local vision model. No visual inference was performed.'};
  },
  runAgent: async (_task,model,_ids,signal) => {
    await delay(signal); return {model,response:'**UI preview only.** No agent tools were run. The connected backend will return its actual execution trace.',status:'partial',steps:[{name:'Backend required',status:'skipped',detail:'Fixture; no tool execution.'}]};
  }
};
