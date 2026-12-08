import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import tempfile

from nii7.climate import cold_load, growth_factor
from nii7.weather import (WeatherFeed, default_weather, parse_weather,
                          validate_weather)

NOW = 1794589200


def weather(temperature=15.0, rain=0.0, wind=0.0, is_day=1,
            observed_at=0, fetched_at=0, status='OFFLINE'):
    return {'temperature': temperature, 'rain': rain, 'wind': wind,
            'is_day': is_day, 'observed_at': observed_at,
            'fetched_at': fetched_at, 'status': status}


class WeatherExtraTests(unittest.TestCase):
    def test_default_weather_neutral_and_seasonal_msk(self):
        neutral = default_weather()
        self.assertEqual(neutral, weather(temperature=15.0))
        validate_weather(neutral)
        january_night = default_weather(1767225600)  # 2026-01-01 00:00 UTC = 03:00 MSK
        self.assertLess(january_night['temperature'], 0.0)
        self.assertEqual(january_night['is_day'], 0)
        july_day = default_weather(1782907200)  # 2026-07-01 12:00 UTC = 15:00 MSK
        self.assertGreater(july_day['temperature'], 15.0)
        self.assertEqual(july_day['is_day'], 1)
        self.assertEqual(january_night['observed_at'], 0)
        self.assertEqual(july_day['status'], 'OFFLINE')

    def test_validate_weather_strict_shape(self):
        validate_weather(weather())
        for bad in (None, [], weather(status='BOGUS'),
                    weather(temperature=61.), weather(rain=-.1),
                    weather(wind=301.), weather(is_day=True),
                    weather(observed_at=-1), weather(fetched_at=float('inf'))):
            with self.assertRaises(ValueError):
                validate_weather(bad)
        missing = weather()
        missing.pop('rain')
        with self.assertRaises(ValueError):
            validate_weather(missing)

    def test_from_environment_disabled_by_default_and_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop('NII7_WEATHER_ENABLED', None)
                feed = WeatherFeed.from_environment(Path(d))
                self.assertEqual(feed.poll(NOW)['status'], 'OFFLINE')
                feed.close()
            self.assertFalse((Path(d) / 'weather-cache.json').exists())

    def test_clock_rollback_clamps_attempt_without_relaunch(self):
        calls = []

        def fail():
            calls.append(1)
            raise OSError('offline')

        with tempfile.TemporaryDirectory() as d:
            feed = WeatherFeed(Path(d), fetch=fail)
            self.assertEqual(feed.poll(NOW)['status'], 'OFFLINE')
            for _ in range(200):
                if len(calls):
                    break
                time.sleep(.005)
            feed.poll(NOW + 1)  # drain the failed attempt
            feed.poll(NOW - 5000)  # rollback: clamp, no immediate relaunch
            feed.poll(NOW - 4999)
            self.assertEqual(len(calls), 1)
            feed.close()
            self.assertEqual(feed.poll(NOW + 7200)['status'], 'OFFLINE')

    def test_climate_bounds_across_grid(self):
        for temperature in (-60., -30., 0., 5., 15., 20., 28., 40., 60.):
            for rain in (0., 2., 100.):
                for day in (0, 1):
                    value = weather(temperature=temperature, rain=rain, is_day=day)
                    self.assertTrue(.6 <= growth_factor(value) <= 1.25)
                    self.assertTrue(0. <= cold_load(value) <= .035)

    def test_parse_weather_rejects_bad_now(self):
        data = {'current_units': {'time': 'unixtime'}, 'current': {}}
        with self.assertRaises(ValueError):
            parse_weather(data, float('nan'))
        with self.assertRaises(ValueError):
            parse_weather(['not', 'a', 'dict'], NOW)


if __name__ == '__main__':
    unittest.main()
