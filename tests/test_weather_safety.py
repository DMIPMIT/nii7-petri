import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
from tests.test_climate import NOW,response
from nii7.weather import WeatherFeed

class WeatherSafetyTests(unittest.TestCase):
    def test_deeply_nested_corrupt_cache_is_offline(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'weather-cache.json').write_text('['*1100+'0'+']'*1100)
            feed=WeatherFeed(Path(d),enabled=False)
            self.assertEqual(feed.poll(NOW)['status'],'OFFLINE')
            feed.close()

    def test_hung_fetch_never_spawns_second_worker(self):
        gate=threading.Event();calls=[];entered=threading.Event()
        def fetch():
            calls.append(1);entered.set();gate.wait(5);return response()
        try:
            with tempfile.TemporaryDirectory() as d:
                f=WeatherFeed(Path(d),fetch=fetch)
                with patch('nii7.weather.time.monotonic',return_value=1.):f.poll(NOW)
                self.assertTrue(entered.wait(1))
                with patch('nii7.weather.time.monotonic',return_value=99999.):
                    f.poll(NOW+4*3600)
                self.assertEqual(len(calls),1)
                f.close()
        finally:gate.set()
