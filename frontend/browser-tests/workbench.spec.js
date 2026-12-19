import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
const shots = 'test-results/screenshots';
test.beforeEach(async ({page})=>{
  await mkdir(shots,{recursive:true});
  await page.route('http://localhost:8000/**',async route=>{
    const request=route.request();
    if(request.method()==='OPTIONS')return route.fulfill({status:204,headers:{'access-control-allow-origin':'*','access-control-allow-methods':'GET, POST, OPTIONS','access-control-allow-headers':'Content-Type'}});
    const path=new URL(request.url()).pathname;
    const json=data=>route.fulfill({json:data,headers:{'access-control-allow-origin':'*'}});
    if(path==='/health')return json({status:'degraded',runtime:'none',model_ready:false,local:false});
    if(path==='/api/models')return json({models:[]});
    if(path==='/api/audit')return route.fulfill({status:501,json:{detail:'Audit unavailable in UI test'},headers:{'access-control-allow-origin':'*'}});
    return route.fulfill({status:503,json:{detail:'No backend in UI test'},headers:{'access-control-allow-origin':'*'}});
  });
});
const PNG=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j6zQAAAAASUVORK5CYII=','base64');
const text=(name,words)=>({name,mimeType:'text/plain',buffer:Buffer.from(words)});
const nav=(page,name)=>page.getByRole('navigation').getByRole('button',{name,exact:true});
const openSettings=page=>page.getByRole('button',{name:'Settings & privacy'}).click();
const proof=page=>page.locator('.proof .full');
const send=async(page,words)=>{
  await page.getByRole('textbox',{name:'Message'}).fill(words);
  await page.getByRole('button',{name:'Send message'}).click();
};
async function openPreview(page){
  await page.goto('/');
  await openSettings(page);
  await page.getByRole('switch',{name:'UI preview mode'}).click();
  await expect(proof(page)).toHaveText('Sample preview, no AI running');
}
test('says plainly when the backend or model is not ready',async({page})=>{
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Confidential work, kept in-house.'})).toBeVisible();
  await expect(proof(page)).toHaveText('AI model not ready');
  await page.screenshot({path:shots+'/01-home-live.png'});
  await send(page,'Hello');
  await expect(page.getByRole('alert')).toContainText('No ready model');
  await expect(page.getByRole('textbox',{name:'Message'})).toHaveValue('Hello');
  await openSettings(page);
  await expect(page.getByRole('heading',{name:'Network log'})).toBeVisible();
  await expect(page.getByText('IRIS makes no claim about network isolation without one.')).toBeVisible();
  await page.screenshot({path:shots+'/04-settings.png'});
});
test('conversation, record, sign-off, sessions and theme',async({page})=>{
  await openPreview(page);
  await nav(page,'Conversation').click();
  await send(page,'Explain what IRIS is');
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  const record=page.getByLabel('Record of this answer');
  await expect(record).toContainText('Sample reply, no AI');
  await record.getByRole('button',{name:'Mark as checked'}).click();
  await expect(record.getByRole('button',{name:/^Checked by you, /})).toBeVisible();
  await page.screenshot({path:shots+'/02-chat-preview.png'});
  await page.getByRole('button',{name:'Sessions this visit'}).click();
  await page.getByRole('button',{name:'New session'}).click();
  await expect(page.getByRole('heading',{name:/Confidential work/})).toBeVisible();
  await page.getByRole('button',{name:'Sessions this visit'}).click();
  await page.getByRole('button',{name:'Explain what IRIS is',exact:true}).click();
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Toggle theme'}).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme','light');
  await page.screenshot({path:shots+'/03-light.png'});
});
test('files are read when added, and one set serves documents and agents',async({page})=>{
  await openPreview(page);
  await nav(page,'Documents').click();
  await send(page,'Explain this');
  await expect(page.getByRole('alert')).toContainText('Add a file first');
  await page.locator('input[type=file]').setInputFiles([text('sop.txt','rules'),text('bids.csv','vendor,price'),text('film.mp4','x')]);
  await expect(page.getByRole('alert')).toContainText('film.mp4');
  await expect(page.getByText('Files (2)')).toBeVisible();
  await expect(page.getByRole('radio',{name:'bids.csv'})).toBeChecked();
  await page.getByRole('radio',{name:'sop.txt'}).check();
  await page.getByRole('button',{name:'Send message'}).click();
  await expect(page.getByText('With sop.txt')).toBeVisible();
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  await page.screenshot({path:shots+'/05-documents.png'});
  await nav(page,'Agents').click();
  await expect(page.getByText('Files for this job (2)')).toBeVisible();
  await page.getByRole('checkbox',{name:'bids.csv'}).uncheck();
  await expect(page.getByText('Files for this job (1)')).toBeVisible();
  await page.getByRole('checkbox',{name:'bids.csv'}).check();
  await page.getByRole('radio',{name:'Word',exact:true}).check({force:true});
  await send(page,'Prepare approval note');
  await expect(page.getByText('With sop.txt, bids.csv')).toBeVisible();
  await expect(page.getByText('Backend required',{exact:true})).toBeVisible();
  await page.screenshot({path:shots+'/07-agents.png'});
});
test('a request can be sent while its file is still being read',async({page})=>{
  await openPreview(page);
  await nav(page,'Documents').click();
  await page.locator('input[type=file]').setInputFiles(text('lecture.pptx','slides'));
  await send(page,'Explain this');
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  await expect(page.getByText('With lecture.pptx')).toBeVisible();
});
test('live answers show their record, and a slow request can be stopped',async({page})=>{
  const headers={'access-control-allow-origin':'*'};
  const reply=(path,json)=>page.route('http://localhost:8000'+path,r=>r.request().method()==='OPTIONS'?r.fallback():r.fulfill({json,headers}));
  await reply('/health',{status:'ok',runtime:'ollama',model_ready:true,local:true});
  await reply('/api/models',{models:[{id:'m:1',name:'Model One',capabilities:['chat','documents','vision','agents'],ready:true}]});
  await reply('/api/audit',{observed_outbound_requests:0,blocked_outbound_requests:0,started_at:'2026-12-19T05:43:49Z',events:[]});
  await reply('/api/chat',{response:'Live answer.',model:'m:1',duration_ms:2660});
  await page.goto('/');
  await expect(proof(page)).toHaveText('0 outbound connections seen');
  await send(page,'First');
  await expect(page.getByLabel('Record of this answer')).toContainText('2.7 s');
  await expect(page.getByLabel('Record of this answer')).not.toContainText('Model One');
  await page.route('http://localhost:8000/api/chat',r=>r.request().method()==='OPTIONS'?r.fallback():new Promise(()=>{}));
  await send(page,'Second');
  await page.getByRole('button',{name:'Stop request'}).click();
  await expect(page.getByRole('alert')).toContainText('Your request is back in the box');
  await expect(page.getByRole('textbox',{name:'Message'})).toHaveValue('Second');
  await reply('/api/audit',{observed_outbound_requests:2,blocked_outbound_requests:0,started_at:'2026-12-19T05:43:49Z',events:[]});
  await page.reload();
  await expect(page.locator('.proof.alarm .full')).toHaveText('2 outbound connections seen');
});
test('vision reads a picture',async({page})=>{
  await openPreview(page);
  await nav(page,'Vision').click();
  await page.locator('input[type=file]').setInputFiles({name:'sample.png',mimeType:'image/png',buffer:PNG});
  await expect(page.getByAltText('Selected image')).toBeVisible();
  await page.getByRole('button',{name:/^Read an instrument/}).click();
  await page.getByRole('button',{name:'Send message'}).click();
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  await page.screenshot({path:shots+'/06-vision.png'});
});
test('works on a phone without sideways scrolling',async({page})=>{
  await page.setViewportSize({width:375,height:740});
  await openPreviewOnPhone(page);
  const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  for(const name of ['Conversation','Documents','Vision','Agents']){await nav(page,name).click();await fits();}
  await page.getByRole('button',{name:'Show files'}).click();
  await expect(page.getByRole('complementary',{name:'Files'})).toBeVisible();
  await page.getByRole('button',{name:'Close panel'}).click();
  await send(page,'Prepare approval note');
  await expect(page.getByText('UI preview only.',{exact:true})).toBeVisible();
  await fits();
  await page.screenshot({path:shots+'/08-phone.png'});
});
async function openPreviewOnPhone(page){
  await page.goto('/');
  await openSettings(page);
  await page.getByRole('switch',{name:'UI preview mode'}).click();
  await expect(page.locator('.proof .brief')).toHaveText('Preview');
}
