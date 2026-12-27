"""Packaged Windows EXE. Five new profiles and five restarts, local history and HTTP load."""
import json,sys,time,tempfile,subprocess,os,hashlib,zipfile,shutil,csv,socket,concurrent.futures,statistics
from pathlib import Path
from contextlib import contextmanager
import psutil
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tests.test_http import request
from tools.backup import backup
from climate import Store,VERSION
OUT=ROOT/'evidence'
EXE=ROOT/'Изотерма.exe'
CLOCK=time.perf_counter

@contextmanager
def live(profile,exe=EXE):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    base='http://127.0.0.1:'+str(port)+'/api/'
    t=CLOCK()
    p=subprocess.Popen([str(exe),'--no-browser','--port',str(port),'--home',str(profile)],creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        while CLOCK()-t<60 and p.poll() is None:
            with socket.socket() as sock:
                sock.settimeout(.05)
                if sock.connect_ex(('127.0.0.1',port))==0:
                    catalog=request(base+'catalog')
                    break
            time.sleep(.025)
        else:raise TimeoutError('Startup')
        ready=CLOCK()
        m=next(k for k in catalog['items'] if k['sha']==catalog['default'])
        args=dict(dataset=m['sha'],year=2024,month=7,box=m['bounds'])
        r=request(base+'calculate',args)
        dest=profile/'control.pdf'
        dest.write_bytes(request(base+'result/'+r['id']+'.pdf'))
        finish=CLOCK()
        assert dest.read_bytes()[:5]==b'%PDF-' and r['algorithm']==VERSION
        assert abs(r['mean']-2.1363919024)<1e-6
        yield base,r,args,[ready-t,finish-t,finish-ready]
    finally:
        if p.poll() is None:
            try:request(base+'stop',{})
            finally:p.wait(timeout=15)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        with (OUT/'deploy.csv').open('w',encoding='utf-8-sig',newline='') as f:
            out=csv.writer(f);out.writerow(['pair','profile','ready_s','to_pdf_s','pdf_after_ready_s','id','bytes'])
            for i in range(1,6):
                profile=tmp/f'profile {i}'
                for mode in ('empty','restart'):
                    with live(profile) as (url,r,args,times):
                        if mode=='empty':created=r['created']
                        assert r['created']==created
                        print(i,mode,times,flush=True)
                        out.writerow([i,mode,*times,r['id'],(profile/'climate.sqlite3').stat().st_size])
                    f.flush()
        with live(profile) as (url,r,args,times):
            def query(i):
                y=1991+i%34
                m=1+(i//34)%12
                begin=CLOCK()
                q=request(url+'calculate',{**args,'year':y,'month':m})
                elapsed=CLOCK()-begin
                assert q['year']==y and q['month']==m and q['mean']==q['series'][y-1991]['value'] and q['valid']==25
                return i,y,m,q['id'],elapsed*1000
            loads=[]
            with (OUT/'http.csv').open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.writer(f);writer.writerow(['series','workers','seq','year','month','id','ms'])
                for mode,workers in [('new',4),('warm',1),('warm',4)]:
                    start=CLOCK()
                    with concurrent.futures.ThreadPoolExecutor(workers) as pool:items=list(pool.map(query,range(204)))
                    elapsed=CLOCK()-start
                    times=sorted(w[-1] for w in items)
                    if mode=='new':ids=[t[3] for t in items]
                    else:assert ids==[t[3] for t in items]
                    for w in items:writer.writerow([mode,workers,*w])
                    loads.append(dict(mode=mode,workers=workers,seconds=elapsed,count=len(items),
                                      rps=len(items)/elapsed,median_ms=statistics.median(times),p95_ms=times[193],max_ms=max(times)))
            before=CLOCK()
            restored=tmp/'восстановление'
            counts=backup(profile/'climate.sqlite3',restored/'climate.sqlite3')
            duration=CLOCK()-before
            assert counts['run']==205
            assert len(request(url+'history'))==80
        with live(restored) as (b,copy,params,ts):
            assert r==copy
            assert request(b+'result/'+ids[0])['id']==ids[0]
        report={'load':loads,'backup_seconds':duration,'backup_bytes':(restored/'climate.sqlite3').stat().st_size,
                'counts':counts,'restored':True,'restore_to_pdf_s':ts[1]}
        (OUT/'service.json').write_text(json.dumps(report,indent=2))
        print(report)
if __name__=='__main__':main()
