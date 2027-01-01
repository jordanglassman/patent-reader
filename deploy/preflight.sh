#!/bin/bash
set -euo pipefail
cd /opt/patent-reader
systemctl is-active --quiet patent-reader
systemctl is-active --quiet caddy
test "$(systemctl show patent-reader -p NRestarts --value)" = 0
test ! -e /var/run/reboot-required
test "$(systemctl --failed --no-legend |wc -l)" = 0
echo "$1  deploy/release.json" |sha256sum -c -
echo "$2  /etc/caddy/Caddyfile" |sha256sum -c -
echo "$3  /etc/systemd/system/patent-reader.service" |sha256sum -c -
echo "$4  deploy/requirements.lock" |sha256sum -c -
sudo -u patent-reader .venv/bin/python -IB deploy/verify_release.py
python3 -IB - <<'PY'
import shutil,sqlite3
assert shutil.disk_usage('/opt').free > 22*1024**3
for name in ('cache/index.sqlite3','private/pilot.sqlite3'):
    db=sqlite3.connect('file:/var/lib/patent-reader/'+name+'?mode=ro',uri=True)
    assert db.execute('pragma quick_check').fetchall()==[('ok',)]
row=db.execute('select paused,level,delay,revision from policy join entrance using(id)').fetchone()
print('policy', *row, sep='-')
PY
test "$(curl --max-time 10 -sS -o /dev/null -w '%{http_code}' https://citedref.com/v1/library)" = 401
df -h /opt
