"""Offline tests. No request to the provider is made from the test suite."""
import io
import json
import unittest
from unittest.mock import patch
from weather import Unavailable, Weather, fetch


class TestWeather(unittest.TestCase):
    cities = [["Москва",37.6,55.75],["Казань",49.1,55.75]]

    def test_response_and_units(self):
        data=[dict(latitude=y,longitude=x,current=dict(time="2024-12-15T12:00",interval=900,
                   temperature_2m=-8.4,wind_speed_10m=3.1,precipitation=0,weather_code=3))
              for _,x,y in self.cities]
        with patch("weather.urlopen",return_value=io.BytesIO(json.dumps(data).encode())) as accessor:
            result=fetch(self.cities)
        self.assertIn("wind_speed_unit=ms",accessor.call_args.args[0])
        self.assertEqual(result["cities"][1]["name"],"Казань")
        self.assertEqual(result["cities"][0]["time_utc"],"2024-12-15T12:00:00Z")
        self.assertEqual(result["cities"][0]["precipitation_mm"],0)
        with patch("weather.urlopen",return_value=io.BytesIO(json.dumps(data[::-1]).encode())):
            with self.assertRaises(ValueError):fetch(self.cities)

    def test_cache_and_expiry(self):
        weather=Weather(dict(cities=self.cities,live=2))
        with patch("weather.fetch",side_effect=[dict(cities=[]),TimeoutError(),OSError()]) as loader, \
                patch("weather.time.monotonic",side_effect=[0,899,901,905,3601]):
            self.assertFalse(weather.current()["stale"])
            self.assertFalse(weather.current()["stale"])
            self.assertTrue(weather.current()["stale"])
            self.assertTrue(weather.current()["stale"])
            with self.assertRaises(Unavailable):weather.current()
            self.assertEqual(loader.call_count,3)
