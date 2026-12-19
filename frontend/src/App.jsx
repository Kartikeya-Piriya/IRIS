import React, {useEffect,useMemo,useRef,useState} from 'react';
import ReactMarkdown from 'react-markdown';
import {Activity,ArrowDown,ArrowLeft,ArrowRight,ArrowUp,BookOpen,Bot,Check,ChevronDown,ChevronRight,CircleAlert,Clock3,Command,Copy,Cpu,Download,FileText,FolderOpen,History,Image as ImageIcon,LockKeyhole,Menu,MessageSquare,Moon,PanelRight,Plus,RefreshCw,ScanEye,Settings,Shield,ShieldCheck,Square,Sun,Upload,WifiOff,Workflow,X} from 'lucide-react';
import {createApi,DEFAULT_BASE,normalizeBase,validateFile,DOCUMENT_ACCEPT,VISION_ACCEPT} from './api.js';
import {mockApi,mockModels} from './mock.js';

const PUBLIC_PREVIEW = import.meta.env.VITE_PUBLIC_PREVIEW === 'true';
const LOGO_URL = import.meta.env.BASE_URL + 'iris.svg';
const modes = [
  {id:'chat',label:'Conversation',icon:MessageSquare,desc:'Ask, reason and create',title:'Your intelligence, in your control.',subtitle:'Think through complex questions, write, and explore ideas with your selected model.',placeholder:'Ask IRIS anything...',suggestions:['Explain a complex topic simply','Help me plan a project','Draft a professional email']},
  {id:'documents',label:'Documents',icon:FileText,desc:'Grounded answers from files',title:'Bring your documents to life.',subtitle:'Index PDFs, spreadsheets, SOPs and scans. Ask questions grounded in the selected document.',placeholder:'Ask a question about your document...',suggestions:['Summarize the key points','What are the main findings?','Extract the action items']},
  {id:'vision',label:'Vision',icon:ScanEye,desc:'Understand images',title:'See more than pixels.',subtitle:'Attach an image and explore it using a compatible local multimodal model.',placeholder:'What would you like to know about this image?',suggestions:['Describe this image','Explain what is happening','Find the important details']},
  {id:'agents',label:'Agents',icon:Workflow,desc:'Plan and execute tasks',title:'Turn intent into action.',subtitle:'Give IRIS a goal and review the execution trace returned by your local agent.',placeholder:'Describe a task for your agent...',suggestions:['Create an action plan','Extract tasks from my document','Research this workspace context']}
];
const uid = () => globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
const newSession = (mode='chat') => ({id:uid(),title:'New '+(mode==='chat'?'conversation':mode),mode,messages:[],updated:Date.now()});
const humanSize = n => n < 1048576 ? Math.max(1,Math.round(n/1024))+' KB' : (n/1048576).toFixed(1)+' MB';
const modelCapability = {chat:'chat',documents:'documents',vision:'vision',agents:'agents'};
function I({component:Icon,size=18,...props}) { return <Icon size={size} strokeWidth={1.7} {...props}/> }
function Logo({small=false}) { return <div className={'brand '+(small?'small':'')}><img src={LOGO_URL} alt="" /><span>IRIS<small> SOVEREIGN</small></span></div> }
function Status({mock,health,connected}) {
  const state = mock?'preview':connected&&health?.model_ready?'ready':connected?'degraded':'offline';
  return <span className={'status-pill '+state}><span className="status-dot"/>{mock?'UI preview':state==='ready'?'Model ready':state==='degraded'?'Runtime unavailable':'Disconnected'}</span>
}
function App() {
 const first = useMemo(()=>newSession(),[]);
 const [sessions,setSessions]=useState([first]);
 const [activeId,setActiveId]=useState(first.id);
 const [mode,setMode]=useState('chat');
 const [dark,setDark]=useState(()=>window.localStorage.getItem('iris-theme')!=='light');
 const [mock,setMock]=useState(PUBLIC_PREVIEW);
 const [base,setBase]=useState(DEFAULT_BASE);
 const [baseDraft,setBaseDraft]=useState(DEFAULT_BASE);
 const [settingsError,setSettingsError]=useState('');
 const [health,setHealth]=useState(null);
 const [models,setModels]=useState([]);
 const [connected,setConnected]=useState(false);
 const [checking,setChecking]=useState(false);
 const [model,setModel]=useState('');
 const [draft,setDraft]=useState('');
 const [busy,setBusy]=useState(false);
 const [pending,setPending]=useState(null);
 const [error,setError]=useState('');
 const [pdf,setPdf]=useState(null);
 const [indexedDocs,setIndexedDocs]=useState([]);
 const [agentDocIds,setAgentDocIds]=useState([]);
 const [image,setImage]=useState(null);
 const [uploading,setUploading]=useState(false);
 const [outputFormat,setOutputFormat]=useState('');
 const [audit,setAudit]=useState(null);
 const [auditError,setAuditError]=useState('Audit evidence has not been retrieved.');
 const [auditLoading,setAuditLoading]=useState(false);
 const [downloadId,setDownloadId]=useState('');
 const [showSidebar,setShowSidebar]=useState(false);
 const [showContext,setShowContext]=useState(true);
 const [copied,setCopied]=useState('');
 const [refresh,setRefresh]=useState(0);
 const taskAbort=useRef(null), uploadAbort=useRef(null), inputRef=useRef(null), scrollRef=useRef(null), fileInput=useRef(null);
 const imageUrl = useObjectUrl(image?.file);
 const pdfUrl = useObjectUrl(pdf?.file);
 const pdfIsPdf = /\.pdf$/i.test(pdf?.file?.name||'');
 const pdfIsImage = /\.(png|jpe?g)$/i.test(pdf?.file?.name||'');
 const api=useMemo(()=>mock?mockApi:createApi(base),[mock,base]);
 const current=sessions.find(s=>s.id===activeId)||first;
 const currentMode=modes.find(m=>m.id===mode)||modes[0];
 const eligibleModels=(mock?mockModels:models).filter(m=>m.ready && m.capabilities?.includes(modelCapability[mode==='settings'?'chat':mode]));
 const selected=eligibleModels.find(m=>m.id===model);
 const canRun=!!selected && (mock || (connected&&health?.model_ready));
 const lastAssistant=[...current.messages].reverse().find(m=>m.role==='assistant');
 const trace=mode==='agents'?lastAssistant?.steps||[]:[];
 useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light';window.localStorage.setItem('iris-theme',dark?'dark':'light')},[dark]);
 useEffect(()=>{
  const controller=new AbortController(); let active=true;
  async function poll() {
   setChecking(true);
   try {
    const h=await api.health(controller.signal);
    if(!active) return;
    setHealth(h);setConnected(!mock);
    const m=await api.models(controller.signal);
    if(active)setModels(Array.isArray(m.models)?m.models:[]);
   } catch(e){if(active){setHealth(null);setConnected(false);setModels([]);}}
   finally {if(active)setChecking(false);}
  }
  poll(); const interval=setInterval(poll,15000);
  return ()=>{active=false;controller.abort();clearInterval(interval);};
 },[api,mock,refresh]);
 useEffect(()=>{
  if(!eligibleModels.some(m=>m.id===model))setModel(eligibleModels[0]?.id||'');
 },[mode,models,mock,model]);
 useEffect(()=>{scrollRef.current?.scrollIntoView({block:'end',behavior:busy?'auto':'smooth'})},[current.messages.length,pending,busy]);
 useEffect(()=>()=>{taskAbort.current?.abort();uploadAbort.current?.abort()},[]);
 useEffect(()=>{
  const key=e=>{if((e.metaKey||e.ctrlKey)&&e.key==='k'){e.preventDefault();inputRef.current?.focus()}};
  window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);
 },[]);
 function selectMode(next) {
  if(busy||uploading)return;
  setError('');setDraft('');setShowSidebar(false);
  if(next==='settings'){setMode(next);setBaseDraft(base);return;}
  if(next===mode)return;
  const existing=sessions.find(s=>s.mode===next);
  if(existing){setActiveId(existing.id);setMode(next)}else startSession(next);
 }
 function startSession(next=mode==='settings'?'chat':mode) {
  if(busy||uploading)return;
  const s=newSession(next);setSessions(x=>[s,...x]);setMode(next);setActiveId(s.id);setDraft('');setError('');setShowSidebar(false);
 }
 function activateSession(s){if(busy||uploading)return;setActiveId(s.id);setMode(s.mode);setError('');setDraft('');setShowSidebar(false)}
 function removeSession(id) {
  if(busy||uploading)return;
  const remaining=sessions.filter(s=>s.id!==id);
  if(!remaining.length){const s=newSession();setSessions([s]);setActiveId(s.id);setMode(s.mode);}
  else {setSessions(remaining);if(activeId===id){setActiveId(remaining[0].id);setMode(remaining[0].mode);}}
 }
 function changeMock(value) {
  if(PUBLIC_PREVIEW||busy||uploading||value===mock)return;
  // Keep fixture history separate from genuine inference.
  setMock(value);setConnected(false);setHealth(null);setModels([]);setModel('');setPdf(null);setIndexedDocs([]);setAgentDocIds([]);setImage(null);setError('');
  const s=newSession(mode==='settings'?'chat':mode);
  setSessions([s]);setActiveId(s.id);setDraft('');setSettingsError('');
 }
 function saveBase(event) {
  event.preventDefault();if(PUBLIC_PREVIEW)return;try{
   const value=normalizeBase(baseDraft);if(value!==base){const s=newSession();setSessions([s]);setActiveId(s.id);setDraft('');setPdf(null);setIndexedDocs([]);setAgentDocIds([]);setImage(null);}setBase(value);setBaseDraft(value);setConnected(false);setHealth(null);setModels([]);setSettingsError('');setRefresh(x=>x+1);
  }catch(e){setSettingsError(e.message)}
 }
 function chooseFile(file,kind=mode){
  if(busy||uploading)return;
  const type=kind==='vision'?'vision':'documents'; const problem=validateFile(file,type);
  if(problem){setError(problem);return;}
  setError('');
  if(type==='documents')setPdf({file,record:null});else setImage({file});
 }
 async function uploadPdf(){
  if(!pdf?.file||uploading||busy||pdf.record)return;
  if(indexedDocs.length>=20){setError('Remove a document from the workspace before indexing another (20 maximum).');return;}
  if(!mock&&!connected){setError('Connect the FastAPI backend before indexing a document.');return;}
  const controller=new AbortController();uploadAbort.current=controller;setUploading(true);setError('');
  try {
   const record=await api.upload(pdf.file,controller.signal);
   if(record.status!=='ready'||!record.document_id)throw new Error('Backend has not returned a ready document. Try again.');
   const indexed={file:pdf.file,record};
   setPdf(indexed);setIndexedDocs(old=>[...old,indexed]);setAgentDocIds(old=>[...new Set([...old,record.document_id])]);
  }catch(e){setError(controller.signal.aborted?'Upload cancelled.':e.message||'Could not index document.');}
  finally{setUploading(false);uploadAbort.current=null;}
 }
 function removeIndexed(id){
  if(busy||uploading)return;
  setIndexedDocs(old=>old.filter(d=>d.record.document_id!==id));
  setAgentDocIds(old=>old.filter(x=>x!==id));
  if(pdf?.record?.document_id===id)setPdf(null);
 }
 function toggleAgentDoc(id){
  setAgentDocIds(ids=>ids.includes(id)?ids.filter(x=>x!==id):[...ids,id]);
 }
 async function submit(event){
  event?.preventDefault?.();const prompt=draft.trim();
  if(!prompt||busy||uploading)return;
  if(!canRun){setError('Select a compatible ready model. Check the backend connection in Settings.');return;}
  if(mode==='documents'&&!pdf?.record){setError('Upload and index a document first.');return;}
  if(mode==='vision'&&!image?.file){setError('Attach an image first.');return;}
  setPending(prompt);setBusy(true);setError('');
  const controller=new AbortController(); taskAbort.current=controller;
  try{
   const signal=controller.signal;
   let result;
   if(mode==='chat')result=await api.chat(prompt,model,current.messages.filter(m=>!m.fixture).map(m=>({role:m.role,content:m.content})),signal);
   if(mode==='documents')result=await api.query(pdf.record.document_id,prompt,model,signal);
   if(mode==='vision')result=await api.analyze(image.file,prompt,model,signal);
   if(mode==='agents')result=await api.runAgent(prompt,model,agentDocIds,signal,outputFormat||undefined);
   if(typeof result?.response!=='string')throw new Error('Backend response is missing the response field.');
   const user={id:uid(),role:'user',content:prompt,fixture:mock,attachment:mode==='documents'?pdf.file.name:mode==='vision'?image.file.name:mode==='agents'&&agentDocIds.length?agentDocIds.length+' indexed document'+(agentDocIds.length===1?'':'s'):undefined};
   const assistant={id:uid(),role:'assistant',content:result.response,fixture:mock,model:result.model||model,sources:result.sources,steps:result.steps,artifacts:result.artifacts,status:result.status,duration:result.duration_ms};
   setSessions(old=>old.map(s=>s.id===activeId?{...s,title:s.messages.length?s.title:prompt.slice(0,48),updated:Date.now(),messages:[...s.messages,user,assistant]}:s));
   setDraft('');
  }catch(e){setError(controller.signal.aborted?'Request cancelled. Backend execution may continue.':e.message||'Request failed.');}
  finally{setPending(null);setBusy(false);taskAbort.current=null;}
 }
 async function copy(message){try{await navigator.clipboard.writeText(message.content);setCopied(message.id);setTimeout(()=>setCopied(''),1400);}catch{setError('Clipboard access is unavailable.')}}
 async function refreshAudit(){
  if(mock){setAudit(null);setAuditError('Audit evidence is unavailable in preview mode.');return;}
  setAuditLoading(true);setAuditError('');
  try{const result=await api.audit();if(!result||typeof result!=='object')throw new Error('Invalid audit response.');setAudit(result)}
  catch(e){setAudit(null);setAuditError(e.message||'Audit endpoint unavailable.')}
  finally{setAuditLoading(false)}
 }
 useEffect(()=>{if(mode==='settings'){refreshAudit()}else{setAudit(null);setAuditError('Audit evidence has not been retrieved.')}},[mode,api,refresh]);
 async function downloadArtifact(artifact){
  if(mock||downloadId||!artifact?.id)return;
  setDownloadId(artifact.id);setError('');
  try{
   const blob=await api.artifact(artifact.id);
   const url=URL.createObjectURL(blob);const anchor=document.createElement('a');anchor.href=url;anchor.download=(artifact.filename||'iris-deliverable').replace(/[\\/]/g,'_');document.body.appendChild(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  }catch(e){setError(e.message||'Download failed.')}finally{setDownloadId('')}
 }
 const backendLabel=base||'Same origin';
 const isAttached=mode==='documents'?pdf:mode==='vision'?image:null;
 const sidePanel=mode==='documents'||mode==='vision'||mode==='agents';
 return <div className="app">
  {showSidebar&&<div className="mobile-overlay" onClick={()=>setShowSidebar(false)}/>}
  <aside className={'sidebar '+(showSidebar?'open':'')}>
   <div className="sidebar-brand"><Logo/><button className="icon-btn mobile-close" onClick={()=>setShowSidebar(false)} aria-label="Close sidebar"><I component={X}/></button></div>
   <button className="new-btn" onClick={()=>startSession()} disabled={busy||uploading}><I component={Plus}/><span>New session</span><span className="shortcut">+</span></button>
   <div className="side-label">WORKSPACE</div>
   <nav className="nav">{modes.map(m=><button key={m.id} disabled={busy||uploading} onClick={()=>selectMode(m.id)} className={'nav-btn '+(mode===m.id?'active':'')}><I component={m.icon}/><span>{m.label}</span>{mode===m.id&&<span className="nav-indicator"/>}</button>)}</nav>
   <div className="history-head"><span className="side-label">RECENT SESSIONS</span><I component={History} size={15}/></div>
   <div className="history">{sessions.map(s=><div key={s.id} className={'history-row '+(s.id===activeId&&mode!=='settings'?'selected':'')}><button title={s.title} disabled={busy||uploading} onClick={()=>activateSession(s)}><I component={modes.find(m=>m.id===s.mode)?.icon||MessageSquare} size={15}/><span>{s.title}</span></button><button className="delete-session" aria-label={'Delete '+s.title} disabled={busy||uploading} onClick={()=>removeSession(s.id)}><I component={X} size={13}/></button></div>)}</div>
   <div className="sidebar-bottom">
    <div className="side-status"><div className="status-icon"><I component={ShieldCheck} size={19}/></div><div><strong>{mock?'Preview workspace':'Sovereign workspace'}</strong><span>{mock?'No inference':health?.local&&connected?'On-prem runtime reported':'Runtime status unverified'}</span></div></div>
    <button className={'nav-btn '+(mode==='settings'?'active':'')} onClick={()=>selectMode('settings')} disabled={busy||uploading}><I component={Settings}/><span>Settings & privacy</span></button>
    <div className="side-footer"><span>IRIS · CH-19</span><span>v1.0</span></div>
   </div>
  </aside>
  <main className="workspace">
   <header className="topbar">
    <div className="top-left"><button className="icon-btn mobile-toggle" aria-label="Open sidebar" onClick={()=>setShowSidebar(true)}><I component={Menu}/></button><span className="breadcrumb">Workspace <I component={ChevronRight} size={14}/></span><strong>{mode==='settings'?'Settings':currentMode.label}</strong></div>
    <div className="top-right">
      {mode!=='settings'&&<div className="model-select"><I component={Cpu} size={17}/><select aria-label="Select model" value={model} disabled={busy||uploading} onChange={e=>setModel(e.target.value)}>{!eligibleModels.length&&<option value="">No ready model</option>}{eligibleModels.map(m=><option key={m.id} value={m.id}>{m.name||m.id}</option>)}</select><I component={ChevronDown} size={14}/></div>}
      <Status mock={mock} health={health} connected={connected}/>
      <button className="icon-btn" title={dark?'Light mode':'Dark mode'} aria-label="Toggle theme" onClick={()=>setDark(d=>!d)}><I component={dark?Sun:Moon} size={19}/></button>
      {sidePanel&&<button className={'icon-btn context-toggle '+(showContext?'on':'')} aria-label="Toggle context panel" title="Toggle context panel" onClick={()=>setShowContext(v=>!v)}><I component={PanelRight}/></button>}
    </div>
   </header>
   {mock&&<div className="preview-banner"><I component={CircleAlert} size={16}/><span>{PUBLIC_PREVIEW?'Public UI preview · fixed fixtures only; no local model connected, no inference or file analysis.':'UI preview mode · fixed fixtures, no AI inference or file analysis.'}</span>{!PUBLIC_PREVIEW&&<button disabled={busy||uploading} onClick={()=>changeMock(false)}>Return to live mode <I component={ArrowRight} size={14}/></button>}</div>}
   {mode==='settings'?<div className="settings-page">
    <div className="settings-inner"><p className="eyebrow">WORKSPACE CONTROL</p><h1>Settings & privacy</h1><p className="muted">Manage the model connection and inspect the actual privacy boundary.</p>
    <section className="settings-card"><div className="section-heading"><div className="section-icon"><I component={Cpu}/></div><div><h2>Local model runtime</h2><p>Connect to the FastAPI service and discover installed models.</p></div><Status mock={mock} health={health} connected={connected}/></div>
      {PUBLIC_PREVIEW?<p className="privacy-note">This public site is a UI preview only. To use IRIS with a real local model, run the source code on your own computer. No prompts or documents are submitted to a backend here.</p>:<form onSubmit={saveBase} className="endpoint-form"><label htmlFor="endpoint">Backend base URL (changing it clears session data)</label><div><input id="endpoint" autoComplete="off" placeholder="http://localhost:8000" value={baseDraft} onChange={e=>setBaseDraft(e.target.value)} disabled={busy}/><button className="primary-btn" type="submit">Connect</button></div></form>}
      {settingsError&&<p className="error-inline">{settingsError}</p>}
      <div className="runtime-meta"><span>Runtime <strong>{health?.runtime||'Unknown'}</strong></span><span>API <strong>{mock?'Fixture':connected?'Reachable':'Unreachable'}</strong></span><span>Model <strong>{health?.model_ready?'Ready':'Unavailable'}</strong></span><button className="text-btn" onClick={()=>setRefresh(x=>x+1)} disabled={checking}><I component={RefreshCw} size={15} className={checking?'spin':''}/> Refresh</button></div>
      <div className="model-list">{(mock?mockModels:models).length?(mock?mockModels:models).map(m=><div key={m.id} className="model-row"><I component={Cpu}/><div><strong>{m.name||m.id}</strong><small>{m.id} · {m.capabilities?.join(', ')||'Unknown capabilities'}</small></div><span className={'mini-tag '+(m.ready?'green':'')}>{mock?'Fixture':m.ready?'Ready':'Unavailable'}</span></div>):<p className="muted">No models reported. Check the backend and model runtime.</p>}</div>
    </section>
    <section className="settings-card"><div className="section-heading"><div className="section-icon"><I component={Shield}/></div><div><h2>Privacy boundary</h2><p>Know where requests and attachments are sent.</p></div></div>
      <div className="privacy-grid"><Info title="Inference destination" value={mock?'None · preview':backendLabel} icon={Cpu}/><Info title="Data locality" value={mock?'No inference':connected&&health?.local===true?'Backend reports on-prem':'Unverified'} icon={LockKeyhole}/><Info title="Chat history" value="Session memory only" icon={History}/><Info title="Network fallback" value="Disabled in frontend" icon={ShieldCheck}/></div>
      <p className="privacy-note">In live mode, messages and selected uploads are sent to the configured backend. Its retention, encryption, authentication and actual model routing must be verified separately. Never submit confidential data to an untrusted endpoint.</p>
    </section>
    <section className="settings-card"><div className="section-heading"><div className="section-icon"><I component={Activity}/></div><div><h2>Network audit evidence</h2><p>Inspect observed traffic and local execution scope.</p></div><button className="text-btn" onClick={refreshAudit} disabled={auditLoading}><I component={RefreshCw} className={auditLoading?'spin':''} size={15}/> Refresh</button></div>
      {audit?<><div className="privacy-grid"><Info title="Outbound requests observed" value={audit.observed_outbound_requests==null?'Unavailable':String(audit.observed_outbound_requests)} icon={Activity}/><Info title="Blocked outbound attempts" value={audit.blocked_outbound_requests==null?'Unavailable':String(audit.blocked_outbound_requests)} icon={Shield}/><Info title="Evidence scope" value={audit.scope||'Unspecified'} icon={ScanEye}/><Info title="Verification" value={audit.verified===true&&audit.observed_outbound_requests===0?'Backend reports verified':'Unverified'} icon={ShieldCheck}/></div><p className="privacy-note">Source: {audit.source||'Unspecified'}. {audit.limitations||'Independently verify monitoring scope and enforcement.'}</p>{Array.isArray(audit.events)&&audit.events.length>0&&<div className="audit-events">{audit.events.slice(0,20).map((e,i)=><div className="audit-event" key={i}><span className="mini-tag">{e.disposition||'unknown'}</span><div><strong>{e.action||'Network event'}</strong><small>{e.destination||'Unknown destination'} · {e.timestamp||''}</small></div></div>)}</div>}</>:<p className="privacy-note">{auditLoading?'Retrieving audit evidence…':auditError} No air-gap claim is made without verified network evidence.</p>}</section>
    <section className="settings-card"><div className="section-heading"><div className="section-icon"><I component={Settings}/></div><div><h2>Interface preferences</h2><p>Appearance and explicit design-preview mode.</p></div></div>
     <div className="setting-row"><div><strong>Dark appearance</strong><p>Save your theme locally on this device.</p></div><Toggle enabled={dark} label="Dark appearance" onClick={()=>setDark(d=>!d)}/></div>
     <div className="setting-row"><div><strong>UI preview mode</strong><p>{PUBLIC_PREVIEW?'The hosted site is locked to labeled interface fixtures.':'Use labeled fixed fixtures. Switching clears the current session history and attachments.'}</p></div><Toggle enabled={mock} label="UI preview mode" disabled={PUBLIC_PREVIEW||busy||uploading} onClick={()=>changeMock(!mock)}/></div>
    </section></div>
   </div>:<div className="workbench">
    <section className="conversation">
     <div className="conversation-scroll">
     {!current.messages.length&&!pending?<div className="welcome">
       <div className="welcome-mark"><img src={LOGO_URL} alt="IRIS"/><span className="mark-orbit one"/><span className="mark-orbit two"/></div>
       <div className="welcome-copy"><div className="eyebrow"><span className="eyebrow-dot"/> {currentMode.label.toUpperCase()} WORKSPACE</div><h1>{currentMode.title}</h1><p>{currentMode.subtitle}</p></div>
       <div className="feature-grid">{modes.filter(m=>m.id!==mode).map(m=><button className="feature-card" key={m.id} onClick={()=>selectMode(m.id)}><div className="feature-icon"><I component={m.icon} size={21}/></div><div><strong>{m.label}</strong><span>{m.desc}</span></div><I component={ArrowRight} size={16} className="feature-arrow"/></button>)}</div>
       {!mock&&!canRun&&<div className="connect-note"><I component={WifiOff} size={17}/><div><strong>No compatible local model connected</strong><span>Connect the backend in Settings, or use labeled UI preview.</span></div><button onClick={()=>selectMode('settings')}>Configure <I component={ArrowRight} size={14}/></button></div>}
     </div>:<div className="messages">
      {current.messages.map(m=><Message key={m.id} item={m} onCopy={()=>copy(m)} copied={copied===m.id} onDownload={downloadArtifact} downloading={downloadId}/>)}
      {pending&&<><Message item={{role:'user',content:pending,id:'pending'}}/><div className="message assistant"><div className="avatar"><img src={LOGO_URL} alt=""/></div><div className="message-body"><div className="message-meta"><strong>IRIS</strong><span>{mock?'Preview fixture':'Waiting for '+(selected?.name||model)}</span></div><div className="thinking"><span/><span/><span/> <p>{mode==='agents'?'Agent request running…':'Processing request…'}</p></div></div></div></>}
     </div>}
     <div ref={scrollRef}/>
     </div>
     <div className="composer-wrap">
      <div className="composer-inner">
       {error&&<div role="alert" className="error-banner"><I component={CircleAlert}/><span>{error}</span><button className="icon-btn" onClick={()=>setError('')} aria-label="Dismiss error"><I component={X} size={16}/></button></div>}
       {!current.messages.length&&!busy&&<div className="suggestions">{currentMode.suggestions.map(s=><button key={s} onClick={()=>{setDraft(s);inputRef.current?.focus()}}>{s}<I component={ArrowRight} size={13}/></button>)}</div>}
       <form onSubmit={submit} className="composer">
        {isAttached&&<div className="attachment-chip"><I component={mode==='documents'?FileText:ImageIcon} size={16}/><span>{isAttached.file.name}</span><span className="muted">{mode==='documents'?(isAttached.record?(mock?'Fixture':'Indexed'):'Not indexed'):'Preview'}</span><button type="button" disabled={busy||uploading} onClick={()=>mode==='documents'?setPdf(null):setImage(null)} aria-label="Remove attachment"><I component={X} size={13}/></button></div>}
        <textarea ref={inputRef} aria-label="Message" value={draft} rows={2} disabled={busy} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit();}}} placeholder={currentMode.placeholder}/>
        <div className="composer-actions"><div className="composer-tools">
          <input ref={fileInput} className="sr-only" type="file" accept={mode==='vision'?VISION_ACCEPT:DOCUMENT_ACCEPT} onChange={e=>{if(e.target.files?.[0])chooseFile(e.target.files[0]);e.target.value=''}}/>
          {(mode==='documents'||mode==='vision')?<button type="button" className="tool-btn" disabled={busy||uploading} onClick={()=>fileInput.current?.click()}><I component={Upload} size={16}/> Attach {mode==='documents'?'document':'image'}</button>:<button type="button" className="tool-btn" onClick={()=>selectMode('documents')} disabled={busy}><I component={Plus} size={16}/> Add context</button>}
          <span className="tool-divider"/><span className="composer-mode"><I component={currentMode.icon} size={15}/> {currentMode.label}</span>
        </div>
        {busy?<button type="button" className="send-button stop" onClick={()=>taskAbort.current?.abort(new Error('Cancelled'))} title="Cancel request" aria-label="Cancel request"><I component={Square} size={16}/></button>:<button className="send-button" type="submit" disabled={!draft.trim()||uploading} title="Send" aria-label="Send message"><I component={ArrowUp} size={22}/></button>}
        </div>
       </form>
       <div className="composer-foot"><span><I component={LockKeyhole} size={12}/> {mock?'Preview only':connected&&health?.local?'On-prem runtime reported':'Verify runtime before sharing private data'}</span><span>Enter to send · Shift + Enter for newline</span></div>
      </div>
     </div>
    </section>
    {sidePanel&&showContext&&<aside className="context-panel">
      <div className="context-heading"><div><span className="eyebrow">CONTEXT</span><h2>{mode==='documents'?'Document library':mode==='vision'?'Image workspace':'Execution trace'}</h2></div><button className="icon-btn" aria-label="Close context" onClick={()=>setShowContext(false)}><I component={X} size={17}/></button></div>
      {mode==='documents'&&<>
       <DropZone type="document" disabled={busy||uploading} description="PDF, DOCX, XLSX, CSV, TXT, MD, PNG, JPG · 25 MB" onClick={()=>fileInput.current?.click()} onDrop={f=>chooseFile(f,'documents')}/>
       {pdf&&<div className="asset-card"><div className="asset-title"><div className="section-icon"><I component={FileText}/></div><div><strong>{pdf.file.name}</strong><span>{humanSize(pdf.file.size)}</span></div><button className="icon-btn" aria-label="Clear selected document" disabled={busy||uploading} onClick={()=>setPdf(null)}><I component={X} size={16}/></button></div>
       {pdfUrl&&pdfIsPdf&&<object className="pdf-preview" data={pdfUrl+'#toolbar=0&navpanes=0'} type="application/pdf" aria-label="PDF preview"><a href={pdfUrl} target="_blank" rel="noreferrer">Open PDF preview</a></object>}
       {pdfUrl&&pdfIsImage&&<img className="image-preview" src={pdfUrl} alt="Selected document scan"/>}
       {pdfUrl&&!pdfIsPdf&&!pdfIsImage&&<p className="file-preview-note">File selected. Indexing extracts its readable content; inline preview is available for PDFs and images.</p>}
       {pdf.record?<div className="index-info"><span className="mini-tag green"><I component={Check} size={14}/>{mock?'Fixture ready':'Indexed'}</span><span>{pdf.record.pages??'—'} pages · {pdf.record.chunks??'—'} chunks</span></div>:<button className="primary-btn full" onClick={uploadPdf} disabled={uploading||busy}>{uploading?<><I component={RefreshCw} className="spin" size={16}/> Indexing…</>:<><I component={Upload} size={16}/> Upload & index</>}</button>}
       {uploading&&<button className="text-btn full" onClick={()=>uploadAbort.current?.abort(new Error('Cancelled'))}>Cancel upload</button>}</div>}
       {indexedDocs.length>0&&<div className="context-info"><I component={FolderOpen}/><strong>Indexed files ({indexedDocs.length})</strong><div className="indexed-list">{indexedDocs.map(d=><div key={d.record.document_id} className={'indexed-row '+(pdf?.record?.document_id===d.record.document_id?'selected':'')}><button type="button" className="indexed-name" disabled={busy||uploading} title={d.file.name} onClick={()=>setPdf(d)}><I component={FileText} size={15}/><span>{d.file.name}</span></button><button type="button" className="icon-btn" aria-label={'Remove indexed '+d.file.name} disabled={busy||uploading} onClick={()=>removeIndexed(d.record.document_id)}><I component={X} size={13}/></button></div>)}</div><p>Removing a file here detaches it from this workspace; backend storage is unchanged.</p></div>}
       <div className="context-info"><I component={BookOpen}/><strong>Grounded retrieval</strong><p>Page references appear below the answer when the backend returns sources.</p></div>
      </>}
      {mode==='vision'&&<>
       <DropZone type="image" disabled={busy} description="PNG, JPG up to 10 MB" onClick={()=>fileInput.current?.click()} onDrop={f=>chooseFile(f,'vision')}/>
       {image&&<div className="asset-card"><div className="asset-title"><div className="section-icon"><I component={ImageIcon}/></div><div><strong>{image.file.name}</strong><span>{humanSize(image.file.size)}</span></div><button className="icon-btn" aria-label="Remove image" disabled={busy} onClick={()=>setImage(null)}><I component={X} size={16}/></button></div>{imageUrl&&<img className="image-preview" src={imageUrl} alt="Selected image"/>}</div>}
       <div className="context-info"><I component={ScanEye}/><strong>Multimodal model required</strong><p>Only models reported as vision-capable appear in the model selector.</p></div>
      </>}
      {mode==='agents'&&<>
       <div className="agent-status"><div className="section-icon"><I component={Activity}/></div><div><strong>{busy?'Request in progress':trace.length?'Trace received':'Awaiting task'}</strong><span>{busy?'Backend is executing the request':lastAssistant?.status||'No actions executed'}</span></div></div>
       {busy&&<div className="progress-line"><i/></div>}
       <div className="trace-list">{trace.map((step,i)=><div className="trace-step" key={i}><span className={'trace-dot '+step.status}>{step.status==='completed'?<I component={Check} size={13}/>:step.status==='failed'?<I component={X} size={13}/>:<I component={Clock3} size={13}/>}</span><div><strong>{step.name}</strong><span className="step-status">{step.status}</span><p>{step.detail}</p></div></div>)}</div>
       {!trace.length&&!busy&&<div className="context-info"><I component={Workflow}/><strong>Real execution trace</strong><p>Steps will appear here when the backend returns its actual execution results.</p></div>}
       <div className="context-info"><I component={FolderOpen}/><strong>Deliverable format</strong><p>Request a concrete output file. The backend must generate the selected format.</p><select aria-label="Agent deliverable format" className="format-select" value={outputFormat} onChange={e=>setOutputFormat(e.target.value)} disabled={busy}><option value="">Automatic / backend decides</option><option value="docx">Word document (.docx)</option><option value="pptx">PowerPoint (.pptx)</option><option value="xlsx">Excel workbook (.xlsx)</option><option value="code">Code (sandbox required)</option><option value="text">Text</option></select></div>
       <div className="context-info"><I component={FileText}/><strong>Document context ({agentDocIds.length} selected)</strong>{indexedDocs.length?<div className="indexed-list">{indexedDocs.map(d=><label className="indexed-check" key={d.record.document_id}><input type="checkbox" checked={agentDocIds.includes(d.record.document_id)} disabled={busy} onChange={()=>toggleAgentDoc(d.record.document_id)}/><span title={d.file.name}>{d.file.name}</span></label>)}</div>:<p>No indexed documents. Add an SOP, spreadsheet or scan to give the agent context.</p>}<button className="text-btn" onClick={()=>selectMode('documents')} disabled={busy}>Open documents <I component={ArrowRight} size={14}/></button></div>
      </>}
      <div className="context-bottom"><I component={Shield} size={15}/><span>{mock?'No data processing in preview.':'Files are sent only on explicit upload or analysis.'}</span></div>
    </aside>}
   </div>}
  </main>
 </div>;
}
function useObjectUrl(file){const[url,setUrl]=useState('');useEffect(()=>{if(!file){setUrl('');return;}const u=URL.createObjectURL(file);setUrl(u);return()=>URL.revokeObjectURL(u)},[file]);return url}
function Info({title,value,icon}){return <div className="info-tile"><I component={icon}/><span>{title}</span><strong title={value}>{value}</strong></div>}
function Toggle({enabled,label,onClick,disabled}){return <button type="button" role="switch" aria-checked={enabled} aria-label={label} className={'toggle '+(enabled?'checked':'')} onClick={onClick} disabled={disabled}><span/></button>}
function DropZone({type,description,onClick,onDrop,disabled}){const [over,setOver]=useState(false);return <button type="button" disabled={disabled} className={'drop-zone '+(over?'over':'')} onClick={onClick} onDragOver={e=>{e.preventDefault();if(!disabled)setOver(true)}} onDragLeave={()=>setOver(false)} onDrop={e=>{e.preventDefault();setOver(false);if(!disabled&&e.dataTransfer.files[0])onDrop(e.dataTransfer.files[0]);}}><div className="drop-icon"><I component={Upload} size={21}/></div><strong>Drop {type} here, or browse</strong><span>{description}</span></button>}
function Message({item,onCopy,copied,onDownload,downloading}){
 const user=item.role==='user';
 return <div className={'message '+(user?'user':'assistant')}><div className="avatar">{user?<span>Y</span>:<img src={LOGO_URL} alt=""/>}</div><div className="message-body"><div className="message-meta"><strong>{user?'You':'IRIS'}</strong>{!user&&<><span>{item.fixture?'UI preview fixture':item.model}</span>{Number.isFinite(item.duration)&&<span>· {(item.duration/1000).toFixed(2)}s</span>}{item.status&&<span>· {item.status}</span>}</>}</div>
 {item.attachment&&<div className="message-file"><I component={FileText} size={14}/>{item.attachment}</div>}
 {user?<div className="user-content">{item.content}</div>:<div className="markdown"><ReactMarkdown skipHtml components={{img:({alt})=><span>[Image: {alt||'external content'}]</span>,a:({href,children})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{item.content}</ReactMarkdown></div>}
 {!user&&Array.isArray(item.sources)&&item.sources.length>0&&<div className="sources"><strong><I component={BookOpen} size={15}/> Retrieved sources</strong>{item.sources.map((s,i)=><div key={i}><span>Page {s.page}</span><p>{s.snippet}</p></div>)}</div>}
 {!user&&Array.isArray(item.artifacts)&&item.artifacts.length>0&&<div className="artifact-list"><strong className="artifact-heading"><I component={FolderOpen} size={16}/> Generated deliverables</strong>{item.artifacts.map((artifact,i)=><button className="artifact-row" key={artifact.id||i} disabled={item.fixture||!artifact.id||Boolean(downloading)} onClick={()=>onDownload?.(artifact)}><div className="section-icon"><I component={FileText}/></div><div><strong>{artifact.filename||'Deliverable'}</strong><span>{Number.isFinite(artifact.size_bytes)?humanSize(artifact.size_bytes):'Download file'}</span></div><I component={downloading===artifact.id?RefreshCw:Download} size={17} className={downloading===artifact.id?'spin':''}/></button>)}</div>}
 {!user&&<div className="message-actions"><button className="text-btn" onClick={onCopy}><I component={copied?Check:Copy} size={15}/>{copied?'Copied':'Copy'}</button></div>}
 </div></div>
}
export default App;
