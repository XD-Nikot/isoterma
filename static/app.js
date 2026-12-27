'use strict';
const $=id=>document.getElementById(id);
const icons={
 sky:'M8 13a5 5 0 1 1 9-3M11 1v2M3 5l2 2M19 5l-2 2M1 12h2M7 21a4 4 0 1 1 1-8 6 6 0 0 1 11 1 3.5 3.5 0 1 1 0 7Z',
 plug:'M8 3H4v18h4M16 3h4v18h-4M8 12h8M12 8l4 4-4 4',
 fit:'M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15',
 bounds:'M4 4H20V20H4ZM2 2H6V6H2ZM18 18H22V22H18Z',
 data:'M4 5C4 1 20 1 20 5S4 9 4 5V19C4 23 20 23 20 19V5M4 12C4 16 20 16 20 12',
 chart:'M4 4V20H21M9 15V11M14 15V5M19 15V9',
 history:'M3 11A9 9 0 1 1 5 18M3 5V11H9M12 7V12L15 14',
 power:'M12 2V12M6 5A9 9 0 1 0 18 5',help:'M21.5 12A9.5 9.5 0 1 1 2.5 12A9.5 9.5 0 1 1 21.5 12M9 9A3 3 0 1 1 14 11L12 13V14M12 17H12.1',
 sheet:'M5 3H15L20 8V21H5ZM14 3V9H20M9 13H16M9 17H16M12 13V17',
 download:'M12 2V16M7 11L12 16L17 11M4 16V21H20V16',upload:'M12 16V3M7 8L12 3L17 8M4 16V21H20V16',
 map:'M2 5L9 2L15 5L22 2V19L15 22L9 19L2 22ZM9 2V19M15 5V22',left:'M15 6L9 12L15 18',right:'M9 6L15 12L9 18',down:'M7 10L12 15L17 10',
 reset:'M3 11A9 9 0 1 1 5 18M3 5V11H9',layers:'M2 7L12 2L22 7L12 12ZM2 12L12 17L22 12M2 17L12 22L22 17',
 t:'M9 14V5A3 3 0 1 1 15 5V14A5 5 0 1 1 9 14M12 17V9M18 5H21M18 9H20',
 norm:'M3 5H21V21H3ZM3 10H21M8 3V7M16 3V7M7 15H17',delta:'M2 16L9 9L13 13L21 5M14 5H21V12',
 check:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M8 12L11 15L16 9'
};
const icon=name=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+icons[name]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(i=>i.innerHTML=icon(i.dataset.icon));
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const months='Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь'.split(' ');
const fmt=(x,n=2)=>x==null?'—':x.toLocaleString('ru-RU',{minimumFractionDigits:n,maximumFractionDigits:n}).replace('-','−');
const coord=x=>x.toLocaleString('ru-RU',{maximumFractionDigits:6}).replace('-','−')+'°';
const signed=(x,n=2)=>(x!=null&&x>=.5*10**(-n)?'+':'')+fmt(x,n);
const temp=(x,sign=false)=>x==null?'—':(sign?signed(x):fmt(x))+' °C';
const pct=x=>x>99.95&&x<99.999999?'>99,9 %':x>0&&x<.05?'<0,1 %':fmt(x,x<99.999999&&x>0?1:0)+' %';
const boxText=([w,s,e,n])=>coord(s)+'…'+coord(n)+' широты  ·  '+coord(w)+'…'+coord(e)+' долготы';
const opt=(key,t)=>'<option value="'+esc(key)+'">'+esc(t)+'</option>';
const range=(a,b)=>Array.from({length:b-a+1},(_,i)=>a+i);
const color=x=>x==null?'':x>0?'positive':x<0?'negative':'';
let cat,r,chosen=null,labels=true,timer,locked=false,alive=true;
const source=sha=>cat.items.find(m=>m.sha===sha);
const demo=m=>m.sha===cat.default;
const europe=m=>m.sha===cat.europe;
const titleFor=m=>europe(m)?'Европейская часть России':demo(m)?'Москва · ERA5':m.name;
function alertText(s){clearTimeout(timer);$('toast').textContent=s;$('toast').hidden=false;timer=setTimeout(()=>$('toast').hidden=true,6500)}
async function api(url,data,file){
 const req=data===undefined?{}:{method:'POST',headers:{'X-Isoterma':'1',...(file?{'X-Filename':encodeURIComponent(file)}:{'Content-Type':'application/json'})},body:file?data:JSON.stringify(data)};
 const resp=await fetch(url,req),v=await resp.json();
 if(!resp.ok)throw new Error(v.error||'Ошибка запроса');
 return v;
}
async function task(label,fn){
 if(locked)return;
 locked=true;$('busy').textContent=label;$('busy').hidden=false;document.querySelector('main').inert=true;
 try{await fn()}catch(e){alertText(e.message==='Failed to fetch'?'Связь с локальным приложением прервана. Запустите программу заново.':e.message);if(r)filters()}
 finally{locked=false;$('busy').hidden=true;document.querySelector('main').inert=false}
}
function show(view){
 hideTip();
 for(const b of document.querySelectorAll('[data-view]')){
  const active=b.dataset.view===view;$(b.dataset.view).hidden=!active;b.classList.toggle('on',active);
 }
 if(view==='analysis'&&r)plots();
 if(view==='weather'&&r)weatherView();
 if(view==='integration'&&r)integrationView();
 window.scrollTo(0,0);
}
async function catalog(){
 cat=await api('api/catalog');
 $('weatherSource').innerHTML=$('source').innerHTML=cat.items.map(m=>opt(m.sha,titleFor(m))).join('');
 $('stop').hidden=cat.container;
 $('version').textContent='Версия '+cat.version;
 $('credits').innerHTML='<a href="https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.09/" target="_blank" rel="noopener">CRU TS 4.09</a> · ERA5 · <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a> · <a href="https://www.naturalearthdata.com/" target="_blank" rel="noopener">Natural Earth</a>';
 $('library').innerHTML=cat.items.map(m=>'<div class="record"><div><h2>'+esc(m.name)+'</h2><p>'+esc(m.credit)+' · '+m.start+'–'+m.end+' гг. · '+(m.masked?m.nodes+' ячеек суши':m.nx+' × '+m.ny+' узл.')+' · '+fmt(m.count,0)+' значений · Пустых полей — '+m.empty+'</p><p>'+boxText(m.bounds)+'</p><p class="hash">SHA-256 '+m.sha+'</p></div><div class="actions"><a class="btn" href="api/source/'+m.sha+'">Исходный файл</a><button data-load="'+m.sha+'" class="btn primary">Открыть</button></div></div>').join('');
}
async function historyPage(){
 const records=await api('api/history');
 $('log').innerHTML=records.map(t=>'<div class="record"><div><h2>'+months[t.month-1]+' '+t.year+' · '+esc(source(t.dataset).name)+'</h2><p>'+boxText(JSON.parse(t.bounds))+'</p><p>'+new Date(t.created).toLocaleString('ru-RU')+' · Версия '+esc(t.version)+' · '+t.id+'</p></div><div class="actions"><a class="btn" href="api/result/'+t.id+'.pdf">PDF</a><button class="btn primary" data-run="'+t.id+'">Открыть</button></div></div>').join('')||'<p>Расчётов пока нет.</p>';
 show('history');
}
function filters(){
 const m=r.source;
 $('source').value=m.sha;
 $('source').title=m.name;
 $('year').innerHTML=range(m.start,m.end).reverse().map(y=>opt(y,y)).join('');
 $('month').innerHTML=months.map((s,i)=>opt(i+1,s)).join('');
 $('year').value=r.year;$('month').value=r.month;
 $('prev').disabled=r.year===m.start;$('next').disabled=r.year===m.end;
 $('areaName').textContent=r.box.every((v,i)=>v===m.bounds[i])?'Выбрать участок':'Изменить участок';
 $('boxText').textContent=boxText(r.box);
}
function present(next,view='analysis'){
 if(view==='analysis')live=false;
 r=next;chosen=null;$('missingOnly').checked=false;hideTip();
 filters();
 const label=months[r.month-1]+' '+r.year,full=r.valid===r.cells.length;
 $('notice').hidden=full;
 $('notice').textContent=r.valid?'Часть площади исключена. В таблице приведены причины пропусков. Для сравнения лет проверьте покрытие.':'Нет расчётного значения. Для каждой ячейки нужны выбранный месяц и полный ряд за 1991–2020 гг. Пропуск на графике обозначен крестиком.';
 const metric=(i,t,v,s,cl='')=>'<div class="metric"><div><i>'+icon(i)+'</i>'+t+'</div><strong class="'+cl+'">'+v+'</strong><small>'+s+'</small></div>';
 $('stats').innerHTML=metric('delta','Аномалия',temp(r.mean,true),r.mean==null?'Нет данных':Math.abs(r.mean)<.005?'В пределах округления':r.mean>0?'Выше нормы':'Ниже нормы',color(r.mean))+
 metric('t','Температура',temp(r.t),label)+metric('norm','Климатическая норма',temp(r.norm),months[r.month-1]+' · '+r.base)+
 metric('check','Покрытие',pct(r.coverage),'Ячеек в расчёте — '+r.valid+' из '+r.cells.length,full?'complete':'');
 $('chartTitle').textContent='Аномалии по годам';
 $('chartNote').textContent=months[r.month-1]+' · '+r.source.start+'–'+r.source.end+' гг. · Среднее по площади, °C';
 $('meta').innerHTML='<span>'+esc(r.source.name)+' · Площадь ячеек '+fmt(r.area,1)+' км²'+(r.source.masked?' · Покрытие по ячейкам выборки':'')+'</span><span>Расчёт '+r.id+' · Алгоритм '+esc(r.algorithm)+'</span>';
 for(const id of ['csv','pdf','series'])$(id).href='api/result/'+r.id+'.'+id;
 table();show(view);
}
async function calc(dataset,year,month,box,view){present(await api('api/calculate',{dataset,year,month,box}),view)}
function openData(m,view){return calc(m.sha,m.end,(demo(m)||europe(m))?7:(m.last_month||m.months.at(-1)),m.bounds,view)}
function update(y=r.year,m=r.month,b=r.box){return task('Выполняется расчёт…',()=>calc(r.source.sha,y,m,b,$('weather').hidden?'analysis':'weather'))}
function table(page=0){
 const rows=[];let count=0;
 r.cells.forEach((c,i)=>{
  if((chosen!=null&&chosen!==i)||($('missingOnly').checked&&!c.reason))return;
  count++;
  if(count<=page*100||count>(page+1)*100)return;
  rows.push('<tr data-n="'+i+'"><td>'+coord(c.lat)+'</td><td>'+coord(c.lon)+'</td><td>'+fmt(c.t)+'</td><td>'+fmt(c.norm)+'</td><td class="'+color(c.delta)+'"><b>'+signed(c.delta)+'</b></td><td>'+fmt(c.area)+'</td><td>'+fmt(c.delta==null?0:c.area)+'</td><td>'+(30-c.missing.length)+'</td><td><span class="status '+(c.reason?'bad':'')+'">'+(c.reason||'Учтена')+'</span></td></tr>');
 });
 $('rows').innerHTML=rows.join('')||'<tr><td colspan="9">Пропусков нет</td></tr>';
 $('badge').textContent=count;$('clear').hidden=chosen==null;
 $('pageCells').hidden=count<=100;
 $('pageNo').textContent=(page*100+1)+'–'+Math.min(count,(page+1)*100)+' из '+count;
 $('pageBack').disabled=!page;$('pageNext').disabled=count<=(page+1)*100;
 $('pageBack').onclick=()=>table(page-1);$('pageNext').onclick=()=>table(page+1);
 $('rows').closest('.scroll').scrollTop=0;
 $('cellNote').textContent=chosen==null?'Выберите ячейку на карте или в таблице':r.cells[chosen].missing.length?'В базовом периоде нет данных за '+r.cells[chosen].missing.join(', '):'Базовый период заполнен полностью';
 document.querySelectorAll('g.cell').forEach(g=>g.classList.toggle('locked',+g.dataset.i===chosen));
}
function choose(i){chosen=i===chosen?null:i;$('missingOnly').checked=false;table()}
function tooltip(e,msg){
 const t=$('tooltip'),b=e.target.getBoundingClientRect();t.innerHTML=msg;t.hidden=false;
 let x=e.clientX||b.left+b.width/2,y=e.clientY||b.top;
 t.style.left=Math.max(8,Math.min(innerWidth-t.offsetWidth-8,x+14))+'px';
 t.style.top=Math.max(5,y+t.offsetHeight+22>innerHeight?y-12-t.offsetHeight:y+14)+'px';
}
function hideTip(){$('tooltip').hidden=true}
function bind(svg,selector,info,action){
 svg.querySelectorAll(selector).forEach(el=>{
 if(r.cells.length<=100||selector!=='.cell')el.setAttribute('aria-label',info(el.dataset).replace(/<[^>]+>/g,' '));
 el.onpointermove=el.onfocus=e=>{const msg=info(el.dataset);el.setAttribute('aria-label',msg.replace(/<[^>]+>/g,' '));tooltip(e,msg)};el.onpointerleave=el.onblur=hideTip;
 el.onclick=()=>action(el.dataset);
 el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.onclick()}};
 });
}
function paint(v){
 const palette=['185787','4c91be','92c4de','c7e2ef','f4f2ea','f7d1ac','f19e69','d96043','9e292d'];
 if(v==null)return 'url(#hatch)';
 const k=Math.min(8,Math.max(0,4+v)),i=Math.min(Math.floor(k),7);
 const ch=(a,j)=>parseInt(palette[a].slice(j,j+2),16);
 return 'rgb('+[0,2,4].map(j=>Math.round(ch(i,j)*(1-k+i)+ch(i+1,j)*(k-i))).join(',')+')';
}
const textAt=(x,y,str,anchor='middle',attr='class="axis"')=>'<text x="'+x+'" y="'+y+'" text-anchor="'+anchor+'" '+attr+'>'+str+'</text>';
const frame=(w,h,s)=>'<svg viewBox="0 0 '+w+' '+h+'" xmlns="http://www.w3.org/2000/svg">'+s+'</svg>';
function map(){
 const el=$('map'),w=el.clientWidth,h=el.clientHeight;if(!w)return;
 const [a,b,c,d]=r.box,l=w>390?59:49,t=7,W=w-l-22,H=h-34;
 const x=z=>l+(z-a)/(c-a)*W,y=z=>t+(d-z)/(d-b)*H;
 let s='<defs><pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse"><rect width="7" height="7" fill="#eff3f3"/><path d="M0 7L7 0" stroke="#afc2c3"/></pattern><clipPath id="field"><rect x="'+l+'" y="'+t+'" width="'+W+'" height="'+H+'"/></clipPath></defs>',nums='';
 r.cells.forEach((v,i)=>{
  const [west,south,east,north]=v.rect,x0=x(west),y0=y(north),dx=x(east)-x0,dy=y(south)-y0;
  s+='<g tabindex="0" role="button" data-i="'+i+'" class="cell '+(chosen===i?'locked':'')+'"><rect class="tile" x="'+x0+'" y="'+y0+'" width="'+dx+'" height="'+dy+'" fill="'+paint(v.delta)+'" stroke="#fff" stroke-width="'+Math.min(1.5,dx/8,dy/8)+'"/></g>';
  if(labels&&dx>=28&&dy>17&&v.delta!=null)nums+=textAt(x0+dx/2,y0+dy/2+4,signed(v.delta,W/((c-a)/(r.source.step||.25))*.5>45&&dx>45?2:1),'middle','font-size="'+(dx>54?14:11)+'" font-weight="600" fill="'+(Math.abs(v.delta)>3.15?'#fff':'#402d27')+'"');
 });
 if(demo(r.source))s+='<polyline points="'+cat.river.map(q=>x(q[0])+','+y(q[1])).join(' ')+'" stroke="#336e8b" stroke-width="2" opacity=".36" fill="none" clip-path="url(#field)" pointer-events="none"/>';
 s+='<g pointer-events="none">'+nums+'</g>';
 const ticks=(a,b,n)=>range(0,n).map(i=>a+(b-a)*i/n);
 const short=z=>coord(+z.toFixed(c-a<.01||d-b<.01?5:3));
 for(const v of ticks(a,c,W>=310?4:2))s+=textAt(x(v),h-5,short(v));
 for(const v of ticks(b,d,4))s+=textAt(l-8,y(v)+4,short(v),'end');
 el.innerHTML=frame(w,h,s);
 bind(el,'.cell',({i})=>{
  const v=r.cells[i];
  return '<b>'+coord(v.lat)+' широты · '+coord(v.lon)+' долготы</b>Температура '+temp(v.t)+' · Норма '+temp(v.norm)+'<br>Аномалия '+temp(v.delta,true)+'<br>Площадь '+fmt(v.area)+' км² · Вес '+fmt(v.delta==null?0:v.area)+' км²'+(v.reason?'<br>'+v.reason:'');
 },({i})=>choose(+i));
 $('layer').setAttribute('aria-pressed',labels);
}
function chart(){
 const el=$('timeline'),w=el.clientWidth,h=el.clientHeight;if(!w)return;
 const values=r.series.map(s=>s.value??0);
 const top=Math.max(1,...values),bottom=Math.min(-1,...values);
 const step=[.5,1,2,3,5,10,20,50,100].find(i=>(top-bottom)/i<=6)||100;
 const hi=Math.ceil(top/step)*step,lo=Math.floor(bottom/step)*step;
 const l=35,W=w-l-16,H=h-38,dx=W/values.length,y=z=>10+H*(hi-z)/(hi-lo),base=y(0);
 let s='';
 for(let f=lo;f<=hi;f+=step){
  s+='<path d="M'+l+' '+y(f)+'h'+W+'" stroke="'+(f?'#e4ebea':'#859e9c')+'"/>'+textAt(l-7,y(f)+4,signed(f,f%1?1:0),'end');
 }
 let prev=-100;
 r.series.forEach((v,i)=>{
  const x=l+i*dx,mid=x+dx/2,dy=Math.max(1,Math.abs(base-y(v.value||0))),bw=Math.min(44,dx*.73);
  s+='<g data-year="'+v.year+'" tabindex="0" role="button"><rect class="hit" fill="transparent" x="'+x+'" y="5" width="'+dx+'" height="'+(H+10)+'"/>';
  if(v.value==null)s+=textAt(mid,base+4,'×');
  else s+='<rect x="'+(mid-bw/2)+'" y="'+(v.value>=0?base-dy:base)+'" width="'+bw+'" height="'+dy+'" rx="'+Math.min(2,bw/4)+'" fill="'+(v.year===r.year?'#087765':v.value>0?'#e57d50':'#5c98c3')+'"/>';
  s+='</g>';
  if(i===values.length-1||(mid-prev>Math.max(44,W/10)&&W+ l-mid>42)){
   s+=textAt(mid,h-6,v.year);prev=mid;
  }
 });
 el.innerHTML=frame(w,h,s);
 bind(el,'[data-year]',({year})=>{
  const v=r.series[+year-r.source.start];
  return '<b>'+months[r.month-1]+' '+year+' · '+temp(v.value,true)+'</b>Покрытие '+pct(v.coverage)+' · Ячеек '+v.count;
 },({year})=>update(+year));
}
function plots(){if(alive&&r&&!$('analysis').hidden){map();chart()}}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{
 if(locked)return;
 if(b.dataset.view==='history')task('Открываем историю…',historyPage);
 else show(b.dataset.view);
});
$('sample').href='sample.csv';
$('file').onchange=()=>{
 const f=$('file').files[0];if(!f)return;$('file').value='';
 if(f.size>48*1024*1024)return alertText('Файл превышает 48 МиБ.');
 task('Проверяем и загружаем файл…',async()=>{
  const m=await api('api/load',f,f.name);await catalog();await openData(m);
 });
};
$('library').onclick=e=>{if(e.target.dataset.load)task('Открываем набор…',()=>openData(source(e.target.dataset.load)))};
$('log').onclick=e=>{if(e.target.dataset.run)task('Открываем расчёт…',async()=>present(await api('api/result/'+e.target.dataset.run)))};
$('source').onchange=()=>task('Открываем набор…',()=>openData(source($('source').value)));
$('year').onchange=()=>update(+$('year').value);
$('month').onchange=()=>update(r.year,+$('month').value);
$('prev').onclick=()=>update(r.year-1);$('next').onclick=()=>update(r.year+1);
$('area').onclick=()=>region();
$('layer').onclick=()=>{labels=!labels;map()};
$('clear').onclick=()=>choose(null);
$('rows').onclick=e=>{const tr=e.target.closest('[data-n]');if(tr)choose(+tr.dataset.n)};
$('missingOnly').onchange=()=>{chosen=null;table()};
$('reset').onclick=()=>{labels=true;task('Возвращаемся к примеру…',()=>openData(source(cat.default)))};
$('verify').onclick=()=>task('Проверяем таблицу и ряд…',async()=>{
 const result=await api('api/result/'+r.id+'.check');
 $('proofRun').textContent=months[result.month-1]+' '+result.year+' · № '+result.run_id;
 const title=result.valid?'Сводка и таблицы согласованы':'Пропуски подтверждены';
 const facts=[['Среднее по CSV',temp(result.recalculated_C,true)],['Покрытие',pct(result.coverage_pct)],['Учтено ячеек',result.valid+' из '+result.cells],['Расхождение со сводкой',result.valid?(result.difference_C<1e-10?'< 0,0000000001 °C':fmt(result.difference_C,10)+' °C'):'Нет данных']];
 $('proofBody').innerHTML='<h3>'+title+'</h3>'+facts.map(([label,value])=>'<div><span>'+label+'</span><strong>'+esc(value)+'</strong></div>').join('');
 $('archive').href='api/result/'+r.id+'.zip';
 $('proof').showModal();
});
$('help').onclick=()=>$('guide').showModal();
document.querySelectorAll('.exit').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('stop').onclick=()=>$('quit').showModal();
$('confirmStop').onclick=async()=>{
 $('quit').close();alive=false;
 try{await api('api/stop',{})}catch{}
 document.body.innerHTML='<main class="shell"><div class="section-title"><h1>Работа завершена</h1></div><p>Эту вкладку можно закрыть. Для продолжения запустите «Изотерму» ещё раз.</p></main>';
};
addEventListener('scroll',hideTip);
new ResizeObserver(plots).observe($('map'));
new ResizeObserver(plots).observe($('timeline'));
setInterval(()=>{if(alive)api('api/ping').catch(()=>alertText('Нет связи с приложением. Запустите «Изотерму» ещё раз.'))},30000);
