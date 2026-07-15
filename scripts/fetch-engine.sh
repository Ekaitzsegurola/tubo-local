#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${TUBO_LOCAL_LIBDIR:-$ROOT_DIR/src}"
exec /usr/bin/python3 -m tubo_local.bootstrap "$@"
