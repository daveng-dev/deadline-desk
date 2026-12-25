#!/usr/bin/env bash
# Send the evaluation and the two-zone demo run to Sentry. Run ONCE: evaluation
# conversation ids are fixed, so a second run merges into the same conversations.
#   SENTRY_DSN=... bash run-with-dsn.sh
set -euo pipefail
: "${SENTRY_DSN:?Set SENTRY_DSN first}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"   # venv lives outside the project folder
trap 'rm -rf "$work"' EXIT
export PYTHONDONTWRITEBYTECODE=1
python3 -m venv "$work/venv"   # tested with Python 3.13; llama-cpp-python compiles from source
"$work/venv/bin/pip" install -q -r "$here/requirements.txt"
cd "$here"
mkdir -p evidence-sentry    # keeps the local evidence/ untouched
"$work/venv/bin/python" run_eval.py --send --out evidence-sentry
"$work/venv/bin/python" agent.py demo/announcement.txt --zone Australia/Sydney Europe/London
echo "Sent. Check the traces in your Sentry project."
