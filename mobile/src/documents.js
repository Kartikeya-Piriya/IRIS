import { chunkPage } from './retrieval';
const MAX_SIZE=10*1024*1024;
export async function readDocument(file){
 if(file.size>MAX_SIZE)throw Error('Choose a file under 10 MB.');
 const isPdf=/\.pdf$/i.test(file.name);
 let chunks=[];
 if(isPdf){
  const [pdfjs,{default:worker}]=await Promise.all([import('pdfjs-dist'),import('pdfjs-dist/build/pdf.worker.min.mjs?url')]);
  pdfjs.GlobalWorkerOptions.workerSrc=worker;
  const pdf=await pdfjs.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false,disableFontFace:true}).promise;
  try{
   if(pdf.numPages>100)throw Error('This preview supports PDFs of up to 100 pages.');
   for(let p=1;p<=pdf.numPages;p++){
    const content=await (await pdf.getPage(p)).getTextContent();
    const text=content.items.map(item=>item.str||'').join(' ');
    chunks.push(...chunkPage(text,file.name,p));
    if(chunks.length>450)throw Error('This PDF contains too much text for the mobile preview.');
   }
  }finally{await pdf.destroy()}
 }else if(/\.(txt|md|csv|json|log|py|js|html)$/i.test(file.name)){
  const text=await file.text();
  if(text.length>250000)throw Error('This text file is too long for the mobile preview.');
  chunks=chunkPage(text,file.name,1);
 }else throw Error('Choose a selectable-text PDF, TXT, MD, CSV, JSON or code file.');
 if(!chunks.length)throw Error('No selectable text found. Scanned PDFs need desktop OCR.');
 return {name:file.name,chunks};
}
