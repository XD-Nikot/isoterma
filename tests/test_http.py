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
