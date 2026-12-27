"""Real application loading and subsetting. Only the 5x5 source is physical data."""
import csv,sys,subprocess,tempfile,time,json,hashlib,math
from pathlib import Path
import numpy as np
import psutil
import eccodes as ec
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from climate import Store
from reports import pdf_report
SRC=ROOT/'data/moscow-era5.grib'
clock=time.perf_counter

def build(n,dst):
    if n==5:return SRC
    with SRC.open('rb') as f,dst.open('wb') as out:
        while (h:=ec.codes_grib_new_from_file(f)) is not None:
            try:
                values=np.tile(ec.codes_get_values(h).reshape(5,5),(math.ceil(n/5),math.ceil(n/5)))[:n,:n]
                for k,v in [('Ni',n),('Nj',n),('latitudeOfLastGridPointInDegrees',56-.25*(n-1)),
                            ('longitudeOfLastGridPointInDegrees',37+.25*(n-1))]:ec.codes_set(h,k,v)
                ec.codes_set_values(h,values.ravel());ec.codes_write(h,out)
            finally:ec.codes_release(h)
    return dst

def trial(n,src,path):
    db=Store(path)
    t=clock()
    meta=db.load(src.name,src.read_bytes())
    loaded=clock()
    r=db.run(meta['sha'],2024,7,meta['bounds'])
    computed=clock()
    path.with_suffix('.pdf').write_bytes(pdf_report(r))
    end=clock()
    ref=db.run(meta['sha'],2024,7,[37,55,38,56])
    small=clock()
    repeat=db.run(meta['sha'],2024,7,meta['bounds'])
    cached=clock()
    assert repeat==r and r['valid']==n*n and meta['count']==408*n*n
    assert abs(ref['mean']-2.13639190243)<1e-6
    with db.connection() as c:
        assert c.execute('PRAGMA integrity_check').fetchone()==('ok',)
    return dict(n=n,count=meta['count'],bytes=src.stat().st_size,load_s=loaded-t,calc_s=computed-loaded,
                pdf_s=end-computed,total_s=end-t,subset_s=small-end,cached_s=cached-small,
                max_rss_mib=psutil.Process().memory_info().peak_wset/2**20,db_bytes=path.stat().st_size)

if __name__=='__main__':
    if len(sys.argv)>1:
        print(json.dumps(trial(int(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]))))
    else:
        with tempfile.TemporaryDirectory() as loc,(ROOT/'evidence/ingestion.csv').open('w',encoding='utf-8-sig',newline='') as log:
            d=Path(loc);csvout=None
            for n in (5,16,32,64):
                src=build(n,d/f'grid-{n}.grib')
                for rep in range(1,4):
                    result=json.loads(subprocess.check_output([sys.executable,__file__,str(n),str(src),str(d/f'db-{n}-{rep}.sqlite3')]))
                    result['rep']=rep
                    if not csvout:
                        csvout=csv.DictWriter(log,fieldnames=result.keys());csvout.writeheader()
                    csvout.writerow(result);log.flush()
                    print(n,rep,result['total_s'],result['max_rss_mib'],flush=True)
