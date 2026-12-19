const env = import.meta.env || {};
export const DEFAULT_BASE = env.VITE_API_BASE_URL ?? 'http://localhost:8000';

export function normalizeBase(base) {
  const value = String(base ?? '').trim().replace(/\/+$/, '');
  if (!value) return '';
  const parsed = new URL(value);
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password || parsed.search || parsed.hash)
    throw new Error('Enter an HTTP(S) backend URL without credentials, query, or fragment.');
  return value;
}
export function detailMessage(detail, fallback) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map(x => x.msg || String(x)).join('; ');
  return fallback;
}
export function createApi(base = DEFAULT_BASE, fetcher = globalThis.fetch) {
  const endpoint = normalizeBase(base);
  async function request(path, { method = 'GET', json, form, signal, timeout = 310000 } = {}) {
    const controller = new AbortController();
    const abort = () => controller.abort(signal?.reason);
    if (signal?.aborted) abort();
    else signal?.addEventListener('abort', abort, { once: true });
    const timer = setTimeout(() => controller.abort(new Error('Request timed out. Check the runtime and retry.')), timeout);
    try {
      let response;
      try {
        response = await fetcher(endpoint + path, { method, signal: controller.signal,
          headers: json === undefined ? undefined : { 'Content-Type':'application/json' },
          body: form ?? (json === undefined ? undefined : JSON.stringify(json)) });
      } catch (error) {
        if (controller.signal.aborted) throw controller.signal.reason || error;
        throw new Error('Cannot reach FastAPI. Start the backend and check the URL and CORS settings.');
      }
      let result;
      try { result = await response.json(); } catch { throw new Error('Backend returned a non-JSON response (' + response.status + ').'); }
      if (!response.ok) throw new Error(detailMessage(result.detail, 'Backend request failed (' + response.status + ').'));
      return result;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', abort);
    }
  }
  function formWithFile(file, fields = {}) {
    const form = new FormData();
    form.append('file', file);
    for (const [key, value] of Object.entries(fields)) if (value != null) form.append(key, value);
    return form;
  }
  return {
    health: signal => request('/health', { signal, timeout: 5000 }),
    models: signal => request('/api/models', { signal, timeout: 8000 }),
    chat: (message, model, history, signal) => request('/api/chat', { method:'POST',json:{message,model,history},signal }),
    upload: (file, signal) => request('/api/documents/upload', {method:'POST',form:formWithFile(file),signal}),
    query: (document_id, question, model, signal) => request('/api/documents/query', {method:'POST',json:{document_id,question,model},signal}),
    analyze: (file,prompt,model,signal) => request('/api/images/analyze',{method:'POST',form:formWithFile(file,{prompt,model}),signal}),
    audit: signal => request('/api/audit',{signal,timeout:8000}),
    artifact: async (id, signal) => {
      const response = await fetcher(endpoint + '/api/artifacts/' + encodeURIComponent(id),{signal});
      if(!response.ok) throw new Error('Artifact download failed (' + response.status + ').');
      return response.blob();
    },
    runAgent: (task, model, document_ids, signal, output_format) => request('/api/agents/run',{method:'POST',json:{task,model,document_ids,...(output_format?{output_format}:{})},signal,timeout:310000})
  };
}
export const DOCUMENT_ACCEPT = '.pdf,.docx,.xlsx,.csv,.txt,.md,.png,.jpg,.jpeg';
export const VISION_ACCEPT = 'image/png,image/jpeg';
const docTypes = {
  pdf:['application/pdf'], docx:['application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
  xlsx:['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'], csv:['text/csv','application/vnd.ms-excel','text/plain'],
  txt:['text/plain'], md:['text/markdown','text/plain'], png:['image/png'], jpg:['image/jpeg'], jpeg:['image/jpeg']
};
export function validateFile(file, type) {
  if (!file) return 'Choose a file.';
  const document = type === 'documents';
  const ext = file.name?.toLowerCase().split('.').pop();
  const allowed = document ? Object.keys(docTypes).includes(ext) : ['png','jpg','jpeg'].includes(ext);
  if (!allowed || (file.type && file.type !== 'application/octet-stream' && !docTypes[ext]?.includes(file.type)))
    return document ? 'Use PDF, DOCX, XLSX, CSV, TXT, Markdown, PNG or JPEG.' : 'Use PNG or JPEG images.';
  if (file.size === 0) return 'The selected file is empty.';
  const limit = document ? 25 : 10;
  if (file.size > limit * 1024 * 1024) return 'File exceeds the ' + limit + ' MiB limit.';
  return null;
}
