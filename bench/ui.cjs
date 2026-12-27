const {chromium}=require('playwright');
const path=require('path'),fs=require('fs'),assert=require('node:assert/strict');
const out=path.resolve(process.env.ISOTERMA_UI_OUT||path.join(__dirname,'../evidence/1.2.0/browser'));fs.mkdirSync(out,{recursive:true});
(async()=>{const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--no-sandbox']});
try{
const p=await browser.newPage({viewport:{width:1380,height:950},locale:'ru-RU'});
const errors=[];p.on('pageerror',e=>errors.push(e.toString()));p.setDefaultTimeout(5000);
await p.goto('http://127.0.0.1:'+(process.argv[2]||8765)+'/');
const shot=async name=>p.screenshot({path:path.join(out,name+'.png')});
const click=async s=>{await p.locator(s).first().click();await p.locator('#busy').waitFor({state:'hidden'});};
const count=async (s,k)=>assert.equal(await p.locator(s).count(),k);
await p.locator('#busy').waitFor({state:'hidden'});await click('[data-view=analysis]');await click('#reset');
await p.locator('#rows tr').first().waitFor();
console.log('Chrome',browser.version());console.log(await p.locator('#stats').innerText(),await p.locator('#meta').innerText());
await shot('desktop');await count('g.cell',25); await count('[data-year]',34);
for(const a of ['pdf','csv','series']){
 const dl=p.waitForEvent('download');await click('#'+a);await (await dl).saveAs(path.join(out,'example.'+a));
}
await click('#verify');await p.locator('#proof[open]').waitFor();
assert.match(await p.locator('#proofBody').innerText(),/Сводка и таблицы согласованы/);
await p.locator('#proof').screenshot({path:path.join(out,'proof.png')});
const pack=p.waitForEvent('download');await click('#archive');await(await pack).saveAs(path.join(out,'example.zip'));
await click('#proof .exit');
await click('[data-year="2008"]');assert.equal(await p.inputValue('#year'),'2008');
await click('#next');assert.equal(await p.inputValue('#year'),'2009');
await p.selectOption('#month','2');await p.locator('#chartNote').filter({hasText:'Февраль'}).waitFor();
await click('#area');await click('#presets button:nth-child(2)');await click('#region button[type=submit]');await count('g.cell',15);
await click('g.cell');await count('#rows tr',1);await click('#clear');await count('#rows tr',15);
await click('[data-view=datasets]');await p.setInputFiles('#file',path.resolve(__dirname,'../data/sample.csv'));
await p.locator('#notice').waitFor();await count('g.cell',9);
await click('#missingOnly');await count('#rows tr',2);
await shot('examplemissing');
await p.locator('.details').screenshot({path:path.join(out,'missing.png')});
await click('#verify');assert.match(await p.locator('#proofBody').innerText(),/68,8/);await click('#proof .exit');
await click('#prev');await click('#verify');assert.match(await p.locator('#proofBody').innerText(),/Пропуски подтверждены/);await click('#proof .exit');
await click('[data-view=history]');await click('[data-run]');await count('g.cell',9);
await click('#reset');await count('g.cell',25);
await click('[data-view=datasets]');
await p.setInputFiles('#file',{name:'wrong.csv',mimeType:'text/csv',buffer:Buffer.from('example')});
await p.locator('#toast').filter({hasText:'CSV'}).waitFor();await count('#library .record',3);
await click('[data-view=analysis]');
await p.locator('#toast').waitFor({state:'hidden',timeout:8000});await p.setViewportSize({width:1120,height:900});await p.mouse.move(0,0);await p.waitForTimeout(180);
await p.screenshot({path:path.join(out,'word.png'),clip:{x:0,y:0,width:1120,height:Math.ceil((await p.locator('.plots').boundingBox()).y+(await p.locator('.plots').boundingBox()).height+12)}});
await p.setViewportSize({width:390,height:844});await p.waitForTimeout(100);await shot('mobile');
assert.equal(await p.evaluate(()=>document.body.scrollWidth),390);console.log('scroll width',await p.evaluate(()=>document.body.scrollWidth));
console.log(errors);assert.deepEqual(errors,[]);console.log('PASS');
if(process.argv.includes('stop')){await click('#stop');await p.locator('#confirmStop').click();await p.getByText('Работа завершена').waitFor()}
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
