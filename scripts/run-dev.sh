#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$ROOT_DIR/src"

/usr/bin/python3 - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
PY

if [[ ! -x "${XDG_DATA_HOME:-$HOME/.local/share}/tubo-local/bin/yt-dlp" ]]; then
  printf '%s\n' 'El motor no está instalado. Se descargará desde el repositorio oficial y se verificará.'
  /usr/bin/python3 -m tubo_local.bootstrap
fi

exec /usr/bin/python3 -m tubo_local "$@"
