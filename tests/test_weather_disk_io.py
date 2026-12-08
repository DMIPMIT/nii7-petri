import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from nii7.weather import MIN_INTERVAL, WeatherFeed
from tests.test_climate import NOW, response


class WeatherDiskTests(unittest.TestCase):
    def test_slow_reservation_never_blocks_poll_and_precedes_network(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'weather-cache.json'
            attempts = []
            def fetch():
                attempts.append(json.loads(path.read_text())['last_attempt'])
                return response()

            feed = WeatherFeed(directory, fetch=fetch)
            entered, release = threading.Event(), threading.Event()
            original_save = feed._save_cache
            def slow_save(*args):
                entered.set()
                release.wait(.6)
                return original_save(*args)

            with patch.object(feed, '_save_cache', side_effect=slow_save):
                try:
                    start = time.monotonic()
                    self.assertEqual(feed.poll(NOW)['status'], 'OFFLINE')
                    self.assertLess(time.monotonic() - start, .2)
                    self.assertTrue(entered.wait(1))
                    self.assertEqual(attempts, [])
                    self.assertEqual(feed.poll(NOW+1)['status'], 'OFFLINE')
                    release.set()
                    feed._thread.join(4)
                    self.assertEqual(feed.poll(NOW+2)['status'], 'LIVE')
                    self.assertEqual(attempts, [NOW])
                    self.assertEqual(json.loads(path.read_text())['snapshot']['temperature'], -8.)
                finally:
                    release.set()
                    feed.close()

    def test_close_during_reservation_prevents_fetch_and_late_snapshot_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            feed = WeatherFeed(directory, fetch=lambda: calls.append(1))
            entered, release = threading.Event(), threading.Event()
            fsync = os.fsync
            def slow_first_sync(descriptor):
                if not entered.is_set():
                    entered.set()
                    release.wait(3)
                fsync(descriptor)

            with patch('nii7.weather.os.fsync', side_effect=slow_first_sync):
                try:
                    feed.poll(NOW)
                    self.assertTrue(entered.wait(1))
                    start = time.monotonic()
                    feed.close()
                    self.assertLess(time.monotonic() - start, .2)
                    self.assertEqual(list(Path(directory).glob('.weather-*')), [])
                    replacement = WeatherFeed(directory, fetch=response)
                    replacement.poll(NOW+3)
                    replacement._thread.join(4)
                    self.assertEqual(replacement.poll(NOW+4)['status'], 'LIVE')
                    replacement.close()
                finally:
                    release.set()
                    feed._thread.join(4)
            self.assertEqual(calls, [])
            saved = json.loads((Path(directory) / 'weather-cache.json').read_text())
            self.assertEqual(saved['last_attempt'], NOW+3)
            self.assertEqual(saved['snapshot']['temperature'], -8.)

    def test_unwritable_attempt_disables_network(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            feed = WeatherFeed(directory, fetch=lambda: calls.append(1))
            with patch.object(feed, '_save_cache', side_effect=OSError('disk full')):
                feed.poll(NOW)
                if feed._thread:
                    feed._thread.join(1)
                self.assertEqual(feed.poll(NOW + MIN_INTERVAL + 1)['status'], 'OFFLINE')
                self.assertIsNone(feed._thread)
                self.assertEqual(calls, [])
            feed.close()
