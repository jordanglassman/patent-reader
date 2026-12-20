"""Deterministic scheduler and API checks with synthetic fixtures only."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi.testclient import TestClient
import pytest

from patent_reader import api, figures, resources, service, private
from patent_reader.resources import Budget, Busy
from test_api import reader, synthetic


def hold(budget, lane, started, release):
    with budget.job(lane):
        started.set()
        assert release.wait(8)


def test_two_jobs_ten_waiters_and_no_identifiers():
    budget = Budget(timeout=5)
    release = Event()
    with ThreadPoolExecutor(max_workers=12) as pool:
        try:
            occupied = []
            for i in range(2):
                started = Event()
                occupied.append(pool.submit(hold, budget, ('synthetic', i), started, release))
                assert started.wait(2)
            queued = [pool.submit(hold, budget, i, Event(), release) for i in range(10)]
            with budget.condition:
                assert budget.condition.wait_for(lambda: len(budget.queue) == 10, 2)
            with pytest.raises(Busy), budget.job('next'):
                pytest.fail('queue exceeded')
            with pytest.raises(Busy), budget.job('maintenance', background=True):
                pytest.fail('maintenance did not yield')
            result = budget.snapshot()
            assert result['active'] == 2 and result['queued'] == 10 and result['rejected'] == 1
            assert 'synthetic' not in str(result)
        finally:
            release.set()
        for task in occupied + queued:
            task.result()
    assert budget.snapshot()['active'] == budget.snapshot()['queued'] == 0


def test_same_lane_timeout_unrelated_progress_and_exception_release():
    budget = Budget(timeout=0.02)
    started, release = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(hold, budget, 'same', started, release)
        try:
            assert started.wait(2)
            with pytest.raises(Busy), budget.job('same'):
                pytest.fail('duplicate entered')
            with pytest.raises(ValueError), budget.job('other'), budget.job('nested'):
                assert budget.snapshot()['active'] == 2
                raise ValueError()
            assert budget.snapshot()['active'] == 1 and not budget.queue
        finally:
            release.set()
        task.result()


def test_cached_reads_bypass_busy_queue_and_return_retry_hint(reader, monkeypatch):
    budget = Budget(slots=1, waiting=0)
    for mod in (service, api, private, figures):
        monkeypatch.setattr(mod, 'jobs', budget)
    monkeypatch.setattr(figures, 'detect', lambda data: [])
    client = TestClient(api.create_app(reader), base_url='http://localhost')
    url = '/v1/documents'
    body = {'identifier': '1234567'}
    doc = client.post(url, json=body).json()
    base = doc['text']['href'].rsplit('/', 1)[0]
    assert client.get(base + '/figures/2').is_success
    token = client.post('/v1/private').json()['token']
    with budget.job('occupied'):
        assert client.post(url, json=body).json() == doc
        assert client.get(base + '/text').is_success
        assert client.get(base + '/figures/2').is_success
        failures = [
            client.post(url, json={'identifier': '2001/0000000'}),
            client.post('/v1/private/documents', json=body, headers={'X-Reader-Session': token}),
            client.get(base + '/pdf/pages/1'),
        ]
        for result in failures:
            assert result.status_code == 503 and result.headers['Retry-After'] == '5'
        assert reader.fetch.call_count == 2
    assert budget.snapshot()['rejected'] == 3
    assert budget.snapshot()['opens'] == 4
    assert client.post(url, json={'identifier': '2001/0000000'}).is_success


def test_duplicate_alias_rechecks_saved_document(reader, monkeypatch):
    budget = Budget()
    monkeypatch.setattr(service, 'jobs', budget)
    started, release = Event(), Event()

    def fetch(key, kind):
        started.set()
        assert release.wait(5)
        return synthetic(key, kind)

    reader.fetch.side_effect = fetch
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reader.open, '1234567')
        try:
            assert started.wait(2)
            second = pool.submit(reader.open, 'US1234567B2')
            with budget.condition:
                assert budget.condition.wait_for(lambda: len(budget.queue) == 1, 2)
        finally:
            release.set()
        assert second.result() == first.result()
    assert reader.fetch.call_count == 2


def test_private_session_budget_recovers_on_exit(reader):
    client = TestClient(api.create_app(reader), base_url='http://localhost')
    tokens = [client.post('/v1/private').json()['token'] for _ in range(4)]
    assert client.post('/v1/private').status_code == 429
    assert client.post('/v1/private/end', headers={'X-Reader-Session': tokens[0]}).is_success
    assert client.post('/v1/private').is_success


def test_aggregate_cpu_and_time(monkeypatch):
    monkeypatch.setattr(resources, '_previous', (1000, 800))
    monkeypatch.setattr(resources, 'cpu_sample', lambda: (1100, 875))
    ticks = iter([1., 1.2, 2., 2.4])
    monkeypatch.setattr(resources, 'monotonic', lambda: next(ticks))
    monkeypatch.setattr(resources, 'jobs', Budget())
    for _ in range(2):
        with resources.jobs.measure_open():
            pass
    result = resources.overview()
    assert result['cpuPercent'] == 25
    assert result['meanMs'] == 300 and result['maxMs'] == 400
    assert all(isinstance(value, (float, int, type(None))) for value in result.values())
