#!/bin/bash
# Run from a clean, reviewed release worktree. Keep all operational inputs outside Git.
set -euo pipefail
case "${1:-}" in stage|ship) mode=$1;; *) echo 'Use stage or ship' >&2; exit 2;; esac
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
commit=$(git rev-parse HEAD)
branch=$(git symbolic-ref --short HEAD)
clean() {
  test "$(git rev-parse HEAD)" = "$commit"
  test -z "$(git status --porcelain --untracked-files=all)"
}
clean
runs=${READER_RUNS:-$PWD/runs}
catalog=${READER_CATALOG:-$runs/filings.db}
test -f "$catalog"
mkdir -p runs
out=$(mktemp -d "$PWD/runs/release.XXXXXXXX")
echo "Release $commit in $out"
export PATENT_READER_OFFLINE=1
(cd web && npm run build)
.venv/bin/python -m pytest -q -rs test_github_reports.py test_bug_reports.py test_weekly_updates.py test_filing_catalog.py test_invitations.py test_application_numbers.py test_api.py test_package.py test_hosted_international.py
(cd web && PATENT_READER_FILING_INDEX="$catalog" node_modules/.bin/playwright test tooltips.spec.ts serial.spec.ts automatic-reports.spec.ts footer.spec.ts)
.venv/bin/python -c 'from deploy.package import build; from pathlib import Path; import sys; print(build(Path(sys.argv[1])))' "$out/release.tgz"
cp deploy/{Caddyfile,lookup_smoke.py,report_smoke.py,stage.sh} "$out/"
docker --context desktop-linux run --rm --pull never --network none --read-only --cap-drop ALL --cpus 2 --memory 4g --user 1000:1000 --tmpfs /tmp:size=1g \
  -v "$out:/input:ro" -v "$catalog:/filings.db:ro" \
  "${READER_IMAGE:-sha256:6a95c8e0b74e58856f145a559af76e636b7dda3127809caadea4bf5fc020e149}" bash /input/stage.sh
clean
echo 'Staging passed'
if [ "$mode" = stage ]; then exit 0; fi
source deploy/ship.sh
