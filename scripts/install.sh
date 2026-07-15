#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="com.sockand.TuboLocal"
LIB_DIR="$HOME/.local/lib/tubo-local"
BIN_DIR="$HOME/.local/bin"
APPLICATION_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
EXECUTABLE="$BIN_DIR/tubo-local"
DESKTOP_FILE="$APPLICATION_DIR/$APP_ID.desktop"
ICON_FILE="$ICON_DIR/$APP_ID.svg"
NO_START=false

if [[ "${1:-}" == "--no-start" ]]; then
  NO_START=true
elif [[ -n "${1:-}" ]]; then
  printf 'Opcion desconocida: %s\n' "$1" >&2
  exit 2
fi

for command in ffmpeg ffprobe gpg desktop-file-validate; do
  if ! command -v "$command" >/dev/null 2>&1; then
    printf 'Falta el comando requerido: %s\n' "$command" >&2
    exit 1
  fi
done

/usr/bin/python3 - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
PY

PYTHONPATH="$ROOT_DIR/src" /usr/bin/python3 - <<'PY'
from tubo_local.runtime import dependency_report
report = dependency_report()
if not report.ready:
    raise SystemExit(" ".join(report.problems))
print(f"Runtime JavaScript: {report.runtime.kind} {'.'.join(map(str, report.runtime.version))} ({report.runtime.path})")
print(f"Python del motor: {report.python}")
print(f"FFmpeg: {report.ffmpeg}")
PY

if [[ -x "$EXECUTABLE" ]]; then
  "$EXECUTABLE" --quit >/dev/null 2>&1 || true
fi

install -d "$LIB_DIR" "$BIN_DIR" "$APPLICATION_DIR" "$ICON_DIR"
rm -rf "$LIB_DIR/tubo_local"
cp -a "$ROOT_DIR/src/tubo_local" "$LIB_DIR/tubo_local"
find "$LIB_DIR/tubo_local" -type d -name __pycache__ -prune -exec rm -rf {} +
install -m 0644 "$ROOT_DIR/LICENSE" "$LIB_DIR/LICENSE"

sed "s|@LIBDIR@|$LIB_DIR|g" "$ROOT_DIR/packaging/tubo-local.in" > "$EXECUTABLE"
chmod 0755 "$EXECUTABLE"
sed "s|@EXEC@|$EXECUTABLE|g" \
  "$ROOT_DIR/packaging/$APP_ID.desktop.in" > "$DESKTOP_FILE"
chmod 0644 "$DESKTOP_FILE"
install -m 0644 "$ROOT_DIR/src/tubo_local/resources/$APP_ID.svg" "$ICON_FILE"
desktop-file-validate "$DESKTOP_FILE"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPLICATION_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

printf '%s\n' 'Instalando el motor oficial de yt-dlp...'
TUBO_LOCAL_LIBDIR="$LIB_DIR" "$ROOT_DIR/scripts/fetch-engine.sh"

if [[ "$NO_START" == false ]]; then
  setsid -f "$EXECUTABLE" </dev/null >/dev/null 2>&1
fi

printf 'Tubo Local 1.0.0 instalado para %s.\n' "$USER"
printf 'Ejecutable: %s\n' "$EXECUTABLE"
