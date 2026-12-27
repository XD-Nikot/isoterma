"""Recalculate the numerical results of chapter 3 from the saved logs, without new measurements."""
from pathlib import Path
from statistics import median
import csv
import json
import math

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence'


def read(name, expected_count):
    with (OUT / (name + '.csv')).open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if len(rows) != expected_count:
        raise ValueError(f'{name}: ожидалось {expected_count} строк, получено {len(rows)}')
    return rows


def group(data, count, **criteria):
    items = [r for r in data if all(r[k] == str(v) for k, v in criteria.items())]
    if len(items) != count:
        raise ValueError(f'{criteria}: ожидалось {count} строк, получено {len(items)}')
    return items


def values(rows, key):
    v = [float(row[key]) for row in rows]
    if not all(math.isfinite(x) for x in v):
        raise ValueError(key)
    return v


def med(rows, key):
    return median(values(rows, key))


def results():
    m = read('all-months', 408)
    if {(int(r['year']), int(r['month'])) for r in m} != {
        (y, n) for y in range(1991, 2025) for n in range(1, 13)
    }:
        raise ValueError('Нарушен календарный ряд')
    delta = max(abs(float(r['app_C'])-float(r['xarray_C'])) for r in m)
    check = max(abs(v) for v in values(m, 'csv_error_C'))
    if max(delta, check) >= 1e-6:
        raise ValueError('Ошибка расчёта превышает допуск')
    result = {'3.3': [], '3.4': [], '3.5': [], '3.6': [], 'verification_C': [delta, check]}
    starts, renew = read('deploy', 10), read('redeploy', 5)
    if not all(r['same_created'] == 'True' for r in renew):
        raise ValueError('Изменилось время создания сохранённого расчёта')
    for mode in ('empty', 'restart', 'redeploy'):
        if mode == 'redeploy':
            data, ready, pdf = renew, 'total_ready_s', 'total_pdf_s'
        else:
            data, ready, pdf = group(starts, 5, profile=mode), 'ready_s', 'to_pdf_s'
        times = values(data, pdf)
        result['3.3'].append([med(data, ready), median(times), min(times), max(times)])

    requests = read('http', 612)
    service = json.loads((OUT / 'service.json').read_text(encoding='utf-8-sig'))
    if not service['restored']:
        raise ValueError('Проверка восстановления базы не пройдена')
    for s in service['load']:
        rows = group(requests, 204, series=s['mode'], workers=s['workers'])
        v = sorted(values(rows, 'ms'))
        result['3.4'].append([s['workers'], median(v), v[math.ceil(.95*len(v))-1],
                              v[-1], len(v)/s['seconds']])

    ingest = read('ingestion', 12)
    for n in (5, 16, 32, 64):
        rows = group(ingest, 3, n=n)
        result['3.5'].append([n*n*408]+[med(rows, k) for k in
                              ('load_s', 'calc_s', 'total_s', 'max_rss_mib')])
    scale = read('scale', 45)
    for ny, nx, modes in [(5, 5, [0, 2]), (64, 64, [0, 16]), (180, 360, [0, 16, 64]),
                          (721, 1440, [16, 64])]:
        for block in modes:
            rows = group(scale, 5, ny=ny, nx=nx, block=block)
            result['3.6'].append([med(rows, 'sec')*1000, med(rows, 'peak_mib')])

    pairs = read('comparison', 14)
    for i in range(1, 8):
        if {r['method'] for r in group(pairs, 2, pair=i)} != {'app', 'office'}:
            raise ValueError('Неполная пара')
    a, b = [med(group(pairs, 7, method=mode), 'total_s') for mode in ('app', 'office')]
    result['pair_medians_s'] = [a, b]
    result['reduction_pct'] = 100*(b-a)/b
    return result


if __name__ == '__main__':
    print(json.dumps(results(), ensure_ascii=False, indent=2))
