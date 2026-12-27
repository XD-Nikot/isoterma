"""Independent check of the exported cells and annual series. Python 3, standard library."""
import argparse
import csv
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec=36
TOL=D("0.000001")

def rows(path):
    with open(path,encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f,delimiter=";"))

def num(s):
    return D(s.replace(",", ".")) if s else None

def check(ok,message):
    if not ok: raise ValueError(message)

def close(x,y):
    return x==y if x is None or y is None else abs(x-y)<=TOL

def validate(cells,series,quiet=False):
    check(len(cells)>0,"Пустой CSV")
    start=cells[0]
    common=('run_id','source_sha256','algorithm','west','south','east','north','base_period','month')
    for row in cells+series:
        check(all(row[k]==start[k] for k in common),"Расхождение параметров расчёта")
    numerator=denom=total=D(0)
    seen=set()
    count=0
    for i,row in enumerate(cells,2):
        pair=(num(row["lat"]),num(row["lon"]))
        check(pair not in seen and row["year"]==start["year"],f"Повтор узла или ошибка года в строке {i}")
        seen.add(pair)
        a=num(row["area_km2"])
        w=num(row["weight_km2"])
        t=num(row["temperature_C"])
        n=num(row["normal_C"])
        d=num(row["anomaly_C"])
        check(a>0 and (n is not None)==(int(row["base_count"])==30),f"Площадь или норма в строке {i}")
        total+=a
        if t is None or n is None:
            check(w==0 and d is None and row["reason"],f"Нарушено правило пропуска в строке {i}")
        else:
            check(w==a and close(t-n,d),f"Ошибка веса или отклонения в строке {i}")
            count+=1
            numerator+=a*(t-n)
            denom+=a
    mean=numerator/denom if denom else None
    coverage=100*denom/total
    for row in cells:
        check(close(mean,num(row["area_anomaly_C"])) and close(coverage,num(row["coverage_pct"])),"Не совпадает среднее или покрытие")
    if series is not None:
        check(series,"Пустой ряд")
        selected=[r for r in series if r["year"]==start["year"]]
        check(len(selected)==1,"Не найдена единственная запись выбранного года")
        r=selected[0]
        check(close(mean,num(r["anomaly_C"])) and close(coverage,num(r["coverage_pct"])) and count==int(r["valid_cells"]),"Расхождение с графиком")
    if quiet: return mean,coverage,count,total
    print("Номер",start["run_id"])
    print("Учтено",count,"из",len(cells),"ячеек")
    print(f"Площадь {total:.6f} км², покрытие {coverage:.6f} %")
    print("Аномалия",f"{mean:+.10f} °C" if mean is not None else "нет данных")
    print("Проверка пройдена")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cells",type=Path)
    p.add_argument("series",nargs="?",type=Path)
    a=p.parse_args()
    validate(rows(a.cells),rows(a.series) if a.series else None)
