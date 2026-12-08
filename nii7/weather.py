"""Bounded Moscow model weather (MET Norway primary) for the simulation climate.

A single daemon worker fetches the fixed Moscow model-weather URL; poll() and
close() never wait on the network. poll() also never waits for disk I/O. The atomic
weather-cache.json remembers the last attempt (three-hour throttle, durable across
restarts) and the last valid snapshot. Stale, malformed or missing data is
served as an OFFLINE seasonal fallback and never reported as observed weather.
Enable network access only with NII7_WEATHER_ENABLED=1; a disabled feed still
serves a valid cache or the fallback.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import threading
import time
from pathlib import Path
from .met_weather import fetch_met
MAX_CACHE = 65536
MIN_INTERVAL = 10800.0
MAX_AGE = 21600.0  # 6h freshness, applied to observation AND fetch time
FUTURE_SKEW = 900.0

STATUSES = ('LIVE', 'CACHE', 'OFFLINE')
WEATHER_KEYS = ('temperature', 'rain', 'wind', 'is_day',
                'observed_at', 'fetched_at', 'status')

# Seasonal Moscow fallback means (°C) by month, used only when OFFLINE.
_SEASONAL = {1: -8.0, 2: -7.0, 3: -1.0, 4: 7.0, 5: 14.0, 6: 18.0,
             7: 20.0, 8: 18.0, 9: 12.0, 10: 6.0, 11: 0.0, 12: -6.0}


def _number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def parse_weather(data, now):
    """Normalize the weather adapter response; raises ValueError on anything off."""
    if not _number(now):
        raise ValueError('invalid clock')
    if not isinstance(data, dict):
        raise ValueError('invalid weather response')
    units = data.get('current_units')
    current = data.get('current')
    if not isinstance(units, dict) or not isinstance(current, dict):
        raise ValueError('invalid weather response')
    if (units.get('time') != 'unixtime' or units.get('temperature_2m') != '°C'
            or units.get('precipitation') != 'mm'
            or units.get('wind_speed_10m') != 'km/h'):
        raise ValueError('unexpected weather units')
    observed = current.get('time')
    if type(observed) is not int or observed < 0:
        raise ValueError('invalid observation time')
    if observed > now + FUTURE_SKEW or now - observed > MAX_AGE:
        raise ValueError('stale or future observation')
    temperature = current.get('temperature_2m')
    rain = current.get('precipitation')
    wind = current.get('wind_speed_10m')
    is_day = current.get('is_day')
    if not _number(temperature) or not -60.0 <= temperature <= 60.0:
        raise ValueError('invalid temperature')
    if not _number(rain) or not 0.0 <= rain <= 100.0:
        raise ValueError('invalid precipitation')
    if not _number(wind) or not 0.0 <= wind <= 300.0:
        raise ValueError('invalid wind')
    if type(is_day) is not int or is_day not in (0, 1):
        raise ValueError('invalid is_day')
    return {'temperature': float(temperature), 'rain': float(rain),
            'wind': float(wind), 'is_day': is_day,
            'observed_at': observed, 'fetched_at': now, 'status': 'LIVE'}


def validate_weather(snapshot) -> bool:
    """Strict shape/range check for weather persisted inside a World."""
    if not isinstance(snapshot, dict) or set(snapshot) != set(WEATHER_KEYS):
        raise ValueError('invalid weather snapshot')
    if not _number(snapshot['temperature']) or not -60.0 <= snapshot['temperature'] <= 60.0:
        raise ValueError('invalid weather temperature')
    if not _number(snapshot['rain']) or not 0.0 <= snapshot['rain'] <= 100.0:
        raise ValueError('invalid weather rain')
    if not _number(snapshot['wind']) or not 0.0 <= snapshot['wind'] <= 300.0:
        raise ValueError('invalid weather wind')
    if type(snapshot['is_day']) is not int or snapshot['is_day'] not in (0, 1):
        raise ValueError('invalid weather is_day')
    for key in ('observed_at', 'fetched_at'):
        value = snapshot[key]
        if not _number(value) or not 0.0 <= value <= 10 ** 13:
            raise ValueError('invalid weather timestamp')
    if snapshot['status'] not in STATUSES:
        raise ValueError('invalid weather status')
    return True


def default_weather(now=None):
    """OFFLINE fallback. Neutral 15°C daylight when now is None, otherwise a
    seasonal Moscow (UTC+3) estimate by month and local daytime. Timestamps
    stay 0 so fallback is never mistaken for an observation."""
    temperature, is_day = 15.0, 1
    if now is not None and _number(now):
        local = time.gmtime(float(now) + 3 * 3600)
        temperature = _SEASONAL[local.tm_mon]
        is_day = 1 if 6 <= local.tm_hour < 21 else 0
        temperature += 1.5 if is_day else -1.5
    return {'temperature': float(temperature), 'rain': 0.0, 'wind': 0.0,
            'is_day': is_day, 'observed_at': 0, 'fetched_at': 0,
            'status': 'OFFLINE'}


class WeatherFeed:
    """poll(now) is main-thread-only and never blocks on the network."""

    def __init__(self, state_dir, fetch=None, enabled=True):
        self._path = Path(state_dir) / 'weather-cache.json'
        self._fetch = fetch if fetch is not None else fetch_met
        self._fetch_enabled = bool(enabled)
        self._closed = False
        self._lock = threading.Lock()
        # Separate from the poll/result lock. Close can cancel an open staging
        # file without waiting for its write/fsync or a stalled network call.
        self._file_lock = threading.Lock()
        self._temporary = None
        self._result = None
        self._thread = None
        self._token = 0
        self._snapshot = None
        self._live = False
        self._last_attempt = 0.0
        self._load_cache()

    @classmethod
    def from_environment(cls, state_dir):
        """Network only with NII7_WEATHER_ENABLED=1 (disabled by default so
        unit/CLI runs stay offline); disabled still serves cache/fallback."""
        return cls(state_dir, enabled=os.environ.get('NII7_WEATHER_ENABLED') == '1')

    def _load_cache(self) -> None:
        try:
            if not self._path.exists():
                return
            with self._path.open('rb') as handle:
                raw = handle.read(MAX_CACHE + 1)
            if len(raw) > MAX_CACHE:
                raise ValueError('oversized weather cache')
            data = json.loads(raw.decode('utf-8'))
            if not isinstance(data, dict) or not set(data) <= {'last_attempt', 'snapshot'}:
                raise ValueError('invalid weather cache')
            attempt = data.get('last_attempt', 0.0)
            if not _number(attempt) or not 0.0 <= attempt <= 10 ** 13:
                raise ValueError('invalid weather cache attempt')
            snapshot = data.get('snapshot')
            if snapshot is not None:
                validate_weather(snapshot)
                self._snapshot = snapshot
            self._last_attempt = float(attempt)
        except (OSError, ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
            self._snapshot = None
            self._last_attempt = 0.0

    def _save_cache(self, attempt, snapshot) -> None:
        if self._closed:
            return
        payload = json.dumps({'last_attempt': attempt,
                              'snapshot': snapshot},
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        if len(payload) > MAX_CACHE:
            raise ValueError('weather cache too large')
        with self._file_lock:
            if self._closed:
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix='.weather-',
                                                     dir=str(self._path.parent))
            self._temporary = temporary
        try:
            with os.fdopen(descriptor, 'wb') as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            with self._file_lock:
                if not self._closed:
                    os.replace(temporary, str(self._path))
                    self._temporary = None
        finally:
            with self._file_lock:
                self._discard_temporary()

    def _discard_temporary(self):
        if self._temporary is not None:
            try:
                os.unlink(self._temporary)
            except FileNotFoundError:
                pass
            self._temporary = None

    @staticmethod
    def _fresh(snapshot, now) -> bool:
        for key in ('observed_at', 'fetched_at'):
            age = now - snapshot[key]
            if not -FUTURE_SKEW <= age <= MAX_AGE:
                return False
        return True

    def _drain(self) -> None:
        with self._lock:
            result = self._result
            self._result = None
        if result is None:
            return
        token, snapshot, cache_ok = result
        if token != self._token:
            return
        self._thread = None
        if not cache_ok:
            self._fetch_enabled = False
        if snapshot is not None:
            self._snapshot = snapshot
            self._live = True

    def _maybe_spawn(self, now) -> None:
        if not self._fetch_enabled or self._thread is not None:
            return
        rollback = self._last_attempt > now
        if not rollback and now - self._last_attempt < MIN_INTERVAL:
            return
        # One worker owns the reservation, fetch and cache update. A clock
        # rollback only persists the clamped timestamp and defers the request.
        self._last_attempt = now
        self._token += 1
        self._thread = threading.Thread(target=self._work,
                                        args=(self._token, now, self._snapshot, not rollback),
                                        name='nii7-weather', daemon=True)
        self._thread.start()

    def _work(self, token, attempt, previous, fetch_due) -> None:
        snapshot = None
        cache_ok = True
        try:
            # A restart must see the attempted request before any network I/O.
            self._save_cache(attempt, previous)
            if fetch_due and not self._closed:
                try:
                    candidate = parse_weather(self._fetch(), attempt)
                    validate_weather(candidate)
                    snapshot = candidate
                except Exception:
                    pass  # Keep the previous observation and its actual age.
                if snapshot is not None:
                    self._save_cache(attempt, snapshot)
        except (OSError, ValueError, TypeError):
            # An unwritable reservation prevents the fetch. If only the final
            # write failed, the new observation can still be served in memory.
            cache_ok = False
        with self._lock:
            self._result = (token, snapshot, cache_ok)

    def _poll(self, now):
        if not math.isfinite(now):
            return default_weather(None)
        self._drain()
        if not self._closed:
            self._maybe_spawn(now)
        snapshot = self._snapshot
        if snapshot is not None and self._fresh(snapshot, now):
            result = dict(snapshot)
            result['status'] = 'LIVE' if self._live else 'CACHE'
            return result
        return default_weather(now)

    def poll(self, now):
        """Return a normalized weather dict; never raises, never blocks."""
        try:
            return self._poll(float(now))
        except Exception:
            return default_weather(None)

    def close(self) -> None:
        """Mark closed; never join the daemon worker (it may sit in DNS)."""
        with self._file_lock:
            self._closed = True
            self._fetch_enabled = False
            try:
                self._discard_temporary()
            except OSError:
                pass  # The worker will retry cleanup when its write returns.
