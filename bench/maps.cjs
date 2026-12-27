// Playwright checks for an isolated local instance. Pass --live for the optional provider request.
const {chromium}=require('playwright');
const path=require('path'),fs=require('fs'),assert=require('node:assert/strict');
const out=path.resolve(process.env.ISOTERMA_UI_OUT||path.join(__dirname,'../evidence/1.2.0/browser'));
fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try {
  const p=await browser.newPage({viewport:{width:1400,height:950},locale:'ru-RU',hasTouch:true});
  const errors=[];p.on('pageerror',e=>errors.push(e.toString()));p.setDefaultTimeout(12000);
  const idle=()=>p.locator('#busy').waitFor({state:'hidden'});
  const click=async s=>{await p.locator(s).first().click();await idle()};
  const shot=async name=>{await p.mouse.move(0,0);await p.screenshot({path:path.join(out,name+'.png'),fullPage:true})};
  const box=()=>p.evaluate(()=>['west','south','east','north'].map(k=>+document.getElementById(k).value));
  await p.goto('http://127.0.0.1:'+(process.argv[2]||8786)+'/');await idle();
  assert.match(await p.innerText('#weatherCaption'),/Июль 2024/);
  assert.match(await p.innerText('#archiveBrief'),/2\s579/);
  await shot('weather');
  await click('[data-key=delta]');assert.match(await p.innerText('#scaleName'),/Аномалия/);
  await click('[data-key=norm]');await click('#backMonth');assert.equal(await p.inputValue('#weatherMonth'),'6');
  await click('#forwardMonth');await click('[data-key=t]');
  await p.selectOption('#city',{label:'Казань'});assert.match(await p.innerText('#observation'),/Казань/);
  await click('#weatherGeo [data-zoom="1.4"]');await click('#weatherGeo [data-zoom="fit"]');
  await click('#weatherArea');assert.deepEqual(await box(),[20,41,69,82]);
  const b=await p.locator('#pickMap').boundingBox();
  await p.mouse.move(b.x+b.width*.425,b.y+b.height*.58);
  await p.mouse.down();await p.mouse.move(b.x+b.width*.52,b.y+b.height*.72,{steps:6});await p.mouse.up();
  const choice=await box();assert.ok(choice[0]>30&&choice[2]<51&&choice[1]>49&&choice[3]<60);
  assert.equal(await p.innerText('#invalid'),'');await shot('selection');
  await click('#region button[type=submit]');await p.locator('#whole').waitFor();
  await click('#toAnalysis');assert.equal(await p.locator('[data-year]').count(),34);
  await click('[data-view=integration]');
  const body=JSON.parse((await p.innerText('#apiRequest')).split('\n\n')[1]);assert.deepEqual(body.box,choice);
  const result=await p.request.get(await p.locator('#resultJSON').evaluate(e=>e.href));
  assert.deepEqual((await result.json()).box,choice);
  const file=p.waitForEvent('download');await click('[href="isoterma.epf"]');
  assert.deepEqual(fs.readFileSync(await(await file).path()),fs.readFileSync(path.resolve(__dirname,'../1C/Изотерма.epf')));
  await shot('api');await click('[data-view=analysis]');await click('#area');
  await p.fill('#west','-100');await click('#region button[type=submit]');
  assert.match(await p.innerText('#invalid'),/прямоугольник/);
  await click('#presets button:first-child');await click('#region button[type=submit]');
  await click('#pageNext');assert.match(await p.innerText('#pageNo'),/101–200/);
  await click('[data-view=weather]');
  if(process.argv.includes('--live')){
   await click('#liveMode');await p.locator('#liveControls').waitFor({timeout:24000});
   console.log(await p.innerText('#liveStatus'));
   await shot('current');await click('[data-key=wind_ms]');await click('[data-key=precipitation_mm]');
   assert.match(await p.innerText('#scaleName'),/мм/);await click('#archiveMode');
  }
  await p.setViewportSize({width:390,height:844});await p.waitForTimeout(120);
  await shot('phone');await click('#weatherArea');const t=await p.locator('#pickMap').boundingBox();
  await p.touchscreen.tap(t.x+t.width*.44,t.y+t.height*.57);
  await p.touchscreen.tap(t.x+t.width*.53,t.y+t.height*.7);
  const mobile=await box();assert.ok(mobile[0]>20&&mobile[1]>41&&mobile[2]<69&&mobile[3]<82);
  assert.equal(await p.innerText('#invalid'),'');await shot('phone-selection');
  await click('#region button[type=submit]');await p.locator('#whole').waitFor();
  assert.equal(await p.evaluate(()=>document.body.scrollWidth),390);
  assert.deepEqual(errors,[]);
  console.log('Chrome',browser.version(),'mouse',choice,'touch',mobile,'PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
