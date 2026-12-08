"""Offline safety/contract tests: no real keys or network services."""
import importlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class FakeClock:
    def __init__(self):
        self.now = 1794528000.0  # 2026-11-13 00:00 UTC

    def __call__(self):
        return self.now


class ResourceGrid:
    def mean(self):
        return 0.2


def world():
    return SimpleNamespace(tick=100, active_event=None, event_history=[],
                           disaster=None, shelters=[],
                           weather=dict(temperature=15.,rain=0.,status='OFFLINE'),
                           agents={i: SimpleNamespace(health=100, group_id=0)
                                   for i in range(24)},
                           resources=ResourceGrid(), metrics={'birth': 7, 'kill': 2},
                           private_user_text='MUST NOT LEAVE THIS PROCESS')


def reply(choice='RAIN', generation='req-1'):
    return {'id': generation, 'model': 'typesafe/jev-1.14-2026-01-01',
            'provider': 'TypeSafe',
            'answers': {'world_event': {'type': 'choice', 'choice': choice}},
            'usage': {'input_tokens': 515, 'output_tokens': 2}}


class Transport:
    def __init__(self, directory):
        self.directory = directory
        self.calls = []
        self.catalog_calls = []
        self.catalog = {'data':[{'id':'typesafe/jev-1.14','context_length':262144,
            'pricing':{'prompt':0.00000453072438,'completion':0},
            'pricing_units':{'prompt':'token','completion':'token'}}]}
        self.metadata = {'data': {'limit': 30.0, 'limit_reset': 'monthly',
                                 'limit_remaining': 29.0, 'usage_monthly': 1.0,
                                 'usage': 800.0, 'hash': 'dedicated-hash',
                                 'name': 'NII-7', 'disabled': False,
                                 'created_at': '2026-11-01T00:00:00Z',
                                 'updated_at': '2026-11-01T00:00:00Z'}}
        self.answer = reply()
        self.code = 200
        self.error = None
        self.started = threading.Event()
        self.release = None
        self.reservation = None

    def __call__(self, method, url, headers, body, timeout, max_response):
        if url.endswith('/models'):
            self.catalog_calls.append((method,url,headers,body,timeout,max_response))
            return 200,json.dumps(self.catalog).encode(),{}
        self.calls.append((method, url, headers, body, timeout, max_response))
        if method == 'GET':
            return 200, json.dumps(self.metadata).encode(), {}
        self.reservation = json.loads((self.directory / 'jev-ledger.json').read_text())
        self.started.set()
        if self.release is not None:
            self.release.wait(2)
        if self.error:
            raise self.error
        data = self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode()
        return self.code, data, {'X-Generation-Id': 'header-id'}


class DirectorTests(unittest.TestCase):
    def setUp(self):
        try:
            self.module = importlib.import_module('nii7.director')
        except ModuleNotFoundError:
            self.fail('The optional, nonblocking Jev director has not been implemented')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.clock = FakeClock()
        self.transport = Transport(self.path)
        self.w = world()
        self.directors = []
        self.addCleanup(self.close_directors)

    def close_directors(self):
        if self.transport.release is not None:
            self.transport.release.set()
        for item in self.directors:
            item.close()
            if item._thread is not None:
                item._thread.join(2)

    def make(self, **kwargs):
        params = dict(state_dir=self.path, enabled=True, key='fake-test-key',
                      transport=self.transport, clock=self.clock)
        params.update(kwargs)
        result = self.module.EventDirector(**params)
        self.directors.append(result)
        return result

    def finish(self, director):
        if director._thread is not None:
            director._thread.join(2)
            self.assertFalse(director._thread.is_alive(), 'offline worker did not finish')
        return director.poll(self.w)

    def test_disabled_or_missing_private_key_never_requests(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(self.module, '_http_request', self.transport):
            off = self.module.EventDirector.from_environment(self.path)
            self.directors.append(off)
            self.assertIsNone(off.poll(self.w))
        with patch.dict(os.environ, {'NII7_JEV_ENABLED': '1', 'NII7_JEV_KEY_FILE': str(self.path/'missing')}, clear=True), patch.object(self.module, '_http_request', self.transport):
            missing = self.module.EventDirector.from_environment(self.path)
            self.directors.append(missing)
            self.assertIsNone(missing.poll(self.w))
        self.assertEqual(self.transport.calls, [])
        key = self.path / 'key.txt'
        key.write_text('fake-test-key')
        key.chmod(0o644)
        with patch.dict(os.environ, {'NII7_JEV_ENABLED': '1', 'NII7_JEV_KEY_FILE': str(key)}, clear=True), patch.object(self.module, '_http_request', self.transport):
            public = self.module.EventDirector.from_environment(self.path)
            self.directors.append(public)
            self.assertIsNone(public.poll(self.w))
        self.assertEqual(self.transport.calls, [])

    def test_wire_contract_has_fixed_choice_pool_and_aggregate_state_only(self):
        director = self.make()
        self.assertIsNone(director.poll(self.w))
        self.assertEqual(self.finish(director), 'RAIN')
        get, post = self.transport.calls
        self.assertEqual((get[0], get[1]), ('GET', 'https://routerai.ru/api/v1/key'))
        self.assertEqual((post[0], post[1]), ('POST', 'https://routerai.ru/api/v1/decisions'))
        self.assertEqual(post[2]['Authorization'], 'Bearer fake-test-key')
        self.assertEqual(post[2]['Content-Type'], 'application/json')
        self.assertEqual((post[4], post[5]), (8, 65536))
        self.assertLessEqual(len(post[3]), 6000)
        payload = json.loads(post[3])
        self.assertEqual(set(payload), {'model', 'state', 'questions'})
        self.assertEqual(payload['model'], 'typesafe/jev-1.14')
        question = payload['questions']['world_event']
        self.assertEqual(question['type'], 'choice')
        self.assertTrue(question['instructions'])
        self.assertEqual(set(question['criteria']), {'RAIN', 'DROUGHT', 'COLD', 'PLAGUE', 'NONE'})
        self.assertEqual(payload['state']['population'], 'stable')
        self.assertEqual(payload['state']['food'], 'scarce')
        self.assertEqual(payload['state']['population_count'], 24)
        self.assertNotIn(b'MUST NOT', post[3])
        self.assertNotIn('agents', payload['state'])
        self.assertEqual(self.transport.reservation['day_count'], 1)
        self.assertEqual(self.transport.reservation['last_attempt'], self.clock.now)
        self.assertTrue(self.transport.reservation['last_attempt_id'])
        ledger = json.loads((self.path/'jev-ledger.json').read_text())
        self.assertEqual(ledger['handled_attempt_id'], ledger['last_attempt_id'])
        self.assertEqual(ledger['last_generation_id'], 'req-1')
        self.assertEqual(ledger['last_usage'], {'input_tokens': 515, 'output_tokens': 2})
        self.assertIsNone(self.w.active_event)
        self.assertIsNone(director.poll(self.w))

    def test_unknown_non_choice_and_malformed_responses_are_rejected(self):
        for index, answer in enumerate((reply('RUN_CODE'), b'{bad', b'x'*65537,
                                       {'choices': [{'message': {'content': 'RAIN'}}]},
                                       {'answers': {'world_event': {'type': 'text', 'choice': 'RAIN'}}},
                                       reply('NONE'))):
            with self.subTest(index=index):
                self.transport.answer = answer
                director = self.make(state_dir=self.path / str(index))
                self.transport.directory = self.path / str(index)
                director.poll(self.w)
                self.assertIsNone(self.finish(director))
                director.close()

    def test_completion_is_discarded_when_stale_or_ecology_changed(self):
        for kind in ('tick', 'wall', 'active', 'fragile'):
            with self.subTest(kind=kind):
                self.w = world()
                directory = self.path / kind
                self.transport.directory = directory
                director = self.make(state_dir=directory)
                director.poll(self.w)
                director._thread.join(2)
                if kind == 'tick': self.w.tick += 121
                if kind == 'wall': self.clock.now += 121
                if kind == 'active': self.w.active_event = {'kind': 'COLD'}
                if kind == 'fragile': self.w.agents = {1: object()}
                self.assertIsNone(director.poll(self.w))
                ledger = json.loads((directory/'jev-ledger.json').read_text())
                self.assertEqual(ledger['handled_attempt_id'], ledger['last_attempt_id'])
                director.close()

    def test_attempt_reservation_and_daily_budget_survive_restart(self):
        first = self.make(max_daily=1)
        first.poll(self.w)
        self.assertEqual(self.finish(first), 'RAIN')
        first.close()
        second = self.make(max_daily=1)
        self.clock.now += 3600
        self.assertIsNone(second.poll(self.w))
        self.assertEqual(len(self.transport.calls), 2)
        self.clock.now += 86400
        self.transport.answer = reply('COLD', 'req-2')
        second.poll(self.w)
        self.assertEqual(self.finish(second), 'COLD')
        self.assertEqual([c[0] for c in self.transport.calls], ['GET','POST','GET','POST'])
        self.assertEqual(self.transport.reservation['day_count'], 1)

    def test_corrupt_ledger_disables_without_reset(self):
        ledger = self.path/'jev-ledger.json'
        for bad in ('{broken', '{}', '{"version": 1, "day_count": -1}'):
            ledger.write_text(bad)
            director = self.make()
            self.assertIsNone(director.poll(self.w))
            self.assertEqual(director.status, 'ledger-invalid')
            self.assertEqual(ledger.read_text(), bad)
            director.close()
        self.assertEqual(self.transport.calls, [])

    def test_http_failure_keeps_full_cooldown_and_does_not_retry(self):
        self.transport.code = 503
        director = self.make()
        director.poll(self.w)
        self.assertIsNone(self.finish(director))
        for delta in (0, 1, 3000, 598):
            self.clock.now += delta
            self.assertIsNone(director.poll(self.w))
        self.assertEqual(len(self.transport.calls), 2)
        self.clock.now += 1
        director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual([c[0] for c in self.transport.calls], ['GET','POST','POST'])
        self.assertEqual(self.transport.reservation['day_count'], 2)

    def test_terminal_http_errors_disable_until_restart(self):
        for code in (400, 401, 402):
            with self.subTest(code=code):
                directory = self.path/str(code)
                self.transport.directory = directory
                self.transport.code = code
                director = self.make(state_dir=directory)
                director.poll(self.w)
                self.assertIsNone(self.finish(director))
                count = len(self.transport.calls)
                self.clock.now += 86400
                self.assertIsNone(director.poll(self.w))
                self.assertEqual(len(self.transport.calls), count)
                self.assertEqual(director.status, 'http-{}'.format(code))
                director.close()

    def test_transport_timeout_counts_attempt_and_hides_exception_text(self):
        self.transport.error = TimeoutError('secret-fake-test-key')
        director = self.make()
        director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual(director.status, 'network-error')
        self.assertEqual(self.transport.reservation['day_count'], 1)
        self.assertNotIn('secret', director.status)
        director.close()
        restarted = self.make()
        self.assertIsNone(restarted.poll(self.w))
        self.assertEqual(len(self.transport.calls), 2)

    def test_single_flight_nonblocking_poll_and_close(self):
        self.transport.release = threading.Event()
        director = self.make()
        start = time.monotonic()
        director.poll(self.w)
        self.assertLess(time.monotonic()-start, 0.1)
        self.assertTrue(self.transport.started.wait(1))
        self.assertTrue(director._thread.daemon)
        self.clock.now += 86400
        for _ in range(30):
            self.assertIsNone(director.poll(self.w))
        self.assertEqual(len(self.transport.calls), 2)
        start = time.monotonic()
        director.close()
        self.assertLess(time.monotonic()-start, 0.1)
        self.transport.release.set()
        director._thread.join(2)
        self.assertIsNone(director.poll(self.w))

    def test_budget_metadata_must_prove_usable_key(self):
        for index, invalid in enumerate(({'limit': 0}, {'limit': float('nan')},
                                         {'limit_remaining': 0}, {'limit_remaining': float('inf')},
                                         {'limit_reset': 'daily'}, {'usage_monthly': -1})):
            with self.subTest(invalid=invalid):
                directory = self.path/str(index)
                self.transport.directory = directory
                before = dict(self.transport.metadata['data'])
                self.transport.metadata['data'].update(invalid)
                director = self.make(state_dir=directory)
                director.poll(self.w)
                self.assertIsNone(self.finish(director))
                self.assertEqual(director.status, 'key-budget-rejected')
                self.assertTrue(all(c[0]=='GET' for c in self.transport.calls))
                director.close()
                self.transport.metadata['data'] = before

    def test_budget_file_failure_prevents_paid_request(self):
        director = self.make()
        with patch.object(self.module.os, 'replace', side_effect=OSError('sensitive text')):
            director.poll(self.w)
            self.assertIsNone(self.finish(director))
        self.assertEqual([c[0] for c in self.transport.calls], ['GET'])
        self.assertEqual(director.status, 'ledger-write-error')

    def test_duplicate_generation_is_consumed_without_second_proposal(self):
        director = self.make()
        director.poll(self.w)
        self.assertEqual(self.finish(director), 'RAIN')
        self.clock.now += 3600
        director.poll(self.w)
        self.assertIsNone(self.finish(director))

    def test_numeric_environment_cannot_weaken_hard_caps(self):
        key = self.path/'key'
        key.write_text('fake-test-key\n')
        key.chmod(0o600)
        env = {'NII7_JEV_ENABLED':'1', 'NII7_JEV_KEY_FILE':str(key),
               'NII7_JEV_MIN_INTERVAL':'1', 'NII7_JEV_MAX_DAILY':'100',
               'NII7_JEV_MONTHLY_LIMIT':'1000'}
        with patch.dict(os.environ, env, clear=True), patch.object(self.module, '_http_request', self.transport):
            director = self.module.EventDirector.from_environment(self.path)
            self.directors.append(director)
            self.assertEqual(director.min_interval, 3600)
            self.assertEqual(director.max_daily, 24)
            self.assertEqual(director.monthly_limit, 500)

    def test_active_event_and_fragile_population_prevent_even_key_check(self):
        director = self.make()
        self.w.active_event = {'kind': 'RAIN'}
        self.assertIsNone(director.poll(self.w))
        self.w.active_event = None
        self.w.agents = {1: object()}
        self.assertIsNone(director.poll(self.w))
        self.assertEqual(self.transport.calls, [])

    def test_second_director_cannot_bypass_budget_in_same_directory(self):
        first = self.make()
        second = self.make()
        self.assertIsNone(second.poll(self.w))
        self.assertFalse(second.enabled)
        first.poll(self.w)
        self.assertEqual(self.finish(first), 'RAIN')
        self.assertEqual(len(self.transport.calls), 2)

    def test_utc_rollover_during_key_check_never_posts_with_old_validation(self):
        def crossing_midnight(*args):
            response = self.transport(*args)
            if args[0] == 'GET':
                self.clock.now += 60
            return response
        self.clock.now += 86370  # Thirty seconds before UTC midnight.
        director = self.make(transport=crossing_midnight)
        director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual([call[0] for call in self.transport.calls], ['GET'])

    def test_redirects_are_not_followed_with_bearer(self):
        from urllib.error import HTTPError
        from urllib.request import Request
        request = Request('https://routerai.ru/api/v1/decisions', headers={'Authorization':'Bearer fake-test-key'})
        with self.assertRaises(HTTPError):
            self.module._NoRedirect().redirect_request(request, None, 302, 'Found', {}, 'https://evil.example/')

    def test_high_limit_key_uses_local_budget_and_persistent_none_counter(self):
        self.transport.metadata['data'].update(limit=5000,limit_remaining=5000,usage_monthly=0)
        self.transport.answer=reply('NONE')
        director=self.make();director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual(director.hint_count,1)
        self.assertEqual(director.last_choice,'NONE')
        reserved=self.transport.reservation['month_spend_microrub']
        self.assertGreater(reserved,2000000)
        ledger=json.loads((self.path/'jev-ledger.json').read_text())
        self.assertLess(ledger['month_spend_microrub'],5000)
        self.assertEqual(ledger['hint_count'],1)
        self.assertEqual(len(self.transport.catalog_calls),1)
        self.assertNotIn('Authorization',self.transport.catalog_calls[0][2])
        director.close();restarted=self.make()
        self.assertEqual(restarted.hint_count,1)
        self.assertIsNone(restarted.poll(self.w))

    def test_monthly_budget_requires_room_for_full_reservation_and_rolls_over(self):
        director=self.make()
        ledger=dict(director._ledger);ledger.update(month='2026-11',month_spend_microrub=499000000)
        director._save(ledger);director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual(director.status,'monthly-limit')
        self.assertFalse(any(call[0]=='POST' for call in self.transport.calls))
        self.clock.now+=32*86400
        director.poll(self.w);self.assertEqual(self.finish(director),'RAIN')
        self.assertEqual(director.hint_count,1)
        self.assertEqual(director._ledger['month'],'2026-12')

    def test_ambiguous_failure_keeps_reserve_and_never_counts_hint(self):
        self.transport.error=TimeoutError('private')
        director=self.make();director.poll(self.w);self.finish(director)
        self.assertEqual(director.hint_count,0)
        self.assertGreater(director._ledger['month_spend_microrub'],2000000)
        director.close();restarted=self.make()
        self.assertEqual(restarted._ledger['month_spend_microrub'],director._ledger['month_spend_microrub'])

    def test_duplicate_response_does_not_double_count_hint(self):
        director=self.make();director.poll(self.w);self.finish(director)
        self.clock.now+=3600
        director.poll(self.w);self.finish(director)
        self.assertEqual(director.hint_count,1)

    def test_nonconsecutive_generation_replay_survives_restart(self):
        director=self.make()
        for generation in ('req-A','req-B'):
            self.transport.answer=reply('NONE',generation)
            director.poll(self.w);self.finish(director);self.clock.now+=3600
        director.close();director=self.make()
        self.transport.answer=reply('RAIN','req-A')
        director.poll(self.w)
        self.assertIsNone(self.finish(director))
        self.assertEqual(director.hint_count,2)

    def test_changed_or_unverifiable_catalog_prevents_paid_request(self):
        self.transport.catalog['data'][0]['pricing']['completion']=1
        director=self.make();director.poll(self.w);self.finish(director)
        self.assertEqual(director.status,'pricing-unverified')
        self.assertFalse(any(call[0]=='POST' for call in self.transport.calls))

    def test_empty_legacy_ledger_migrates_without_repeating_attempts(self):
        old=dict(version=1,day='',day_count=0,last_attempt=None,last_attempt_id='',
                 handled_attempt_id='',last_generation_id='',last_usage={})
        (self.path/'jev-ledger.json').write_text(json.dumps(old))
        director=self.make();director.poll(self.w);self.finish(director)
        self.assertEqual(director.hint_count,1)
        self.assertEqual(director._ledger['version'],2)

    def test_invalid_ledger_keeps_counter_safe_and_file_untouched(self):
        for bad in ('{}','[]','{"version":2,"hint_count":"bad"}'):
            p=self.path/'jev-ledger.json';p.write_text(bad)
            director=self.make()
            self.assertFalse(director.enabled)
            self.assertEqual(director.hint_count,0)
            self.assertEqual(director.last_choice,'')
            self.assertIsNone(director.poll(self.w))
            self.assertEqual(p.read_text(),bad)
            director.close()


if __name__ == '__main__':
    unittest.main()
