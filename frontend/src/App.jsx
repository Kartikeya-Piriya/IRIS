import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUp, Download, Smartphone, FileText, FolderOpen, History, Image as ImageIcon, MessageSquare, Moon, Plus, RefreshCw, Settings, Square, Sun, Workflow, X } from 'lucide-react';
import { createApi, DEFAULT_BASE, normalizeBase, validateFile, DOCUMENT_ACCEPT, VISION_ACCEPT } from './api.js';
import { browserApi } from '@iris/browser-api';
import { mockApi } from './mock.js';
import { FORMATS, WORKSPACES } from './content.js';
import { Orb } from './Orb.jsx';
import { AddFiles, clock, Entry, FileRow, Proof, size, Starters, Steps, Switch, Working } from './parts.jsx';

const BROWSER_LOCAL = import.meta.env.VITE_BROWSER_LOCAL === 'true';
const PUBLIC_PREVIEW = import.meta.env.VITE_PUBLIC_PREVIEW === 'true';
const ICONS = { chat: MessageSquare, documents: FileText, vision: ImageIcon, agents: Workflow };
const MOST_FILES = BROWSER_LOCAL ? 4 : 20, WIDE = 1100;
const DOWNLOAD_URL = import.meta.env.BASE_URL + 'downloads/IRIS-Windows-Preview.zip';
const MOBILE_URL = import.meta.env.BASE_URL + 'mobile/';
const INSTALL_URL = import.meta.env.BASE_URL + 'install/';
function LocalDownload() {
  return <div className="local-download">
    <div className="local-download-actions">
      <a className="local-download-button mobile-download" href={MOBILE_URL}><Smartphone size={17} aria-hidden="true" /> Try IRIS on your phone</a>
      <a className="local-download-button" href={DOWNLOAD_URL} download><Download size={17} aria-hidden="true" /> Download IRIS for Windows</a>
      <a className="install-guide" href={INSTALL_URL}>Setup guide</a>
    </div>
    <p>Run real AI locally: mobile browser preview (WebGPU required) or Windows app.</p>
  </div>;
}

const uid = () => globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
const newSession = mode => ({ id: uid(), mode, title: '', entries: [] });

export default function App() {
  const [sessions, setSessions] = useState(() => [newSession('chat')]);
  const [activeId, setActiveId] = useState(sessions[0].id);
  const [settings, setSettings] = useState(false);
  const [drafts, setDrafts] = useState({});
  const [dark, setDark] = useState(() => localStorage.getItem('iris-theme') !== 'light');
  const [preview, setPreview] = useState(PUBLIC_PREVIEW);
  const [base, setBase] = useState(DEFAULT_BASE);
  const [link, setLink] = useState({ checked: false, connected: false, health: null, models: [], audit: null });
  const [model, setModel] = useState('');
  const [files, setFiles] = useState([]);        // { id, file, state: waiting | reading | ready | failed, record, error }
  const [askingId, setAskingId] = useState(null); // the file Documents asks about
  const [leftOut, setLeftOut] = useState([]);     // files the agent should not use
  const [image, setImage] = useState(null);
  const [format, setFormat] = useState('');
  const [job, setJob] = useState(null);           // the request in progress: { sessionId, mode, text, files, phase, started }
  const [problem, setProblem] = useState('');
  const [downloading, setDownloading] = useState('');
  const [menu, setMenu] = useState(false);       // the list of this visit's sessions
  const [typing, setTyping] = useState(false);
  const [panel, setPanel] = useState(() => window.innerWidth > WIDE);
  const [dropping, setDropping] = useState(false);
  const [poll, setPoll] = useState(0);
  const [answers, setAnswers] = useState(0);       // counts finished answers, so the orb can pulse

  const inputRef = useRef(null), gaze = useRef({ x: 0, y: 0 }), fileInput = useRef(null), endRef = useRef(null);
  const stopper = useRef(null), queue = useRef(Promise.resolve()), reads = useRef(new Map()), readStops = useRef(new Map());

  const api = useMemo(() => (BROWSER_LOCAL ? browserApi : preview ? mockApi : createApi(base)), [preview, base]);
  const session = sessions.find(s => s.id === activeId) || sessions[0];
  const mode = session.mode;
  const original = WORKSPACES.find(w => w.id === mode);
  const workspace = BROWSER_LOCAL ? { ...original, intro: mode === 'chat' ? 'Real AI, running privately in your browser. No installation or account needed.' : 'Attach a selectable-text PDF or text file and ask questions with source excerpts.' } : original;
  const draft = drafts[session.id] || '';
  const { connected, health, models, audit } = link;
  const usable = models.filter(m => m.ready && m.capabilities?.includes(workspace.capability));
  const canRun = usable.some(m => m.id === model) && (BROWSER_LOCAL || preview || (connected && health?.model_ready));
  const asking = files.find(f => f.id === askingId);
  const forAgent = files.filter(f => !leftOut.includes(f.id));
  const working = job?.sessionId === session.id;
  const lastSteps = session.entries.at(-1)?.answer.steps || [];
  const hasPanel = mode !== 'chat' && !settings;
  const connection = BROWSER_LOCAL ? (job?.phase === 'loading' ? 'browserLoading' : health?.model_ready ? 'browserReady' : 'browserIdle') : preview ? 'preview' : !link.checked ? 'checking' : !connected ? 'offline' : health?.model_ready ? 'ready' : 'degraded';

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    localStorage.setItem('iris-theme', dark ? 'dark' : 'light');
  }, [dark]);

  useEffect(() => {
    const control = new AbortController();
    let active = true;
    async function check() {
      try {
        const health = await api.health(control.signal);
        const [models, audit] = await Promise.all([
          api.models(control.signal).then(m => (Array.isArray(m.models) ? m.models : []), () => []),
          api.audit(control.signal).then(a => (a && typeof a === 'object' ? a : null), () => null),
        ]);
        if (active) setLink({ checked: true, connected: !preview, health, models, audit });
      } catch {
        if (active) setLink({ checked: true, connected: false, health: null, models: [], audit: null });
      }
    }
    check();
    const timer = setInterval(check, 15000);
    return () => { active = false; control.abort(); clearInterval(timer); };
  }, [api, preview, poll]);

  useEffect(() => { if (!usable.some(m => m.id === model)) setModel(usable[0]?.id || ''); }, [mode, models, model]);
  useEffect(() => { if (session.entries.length || working) endRef.current?.scrollIntoView({ block: 'end' }); }, [session.id, session.entries.length, working]);
  useEffect(() => { if (working && job?.partial) endRef.current?.scrollIntoView({block:'end'}); }, [working, Math.floor((job?.partial?.length || 0)/120)]);
  useEffect(() => {
    const onKey = e => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') { e.preventDefault(); inputRef.current?.focus(); }
      if (e.key === 'Escape') setMenu(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // The orb leans towards the pointer
  const lean = e => { gaze.current = { x: (e.clientX / window.innerWidth - 0.5) * 2, y: (e.clientY / window.innerHeight - 0.5) * 2 }; };
  const setDraft = text => setDrafts(d => ({ ...d, [session.id]: text }));
  const patchFile = (id, change) => setFiles(list => list.map(f => (f.id === id ? { ...f, ...change } : f)));

  // Moving around

  function show(s) { setActiveId(s.id); setSettings(false); setMenu(false); setProblem(''); }
  function start(nextMode = mode) {
    const empty = sessions.find(s => s.mode === nextMode && !s.entries.length && s.id !== job?.sessionId);
    const s = empty || newSession(nextMode);
    if (!empty) setSessions(list => [s, ...list]);
    show(s);
    setTimeout(() => inputRef.current?.focus());
  }
  function openWorkspace(id) {
    const latest = sessions.find(s => s.mode === id);
    if (latest) show(latest); else start(id);
  }
  function removeSession(id) {
    const rest = sessions.filter(s => s.id !== id);
    const next = rest.length ? rest : [newSession('chat')];
    setSessions(next);
    if (activeId === id) setActiveId(next[0].id);
  }
  function startAgain() {
    for (const stop of readStops.current.values()) stop.abort();
    reads.current.clear(); readStops.current.clear(); queue.current = Promise.resolve();
    const s = newSession('chat');
    setSessions([s]); setActiveId(s.id); setDrafts({}); setFiles([]); setAskingId(null); setLeftOut([]); setImage(null); setProblem('');
    setLink({ checked: false, connected: false, health: null, models: [], audit: null });
  }
  function pickStart(row) {
    setDraft(row.prompt);
    if (row.format !== undefined) setFormat(row.format);
    inputRef.current?.focus();
  }

  // Files. Each one is read as soon as it is added, one at a time.

  function readFile(item) {
    const stop = new AbortController();
    readStops.current.set(item.id, stop);
    const read = queue.current.then(async () => {
      stop.signal.throwIfAborted();
      patchFile(item.id, { state: 'reading', error: '' });
      const record = await api.upload(item.file, stop.signal);
      if (record.status !== 'ready' || !record.document_id) throw new Error('The backend could not make this file readable.');
      patchFile(item.id, { state: 'ready', record });
      return record;
    }).catch(error => { patchFile(item.id, { state: 'failed', error: error.message || 'Could not read this file.' }); throw error; });
    queue.current = read.catch(() => {});
    reads.current.set(item.id, read);
    return read;
  }
  function addFiles(list) {
    const chosen = [...list];
    if (!chosen.length) return;
    setProblem('');
    if (mode === 'vision') {
      const wrong = validateFile(chosen[0], 'vision');
      if (wrong) return setProblem(wrong);
      return setImage(chosen[0]);
    }
    if (!BROWSER_LOCAL && !preview && !connected) return setProblem('Connect the IRIS backend in Settings before adding files.');
    const problems = [], items = [];
    for (const file of chosen) {
      const unsupported = BROWSER_LOCAL && (!/\.(pdf|txt|md|csv|json|log|py|js|html)$/i.test(file.name) || file.size > 10*1024*1024);
      const wrong = unsupported ? 'Use selectable-text PDF or text/code under 10 MB.' : files.length + items.length >= MOST_FILES ? `IRIS holds ${MOST_FILES} files at a time. Remove one first.` : validateFile(file, 'documents');
      if (wrong) problems.push(chosen.length > 1 ? `${file.name}: ${wrong}` : wrong);
      else items.push({ id: uid(), file, state: 'waiting' });
    }
    if (problems.length) setProblem([...new Set(problems)].join(' '));
    if (!items.length) return;
    setFiles(old => [...old, ...items]);
    setAskingId(items.at(-1).id);
    if (window.innerWidth > WIDE) setPanel(true);
    items.forEach(readFile);
  }
  function removeFile(id) {
    readStops.current.get(id)?.abort(new Error('Removed'));
    reads.current.delete(id); readStops.current.delete(id);
    if (BROWSER_LOCAL) browserApi.removeDocument(files.find(f=>f.id===id)?.record?.document_id);
    const rest = files.filter(f => f.id !== id);
    setFiles(rest);
    if (askingId === id) setAskingId(rest.at(-1)?.id || null);
  }

  // Asking

  async function submit(event) {
    event?.preventDefault?.();
    const text = draft.trim();
    if (!text) return;
    if (job) return setProblem('IRIS is still working on another request. Wait for it, or stop it.');
    if (!canRun) return setProblem(BROWSER_LOCAL ? 'Choose a browser model and try again.' : connected ? 'No ready model can do this. Check the models in Settings.' : 'IRIS cannot reach its backend. Set up the connection in Settings.');
    if (mode === 'documents' && !asking) return setProblem('Add a file first, then ask about it.');
    if (mode === 'vision' && !image) return setProblem('Add a picture first, then ask about it.');
    const inUse = mode === 'documents' ? [asking] : mode === 'agents' ? forAgent : [];
    const names = mode === 'vision' ? [image.name] : inUse.map(f => f.file.name);
    const here = session, started = Date.now(), control = new AbortController(), { signal } = control;
    stopper.current = control;
    setProblem(''); setDrafts(d => ({ ...d, [here.id]: '' }));
    setJob({ sessionId: here.id, mode, text, files: names, phase: inUse.some(f => !f.record) ? 'reading' : 'working', started });
    try {
      const ids = [];
      const stopped = new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), { once: true }));
      stopped.catch(() => {});
      for (const item of inUse) {
        const record = item.record || await Promise.race([stopped, item.state === 'failed' ? readFile(item) : reads.current.get(item.id) || readFile(item)]);
        ids.push(record.document_id);
      }
      setJob(j => j && { ...j, phase: 'working' });
      const history = here.entries.filter(e => !e.preview).flatMap(e => [{ role: 'user', content: e.text }, { role: 'assistant', content: e.answer.response }]);
      const progress = update => setJob(j => j && j.sessionId === here.id && !signal.aborted ? {...j,...update} : j);
      const answer = mode === 'chat' ? await api.chat(text, model, history, signal, progress)
        : mode === 'documents' ? await api.query(ids[0], text, model, signal, progress)
        : mode === 'vision' ? await api.analyze(image, text, model, signal)
        : await api.runAgent(text, model, ids, signal, format || undefined);
      if (typeof answer?.response !== 'string') throw new Error('The backend sent an answer IRIS cannot read.');
      const entry = { id: uid(), text, files: names, answer, preview, checked: null };
      setSessions(list => list.map(s => (s.id === here.id ? { ...s, title: s.title || text.slice(0, 60), entries: [...s.entries, entry] } : s)));
      setAnswers(n => n + 1);
      if (mode === 'agents' && window.innerWidth > WIDE) setPanel(true);
    } catch (error) {
      setProblem(signal.aborted ? 'Stopped. Your request is back in the box.' : error.message || 'The request failed. Try again.');
      setDrafts(d => ({ ...d, [here.id]: d[here.id] || text }));
    } finally {
      setJob(null); stopper.current = null; setPoll(n => n + 1);
    }
  }
  async function download(file) {
    setDownloading(file.id); setProblem('');
    try {
      const url = URL.createObjectURL(await api.artifact(file.id));
      const a = Object.assign(document.createElement('a'), { href: url, download: (file.filename || 'iris-file').replace(/[\\/]/g, '_') });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (error) { setProblem(error.message || 'The download failed. Try again.'); } finally { setDownloading(''); }
  }
  const setChecked = (entryId, when) => setSessions(list => list.map(s => ({ ...s, entries: s.entries.map(e => (e.id === entryId ? { ...e, checked: when } : e)) })));
  const browse = () => fileInput.current?.click();
  const past = sessions.filter(s => s.entries.length || s.id === job?.sessionId);

  const drop = mode === 'chat' || settings ? {} : {
    onDragOver: e => { e.preventDefault(); setDropping(true); },
    onDragLeave: e => { if (!e.currentTarget.contains(e.relatedTarget)) setDropping(false); },
    onDrop: e => { e.preventDefault(); setDropping(false); addFiles(e.dataTransfer.files); },
  };

  const home = !settings && !session.entries.length && !working;
  const mood = dropping ? 'wide' : files.some(f => f.state === 'reading') ? 'read' : working ? 'think' : typing && draft ? 'focus' : 'rest';

  return (
    <div className={'app' + (home ? ' home' : '') + (hasPanel && panel ? ' with-panel' : '')} onPointerMove={lean} {...drop}>
      {/* It slows down behind an open session and holds still during a job, so the AI gets the graphics power. */}
      <div className="scene"><Orb size={840} state={mood} dark={dark} look={gaze} keys={draft.length} done={answers} pace={home ? 60 : job ? 0 : 20} /></div>

      <header className="top">
        <div className="brand"><img src={import.meta.env.BASE_URL + 'iris.svg'} alt="" /><span>IRIS</span></div>
        <nav className="dock glass" aria-label="Workspaces">
          {WORKSPACES.filter(w => !BROWSER_LOCAL || ['chat','documents'].includes(w.id)).map(w => {
            const Icon = ICONS[w.id], here = !settings && mode === w.id;
            return <button key={w.id} aria-current={here ? 'page' : undefined} onClick={() => openWorkspace(w.id)}><Icon size={18} strokeWidth={1.8} aria-hidden="true" />{w.label}{job?.mode === w.id && <i className="busy-dot" title="Working" />}</button>;
          })}
        </nav>
        <div className="tools glass">
          <Proof state={connection} audit={audit} onOpen={() => { setSettings(true); setMenu(false); }} />
          <div className="menu-wrap">
            <button className="icon-btn" aria-label="Sessions this visit" aria-expanded={menu} title="Sessions this visit" onClick={() => setMenu(m => !m)}><History size={19} /></button>
            {menu && <>
              <div className="shade" onClick={() => setMenu(false)} />
              <div className="menu glass" role="dialog" aria-label="Sessions this visit">
                <button className="soft wide" onClick={() => start()}><Plus size={17} aria-hidden="true" />New session</button>
                {past.length ? <ul>{past.map(s => (
                  <li key={s.id} className={!settings && s.id === session.id ? 'here' : ''}>
                    <button title={s.title || job?.text} onClick={() => show(s)}>{s.title || job?.text}</button>
                    <button className="icon-btn" aria-label={'Delete ' + (s.title || 'session')} disabled={s.id === job?.sessionId} onClick={() => removeSession(s.id)}><X size={15} /></button>
                  </li>))}</ul> : <p className="quiet">Your sessions appear here until you close this tab.</p>}
              </div>
            </>}
          </div>
          <button className="icon-btn" aria-label="Toggle theme" title={dark ? 'Use light theme' : 'Use dark theme'} onClick={() => setDark(d => !d)}>{dark ? <Sun size={19} /> : <Moon size={19} />}</button>
          <button className="icon-btn" aria-label="Settings & privacy" aria-current={settings ? 'page' : undefined} title="Settings & privacy" onClick={() => { setSettings(true); setMenu(false); }}><Settings size={19} /></button>
        </div>
      </header>

      {settings ? (BROWSER_LOCAL ? <BrowserSettings {...{dark,setDark,health}}/> :
        <SettingsPage {...{ link, base, preview, dark, setDark }} busy={Boolean(job)} refresh={() => setPoll(n => n + 1)}
          onBase={value => { if (PUBLIC_PREVIEW) return; if (value !== base) startAgain(); setBase(value); setPoll(n => n + 1); }} onPreview={on => { if (PUBLIC_PREVIEW) return; startAgain(); setPreview(on); }} />
      ) : (
        <main className={'stage' + (home ? '' : ' glass')}>
          {home ? <div className="hello"><h1>{workspace.title}</h1><p>{workspace.intro}</p>{BROWSER_LOCAL && mode === 'chat' && <div className="browser-note"><span className="browser-indicator"/> {health?.model_ready ? 'Local engine ready' : 'First message loads the model automatically · Wi-Fi recommended'}<small>Requires a WebGPU-compatible browser. First load may use hundreds of MB or more.</small></div>}{PUBLIC_PREVIEW && mode === "chat" && <LocalDownload />}</div> : (
            <div className="scroll"><div className="entries">
              {session.entries.map(e => <Entry key={e.id} entry={e} onDownload={download} downloading={downloading} onChecked={when => setChecked(e.id, when)} />)}
              {working && <Working job={job} dark={dark} />}
              <div ref={endRef} />
            </div></div>
          )}
          <form className="composer" onSubmit={submit}>
            {problem && <div className="problem" role="alert"><p>{problem}</p><button type="button" className="icon-btn" aria-label="Dismiss" onClick={() => setProblem('')}><X size={16} /></button></div>}
            <div className="box">
              <textarea ref={inputRef} aria-label="Message" rows={home ? 2 : 1} value={draft} placeholder={workspace.placeholder} onChange={e => setDraft(e.target.value)} onFocus={() => setTyping(true)} onBlur={() => setTyping(false)}
                onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
              <div className="box-tools">
                <input ref={fileInput} className="sr-only" type="file" tabIndex={-1} aria-label="Choose files" multiple={mode !== 'vision'} accept={mode === 'vision' ? VISION_ACCEPT : BROWSER_LOCAL ? '.pdf,.txt,.md,.csv,.json,.log,.py,.js,.html' : DOCUMENT_ACCEPT}
                  onChange={e => { addFiles(e.target.files); e.target.value = ''; }} />
                {mode !== 'chat' && <button type="button" className="soft" onClick={browse}><Plus size={17} aria-hidden="true" />{mode === 'vision' ? 'Picture' : 'Files'}</button>}
                {hasPanel && !panel && mode !== 'vision' && <button type="button" className="soft" aria-label="Show files" onClick={() => setPanel(true)}><FolderOpen size={17} aria-hidden="true" />{files.length || 'None'}</button>}
                {mode === 'documents' && asking && <span className="about" title={asking.file.name}>Asking {asking.file.name}</span>}
                {mode === 'vision' && image && <span className="about" title={image.name}>Asking about {image.name}</span>}
                {mode === 'agents' && (
                  <fieldset className="formats"><legend className="sr-only">What to make</legend>
                    {FORMATS.map(([value, name]) => <label key={value}><input type="radio" name="format" value={value} checked={format === value} onChange={() => setFormat(value)} />{name}</label>)}
                  </fieldset>
                )}
                <select aria-label="Select model" title="AI model" value={model} onChange={e => setModel(e.target.value)} disabled={Boolean(job)}>
                  {!usable.length && <option value="">No ready model</option>}
                  {usable.map(m => <option key={m.id} value={m.id}>{m.id === 'auto' ? 'Auto model' : m.name || m.id}</option>)}
                </select>
                {/* Different keys: otherwise the Stop button becomes the Send button mid-click and sends the request again. */}
                {working
                  ? <button key="stop" type="button" className="send" aria-label="Stop request" title="Stop" onClick={() => stopper.current?.abort(new Error('Stopped'))}><Square size={15} fill="currentColor" aria-hidden="true" /></button>
                  : <button key="send" type="submit" className="send" aria-label="Send message" title="Send" disabled={!draft.trim()}><ArrowUp size={21} strokeWidth={2.4} aria-hidden="true" /></button>}
              </div>
            </div>
          </form>
          {home && <Starters workspace={workspace} onPick={pickStart} />}
        </main>
      )}

      {hasPanel && panel && (
        <aside className="panel glass" aria-label={mode === 'vision' ? 'Picture' : 'Files'}>
          <button className="icon-btn panel-close" aria-label="Close panel" title="Hide" onClick={() => setPanel(false)}><X size={18} /></button>
          {mode === 'vision' ? <PicturePanel image={image} onBrowse={browse} onRemove={() => setImage(null)} /> : (
            <>
              <section>
                <h2>{mode === 'agents' ? `Files for this job${files.length ? ` (${forAgent.length})` : ''}` : `Files${files.length ? ` (${files.length})` : ''}`}</h2>
                {files.length > 0 && <p className="quiet">{mode === 'agents' ? 'Untick a file to leave it out.' : 'Choose the file to ask about.'}</p>}
                {files.length > 0 && (
                  <ul className="files">
                    {files.map(f => (
                      <FileRow key={f.id} item={f} choice={mode === 'agents' ? 'checkbox' : 'radio'} checked={mode === 'agents' ? !leftOut.includes(f.id) : f.id === askingId}
                        onChoose={() => (mode === 'agents' ? setLeftOut(ids => (ids.includes(f.id) ? ids.filter(x => x !== f.id) : [...ids, f.id])) : setAskingId(f.id))}
                        onRemove={() => removeFile(f.id)} onRetry={() => readFile(f)} />
                    ))}
                  </ul>
                )}
                <AddFiles onClick={browse} browserLocal={BROWSER_LOCAL} />
              </section>
              {mode === 'agents' && (working || lastSteps.length > 0) && (
                <section><h2>{working ? 'Steps' : `${lastSteps.length} steps taken`}</h2>
                  {working ? <p className="quiet">The steps appear here when the job is finished.</p> : <Steps steps={lastSteps} />}
                </section>
              )}
              {mode === 'documents' && asking && <FilePreview file={asking.file} />}
            </>
          )}
        </aside>
      )}
      {dropping && <div className="drop-here"><p>{mode === 'vision' ? 'Drop the picture to add it' : 'Drop files to add them'}</p></div>}
    </div>
  );
}

function useObjectUrl(file) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!file) return setUrl('');
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url;
}

function FilePreview({ file }) {
  const url = useObjectUrl(file);
  const pdf = /\.pdf$/i.test(file.name), picture = /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name);
  if (!url || (!pdf && !picture)) return null;
  return (
    <section className="look"><h2>Preview</h2>
      {pdf ? <object data={url + '#toolbar=0&navpanes=0'} type="application/pdf" aria-label={'Preview of ' + file.name}><a href={url} target="_blank" rel="noreferrer">Open the PDF</a></object> : <img src={url} alt={'Preview of ' + file.name} />}
    </section>
  );
}

function PicturePanel({ image, onBrowse, onRemove }) {
  const url = useObjectUrl(image);
  return (
    <section className="look"><h2>Picture</h2>
      {image && <>
        {url && <img src={url} alt="Selected image" onError={e => { e.currentTarget.style.display = 'none'; }} />}
        <p className="picture-name"><span title={image.name}>{image.name}</span><span className="quiet">{size(image.size)}</span><button className="icon-btn" aria-label="Remove image" onClick={onRemove}><X size={16} /></button></p>
      </>}
      <AddFiles picture onClick={onBrowse} />
    </section>
  );
}

function SettingsPage({ link, base, preview, dark, setDark, busy, refresh, onBase, onPreview }) {
  const { connected, health, models, audit } = link;
  const [address, setAddress] = useState(base), [wrong, setWrong] = useState('');
  function connect(event) {
    event.preventDefault();
    try { const value = normalizeBase(address); setAddress(value); setWrong(''); onBase(value); } catch (error) { setWrong(error.message); }
  }
  const events = Array.isArray(audit?.events) ? audit.events.slice(0, 20) : [];
  return (
    <main className="stage glass settings"><div className="scroll"><div className="entries">
      <h1>Settings & privacy</h1>

      <section>
        <h2>Connection</h2>
        {PUBLIC_PREVIEW ? <div><p>This hosted interface is a sample preview only. No prompts or files are sent to a backend. Run IRIS locally for real AI.</p><LocalDownload /></div> : <form onSubmit={connect} className="connect">
          <label htmlFor="endpoint">Backend address</label>
          <div><input id="endpoint" autoComplete="off" spellCheck="false" value={address} onChange={e => setAddress(e.target.value)} disabled={busy} /><button className="soft" type="submit" disabled={busy}>Connect</button></div>
          <p className="quiet">Changing the address clears this visit's sessions and files.</p>
          {wrong && <p className="bad" role="alert">{wrong}</p>}
        </form>}
        <dl className="facts">
          <div><dt>Backend</dt><dd>{preview ? 'Sample preview' : connected ? 'Connected' : 'Not reachable'}</dd></div>
          <div><dt>AI model</dt><dd>{health?.model_ready ? 'Ready' : 'Not ready'}</dd></div>
          <div><dt>Model server</dt><dd>{preview ? 'None' : health?.runtime || 'Unknown'}</dd></div>
          <div><dt>Where it runs</dt><dd>{preview ? 'Nowhere' : connected && health?.local === true ? 'Your own computer, as reported by the backend' : 'Not confirmed'}</dd></div>
        </dl>
      </section>

      <section>
        <h2>Models</h2>
        {models.length ? (
          <div className="table-wrap"><table><thead><tr><th>Model</th><th>Can do</th><th>State</th></tr></thead>
            <tbody>{models.map(m => <tr key={m.id}><td><strong>{m.name || m.id}</strong></td><td>{m.capabilities?.join(', ') || 'Not stated'}</td><td>{preview ? 'Sample' : m.ready ? 'Ready' : 'Not ready'}</td></tr>)}</tbody></table></div>
        ) : <p>No models reported. Start the model server, then refresh.</p>}
      </section>

      <section id="network">
        <div className="section-top"><h2>Network log</h2><button className="soft" onClick={refresh}><RefreshCw size={15} aria-hidden="true" />Refresh</button></div>
        {audit ? <>
          <dl className="facts">
            <div><dt>Outbound connections seen</dt><dd className={audit.observed_outbound_requests ? 'bad' : ''}>{audit.observed_outbound_requests ?? 'Not available'}</dd></div>
            <div><dt>Attempts blocked</dt><dd>{audit.blocked_outbound_requests ?? 'Not available'}</dd></div>
            <div><dt>Watching since</dt><dd>{audit.started_at ? clock(audit.started_at) : 'Not stated'}</dd></div>
            <div><dt>Independently verified</dt><dd>{audit.verified === true ? 'Yes, as reported by the backend' : 'No'}</dd></div>
          </dl>
          <p className="quiet">How this is measured: {audit.source || 'not stated'}. {audit.limitations || 'Check the scope of this monitoring yourself.'}</p>
          {events.length > 0 && <div className="table-wrap"><table><thead><tr><th>Time</th><th>What happened</th><th>Where to</th><th>Type</th></tr></thead>
            <tbody>{events.map((e, i) => <tr key={i}><td>{e.timestamp ? clock(e.timestamp) : ''}</td><td>{e.action || 'Network event'}</td><td>{e.destination || 'Unknown'}</td><td className={['blocked', 'outbound'].includes(e.disposition) ? 'bad' : ''}>{e.disposition || 'unknown'}</td></tr>)}</tbody></table></div>}
        </> : <p>{preview ? 'The sample preview has no network log.' : 'This backend has not sent a network log.'} IRIS makes no claim about network isolation without one.</p>}
      </section>

      <section>
        <h2>Your data</h2>
        <p>{PUBLIC_PREVIEW ? "This hosted sample preview does not submit your files or prompts to a backend." : "Sessions stay in this browser tab and are gone when you close it. Files you add are sent to the backend address above and stay in its storage until someone deletes them there. Do not connect to an address you do not trust."}</p>
      </section>

      <section>
        <h2>Display</h2>
        <Switch on={dark} label="Dark theme" hint="Saved on this device." onClick={() => setDark(d => !d)} />
        <Switch on={preview} label="UI preview mode" hint={PUBLIC_PREVIEW ? "The public site is locked to sample replies; no AI runs here." : "Shows sample replies without any AI. Turning it on or off clears this visit's sessions and files."} disabled={busy || PUBLIC_PREVIEW} onClick={() => onPreview(!preview)} />
      </section>
    </div></div></main>
  );
}

function BrowserSettings({dark,setDark,health}) {
 return <main className="stage glass settings"><div className="scroll"><div className="entries">
 <h1>Settings & privacy</h1>
 <section><h2>Local browser runtime</h2><p>IRIS uses WebGPU and open-weight Qwen models on your device. The first request loads the selected model, which the browser can cache. Model assets require network access on first use.</p>
 <dl className="facts"><div><dt>Engine</dt><dd>{health?.model_ready ? 'Loaded' : 'Not loaded'}</dd></div><div><dt>Processing</dt><dd>On-device</dd></div><div><dt>WebGPU</dt><dd>{navigator.gpu ? 'Available API' : 'Unavailable'}</dd></div><div><dt>Network audit</dt><dd>Not measured in browser</dd></div></dl></section>
 <section><h2>Your data</h2><p>Prompts and document excerpts are processed by the browser-local model, not an IRIS cloud inference API. Sessions and attached files remain in memory for this tab. Model assets may be cached by the browser. This edition does not measure network-wide activity.</p></section>
 <section><h2>Display</h2><Switch on={dark} label="Dark theme" hint="Saved on this device." onClick={()=>setDark(d=>!d)}/></section>
 <section><h2>Advanced local workbench</h2><p>Vision, scanned OCR and multi-step agents require the optional installed edition. The browser edition supports chat and searchable text documents.</p><p><a className="install-guide" href={INSTALL_URL}>Advanced edition setup guide</a></p></section>
 </div></div></main>
}
