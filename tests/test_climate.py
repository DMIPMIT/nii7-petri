import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from nii7.simulation import World

NOW = 1794589200

def response(now=NOW):
    return {'current_units': {'time':'unixtime','temperature_2m':'°C','precipitation':'mm',
                             'wind_speed_10m':'km/h','is_day':''},
            'current': {'time':now-300,'temperature_2m':-8.,'precipitation':.2,
                        'wind_speed_10m':12.,'is_day':0}}

class ClimateTests(unittest.TestCase):
    def test_weather_module_exists(self):
        import importlib.util
        self.assertIsNotNone(importlib.util.find_spec('nii7.weather'))

    def test_parse_moscow_current_units_ranges_and_age(self):
        from nii7.weather import parse_weather
        value=parse_weather(response(),NOW)
        self.assertEqual(value['temperature'],-8.)
        self.assertEqual(value['status'],'LIVE')
        for key,bad in [('temperature_2m',float('nan')),('precipitation',-1),('wind_speed_10m',999),('is_day',2),('time',NOW+3600)]:
            data=response();data['current'][key]=bad
            with self.assertRaises(ValueError):parse_weather(data,NOW)
        data=response();data['current_units']['temperature_2m']='°F'
        with self.assertRaises(ValueError):parse_weather(data,NOW)
        with self.assertRaises(ValueError):parse_weather(response(NOW-7*3600),NOW)

    def test_weather_worker_nonblocking_cache_restart_expiry(self):
        from nii7.weather import WeatherFeed
        gate=threading.Event();calls=[]
        def fetch():
            calls.append(1);gate.wait(2);return response()
        with tempfile.TemporaryDirectory() as d:
            feed=WeatherFeed(Path(d),fetch=fetch)
            started=time.monotonic();v=feed.poll(NOW)
            self.assertLess(time.monotonic()-started,.2)
            self.assertEqual(v['status'],'OFFLINE')
            for _ in range(10):feed.poll(NOW+1)
            self.assertLessEqual(len(calls),1)
            gate.set()
            for _ in range(200):
                v=feed.poll(NOW+2)
                if v['status']=='LIVE':break
                time.sleep(.005)
            self.assertEqual(v['status'],'LIVE');feed.close()
            cache=WeatherFeed(Path(d),enabled=False)
            self.assertEqual(cache.poll(NOW+100)['status'],'CACHE')
            self.assertEqual(cache.poll(NOW+7*3600)['status'],'OFFLINE')
            cache.close()
            restarted=WeatherFeed(Path(d),fetch=lambda:self.fail('hourly throttle lost'))
            restarted.poll(NOW+100);restarted.close()

    def test_bad_weather_cache_and_fetch_fail_open(self):
        from nii7.weather import WeatherFeed
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'weather-cache.json').write_text('{bad')
            def fail():raise OSError('offline')
            f=WeatherFeed(Path(d),fetch=fail)
            self.assertEqual(f.poll(NOW)['status'],'OFFLINE')
            time.sleep(.01)
            self.assertEqual(f.poll(NOW+1)['status'],'OFFLINE');f.close()

    def test_world_weather_roundtrip_and_climate_effect(self):
        from nii7.weather import parse_weather
        from nii7.climate import growth_factor, cold_load
        cold=parse_weather(response(),NOW)
        warm=copy.deepcopy(cold);warm.update(temperature=20.,is_day=1,rain=1.)
        self.assertLess(growth_factor(cold),growth_factor(warm))
        self.assertGreater(cold_load(cold),cold_load(warm))
        for v in (cold,warm):self.assertTrue(.6<=growth_factor(v)<=1.25)
        w=World(seed=7);w.weather=cold
        self.assertEqual(World.from_dict(w.to_dict()).weather,cold)
        old=w.to_dict();old.pop('weather')
        self.assertEqual(World.from_dict(old).weather['status'],'OFFLINE')
        old['weather']={'temperature':float('nan')}
        with self.assertRaises(ValueError):World.from_dict(old)
