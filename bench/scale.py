"""Repeatable Windows load experiment. Each run is a fresh process, synchronous execution."""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[k]='1'
import sys,time,json,subprocess,math,csv
from pathlib import Path
import dask, numpy as np, psutil

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'evidence'
sys.path.insert(0,str(ROOT))
from climate import ingest
def prepare():
    m,v=ingest('seed.grib',(ROOT/'data/moscow-era5.grib').read_bytes())
    return np.array([[[v[y,mo,lat,lon] for mo in range(1,13)] for y in range(1991,2025)]
                     for lat in m['lat'] for lon in m['lon']],np.float64)

def partial(seed,start,end,ny,nx):
    ys=np.arange(start,end)
    seq=ys[:,None]*nx+np.arange(nx)[None,:]
    # All dates stay in the same block as their cell. Each seed index selects one real 34-year series.
    x=seed[(ys[:,None]%5)*5+np.arange(nx)[None,:]%5]
    # One missing base July and one missing current July in different cells.
    x[:,:,8,6][seq%157==0]=np.nan
    x[:,:,33,6][seq%53==1]=np.nan
    lat=(ys-(ny-1)/2)*.25
    band=np.sin(np.deg2rad(np.minimum(90,lat+.125)))-np.sin(np.deg2rad(np.maximum(-90,lat-.125)))
    w=band[:,None,None,None]*np.deg2rad(.25)*6371**2
    norm=x[:,:,:30,:].mean(axis=2,keepdims=True)
    x-=norm
    valid=np.isfinite(x)
    den=(valid*w).sum(axis=(0,1),dtype='float64')
    x[~valid]=0
    x*=w
    return x.sum(axis=(0,1),dtype='float64'),den

def one(ny,nx,block):
    seed=prepare()
    proc=psutil.Process()
    t=time.perf_counter()
    if block:
        blocks=[dask.delayed(partial)(seed,i,min(i+block,ny),ny,nx) for i in range(0,ny,block)]
        vals=dask.compute(*blocks,scheduler='synchronous')
    else:
        vals=[partial(seed,0,ny,ny,nx)]
    num,den=np.stack(vals).sum(axis=0)
    z=num/den
    elapsed=time.perf_counter()-t
    peak=proc.memory_info().peak_wset
    assert np.isfinite(z).all() and np.all(den>0)
    return dict(ny=ny,nx=nx,block=block,blocks=len(vals),count=ny*nx*408,sec=elapsed,
                peak_mib=peak/2**20,mode='Dask' if block else 'NumPy',values=z.ravel().tolist(),areas=den.ravel().tolist())

def main():
    OUTPUT.mkdir(exist_ok=True)
    data=[]; refs={}
    with (OUTPUT/'scale.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csvout=None
        for ny,nx,modes in [(5,5,[0,2]),(64,64,[0,16]),(180,360,[0,16,64]),(721,1440,[16,64])]:
            for rep in range(1,6):
                for block in (modes if rep%2 else modes[::-1]):
                    if psutil.virtual_memory().available<1.5*2**30:raise MemoryError("Less than 1.5 GiB available")
                    raw=subprocess.check_output([sys.executable,__file__,str(ny),str(nx),str(block)])
                    item=json.loads(raw)
                    a=np.asarray(item.pop('values'))
                    b=np.asarray(item.pop('areas'))
                    x,y=refs.setdefault((ny,nx),(a,b))
                    item.update(rep=rep,delta_C=float(abs(x-a).max()),relative_area_error=float(abs(b/y-1).max()))
                    assert item['delta_C']<1e-6 and item['relative_area_error']<1e-8
                    if not csvout:
                        csvout=csv.DictWriter(f,fieldnames=item.keys())
                        csvout.writeheader()
                    csvout.writerow(item);f.flush()
                    data.append(item)
                    print(ny,nx,block,rep,round(item['sec'],5),round(item['peak_mib'],2),flush=True)
        np.savez_compressed(OUTPUT/'reference-series.npz',**{str(k[0])+'x'+str(k[1]):np.array(ab) for k,ab in refs.items()})

if __name__=='__main__':
    if len(sys.argv)==4:print(json.dumps(one(*map(int,sys.argv[1:]))))
    else:main()
