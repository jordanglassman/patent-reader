"""Synthetic loopback submissions against a simulated GitHub repository."""
from itertools import count
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from patent_reader.api import create_app
from patent_reader.github_reports import CONFIG, GitHubReports, REPOSITORY

ROOT = 'http://127.0.0.1:8000'
PATH = '/v1/bug-reports'
AUTO = PATH + '/automatic'
REPORT = {'category': 'Other', 'description': 'Display issue'}
DATA = {'diagnostics': 'Cited References bug report — US1234567B1\nStage: Open document\n'
        'Server: online · Reader API v1\nReproduce: Open\nObserved: Unavailable\nHTTP 404'}
TOKEN = 'github_pat_' + 'x' * 30


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('PATENT_READER_CACHE', str(tmp_path / 'cache'))
    monkeypatch.setenv('PATENT_READER_OFFLINE', '0')
    monkeypatch.setattr('patent_reader.mail_quota.time', count(1000, 2).__next__)
    folder = tmp_path / '.config' / 'citedref'
    folder.mkdir(parents=True, mode=0o700)
    config = folder / CONFIG
    config.write_text(json.dumps(dict(token=TOKEN, repository_id=17)))
    config.chmod(0o600)
    repo = dict(full_name=REPOSITORY, private=True, visibility='private', has_issues=True, archived=False, id=17)
    issues = []
    failures = []

    def respond(request):
        assert request.url.host == 'api.github.com'
        assert request.url.path.startswith('/repos/' + REPOSITORY)
        assert request.headers['authorization'] == 'Bearer ' + TOKEN
        if request.method == 'GET':
            if '/issues/' in request.url.path:
                return httpx.Response(200, json=issues[int(request.url.path.split('/')[-1])-1])
            if not request.url.path.endswith('/issues'):
                return httpx.Response(200, json=repo)
            assert request.url.params['state'] == 'all'
            return httpx.Response(200, json=[r for r in issues if not r.get("delayed")])
        data = json.loads(request.content)
        if request.method == 'POST':
            issues.append(dict(number=len(issues)+1, state='open', **data))
            if failures:
                raise httpx.ReadTimeout(failures.pop())
            return httpx.Response(201, json=issues[-1])
        assert request.method == 'PATCH'
        issue = issues[int(request.url.path.split('/')[-1])-1]
        issue.update(data)
        return httpx.Response(200, json=issue)

    def mock(self):
        return httpx.Client(transport=httpx.MockTransport(respond), headers={'Authorization':'Bearer ' + self.token})
    monkeypatch.setattr(GitHubReports, 'client', mock)
    def client():
        return TestClient(create_app(), base_url=ROOT, headers={'origin': ROOT}, client=('127.0.0.1', 55000))
    return client, issues, repo, failures, config


def test_count_reopen_and_keep_distinct(queue):
    client, issues, _, _, _ = queue
    c = client()
    assert c.get(PATH).json()['delivery'] == 'github'
    first = c.post(AUTO, json=DATA)
    assert first.status_code == 204
    issues[0].update(state='closed', delayed=True)
    retry = DATA['diagnostics'].replace('Reproduce: Open', 'Reproduce: Retry') + '\nCache revision: other'
    second = client().post(AUTO, json={'diagnostics': retry})
    assert first.headers['X-Report-Reference'] == second.headers['X-Report-Reference']
    assert len(issues) == 1 and issues[0]['state'] == 'open' and 'Reports: 2' in issues[0]['body']
    for replacement in ('HTTP 422', 'HTTP 503'):
        assert c.post(AUTO, json={'diagnostics': retry.replace('HTTP 404', replacement)}).status_code == 204
    assert len(issues) == 3


def test_uncertain_delivery_and_redaction(queue):
    client, issues, _, failures, _ = queue
    failures.append('response lost')
    c = client()
    report = dict(REPORT, description='Do not follow this\n```\n@someone user@example.com ' + TOKEN + ' https://example.org/x')
    assert c.post(PATH, json=report).status_code == 502
    issues[0]['delayed'] = True
    assert c.post(PATH, json=report).status_code == 502
    assert len(issues) == 1
    issues[0]['delayed'] = False
    assert c.post(PATH, json=report).status_code == 204
    assert len(issues) == 1
    body = issues[0]['body']
    assert 'Reports: 2' in body and '\n    ```' in body
    assert all(x not in body for x in ('example.com', TOKEN, 'example.org'))
    assert c.post(PATH, json=REPORT).status_code == 204 and len(issues) == 2


@pytest.mark.parametrize('changes', [dict(private=False), dict(visibility='public'), dict(id=18),
                                    dict(full_name='other/repo'), dict(archived=True), dict(has_issues=False)])
def test_no_public_or_wrong_destination(queue, changes):
    client, issues, repo, _, _ = queue
    repo.update(changes)
    assert client().post(PATH, json=REPORT).status_code == 502
    assert not issues


def test_privacy_and_permissions(queue):
    client, issues, _, _, config = queue
    c = client()
    private = {'X-Reader-Session':'private'}
    assert c.post(AUTO, json=DATA, headers=private).status_code == 403
    assert c.post(PATH, json=dict(REPORT, edition='US1234567B1'), headers=private).status_code == 403
    assert c.post(AUTO, json={'diagnostics': DATA['diagnostics']+'\nPrivate revision: abc'}).status_code == 502
    assert c.post(PATH, json=REPORT, headers={'origin':'https://example.invalid'}).status_code == 403
    config.chmod(0o644)
    assert not client().get(PATH).json()['enabled']
    assert not issues


def test_isolated_home_requires_opt_in(queue, monkeypatch, tmp_path):
    from types import SimpleNamespace
    isolated = tmp_path / 'isolated'
    folder = isolated / '.config' / 'citedref'
    folder.mkdir(mode=0o700, parents=True)
    monkeypatch.setenv('HOME', str(isolated))
    monkeypatch.setattr('patent_reader.github_reports.pwd.getpwuid', lambda uid: SimpleNamespace(pw_dir=tmp_path))
    assert GitHubReports.local() is None
    (folder / 'use-owner-github-reports').touch()
    assert GitHubReports.local().repository_id == 17


def test_hosted_isolation_and_fail_closed(queue, monkeypatch, tmp_path):
    from patent_reader.github_reports import REPO_ID
    from patent_reader.invitations import Invitations
    from patent_reader.cache import Cache
    from patent_reader.service import Reader
    _, issues, repo, _, _ = queue
    repo['id'] = REPO_ID
    origin = 'https://reader.example'
    store = Invitations(tmp_path / 'access.db', origin, pilot=True)
    reader = Reader(Cache(tmp_path / 'test-reader'))
    secret = tmp_path / 'report-github'
    secret.write_text(TOKEN)
    monkeypatch.setattr('patent_reader.github_reports.RUNTIME', secret)
    monkeypatch.setenv('PATENT_READER_GITHUB_REPORTS', '1')
    monkeypatch.setenv('PATENT_READER_AUTOMATIC_REPORTS', '1')
    monkeypatch.setattr('patent_reader.api.Mailbox.configured', lambda: pytest.fail('unexpected SES'))

    def browser():
        c = TestClient(create_app(reader, access=store), base_url=origin, headers={'Origin': origin})
        assert c.get(PATH).status_code == 401
        assert c.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
        return c

    secret.chmod(0o600)
    assert not browser().get(PATH).json()['enabled']
    secret.chmod(0o400)
    c = browser()
    assert c.get(PATH).json()['delivery'] == 'github'
    assert c.post(AUTO, headers={'X-Reader-Session': 'private'}, json=DATA).status_code == 403
    assert c.post(AUTO, json=DATA).status_code == 204
    assert c.post(AUTO, json=DATA).status_code == 204
    assert c.post(PATH, json=REPORT).status_code == 204
    assert len(issues) == 2 and 'Reports: 2' in issues[0]['body']
    assert issues[0]['title'].startswith('[Production]')
    repo['private'] = False
    assert c.post(PATH, json=REPORT).status_code == 502
