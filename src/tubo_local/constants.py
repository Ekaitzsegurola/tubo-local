from __future__ import annotations

APP_ID = "com.sockand.TuboLocal"
APP_NAME = "Tubo Local"
VERSION = "1.0.0"

ENGINE_CHANNEL = "nightly"
ENGINE_REPOSITORY = "yt-dlp/yt-dlp-nightly-builds"
ENGINE_API_URL = (
    "https://api.github.com/repos/yt-dlp/yt-dlp-nightly-builds/releases/latest"
)
ENGINE_ASSET_NAME = "yt-dlp"
UPDATE_INTERVAL_SECONDS = 24 * 60 * 60

MAX_THUMBNAIL_BYTES = 5 * 1024 * 1024
MAX_THUMBNAIL_CACHE_BYTES = 50 * 1024 * 1024
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 3

DEFAULT_WINDOW_WIDTH = 980
DEFAULT_WINDOW_HEIGHT = 720
MIN_WINDOW_WIDTH = 760
MIN_WINDOW_HEIGHT = 560
