"""Black-box integration test with its own private database and ephemeral port."""
import hashlib, io, json, queue, subprocess, sys, tempfile, threading, unittest, zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]


def request(url,data=None,headers=None):
    args={'X-Isoterma':'1'} if data is not None else {}
    args.update(headers or {})
    if isinstance(data,dict):data=json.dumps(data).encode()
    with urlopen(Request(url,data,headers=args),timeout=90) as r:
        raw=r.read()
        return json.loads(raw) if r.headers.get_content_type()=='application/json' else raw


class TestHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.proc=subprocess.Popen([sys.executable,'-u',str(ROOT/'app.py'),'--no-browser','--home',temp.name],
                                  stdout=subprocess.PIPE,text=True)
        cls.addClassCleanup(cls.stop)
        result=queue.Queue()
        threading.Thread(target=lambda:result.put(cls.proc.stdout.readline()),daemon=True).start()
        cls.base=result.get(timeout=120).strip()
        if not cls.base.startswith('http://127.0.0.1:'):raise RuntimeError('Server startup failed')
        catalog=request(cls.base+'api/catalog')
        cls.sha=catalog['default']
        cls.args=dict(dataset=cls.sha,month=7,year=2024,box=[37,55,38,56])

    @classmethod
    def stop(cls):
        try:
            if getattr(cls,'base',None):request(cls.base+'api/stop',{})
            cls.proc.wait(timeout=10)
        finally:
            if cls.proc.poll() is None:cls.proc.terminate();cls.proc.wait(timeout=5)
            cls.proc.stdout.close()

    def test_full_cycle(self):
        b=self.base
        self.assertEqual(request(b+'api/health')['status'],'ok')
        r=request(b+'api/calculate',self.args)
        self.assertAlmostEqual(r['mean'],2.1363919024,places=7)
        self.assertEqual(len(r['series']),34)
        url=b+'api/result/'+r['id']
        self.assertEqual(request(url+'.check')['state'],'ok')
        with zipfile.ZipFile(io.BytesIO(request(url+'.zip'))) as z:
            self.assertTrue(z.read('report.pdf').startswith(b'%PDF-'))
            self.assertEqual(z.read('cells.csv'),request(url+'.csv'))
            self.assertEqual(z.read('series.csv'),request(url+'.series'))
            self.assertEqual(hashlib.sha256(z.read('input.grib')).hexdigest(),self.sha)
        self.assertEqual(request(url),r)
        self.assertIn(r['id'],[x['id'] for x in request(b+'api/history')])

    def test_bad_origin_and_input(self):
        url=self.base+'api/calculate'
        for data,headers,code in [(self.args,{'Origin':'https://example.org'},403),(self.args,{'X-Isoterma':'0'},403),
                                  ({**self.args,'box':[37,55,40,57]},{},400),({**self.args,'month':13},{},400)]:
            with self.assertRaises(HTTPError) as exc:request(url,data,headers)
            self.assertEqual(exc.exception.code,code);exc.exception.close()

    def test_import_missing(self):
        sample=request(self.base+'sample.csv')
        m=request(self.base+'api/load',sample,{'X-Filename':'test.csv'})
        self.assertEqual(request(self.base+'api/source/'+m['sha']),sample)
        r=request(self.base+'api/calculate',{**self.args,'dataset':m['sha'],'box':m['bounds']})
        self.assertEqual(r['valid'],7)
        self.assertEqual(len([x for x in r['cells'] if x['reason']]),2)

    def test_api_1c_roundtrip(self):
        b=self.base+'api/v1/'
        self.assertEqual(request(b+'health')['api'],'v1')
        spec=request(b+'openapi.json')
        self.assertEqual(spec['openapi'],'3.0.3')
        self.assertEqual(request(self.base+'isoterma.epf'),(ROOT/'1C'/'Изотерма.epf').read_bytes())
        items={d['id']:d for d in request(b+'datasets')['items']}
        self.assertEqual(items['europe']['nodes'],2579)
        self.assertEqual(items['moscow']['sha256'],self.sha)
        args=dict(dataset='europe',year=2024,month=7,box=[36,54,39,57])
        headers={'Content-Type':'application/json; charset=utf-8'}
        r=request(b+'calculations',args,headers)
        self.assertAlmostEqual(r['anomaly_c'],1.7986735323)
        self.assertEqual((r['state'],r['valid_cells'],r['step_deg']),('ok',36,.5))
        self.assertEqual(request(b+'calculations',{**args,'dataset':items['europe']['sha256']},headers),r)
        url=b+'calculations/'+r['id']
        self.assertEqual(request(url),r)
        self.assertEqual(len(request(url+'/cells')['items']),36)
        self.assertEqual(len(request(url+'/series')['items']),34)
        self.assertEqual(request(url+'/check')['state'],'ok')
        self.assertTrue(request(url+'/report.pdf').startswith(b'%PDF-'))
        self.assertIn(r['id'],[row['id'] for row in request(b+'history')['items']])
        with zipfile.ZipFile(io.BytesIO(request(url+'/bundle.zip'))) as z:
            self.assertEqual(z.read('input.csv'),(ROOT/'data'/'europe-russia.csv').read_bytes())
            for name in ['cells.csv','series.csv']:
                self.assertEqual(z.read(name),request(url+'/'+name))

    def test_api_errors(self):
        b=self.base+'api/v1/'
        c=b+'calculations'
        headers={'Content-Type':'application/json'}
        for url,data,h,status in [
                (c,None,{},405),(c,self.args,{},415),(c,b'[]',headers,400),
                (c,self.args,dict(headers,Origin='https://example.org'),403),
                (c,self.args,dict(headers,**{'X-Isoterma':'0'}),403),
                (c,b'0'*16385,headers,413),(c,{**self.args,'dataset':'unknown'},headers,404),
                (c,{**self.args,'year':True},headers,400),(c,{**self.args,'box':[37,55,38]},headers,400),
                (c,{**self.args,'box':[37,55,38,float('nan')]},headers,400),
                (c,{**self.args,'dataset':'europe','box':[21,65,21.1,65.1]},headers,400),
                (c+'/0000000000000000',None,{},404),(b+'weather/current',{'url':'elsewhere'},headers,400)]:
            with self.subTest(url=url,code=status),self.assertRaises(HTTPError) as exc:request(url,data,h)
            self.assertEqual(exc.exception.code,status)
            self.assertIn('error',json.loads(exc.exception.read()))
            exc.exception.close()

    def test_api_no_data(self):
        data=request(self.base+'api/load',request(self.base+'sample.csv'),{'X-Filename':'sample.csv'})
        r=request(self.base+'api/v1/calculations',dict(dataset=data['sha'],year=2023,month=7,
                  box=data['bounds']),{'Content-Type':'application/json'})
        self.assertEqual((r['state'],r['anomaly_c'],r['valid_cells']),('no_data',None,0))

    def test_europe_domain(self):
        cat=request(self.base+'api/catalog')
        meta=next(d for d in cat['items'] if d['sha']==cat['europe'])
        self.assertEqual(meta['count'],1052232)
        self.assertEqual(len(cat['footprint']),meta['nodes'])
        r=request(self.base+'api/calculate',dict(dataset=meta['sha'],year=2024,month=7,box=meta['bounds']))
        self.assertEqual(len(r['cells']),2579)
        self.assertEqual(r['valid'],len(r['cells']))
        self.assertAlmostEqual(r['mean'],1.26094249455)
        self.assertAlmostEqual(r['area'],4038645.21154883)
        self.assertAlmostEqual(r['coverage'],100)
        self.assertGreater(r['box_area'],r['area'])
        for x,y in [(20.5,54.7),(33.1,68.97),(47.5,42.98),(37.6,55.75),(56.25,58),(64,67.5)]:
            self.assertTrue(any(abs(c['lat']-y)<=.25 and abs(c['lon']-x)<=.25 for c in r['cells']),(x,y))
        for cell in r['cells']:
            self.assertEqual(cell['rect'],[cell['lon']-.25,cell['lat']-.25,cell['lon']+.25,cell['lat']+.25])
        self.assertEqual(request(self.base+'api/result/'+r['id']+'.check')['state'],'ok')
