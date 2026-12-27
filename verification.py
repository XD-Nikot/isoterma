"""Recheck a saved run, then package the verified artifacts without changing the run."""
import csv
import hashlib
import io
import json
import math
import zipfile
from datetime import datetime, timezone

from reports import cell_csv, series_csv, pdf_report
from tools.check_export import validate as check_tables

TOL = 1e-6


def require(condition, message):
    if not condition:
        raise ValueError("Проверка сводки не пройдена. " + message)


def parse(data):
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter=';'))


def files_for_run(db, ident, packed=False):
    r = db.snapshot(ident)
    meta, raw = db.getfile(r['source']['sha'])
    sha = hashlib.sha256(raw).hexdigest()
    require(sha == meta["sha"] == r["source"]["sha"], "Изменилось содержимое источника.")
    cells, series = cell_csv(r), series_csv(r)
    mean, coverage, valid, total = check_tables(parse(cells), parse(series), quiet=True)
    require(valid == r['valid'] and abs(float(total)-r['area']) < TOL,
            "Состав или площадь ячеек отличаются от сводки.")
    require((r['mean'] is None and mean is None) or
            (mean is not None and r['mean'] is not None and abs(float(mean)-r['mean']) <= TOL),
            "Среднее по таблице отличается от сводки.")
    gap = None if mean is None else abs(float(mean) - r['mean'])
    result = dict(run_id=ident, algorithm=r['algorithm'], source=meta['name'], sha256=sha,
                  checked_utc=datetime.now(timezone.utc).isoformat(), tolerance_C=TOL,
                  bounds=r['box'], month=r['month'], year=r['year'], base=r['base'],
                  cells=len(r['cells']), valid=valid, area_km2=float(total), coverage_pct=float(coverage),
                  recalculated_C=None if mean is None else float(mean), difference_C=gap,
                  state='ok' if valid else 'no_data')
    if not packed:
        return result
    output = io.BytesIO()
    basename = "input.csv" if meta["name"].lower().endswith(".csv") else "input.grib"
    artifacts = {"cells.csv": cells, "series.csv": series, "report.pdf": pdf_report(r), basename: raw}
    result.update(created_utc=r['created'], source_credit=meta['credit'],
                  hashes={key: hashlib.sha256(val).hexdigest() for key,val in artifacts.items()})
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for key,val in artifacts.items():
            z.writestr(key,val)
        z.writestr("manifest.json",json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    return output.getvalue()
