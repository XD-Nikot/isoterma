"""Opt-in fetch of current model weather for fixed public city centres only."""
from datetime import datetime, timezone
from http.client import HTTPException
import json
import math
import threading
import time
from urllib.parse import urlencode
from urllib.request import urlopen

URL = "https://api.open-meteo.com/v1/forecast"
FIELDS = ("temperature_2m", "precipitation", "wind_speed_10m", "weather_code")


class Unavailable(Exception):
    pass


def fetch(cities):
    params = dict(latitude=",".join(str(y) for _, x, y in cities),
                  longitude=",".join(str(x) for _, x, y in cities),
                  current=",".join(FIELDS), wind_speed_unit="ms", timezone="GMT")
    with urlopen(URL+"?"+urlencode(params, safe=","), timeout=12) as response:
        payload = json.loads(response.read(512*1024))
    results = []
    if not isinstance(payload, list) or len(payload) != len(cities):
        raise ValueError("Incomplete weather reply")
    for (name, lon, lat), item in zip(cities, payload):
        w = item["current"]
        if abs(item["latitude"]-lat) > .6 or abs(item["longitude"]-lon) > .6:
            raise ValueError("Unexpected city")
        stamp = datetime.strptime(w["time"], "%Y-%m-%dT%H:%M")
        values = [w[k] for k in FIELDS]
        if not all(type(x) in (int, float) and math.isfinite(x) for x in values):
            continue
        results.append(dict(name=name, lon=lon, lat=lat, time_utc=stamp.isoformat()+"Z",
                            temperature_c=values[0], precipitation_mm=values[1],
                            wind_ms=values[2], weather_code=values[3], interval_s=w["interval"]))
    if not results:
        raise ValueError("Empty weather reply")
    return dict(provider="Open-Meteo", fetched_utc=datetime.now(timezone.utc).isoformat(),
                cities=results)


class Weather:
    def __init__(self, geography):
        self.cities = geography["cities"][:geography["live"]]
        self.lock = threading.Lock()
        self.last_fetch = self.last_attempt = -math.inf
        self.result = None

    def current(self):
        with self.lock:
            now = time.monotonic()
            if now-self.last_fetch < 900:
                return dict(self.result, stale=False)
            if now-self.last_attempt >= 60:
                self.last_attempt = now
                try:
                    self.result = fetch(self.cities)
                    self.last_fetch = now
                    return dict(self.result, stale=False)
                except (OSError, ValueError, KeyError, TypeError, HTTPException):
                    pass
            if now-self.last_fetch < 3600:
                return dict(self.result, stale=True)
            raise Unavailable("Нет связи с Open-Meteo. Повторите через минуту или откройте архив.")
