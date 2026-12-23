"""Synthetic mail transport and disposable admission records. No external services."""
import json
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
    assert client.post(PATH, headers={'origin':'https://different.example'}, json=REPORT).status_code == 403
    assert client.post(PATH, content='form').status_code == 415
    assert client.post(PATH, json={'description':'X'*9000}).status_code == 413
    for bad in [dict(recipient='someone'), dict(description='  '), dict(description='a'*1501),
                dict(edition='https://example.invalid/'), dict(category='Other\nCc: x')]:
        assert client.post(PATH, json=REPORT | bad).status_code == 422
    smtp.assert_not_called()
    for _ in range(5):
        assert client.post(PATH, json=REPORT | dict(edition='US12647040B2')).status_code == 204
    assert client.post(PATH, json=REPORT).status_code == 429
    mailbox = smtp.return_value.__enter__.return_value
    assert mailbox.send_message.call_count == 5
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
