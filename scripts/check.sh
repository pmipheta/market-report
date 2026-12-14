#!/usr/bin/env bash
# Print the report without sending it.
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m app --dry-run "$@"
