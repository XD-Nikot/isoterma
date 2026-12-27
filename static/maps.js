'use strict';
// Plate carrée with a fixed longitude scale per view. Calculations always use geographic coordinates.
let geo, paths, atlas, picker;
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
const inside=([x,y],[w,s,e,n])=>x>=w&&x<=e&&y>=s&&y<=n;
const centre=([w,s,e,n])=>[(w+e)/2,(s+n)/2];
const sameBox=(a,b)=>a.every((v,i)=>v===b[i]);
const regionFocus=[18.4,40.3,66.4,70.8];
function vector(lines){
 const path=new Path2D();
 for(const line of lines){
  path.moveTo(...line[0]);
  for(let i=1;i<line.length;i++)path.lineTo(...line[i]);
 }
 return path;
}
function loadVectors(g){
 geo=g;
 paths=Object.fromEntries(['land','outline','lakes','regions','rivers'].map(k=>[k,vector(g[k])]));
 paths.moscow=vector([cat.river]);
}
const layers={
 t:['Температура','°C',['#413e8b','#4f85c2','#75c2d3','#bee2c9','#f1e69b','#f5b466','#e97542','#b73238']],
 norm:['Климатическая норма','°C',null],
 delta:['Аномалия','°C',['#185787','#4c91be','#92c4de','#c7e2ef','#f4f2ea','#f7d1ac','#f19e69','#d96043','#9e292d']],
 temperature_c:['Температура','°C',null],
 precipitation_mm:['Осадки за интервал','мм',['#eef4fb','#b1e6de','#43bfbe','#268dc1','#514195']],
 wind_ms:['Скорость ветра','м/с',['#f3efb0','#92d7a4','#42b8a7','#25849b','#493487']]
};
let live=false,current=null,metric='t',scale,focusPoint,focusName='',weatherKey;
let loadingWeather=false;
function makeScale(){
 const vals=(live?current?.cities||[]:r.cells).map(c=>c[metric]).filter(Number.isFinite);
 const [title,unit,palette]=layers[metric],colors=palette||layers.t[2];
 let lo=0,hi=1;
 if(metric==='delta'){lo=-4;hi=4}
 else if(metric==='precipitation_mm')hi=Math.max(1,Math.ceil(Math.max(...vals)));
 else if(metric==='wind_ms')hi=Math.max(8,Math.ceil(Math.max(...vals)/4)*4);
 else{
  const min=vals.length?Math.min(...vals):0,max=vals.length?Math.max(...vals):20;
  const step=Math.max(1,Math.ceil((max-min)/4));
  lo=Math.floor((min+max)/2)-step*2;
  hi=lo+step*4;
 }
 const rgba=colors.map(v=>v.slice(1).match(/../g).map(x=>parseInt(x,16)));
 const colorFor=v=>{
  if(v==null)return '#c7cfce';
  const u=clamp((v-lo)/(hi-lo),0,1)*(colors.length-1),i=Math.min(colors.length-2,Math.floor(u));
  return 'rgb('+rgba[i].map((x,j)=>Math.round(x+(rgba[i+1][j]-x)*(u-i))).join(',')+')';
 };
 $('scaleName').textContent=title+', '+unit;
 $('spectrum').style.background='linear-gradient(to right,'+colors.join(',')+')';
 $('ticks').innerHTML=range(0,4).map(i=>'<span>'+fmt(lo+(hi-lo)*i/4,((hi-lo)*i/4)%1?2:0)+'</span>').join('');
 return colorFor;
}
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function cellAt(pt){return r.cells.find(c=>inside(pt,c.rect))}
function closeCity(pt,map,points,radius){
 let best=null,limit=radius;
 for(const item of points){
  const d=distance(map.project(pt),map.project([item[1],item[2]]));
  if(d<limit){best=item;limit=d}
 }
 return best;
}
function allCities(){return live?(current?.cities||[]).map(c=>[c.name,c.lon,c.lat]):geo.cities}
function locationValue(pt){return live?current?.cities.find(c=>c.lon===pt[0]&&c.lat===pt[1]):cellAt(pt)}
function display(v){
 return v==null?'—':(metric==='delta'?signed(v,1):fmt(v,metric==='precipitation_mm'?2:1))+' '+layers[metric][1];
}
function cityValue(v){
 if(v==null)return '';
 if(metric==='precipitation_mm')return fmt(v,1);
 if(metric==='wind_ms')return fmt(v,1);
 return (metric==='delta'?signed(v,1):fmt(v,Math.abs(v)<.5?1:0))+'°';
}

class GeoMap{
 constructor(id,picking=false){
  this.canvas=$(id);this.ctx=this.canvas.getContext('2d');this.picking=picking;
  this.wrap=this.canvas.parentElement;
  this.wrap.querySelectorAll('[data-zoom]').forEach(b=>b.onclick=()=>{
   if(b.dataset.zoom==='fit')this.fit(this.bounds);
   else this.zoom(+b.dataset.zoom);
  });
  const c=this.canvas;
  this.observer=new ResizeObserver(()=>{
   if(!c.clientWidth||!this.bounds)return;
   if(this.auto)this.fit(this.auto);
   else this.render();
  });
  this.observer.observe(c);
  c.onwheel=e=>{e.preventDefault();this.zoom(e.deltaY>0?.81:1.24,this.xy(e))};
  c.onkeydown=e=>{
   const dirs={ArrowUp:[0,1],ArrowDown:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]};
   if(dirs[e.key]){
    const [x,y]=dirs[e.key];this.cx+=x*45/this.sx;this.cy+=y*45/this.sy;
    this.auto=null;this.render();
   }else if(['+','=','-'].includes(e.key))this.zoom(e.key==='-'?.8:1.25);
   else if(e.key==='Home')this.fit(this.bounds);
   else return;
   e.preventDefault();
  };
  c.onpointerdown=e=>this.start(e);
  c.onpointermove=e=>this.move(e);
  c.onpointerup=e=>this.end(e);
  c.onpointercancel=()=>{this.gesture=null;this.wrap.classList.remove('dragging')};
  c.onpointerleave=()=>$('geoHint').hidden=true;
 }
 xy(e){
  const rect=this.canvas.getBoundingClientRect();
  return [e.clientX-rect.left,e.clientY-rect.top];
 }
 project([x,y]){return [this.w/2+(x-this.cx)*this.sx,this.h/2-(y-this.cy)*this.sy]}
 invert([x,y]){return [this.cx+(x-this.w/2)/this.sx,this.cy-(y-this.h/2)/this.sy]}
 limit([x,y]){
  const [w,s,e,n]=this.bounds;
  return [clamp(x,w,e),clamp(y,s,n)];
 }
 fit(box){
  this.auto=box;[this.cx,this.cy]=centre(box);
  const [w,s,e,n]=box;
  this.ratio=clamp(Math.cos(this.cy*Math.PI/180)*1.25,.48,1);
  this.sy=Math.min((this.canvas.clientWidth-36)/(e-w)/this.ratio,(this.canvas.clientHeight-38)/(n-s));
  this.sx=this.sy*this.ratio;
  this.render();
 }
 zoom(f,anchor=[this.w/2,this.h/2]){
  const [a,b,c,d]=this.bounds;
  const min=.65*Math.min((this.w-36)/(c-a)/this.ratio,(this.h-38)/(d-b));
  const p=this.invert(anchor);
  this.sy=clamp(this.sy*f,min,Math.max(1800,min*15));this.sx=this.sy*this.ratio;
  const q=this.invert(anchor);this.cx+=p[0]-q[0];this.cy+=p[1]-q[1];
  this.auto=null;this.render();
 }
 corners(){
  const [a,b,c,d]=this.box;
  return [[a,b],[a,d],[c,d],[c,b]];
 }
 start(e){
  if(this.gesture||e.button!==0)return;
  this.canvas.setPointerCapture(e.pointerId);
  $('geoHint').hidden=true;
  const xy=this.xy(e),pt=this.limit(this.invert(xy));
  const draw=this.picking&&this.draw;
  const g={xy,first:pt,draw,cx:this.cx,cy:this.cy,id:e.pointerId,moved:false};
  if(draw&&!this.anchor){
   const corners=this.corners();
   const i=corners.findIndex(p=>distance(this.project(p),xy)<=11);
   if(i!==-1){g.first=corners[(i+2)%4];g.handle=true}
  }
  if(!draw)this.wrap.classList.add('dragging');
  this.gesture=g;
 }
 move(e){
  const g=this.gesture,xy=this.xy(e);
  if(!g){
   if(!this.picking&&e.pointerType==='mouse')this.hint(xy);
   return;
  }
  if(g.id!==e.pointerId)return;
  if(distance(xy,g.xy)>4)g.moved=true;
  if(!g.moved)return;
  if(g.draw){
   this.anchor=null;this.select(g.first,this.limit(this.invert(xy)));
  }else{
   this.cx=g.cx-(xy[0]-g.xy[0])/this.sx;
   this.cy=g.cy+(xy[1]-g.xy[1])/this.sy;
   this.auto=null;this.render();
  }
 }
 end(e){
  const g=this.gesture;
  if(!g||g.id!==e.pointerId)return;
  this.gesture=null;this.wrap.classList.remove('dragging');
  const pt=this.invert(this.xy(e));
  if(g.draw){
   if(g.moved||this.anchor){
    const start=g.moved?g.first:this.anchor;
    this.anchor=null;this.select(start,this.limit(pt));
   }else{
    this.anchor=this.limit(pt);$('drawHelp').textContent='Первый угол отмечен. Нажмите на противоположный угол.';this.render();
   }
  }else if(!this.picking&&!g.moved){
   const city=closeCity(pt,this,allCities(),live?38:12);
   if(city)inspect([city[1],city[2]],city[0]);
   else if(!live)inspect(pt,'');
   else alertText('Выберите город с цветным маркером или из списка.');
  }
 }
 select([x,y],[a,b]){
  if(Math.abs(x-a)>.000001&&Math.abs(y-b)>.000001)
   fillBox([Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)]);
  else $('drawHelp').textContent='Отметьте два разных угла прямоугольника.';
 }
 hint(xy){
  const hint=$('geoHint'),pt=this.invert(xy),town=closeCity(pt,this,allCities(),live?30:10);
  const q=town?town.slice(1):pt,o=locationValue(q);
  if(!o){hint.hidden=true;return}
  hint.textContent=(town?town[0]:coord(o.lat)+'  '+coord(o.lon))+' · '+display(o[metric]);
  hint.hidden=false;
  hint.style.left=clamp(xy[0]+12,6,this.w-hint.offsetWidth-6)+'px';
  hint.style.top=Math.max(6,xy[1]-43)+'px';
 }
 render(){
  if(!this.canvas.clientWidth||!this.bounds)return;
  [this.cx,this.cy]=this.limit([this.cx,this.cy]);
  const c=this.ctx,w=this.w=this.canvas.clientWidth,h=this.h=this.canvas.clientHeight;
  const dpi=Math.min(devicePixelRatio||1,2);
  const width=Math.round(w*dpi),height=Math.round(h*dpi);
  if(this.canvas.width!==width||this.canvas.height!==height){
   this.canvas.width=width;this.canvas.height=height;
  }
  c.setTransform(dpi,0,0,dpi,0,0);
  const [l,t]=this.project([0,0]);
  const land=inside([this.cx,this.cy],[6,33,83,84]);
  c.fillStyle=land?'#d0e5ed':'#f2f5f2';c.fillRect(0,0,w,h);
  const vectorLayer=(key,fill,stroke,line=1)=>{
   if(!land)return;
   c.save();c.translate(l,t);c.scale(this.sx,-this.sy);
   if(fill){c.fillStyle=fill;c.fill(paths[key])}
   if(stroke){c.strokeStyle=stroke;c.lineWidth=line/this.sy;c.stroke(paths[key])}
   c.restore();
  };
  vectorLayer('land','#f0f0e7','#b4c5bc');
  vectorLayer('outline','#e4eddf',null);
  if(this.picking)this.footprint(c);
  else if(!live){
   c.save();
   for(const v of r.cells){
    const [w0,s,e,n]=v.rect,[x,y]=this.project([w0,n]),[X,Y]=this.project([e,s]);
    c.fillStyle=this.ink.get(v);
    c.fillRect(Math.floor(x),Math.floor(y),Math.ceil(X)-Math.floor(x),Math.ceil(Y)-Math.floor(y));
   }
   c.restore();
  }
  vectorLayer('lakes',this.picking||live?'#c5dfeb':'#c8e1edbb','#94bdcc',.65);
  if(this.sy>23)vectorLayer('rivers',null,'#5c9ebb88',.85);
  if(this.sy>90)vectorLayer('moscow',null,'#347faabb',2.3);
  vectorLayer('regions',null,'#58695466',.6);
  vectorLayer('outline',null,'#425948ad',1.2);
  this.grid(c);
  this.labels(c);
  if(this.picking)this.rectangle(c);
  else if(!live&&focusPoint){
   const [x,y]=this.project(focusPoint);
   c.beginPath();c.arc(x,y,7,0,Math.PI*2);
   c.lineWidth=2.5;c.strokeStyle='white';c.fillStyle='#094e45';c.fill();c.stroke();
  }
 }
 grid(c){
  const [w,n]=this.invert([0,0]),[e,s]=this.invert([this.w,this.h]);
  const ticks=px=>[.000001,.00001,.0001,.001,.01,.05,.1,.25,.5,1,2,5,10,20,40,90].find(v=>v*px>67)||90;
  const dx=ticks(this.sx),dy=ticks(this.sy);
  c.save();c.fillStyle='#415e64bb';c.strokeStyle='#48606220';c.lineWidth=.7;c.font='10px Segoe UI, sans-serif';
  c.beginPath();
  for(let x=Math.ceil(w/dx)*dx;x<e;x+=dx){
   const [a]=this.project([x,0]);c.moveTo(a,0);c.lineTo(a,this.h);
   if(a>10&&a<this.w-40&&Math.abs(x)<=180)c.fillText(coord(+x.toFixed(6)),a+3,14);
  }
  for(let y=Math.ceil(s/dy)*dy;y<n;y+=dy){
   const b=this.project([0,y])[1];c.moveTo(0,b);c.lineTo(this.w,b);
   if(b>28&&Math.abs(y)<=90)c.fillText(coord(+y.toFixed(6)),5,b-4);
  }
  c.stroke();c.restore();
 }
 footprint(c){
  c.fillStyle='#71b7a7aa';
  if(!r.source.masked){
   const [a,b,d,e]=this.bounds,[x,y]=this.project([a,e]);
   c.fillRect(x,y,(d-a)*this.sx,(e-b)*this.sy);return;
  }
  c.beginPath();
  for(const [lon,lat] of cat.footprint){
   const [x,y]=this.project([lon-.25,lat+.25]);
   c.rect(x,y,this.sx*.5+.25,this.sy*.5+.25);
  }
  c.fill();
 }
 labels(c){
  const currentMode=!this.picking&&live;
  const towns=currentMode?allCities():geo.cities;
  const used=[[this.w-56,8,this.w,140]];
  if(!this.picking)used.push([0,this.h-90,$('scaleName').parentElement.offsetWidth+18,this.h]);
  if(currentMode)for(const [,lon,lat] of towns){
   const [x,y]=this.project([lon,lat]);
   used.push([x-9,y-9,x+9,y+9]);
  }
  c.save();c.textBaseline='middle';c.lineJoin='round';
  for(const [name,lon,lat] of towns){
   const [x,y]=this.project([lon,lat]);
   if(x<4||x>this.w-5||y<14||y>this.h-7)continue;
   const active=!this.picking&&name===focusName&&lon===focusPoint?.[0];
   const obs=this.picking?null:locationValue([lon,lat]);
   const v=obs?.[metric];
   const tag=cityValue(v),radius=currentMode?7:2.6;
   if(!this.picking&&!live&&!obs)continue;
   const size=(name==='Москва'||active)?14:this.w<450?11:12;
   c.font=(active?'700 ':'600 ')+size+'px "Segoe UI", sans-serif';
   const label=name+(tag?'  '+tag:''),len=c.measureText(label).width+5;
   const free=(a,b)=>a>=3&&a+len<=this.w-3&&b>10&&b<this.h-8&&!used.some(u=>a<u[2]&&a+len>u[0]&&b-10<u[3]&&b+10>u[1]);
   const slots=[[x+radius+4,y-1],[x-len-radius-4,y-1]];
   if(active||currentMode)slots.push([x-len/2,y-21],[x-len/2,y+21]);
   const pos=slots.find(([a,b])=>free(a,b));
   const draw=!!pos;
   const [a,b]=pos||[0,0];
   if(!draw&&!currentMode)continue;
   c.beginPath();c.arc(x,y,radius,0,Math.PI*2);
   c.fillStyle=currentMode?scale(v):'#1b393c';c.fill();c.strokeStyle=active?'#064a3f':'white';c.lineWidth=active?2.6:1.4;c.stroke();
   if(!draw||a+len>this.w)continue;
   c.strokeStyle='#ffffffec';c.lineWidth=3.6;c.strokeText(label,a,b);
   c.fillStyle=active?'#005645':'#17363b';c.fillText(label,a,b);
   used.push([a-6,b-10,a+len+4,b+10]);
  }
  c.restore();
 }
 rectangle(c){
  const [a,b,d,e]=this.box,[x,y]=this.project([a,e]),[X,Y]=this.project([d,b]);
  c.save();c.beginPath();c.rect(0,0,this.w,this.h);c.rect(x,y,X-x,Y-y);c.fillStyle='#17312f36';c.fill('evenodd');
  c.strokeStyle='#005d4c';c.lineWidth=2.3;c.strokeRect(x,y,X-x,Y-y);
  for(const p of this.anchor?[this.anchor]:this.corners()){
   const [u,v]=this.project(p);c.fillStyle=this.anchor?'#ffce68':'#fff';
   c.beginPath();c.arc(u,v,this.anchor?7:5,0,Math.PI*2);c.fill();c.stroke();
  }
  c.restore();
 }
}

const utc=stamp=>new Date(stamp).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'UTC'})+' UTC';
function inspect(pt,name,move=false){
 focusPoint=pt;focusName=name;
 if(move){
  [atlas.cx,atlas.cy]=pt;atlas.auto=null;
  if(atlas.sy<27)atlas.zoom(27/atlas.sy);
 }
 const list=allCities(),index=list.findIndex(t=>t[0]===name&&t[1]===pt[0]);
 $('city').value=index<0?'':String(index);
 const data=locationValue(pt);
 const title=esc(name||'Точка на карте');
 let result='<h2>'+title+'</h2>';
 if(!data){
  result+='<p>'+coord(pt[1])+', '+coord(pt[0])+'</p><p>Здесь нет данных. Выберите точку на цветном слое.</p>';
 }else{
  const row=(label,value)=>'<div class="obsRow"><span>'+label+'</span><b>'+value+'</b></div>';
  result+='<p>'+(live?utc(data.time_utc):'Центр ячейки · '+coord(data.lat)+', '+coord(data.lon))+'</p>';
  result+='<strong>'+display(data[metric])+'</strong>';
  if(live){
   const code=data.weather_code;
   result+='<p>'+(code===0?'Ясно':code<=3?'Облачно':code<=48?'Туман':code<=57?'Морось':code<=67?'Дождь':code<=77?'Снег':code<=82?'Ливень':code<=86?'Снегопад':'Гроза')+'</p>';
   if(metric!=='temperature_c')result+=row('Температура',temp(data.temperature_c));
   if(metric!=='wind_ms')result+=row('Ветер',fmt(data.wind_ms,1)+' м/с');
   result+=row('Осадки за '+fmt(data.interval_s/60,0)+' мин',fmt(data.precipitation_mm,2)+' мм');
  }else{
   if(metric!=='t')result+=row('Температура',temp(data.t));
   if(metric!=='norm')result+=row('Норма',temp(data.norm));
   if(metric!=='delta')result+=row('Аномалия',temp(data.delta,true));
   if(data.reason)result+='<p>'+esc(data.reason)+'</p>';
  }
 }
 $('observation').innerHTML=result;
 atlas.render();
}
function weatherView(){
 if(!atlas)return;
 $('geoHint').hidden=true;
 const m=r.source,full=sameBox(r.box,m.bounds);
 $('archiveControls').hidden=live;$('liveControls').hidden=!live;
 $('analysisLink').hidden=live;$('liveCredit').hidden=!live;
 $('archiveMode').setAttribute('aria-pressed',!live);$('liveMode').setAttribute('aria-pressed',live);
 $('weatherCaption').textContent=live?'Сейчас в городах · Модель Open-Meteo':
  months[r.month-1]+' '+r.year+' · Среднемесячные значения · Сетка '+coord(m.step||.25);
 $('weatherSource').value=m.sha;
 $('whole').hidden=full;
 $('weatherMonth').innerHTML=$('month').innerHTML;$('weatherMonth').value=r.month;
 $('weatherYear').innerHTML=$('year').innerHTML;$('weatherYear').value=r.year;
 $('backMonth').disabled=r.year===m.start&&r.month===1;
 $('forwardMonth').disabled=r.year===m.end&&r.month===12;
 $('mapSource').textContent=live?'Open-Meteo получает только координаты городов. Повторные запросы в течение 15 минут используют сохранённый ответ.':
  m.credit+(m.masked?' · Цветом показаны ячейки суши в пределах выборки. Граница по центрам ячеек приближённая.':'')+' · Для режима «Сейчас» нужен интернет.';
 $('mapInstructions').textContent=live?'Выберите маркер города':'Нажмите на карту для просмотра значений';
 $('archiveBrief').textContent=(full?'Вся область':'Выбранный участок')+' · '+fmt(r.cells.length,0)+' яч. · '+fmt(r.area,0)+' км²';
 const keys=live?['temperature_c','wind_ms','precipitation_mm']:['t','delta','norm'];
 if(!keys.includes(metric))metric=keys[0];
 $('mapLayers').innerHTML=keys.map(key=>'<button data-key="'+key+'" aria-pressed="'+(key===metric)+'"><span></span>'+layers[key][0]+'</button>').join('');
 scale=makeScale();
 atlas.ink=live?null:new Map(r.cells.map(c=>[c,scale(c[metric])]));
 const points=allCities();
 const options=points.map(([name,x,y],i)=>({name,i,x,y})).filter(o=>live||inside([o.x,o.y],r.box)&&cellAt([o.x,o.y]));
 $('city').innerHTML=opt('','Точка на карте')+options.slice().sort((a,b)=>a.name.localeCompare(b.name,'ru')).map(o=>opt(o.i,o.name)).join('');
 $('city').disabled=!options.length;
 const key=live?'live':m.sha+r.box.join(',');
 atlas.bounds=live?regionFocus:r.box;
 if(key!==weatherKey){
  weatherKey=key;
  atlas.fit(live||europe(m)&&full?regionFocus:r.box);
  const first=options[0];
  if(first){focusPoint=[first.x,first.y];focusName=first.name}
  else {focusPoint=centre(r.cells[Math.floor(r.cells.length/2)].rect);focusName=''}
 }
 inspect(focusPoint,focusName);
}
async function fetchLive(){
 if(loadingWeather)return;
 loadingWeather=true;
 $('liveMode').disabled=$('liveReload').disabled=true;
 $('liveMode').textContent='Загрузка…';
 try{
  current=await api('api/v1/weather/current',{});
  live=true;
  $('liveStatus').textContent=(current.stale?'Сервис недоступен. Последние данные за ':'Данные за ')+utc(current.cities[0].time_utc)+' · Городов '+current.cities.length;
  weatherView();
 }catch(e){
  if(live)$('liveStatus').textContent='Обновить не удалось. На карте данные за '+utc(current.cities[0].time_utc);
  alertText(e.message);
 }finally{
  loadingWeather=false;$('liveMode').disabled=$('liveReload').disabled=false;
  $('liveMode').innerHTML=icon('sky')+'Сейчас';
 }
}
$('archiveMode').onclick=()=>{live=false;weatherView()};
$('liveMode').onclick=$('liveReload').onclick=fetchLive;
$('mapLayers').onclick=e=>{
 const b=e.target.closest('[data-key]');if(b){metric=b.dataset.key;weatherView()}
};
$('city').onchange=()=>{
 if($('city').value==='')return;
 const [name,x,y]=allCities()[+$('city').value];inspect([x,y],name,true);
};
$('weatherSource').onchange=()=>task('Открываем карту…',()=>openData(source($('weatherSource').value),'weather'));
$('weatherYear').onchange=()=>update(+$('weatherYear').value);
$('weatherMonth').onchange=()=>update(r.year,+$('weatherMonth').value);
$('backMonth').onclick=()=>update(r.month===1?r.year-1:r.year,r.month===1?12:r.month-1);
$('forwardMonth').onclick=()=>update(r.month===12?r.year+1:r.year,r.month===12?1:r.month+1);
$('weatherArea').onclick=()=>region();
$('whole').onclick=()=>update(r.year,r.month,r.source.bounds);
$('toAnalysis').onclick=()=>show('analysis');

const fields=['west','south','east','north'];
const drawHint='Протяните от одного угла до противоположного или нажмите по двум углам. Потяните за маркер, чтобы уточнить границу.';
function enableDrawing(draw){
 picker.draw=draw;picker.anchor=null;
 $('pickGeo').classList.toggle('draw',draw);
 $('drawMode').setAttribute('aria-pressed',draw);
 $('panMode').setAttribute('aria-pressed',!draw);
 $('drawHelp').textContent=draw?drawHint:'Перетащите карту, чтобы изменить вид. Вернитесь к «Выделить» для изменения границ.';
 picker.render();
}
function checkBox(){
 const box=fields.map(id=>+$(id).valueAsNumber.toFixed(6)),[w,s,e,n]=box,[a,b,c,d]=r.source.bounds;
 let error='';
 if(!(a<=w&&w<e&&e<=c&&b<=s&&s<n&&n<=d))error='Укажите прямоугольник положительной площади в пределах набора.';
 else if(r.source.masked&&!cat.footprint.some(([x,y])=>x+.25>w&&x-.25<e&&y+.25>s&&y-.25<n))error='Нет пересечения с данными. Выделите участок, захватывающий зелёные ячейки.';
 $('invalid').textContent=error;
 if(error){$('pickSummary').textContent='';return false}
 const size=6371**2*(e-w)*Math.PI/180*(Math.sin(n*Math.PI/180)-Math.sin(s*Math.PI/180));
 $('pickSummary').textContent='Площадь прямоугольника '+fmt(size,2)+' км².'+(r.source.masked?' В расчёт войдут только зелёные ячейки.':'');
 picker.box=box;
 picker.render();
 return true;
}
function fillBox(box){
 picker.anchor=null;
 fields.forEach((id,i)=>$(id).value=+box[i].toFixed(6));
 $('drawHelp').textContent=drawHint;
 checkBox();
}
function region(){
 const bounds=r.source.bounds,[a,b,c,d]=bounds,m=(b+d)/2;
 $('limits').textContent='Доступны '+boxText(bounds)+'.';
 $('presets').innerHTML='';
 const presets=[['Вся область',bounds],['Север',[a,m,c,d]],['Юг',[a,b,c,m]]];
 if(europe(r.source))presets.push(['Центр',[34,53,42,58]],['Поволжье',[44,49,54,57]],['Кавказ',[39,42,48,46]],['Балтика',[20,54,23,55.5]]);
 for(const [name,box] of presets){
  const btn=document.createElement('button');btn.className='mini';btn.type='button';btn.textContent=name;
  btn.onclick=()=>{fillBox(box);picker.fit(box);enableDrawing(true)};$('presets').append(btn);
 }
 $('region').showModal();
 picker.bounds=bounds;picker.box=r.box;
 picker.fit(r.box);
 enableDrawing(true);fillBox(r.box);
}
fields.forEach(id=>$(id).oninput=()=>{picker.anchor=null;checkBox()});
$('panMode').onclick=()=>enableDrawing(false);
$('drawMode').onclick=()=>enableDrawing(true);
$('fitBox').onclick=()=>picker.fit(picker.box);
$('boundsForm').onsubmit=e=>{
 e.preventDefault();
 if(picker.anchor){$('invalid').textContent='Укажите второй угол участка.';return}
 if(!checkBox())return;
 $('region').close();update(r.year,r.month,picker.box);
};
async function copy(value){
 try{await navigator.clipboard.writeText(value);alertText('Скопировано')}
 catch{alertText('Выделите текст и нажмите Ctrl+C.')}
}
function integrationView(){
 const body=JSON.stringify({dataset:r.source.sha,year:r.year,month:r.month,box:r.box},null,2);
 $('apiURL').textContent=location.origin+'/api/v1/';
 $('apiPort').textContent=location.port||'80';
 $('apiRequest').textContent='POST /api/v1/calculations\nContent-Type: application/json\nX-Isoterma: 1\n\n'+body;
 $('resultJSON').href='api/v1/calculations/'+r.id;
 $('copyRequest').onclick=()=>copy(body);
 $('copyId').textContent='Копировать '+r.id;
 $('copyId').onclick=()=>copy(r.id);
}
task('Открываем карту…',async()=>{
 await catalog();
 loadVectors(await api('geography.json'));
 atlas=new GeoMap('weatherMap');picker=new GeoMap('pickMap',true);
 await openData(source(cat.europe),'weather');
});
