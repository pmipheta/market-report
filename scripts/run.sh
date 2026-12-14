#!/usr/bin/env bash
# Run the report (used by cron).
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m app "$@"
