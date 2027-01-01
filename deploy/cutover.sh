#!/bin/bash
# Runs as a transient unit so an interrupted SSH connection cannot strand maintenance.
set -Eeuo pipefail
umask 077
exec 9>/run/citedref-release.lock
flock -n 9
D=$PWD
R=/opt/patent-reader
drop=/etc/systemd/system/patent-reader.service.d/95-filings.conf
github=/etc/systemd/system/patent-reader-github.service
switch=/etc/systemd/system/patent-reader.service.d/87-github.conf
activate=${4:-0}
policy() {
  python3 -IB - <<'PY'
import sqlite3
db=sqlite3.connect('file:/var/lib/patent-reader/private/pilot.sqlite3?mode=ro',uri=True)
print('policy', *db.execute('select paused,level,delay,revision from policy join entrance using(id)').fetchone(), sep='-')
PY
}
check() {
  echo "$1  $2/deploy/release.json" |sha256sum -c -
  (cd "$2"; sudo -u patent-reader .venv/bin/python -IB deploy/verify_release.py)
}
public() {
  curl -sS --max-time 8 --resolve citedref.com:443:127.0.0.1 -o /dev/null -w '%{http_code}' https://citedref.com/v1/library
}
healthy() {
  for i in {1..60}; do
    if [ "$(curl -s --max-time 2 -o /dev/null -w '%{http_code}' -H 'Host: citedref.com' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8000/v1/library)" = 401 ]; then return 0; fi
    sleep .3
  done
  return 1
}
smoke() {
  (cd "$1"; sudo -u patent-reader env PATENT_READER_FILING_INDEX="$D/filings.db" .venv/bin/python -IB "$D/lookup_smoke.py")
}
recover() {
  trap - ERR
  echo 'Verification failed. Restoring previous runtime.'
  if [ -d previous ]; then
    systemctl stop patent-reader
    if [ -d "$R" ]; then mv "$R" failed; fi
    mv previous "$R"
    if [ -f safe/prior.conf ]; then cp -p safe/prior.conf "$drop"; elif [ -f "$drop" ]; then mv "$drop" safe/rejected.conf; fi
    if [ "$activate" = 1 ]; then
      systemctl stop patent-reader-github.service || true
      if [ -f "$switch" ]; then mv "$switch" safe/rejected-github.conf; fi
      if [ -f "$github" ]; then mv "$github" safe/rejected-github.service; fi
    fi
    systemctl daemon-reload
  fi
  systemctl start patent-reader
  healthy
  systemctl reload caddy
  test "$(public)" = 401
  test "$(policy)" = "$baseline"
  echo 'Rollback verified'
  exit 1
}
baseline=$3
test "$(policy)" = "$baseline"
check "$1" "$R"
check "$2" app
cmp "$R/deploy/requirements.lock" app/deploy/requirements.lock
test ! -e previous
if [ -e "$drop" ]; then cp -p "$drop" safe/prior.conf; fi
smoke "$D/app"
caddy validate --config maintenance --adapter caddyfile
if [ "$activate" = 1 ]; then
  test ! -e "$switch"
  test ! -e "$github"
  test -s /etc/credstore.encrypted/patent-reader-github.cred
  systemd-analyze verify "$D/patent-reader-github.service"
fi
trap recover ERR
caddy reload --config maintenance --adapter caddyfile
test "$(public)" = 503
for i in {1..45}; do
  if ! ss -Htn state established '( sport = :8000 )' | grep -q .; then break; fi
  sleep 1
done
test -z "$(ss -Htn state established '( sport = :8000 )')"
systemctl stop patent-reader
test "$(policy)" = "$baseline"
tar -cf safe/data.tar -C /var/lib patent-reader
sha256sum safe/data.tar >safe/data.sha256
sha256sum -c safe/data.sha256
mv "$R" previous
mv app "$R"
printf '[Service]\nEnvironment=PATENT_READER_FILING_INDEX=%s/filings.db\n' "$D" >safe/new.conf
install -m 644 safe/new.conf "$drop"
if [ "$activate" = 1 ]; then
  install -m 644 patent-reader-github.service "$github"
  install -m 644 87-github.conf "$switch"
fi
systemctl daemon-reload
systemctl start patent-reader
healthy
check "$2" "$R"
pid=$(systemctl show patent-reader -p MainPID --value)
grep -Fzxq "PATENT_READER_FILING_INDEX=$D/filings.db" "/proc/$pid/environ"
smoke "$R"
if [ "$activate" = 1 ]; then
  systemctl is-active --quiet patent-reader-github
  grep -Fzxq 'PATENT_READER_GITHUB_REPORTS=1' "/proc/$pid/environ"
  grep -Fzxq 'PATENT_READER_REPORT_MAIL=0' "/proc/$pid/environ"
  (cd "$R"; sudo -u patent-reader env REPORT_CHECK_ID="${D##*/}" .venv/bin/python -IB "$D/report_smoke.py" live)
fi
test "$(policy)" = "$baseline"
systemctl reload caddy
test "$(public)" = 401
test "$(curl -sS --max-time 8 -o /dev/null -w '%{http_code}' https://citedref.com/v1/filings -H 'Origin: https://citedref.com' -H 'Content-Type: application/json' -d '{"serial":"18/680,514"}')" = 401
test "$(policy)" = "$baseline"
test "$(systemctl show patent-reader -p NRestarts --value)" = 0
trap - ERR
echo "Verified $2 $baseline" >safe/verified
cat safe/verified
