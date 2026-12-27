"""Rebuild the local July demonstration and all other months from Open-Meteo's ERA5 archive.
Requires numpy, omfiles==1.2.0 and eccodes. Run from the project directory.
No input from the user is sent anywhere; AWS public objects are read by byte ranges.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date,timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from xml.etree import ElementTree
import json,time,calendar,sys,hashlib
import numpy as np
from omfiles import OmFileReader

ROOT=Path(__file__).resolve().parents[1]
CACHE=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'cache'
URL='https://openmeteo.s3.us-west-2.amazonaws.com/'
PREFIX='data/copernicus_era5/temperature_2m/'
EPOCH=date(1970,1,1)
START=date(1991,1,1)
END=date(2025,1,1)

class RangeReader:
    def __init__(self,info):
        self.info=info
        self.cache={}
    def size(self,path):
        return self.info[path]['size']
    def cat_file(self,path,start,end):
        # Merge adjacent metadata reads. The data itself is sliced by the OM decoder.
        total=self.size(path)
        if start>total-512:
            a,b=total-512,total
        else:
            a,b=start,end
        if (a,b) not in self.cache:
            for attempt in range(4):
                try:
                    req=Request(URL+PREFIX+path+'.om',headers={'Range':f'bytes={a}-{b-1}'})
                    with urlopen(req,timeout=40) as f:
                        if f.status!=206 or f.headers['Content-Range']!=f'bytes {a}-{b-1}/{total}':
                            raise ValueError('Invalid range')
                        data=f.read(b-a)
                        if len(data)!=b-a: raise IOError('Incomplete data')
                        self.cache[a,b]=data
                    break
                except Exception:
                    if attempt==3: raise
                    time.sleep(2**attempt)
        return self.cache[a,b][start-a:end-a]

def fetch(key,info):
    file=CACHE/(key+'.npy')
    if file.is_file():return
    with OmFileReader.from_fsspec(RangeReader(info),key) as src:
        if src.shape[:2]!=(721,1440): raise ValueError(src.shape)
        # origin = 90 S, 180 W. 55...56 N and 37...38 E, nearest nodes, 0.25 degrees.
        a=src[580:585,868:873,:]
    if not np.isfinite(a).all() or np.max(np.abs(a))>90:raise ValueError(key)
    np.save(file,a)
    print(key,a.shape,flush=True)

def main():
    CACHE.mkdir(exist_ok=True,parents=True)
    with urlopen(URL+'?list-type=2&prefix='+PREFIX,timeout=30) as response:
        listing=ElementTree.fromstring(response.read())
    info={Path(e.findtext('{*}Key')).stem:{'size':int(e.findtext('{*}Size')),'etag':e.findtext('{*}ETag').strip('"')} for e in listing.findall('{*}Contents')}
    use={f'year_{y}':date(y,1,1) for y in range(1991,2022)}
    use.update({f'chunk_{i}':EPOCH+timedelta(days=21*i) for i in range((date(2022,1,1)-EPOCH).days//21,(END-EPOCH).days//21+1) if EPOCH+timedelta(days=21*i)<END})
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs=[pool.submit(fetch,k,info) for k in use]
        for f in as_completed(jobs): f.result()
    raw=np.full((5,5,(END-START).days*24),np.nan,dtype=np.float32)
    for key,begin in use.items():
        a=np.load(CACHE/(key+'.npy'))
        i=(begin-START).days*24
        n=min(a.shape[-1],raw.shape[-1]-i)
        if key.startswith('chunk') and i<(date(2022,1,1)-START).days*24:
            offset=(date(2022,1,1)-begin).days*24
            raw[:,:,i+offset:i+n]=a[:,:,offset:n]
        else:raw[:,:,i:i+n]=a[:,:,:n]
    assert np.isfinite(raw).all()
    fields=[]
    for year in range(1991,2025):
        for month in range(1,13):
            i=(date(year,month,1)-START).days*24
            count=calendar.monthrange(year,month)[1]*24
            # The archive is scaled to 1/20 degree. Average all hours of the UTC month.
            vals=np.rint(raw[:,:,i:i+count]*20).mean(axis=2,dtype=np.float64)/20
            fields.append((year,month,vals[::-1]))
    import eccodes as ec
    out=ROOT/'data'/'moscow-era5.grib'
    with out.open('wb') as file:
        for y,m,temps in fields:
            h=ec.codes_grib_new_from_samples('regular_ll_sfc_grib1')
            try:
                for k,v in dict(shortName='2t',stream='moda',dataDate=y*10000+100*m+1,dataTime=0,Ni=5,Nj=5,latitudeOfFirstGridPointInDegrees=56.,latitudeOfLastGridPointInDegrees=55.,longitudeOfFirstGridPointInDegrees=37.,longitudeOfLastGridPointInDegrees=38.,iDirectionIncrementInDegrees=.25,jDirectionIncrementInDegrees=.25,jScansPositively=0,bitsPerValue=24).items():
                    ec.codes_set(h,k,v)
                ec.codes_set_values(h,(temps+273.15).ravel())
                ec.codes_write(h,file)
            finally:ec.codes_release(h)
    meta={'credit':'Contains modified Copernicus Climate Change Service information. ERA5 via Open-Meteo (CC BY 4.0).','license':'https://creativecommons.org/licenses/by/4.0/','reference':'https://github.com/open-meteo/open-data','base_url':URL+PREFIX,'processed':date.today().isoformat(),'method':'All UTC hours, arithmetic mean per month, +273.15, 24-bit GRIB1. Not the original CDS monthly file.','total_hours':raw.shape[-1],'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'files':{k:info[k] for k in use}}
    out.with_suffix('.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
    print('Finished',meta['total_hours'],out.stat().st_size,fields[-6])

if __name__=='__main__':main()
