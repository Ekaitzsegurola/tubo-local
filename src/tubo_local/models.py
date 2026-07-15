from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SourceKind(str, Enum):
    VIDEO = "video"
    PLAYLIST = "playlist"


class DownloadMode(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class FormatPreset(str, Enum):
    VIDEO_MP4_1080 = "video_mp4_1080"
    VIDEO_MP4_720 = "video_mp4_720"
    VIDEO_MP4_480 = "video_mp4_480"
    VIDEO_MAXIMUM = "video_maximum"
    AUDIO_M4A = "audio_m4a"
    AUDIO_MP3 = "audio_mp3"


class JobStatus(str, Enum):
    ANALYZING = "analyzing"
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    POSTPROCESSING = "postprocessing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


ACTIVE_STATUSES = {
    JobStatus.ANALYZING,
    JobStatus.DOWNLOADING,
    JobStatus.PAUSED,
    JobStatus.POSTPROCESSING,
}


@dataclass(frozen=True)
class MediaInfo:
    media_id: str
    title: str
    url: str
    uploader: str = ""
    duration: int | None = None
    thumbnail_url: str = ""
    is_live: bool = False


@dataclass(frozen=True)
class PlaylistEntry:
    position: int
    media_id: str
    title: str
    url: str
    duration: int | None = None
    thumbnail_url: str = ""


@dataclass(frozen=True)
class PlaylistInfo:
    playlist_id: str
    title: str
    url: str
    uploader: str = ""
    thumbnail_url: str = ""
    entries: tuple[PlaylistEntry, ...] = ()


@dataclass
class DownloadItem:
    id: str
    job_id: str
    position: int
    media_id: str
    title: str
    source_url: str
    thumbnail_url: str = ""
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    final_path: str = ""
    error_message: str = ""

    @classmethod
    def create(
        cls,
        job_id: str,
        position: int,
        media_id: str,
        title: str,
        source_url: str,
        thumbnail_url: str = "",
    ) -> "DownloadItem":
        return cls(
            id=str(uuid4()),
            job_id=job_id,
            position=position,
            media_id=media_id,
            title=title,
            source_url=source_url,
            thumbnail_url=thumbnail_url,
        )


@dataclass
class DownloadJob:
    id: str
    source_url: str
    source_kind: SourceKind
    title: str
    thumbnail_url: str
    preset: FormatPreset
    output_dir: str
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    error_message: str = ""
    item_count: int = 0
    completed_count: int = 0
    final_path: str = ""
    items: list[DownloadItem] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        source_url: str,
        source_kind: SourceKind,
        title: str,
        thumbnail_url: str,
        preset: FormatPreset,
        output_dir: Path,
    ) -> "DownloadJob":
        return cls(
            id=str(uuid4()),
            source_url=source_url,
            source_kind=source_kind,
            title=title,
            thumbnail_url=thumbnail_url,
            preset=preset,
            output_dir=str(output_dir),
        )


@dataclass(frozen=True)
class ProgressSnapshot:
    status: JobStatus
    progress: float
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    filename: str = ""


@dataclass(frozen=True)
class DownloadResult:
    status: JobStatus
    final_path: str = ""
    error_message: str = ""
    technical_log: str = ""


@dataclass(frozen=True)
class ManagerEvent:
    kind: str
    job_id: str
    item_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
