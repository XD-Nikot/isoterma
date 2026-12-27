"""Recreate the regional example and the offline vector map (developer tool only).
Python 3.12, numpy, pyshp 2.3.1, shapely 2.1.2. See README for data licences.
"""
import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import shapefile
from shapely import contains_xy, union_all
from shapely.geometry import shape, box

ROOT = Path(__file__).resolve().parents[1]
CRU = "https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.09/cruts.2503051245.v4.09/tmp/"
EARTH = "https://naturalearth.s3.amazonaws.com/10m_"
WINDOW = box(-37, 20, 125, 89)
WEST, SOUTH, EAST, NORTH = 18, 40, 70, 83
TOWNS = ("Москва", "Санкт-Петербург", "Казань", "Волгоград", "Мурманск", "Калининград",
         "Пермь", "Краснодар", "Архангельск", "Воронеж", "Сыктывкар", "Астрахань",
         "Псков", "Петрозаводск", "Самара", "Нижний Новгород", "Уфа", "Оренбург",
         "Вологда", "Киров", "Махачкала", "Ростов-на-Дону", "Сочи", "Нарьян-Мар",
         "Саратов", "Воркута", "Смоленск", "Курск", "Ставрополь", "Муром", "Саранск",
         "Ярославль", "Рязань", "Великий Новгород", "Тверь", "Ижевск")
FILES = {}


def fetch(cache, url):
    p = cache / url.split("/")[-1]
    if not p.exists():
        with urlopen(url, timeout=150) as src:
            p.write_bytes(src.read())
    FILES[url] = hashlib.sha256(p.read_bytes()).hexdigest()
    return p


def paths(geom, tolerance):
    """Exterior rings or polylines, clipped and rounded for offline canvas drawing."""
    if geom.is_empty or geom.length < tolerance * 4:
        return
    if hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from paths(g, tolerance)
    elif geom.geom_type in ("LineString", "Polygon"):
        g = geom.simplify(tolerance)
        line = g.exterior if g.geom_type == "Polygon" else g
        yield [[round(x, 4), round(y, 4)] for x, y in line.coords]


def vectors(cache):
    def layer(kind, name, fields):
        reader = shapefile.Reader(str(fetch(cache, EARTH + kind + "/ne_10m_" + name + ".zip")))
        for item in reader.iterShapeRecords(fields=fields, bbox=WINDOW.bounds):
            geom = shape(item.shape.__geo_interface__)
            if geom.intersects(WINDOW):
                yield item.record, geom.intersection(WINDOW)

    regions = []
    for row, geom in layer("cultural", "admin_1_states_provinces", ["adm0_a3", "region", "iso_3166_2"]):
        if row.adm0_a3 != "RUS":
            continue
        if row.region in ("Northwestern", "Central", "Volga", "Southern", "North Caucasian"):
            regions.append(geom)
        elif row.iso_3166_2 in ("RU-CHE", "RU-SVE"):
            regions.append(geom.intersection(box(WEST, SOUTH, 60, NORTH)))
    mask = union_all(regions).intersection(box(WEST, SOUTH, EAST, NORTH))
    layers = dict(land=[], outline=list(paths(mask, .025)), regions=[], lakes=[], rivers=[])
    for g in regions:
        layers["regions"].extend(paths(g, .035))
    for _, geom in layer("cultural", "admin_0_countries", ["ADM0_A3"]):
        layers["land"].extend(paths(geom, .04 if geom.intersects(mask) else .08))
    for key, name in (("lakes", "lakes"), ("rivers", "rivers_lake_centerlines")):
        for r, g in layer("physical", name, ["scalerank"]):
            if r.scalerank <= 7 and g.intersects(box(12,36,76,84)):
                layers[key].extend(paths(g, .018))

    towns = []
    near = mask.buffer(.08)
    for rec, pt in layer("cultural", "populated_places", ["NAME_RU", "NAME", "POP_MAX", "ADM0_A3"]):
        if rec.ADM0_A3 == "RUS" and rec.NAME_RU and near.contains(pt):
            name = "Буйнакск" if rec.NAME == "Buynaksk" else rec.NAME_RU
            if name == "Киров" and pt.x < 40:
                name = "Киров (Калужская обл.)"
            towns.append((name, round(pt.x, 4), round(pt.y, 4), rec.POP_MAX))
    towns.sort(key=lambda a: (TOWNS.index(a[0]) if a[0] in TOWNS else len(TOWNS), -a[3]))
    live = {v[0]: v for v in reversed(towns) if v[0] in TOWNS}
    towns.sort(key=lambda v: v != live.get(v[0]))
    layers["cities"] = [v[:3] for v in towns]
    layers["live"] = len(live)
    print("Cities", len(towns), "Live", layers["live"], "Missing", set(TOWNS) - {t[0] for t in towns})
    (ROOT/"static"/"geography.json").write_text(
        json.dumps(layers, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
    return mask


def regional(cache):
    cache.mkdir(parents=True, exist_ok=True)
    mask = vectors(cache)
    lon, lat = np.meshgrid(np.arange(WEST+.25, EAST, .5), np.arange(SOUTH+.25, NORTH, .5))
    inside = contains_xy(mask, lon, lat)
    lat, lon = lat[inside], lon[inside]
    jj = ((lat+90)*2).astype(int)
    ii = ((lon+180)*2).astype(int)
    values = []
    for start in range(1991, 2025, 10):
        end = min(start+9, 2024)
        p = fetch(cache, CRU + f"cru_ts4.09.{start}.{end}.tmp.dat.gz")
        with gzip.open(p) as stream:
            for _ in range(12*(end-start+1)):
                rows = stream.read(360*5761)
                assert len(rows) == 360*5761 and rows[5760] == 10
                grid = np.ndarray((360, 720), dtype="S8", buffer=rows, strides=(5761, 8))
                values.append(grid[jj, ii].astype(np.int16))
            assert not stream.read(1)
    values = np.array(values).T
    # Keep only CRU land centres within the study mask. Units are tenths of °C.
    has_land = (values != -999).any(axis=1)
    values = values[has_land]
    missing = values == -999
    assert values.shape[1] == 408 and np.max(np.abs(values[~missing])) < 700
    dest = ROOT/"data"/"europe-russia.csv"
    with dest.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, delimiter=";", lineterminator="\n")
        writer.writerow(["lat", "lon"] + [f"{y}-{m:02}" for y in range(1991, 2025) for m in range(1,13)])
        for y, x, ts in sorted(zip(lat[has_land], lon[has_land], values), key=lambda v: (-v[0], v[1])):
            writer.writerow([y, x] + ["" if t == -999 else int(t)/10 for t in ts])
    meta = dict(credit="CRU TS 4.09 · Climatic Research Unit (University of East Anglia) and Met Office",
                reference="https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.09/",
                license="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
                geography="Natural Earth 1:10m, public domain. Study mask, not a legal boundary.",
                selection="CRU TMP land centres in Natural Earth western Russian admin-1 units plus Chelyabinsk and Sverdlovsk west of 60 E, within 18–70 E and 40–83 N.",
                unit="°C", step=.5, start="1991-01", end="2024-12", nodes=len(values),
                observations=int((~missing).sum()), missing=int(missing.sum()),
                sha256=hashlib.sha256(dest.read_bytes()).hexdigest(), sources=FILES)
    dest.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    print(dest, meta["nodes"], meta["observations"], meta["missing"], meta["sha256"])


if __name__ == "__main__":
    regional(Path(sys.argv[1]))
