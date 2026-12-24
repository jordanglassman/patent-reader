"""Manual reports and opt-in reader diagnostics. The browser cannot choose mail headers or recipients."""
from contextlib import closing
from hashlib import sha256
import sqlite3
import time
from email.message import EmailMessage
import json
import os
import stat
from pathlib import Path
import secrets
import smtplib
import ssl
from typing import Literal

from .mail_quota import MailQuota
from .traffic import Window

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Report(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)
    category: Literal['Citation or highlighting', 'Text or formatting', 'PDF or drawings',
                      'Opening a document', 'Other']
    description: str = Field(min_length=1, max_length=1500, pattern=r'^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+$')
    edition: str | None = Field(default=None, pattern=r'^(?:US[0-9]{1,12}(?:A[19]?|B[12])|EP[0-9]{7}(?:A[12]|B1)|WO[0-9]{10}A[12])$')


class DiagnosticReport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    category: Literal['Automatic'] = 'Automatic'
    diagnostics: str = Field(max_length=12000, pattern=r'^Cited References bug report[^\n]*\nStage: [^\n]+\nServer: online · Reader API v1\nReproduce: ')


RUNTIME_MAIL = Path('/run/patent-reader-mail/report-mail')
HOSTED_PAUSE = Path('/etc/patent-reader-pause-automatic-reports')


class Mailbox(BaseModel):
    model_config = ConfigDict(extra='forbid')
    host: Literal['email-smtp.us-east-2.amazonaws.com']
    username: str = Field(pattern=r"^[!-~]{1,128}$", repr=False)
    password: SecretStr = Field(min_length=1)
    sender: str = Field(pattern=r'^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$')
    recipient: str = Field(pattern=r'^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$')

    @classmethod
    def configured(cls) -> 'Mailbox | None':
        if os.environ.get('PATENT_READER_REPORT_MAIL') != '1':
            return None
        try:
            with os.fdopen(os.open(RUNTIME_MAIL, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
                info = os.fstat(f.fileno())
                if (info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o400
                        or info.st_size > 4096):
                    return None
                return cls.model_validate_json(f.read(4097))
        except (OSError, ValueError):
            # Never surface validation details containing credentials.
            return None

    @classmethod
    def local(cls) -> 'Mailbox | None':
        directory = Path.home() / '.config' / 'citedref'

        def read_private(name: str, fields: set[str]) -> dict:
            with os.fdopen(os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
                info = os.fstat(f.fileno())
                if (info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o600
                        or info.st_size > 4096):
                    raise ValueError
                data = json.loads(f.read(4097))
                if not isinstance(data, dict) or data.keys() != fields:
                    raise ValueError
                return data

        try:
            info = directory.lstat()
            if info.st_uid != os.getuid() or info.st_mode != stat.S_IFDIR | 0o700:
                return None
            addresses = read_private('local-report.json', {'sender', 'recipient'})
            credentials = read_private('ses.json', {'username', 'password'})
            return cls(host='email-smtp.us-east-2.amazonaws.com', **addresses, **credentials)
        except (OSError, ValueError, AttributeError):
            return None

    def send(self, report: Report | DiagnosticReport) -> str:
        reference = 'CR-' + secrets.token_hex(6).upper()
        message = EmailMessage()
        message['Subject'] = f'Cited References bug report [{reference}] — {report.category}'
        message['From'] = self.sender
        message['To'] = self.recipient
        if isinstance(report, DiagnosticReport):
            message.set_content(f'Reference: {reference}\n\n{report.diagnostics}')
        else:
            edition = f'Edition: {report.edition}\n' if report.edition else ''
            message.set_content(f'Cited References bug report\nReference: {reference}\nCategory: {report.category}\n'
                                f'{edition}\nReader description:\n{report.description}')
        with smtplib.SMTP_SSL(self.host, 465, timeout=8, context=ssl.create_default_context()) as smtp:
            smtp.login(self.username, self.password.get_secret_value())
            smtp.send_message(message)
        return reference


def automatic_enabled(hosted: bool) -> bool:
    if hosted:
        return (os.environ.get('PATENT_READER_AUTOMATIC_REPORTS') == '1'
                and not HOSTED_PAUSE.exists())
    return not (Path.home() / '.config' / 'citedref' / 'disable-automatic-reports').exists()


def send_once(mail: Mailbox, report: Report | DiagnosticReport, path: Path, limit: Window,
              quota: MailQuota, owner: str = '') -> str | None:
    """Suppress duplicate diagnostics before charging the shared SES allowance."""
    if isinstance(report, Report):
        with quota.attempt(limit, owner, automatic=False):
            return mail.send(report)
    # Ignore opening mode (open/retry/cached) for otherwise identical issues.
    identity = '\n'.join(line for line in report.diagnostics.splitlines()
                         if not line.startswith('Reproduce: '))
    key = sha256(identity.encode()).digest()
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS receipts (digest BLOB PRIMARY KEY, expires INTEGER)')
            now = int(time.time())
            db.execute('DELETE FROM receipts WHERE expires <= ?', (now,))
            if not db.execute('INSERT OR IGNORE INTO receipts VALUES (?, ?)', (key, now + 86400)).rowcount:
                return None
        try:
            with quota.attempt(limit, owner, automatic=True):
                return mail.send(report)
        except Exception:
            with db:
                db.execute('DELETE FROM receipts WHERE digest = ?', (key,))
            raise
