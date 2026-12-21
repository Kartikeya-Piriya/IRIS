const assert = require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined,args:['--no-sandbox']});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});
  await page.addInitScript(()=>Object.defineProperty(navigator,'gpu',{value:undefined,configurable:true}));
  const errors=[]; page.on('pageerror',e=>errors.push(e.message));
  await page.goto(process.env.IRIS_TEST_URL || 'http://127.0.0.1:4173/IRIS/');
  await page.getByRole('heading',{name:'Confidential work, kept in-house.'}).waitFor();
  assert.equal(await page.getByRole('link',{name:'Download IRIS for Windows'}).count(),0);
  assert.equal(await page.getByRole('button',{name:'Vision',exact:true}).count(),0);
  await page.getByRole('combobox',{name:'Select model'}).locator('option').first().waitFor({state:'attached'});
  await page.getByRole('textbox',{name:'Message'}).fill('Explain gravity.');
  await page.getByRole('button',{name:'Send message'}).click();
  await page.getByRole('alert').getByText(/WebGPU is unavailable/).waitFor();
  assert.equal(await page.getByRole('textbox',{name:'Message'}).inputValue(),'Explain gravity.');
  await page.getByRole('button',{name:'Documents',exact:true}).click();
  await page.locator('input[type=file]').setInputFiles({name:'test.txt',mimeType:'text/plain',buffer:Buffer.from('The project deadline is April 12.')});
  await page.getByText('test.txt',{exact:true}).first().waitFor();
  await page.getByText('Ready',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Settings & privacy'}).click();
  await page.getByRole('heading',{name:'Local browser runtime'}).waitFor();
  assert.deepEqual(errors,[]);
  await page.getByRole('button',{name:'Conversation',exact:true}).click();
  await page.screenshot({path:process.env.IRIS_SCREENSHOT || '/tmp/iris-browser.png',animations:'disabled'});
  console.log('Browser smoke passed: direct workbench, model selector, honest unsupported GPU error, restored draft, local document ingestion, settings.');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
