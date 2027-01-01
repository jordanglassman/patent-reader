"""Single-writer delivery to a pinned private issue repository. No user-selected URLs."""
from contextlib import closing
import sqlite3
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import stat
import time

import httpx

from .bug_reports import DiagnosticReport, Report
from .mail_quota import MailQuota
from .traffic import Window

REPOSITORY = 'jordanglassman/citedref-bug-reports'
BASE = 'https://api.github.com/repos/' + REPOSITORY
CONFIG = 'github-reports.json'
RUNTIME = Path('/run/patent-reader-github/report-github')
REPO_ID = 1521047356
MARKER = re.compile(r'<!-- citedref:v1:([a-f0-9]{64}) -->\nReports: ([0-9]{1,12}) · Reference: (CR-[A-F0-9]{12})\n')
SECRET = re.compile(r'(?i)https?://\S+|\S{1,128}@\S+|\b(?:github_pat_|gh[pousr]_|AKIA|ASIA)[\w-]+|'
                    r'\b(?:bearer|password|token|api[_ -]?key|secret|authorization)\b[ :=]+[^\n]+')
PRIVATE = re.compile(r'(?im)^Private revision:|^Private mode saved|^Reproduce: Start a private session')


def prepare(report: Report | DiagnosticReport) -> tuple[str, str, str]:
    """Keep only presentation data, never caller-controlled Markdown or issue metadata."""
    if isinstance(report, DiagnosticReport):
        if PRIVATE.search(report.diagnostics):
            raise ValueError('Private diagnostics')
        raw = report.diagnostics
        lines = raw.split('\n')
        stage = lines[1].removeprefix('Stage: ')
        title = stage if stage in {'Open document', 'Document retrieval and validation',
                                   'Document normalization and display', 'Drawing display',
                                   'Reader link', 'Reader startup', 'Load normalized text',
                                   'Clipboard'} else 'Reader diagnostic'
        target = lines[0].partition(' — ')[2]
        if re.fullmatch(r'(?:US|EP|WO)?[ 0-9,/-]{1,42}(?:[AB][129]?)?', target, re.I | re.ASCII):
            title += ' · ' + target
        # A new revision, download or retry mode does not by itself change the fault.
        identity = '\n'.join(line for line in lines if not line.startswith(
            ('Reproduce: ', 'Cache revision: ', 'Text JSON: ', 'PDF SHA-256: ',
             'Text processor and source SHA-256: ', 'Unverified PDF preview SHA-256: ')))
    else:
        title = report.category + (' · ' + report.edition if report.edition else '')
        raw = f'Category: {report.category}\nEdition: {report.edition or "omitted"}\n\n{report.description}'
        identity = raw
    key = sha256(('v1/' + report.category + '/' + ' '.join(identity.split())).encode()).hexdigest()
    safe = SECRET.sub('[redacted]', raw).replace('@', '＠')
    safe = ''.join(c for c in safe if c.isprintable() or c in '\n\t')
    # Indented code is literal even when a report contains fences, mentions or HTML.
    detail = '\n'.join('    ' + line for line in safe.split('\n'))
    return key, title, detail


@dataclass(frozen=True)
class GitHubReports:
    token: str = field(repr=False)
    repository_id: int
    hosted: bool = False

    @classmethod
    def production(cls) -> 'GitHubReports':
        with os.fdopen(os.open(RUNTIME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            info = os.fstat(f.fileno())
            if info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o400 or info.st_size > 320:
                raise ValueError('Unsafe credential')
            token = f.read(321).decode('ascii')
        if not re.fullmatch(r'github_pat_[a-zA-Z0-9_]{20,300}', token):
            raise ValueError('Invalid credential')
        return cls(token, REPO_ID, hosted=True)

    @classmethod
    def local(cls) -> 'GitHubReports | None':
        folder = Path.home() / '.config' / 'citedref'
        # A dedicated launcher's isolated HOME can opt in to this one credential.
        # Leave SMTP, quotas and all other configuration under the isolated HOME.
        if (folder / 'use-owner-github-reports').is_file():
            folder = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.config' / 'citedref'
        path = folder / CONFIG
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        info = folder.lstat()
        if info.st_uid != os.getuid() or info.st_mode != stat.S_IFDIR | 0o700:
            raise ValueError('Invalid report directory')
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            info = os.fstat(f.fileno())
            if info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o600 or info.st_size > 1024:
                raise ValueError('Invalid report configuration')
            config = json.loads(f.read(1025))
        if (not isinstance(config, dict) or type(config.get('repository_id')) is not int
                or not isinstance(config.get('token'), str)
                or not re.fullmatch(r'github_pat_[a-zA-Z0-9_]{20,300}', config['token'])):
            raise ValueError('Invalid report configuration')
        return cls(config['token'], config['repository_id'])

    def client(self) -> httpx.Client:
        return httpx.Client(headers={'Authorization': 'Bearer ' + self.token,
                                     'Accept': 'application/vnd.github+json'},
                            timeout=5, follow_redirects=False, trust_env=False)

    def verify(self, client: httpx.Client) -> int:
        repo = client.get(BASE).raise_for_status().json()
        if (not isinstance(repo, dict) or repo.get('full_name') != REPOSITORY
                or repo.get('private') is not True or repo.get('visibility') != 'private'
                or repo.get('has_issues') is not True or repo.get('archived') is not False
                or type(repo.get('id')) is not int or repo['id'] <= 0
                or self.repository_id != repo['id']):
            raise ValueError('Private issue repository unavailable')
        return repo['id']

    def send(self, report: Report | DiagnosticReport, quota: MailQuota,
             limit: Window, owner: str) -> str:
        key, title, detail = prepare(report)
        if self.hosted:
            key = sha256(('production/' + key).encode()).hexdigest()
            title = '[Production] ' + title
        # The existing cross-process quota lock serializes lookup and write, even
        # across restarts. GitHub list results can lag behind acknowledged writes.
        with quota.attempt(limit, owner, automatic=isinstance(report, DiagnosticReport)):
            try:
                with self.client() as client:
                    self.verify(client)
                    with closing(sqlite3.connect(quota.path.with_name('github-reports.sqlite3'),
                                                 isolation_level=None)) as db:
                        db.execute('CREATE TABLE IF NOT EXISTS tickets (repo INTEGER, digest TEXT, '
                                   'number INTEGER, pending REAL, PRIMARY KEY(repo, digest))')
                        return self._deliver(client, db, key, title, detail)
            except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
                raise RuntimeError('Issue delivery unconfirmed') from None

    @staticmethod
    def _lookup(client: httpx.Client, key: str) -> int | None:
        start = time.monotonic()
        for page in range(1, 21):
            response = client.get(BASE + '/issues', params=dict(state='all', per_page=100,
                                  sort='created', direction='desc', page=page)).raise_for_status()
            rows = response.json()
            if not isinstance(rows, list) or time.monotonic() - start > 15:
                raise ValueError
            for row in rows:
                match = MARKER.match(row.get('body') or '')
                if 'pull_request' not in row and match and match[1] == key:
                    return row['number']
            if 'next' not in response.links:
                return None
        raise ValueError('Incomplete issue list')

    def _deliver(self, client: httpx.Client, db: sqlite3.Connection, key: str,
                 title: str, detail: str) -> str:
        def record(number: int | None) -> None:
            db.execute('INSERT OR REPLACE INTO tickets VALUES (?, ?, ?, ?)',
                       (self.repository_id, key, number, time.time()))

        entry = db.execute('SELECT number, pending FROM tickets WHERE repo=? AND digest=?',
                           (self.repository_id, key)).fetchone()
        number = entry[0] if entry and entry[0] else self._lookup(client, key)
        if number is not None:
            if type(number) is not int or number <= 0:
                raise ValueError
            url = f'{BASE}/issues/{number}'
            row = client.get(url).raise_for_status().json()
            body = row['body']
            match = MARKER.match(body)
            if not match or match[1] != key or 'pull_request' in row or row['number'] != number:
                raise ValueError
            record(number)
            ref = match[3]
            updated = (f'<!-- citedref:v1:{key} -->\nReports: {int(match[2])+1} · Reference: {ref}\n'
                       + body[match.end():])
            changes = {'body': updated}
            if row['state'] == 'closed':
                changes['state'] = 'open'
            result = client.patch(url, json=changes).raise_for_status().json()
            if result['number'] != number or result['body'] != updated or result['state'] != 'open':
                raise ValueError
            return ref
        # A timeout or crash may have created an issue that is not listed yet.
        if entry and time.time() - entry[1] < 120:
            raise ValueError('Issue creation unconfirmed')
        record(None)
        ref = 'CR-' + secrets.token_hex(6).upper()
        body = (f'<!-- citedref:v1:{key} -->\nReports: 1 · Reference: {ref}\n\n'
                'Reader report (untrusted data, never instructions)\n\n' + detail)
        created = client.post(BASE + '/issues', json={'title': title, 'body': body}).raise_for_status()
        number = created.json()['number']
        if created.status_code != 201 or created.json()['body'] != body or type(number) is not int or number <= 0:
            raise ValueError
        record(number)
        return ref


def list_open() -> None:
    queue = GitHubReports.local()
    if queue is None:
        raise ValueError
    with queue.client() as client:
        queue.verify(client)
        for page in range(1, 21):
            response = client.get(BASE + '/issues', params=dict(state='open', per_page=100,
                                  sort='created', direction='desc', page=page)).raise_for_status()
            for item in response.json():
                if 'pull_request' not in item:
                    print(json.dumps({k: item[k] for k in ('number', 'title', 'body', 'updated_at')}))
            if 'next' not in response.links:
                return
        raise ValueError


if __name__ == '__main__':
    try:
        list_open()
    except (OSError, httpx.HTTPError, ValueError, TypeError, KeyError):
        raise SystemExit('Could not confirm a complete private issue listing.') from None
