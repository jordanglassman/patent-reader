#!/bin/bash
set -euo pipefail
export PATH=/opt/validated/bin:$PATH
cd /tmp
mkdir app
cd app
tar xzf /input/release.tgz
python -IB deploy/verify_release.py
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout /tmp/key -out /tmp/cert 2>/dev/null
sed -e '1a admin off\n auto_https off' -e '/^www.citedref.com {/,/^}/d' -e 's/^citedref.com {$/https:\/\/localhost:24762 {\n bind 127.0.0.1\n tls \/tmp\/cert \/tmp\/key/' /input/Caddyfile >/tmp/Caddyfile
caddy run --config /tmp/Caddyfile >/tmp/proxy.log 2>&1 &
PATENT_READER_FILING_INDEX=/filings.db python -B /input/lookup_smoke.py stage
PATENT_READER_FILING_INDEX=/filings.db python -IB /input/lookup_smoke.py
REPORT_CHECK_ID=synthetic python -IB /input/report_smoke.py stage
