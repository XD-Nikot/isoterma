"""Time a local package transfer, SHA-256 verification, restart and retrieval of a saved report."""
import csv,hashlib,tempfile
from pathlib import Path
from deploy import live,EXE,CLOCK,OUT

with tempfile.TemporaryDirectory() as folder,(OUT/'redeploy.csv').open('w',encoding='utf-8-sig',newline='') as f:
    temp=Path(folder)
    source_hash=hashlib.sha256(EXE.read_bytes()).hexdigest()
    profile=temp/'saved profile'
    writer=csv.writer(f)
    writer.writerow(['rep','place_and_hash_s','total_ready_s','total_pdf_s','run_id','same_created'])
    with live(profile) as (_,ref,_,_):pass
    for i in range(1,6):
        binary=temp/f'release_{i}'/EXE.name
        t=CLOCK()
        binary.parent.mkdir()
        binary.write_bytes(EXE.read_bytes())
        if hashlib.sha256(binary.read_bytes()).hexdigest()!=source_hash:raise ValueError("Copy differs")
        prep=CLOCK()-t
        with live(profile,binary) as (_,r,args,times):
            assert ref==r
            writer.writerow([i,prep,prep+times[0],prep+times[1],r['id'],r['created']==ref['created']])
            print(i,prep+times[0],prep+times[1],flush=True)
        f.flush()
