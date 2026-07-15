from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


def _xdg_path(variable: str, fallback: Path) -> Path:
    value = os.environ.get(variable)
    return Path(value).expanduser() if value else fallback


def _download_directory(home: Path) -> Path:
    config_home = _xdg_path("XDG_CONFIG_HOME", home / ".config")
    user_dirs = config_home / "user-dirs.dirs"
    try:
        content = user_dirs.read_text(encoding="utf-8")
    except OSError:
        content = ""

    match = re.search(r'^XDG_DOWNLOAD_DIR="([^"]+)"', content, re.MULTILINE)
    if match:
        raw = match.group(1).replace("$HOME", str(home), 1)
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return candidate

    spanish = home / "Descargas"
    return spanish if spanish.exists() else home / "Downloads"


@dataclass(frozen=True)
class AppPaths:
    home: Path
    data_dir: Path
    config_dir: Path
    state_dir: Path
    cache_dir: Path
    default_output_dir: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        home = Path.home()
        data_home = _xdg_path("XDG_DATA_HOME", home / ".local" / "share")
        config_home = _xdg_path("XDG_CONFIG_HOME", home / ".config")
        state_home = _xdg_path("XDG_STATE_HOME", home / ".local" / "state")
        cache_home = _xdg_path("XDG_CACHE_HOME", home / ".cache")
        return cls(
            home=home,
            data_dir=data_home / "tubo-local",
            config_dir=config_home / "tubo-local",
            state_dir=state_home / "tubo-local",
            cache_dir=cache_home / "tubo-local",
            default_output_dir=_download_directory(home) / "Tubo Local",
        )

    @property
    def database(self) -> Path:
        return self.data_dir / "history.sqlite3"

    @property
    def settings(self) -> Path:
        return self.config_dir / "settings.json"

    @property
    def log_file(self) -> Path:
        return self.state_dir / "tubo-local.log"

    @property
    def engine_dir(self) -> Path:
        return self.data_dir / "bin"

    @property
    def engine_binary(self) -> Path:
        override = os.environ.get("TUBO_LOCAL_ENGINE")
        return Path(override).expanduser() if override else self.engine_dir / "yt-dlp"

    @property
    def thumbnail_dir(self) -> Path:
        return self.cache_dir / "thumbnails"

    def ensure_runtime_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.config_dir,
            self.state_dir,
            self.cache_dir,
            self.engine_dir,
            self.thumbnail_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
