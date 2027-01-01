"""Interactive local setup. Never pass the token in arguments, environment or chat."""
from getpass import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile

import httpx

from .github_reports import BASE, CONFIG, GitHubReports, REPOSITORY


def setup() -> None:
    if not sys.stdin.isatty():
        raise ValueError
    folder = Path.home() / '.config' / 'citedref'
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if info.st_uid != os.getuid() or info.st_mode != stat.S_IFDIR | 0o700:
        raise ValueError
    print(f'Use a fine-grained token for {REPOSITORY} only, with Issues read and write.')
    token = getpass('GitHub token (hidden): ').strip()
    if not re.fullmatch(r'github_pat_[a-zA-Z0-9_]{20,300}', token):
        raise ValueError
    with GitHubReports(token, 0).client() as client:
        repository_id = client.get(BASE).raise_for_status().json()['id']
        GitHubReports(token, repository_id).verify(client)
        client.get(BASE + '/issues', params={'per_page': 1}).raise_for_status()
    with NamedTemporaryFile(mode='w', dir=folder) as output:
        json.dump(dict(token=token, repository_id=repository_id), output)
        output.flush()
        os.fsync(output.fileno())
        os.link(output.name, folder / CONFIG)
    print('Private repository verified and local configuration saved. Restart the local reader to activate.')


if __name__ == '__main__':
    try:
        setup()
    except FileExistsError:
        sys.exit('Existing configuration preserved. No changes made.')
    except (OSError, httpx.HTTPError, KeyError, TypeError, ValueError, EOFError):
        sys.exit('Setup failed. Check repository access and local directory permissions.')
