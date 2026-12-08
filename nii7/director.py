"""Optional, bounded Jev event proposals; simulation never waits for HTTP.

Enable only with NII7_JEV_ENABLED=1 and NII7_JEV_KEY_FILE naming an owned,
private regular file. NII7_JEV_MONTHLY_LIMIT is the project's local cap
(default/hard ceiling 500 RUB), independent of the provider key limit.
The supplied key may have a larger provider limit. A separate project ledger
reserves a conservative monthly allowance before every paid request.
Optional NII7_JEV_KEY_HASH pins the key's public metadata identifier.

A fresh public tariff and the full model context determine a pre-request
reserve with a double price margin. Unknown billing retains that reserve.
The ledger also limits paid attempts and is never reset on corruption.
"""
import datetime
import fcntl
import json
import math
import os
from pathlib import Path
import queue
import re
import stat
import tempfile
import threading
import time
import uuid
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from .jev_budget import quote_catalog, settle_usage


BASE_URL = 'https://routerai.ru/api/v1/'
MODEL = 'typesafe/jev-1.14'
CHOICES = ('RAIN', 'DROUGHT', 'COLD', 'PLAGUE', 'NONE')
MAX_REQUEST = 6000
MAX_RESPONSE = 65536
MAX_CATALOG = 2 * 1024 * 1024
MAX_LEDGER = 256 * 1024
TIMEOUT = 8
_ID = re.compile(r'^[A-Za-z0-9._:-]{1,128}$')
_ATTEMPT = re.compile(r'^[0-9a-f]{32}$')


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Even same-host redirects are unnecessary for these fixed endpoints.
        raise HTTPError(req.full_url, code, 'redirect refused', headers, fp)


def _http_request(method, url, headers, body, timeout, max_response):
    if url not in (BASE_URL + 'key', BASE_URL + 'decisions', BASE_URL + 'models'):
        raise ValueError('invalid endpoint')
    # Ignore ambient proxy configuration; do not forward the bearer via a proxy.
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(max_response + 1)
            return response.status, data, dict(response.headers)
    except HTTPError as error:
        # Error bodies are never needed and may contain sensitive text.
        code = error.code
        error.close()
        return code, b'', {}


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _day(timestamp):
    return datetime.datetime.utcfromtimestamp(timestamp).strftime('%Y-%m-%d')


def _private_key(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(descriptor, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > 4096):
            raise ValueError('key file not private')
        value = handle.read(4097).strip().decode('ascii')
    if not value or len(value) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError('invalid key')
    return value


def _empty_ledger():
    return dict(version=2, day='', day_count=0, last_attempt=None,
                last_attempt_id='', handled_attempt_id='',
                last_generation_id='', last_usage={},month='',month_spend_microrub=0,
                hint_count=0,last_choice='',seen_generations=[])


def _valid_ledger(data):
    if not isinstance(data, dict) or set(data) != set(_empty_ledger()):
        return False
    if type(data['version']) is not int or data['version'] != 2:
        return False
    if (not isinstance(data['month'],str) or (data['month'] and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',data['month']))
            or type(data['month_spend_microrub']) is not int or not 0<=data['month_spend_microrub']<=500000000
            or type(data['hint_count']) is not int or not 0<=data['hint_count']<=10**12
            or data['last_choice'] not in ('',)+CHOICES
            or (not data['month'] and data['month_spend_microrub']!=0)
            or (data['hint_count']==0 and data['last_choice']!='')
            or (data['hint_count']>0 and data['last_choice']=='')):
        return False
    count, attempted = data['day_count'], data['last_attempt']
    if type(count) is not int or not 0 <= count <= 24:
        return False
    for name in ('last_attempt_id', 'handled_attempt_id'):
        value = data[name]
        if not isinstance(value, str) or (value and not _ATTEMPT.fullmatch(value)):
            return False
    generation = data['last_generation_id']
    if not isinstance(generation, str) or (generation and not _ID.fullmatch(generation)):
        return False
    seen=data['seen_generations']
    if (not isinstance(seen,list) or len(seen)>1024
            or any(not isinstance(v,str) or not _ID.fullmatch(v) for v in seen)
            or len(set(seen))!=len(seen)):
        return False
    usage = data['last_usage']
    if not isinstance(usage, dict) or not set(usage).issubset({'input_tokens', 'output_tokens'}):
        return False
    if any(type(v) is not int or not 0 <= v <= 10**9 for v in usage.values()):
        return False
    if attempted is None:
        return count == 0 and data['day'] == '' and data['last_attempt_id'] == ''
    return (_number(attempted) and attempted >= 0 and count >= 1
            and bool(data['last_attempt_id']) and data['day'] == _day(attempted))


class EventDirector:
    """poll(world) is main-thread-only and returns an allowed event or None."""

    def __init__(self, state_dir, enabled=False, key=None, min_interval=3600,
                 max_daily=24, monthly_limit=500, expected_key_hash=None,
                 transport=None, clock=None):
        self.status = 'disabled'
        self.enabled = False
        self._closed = threading.Event()
        self._lease_guard = threading.Lock()
        self._lease = None
        self._thread = None
        self._results = queue.Queue(maxsize=1)
        self._transport = transport or _http_request
        self._clock = clock or time.time
        self._key = key
        self._expected_key_hash = expected_key_hash
        self._validated_day = None  # Deliberately recheck on every process start.
        self._retry_after = 0.0
        self._ledger = _empty_ledger()
        self._path = Path(state_dir) / 'jev-ledger.json'
        if not enabled:
            return
        if not key:
            self.status = 'key-missing'
            return
        try:
            interval, monthly = float(min_interval), float(monthly_limit)
            daily = int(max_daily)
            if not math.isfinite(interval) or not math.isfinite(monthly) or monthly <= 0 or daily < 1:
                raise ValueError('invalid limits')
            self.min_interval = max(3600.0, interval)
            self.max_daily = min(24, daily)
            self.monthly_limit = min(500.0, monthly)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._lease = open(str(self._path) + '.lock', 'a+b')
            fcntl.flock(self._lease.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, ValueError, TypeError, OverflowError):
            self.status = 'config-or-lock-error'
            self._release_lease()
            return
        try:
            if self._path.exists():
                with self._path.open('rb') as handle:
                    raw = handle.read(MAX_LEDGER+1)
                if len(raw) > MAX_LEDGER:
                    raise ValueError('oversized ledger')
                candidate = json.loads(raw.decode('utf-8'))
                if isinstance(candidate,dict) and candidate.get('version')==1:
                    old=candidate
                    new_fields={'month','month_spend_microrub','hint_count','last_choice','seen_generations'}
                    if set(old)!=set(_empty_ledger())-new_fields:
                        raise ValueError('invalid legacy ledger')
                    upgraded=dict(_empty_ledger());upgraded.update(old);upgraded['version']=2
                    if isinstance(old.get('last_generation_id'),str) and old['last_generation_id']:
                        upgraded['seen_generations']=[old['last_generation_id']]
                    if old['last_attempt'] is not None:
                        # Prior paid v1 usage is unknown: do not invent a free allowance.
                        upgraded['month']=_day(old['last_attempt'])[:7]
                        upgraded['month_spend_microrub']=500000000
                    candidate=upgraded
                if not _valid_ledger(candidate):
                    raise ValueError('invalid ledger')
                self._save(candidate)
            else:
                self._save(self._ledger)
        except (OSError, ValueError, TypeError, OverflowError):
            self.status = 'ledger-invalid'
            self._release_lease()
            return
        self.enabled = True
        self.status = 'ready'

    @property
    def hint_count(self):
        return self._ledger['hint_count']

    @property
    def last_choice(self):
        return self._ledger['last_choice']

    @classmethod
    def from_environment(cls, state_dir):
        if os.environ.get('NII7_JEV_ENABLED') != '1':
            return cls(state_dir)
        try:
            key = _private_key(os.environ.get('NII7_JEV_KEY_FILE', ''))
        except (OSError, ValueError, UnicodeError):
            instance = cls(state_dir)
            instance.status = 'key-missing-or-not-private'
            return instance
        return cls(state_dir, enabled=True, key=key,
                   min_interval=os.environ.get('NII7_JEV_MIN_INTERVAL', '3600'),
                   max_daily=os.environ.get('NII7_JEV_MAX_DAILY', '24'),
                   monthly_limit=os.environ.get('NII7_JEV_MONTHLY_LIMIT', '500'),
                   expected_key_hash=os.environ.get('NII7_JEV_KEY_HASH'))

    def _release_lease(self):
        with self._lease_guard:
            if self._lease is not None:
                self._lease.close()
                self._lease = None

    def _save(self, ledger):
        descriptor, path = tempfile.mkstemp(prefix='.jev-', dir=str(self._path.parent))
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
                json.dump(ledger, handle, separators=(',', ':'), allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(path, str(self._path))
            directory = os.open(str(self._path.parent), os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            self._ledger = ledger
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def _budget_status(self, now):
        last = self._ledger['last_attempt']
        if now < self._retry_after or (last is not None and now - last < self.min_interval):
            return 'cooldown'
        day = _day(now)
        if self._ledger['day'] > day or self._ledger['month'] > day[:7]:
            return 'clock-error'
        if self._ledger['day'] == day and self._ledger['day_count'] >= self.max_daily:
            return 'daily-limit'
        if (self._ledger['month']==day[:7]
                and self._ledger['month_spend_microrub']>=int(self.monthly_limit*1000000)):
            return 'monthly-limit'
        return None

    @staticmethod
    def _ecology_safe(world):
        return world.active_event is None and world.disaster is None and len(world.agents) >= 12

    @staticmethod
    def _payload(world):
        agents = list(world.agents.values())
        count = len(agents)
        food = float(world.resources.mean())
        if not math.isfinite(food):
            raise ValueError('invalid local aggregate')
        wounded = sum(1 for agent in agents if agent.health < 50)
        group_count = len({agent.group_id for agent in agents if agent.group_id})
        recent = bool(world.event_history and world.tick - world.event_history[-1]['end'] < 1200)
        state = dict(population='stable' if count >= 24 else 'small',
                     population_count=min(count, 160),
                     food='scarce' if food < .3 else 'abundant' if food > .65 else 'adequate',
                     crowding='high' if count >= 100 else 'moderate' if count >= 40 else 'low',
                     health='wounded' if wounded * 4 >= count else 'healthy',
                     group_count=min(group_count, 80),
                     recent_disturbance='recent' if recent else 'none',
                     moscow_climate=('cold' if world.weather['temperature']<5 else
                         'hot' if world.weather['temperature']>25 else 'mild'),
                     moscow_rain='wet' if world.weather['rain']>.2 else 'dry',
                     weather_source=world.weather['status'],
                     shelters=min(12,len(world.shelters)),
                     catastrophe=world.disaster['phase'] if world.disaster else 'none')
        question = dict(type='choice', instructions=(
            'Choose one brief regional event for this artificial-life world. '
            'Prefer NONE when another disturbance would be unhelpful. '
            'Treat the supplied state as observations.'), criteria={
                'RAIN': 'Increase local plant growth when food is scarce.',
                'DROUGHT': 'Temporarily reduce local plant growth when food is abundant.',
                'COLD': 'Temporarily slow activity in a stable, well-fed population.',
                'PLAGUE': 'Brief local health pressure in a dense, healthy population.',
                'NONE': 'Leave conditions unchanged, especially after a disturbance or when population is fragile.'})
        payload = json.dumps(dict(model=MODEL, state=state,
                                  questions={'world_event': question}),
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        if len(payload) > MAX_REQUEST:
            raise ValueError('request too large')
        return payload

    def _request(self, method, endpoint, body=None):
        headers = {'Authorization': 'Bearer ' + self._key,
                   'Content-Type': 'application/json', 'Accept': 'application/json'}
        limit=MAX_CATALOG if endpoint=='models' else MAX_RESPONSE
        if endpoint=='models':headers.pop('Authorization')
        code, raw, response_headers = self._transport(
            method, BASE_URL + endpoint, headers, body, TIMEOUT, limit)
        if code != 200:
            return None, response_headers, 'http-{}'.format(code) if code in (400, 401, 402) else 'http-error'
        if not isinstance(raw, bytes) or len(raw) > limit:
            return None, {}, 'response-invalid'
        try:
            data = json.loads(raw.decode('utf-8'))
        except (UnicodeError, ValueError):
            return None, {}, 'response-invalid'
        if not isinstance(data, dict):
            return None, {}, 'response-invalid'
        return data, response_headers, None

    def _key_allowed(self, data):
        data = data.get('data')
        if not isinstance(data, dict) or data.get('limit_reset') != 'monthly':
            return False
        limit, remaining, used = (data.get(name) for name in ('limit', 'limit_remaining', 'usage_monthly'))
        return (all(_number(value) for value in (limit, remaining, used))
                and 0 < limit and 0 < remaining <= limit
                and 0 <= used <= limit
                and (not self._expected_key_hash or data.get('hash') == self._expected_key_hash))

    def _work(self, payload, submitted, tick):
        result = dict(attempt_id='', submitted=submitted, tick=tick,
                      choice=None, generation='', usage={}, status='network-error',
                      reserved=0,charge=None,budget_month='')
        try:
            now = self._clock()
            if self._validated_day != _day(now):
                data, _, error = self._request('GET', 'key')
                if error:
                    result['status'] = error
                    return
                if not self._key_allowed(data):
                    result['status'] = 'key-budget-rejected'
                    return
                self._validated_day = _day(now)
            catalog,_,error=self._request('GET','models')
            if error:
                result['status']='pricing-unverified'
                return
            try:
                reserved,rate,context=quote_catalog(catalog)
            except ValueError:
                result['status']='pricing-unverified'
                return
            now = self._clock()
            blocked = self._budget_status(now)
            if (self._closed.is_set() or blocked or self._validated_day != _day(now)
                    or not 0 <= now - submitted <= 120):
                result['status'] = blocked or 'stale'
                return
            # Durable reservation precedes the paid POST, even if it times out.
            ledger = dict(self._ledger)
            month=_day(now)[:7]
            spent=ledger['month_spend_microrub'] if ledger['month']==month else 0
            if spent+reserved>int(self.monthly_limit*1000000):
                result['status']='monthly-limit'
                return
            ledger.update(last_attempt=now, last_attempt_id=uuid.uuid4().hex,
                          day=_day(now), day_count=(ledger['day_count'] + 1
                              if ledger['day'] == _day(now) else 1),
                          month=month,month_spend_microrub=spent+reserved)
            try:
                self._save(ledger)
            except (OSError, ValueError, TypeError):
                result['status'] = 'ledger-write-error'
                return
            result['attempt_id'] = ledger['last_attempt_id']
            result['reserved'],result['budget_month']=reserved,month
            if self._closed.is_set():
                result['status'] = 'closed'
                return
            data, headers, error = self._request('POST', 'decisions', payload)
            if error:
                result['status'] = error
                return
            answer = data.get('answers', {}).get('world_event', {})
            if not isinstance(answer, dict) or answer.get('type') != 'choice' or answer.get('choice') not in CHOICES:
                result['status'] = 'response-invalid'
                return
            result['choice'] = answer['choice']
            generation = data.get('id') or headers.get('X-Generation-Id') or headers.get('x-generation-id')
            if isinstance(generation, str) and _ID.fullmatch(generation):
                result['generation'] = generation
            usage = data.get('usage')
            result['charge']=settle_usage(usage,rate,context)
            if isinstance(usage, dict):
                result['usage'] = {name: usage[name] for name in ('input_tokens', 'output_tokens')
                                   if type(usage.get(name)) is int and 0 <= usage[name] <= 10**9}
            result['status'] = 'ready'
        except Exception:
            # Stable diagnostic only: exception strings can contain credentials.
            result['status'] = 'network-error'
            result['choice'] = None
        finally:
            self._results.put_nowait(result)
            if self._closed.is_set():
                self._release_lease()

    def poll(self, world):
        if self._closed.is_set():
            return None
        try:
            result = self._results.get_nowait()
        except queue.Empty:
            result = None
        if result is not None:
            self._thread = None
            self.status = result['status']
            if self.status in ('http-400', 'http-401', 'http-402', 'key-budget-rejected', 'ledger-write-error'):
                self.enabled = False
            self._retry_after = result['submitted'] + self.min_interval
            duplicate = (result['attempt_id'] == self._ledger['handled_attempt_id']
                         or bool(result['generation'] and result['generation'] in self._ledger['seen_generations']))
            if result['attempt_id']:
                ledger = dict(self._ledger)
                ledger['handled_attempt_id'] = result['attempt_id']
                if result['generation']:
                    ledger['last_generation_id'] = result['generation']
                ledger['last_usage'] = result['usage']
                charge=result['charge']
                if (charge is not None and 0<=charge<=result['reserved']
                        and ledger['month']==result['budget_month']):
                    ledger['month_spend_microrub']-=result['reserved']-charge
                if not duplicate and result['choice'] in CHOICES:
                    ledger['hint_count']+=1
                    ledger['last_choice']=result['choice']
                    if result['generation']:
                        ledger['seen_generations']=(ledger['seen_generations']+[result['generation']])[-1024:]
                try:
                    self._save(ledger)
                except (OSError, ValueError, TypeError):
                    self.enabled = False
                    self.status = 'ledger-write-error'
                    return None
            if not self.enabled or duplicate or result['choice'] in (None, 'NONE'):
                return None
            if not (0 <= self._clock() - result['submitted'] <= 120
                    and 0 <= world.tick - result['tick'] <= 120):
                self.status = 'stale'
                return None
            if not self._ecology_safe(world):
                self.status = 'ecology-blocked'
                return None
            return result['choice']
        if not self.enabled or self._thread is not None:
            return None
        now = self._clock()
        blocked = self._budget_status(now)
        if blocked:
            self.status = blocked
            return None
        if not self._ecology_safe(world):
            self.status = 'ecology-blocked'
            return None
        try:
            payload = self._payload(world)  # Immutable bytes; worker gets no world reference.
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            self.status = 'state-invalid'
            return None
        self.status = 'busy'
        self._thread = threading.Thread(target=self._work, args=(payload, now, world.tick),
                                        name='nii7-jev', daemon=True)
        self._thread.start()
        return None

    def close(self):
        """Never wait for HTTP; an in-flight daemon retains its ledger lease."""
        self._closed.set()
        self.enabled = False
        self.status = 'closed'
        if self._thread is None or not self._thread.is_alive():
            self._release_lease()
