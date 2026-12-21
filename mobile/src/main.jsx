import React,{useState,useRef,useEffect} from 'react';
import {createRoot} from 'react-dom/client';
import {ArrowUp,ArrowLeft,Download,FileText,MessageSquare,Plus,Square,X,ShieldCheck,RefreshCw,WifiOff,Menu} from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import '@fontsource-variable/instrument-sans';
import {MODELS,SYSTEM} from './model';
import {retrieve,makePrompt} from './retrieval';
import {readDocument} from './documents';
import './styles.css';
const base=import.meta.env.BASE_URL;
const limit=(s,n)=>s.length>n?s.slice(-n):s;
const uid=()=>globalThis.crypto?.randomUUID?.()||String(Date.now()+Math.random());
function App(){
 const [model,setModel]=useState(MODELS[0].id),[state,setState]=useState('idle'),[progress,setProgress]=useState({progress:0,text:''}),[error,setError]=useState(''),[messages,setMessages]=useState([]),[draft,setDraft]=useState(''),[docs,setDocs]=useState([]),[mode,setMode]=useState('chat'),[reading,setReading]=useState(false),[generating,setGenerating]=useState(false),[online,setOnline]=useState(navigator.onLine),[installEvent,setInstallEvent]=useState(null),[showHelp,setShowHelp]=useState(false),[cached,setCached]=useState(false);
 const engine=useRef(null),worker=useRef(null),run=useRef(0),fileRef=useRef(null),end=useRef(null);
 const busy=state==='loading'||generating||reading;
 const modelInfo=MODELS.find(x=>x.id===model);
 useEffect(()=>{
  const net=()=>setOnline(navigator.onLine),installed=e=>{e.preventDefault();setInstallEvent(e)},ready=()=>setCached(true);
  window.addEventListener('online',net);window.addEventListener('offline',net);window.addEventListener('beforeinstallprompt',installed);
  if('serviceWorker'in navigator && import.meta.env.PROD){
   navigator.serviceWorker.register(base+'sw.js',{scope:base}).then(()=>navigator.serviceWorker.ready).then(ready).catch(()=>{});
  }
  return()=>{window.removeEventListener('online',net);window.removeEventListener('offline',net);window.removeEventListener('beforeinstallprompt',installed);worker.current?.terminate()};
 },[]);
 useEffect(()=>end.current?.scrollIntoView({block:'end',behavior:generating?'auto':'smooth'}),[messages,generating]);
 async function load(){
  const ticket=++run.current;setState('loading');setError('');setProgress({progress:0,text:'Checking device compatibility…'});
  let w;
  try{
   if(!navigator.gpu)throw Error('WebGPU is unavailable. Open this link in an updated Google Chrome on a supported Android phone.');
   if(!await navigator.gpu.requestAdapter())throw Error('No usable WebGPU adapter was found. Try Chrome and check device support.');
   if(navigator.storage?.persist)navigator.storage.persist().catch(()=>{});
   const {CreateWebWorkerMLCEngine}=await import('@mlc-ai/web-llm');
   if(ticket!==run.current)return;
   w=new Worker(new URL('./model.worker.js',import.meta.url),{type:'module'});
   worker.current=w;
   const newEngine=await CreateWebWorkerMLCEngine(w,model,{initProgressCallback:p=>{if(ticket===run.current)setProgress(p)}},{context_window_size:4096});
   if(ticket!==run.current){w.terminate();return}
   engine.current=newEngine;setState('ready');setProgress({progress:1,text:'Model ready'});
  }catch(e){w?.terminate();if(ticket===run.current){worker.current=null;engine.current=null;setState('error');setError(String(e.message||e))}}
 }
 function cancelLoad(){run.current++;worker.current?.terminate();worker.current=null;engine.current=null;setState('idle');setProgress({progress:0,text:''})}
 function choose(id){if(busy)return;cancelLoad();setModel(id);setError('')}
 async function install(){if(installEvent){await installEvent.prompt();setInstallEvent(null)}else setShowHelp(true)}
 async function addFiles(files){
  setError('');if(files.length+docs.length>4){setError('Up to four documents per session.');return}
  setReading(true);
  try{const parsed=[];for(const file of files)parsed.push(await readDocument(file));setDocs(d=>[...d,...parsed]);setMode('documents')}
  catch(e){setError(String(e.message||e))}finally{setReading(false);if(fileRef.current)fileRef.current.value=''}
 }
 async function submit(event){
  event.preventDefault();const text=draft.trim();
  if(!text||generating||state!=='ready'||!engine.current||reading)return;
  if(mode==='documents'&&!docs.length){setError('Attach a document first.');return}
  const sources=mode==='documents'?retrieve(docs,text):[];
  if(mode==='documents'&&!sources.length){setError('No matching document text was found. Try a more specific question or ask for an overview.');return}
  setError('');setDraft('');setGenerating(true);
  const id=uid();const current=engine.current;const previous=messages;
  setMessages(m=>[...m,{role:'user',text,id:uid()},{role:'assistant',text:'',id,sources}]);
  // Keep history small enough for the mobile model's context. Document excerpts are local only.
  let history=[];let budget=2600;
  if(mode==='chat')for(const m of [...previous].reverse()){if(!m.text||m.error)continue;const content=limit(m.text,Math.min(1000,budget));if(!content)break;history.unshift({role:m.role,content});budget-=content.length;if(budget<=0||history.length>=6)break}
  while(history[0]?.role==='assistant')history.shift();
  let answer='';
  try{
   const stream=await current.chat.completions.create({messages:[{role:'system',content:SYSTEM},...history,{role:'user',content:makePrompt(text,sources)}],temperature:0.4,max_tokens:512,stream:true});
   for await(const part of stream){answer+=part.choices?.[0]?.delta?.content||'';setMessages(m=>m.map(x=>x.id===id?{...x,text:answer}:x))}
   if(!answer)setMessages(m=>m.map(x=>x.id===id?{...x,text:'No text was generated. Try again.',error:true}:x));
  }catch(e){setError('Generation failed: '+String(e.message||e));setMessages(m=>m.map(x=>x.id===id?{...x,error:true,text:answer||'Generation stopped.'}:x))}
  finally{setGenerating(false)}
 }
 function clear(){if(busy)return;setMessages([]);setDocs([]);setDraft('');setError('')}
 return <div className="app">
  <header><a className="brand" href="../"><img src={base+'iris.svg'} alt="" />IRIS <small>Mobile</small></a><button className="icon" onClick={()=>setShowHelp(!showHelp)} aria-label="About and install"><Menu size={21}/></button></header>
  <div className="status"><span className={'dot '+(state==='ready'?'ready':'')}/><span>{state==='ready'?'Local model ready':state==='loading'?'Loading on your device':state==='error'?'Model not ready':'Model not loaded'}</span>{!online&&<span className="offline"><WifiOff size={15}/> Offline</span>}</div>
  <nav aria-label="Mobile workspaces"><button className={mode==='chat'?'selected':''} onClick={()=>setMode('chat')} disabled={generating}><MessageSquare size={17}/> Conversation</button><button className={mode==='documents'?'selected':''} onClick={()=>setMode('documents')} disabled={generating}><FileText size={17}/> Documents</button></nav>
  {showHelp&&<section className="panel help"><button className="icon close" onClick={()=>setShowHelp(false)} aria-label="Close help"><X size={20}/></button><h2>Install IRIS</h2><p>Open in Chrome on Android. Use the browser menu → Add to Home screen or Install app. The first model download needs Wi-Fi. Cached assets can work offline if browser storage remains available.</p><p>Mobile preview covers chat and searchable text documents. Images, scanned PDF OCR, and agent execution are desktop features.</p><p>{cached?'Offline app shell cached. The model has its own cache.':'Offline app shell is not confirmed.'}</p><a href="../install/">Desktop installation</a></section>}
  <main>
   {state!=='ready'&&<section className="launch">
    <div className="orb-preview"><img src={base+'iris.svg'} alt=""/></div><h1>Your AI.<br/>On your phone.</h1><p>Run real open-weight models locally in your browser, with no AI API subscription.</p>
    <div className="panel"><h2>Choose a local model</h2><div className="models">{MODELS.map(m=><button key={m.id} className={m.id===model?'picked':''} onClick={()=>choose(m.id)} disabled={busy}><span><strong>{m.name}</strong><small>{m.note}</small></span><small>{m.memory}</small></button>)}</div>
    <p className="hint">First run downloads hundreds of MB or more. Use Wi-Fi, keep this tab open and avoid battery saver. Model loading can take several minutes.</p>
    {state==='loading'?<><progress max="1" value={Math.max(0,Math.min(1,progress.progress||0))}/><p className="hint" aria-live="polite">{progress.text||'Loading…'}</p><button className="secondary wide" onClick={cancelLoad}>Cancel</button></>:<button className="primary wide" onClick={load}><Download size={18}/> {state==='error'?'Retry local model':'Load local model'}</button>}
    </div><button className="secondary install" onClick={install}><Plus size={17}/> Add to home screen</button>
   </section>}
   {state==='ready'&&<><div className="sessionbar"><span>{mode==='chat'?modelInfo.name:'Local document search'}</span><button onClick={clear} disabled={busy}><RefreshCw size={15}/> New session</button><button onClick={cancelLoad} disabled={busy}>Change model</button></div>
   {mode==='documents'&&<section className="panel documents"><div className="between"><h2>Your files</h2><button className="secondary" onClick={()=>fileRef.current.click()} disabled={busy}><Plus size={15}/> Attach</button></div><input ref={fileRef} type="file" multiple accept=".pdf,.txt,.md,.csv,.json,.log,.py,.js,.html" onChange={e=>addFiles([...e.target.files])} hidden/>{docs.map((d,i)=><div key={i} className="file"><FileText size={18}/><span>{d.name}<small>{d.chunks.length} text segments</small></span><button className="icon" onClick={()=>setDocs(a=>a.filter((_,j)=>i!==j))} disabled={busy} aria-label={'Remove '+d.name}><X size={18}/></button></div>)}{!docs.length&&<p className="hint">Attach a selectable-text PDF or text file. Files stay in this browser tab. No scanned OCR in this preview.</p>}{reading&&<p role="status">Reading documents locally…</p>}</section>}
   {!messages.length&&<section className="welcome"><img src={base+'iris.svg'} alt=""/><h1>{mode==='chat'?'Confidential work, kept in-house.':'Ask your documents.'}</h1><p>{mode==='chat'?'Your model is loaded on this device. Try asking a question.':'IRIS retrieves matching text and gives it to the local model.'}</p><button className="secondary" onClick={()=>setDraft(mode==='chat'?'Explain how local AI works in simple terms.':'Summarise the key points in this document.')}>{mode==='chat'?'Explain local AI':'Summarise document'}</button></section>}
   <section className="messages" aria-live="polite">{messages.map(m=><article key={m.id} className={'message '+m.role}><small>{m.role==='user'?'You':'IRIS · Local model'}</small><div>{m.role==='user'?m.text:m.text?<ReactMarkdown skipHtml components={{img:()=>null,a:({children})=><span>{children}</span>}}>{m.text}</ReactMarkdown>:<span className="thinking">Thinking locally…</span>}</div>{m.sources?.length>0&&<details><summary>Retrieved source excerpts ({m.sources.length})</summary>{m.sources.map((s,i)=><blockquote key={i}><strong>[{i+1}] {s.name}, page {s.page}</strong><p>{s.text}</p></blockquote>)}</details>}</article>)}</section><div ref={end}/>
   </>}
   {error&&<div className="error" role="alert">{error}<button className="icon" aria-label="Dismiss error" onClick={()=>setError('')}><X size={18}/></button></div>}
  </main>
  {state==='ready'&&<form className="composer" onSubmit={submit}><textarea aria-label="Message" placeholder={mode==='chat'?'Ask anything':'Ask about your files'} value={draft} maxLength={1600} onChange={e=>setDraft(e.target.value)} rows={2}/>{generating?<button type="button" className="send" aria-label="Stop generation" onClick={()=>{try{engine.current?.interruptGenerate()}catch(e){setError(String(e.message||e))}}}><Square size={19}/></button>:<button className="send" type="submit" aria-label="Send message" disabled={!draft.trim()||reading}><ArrowUp size={22}/></button>}</form>}
  <footer><ShieldCheck size={15}/> Inference stays on this device after model setup. <a href="../">Desktop workbench</a></footer>
 </div>
}
createRoot(document.getElementById('root')).render(<App/>);
