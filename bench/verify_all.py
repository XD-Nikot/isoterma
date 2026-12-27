"""Full cross-check without the application's GRIB reader or area/mean functions."""
import sys,csv,json,tempfile,math,sqlite3,time
from pathlib import Path
import xarray as xr
import numpy as np
import eccodes as ec
import dask,psutil,platform
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from climate import Store, VERSION
from app import DEMO
from tools.check_export import validate
from verification import parse
from reports import cell_csv,series_csv
OUT=ROOT/'evidence'
GRIB=ROOT/'data/moscow-era5.grib'
def reference():
    cube=np.full((34,12,5,5),np.nan)
    with GRIB.open('rb') as f:
        while (h:=ec.codes_grib_new_from_file(f)) is not None:
            try:
                date=ec.codes_get(h,'dataDate')
                for p in ec.codes_grib_get_data(h):
                    i=round((56-p['lat'])*4)
                    j=round((p['lon']-37)*4)
                    key=(date//10000-1991,(date//100)%100-1,i,j)
                    assert np.isnan(cube[key])
                    cube[key]=p['value']-273.15
            finally:ec.codes_release(h)
    assert np.isfinite(cube).all()
    t=xr.DataArray(cube,dims=['year','month','lat','lon'])
    norm=t[:30].mean('year',skipna=False)
    a=t-norm
    # Independent area weights using cos(midpoint) times sin(half span).
    lat=np.array([56,55.875,55.625,55.375,55.125,55])
    lon=np.array([37,37.125,37.375,37.625,37.875,38])
    strips=2*np.cos(np.deg2rad((lat[:-1]+lat[1:])/2))*np.sin(np.deg2rad(-np.diff(lat)/2))
    w=xr.DataArray(6371.**2*np.outer(strips,np.deg2rad(np.diff(lon))),dims=['lat','lon'])
    return a.values,a.weighted(w).mean(['lat','lon']).values,w.values


def main():
    a,ref,w=reference()
    with tempfile.TemporaryDirectory() as path:
        db=Store(Path(path)/'test.db')
        start=time.perf_counter()
        m=db.load(GRIB.name,GRIB.read_bytes(),DEMO)
        elapsed=time.perf_counter()-start
        rows=[]
        sql="""SELECT o.year,n.lat,n.lon,o.temp_c FROM node n JOIN observation o ON o.node_id=n.id
              WHERE n.dataset=? AND o.month=? AND n.lat>? AND n.lat<? AND n.lon>? AND n.lon<?"""
        with db.connection() as link:
            plan=link.execute('EXPLAIN QUERY PLAN '+sql,(m['sha'],7,54.875,56.125,36.875,38.125)).fetchall()
            counts=[link.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in ['dataset','node','observation','run']]
            tables=link.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
        for i in range(34):
            for j in range(12):
                t=time.perf_counter()
                r=db.run(m['sha'],1991+i,1+j,m['bounds'])
                calc_ms=(time.perf_counter()-t)*1000
                val,pct,n,area=validate(parse(cell_csv(r)),parse(series_csv(r)),quiet=True)
                assert n==25 and abs(float(pct)-100)<1e-6
                diff=abs(r['mean']-ref[i,j])
                delta=max(abs(c['delta']-x) for c,x in zip(r['cells'],a[i,j].ravel(),strict=True))
                ad=max(abs(c['area']-x) for c,x in zip(r['cells'],w.ravel(),strict=True))
                mismatch=abs(r['mean']-float(val))
                assert max(diff,delta,ad,mismatch)<1e-6
                rows.append([r['year'],r['month'],r['id'],r['mean'],ref[i,j],diff,delta,ad,mismatch,calc_ms])
        with db.connection() as link:
            integrity=link.execute('PRAGMA integrity_check').fetchall()
            fk=link.execute('PRAGMA foreign_key_check').fetchall()
            assert integrity==[('ok',)] and fk==[]
        with (OUT/'all-months.csv').open('w',encoding='utf-8-sig',newline='') as f:
            o=csv.writer(f)
            o.writerow(['year','month','id','app_C','xarray_C','error_C','max_cell_error_C','max_area_error_km2','csv_error_C','run_ms'])
            o.writerows(rows)
        summary=dict(source=m['sha'],load_s=elapsed,initial_counts=counts,query=sql,plan=plan,schema=tables,
            n=len(rows),max_abs_base_sum_C=float(np.abs(a[:30].sum(axis=0)).max()),db_bytes=db.path.stat().st_size,
            integrity=integrity,fk=fk,python=sys.version,sqlite=sqlite3.sqlite_version,numpy=np.__version__,
            eccodes=ec.codes_get_api_version(),dask=dask.__version__,xarray=xr.__version__,psutil=psutil.__version__,
            ram_bytes=psutil.virtual_memory().total,os=platform.platform(),program=VERSION)
        print(summary['plan'],summary['max_abs_base_sum_C'])
        (OUT/'validation.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
if __name__=='__main__':main()
