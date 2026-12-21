import React, { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { Check, Copy, Download, FileUp, ImageUp, RotateCw, X } from 'lucide-react';
import { Orb } from './Orb.jsx';

export const size = n => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`);
export const clock = value => new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const extension = name => (/\.([a-z0-9]{1,5})$/i.exec(name || '')?.[1] || 'file').toLowerCase();
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const KIND = { doc: 'word', docx: 'word', rtf: 'word', ppt: 'slides', pptx: 'slides', xls: 'sheet', xlsx: 'sheet', csv: 'sheet', pdf: 'pdf', py: 'code', js: 'code', java: 'code', json: 'code' };

function Plate({ name }) {
  const ext = extension(name);
  return <span className={'plate ' + (KIND[ext] || 'other')}>{ext.toUpperCase()}</span>;
}

/** What has been seen crossing the network boundary, and never more than that. */
export function Proof({ state, audit, onOpen }) {
  const seen = audit?.observed_outbound_requests;
  const since = audit?.started_at ? ` since ${clock(audit.started_at)}` : '';
  const [tone, full, brief] = {
    browserIdle: ['note','Browser AI · ready to load','Browser AI'],
    browserLoading: ['note','Loading local model','Loading'],
    browserReady: ['clear','Local AI model loaded','Local AI'],
    preview: ['note', 'Sample preview, no AI running', 'Preview'],
    checking: ['', 'Looking for the IRIS backend', 'Connecting'],
    offline: ['alarm', 'Backend not reachable', 'Offline'],
    degraded: ['alarm', 'AI model not ready', 'Not ready'],
    ready: Number.isFinite(seen)
      ? [seen ? 'alarm' : 'clear', `${plural(seen, 'outbound connection')} seen`, `${seen} outbound`]
      : ['', 'No network record from this backend', 'No record'],
  }[state];
  return <button className={'proof ' + tone} onClick={onOpen} title={state.startsWith('browser') ? 'Local AI status and privacy' : state === 'ready' && Number.isFinite(seen) ? `Outbound connections seen${since}. Open the network log.` : 'Open the network log'}><i /><span className="full">{full}</span><span className="brief" aria-hidden="true">{brief}</span></button>;
}

export function Starters({ workspace, onPick }) {
  return (
    <ul className="starters">
      {workspace.starters.map(s => <li key={s.name}><button onClick={() => onPick(s)}><strong>{s.name}</strong><span>{s.get}</span></button></li>)}
    </ul>
  );
}

function Seconds({ from }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  return <span className="seconds">{Math.max(0, Math.round((now - from) / 1000))} s</span>;
}

const DOING = {
  chat: 'Writing the answer', documents: 'Finding the answer in the file', vision: 'Looking at the picture',
  agents: 'Working through the job. This usually takes one to two minutes.',
};

export function Working({ job, dark }) {
  const reading = job.phase === 'reading';
  return (
    <article className="entry">
      <Asked text={job.text} files={job.files} />
      <div className="working">
        <Orb size={220} state={reading ? 'read' : 'think'} dark={dark} pace={16} />
        <p role="status">{job.phase === 'loading' ? 'Loading your local AI model' : reading ? 'Reading your files first' : DOING[job.mode]}</p>
        {job.phase === 'loading' && <div className="model-progress"><progress max="1" value={Math.max(0,Math.min(1,job.progress||0))}/><small>{job.text && job.phase === 'loading' ? job.loadText || 'Preparing model files…' : ''}</small></div>}
        <Seconds from={job.started} />
      </div>
      {job.partial && <div className="prose live-answer"><ReactMarkdown skipHtml components={{img:()=>null,a:({children})=><span>{children}</span>}}>{job.partial}</ReactMarkdown></div>}
    </article>
  );
}

function Asked({ text, files }) {
  return (
    <header className="asked">
      <h2 className={text.length > 160 ? 'long' : ''}>{text}</h2>
      {files?.length > 0 && <p>With {files.join(', ')}</p>}
    </header>
  );
}

export function Entry({ entry, onDownload, downloading, onChecked }) {
  const { answer, preview } = entry;
  return (
    <article className="entry">
      <Asked text={entry.text} files={entry.files} />
      <div className="prose">
        <ReactMarkdown skipHtml components={{
          img: ({ alt }) => <span>[Image: {alt || 'external content'}]</span>,
          a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
        }}>{answer.response}</ReactMarkdown>
      </div>
      {answer.artifacts?.length > 0 && (
        <section className="made">
          <h3>Files made</h3>
          <ul>
            {answer.artifacts.map((file, i) => (
              <li key={file.id || i}>
                <button disabled={preview || !file.id || Boolean(downloading)} onClick={() => onDownload(file)} aria-label={'Download ' + file.filename}>
                  <Plate name={file.filename} />
                  <span className="made-name">{(file.filename || 'Untitled file').replace(/_/g, ' ').replace(/\.[a-z0-9]+$/i, '')}</span>
                  <span className="made-foot"><span>{Number.isFinite(file.size_bytes) ? size(file.size_bytes) : ''}</span><span className="get"><Download size={16} aria-hidden="true" />{downloading === file.id ? 'Downloading' : 'Download'}</span></span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {answer.sources?.length > 0 && (
        <details className="found" open={answer.sources.length < 4}>
          <summary>{plural(answer.sources.length, 'source')}</summary>
          <ol>{answer.sources.map((s, i) => <li key={i}><strong>Page {s.page}</strong><p>{s.snippet}</p></li>)}</ol>
        </details>
      )}
      <Record entry={entry} onChecked={onChecked} />
    </article>
  );
}

/** How long the answer took, and whether a person has checked it. */
function Record({ entry, onChecked }) {
  const { answer, preview } = entry;
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(answer.response); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* the browser refused; the text can still be selected */ }
  }
  const ms = answer.duration_ms, status = { failed: 'Not finished', partial: 'Partly done' }[answer.status];
  return (
    <footer className="record" aria-label="Record of this answer">
      <p>
        {status && <strong className={answer.status === 'failed' ? 'bad' : ''}>{status}</strong>}
        {preview ? <span>Sample reply, no AI</span> : Number.isFinite(ms) && <span>{ms < 9950 ? (ms / 1000).toFixed(1) : Math.round(ms / 1000)} s</span>}
      </p>
      <div className="record-actions">
        <button className="soft" onClick={copy}>{copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copied ? 'Copied' : 'Copy'}</button>
        {entry.checked
          ? <button className="soft checked" onClick={() => onChecked(null)} title="Undo"><Check size={16} strokeWidth={2.6} aria-hidden="true" />Checked by you, {clock(entry.checked)}</button>
          : <button className="soft" onClick={() => onChecked(Date.now())}>Mark as checked</button>}
      </div>
    </footer>
  );
}

export function AddFiles({ picture, onClick, browserLocal }) {
  const Icon = picture ? ImageUp : FileUp;
  return (
    <button type="button" className="add" onClick={onClick}>
      <Icon size={22} strokeWidth={1.6} aria-hidden="true" />
      <span><strong>{picture ? 'Add a picture' : 'Add files'}</strong>{picture ? 'PNG, JPG, WebP or HEIC, up to 10 MB' : browserLocal ? 'Searchable PDFs and text files, up to 10 MB' : 'Documents, sheets, slides, code or scans, up to 25 MB each'}</span>
    </button>
  );
}

// Only these have real pages; the backend counts everything else as one.
const ready = item => (/\.(pdf|pptx)$/i.test(item.file.name) && Number.isFinite(item.record?.pages) ? plural(item.record.pages, 'page') : 'Ready');

export function FileRow({ item, choice, checked, onChoose, onRemove, onRetry }) {
  const name = item.file.name;
  return (
    <li className={'file ' + item.state + (checked ? ' chosen' : '')}>
      <label>
        <input type={choice} name={choice === 'radio' ? 'asking' : undefined} checked={checked} onChange={onChoose} aria-label={name} />
        <Plate name={name} />
        <span className="file-text"><span className="file-name" title={name}>{name}</span>
          <span className="quiet">{{ waiting: 'Waiting to be read', reading: 'Reading', ready: ready(item), failed: item.error }[item.state]}</span></span>
      </label>
      {item.state === 'failed' && <button className="icon-btn" onClick={onRetry} aria-label={'Read ' + name + ' again'} title="Try again"><RotateCw size={16} /></button>}
      <button className="icon-btn" onClick={onRemove} aria-label={'Remove ' + name} title="Remove"><X size={16} /></button>
    </li>
  );
}

export function Steps({ steps }) {
  return (
    <ol className="steps">
      {steps.map((step, i) => {
        const failed = step.status === 'failed';
        return (
          <li key={i} className={failed ? 'failed' : step.status === 'completed' ? 'done' : ''}>
            <i aria-hidden="true">{failed ? <X size={13} strokeWidth={2.6} /> : step.status === 'completed' ? <Check size={13} strokeWidth={2.6} /> : null}</i>
            <details>
              <summary>{step.name}{failed && <em>{i === steps.length - 1 ? 'Failed' : 'Sent back and redone'}</em>}</summary>
              {step.detail && <p>{step.detail}</p>}
            </details>
          </li>
        );
      })}
    </ol>
  );
}

export function Switch({ on, label, hint, onClick, disabled }) {
  return (
    <div className="switch-row">
      <div><strong>{label}</strong><p>{hint}</p></div>
      <button type="button" role="switch" aria-checked={on} aria-label={label} className="switch" onClick={onClick} disabled={disabled}><i /></button>
    </div>
  );
}
