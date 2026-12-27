"""Offline regression checks. Run python -m unittest -v in this directory."""
import csv
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from climate import Store, area, weighted, ingest, calculate, convert
from reports import cell_csv, series_csv, pdf_report

DATA = Path(__file__).resolve().parent/'data'
CSV_HEADER = b'year;month;lat;lon;t2m;unit\n'
DEMO = (DATA/'moscow-era5.grib').read_bytes()
SAMPLE = (DATA/'sample.csv').read_bytes()

def records(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';'))

def number(s):
    return float(s.replace(',','.'))

class TestModel(unittest.TestCase):
    def test_chapter_1(self):
        value,denom=weighted([(2,1.5),(1,-.6),(1,None)])
        self.assertAlmostEqual(value,.8)
        self.assertEqual(denom/4*100,75)
        self.assertEqual(weighted([(4,None),(0,.5)]),(None,0))

    def test_units(self):
        self.assertAlmostEqual(convert('291,15','K'),18)
        self.assertEqual(convert('','C'),None)
        self.assertEqual(convert('0','C'),0)

    def test_invalid_csv(self):
        for rows in ['2020;7;55;37;20;C\n'*2,'2020;0;55;37;20;C','2020;1;55.03;37;20;C',
                     '2020;1;55;37;291;C','2020;1;55;37;22;F','2020;1;55;37;20;C\n2021;1;55;37;293;K']:
            with self.subTest(data=rows),self.assertRaises(ValueError):
                ingest('bad.csv',CSV_HEADER+rows.encode())

    def test_invalid_grib(self):
        for blob in [DEMO[:-3],b'not a file',b'GRIB00007777']:
            with self.assertRaises(ValueError):ingest('bad.grib',blob)

    def test_absent_base_month(self):
        meta,data=ingest('sample.csv',SAMPLE)
        r=calculate(meta,data,2024,7,meta['bounds'])
        self.assertEqual(r['valid'],7)
        self.assertEqual(r['cells'][4]['missing'],[1999])
        self.assertIsNone(r['cells'][4]['norm'])
        self.assertIsNone(r['cells'][0]['t'])
        self.assertAlmostEqual(r['cells'][0]['norm'],17.6)
        self.assertLess(r['coverage'],78)
        self.assertGreater(r['coverage'],65)
        r=calculate(meta,data,2024,2,meta['bounds'])
        self.assertEqual((r['valid'],r['coverage'],r['mean']),(0,0,None))

    def test_missing_middle_year(self):
        m,v=ingest('c.csv',SAMPLE)
        r=calculate(m,v,2023,7,m['bounds'])
        self.assertEqual(r['series'][-2]['year'],2023)
        self.assertIsNone(r['series'][-2]['value'])
        self.assertIsNone(r['norm'])
        self.assertIsNone(r['t'])

    def test_shape(self):
        m,v=ingest('c.csv',SAMPLE)
        for bad in [[37,55,37.5,56],[37.25,55.75,37.25,56],[37.25,56,37.5,55.75]]:
            with self.assertRaises(ValueError):calculate(m,v,2024,7,bad)
        box=[37.12,55.76,37.49,55.99]
        result=calculate(m,v,2024,7,box)
        self.assertAlmostEqual(sum(z['area'] for z in result['cells']),area(*box))
        self.assertEqual(len(result['cells']),6)

    def test_reference_mass(self):
        m,v=ingest('d.grib',DEMO)
        self.assertEqual((m['count'],m['dates'],m['empty']),(10200,408,0))
        self.assertEqual(m['sha'],json.loads((DATA/'moscow-era5.json').read_bytes())['sha256'])
        r=calculate(m,v,2024,7,m['bounds'])
        self.assertAlmostEqual(r['mean'],2.13639190243,places=7)
        self.assertAlmostEqual(v[2024,7,55.75,37.5],21.54173387,places=5)
        self.assertAlmostEqual(sum(y['value'] for y in r['series'][:30]),0)
        self.assertAlmostEqual(r['mean'],r['t']-r['norm'])
        self.assertEqual(r['valid'],25)
        self.assertAlmostEqual(r['coverage'],100)
        self.assertAlmostEqual(r['area'],7003.1,places=1)

class TestStorage(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Store(Path(tmp.name)/'base.sqlite3')
        self.m=self.db.load('sample.csv',SAMPLE)
        self.args=[self.m['sha'],2024,7,self.m['bounds']]

    def test_dataset_and_history(self):
        r=self.db.run(*self.args)
        self.assertEqual(self.m,self.db.load('renamed.csv',SAMPLE))
        self.assertEqual(r,self.db.run(*self.args))
        self.assertEqual(len(self.db.history()),1)
        newer=self.db.load('sample.csv',SAMPLE.replace(b'19.0;C',b'20.0;C'))
        self.assertNotEqual(newer['sha'],self.m['sha'])
        changed=self.db.run(newer['sha'],2024,7,newer['bounds'])
        self.assertNotEqual(r['id'],changed['id'])
        self.assertNotEqual(r['mean'],changed['mean'])
        self.assertEqual(self.db.snapshot(r['id']),r)
        self.assertEqual(self.db.getfile(self.m['sha'])[1],SAMPLE)

    def test_bad_load(self):
        with self.assertRaises(ValueError):self.db.load('errors.csv',SAMPLE+b'2024;7;55.5;37;20;C\n')
        self.assertEqual(len(self.db.catalog()),1)

    def test_export_recalculation(self):
        r=self.db.run(*self.args)
        rows=records(cell_csv(r))
        active=[c for c in rows if c['anomaly_C']]
        value=sum(number(c['anomaly_C'])*number(c['weight_km2']) for c in active)
        denom=sum(number(c['weight_km2']) for c in rows)
        self.assertAlmostEqual(value/denom,r['mean'])
        self.assertAlmostEqual(denom/sum(number(c['area_km2']) for c in rows)*100,r['coverage'])
        self.assertEqual(len(active),7)
        self.assertEqual({c['run_id'] for c in rows},{r['id']})
        self.assertAlmostEqual(number(records(series_csv(r))[-1]['anomaly_C']),value/denom)
        self.assertTrue(pdf_report(r).startswith(b'%PDF-'))
        missing=self.db.run(self.m['sha'],2024,2,self.m['bounds'])
        self.assertTrue(pdf_report(missing).startswith(b'%PDF-'))
        self.assertFalse(any(c['area_anomaly_C'] for c in records(cell_csv(missing))))

if __name__=='__main__':unittest.main(verbosity=2)
