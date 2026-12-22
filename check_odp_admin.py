"""Local browser check. All source and credential data is synthetic."""
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import uvicorn

from odp_admin import Operator, PATH
from patent_reader.odp_controls import Controls
from odp_fallback import FallbackReader
from odp_preview import Cache, local_app


def blocked(identifier: str, kind: str):
    raise httpx.ReadTimeout('Synthetic outage')


def main() -> None:
    with TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        root = Path(folder)
        controls = Controls(root/'limits.sqlite3', 'synthetic-key-only',
                            transport=httpx.MockTransport(lambda req: httpx.Response(404)))
        operator = Operator(controls, listener.getsockname()[1])
        reader = FallbackReader(Cache(root/'cache'), controls)
        reader.fetch = blocked
        dist = Path(__file__).resolve().parent/'web/dist'
        if not (dist/'index.html').is_file():
            raise SystemExit('Build the local web frontend before running the browser check.')
        app = local_app(reader, dist=dist, operator=operator)
        server = uvicorn.Server(uvicorn.Config(app, lifespan='on', proxy_headers=False,
                                                access_log=False, log_level='warning'))
        thread = Thread(target=server.run, kwargs={'sockets':[listener]})
        thread.start()
        try:
            subprocess.run(['node','web/tests/odp-admin.mjs'], input=operator.admin.issue(PATH)+'\n'+operator.reader.issue('/pair'),
                           text=True, check=True, timeout=75)
        finally:
            server.should_exit = True
            thread.join()


if __name__=='__main__':
    main()
