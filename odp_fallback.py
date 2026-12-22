"""Paired personal loopback launcher, outside the hosted release."""
import getpass
import os
from pathlib import Path
import resource
import socket
import sys
import warnings

import uvicorn

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from odp_admin import Operator, PATH
from patent_reader.odp_controls import Controls
from odp_preview import PORT, local_app
from patent_reader.cache import Cache
from patent_reader.odp_reader import FallbackReader, cooldown, usable_text

HOME = ROOT/'runs/odp-fallback'
WEB = HOME/'web'


def main() -> None:
    if sys.argv[1:] not in ([], ['--with-odp']) or not sys.stdin.isatty() or not sys.stdout.isatty() or any(
            k in os.environ for k in ('PATENT_READER_ACCESS_DB','PATENT_READER_ORIGIN','PATENT_READER_OFFLINE')):
        raise SystemExit('Run Fallback.command in Terminal. Use --with-odp only for an authorized personal session.')
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    warnings.simplefilter('error', getpass.GetPassWarning)
    os.umask(0o077)
    if not (WEB/'index.html').is_file():
        raise SystemExit('Build the fallback frontend first. See LOCAL_API.md.')
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077:
        raise SystemExit('The fallback folder must be private to the current user.')
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', PORT))
        listener.listen()
        print('Personal localhost only. Fallback starts disabled.')
        if '--with-odp' in sys.argv:
            print('When enabled, Google failures send publication numbers to the personal ODP account.')
            controls = Controls(HOME/'limits.sqlite3', getpass.getpass('Personal ODP key (hidden): '))
        else:
            controls = Controls(HOME/'limits.sqlite3')
        operator = Operator(controls, PORT)
        app = local_app(FallbackReader(Cache(HOME/'cache'), controls), dist=WEB, operator=operator)
        print('Private links expire in 10 minutes. Do not share. Control-C stops both sessions.')
        print('Reader:', operator.reader.issue('/pair'))
        print('Administrator:', operator.admin.issue(PATH), flush=True)
        config = uvicorn.Config(app, access_log=False, proxy_headers=False, lifespan='on', log_level='warning')
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Reader stopped: '+type(exc).__name__) from None
