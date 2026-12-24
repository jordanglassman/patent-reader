"""Synthetic mail transport and disposable admission records. No external services."""
import json
import re
import smtplib
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.invitations import Invitations
from patent_reader.service import Reader
from patent_reader.mail_quota import MailQuota

ORIGIN = 'https://reader.example'
PATH = '/v1/bug-reports'
REPORT = {'category': 'Other', 'description': 'Line one\nBcc: unrelated@example.invalid'}
CONFIG = dict(host='email-smtp.us-east-2.amazonaws.com', sender='reports@example.invalid',
              recipient='inbox@example.invalid', username='test', password='synthetic')


@pytest.fixture
def spaced(monkeypatch):
    # Space deliveries for tests of the separate hourly and browser limits.
    from itertools import count
    monkeypatch.setattr('patent_reader.mail_quota.time', count(1000, 2).__next__)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = Invitations(tmp_path/'access.db', ORIGIN)
    reader = Reader(Cache(tmp_path/'cache'))
    monkeypatch.setenv('PATENT_READER_REPORT_MAIL', '1')
    monkeypatch.setattr('patent_reader.bug_reports.RUNTIME_MAIL', tmp_path/'report-mail')
    monkeypatch.setattr('patent_reader.bug_reports.HOSTED_PAUSE', tmp_path/'pause')
    (tmp_path/'report-mail').write_text(json.dumps(CONFIG))
    smtp = MagicMock()
    monkeypatch.setattr(smtplib, 'SMTP_SSL', smtp)
    (tmp_path/'report-mail').chmod(0o400)
    return reader, store, smtp


def admitted(reader, store):
    client = TestClient(create_app(reader, access=store), base_url=ORIGIN, headers={'Origin': ORIGIN})
    assert client.post(PATH, json=REPORT).status_code == 401
    assert client.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
    return client


def test_email_envelope_and_limits(setup, spaced):
    reader, store, smtp = setup
    client = admitted(reader, store)
    assert client.get(PATH).json() == {'enabled': True}
    assert client.post(PATH + '/automatic', json=REPORT).status_code == 403
    assert client.post(PATH, headers={'origin':'https://different.example'}, json=REPORT).status_code == 403
    assert client.post(PATH, content='form').status_code == 415
    assert client.post(PATH, json={'description':'X'*9000}).status_code == 413
    for bad in [dict(recipient='someone'), dict(description='  '), dict(description='a'*1501),
                dict(edition='https://example.invalid/'), dict(category='Other\nCc: x')]:
        assert client.post(PATH, json=REPORT | bad).status_code == 422
    smtp.assert_not_called()
    references = []
    for _ in range(5):
        response = client.post(PATH, json=REPORT | dict(edition='US12647040B2'))
        assert response.status_code == 204
        reference = response.headers['X-Report-Reference']
        assert re.fullmatch(r'CR-[A-F0-9]{12}', reference)
        references.append(reference)
    assert len(set(references)) == 5
    assert client.post(PATH, json=REPORT).status_code == 429
    mailbox = smtp.return_value.__enter__.return_value
    assert mailbox.send_message.call_count == 5
    for reference, call in zip(references, mailbox.send_message.call_args_list):
        sent = call.args[0]
        assert f'[{reference}]' in str(sent['Subject'])
        assert f'Reference: {reference}' in sent.get_content().splitlines()
    msg = mailbox.send_message.call_args.args[0]
    assert str(msg['To']) == CONFIG['recipient'] and not msg['Bcc']
    assert 'US12647040B2' in msg.get_content() and 'US12647040B2' not in msg['Subject']
    assert 'synthetic' not in str(msg)


def test_failure_does_not_echo_submission_or_credentials(setup):
    reader, store, smtp = setup
    client = admitted(reader, store)
    smtp.side_effect = smtplib.SMTPException('synthetic')
    result = client.post(PATH, json=REPORT)
    assert result.status_code == 502 and not result.content
    assert 'X-Report-Reference' not in result.headers


def test_disabled_without_mail_settings_or_online_admission(setup, tmp_path):
    reader, store, smtp = setup
    assert not TestClient(create_app(reader), base_url='http://localhost').get(PATH).json()['enabled']
    reader.offline = True
    assert not admitted(reader, store).get(PATH).json()['enabled']
    reader.offline = False
    (tmp_path/'report-mail').chmod(0o600)
    (tmp_path/'report-mail').write_text('{}')
    (tmp_path/'report-mail').chmod(0o400)
    client = admitted(reader, store)
    assert not client.get(PATH).json()['enabled']
    assert client.post(PATH, json=REPORT).status_code == 503
    smtp.assert_not_called()


def test_local_sender_requires_opt_in_and_loopback(tmp_path, monkeypatch, spaced):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('PATENT_READER_CACHE', str(tmp_path / 'cache'))
    monkeypatch.setenv('PATENT_READER_OFFLINE', '0')
    smtp = MagicMock()
    monkeypatch.setattr(smtplib, 'SMTP_SSL', smtp)
    folder = tmp_path / '.config' / 'citedref'
    folder.mkdir(mode=0o700, parents=True)
    origin = 'http://127.0.0.1:8000'

    def client(url=origin, peer='127.0.0.1'):
        return TestClient(create_app(), base_url=url, client=(peer, 50000))

    def write(name, keys):
        path = folder / name
        path.write_text(json.dumps({k: CONFIG[k] for k in keys}))
        path.chmod(0o600)
        return path

    secret = write('ses.json', ['username', 'password'])
    assert not client().get(PATH).json()['enabled']
    write('local-report.json', ['sender', 'recipient'])
    assert not client('http://127.0.0.1:8153').get(PATH).json()['enabled']
    assert client(peer='192.0.2.1').post(PATH, json=REPORT).status_code == 503
    c = client()
    assert c.get(PATH).json() == {'enabled': True, 'automatic': True}
    assert c.post(PATH, json=REPORT).status_code == 403
    assert c.post(PATH, headers={'Origin': ORIGIN}, json=REPORT).status_code == 403
    smtp.assert_not_called()
    for _ in range(5):
        assert c.post(PATH, headers={'Origin': origin}, json=REPORT).status_code == 204
    assert c.post(PATH, headers={'Origin': origin}, json=REPORT).status_code == 429
    assert smtp.call_count == 5
    automatic = PATH + '/automatic'
    data = {'diagnostics': 'Cited References bug report\nStage: Reader link\nServer: online · Reader API v1\nReproduce: Open the link.'}
    headers = {'Origin': origin}
    assert c.post(automatic, headers=headers | {'X-Reader-Session': 'private'}, json=data).status_code == 403
    assert c.post(automatic, headers=headers, json=REPORT).status_code == 422
    assert c.post(automatic, headers=headers, json=data | {'recipient': 'other'}).status_code == 422
    assert c.post(automatic, headers=headers, json={'diagnostics': 'X'*17000}).status_code == 413
    assert c.post(automatic, json=data).status_code == 403
    assert c.get('/v1/library').json()['automaticReports']
    pause = folder / 'disable-automatic-reports'
    pause.touch()
    assert c.get(PATH).json() == {'enabled': True, 'automatic': False}
    assert 'automaticReports' not in c.get('/v1/library').json()
    assert c.post(automatic, headers=headers, json=data).status_code == 403
    pause.unlink()
    for i in range(20):
        payload = {'diagnostics': data['diagnostics'] + f'\nCache revision: {i}'}
        response = c.post(automatic, headers=headers, json=payload)
        assert response.status_code == 204
    assert c.post(automatic, headers=headers, json=data).status_code == 429
    sent = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert 'Automatic' in str(sent['Subject'])
    assert response.headers['X-Report-Reference'] in sent.get_content()
    assert data['diagnostics'] in sent.get_content()
    for instance in (c, client()):
        duplicate = instance.post(automatic, headers=headers, json=payload)
        assert duplicate.status_code == 200
        assert 'X-Report-Reference' not in duplicate.headers
    assert smtp.call_count == 25
    secret.chmod(0o644)
    assert not client().get(PATH).json()['enabled']
    secret.chmod(0o600)
    monkeypatch.setenv('PATENT_READER_OFFLINE', '1')
    assert not client().get(PATH).json()['enabled']


def test_automatic_reservation_expiry_and_failure(tmp_path, monkeypatch):
    from patent_reader import bug_reports
    from patent_reader.traffic import Window

    clock = MagicMock()
    clock.time.return_value = 10
    monkeypatch.setattr(bug_reports, 'time', clock)
    monkeypatch.setattr('patent_reader.mail_quota.time', clock.time)
    path = tmp_path / 'receipts.db'
    mail = MagicMock()
    report = bug_reports.DiagnosticReport(diagnostics=(
        'Cited References bug report — US1A\nStage: Reader link\n'
        'Server: online · Reader API v1\nReproduce: Open the link.'))
    limit = Window(3600, 20)

    def send():
        return bug_reports.send_once(mail, report, path, limit, MailQuota.hosted(tmp_path))

    mail.send.side_effect = OSError()
    with pytest.raises(OSError):
        send()

    def concurrent(_):
        assert send() is None
        return 'success'

    clock.time.return_value += 1
    mail.send.side_effect = concurrent
    assert send() == 'success'
    clock.time.return_value += 86399
    assert send() is None
    clock.time.return_value += 1
    assert send() == 'success'
    assert mail.send.call_count == 3
    assert b'US1A' not in path.read_bytes()


def test_hosted_pilot_delivery_controls(setup, tmp_path, monkeypatch, spaced):
    reader, _, smtp = setup
    store = Invitations(tmp_path/'pilot.db', ORIGIN, pilot=True)
    client = admitted(reader, store)
    path = PATH + '/automatic'
    data = {'diagnostics': 'Cited References bug report\nStage: Reader link\nServer: online · Reader API v1\nReproduce: Open the link.'}
    assert client.get(PATH).json() == {'enabled': True, 'automatic': False}
    assert client.post(path, json=data).status_code == 403
    monkeypatch.setenv('PATENT_READER_AUTOMATIC_REPORTS', '1')
    store.pause(True)
    assert client.get('/v1/library').json()['automaticReports']
    assert client.get(PATH).json()['automatic']
    assert client.post(path, headers={'Origin':'https://other.example'}, json=data).status_code == 403
    assert client.post(path, headers={'X-Reader-Session':'private'}, json=data).status_code == 403
    assert client.post(path, json=data | {'recipient':'bad'}).status_code == 422
    assert client.post(path, content='x'*16001, headers={'Content-Type':'application/json'}).status_code == 413
    pause = tmp_path/'pause'
    pause.touch()
    assert not client.get(PATH).json()['automatic']
    assert 'automaticReports' not in client.get('/v1/library').json()
    assert client.post(path, json=data).status_code == 403
    smtp.assert_not_called()
    assert client.post(PATH, json=REPORT).status_code == 204
    pause.unlink()
    for i in range(8):
        payload = {'diagnostics': data['diagnostics'] + f'\nCode {i}'}
        assert client.post(path, json=payload).status_code == 204
    assert client.post(path, json=payload).status_code == 200
    assert client.post(path, json=data).status_code == 429
    assert smtp.call_count == 9
    assert client.post('/access/forget').status_code == 204
    assert client.post(path, json=data).status_code == 401


def test_hosted_mail_rejects_insecure_files_and_other_relays(setup, tmp_path, monkeypatch):
    from patent_reader.bug_reports import Mailbox
    path = tmp_path/'report-mail'
    assert Mailbox.configured()
    path.chmod(0o644)
    assert not Mailbox.configured()
    path.write_text(json.dumps(CONFIG | {'host':'other.example'}))
    path.chmod(0o400)
    assert not Mailbox.configured()
    path.rename(tmp_path/'target')
    path.symlink_to(tmp_path/'target')
    assert not Mailbox.configured()
    path.unlink()
    assert not Mailbox.configured()
    (tmp_path/'target').rename(path)
    monkeypatch.delenv('PATENT_READER_REPORT_MAIL')
    assert not Mailbox.configured()


def test_provisioning_prompt_and_restrictions(monkeypatch, tmp_path):
    from deploy import encrypt_mail
    from io import StringIO
    from unittest.mock import Mock
    stream = StringIO()
    monkeypatch.setattr(stream, 'isatty', lambda: True)
    monkeypatch.setattr(encrypt_mail.sys, 'stdin', stream)
    target = tmp_path / 'mail.cred'
    user, password = 'A'*20, 'B'*44
    prompts = Mock(side_effect=[user, password, 'one', 'two',
                                user, password, CONFIG['recipient'], CONFIG['recipient']])
    monkeypatch.setattr(encrypt_mail.getpass, 'getpass', prompts)
    with pytest.raises(ValueError, match='mismatch'):
        encrypt_mail.read_mail()
    config = json.loads(encrypt_mail.read_mail())
    assert config == CONFIG | dict(sender='reports@citedref.com', username=user, password=password)
    for change in (dict(host='elsewhere.example'), dict(recipient='a@example.org,b@example.org'),
                   dict(sender='other@example.org'), dict(password='short'), dict(extra=1)):
        with pytest.raises(ValueError, match='Invalid credential'):
            encrypt_mail.install(json.dumps(config | change).encode(), target)
    assert not target.exists()


def test_shared_spacing_dedup_and_retry_after_restart(setup, tmp_path, monkeypatch):
    from unittest.mock import Mock

    reader, _, smtp = setup
    clock = Mock(return_value=1000.125)
    monkeypatch.setattr('patent_reader.mail_quota.time', clock)
    monkeypatch.setenv('PATENT_READER_AUTOMATIC_REPORTS', '1')
    store = Invitations(tmp_path/'pilot.db', ORIGIN, pilot=True)
    client = admitted(reader, store)
    other = admitted(reader, store)
    auto = PATH + '/automatic'
    data = {'diagnostics': 'Cited References bug report\nStage: Reader link\nServer: online · Reader API v1\nReproduce: Open.'}

    def blocked(response, seconds):
        assert response.status_code == 429
        assert response.headers['Retry-After'] == str(seconds)
        assert not response.content and 'X-Report-Reference' not in response.headers

    assert client.post(PATH, json=REPORT).status_code == 204
    clock.return_value += 0.999
    blocked(other.post(auto, json=data), 1)
    clock.return_value = 1001.125
    assert other.post(auto, json=data).status_code == 204
    assert client.post(auto, json=data).status_code == 200
    blocked(client.post(PATH, json=REPORT), 1)
    # Simulate a service restart. Reuse the same admitted cookie and private directory.
    fresh = TestClient(create_app(reader, access=store), base_url=ORIGIN,
                       headers={'Origin': ORIGIN}, cookies=client.cookies)
    blocked(fresh.post(PATH, json=REPORT), 1)
    assert smtp.call_count == 2
    clock.return_value += 1
    smtp.side_effect = TimeoutError()
    second = {'diagnostics': data['diagnostics'] + '\nObserved: Second issue.'}
    assert fresh.post(auto, json=second).status_code == 502
    smtp.side_effect = None
    blocked(fresh.post(auto, json=second), 1)
    clock.return_value += 1
    assert fresh.post(auto, json=second).status_code == 204
    assert smtp.call_count == 4
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(tmp_path/'report-quota.sqlite3')) as db:
        assert db.execute('SELECT * FROM attempts ORDER BY finished').fetchall() == [
            (1000.125,), (1001.125,), (1002.125,), (1003.125,)]


@pytest.mark.parametrize('hosted,daily,reserve', [(True, 150, 20), (False, 30, 5)])
def test_rolling_mail_budget_and_manual_reserve(hosted, daily, reserve, tmp_path, monkeypatch):
    from patent_reader.traffic import Limited, Window
    from unittest.mock import Mock

    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path/'.config'/'citedref').mkdir(parents=True)
    def budget():
        return MailQuota.hosted(tmp_path) if hosted else MailQuota.local()
    clock = Mock(return_value=86399.75)
    monkeypatch.setattr('patent_reader.mail_quota.time', clock)
    hourly = Window(3600, 1000)

    def submit(auto):
        with budget().attempt(hourly, 'browser', automatic=auto):
            pass

    for i in range(daily - reserve):
        submit(i != 0)
        clock.return_value += 2
    with pytest.raises(Limited) as exc:
        submit(True)
    assert exc.value.seconds == 86400 - 2*(daily-reserve)
    for i in range(reserve):
        submit(False)
        clock.return_value += 2
    with pytest.raises(Limited) as exc:
        submit(False)
    assert exc.value.seconds == 86400 - 2*daily
    clock.return_value = 86399.75 + 86400 - 0.125
    with pytest.raises(Limited) as exc:
        submit(False)
    assert exc.value.seconds == 1
    clock.return_value += 0.125
    submit(False)
    with pytest.raises(Limited) as exc:
        submit(False)
    assert exc.value.seconds == 2
    # Automatic mail needs enough expirations to get below the reserve threshold.
    with pytest.raises(Limited) as exc:
        submit(True)
    assert exc.value.seconds == 2*(reserve+1)


def test_mail_serialization_crash_and_corruption(tmp_path, monkeypatch):
    import subprocess
    import sys
    from unittest.mock import Mock
    from patent_reader.traffic import Limited, Window

    clock = Mock(return_value=100.)
    monkeypatch.setattr('patent_reader.mail_quota.time', clock)
    rate = Window(3600, 100)
    quota = MailQuota.hosted(tmp_path)
    def attempt():
        return MailQuota.hosted(tmp_path).attempt(rate, 'other', automatic=True)
    with quota.attempt(rate, 'manual', automatic=False):
        clock.return_value += 10
        with pytest.raises(Limited):
            with attempt():
                pytest.fail('second worker entered SMTP during a slow send')
    clock.return_value += 0.5
    with pytest.raises(Limited):
        with attempt():
            pytest.fail('one-second spacing measured from start instead of completion')
    clock.return_value += 0.5
    with attempt():
        pass
    # Abrupt worker death leaves a committed pending attempt but no stale lock.
    subprocess.run([sys.executable, '-B', '-c', """
import os, sys
from pathlib import Path
from patent_reader import mail_quota
from patent_reader.traffic import Window
mail_quota.time = lambda: 112.
with mail_quota.MailQuota.hosted(Path(sys.argv[1])).attempt(Window(3600, 10), 'x', automatic=False):
    os._exit(0)
""", str(tmp_path)], check=True)
    clock.return_value = 115.
    with pytest.raises(Limited) as exc:
        with attempt():
            pytest.fail('interrupted attempt ignored')
    assert exc.value.seconds == 1
    clock.return_value += 1
    with attempt():
        pass
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(quota.path)) as db:
        assert db.execute('SELECT count(finished) FROM attempts').fetchone() == (4,)
    quota.path.write_bytes(b'unreadable quota data')
    with pytest.raises(sqlite3.Error):
        with attempt():
            pytest.fail('invalid ledger allowed delivery')
