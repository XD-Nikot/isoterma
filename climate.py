"""Monthly 2 m air temperature: readers, geodesic weights, calculations, local store."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sqlite3
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.2.0"
STEP = 0.25
RADIUS = 6371.0
FIRST, LAST = 1991, 2020
YEARS = range(FIRST, LAST + 1)
LIMIT = 2_000_000
MAX_FILE = 48 * 1024 * 1024
BASE = "1991–2020"
MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()



def require(ok, message):
    if not ok:
        raise ValueError(message)


def finite(x):
    z = float(str(x).replace(",", "."))
    require(math.isfinite(z), "Значение должно быть конечным числом.")
    return z


def convert(value, unit):
    if value is None or str(value).strip().lower() in ("", "nan", "na", "null"):
        return None
    v = finite(value) - (273.15 if unit == "K" else 0)
    require(-110 <= v <= 70, "Температура вне контрольного диапазона −110…+70 °C. Проверьте единицы.")
    return v


def parse_csv(blob):
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Ожидался CSV в кодировке UTF-8.") from None
    delim = ";" if ";" in text.partition("\n")[0] else ","
    rows = csv.DictReader(io.StringIO(text), delimiter=delim)
    need = {"year", "month", "lat", "lon", "t2m", "unit"}
    require(need.issubset(rows.fieldnames or []) and len(rows.fieldnames)==len(set(rows.fieldnames)),
            "CSV должен содержать столбцы year, month, lat, lon, t2m, unit без повторов.")
    for n,row in enumerate(rows, 2):
        try:
            require(None not in row and None not in row.values(), "Неверное число столбцов.")
            unit = row["unit"].strip().upper().replace("°","")
            require(unit in {"C","K"}, "Допустимы только °C или K.")
            yield (int(row["year"]), int(row["month"]), finite(row["lat"]), finite(row["lon"]),
                   convert(row["t2m"], unit), unit)
        except (ValueError,TypeError,OverflowError) as error:
            raise ValueError(f"Строка {n}. {error}") from None


def parse_grib(blob):
    import eccodes as ec
    require(blob.startswith(b"GRIB") and blob.rstrip().endswith(b"7777"), "Неверная сигнатура или обрыв GRIB.")
    stop=len(blob.rstrip())
    with tempfile.TemporaryFile() as tmp:
        f = getattr(tmp, 'file', tmp)
        f.write(blob)
        f.seek(0)
        while f.tell() < stop:
            start = f.tell()
            try:
                h = ec.codes_grib_new_from_file(f)
            except Exception:
                raise ValueError("Не удалось прочитать сообщение GRIB.") from None
            require(h is not None, "Не удалось прочитать конец GRIB.")
            try:
                def key(name, default=None):
                    return ec.codes_get(h, name) if ec.codes_is_defined(h, name) else default
                require(ec.codes_get_message_offset(h) == start, "Обнаружен посторонний блок внутри GRIB.")
                require(key("paramId")==167 and key("units")=="K","Нужна температура воздуха на высоте 2 м (2t, paramId 167, K).")
                require(key("gridType")=="regular_ll" and abs(key("iDirectionIncrementInDegrees",0)-STEP)<1e-6
                        and abs(key("jDirectionIncrementInDegrees",0)-STEP)<1e-6, "Для GRIB требуется регулярная сетка с шагом 0,25°.")
                day = int(key("dataDate"))
                monthly = key("stream")=="moda" or (key("edition")==2 and key("typeOfStatisticalProcessing")==0
                    and key("indicatorOfUnitForTimeRange")==3 and key("lengthOfTimeRange")==1)
                require(monthly and day%100==1 and key("dataTime")==0,
                        "Ожидаются среднемесячные поля (moda или GRIB2 за один месяц), начало месяца в 00 UTC.")
                require(0<key("numberOfPoints",0)<=4096, "Сначала ограничьте область до 4096 узлов в CDS.")
                lats = ec.codes_get_array(h,"latitudes")
                lons = ec.codes_get_array(h,"longitudes")
                values = ec.codes_get_values(h)
                missing = key("missingValue") if key("bitmapPresent") else None
                for lat,lon,t in zip(lats,lons,values,strict=True):
                    yield day//10000, day//100%100, float(lat), float(lon), convert(None if t==missing else t,"K"),"K"
            finally:
                ec.codes_release(h)


def ingest(name, blob):
    ext = Path(name).suffix.lower()
    require(0 < len(blob) <= MAX_FILE, "Файл пуст или превышает 48 МиБ.")
    require(ext in {".csv",".grib",".grb",".grib1",".grib2",".grb2"}, "Выберите файл GRIB или CSV.")
    records = parse_csv(blob) if ext==".csv" else parse_grib(blob)
    data,units,dates = {},set(),set()
    lats,lons=set(),set()
    for y,m,lat,lon,value,unit in records:
        require(1900<=y<=2100 and 1<=m<=12, "Год должен быть в пределах 1900–2100, месяц от 1 до 12.")
        require(-90<=lat<=90 and -180<=lon<360, "Координаты вне допустимых границ.")
        if lon>=180: lon-=360
        require(abs(lat*4-round(lat*4))<1e-6 and abs(lon*4-round(lon*4))<1e-6,
                "Координаты узлов должны быть кратны 0,25°.")
        lat,lon=round(lat,2),round(lon,2)
        k=(y,m,lat,lon)
        require(k not in data, f"Повтор месяца {y}-{m:02} для узла {lat:g}°, {lon:g}°.")
        data[k]=value
        units.add(unit);dates.add((y,m));lats.add(lat);lons.add(lon)
        require(len(units)==1, "В файле смешаны °C и K. Используйте одну единицу.")
        require(len(data)<=LIMIT, "Слишком много значений. Уменьшите область в запросе.")
    require(data,"В файле нет значений.")
    def axis(xs):
        return [k/4 for k in range(round(min(xs)*4),round(max(xs)*4)+1)]
    x,y=axis(lons),axis(lats)
    require(len(x)*len(y)<=4096 and len(x)<=180 and len(y)<=180,
            "Нужна единая область без перехода через 180°, до 180 узлов по оси и 4096 всего.")
    years=sorted({year for year,m in dates})
    require(len(y)*len(x)*(years[-1]-years[0]+1)*12<=LIMIT, "Слишком большой временной ряд для области.")
    bounds=[x[0],y[0],x[-1],y[-1]]
    for a in (0,1):
        if bounds[a]==bounds[a+2]:
            bounds[a]=max((-180,-90)[a],bounds[a]-STEP/2)
            bounds[a+2]=min((180,90)[a],bounds[a+2]+STEP/2)
    meta=dict(name=name,sha=hashlib.sha256(blob).hexdigest(),unit=units.pop(),count=len(data),
              empty=sum(v is None for v in data.values()), nx=len(x),ny=len(y),bounds=bounds,
              start=years[0],end=years[-1],dates=len(dates),last_month=max(dates)[1],months=sorted({m for y,m in dates}),
              lat=y[::-1],lon=x)
    return meta,data


def area(w,s,e,n):
    if e<=w or n<=s:return 0.0
    return RADIUS**2*math.radians(e-w)*(math.sin(math.radians(n))-math.sin(math.radians(s)))


def weighted(points):
    """An absent value never contributes to the denominator."""
    pairs=[(a,x) for a,x in points if a>0 and x is not None]
    denom=math.fsum(a for a,x in pairs)
    if denom==0:return None,0.0
    return math.fsum(a*x for a,x in pairs)/denom,denom


def select_box(meta,coords):
    require(type(coords)==list and len(coords)==4,"Задайте четыре границы.")
    w,s,e,n=[round(finite(v),6) for v in coords]
    a,b,c,d=meta['bounds']
    require(a<=w<e<=c and b<=s<n<=d, "Проверьте границы. Область должна находиться внутри исходной выборки и иметь положительную площадь.")
    return [v or 0.0 for v in (w,s,e,n)]


def calculate(meta,data,year,month,box):
    w,s,e,n=select_box(meta,box)
    require(meta['start']<=year<=meta['end'] and 1<=month<=12,"Месяц или год вне интервала.")
    box_area=area(w,s,e,n)
    half=meta.get("step",STEP)/2
    # The regional dataset is a sparse land grid. Its rows include NULL observations.
    domain={(lat,lon) for _,_,lat,lon in data} if meta.get("masked") else None
    nodes=[]
    for lat in meta['lat']:
        for lon in meta['lon']:
            if domain is not None and (lat,lon) not in domain:continue
            rect=[max(w,lon-half),max(s,lat-half),min(e,lon+half),min(n,lat+half)]
            a=area(*rect)
            if a<=0:continue
            base=[data.get((y,month,lat,lon)) for y in YEARS]
            miss=[y for y,v in zip(YEARS,base) if v is None]
            norm=None if miss else math.fsum(base)/len(YEARS)
            nodes.append(dict(lat=lat,lon=lon,rect=rect,area=a,norm=norm,missing=miss))
    require(nodes,"Участок не пересекает ячейки набора. Выберите область на цветном слое карты.")
    covered=math.fsum(c['area'] for c in nodes)
    total=covered if domain is not None else box_area
    require(total<=box_area*(1+1e-8) and math.isclose(covered,total,rel_tol=1e-8),
            "Ошибка геометрии. Проверьте границы поля.")
    series=[]
    for y in range(meta['start'],meta['end']+1):
        points=[]
        for cell in nodes:
            t=data.get((y,month,cell['lat'],cell['lon']))
            norm=cell['norm']
            anomaly=t-norm if t is not None and norm is not None else None
            if y==year:
                why=[]
                if norm is None:why.append(f"Неполная база ({30-len(cell['missing'])}/30)")
                if t is None:why.append("Нет значения за месяц")
                cell.update(t=t,delta=anomaly,reason=". ".join(why))
            points.append((cell['area'],anomaly))
        val,a=weighted(points)
        series.append(dict(year=y,value=val,coverage=min(100.,100*a/total),count=sum(v is not None for _,v in points)))
    valid=[c for c in nodes if c['delta'] is not None]
    means={k:weighted((c['area'],c[k]) for c in valid)[0] for k in ('t','norm')}
    pick=series[year-meta['start']]
    return dict(algorithm=VERSION,box=[w,s,e,n],year=year,month=month,cells=nodes,series=series,
                area=total,box_area=box_area,mean=pick['value'],coverage=pick['coverage'],valid=pick['count'],
                source=meta,base=BASE,**means)


SCHEMA="""
CREATE TABLE IF NOT EXISTS dataset(
  sha TEXT PRIMARY KEY, meta TEXT NOT NULL, content BLOB NOT NULL, added TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS node(
  id INTEGER PRIMARY KEY, dataset TEXT NOT NULL REFERENCES dataset(sha),
  lat REAL NOT NULL, lon REAL NOT NULL, UNIQUE(dataset,lat,lon)
);
CREATE TABLE IF NOT EXISTS observation(
  node_id INTEGER NOT NULL REFERENCES node(id),
  year INTEGER NOT NULL, month INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
  temp_c REAL, PRIMARY KEY(node_id,month,year)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS run(
  id TEXT PRIMARY KEY, dataset TEXT NOT NULL REFERENCES dataset(sha),
  year INTEGER NOT NULL, month INTEGER NOT NULL, bounds TEXT NOT NULL,
  version TEXT NOT NULL, created TEXT NOT NULL, snapshot TEXT NOT NULL,
  UNIQUE(dataset,year,month,bounds,version)
);
CREATE INDEX IF NOT EXISTS run_created ON run(created DESC);
PRAGMA user_version=1;
"""


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


class Store:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(exist_ok=True,parents=True)
        with self.connection() as db:
            schema=db.execute("PRAGMA user_version").fetchone()[0]
            require(schema<=1, "Эта база создана более новой версией приложения.")
            if schema==0:
                db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA+"\nCOMMIT;")

    @contextmanager
    def connection(self):
        db=sqlite3.connect(self.path,timeout=25)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:yield db
        finally:db.close()

    def load(self,name,blob,credit=None):
        sha=hashlib.sha256(blob).hexdigest()
        with self.connection() as db:
            found=db.execute("SELECT meta FROM dataset WHERE sha=?",(sha,)).fetchone()
            if found:return json.loads(found[0])
        meta,values=ingest(name,blob)
        meta['credit']=credit or "Пользовательский файл"
        meta['added']=stamp()
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            cur=db.execute("INSERT OR IGNORE INTO dataset VALUES (?,?,?,?)",(sha,json.dumps(meta,ensure_ascii=False),blob,meta['added']))
            if not cur.rowcount:return json.loads(db.execute("SELECT meta FROM dataset WHERE sha=?",(sha,)).fetchone()[0])
            ids={}
            for lat in meta['lat']:
                for lon in meta['lon']:
                    ids[lat,lon]=db.execute("INSERT INTO node(dataset,lat,lon) VALUES(?,?,?)",(sha,lat,lon)).lastrowid
            db.executemany("INSERT INTO observation VALUES(?,?,?,?)",
                           ((ids[la,lo],y,m,v) for (y,m,la,lo),v in values.items()))
        return meta

    def load_regional(self,folder):
        """Load only the shipped, checksum-verified wide CSV. Do not infer a sparse grid on uploads."""
        path=Path(folder)/"europe-russia.csv"
        info=json.loads(path.with_suffix(".json").read_bytes())
        blob=path.read_bytes()
        sha=hashlib.sha256(blob).hexdigest()
        require(sha==info["sha256"],"Изменилась контрольная сумма набора CRU TS.")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT meta FROM dataset WHERE sha=?",(sha,)).fetchone()
            if old:return json.loads(old[0])
            dates=[(y,m) for y in range(1991,2025) for m in range(1,13)]
            rows=csv.reader(io.TextIOWrapper(io.BytesIO(blob),encoding="utf8"),delimiter=";")
            require(next(rows)==["lat","lon"]+[f"{y}-{m:02}" for y,m in dates],"Неверные даты CRU TS.")
            coords=[(float(row[0]),float(row[1])) for row in rows]
            require(len(coords)==len(set(coords))==info["nodes"],"Неверные координаты CRU TS.")
            x=sorted({lon for lat,lon in coords})
            y=sorted({lat for lat,lon in coords},reverse=True)
            meta=dict(sha=sha,name=path.name,credit=info["credit"],step=.5,masked=True,unit="C",
                      count=len(coords)*len(dates),empty=info["missing"],nodes=len(coords),
                      start=1991,end=2024,months=list(range(1,13)),last_month=12,dates=len(dates),
                      lat=y,lon=x,nx=len(x),ny=len(y),added=stamp(),
                      bounds=[x[0]-.25,y[-1]-.25,x[-1]+.25,y[0]+.25])
            db.execute("INSERT INTO dataset VALUES (?,?,?,?)",(sha,json.dumps(meta),blob,meta["added"]))
            rows=csv.reader(io.TextIOWrapper(io.BytesIO(blob),encoding="utf8"),delimiter=";")
            next(rows)
            for (lat,lon), row in zip(coords,rows,strict=True):
                node=db.execute("INSERT INTO node(dataset,lat,lon) VALUES(?,?,?)",(sha,lat,lon)).lastrowid
                db.executemany("INSERT INTO observation VALUES(?,?,?,?)",
                               ((node,yr,mo,float(t) if t else None)
                                for (yr,mo),t in zip(dates,row[2:],strict=True)))
            return meta

    def catalog(self):
        with self.connection() as db:
            return [json.loads(m) for m, in db.execute("SELECT meta FROM dataset ORDER BY added DESC")]

    def getfile(self,sha):
        with self.connection() as db:
            row=db.execute("SELECT meta,content FROM dataset WHERE sha=?",(sha,)).fetchone()
            require(row,"Файл не найден.")
            return json.loads(row[0]),row[1]

    def history(self,limit=80):
        with self.connection() as db:
            db.row_factory=sqlite3.Row
            return [dict(row) for row in db.execute("SELECT id,dataset,year,month,bounds,version,created FROM run ORDER BY created DESC LIMIT ?",(limit,))]

    def snapshot(self,identifier):
        with self.connection() as db:
            row=db.execute("SELECT snapshot FROM run WHERE id=?",(identifier,)).fetchone()
            require(row,"Расчёт не найден.")
            return json.loads(row[0])

    def run(self,sha,year,month,bounds):
        require(type(year) is int and type(month) is int and 1<=month<=12,"Некорректная дата.")
        with self.connection() as db:
            rec=db.execute("SELECT meta FROM dataset WHERE sha=?",(sha,)).fetchone()
            require(rec,"Набор не найден.")
            meta=json.loads(rec[0])
            box=select_box(meta,bounds)
            args=(sha,year,month,json.dumps(box),VERSION)
            identifier=hashlib.sha256(json.dumps(args).encode()).hexdigest()[:16].upper()
            def cached():
                prev=db.execute("SELECT snapshot,dataset,year,month,bounds,version FROM run WHERE id=?",(identifier,)).fetchone()
                if not prev:return None
                require(prev[1:]==args,"Конфликт номера расчёта. Обратитесь к разработчику.")
                return json.loads(prev[0])
            old=cached()
            if old is not None:return old
            half=meta.get("step",STEP)/2
            values={(y,month,lat,lon):v for y,lat,lon,v in db.execute("""
              SELECT o.year,n.lat,n.lon,o.temp_c FROM node n JOIN observation o ON o.node_id=n.id
              WHERE n.dataset=? AND o.month=? AND n.lat>? AND n.lat<? AND n.lon>? AND n.lon<?""",
              (sha,month,box[1]-half,box[3]+half,box[0]-half,box[2]+half))}
            out=calculate(meta,values,year,month,box)
            out.update(id=identifier,created=stamp())
            db.execute("INSERT OR IGNORE INTO run VALUES (?,?,?,?,?,?,?,?)",
                       (identifier,*args,out['created'],json.dumps(out,ensure_ascii=False,allow_nan=False)))
            return cached()

