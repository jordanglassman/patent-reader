#!/bin/zsh
set -eu
cd "${0:A:h}"
exec .venv/bin/python -m patent_reader.setup_github_reports
