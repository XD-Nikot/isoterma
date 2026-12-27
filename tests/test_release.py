import concurrent.futures
import io
import json
import hashlib
import tempfile
import unittest
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import patch
from datetime import timedelta
from climate import Store, VERSION, ingest, calculate
from tools.backup import backup
from verification import files_for_run
from test_climate import DEMO,SAMPLE,CSV_HEADER


class TestRelease(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"база 1.sqlite3"
        self.db=Store(self.path)
        self.meta=self.db.load("проверка.csv",SAMPLE)
        self.args=[self.meta["sha"],2024,7,self.meta["bounds"]]

    def test_foreign_keys(self):
        with self.assertRaises(sqlite3.IntegrityError),self.db.connection() as db:
            db.execute("INSERT INTO observation VALUES (9999,2000,7,22)")

    def test_transaction_rollback(self):
        with self.db.connection() as db:
            db.execute("""CREATE TRIGGER stop_before_last BEFORE INSERT ON observation
             WHEN NEW.year=2024 BEGIN SELECT RAISE(ABORT,'stop'); END""")
        with self.assertRaises(sqlite3.IntegrityError):self.db.load("next.csv",SAMPLE+b"\n")
        with self.db.connection() as db:
            self.assertEqual([db.execute('SELECT count(*) FROM '+k).fetchone()[0] for k in
                              ['dataset','node','observation']],[1,9,279])
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_schema_upgrade(self):
        r=self.db.run(*self.args)
        with self.db.connection() as db: db.execute("PRAGMA user_version=0")
        new=Store(self.path)
        self.assertEqual(new.snapshot(r['id']),r)
        with new.connection() as db:self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],1)

    def test_future_schema_left_intact(self):
        with self.db.connection() as db:db.execute("PRAGMA user_version=7")
        with self.assertRaises(ValueError):Store(self.path)
        with self.db.connection() as db:self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],7)

    def test_identical_parallel_queries(self):
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            ids=list(pool.map(lambda _:self.db.run(*self.args)['id'],range(18)))
        self.assertEqual(len(set(ids)),1)
        self.assertEqual(len(self.db.history()),1)

    def test_parallel_import(self):
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            checks=list(pool.map(lambda i:self.db.load(f"d{i}.csv",SAMPLE+b"\n"),range(10)))
        self.assertEqual(len(set(c['added'] for c in checks)),1)
        self.assertEqual(len(self.db.catalog()),2)

    def test_backup_and_restore(self):
        r=self.db.run(*self.args)
        out=self.path.with_name('копия.sqlite3')
        self.assertEqual(backup(self.path,out),dict(dataset=1,node=9,observation=279,run=1))
        self.assertEqual(Store(out).run(*self.args),r)
        with self.assertRaises(FileExistsError):backup(self.path,out)

    def test_mask_on_edge(self):
        m,v=ingest('c.csv',SAMPLE)
        for b in [[37.125,55.625,37.375,55.875],[37,55.5,37.125,55.625],[37.01,55.525,37.245,55.74]]:
            r=self.db.run(*self.args[:3],b)
            ref=calculate(m,v,2024,7,b)
            for k in ('cells','series','area','coverage','mean'):self.assertEqual(r[k],ref[k])

    def test_archive_contents(self):
        r=self.db.run(*self.args)
        with zipfile.ZipFile(io.BytesIO(files_for_run(self.db,r['id'],True))) as z:
            info=json.loads(z.read('manifest.json'))
            self.assertEqual(info['run_id'],r['id'])
            self.assertEqual(set(z.namelist()),{'cells.csv','series.csv','input.csv','report.pdf','manifest.json'})
            self.assertEqual(z.read('input.csv'),SAMPLE)
            self.assertEqual(info['valid'],7)
            self.assertAlmostEqual(info['coverage_pct'],68.78,places=2)
            self.assertLess(info['difference_C'],1e-6)
            for k,v in info['hashes'].items():self.assertEqual(hashlib.sha256(z.read(k)).hexdigest(),v)

    def test_check_without_mean(self):
        r=self.db.run(self.args[0],2023,7,self.args[3])
        q=files_for_run(self.db,r['id'])
        self.assertEqual((q['recalculated_C'],q['state']),(None,'no_data'))

    def test_changed_blob(self):
        r=self.db.run(*self.args)
        with self.db.connection() as db:db.execute('UPDATE dataset SET content=?',(b"x",))
        with self.assertRaisesRegex(ValueError,"содержимое"):files_for_run(self.db,r['id'],True)

    def test_changed_snapshot(self):
        r=self.db.run(*self.args)
        r["cells"][1]["t"]+=1
        with self.db.connection() as db:db.execute('UPDATE run SET snapshot=?',(json.dumps(r),))
        with self.assertRaises(ValueError):files_for_run(self.db,r['id'],True)

    def test_changed_series(self):
        r=self.db.run(*self.args)
        r["series"][-1]['value']+=.3
        with self.db.connection() as db:db.execute('UPDATE run SET snapshot=?',(json.dumps(r),))
        with self.assertRaises(ValueError):files_for_run(self.db,r['id'])

    def test_wrong_code(self):
        import eccodes as ec
        h=ec.codes_grib_new_from_samples('regular_ll_sfc_grib1')
        try:
            ec.codes_set(h,"shortName","2d")
            with self.assertRaisesRegex(ValueError,'167'):ingest('test.grib',ec.codes_get_message(h))
        finally:ec.codes_release(h)

    def test_step_boundaries(self):
        for text in (b'2024;7;55;10;20;C\n2024;7;55;55;21;C', b'2024;7;55;-10;20;C\n2024;7;55;350;21;C'):
            with self.assertRaises(ValueError):ingest('file.csv',CSV_HEADER+text)

    def test_non_leap_and_leap_temperature(self):
        m= self.db.load('d.grib',DEMO)
        for y in (1991,2000,2023,2024):
            r=self.db.run(m['sha'],y,2,m['bounds'])
            self.assertEqual(r['valid'],25)
            self.assertAlmostEqual(r['norm']+r['mean'],r['t'])

    def test_recompute_after_version_change(self):
        old=self.db.run(*self.args)
        with patch('climate.VERSION','test'):
            new=self.db.run(*self.args)
        self.assertNotEqual(old['id'],new['id'])
        self.assertEqual(self.db.snapshot(old['id'])['algorithm'],VERSION)

    def test_id_collision(self):
        first=self.db.run(*self.args)
        with patch('climate.hashlib.sha256') as fun:
            fun.return_value.hexdigest.return_value=first['id']
            with self.assertRaisesRegex(ValueError,'Конфликт'):self.db.run(self.args[0],2021,7,self.args[3])

