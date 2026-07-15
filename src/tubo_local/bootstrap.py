from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .paths import AppPaths
from .runtime import dependency_report
from .updater import EngineUpdater, UpdateError, is_newer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Instala el motor oficial de Tubo Local")
    parser.add_argument("--engine-path", type=Path, help="Ruta de destino para yt-dlp")
    parser.add_argument("--force", action="store_true", help="Reinstala aunque no sea más nuevo")
    arguments = parser.parse_args(argv)

    paths = AppPaths.discover()
    paths.ensure_runtime_dirs()
    engine_path = arguments.engine_path.expanduser() if arguments.engine_path else paths.engine_binary
    updater = EngineUpdater(engine_path, python_path=dependency_report().python)
    try:
        current = updater.current_version()
        check = updater.check()
        if check.info is None:
            print("No se pudo determinar una versión nueva.")
            return 0
        if current and not arguments.force and not is_newer(check.info.version, current):
            print(f"El motor {current} ya está actualizado.")
            return 0
        print(f"Fuente: {check.info.asset_url}")
        installed = updater.install(check.info, print)
        print(f"yt-dlp {installed} verificado e instalado en {engine_path}")
        return 0
    except UpdateError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
