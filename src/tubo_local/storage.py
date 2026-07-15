from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from .models import (
    ACTIVE_STATUSES,
    DownloadItem,
    DownloadJob,
    FormatPreset,
    JobStatus,
    SourceKind,
    utc_now,
)
from .paths import AppPaths


SCHEMA_VERSION = 1


class SettingsStore:
    def __init__(self, path: Path, defaults: dict[str, Any]) -> None:
        self.path = path
        self.defaults = dict(defaults)
        self._lock = threading.RLock()
        self._values = self._load()

    @classmethod
    def for_paths(cls, paths: AppPaths) -> "SettingsStore":
        return cls(
            paths.settings,
            {
                "output_dir": str(paths.default_output_dir),
                "last_video_preset": FormatPreset.VIDEO_MP4_1080.value,
                "last_audio_preset": FormatPreset.AUDIO_M4A.value,
                "check_updates": True,
                "last_update_check": 0,
                "update_etag": "",
                "dismissed_engine_version": "",
            },
        )

    def _load(self) -> dict[str, Any]:
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        values = dict(self.defaults)
        if isinstance(loaded, dict):
            values.update(loaded)
        return values

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._values.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._values)

    def update(self, **values: Any) -> None:
        with self._lock:
            self._values.update(values)
            self._save_locked()

    def reset(self) -> None:
        with self._lock:
            self._values = dict(self.defaults)
            self._save_locked()

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(self._values, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)


class HistoryRepository:
    _ITEM_COLUMNS = {
        "status",
        "progress",
        "downloaded_bytes",
        "total_bytes",
        "speed",
        "eta",
        "final_path",
        "error_message",
    }
    _JOB_COLUMNS = {
        "status",
        "progress",
        "error_message",
        "completed_count",
        "final_path",
        "output_dir",
        "preset",
        "thumbnail_url",
        "title",
    }

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migration_lock = threading.Lock()
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _migrate(self) -> None:
        with self._migration_lock, self._connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    "El historial fue creado por una versión más reciente de Tubo Local."
                )
            if version == 0:
                connection.executescript(
                    """
                    PRAGMA journal_mode = WAL;
                    CREATE TABLE jobs (
                        id TEXT PRIMARY KEY,
                        source_url TEXT NOT NULL,
                        source_kind TEXT NOT NULL,
                        title TEXT NOT NULL,
                        thumbnail_url TEXT NOT NULL DEFAULT '',
                        preset TEXT NOT NULL,
                        output_dir TEXT NOT NULL,
                        status TEXT NOT NULL,
                        progress REAL NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        error_message TEXT NOT NULL DEFAULT '',
                        item_count INTEGER NOT NULL DEFAULT 0,
                        completed_count INTEGER NOT NULL DEFAULT 0,
                        final_path TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE items (
                        id TEXT PRIMARY KEY,
                        job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                        position INTEGER NOT NULL,
                        media_id TEXT NOT NULL,
                        title TEXT NOT NULL,
                        source_url TEXT NOT NULL,
                        thumbnail_url TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL,
                        progress REAL NOT NULL DEFAULT 0,
                        downloaded_bytes INTEGER NOT NULL DEFAULT 0,
                        total_bytes INTEGER,
                        speed REAL,
                        eta INTEGER,
                        final_path TEXT NOT NULL DEFAULT '',
                        error_message TEXT NOT NULL DEFAULT '',
                        UNIQUE(job_id, position)
                    );
                    CREATE INDEX jobs_created_idx ON jobs(created_at DESC);
                    CREATE INDEX jobs_status_idx ON jobs(status);
                    CREATE INDEX items_job_idx ON items(job_id, position);
                    CREATE INDEX items_status_idx ON items(status);
                    PRAGMA user_version = 1;
                    """
                )

    def create_job(self, job: DownloadJob, items: Iterable[DownloadItem]) -> None:
        item_list = list(items)
        job.item_count = len(item_list)
        job.items = item_list
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO jobs (
                    id, source_url, source_kind, title, thumbnail_url, preset,
                    output_dir, status, progress, created_at, updated_at,
                    error_message, item_count, completed_count, final_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.source_url,
                    job.source_kind.value,
                    job.title,
                    job.thumbnail_url,
                    job.preset.value,
                    job.output_dir,
                    job.status.value,
                    job.progress,
                    job.created_at,
                    job.updated_at,
                    job.error_message,
                    job.item_count,
                    job.completed_count,
                    job.final_path,
                ),
            )
            connection.executemany(
                """
                INSERT INTO items (
                    id, job_id, position, media_id, title, source_url,
                    thumbnail_url, status, progress, downloaded_bytes,
                    total_bytes, speed, eta, final_path, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        item.id,
                        item.job_id,
                        item.position,
                        item.media_id,
                        item.title,
                        item.source_url,
                        item.thumbnail_url,
                        item.status.value,
                        item.progress,
                        item.downloaded_bytes,
                        item.total_bytes,
                        item.speed,
                        item.eta,
                        item.final_path,
                        item.error_message,
                    )
                    for item in item_list
                ],
            )

    def get_job(self, job_id: str) -> DownloadJob | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            item_rows = connection.execute(
                "SELECT * FROM items WHERE job_id = ? ORDER BY position", (job_id,)
            ).fetchall()
        return self._job_from_row(row, [self._item_from_row(item) for item in item_rows])

    def get_item(self, item_id: str) -> DownloadItem | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._item_from_row(row) if row else None

    def list_jobs(self, limit: int = 250) -> list[DownloadJob]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            if not rows:
                return []
            job_ids = [row["id"] for row in rows]
            placeholders = ",".join("?" for _ in job_ids)
            item_rows = connection.execute(
                f"SELECT * FROM items WHERE job_id IN ({placeholders}) ORDER BY position",
                job_ids,
            ).fetchall()
        items_by_job: dict[str, list[DownloadItem]] = {job_id: [] for job_id in job_ids}
        for item_row in item_rows:
            items_by_job[item_row["job_id"]].append(self._item_from_row(item_row))
        return [self._job_from_row(row, items_by_job[row["id"]]) for row in rows]

    def queued_item_ids(self, job_id: str | None = None) -> list[str]:
        query = "SELECT id FROM items WHERE status = ?"
        params: list[Any] = [JobStatus.QUEUED.value]
        if job_id:
            query += " AND job_id = ?"
            params.append(job_id)
        query += " ORDER BY rowid"
        with self._connect() as connection:
            return [row[0] for row in connection.execute(query, params).fetchall()]

    def update_item(self, item_id: str, **fields: Any) -> None:
        clean = self._clean_fields(fields, self._ITEM_COLUMNS)
        if not clean:
            return
        assignments = ", ".join(f"{name} = ?" for name in clean)
        values = [self._db_value(value) for value in clean.values()]
        with self._connect() as connection:
            connection.execute(
                f"UPDATE items SET {assignments} WHERE id = ?", [*values, item_id]
            )

    def update_job(self, job_id: str, **fields: Any) -> None:
        clean = self._clean_fields(fields, self._JOB_COLUMNS)
        clean["updated_at"] = utc_now()
        assignments = ", ".join(f"{name} = ?" for name in clean)
        values = [self._db_value(value) for value in clean.values()]
        with self._connect() as connection:
            connection.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ?", [*values, job_id]
            )

    def aggregate_job(self, job_id: str) -> DownloadJob | None:
        job = self.get_job(job_id)
        if job is None or not job.items:
            return job

        statuses = [item.status for item in job.items]
        completed = sum(status == JobStatus.COMPLETED for status in statuses)
        progress = sum(item.progress for item in job.items) / len(job.items)
        error = next((item.error_message for item in job.items if item.error_message), "")

        if all(status == JobStatus.COMPLETED for status in statuses):
            status = JobStatus.COMPLETED
            progress = 1.0
        elif JobStatus.DOWNLOADING in statuses:
            status = JobStatus.DOWNLOADING
        elif JobStatus.POSTPROCESSING in statuses:
            status = JobStatus.POSTPROCESSING
        elif JobStatus.PAUSED in statuses:
            status = JobStatus.PAUSED
        elif JobStatus.QUEUED in statuses:
            status = JobStatus.QUEUED
        elif JobStatus.INTERRUPTED in statuses:
            status = JobStatus.INTERRUPTED
        elif JobStatus.FAILED in statuses:
            status = JobStatus.FAILED
        elif JobStatus.CANCELLED in statuses:
            status = JobStatus.CANCELLED
        else:
            status = job.status

        final_paths = [item.final_path for item in job.items if item.final_path]
        final_path = final_paths[0] if len(final_paths) == 1 else job.output_dir
        self.update_job(
            job_id,
            status=status,
            progress=max(0.0, min(1.0, progress)),
            completed_count=completed,
            error_message=error,
            final_path=final_path,
        )
        return self.get_job(job_id)

    def mark_active_interrupted(self) -> int:
        active_values = tuple(status.value for status in ACTIVE_STATUSES)
        placeholders = ",".join("?" for _ in active_values)
        with self._connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE items SET status = ?
                WHERE status IN ({placeholders})
                """,
                (JobStatus.INTERRUPTED.value, *active_values),
            )
            connection.execute(
                f"""
                UPDATE jobs SET status = ?, updated_at = ?
                WHERE status IN ({placeholders})
                """,
                (JobStatus.INTERRUPTED.value, utc_now(), *active_values),
            )
            return cursor.rowcount

    def reset_items_for_retry(self, job_id: str) -> list[str]:
        retryable = (
            JobStatus.FAILED.value,
            JobStatus.CANCELLED.value,
            JobStatus.INTERRUPTED.value,
        )
        placeholders = ",".join("?" for _ in retryable)
        with self._connect() as connection:
            connection.execute(
                f"""
                UPDATE items SET status = ?, error_message = '', speed = NULL, eta = NULL
                WHERE job_id = ? AND status IN ({placeholders})
                """,
                (JobStatus.QUEUED.value, job_id, *retryable),
            )
        self.aggregate_job(job_id)
        return self.queued_item_ids(job_id)

    def delete_job(self, job_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    def clear_finished(self) -> int:
        statuses = (
            JobStatus.COMPLETED.value,
            JobStatus.FAILED.value,
            JobStatus.CANCELLED.value,
            JobStatus.INTERRUPTED.value,
        )
        placeholders = ",".join("?" for _ in statuses)
        with self._connect() as connection:
            cursor = connection.execute(
                f"DELETE FROM jobs WHERE status IN ({placeholders})", statuses
            )
            return cursor.rowcount

    @staticmethod
    def _clean_fields(fields: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Campos no permitidos: {', '.join(sorted(unknown))}")
        return dict(fields)

    @staticmethod
    def _db_value(value: Any) -> Any:
        return value.value if isinstance(value, (JobStatus, FormatPreset)) else value

    @staticmethod
    def _item_from_row(row: sqlite3.Row) -> DownloadItem:
        return DownloadItem(
            id=row["id"],
            job_id=row["job_id"],
            position=row["position"],
            media_id=row["media_id"],
            title=row["title"],
            source_url=row["source_url"],
            thumbnail_url=row["thumbnail_url"],
            status=JobStatus(row["status"]),
            progress=row["progress"],
            downloaded_bytes=row["downloaded_bytes"],
            total_bytes=row["total_bytes"],
            speed=row["speed"],
            eta=row["eta"],
            final_path=row["final_path"],
            error_message=row["error_message"],
        )

    @staticmethod
    def _job_from_row(row: sqlite3.Row, items: list[DownloadItem]) -> DownloadJob:
        return DownloadJob(
            id=row["id"],
            source_url=row["source_url"],
            source_kind=SourceKind(row["source_kind"]),
            title=row["title"],
            thumbnail_url=row["thumbnail_url"],
            preset=FormatPreset(row["preset"]),
            output_dir=row["output_dir"],
            status=JobStatus(row["status"]),
            progress=row["progress"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            error_message=row["error_message"],
            item_count=row["item_count"],
            completed_count=row["completed_count"],
            final_path=row["final_path"],
            items=items,
        )
