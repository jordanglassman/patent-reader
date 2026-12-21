"""Local browser check. All source and credential data is synthetic."""
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import uvicorn

from odp_admin import Operator
from odp_controls import Controls
from odp_fallback import FallbackReader
from odp_preview import Cache, ORIGIN, PORT, local_app


def blocked(identifier: str, kind: str):
    raise httpx.ReadTimeout('Synthetic outage')


def main() -> None:
    with TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind(('127.0.0.1', PORT))
        listener.listen()
        root = Path(folder)
        controls = Controls(root/'limits.sqlite3', 'synthetic-key-only',
                            transport=httpx.MockTransport(lambda req: httpx.Response(404)))
        operator = Operator(controls)
        reader = FallbackReader(Cache(root/'cache'), controls)
        reader.fetch = blocked
        app = local_app(reader, dist=root/'absent', operator=operator)
        server = uvicorn.Server(uvicorn.Config(app, lifespan='off', proxy_headers=False,
                                                access_log=False, log_level='warning'))
        thread = Thread(target=server.run, kwargs={'sockets':[listener]})
        thread.start()
        try:
            subprocess.run(['node','web/tests/odp-admin.mjs'], input=operator.link(ORIGIN),
                           text=True, check=True, timeout=75)
        finally:
            server.should_exit = True
            thread.join()


if __name__=='__main__':
    main()
