from __future__ import annotations

import hashlib
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .constants import MAX_THUMBNAIL_BYTES, MAX_THUMBNAIL_CACHE_BYTES


_ALLOWED_IMAGE_DOMAINS = (
    "ytimg.com",
    "ggpht.com",
    "googleusercontent.com",
    "youtube.com",
)


class ThumbnailCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def fetch(self, url: str) -> Path | None:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme != "https" or not any(
            host == domain or host.endswith("." + domain)
            for domain in _ALLOWED_IMAGE_DOMAINS
        ):
            return None

        destination = self.directory / hashlib.sha256(url.encode("utf-8")).hexdigest()
        if destination.is_file() and destination.stat().st_size > 0:
            os.utime(destination, None)
            return destination

        request = urllib.request.Request(url, headers={"User-Agent": "TuboLocal/1.0"})
        temporary = destination.with_suffix(".tmp")
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                content_type = response.headers.get_content_type()
                announced = response.headers.get("Content-Length")
                if not content_type.startswith("image/"):
                    return None
                if announced and int(announced) > MAX_THUMBNAIL_BYTES:
                    return None
                size = 0
                with temporary.open("wb") as output:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_THUMBNAIL_BYTES:
                            raise ValueError("thumbnail too large")
                        output.write(chunk)
            os.replace(temporary, destination)
            self.prune()
            return destination
        except (OSError, ValueError, urllib.error.URLError):
            temporary.unlink(missing_ok=True)
            return None

    def prune(self) -> None:
        files = sorted(
            (path for path in self.directory.iterdir() if path.is_file()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        total = 0
        for path in files:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            total += size
            if total > MAX_THUMBNAIL_CACHE_BYTES:
                path.unlink(missing_ok=True)

    def clear(self) -> None:
        if self.directory.exists():
            shutil.rmtree(self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def size(self) -> int:
        total = 0
        for path in self.directory.glob("*"):
            try:
                total += path.stat().st_size
            except OSError:
                pass
        return total
