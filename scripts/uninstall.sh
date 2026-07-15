#!/usr/bin/env bash
set -euo pipefail

APP_ID="com.sockand.TuboLocal"
EXECUTABLE="$HOME/.local/bin/tubo-local"
PURGE=false

if [[ "${1:-}" == "--purge" ]]; then
  PURGE=true
elif [[ -n "${1:-}" ]]; then
  printf 'Opcion desconocida: %s\n' "$1" >&2
  exit 2
fi

if [[ -x "$EXECUTABLE" ]]; then
  "$EXECUTABLE" --quit >/dev/null 2>&1 || true
fi

rm -f "$EXECUTABLE"
rm -rf "$HOME/.local/lib/tubo-local"
rm -f "$HOME/.local/share/applications/$APP_ID.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/$APP_ID.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

if [[ "$PURGE" == true ]]; then
  rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/tubo-local"
  rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/tubo-local"
  rm -rf "${XDG_STATE_HOME:-$HOME/.local/state}/tubo-local"
  rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/tubo-local"
  printf '%s\n' 'Tubo Local, su historial, configuracion y cache se han eliminado.'
else
  printf '%s\n' 'Aplicacion eliminada. El historial local se conserva; usa --purge para borrarlo.'
fi
printf '%s\n' 'Los videos descargados no se han modificado.'
