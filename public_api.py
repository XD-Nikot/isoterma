"""Local JSON API shared by 1C and other clients. The original UI endpoints stay available."""
import json
import re
from pathlib import Path

from climate import VERSION, STEP, require
from reports import pdf_report, cell_csv, series_csv
from verification import files_for_run
from weather import Unavailable

PREFIX = "api/v1/"
SPEC = Path(__file__).resolve().parent/"static"/"openapi.json"


def summary(r):
    src = r["source"]
    return dict(id=r["id"], created_utc=r["created"], algorithm=r["algorithm"],
                dataset=src["sha"], source_name=src["name"], source_credit=src["credit"],
                step_deg=src.get("step", STEP), masked=src.get("masked", False),
                year=r["year"], month=r["month"], box=r["box"], base=r["base"],
                state="ok" if r["valid"] else "no_data", cells=len(r["cells"]),
                valid_cells=r["valid"], area_km2=r["area"], box_area_km2=r.get("box_area",r["area"]),
                temperature_c=r["t"], normal_c=r["norm"], anomaly_c=r["mean"], coverage_pct=r["coverage"])


def catalog(server):
    aliases = {server.default:"moscow", server.europe:"europe"}
    items = []
    for m in server.db.catalog():
        items.append(dict(id=aliases.get(m["sha"], m["sha"]), sha256=m["sha"],
                          name=m["name"], credit=m["credit"], bounds=m["bounds"], start=m["start"],
                          end=m["end"], months=m["months"], step_deg=m.get("step",STEP),
                          masked=m.get("masked", False), nodes=m.get("nodes", m["nx"]*m["ny"])))
    return {"items":items}


def serve_api(handler, path, body):
    send, server = handler.send, handler.server
    db = server.db
    route = path[len(PREFIX):]

    def error(status, message):
        return send({"error":message}, code=status)

    if route in ("calculations", "weather/current"):
        if body is None:
            return error(405,"Используйте POST.")
        if route == "weather/current":
            require(not body or json.loads(body) == {}, "Погода доступна для фиксированного списка городов.")
            try:
                return send(server.weather.current())
            except Unavailable as exc:
                return error(503, str(exc))
        if handler.headers.get_content_type() != "application/json":
            return error(415,"Требуется Content-Type application/json.")
        try:
            args = json.loads(body.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            return error(400,"Ожидается объект JSON в UTF-8.")
        require(isinstance(args,dict) and set(args)=={"dataset","year","month","box"},
                "Обязательны только dataset, year, month и box.")
        key = args["dataset"]
        require(isinstance(key,str) and key,"Укажите идентификатор набора.")
        sha = {"europe":server.europe, "moscow":server.default}.get(key,key)
        if not any(m["sha"] == sha for m in db.catalog()):
            return error(404,"Набор не найден.")
        require(isinstance(args["box"],list) and all(type(v) in (int,float) for v in args["box"]),
                "Границы задаются массивом чисел.")
        return send(summary(db.run(sha, args["year"], args["month"], args["box"])))
    if body is not None:
        return error(405,"Используйте GET.")
    if route == "health":
        return send(dict(status="ok", api="v1", version=VERSION))
    if route == "datasets":
        return send(catalog(server))
    if route == "openapi.json":
        return send(SPEC.read_bytes())
    if route == "history":
        return send({"items":[dict(id=r["id"], dataset=r["dataset"], year=r["year"], month=r["month"],
                                   created_utc=r["created"], box=json.loads(r["bounds"]), algorithm=r["version"])
                              for r in db.history()]})
    match = re.fullmatch(r"calculations/([A-Fa-f0-9]{16})(?:/(cells|series|check|report\.pdf|cells\.csv|series\.csv|bundle\.zip))?", route)
    if not match:
        return error(404,"Маршрут или номер расчёта не найден.")
    token, part = match.groups()
    token = token.upper()
    try:
        r = db.snapshot(token)
    except ValueError:
        return error(404,"Расчёт не найден.")
    if not part:
        return send(summary(r))
    if part == "series":
        return send(dict(id=token, items=[dict(year=s["year"], anomaly_c=s["value"],
                    coverage_pct=s["coverage"], valid_cells=s["count"]) for s in r["series"]]))
    if part == "cells":
        return send(dict(id=token, items=[dict(lat=c["lat"], lon=c["lon"], box=c["rect"],
                    temperature_c=c["t"], normal_c=c["norm"], anomaly_c=c["delta"], area_km2=c["area"],
                    weight_km2=c["area"] if c["delta"] is not None else 0,
                    reason=c["reason"], missing_years=c["missing"]) for c in r["cells"]]))
    if part == "check":
        return send(files_for_run(db,token))
    name = f"Isoterma_{token}_{part}"
    if part == "bundle.zip":
        return send(files_for_run(db,token,True),"application/zip", name)
    if part == "report.pdf":
        return send(pdf_report(r),"application/pdf", name)
    return send((cell_csv if part=="cells.csv" else series_csv)(r),"text/csv; charset=utf-8", name)
