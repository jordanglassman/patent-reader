"""Write a dedicated token only to the current release's owner-only FIFO."""
from getpass import getpass, GetPassWarning
import os
from pathlib import Path
import stat
import sys
import warnings

import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patent_reader.github_reports import GitHubReports, REPO_ID, BASE


def main():
    warnings.simplefilter('error', GetPassWarning)
    if not sys.stdin.isatty():
        raise ValueError
    import re
    token = getpass('Production GitHub token (hidden): ').strip()
    if not re.fullmatch(r'github_pat_[a-zA-Z0-9_]{20,300}', token):
        raise ValueError
    local = GitHubReports.local()
    if local and local.token == token:
        raise ValueError
    queue = GitHubReports(token, REPO_ID, hosted=True)
    with queue.client() as client:
        queue.verify(client)
        client.get(BASE+'/issues', params={'per_page':1}).raise_for_status()
    with os.fdopen(os.open(Path(sys.argv[1]), os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'wb') as out:
        info = os.fstat(out.fileno())
        if info.st_uid != os.getuid() or info.st_mode != stat.S_IFIFO | 0o600:
            raise ValueError
        out.write(token.encode('ascii'))
    print('Token passed to the release process. You can close this window.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, EOFError, GetPassWarning, OSError, httpx.HTTPError):
        sys.exit('Could not verify the dedicated token or delivery pipe. No token was saved.')
