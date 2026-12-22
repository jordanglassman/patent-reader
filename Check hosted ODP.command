#!/bin/zsh -f
set -eu
umask 077
cd "${0:A:h}"
exec /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin .venv/bin/python -IB check_hosted_odp.py --personal
