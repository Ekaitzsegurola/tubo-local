from __future__ import annotations

import logging
import queue as queue_module
import threading
from pathlib import Path
from typing import Callable, Protocol

from .engine import EngineProcess
from .models import (
    DownloadItem,
    DownloadJob,
    DownloadResult,
    FormatPreset,
    JobStatus,
    ManagerEvent,
    MediaInfo,
    PlaylistInfo,
    ProgressSnapshot,
    SourceKind,
)
from .presets import safe_directory_name
from .storage import HistoryRepository
from .formatting import disk_free


LOGGER = logging.getLogger(__name__)


class DownloadEngine(Protocol):
    def download(
        self,
        item: DownloadItem,
        preset: FormatPreset,
        destination: Path,
        position: int | None,
        on_progress: Callable[[ProgressSnapshot], None],
        on_process: Callable[[EngineProcess], None],
    ) -> DownloadResult: ...


class DownloadManager:
    def __init__(self, engine: DownloadEngine, repository: HistoryRepository) -> None:
        self.engine = engine
        self.repository = repository
        self._tasks: queue_module.Queue[str | None] = queue_module.Queue()
        self._pending_ids: set[str] = set()
        self._listeners: list[Callable[[ManagerEvent], None]] = []
        self._lock = threading.RLock()
        self._current_process: EngineProcess | None = None
        self._current_item_id = ""
        self._current_job_id = ""
        self._shutting_down = False
        self.repository.mark_active_interrupted()
        self._worker = threading.Thread(target=self._run, name="download-manager", daemon=True)
        self._worker.start()

    def subscribe(self, listener: Callable[[ManagerEvent], None]) -> None:
        self._listeners.append(listener)

    def _emit(self, event: ManagerEvent) -> None:
        for listener in tuple(self._listeners):
            try:
                listener(event)
            except Exception:
                LOGGER.exception("Un listener de descargas ha fallado")

    def add_video(self, media: MediaInfo, preset: FormatPreset, output_dir: Path) -> DownloadJob:
        job = DownloadJob.create(
            media.url,
            SourceKind.VIDEO,
            media.title,
            media.thumbnail_url,
            preset,
            output_dir,
        )
        item = DownloadItem.create(
            job.id,
            1,
            media.media_id,
            media.title,
            media.url,
            media.thumbnail_url,
        )
        self.repository.create_job(job, [item])
        self._enqueue(item.id)
        self._emit(ManagerEvent("job_added", job.id, item.id))
        return self.repository.get_job(job.id) or job

    def add_playlist(
        self,
        playlist: PlaylistInfo,
        selected_positions: set[int],
        preset: FormatPreset,
        output_dir: Path,
    ) -> DownloadJob:
        selected = [entry for entry in playlist.entries if entry.position in selected_positions]
        if not selected:
            raise ValueError("Selecciona al menos un vídeo de la playlist.")
        job = DownloadJob.create(
            playlist.url,
            SourceKind.PLAYLIST,
            playlist.title,
            playlist.thumbnail_url,
            preset,
            output_dir,
        )
        items = [
            DownloadItem.create(
                job.id,
                entry.position,
                entry.media_id,
                entry.title,
                entry.url,
                entry.thumbnail_url,
            )
            for entry in selected
        ]
        self.repository.create_job(job, items)
        for item in items:
            self._enqueue(item.id)
        self._emit(ManagerEvent("job_added", job.id))
        return self.repository.get_job(job.id) or job

    def _enqueue(self, item_id: str) -> None:
        with self._lock:
            if item_id in self._pending_ids or item_id == self._current_item_id:
                return
            self._pending_ids.add(item_id)
            self._tasks.put(item_id)

    def retry_job(self, job_id: str) -> int:
        item_ids = self.repository.reset_items_for_retry(job_id)
        for item_id in item_ids:
            self._enqueue(item_id)
        if item_ids:
            self._emit(ManagerEvent("job_retried", job_id))
        return len(item_ids)

    def pause_current(self) -> bool:
        with self._lock:
            process = self._current_process
            item_id = self._current_item_id
            job_id = self._current_job_id
        if process and process.pause():
            self.repository.update_item(item_id, status=JobStatus.PAUSED, speed=None, eta=None)
            self.repository.aggregate_job(job_id)
            self._emit(ManagerEvent("paused", job_id, item_id))
            return True
        return False

    def resume_current(self) -> bool:
        with self._lock:
            process = self._current_process
            item_id = self._current_item_id
            job_id = self._current_job_id
        if process and process.resume():
            self.repository.update_item(item_id, status=JobStatus.DOWNLOADING)
            self.repository.aggregate_job(job_id)
            self._emit(ManagerEvent("resumed", job_id, item_id))
            return True
        return False

    def stop_current(self) -> bool:
        with self._lock:
            process = self._current_process
        return bool(process and process.stop())

    @property
    def active(self) -> bool:
        with self._lock:
            return bool(self._current_item_id)

    @property
    def current_job_id(self) -> str:
        with self._lock:
            return self._current_job_id

    def _run(self) -> None:
        while True:
            item_id = self._tasks.get()
            if item_id is None:
                self._tasks.task_done()
                return
            with self._lock:
                self._pending_ids.discard(item_id)
            if self._shutting_down:
                self._tasks.task_done()
                continue
            try:
                self._process_item(item_id)
            except Exception:
                LOGGER.exception("Fallo inesperado procesando %s", item_id)
                item = self.repository.get_item(item_id)
                if item:
                    self.repository.update_item(
                        item.id,
                        status=JobStatus.FAILED,
                        error_message="Error interno procesando la descarga.",
                    )
                    self.repository.aggregate_job(item.job_id)
                    self._emit(ManagerEvent("failed", item.job_id, item.id))
            finally:
                self._tasks.task_done()

    def _process_item(self, item_id: str) -> None:
        item = self.repository.get_item(item_id)
        if item is None or item.status != JobStatus.QUEUED:
            return
        job = self.repository.get_job(item.job_id)
        if job is None:
            return

        destination = Path(job.output_dir)
        position: int | None = None
        if job.source_kind == SourceKind.PLAYLIST:
            playlist_id = job.source_url.split("list=", 1)[-1][:128]
            destination = destination / safe_directory_name(job.title, playlist_id)
            position = item.position

        free = disk_free(destination)
        if free is not None and free < 100 * 1024 * 1024:
            self.repository.update_item(
                item.id,
                status=JobStatus.FAILED,
                error_message="Quedan menos de 100 MB libres en la unidad de destino.",
            )
            self.repository.aggregate_job(job.id)
            self._emit(ManagerEvent("failed", job.id, item.id))
            return

        self.repository.update_item(
            item.id,
            status=JobStatus.DOWNLOADING,
            error_message="",
        )
        self.repository.aggregate_job(job.id)
        with self._lock:
            self._current_item_id = item.id
            self._current_job_id = job.id
        self._emit(ManagerEvent("started", job.id, item.id))

        def process_ready(process: EngineProcess) -> None:
            with self._lock:
                self._current_process = process
                shutting_down = self._shutting_down
            if shutting_down:
                process.stop()

        def progress(snapshot: ProgressSnapshot) -> None:
            self.repository.update_item(
                item.id,
                status=snapshot.status,
                progress=snapshot.progress,
                downloaded_bytes=snapshot.downloaded_bytes,
                total_bytes=snapshot.total_bytes,
                speed=snapshot.speed,
                eta=snapshot.eta,
            )
            self.repository.aggregate_job(job.id)
            self._emit(
                ManagerEvent(
                    "progress",
                    job.id,
                    item.id,
                    {"progress": snapshot.progress, "status": snapshot.status.value},
                )
            )

        result = self.engine.download(
            item,
            job.preset,
            destination,
            position,
            progress,
            process_ready,
        )
        latest_item = self.repository.get_item(item.id)
        self.repository.update_item(
            item.id,
            status=result.status,
            progress=(
                1.0
                if result.status == JobStatus.COMPLETED
                else (latest_item.progress if latest_item else item.progress)
            ),
            speed=None,
            eta=None,
            final_path=result.final_path,
            error_message=result.error_message,
        )
        updated = self.repository.aggregate_job(job.id)
        with self._lock:
            self._current_process = None
            self._current_item_id = ""
            self._current_job_id = ""
        kind = "completed" if result.status == JobStatus.COMPLETED else "failed"
        if result.status == JobStatus.INTERRUPTED:
            kind = "interrupted"
        self._emit(ManagerEvent(kind, job.id, item.id, {"job_status": updated.status.value if updated else result.status.value}))

    def shutdown(self, timeout: float = 8.0) -> None:
        self._shutting_down = True
        self.stop_current()
        self._tasks.put(None)
        self._worker.join(timeout=timeout)
        if self._worker.is_alive():
            with self._lock:
                if self._current_process:
                    self._current_process.terminate()
