"""Изотерма. Однопользовательское приложение на 127.0.0.1."""
from __future__ import annotations
import argparse, json, os, sys, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from climate import Store, MAX_FILE, VERSION, require
from verification import files_for_run
from reports import pdf_report, cell_csv, series_csv
from public_api import PREFIX, serve_api
from weather import Weather

ROOT = Path(__file__).resolve().parent
DEFAULT_HOME = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Isoterma"
DEMO = "ERA5 · Open-Meteo · среднее по часам UTC"
STATIC = {"":("index.html","text/html; charset=utf-8"),"app.js":("app.js","text/javascript; charset=utf-8"),
          "maps.js":("maps.js","text/javascript; charset=utf-8"),"maps.css":("maps.css","text/css; charset=utf-8"),
          "geography.json":("geography.json","application/json; charset=utf-8"),
          "style.css":("style.css","text/css; charset=utf-8"),"mark.svg":("mark.svg","image/svg+xml")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def send(self, data, mime="application/json; charset=utf-8", filename=None, code=200):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        if filename:
            self.send_header("Content-Disposition","attachment; filename*=UTF-8''"+quote(filename,safe=""))
        self.end_headers()
        self.wfile.write(data)

    def dispatch(self):
        host=self.headers.get("Host","")
        if host!=self.server.local_host or self.headers.get('Sec-Fetch-Site','none') not in ('same-origin','none'):
            return self.send({"error":"Только локальный доступ."},code=403)
        self.server.last=time.monotonic()
        db=self.server.db
        path=urlsplit(self.path).path.lstrip("/")
        if self.headers.get('Origin','http://'+host)!='http://'+host:
            return self.send({"error":"Только локальный доступ."},code=403)
        if self.command=="POST":
            if self.headers.get("X-Isoterma")!="1":
                return self.send({"error":"Запрос не из приложения."},code=403)
            length=int(self.headers.get("Content-Length","0"))
            if path.startswith(PREFIX) and length>16384:
                return self.send({"error":"Размер JSON ограничен 16 КиБ."},code=413)
            require(0<=length<=MAX_FILE, "Размер загрузки ограничен 48 МиБ.")
            data=self.rfile.read(length)
            if path.startswith(PREFIX):
                return serve_api(self,path,data)
            if path=="api/load":
                name=unquote(self.headers.get("X-Filename","")).replace("\\","/").split("/")[-1]
                require(1<=len(name)<=240 and not any(ord(x)<32 for x in name),"Недопустимое имя файла.")
                return self.send(db.load(name,data))
            if path=="api/calculate":
                args=json.loads(data)
                require(isinstance(args,dict) and isinstance(args.get('dataset'),str),"Выберите набор данных.")
                return self.send(db.run(args["dataset"],args["year"],args["month"],args["box"]))
            if path=="api/stop":
                if self.server.container:return self.send({"ok":True})
                self.send({"ok":True})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
        elif path.startswith(PREFIX):
            return serve_api(self,path,None)
        elif path in STATIC:
            file,kind=STATIC[path]
            return self.send((ROOT/"static"/file).read_bytes(),kind)
        elif path=="isoterma.epf":
            return self.send((ROOT/"1C"/"Изотерма.epf").read_bytes(),"application/octet-stream","Изотерма.epf")
        elif path=="sample.csv":return self.send((ROOT/"data"/"sample.csv").read_bytes(),"text/csv; charset=utf-8","sample.csv")
        elif path=="api/health":return self.send(dict(status="ok",version=VERSION))
        elif path=="api/catalog":
            return self.send(dict(items=db.catalog(),default=self.server.default,version=VERSION,container=self.server.container,
                                  river=self.server.river,europe=self.server.europe,footprint=self.server.footprint))
        elif path=="api/history":return self.send(db.history())
        elif path=="api/ping":return self.send({"ok":True})
        elif path.startswith("api/source/"):
            meta,data=db.getfile(path.split("/")[-1])
            return self.send(data,"application/octet-stream",meta['name'])
        elif path.startswith("api/result/"):
            token,_,ext=path.split("/")[-1].partition(".")
            r=db.snapshot(token)
            label=f"Isoterma_{r['year']}-{r['month']:02}_{token}"
            if ext=="check":return self.send(files_for_run(db,token))
            if ext=="zip":return self.send(files_for_run(db,token,True),"application/zip",label+".zip")
            if ext=="pdf":return self.send(pdf_report(r),"application/pdf",label+".pdf")
            if ext=="csv":return self.send(cell_csv(r),"text/csv; charset=utf-8",label+".csv")
            if ext=="series":return self.send(series_csv(r),"text/csv; charset=utf-8",label+"_series.csv")
            if not ext:return self.send(r)
        self.send({"error":"Запись не найдена."},code=404)

    def handle_call(self):
        try:self.dispatch()
        except (BrokenPipeError, ConnectionResetError):pass
        except (ValueError,TypeError,KeyError,RecursionError,OverflowError) as exc:self.send({"error":str(exc)[:280]},code=400)
        except Exception:
            self.server.log_error()
            self.send({"error":"Ошибка обработки файла. Проверьте формат, журнал и свободное место."},code=500)
    do_GET=do_POST=handle_call


def serve():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int)
    p.add_argument("--home",type=Path,default=DEFAULT_HOME)
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--container",action="store_true",help="Use only behind a loopback port mapping")
    args=p.parse_args()
    if args.container:require(args.port and args.no_browser,"Container mode needs --no-browser and --port.")
    db=Store(args.home/"climate.sqlite3")
    blob=(ROOT/"data"/"moscow-era5.grib").read_bytes()
    meta=db.load("moscow-era5.grib",blob,DEMO)
    require(meta["sha"]==json.loads((ROOT/"data"/"moscow-era5.json").read_text(encoding="utf8"))['sha256'],
            "Контрольная сумма встроенного набора не совпала.")
    preferred=args.port is None and not args.no_browser
    try:
        http=ThreadingHTTPServer(("0.0.0.0" if args.container else "127.0.0.1",8765 if preferred else (args.port or 0)),Handler)
    except OSError:
        if not preferred:raise
        http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    with http as srv:
        srv.db=db
        srv.container=args.container
        srv.river=json.loads((ROOT/"data"/"river.json").read_text(encoding="utf-8-sig"))
        srv.default=meta["sha"]
        srv.europe=db.load_regional(ROOT/"data")["sha"]
        with db.connection() as con:
            srv.footprint=con.execute("SELECT lon,lat FROM node WHERE dataset=? ORDER BY lat DESC,lon", (srv.europe,)).fetchall()
        srv.weather=Weather(json.loads((ROOT/"static"/"geography.json").read_bytes()))
        srv.local_host="127.0.0.1:"+str(srv.server_port)
        srv.last=time.monotonic()
        def log_error():
            with (args.home/"error.log").open("a",encoding="utf8") as file:traceback.print_exc(file=file)
        srv.log_error=log_error
        url="http://"+srv.local_host+"/"
        if sys.stdout:print(url,flush=True)
        if not args.no_browser:
            webbrowser.open(url)
            def idle():
                while time.monotonic()-srv.last<600:time.sleep(15)
                srv.shutdown()
            threading.Thread(target=idle,daemon=True).start()
        srv.serve_forever(poll_interval=.3)


if __name__=="__main__":
    try:serve()
    except KeyboardInterrupt:pass
    except Exception:
        if not getattr(sys,'frozen',False):raise
        DEFAULT_HOME.mkdir(exist_ok=True,parents=True)
        path=DEFAULT_HOME/"startup.log"
        path.write_text(traceback.format_exc(),encoding="utf-8")
        import ctypes
        ctypes.windll.user32.MessageBoxW(0,"Не удалось запустить приложение. Подробности в файле "+str(path),"Изотерма",16)
