set -eu
umask 077
dir=$(mktemp -d runs/invite-test.XXXXXX)
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$dir/key" -out "$dir/cert" -days 1 -subj '/CN=127.0.0.1' 2>/dev/null
export PATENT_READER_OFFLINE=1 PATENT_READER_PILOT=0 PATENT_READER_CACHE="$dir/cache" PATENT_READER_ORIGIN=https://127.0.0.1:18166 PATENT_READER_ACCESS_DB="$dir/access.db"
.venv/bin/python -m patent_reader.replay runs/20261212T193126Z evidence/2026-12-12 "$dir/cache" US12500000B2 US20010000001A1
.venv/bin/python -m uvicorn patent_reader.api:create_hosted_app --factory --port 18166 --host 127.0.0.1 --ssl-keyfile "$dir/key" --ssl-certfile "$dir/cert" --no-access-log --log-config deploy/logging.json &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
# A cold scientific Python environment can take several seconds to start.
.venv/bin/python - "$pid" "$dir/cert" 18166 <<'READY'
import os, ssl, sys, time
from pathlib import Path
expected = ssl.PEM_cert_to_DER_cert(Path(sys.argv[2]).read_text())
for _ in range(300):
    os.kill(int(sys.argv[1]), 0)
    try:
        cert = ssl.get_server_certificate(('127.0.0.1', int(sys.argv[3])), timeout=1)
    except ConnectionRefusedError:
        time.sleep(0.1)
        continue
    if ssl.PEM_cert_to_DER_cert(cert) != expected:
        raise SystemExit('Another server owns the HTTPS test port')
    break
else:
    raise SystemExit('Local HTTPS test server did not start')
READY
kill -0 "$pid"
( .venv/bin/python -m patent_reader.invitations create; .venv/bin/python -m patent_reader.invitations create ) | node web/tests/invitations.mjs
