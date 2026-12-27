"""Static, network-free report rendered from the immutable run snapshot."""
import csv, io, os, threading
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from climate import MONTHS

LOCK=threading.Lock()
COLORS=['#185787','#4c91be','#92c4de','#c7e2ef','#f4f2ea','#f7d1ac','#f19e69','#d96043','#9e292d']

def palette(v):
    if v is None:return '#e6e9ec'
    n=max(0,min(8,4+v))
    i=min(7,int(n))
    a,b=COLORS[i:i+2]
    return '#'+''.join('%02x'%round(int(a[j:j+2],16)*(1-n+i)+int(b[j:j+2],16)*(n-i)) for j in (1,3,5))

def export(r,series=False):
    s=io.StringIO(newline='')
    out=csv.writer(s,delimiter=';',lineterminator='\r\n')
    src=r['source']
    prefix=['run_id','algorithm','source_sha256','source_name','origin','input_unit','base_period','west','south','east','north','month']
    common=[r['id'],r['algorithm'],src['sha'],src['name'],src['credit'],src['unit'],r['base'],*r['box'],r['month']]
    def val(x):
        if x is None:return ''
        if isinstance(x,float):return repr(x).replace('.',',')
        if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')):return "'"+x
        return x
    def emit(row):out.writerow([val(v) for v in common+row])
    if series:
        out.writerow(prefix+['year','anomaly_C','coverage_pct','valid_cells'])
        for a in r['series']:emit([a['year'],a['value'],a['coverage'],a['count']])
    else:
        out.writerow(prefix+['year','lat','lon','temperature_C','normal_C','anomaly_C','area_km2','weight_km2','base_count','missing_years','reason','area_anomaly_C','coverage_pct'])
        for a in r['cells']:
            emit([r['year'],a['lat'],a['lon'],a['t'],a['norm'],a['delta'],a['area'],a['area'] if a['delta'] is not None else 0.0,
                  30-len(a['missing'])," ".join(map(str,a['missing'])),a['reason'],r['mean'],r['coverage']])
    return s.getvalue().encode('utf-8-sig')

def cell_csv(r):return export(r)
def series_csv(r):return export(r,True)

def ensure_fonts():
    if 'Climate' in pdfmetrics.getRegisteredFontNames():return
    for folder,normal,bold in [(Path(os.getenv('WINDIR','C:/Windows'))/'Fonts','arial.ttf','arialbd.ttf'),
                                (Path('/usr/share/fonts/truetype/dejavu'),'DejaVuSans.ttf','DejaVuSans-Bold.ttf')]:
        if (folder/normal).exists():
            pdfmetrics.registerFont(TTFont('Climate',str(folder/normal)))
            pdfmetrics.registerFont(TTFont('ClimateB',str(folder/bold)))
            return
    raise ValueError('Для PDF установите шрифт Arial или DejaVu Sans.')

def pdf_report(r):
    with LOCK:
        ensure_fonts()
        return _render(r)

def _render(r):
    buf=io.BytesIO()
    p=canvas.Canvas(buf,pagesize=A4)
    W,H=A4
    p.setTitle(f"Изотерма • {MONTHS[r['month']-1]} {r['year']} • {r['id']}")
    p.setAuthor('Изотерма')
    ink,muted,teal,rule='#163834','#536866','#096955','#D6E3E0'
    def box(x,t,w,h,color):
        p.setFillColor(HexColor(color));p.rect(x,H-t-h,w,h,fill=1,stroke=0)
    def text(x,t,label,size=10,bold=False,color=ink,pos='left',limit=530):
        font='ClimateB' if bold else 'Climate'
        size=min(size,limit*size/max(pdfmetrics.stringWidth(str(label),font,size),.01))
        p.setFillColor(HexColor(color));p.setFont(font,size)
        {'left':p.drawString,'center':p.drawCentredString,'right':p.drawRightString}[pos](x,H-t,str(label))
    def fmt(v,sign=False,n=2):
        return 'нет данных' if v is None else format(v,('+' if sign else '')+'.'+str(n)+'f').replace('.',',').replace('-','−')
    data=r['source']
    w,s,e,n=r['box']
    text(33,40,'ИЗОТЕРМА    /    КЛИМАТИЧЕСКАЯ СВОДКА',10,True,teal)
    text(562,40,'№ '+r['id'],9,False,muted,'right')
    box(33,53,529,1,rule)
    text(33,85,f"{MONTHS[r['month']-1]} {r['year']}  ·  Температура воздуха на высоте 2 м",18,True)
    step=str(data.get("step",.25)).replace(".",",")
    text(33,106,f"Широта {s:.10g}° … {n:.10g}°     Долгота {w:.10g}° … {e:.10g}°     База {r['base']} гг.     Сетка {step}°",10,False,muted)
    box(33,124,529,65,'#eff6f3')
    for j,(label,value) in enumerate([('Аномалия, °C',fmt(r['mean'],True)),('Температура, °C',fmt(r['t'])),('Норма, °C',fmt(r['norm'])),('Покрытие',fmt(r['coverage'],n=2)+' %')]):
        x=45+131*j;text(x,145,label,9,False,muted);text(x,172,value,17,True,teal if j==0 else ink,limit=116)
    text(33,218,'Аномалии по ячейкам, °C',12,True)
    text(562,218,f"Учтено {r['valid']} из {len(r['cells'])} ячеек",9,False,muted,'right')
    X,Y,A,B=78,235,325,176
    def xy(x,y):return X+(x-w)/(e-w)*A,Y+(n-y)/(n-s)*B
    for v in r['cells']:
        x0,y0,x1,y1=v['rect']
        l,t=xy(x0,y1);right,bot=xy(x1,y0);cw=right-l;ch=bot-t
        z=v['delta']
        box(l,t,max(.1,cw-.65),max(.1,ch-.65),palette(z))
        if z is None:
            p.saveState()
            path=p.beginPath();path.rect(l,H-bot,cw,ch);p.clipPath(path,stroke=0)
            p.setStrokeColor(HexColor('#92a2a5'));p.setLineWidth(.5)
            for k in range(-int(ch),int(cw)+1,6):p.line(l+k,H-bot,l+k+ch,H-t)
            p.restoreState()
        elif cw>24 and ch>11:
            text(l+cw/2,t+ch/2+3,fmt(z,True,1),8.5,True,'#ffffff' if abs(z)>2.65 else ink,'center',cw-2)
    for lat in (s,(s+n)/2,n):text(70,xy(w,lat)[1]+3,f'{lat:g}°',8,False,muted,'right',39)
    for lon in (w,(w+e)/2,e):text(xy(lon,n)[0],426,f'{lon:g}°',8,False,muted,'center')
    for j in range(9):
        box(440,235+j*16,16,16,palette(4-j))
        text(463,246+j*16,['≥ +4','+3','+2','+1','0','−1','−2','−3','≤ −4'][j],8)
    text(439,396,'Штриховка означает',8,False,muted)
    text(439,407,'отсутствие данных.',8,False,muted)
    text(33,461,'Аномалия за выбранный месяц по годам, °C',12,True)
    ser=r['series']
    lim=max(1,int(max(abs(v['value'] or 0) for v in ser))+1)
    x0=62;dx=496/len(ser)
    for val in (-lim,0,lim):
        y=535-val/lim*48
        text(55,y+3,str(val),8,False,muted,'right')
        box(x0,y,496,.65,rule if val else muted)
    for i,v in enumerate(ser):
        value=v['value'];x=x0+(i+.5)*dx;chosen=v['year']==r['year']
        if value is not None:
            h=value/lim*48
            box(x-.36*dx,min(535,535-h),.72*dx,max(.65,abs(h)),teal if chosen else ('#DA6C42' if value>=0 else '#4383A9'))
        else:text(x,538,'×',8,True,muted,'center')
        if chosen:box(x-dx*.38,588,dx*.76,2,teal)
        if i==0 or i==len(ser)-1 or (v['year']%5==0 and min(i,len(ser)-1-i)*dx>25 and dx>5):
            text(x,602,str(v['year']),8,chosen,ink,'center')
    text(33,620,'Зелёный маркер указывает год сводки. Знак × означает, что нет пригодных ячеек.',8.5,False,muted)
    box(33,639,529,1,rule)
    text(33,662,'Параметры расчёта',11,True)
    text(33,681,f"Источник  ·  {data['credit']}",9)
    text(33,697,f"Файл  ·  {data['name'][:80]}     Единица на входе  ·  {data['unit']}     Версия  ·  {r['algorithm']}",9)
    text(33,713,f"SHA-256  ·  {data['sha']}",8,False,muted)
    text(33,732,f"Норма вычисляется по 30 годам. Площадь участка {fmt(r['area'])} км². Вес учтённой ячейки равен площади пересечения.",9)
    text(33,748,'Исключённые ячейки не участвуют в среднем и норме участка. Подробности расчёта приведены в CSV.',9)
    text(33,764,f"Расчёт сохранён {r['created'][:19].replace('T',' ')} UTC. Время на оси соответствует календарным годам.",8.7,False,muted)
    box(33,780,529,1,rule)
    if data.get('masked'):
        text(33,799,'CRU TS 4.09, Open Government Licence. Маска по Natural Earth. Площадь и покрытие даны по ячейкам выборки.',8,False,muted)
        text(33,811,'https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.09/   ·   Полная площадь прямоугольника '+fmt(r['box_area'])+' км².',8,False,muted)
    elif 'Open-Meteo' in data['credit']:
        text(33,799,'ERA5 / Copernicus Climate Change Service, обработка Open-Meteo и «Изотерма». CC BY 4.0.',8,False,muted)
        text(33,811,'https://github.com/open-meteo/open-data    ·    https://creativecommons.org/licenses/by/4.0/',8,False,muted)
    else:text(33,799,'Происхождение загруженного файла указывает поставщик. Контрольная сумма идентифицирует версию.',8,False,muted)
    p.showPage();p.save()
    return buf.getvalue()
