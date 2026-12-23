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

ORIGIN = 'https://reader.example'
PATH = '/v1/bug-reports'
REPORT = {'category': 'Other', 'description': 'Line one\nBcc: unrelated@example.invalid'}
CONFIG = dict(host='smtp.example.invalid', sender='reports@example.invalid',
              recipient='inbox@example.invalid', username='test', password='synthetic')


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = Invitations(tmp_path/'access.db', ORIGIN)
    reader = Reader(Cache(tmp_path/'cache'))
    monkeypatch.setenv('CREDENTIALS_DIRECTORY', str(tmp_path))
    (tmp_path/'report-mail').write_text(json.dumps(CONFIG))
    smtp = MagicMock()
    monkeypatch.setattr(smtplib, 'SMTP_SSL', smtp)
    return reader, store, smtp


def admitted(reader, store):
    client = TestClient(create_app(reader, access=store), base_url=ORIGIN, headers={'Origin': ORIGIN})
    assert client.post(PATH, json=REPORT).status_code == 401
    assert client.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
    return client


def test_email_envelope_and_limits(setup):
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
    (tmp_path/'report-mail').write_text('{}')
    client = admitted(reader, store)
    assert not client.get(PATH).json()['enabled']
    assert client.post(PATH, json=REPORT).status_code == 503
    smtp.assert_not_called()


def test_local_sender_requires_opt_in_and_loopback(tmp_path, monkeypatch):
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
    path = tmp_path / 'receipts.db'
    mail = MagicMock()
    report = bug_reports.DiagnosticReport(diagnostics=(
        'Cited References bug report — US1A\nStage: Reader link\n'
        'Server: online · Reader API v1\nReproduce: Open the link.'))
    limit = Window(3600, 20)

    def send():
        return bug_reports.send_once(mail, report, path, limit)

    mail.send.side_effect = OSError()
    with pytest.raises(OSError):
        send()

    def concurrent(_):
        assert send() is None
        return 'success'

    mail.send.side_effect = concurrent
    assert send() == 'success'
    clock.time.return_value += 86399
    assert send() is None
    clock.time.return_value += 1
    assert send() == 'success'
    assert mail.send.call_count == 3
    assert b'US1A' not in path.read_bytes()
