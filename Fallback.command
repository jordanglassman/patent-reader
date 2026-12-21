#!/bin/zsh -f
set -eu
umask 077
if [[ -n "${PATENT_READER_OFFLINE+x}${PATENT_READER_ACCESS_DB+x}${PATENT_READER_ORIGIN+x}" ]]; then
  print -u2 'Fallback is unavailable with offline or hosted settings.'
  exit 1
fi
cd "${0:A:h}"
exec /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin .venv/bin/python -IB odp_fallback.py "$@"
