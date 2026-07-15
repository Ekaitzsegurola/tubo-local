from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import threading
from pathlib import Path
from typing import Callable

from .errors import FriendlyError, ErrorKind, classify_engine_error
from .models import (
    DownloadItem,
    DownloadResult,
    FormatPreset,
    JobStatus,
    MediaInfo,
    PlaylistEntry,
    PlaylistInfo,
    ProgressSnapshot,
    SourceKind,
)
from .presets import definition_for, output_template
from .runtime import DependencyReport, dependency_report
from .url_utils import NormalizedURL


LOGGER = logging.getLogger(__name__)
PROGRESS_PREFIX = "__TUBO_PROGRESS__"
POSTPROCESS_PREFIX = "__TUBO_POSTPROCESS__"
FILE_PREFIX = "__TUBO_FILE__"
START_PREFIX = "__TUBO_START__"


class EngineError(RuntimeError):
    def __init__(self, friendly: FriendlyError) -> None:
        super().__init__(friendly.message)
        self.friendly = friendly


class EngineProcess:
    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self._lock = threading.Lock()
        self.paused = False
        self.stop_requested = False

    def pause(self) -> bool:
        with self._lock:
            if self.process.poll() is not None or self.paused:
                return False
            os.killpg(self.process.pid, signal.SIGSTOP)
            self.paused = True
            return True

    def resume(self) -> bool:
        with self._lock:
            if self.process.poll() is not None or not self.paused:
                return False
            os.killpg(self.process.pid, signal.SIGCONT)
            self.paused = False
            return True

    def stop(self) -> bool:
        with self._lock:
            if self.process.poll() is not None:
                return False
            if self.paused:
                os.killpg(self.process.pid, signal.SIGCONT)
                self.paused = False
            self.stop_requested = True
            os.killpg(self.process.pid, signal.SIGINT)
            return True

    def terminate(self) -> None:
        with self._lock:
            if self.process.poll() is None:
                if self.paused:
                    os.killpg(self.process.pid, signal.SIGCONT)
                    self.paused = False
                os.killpg(self.process.pid, signal.SIGTERM)


class YtDlpEngine:
    def __init__(self, engine_path: Path, report: DependencyReport | None = None) -> None:
        self.engine_path = engine_path
        self.report = report or dependency_report()

    def _assert_ready(self) -> None:
        if not self.engine_path.is_file():
            raise EngineError(
                FriendlyError(
                    ErrorKind.OUTDATED_ENGINE,
                    "El motor de descarga no está instalado.",
                )
            )
        if not self.report.ready:
            raise EngineError(
                FriendlyError(ErrorKind.JAVASCRIPT, " ".join(self.report.problems))
            )

    def version(self) -> str:
        if not self.engine_path.is_file():
            return ""
        try:
            result = subprocess.run(
                [
                    str(self.report.python or Path("/usr/bin/python3")),
                    str(self.engine_path),
                    "--version",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""

    def _base_command(self) -> list[str]:
        self._assert_ready()
        assert self.report.runtime is not None
        assert self.report.ffmpeg is not None
        assert self.report.python is not None
        return [
            str(self.report.python),
            str(self.engine_path),
            "--ignore-config",
            "--no-plugin-dirs",
            "--no-js-runtimes",
            "--js-runtimes",
            self.report.runtime.yt_dlp_argument,
            "--ffmpeg-location",
            str(self.report.ffmpeg.parent),
        ]

    def analyze(self, source: NormalizedURL, timeout: int = 120) -> MediaInfo | PlaylistInfo:
        command = self._base_command()
        if source.source_kind == SourceKind.PLAYLIST:
            command.extend(["--flat-playlist", "--dump-single-json"])
        else:
            command.extend(["--no-playlist", "--dump-single-json"])
        command.extend(["--", source.url])
        LOGGER.debug("Analizando %s", source.url)
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise EngineError(
                FriendlyError(ErrorKind.NETWORK, "El análisis tardó demasiado y se canceló.")
            ) from exc
        except OSError as exc:
            raise EngineError(
                FriendlyError(ErrorKind.UNKNOWN, "No se pudo iniciar el motor de descarga.")
            ) from exc
        if result.returncode != 0:
            raise EngineError(classify_engine_error(result.stderr, result.returncode))
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise EngineError(
                FriendlyError(
                    ErrorKind.UNKNOWN,
                    "El motor devolvio informacion que no se pudo interpretar.",
                    result.stdout[-3000:],
                )
            ) from exc
        return self._parse_playlist(payload, source) if source.source_kind == SourceKind.PLAYLIST else self._parse_media(payload, source)

    @staticmethod
    def _thumbnail(payload: dict) -> str:
        direct = payload.get("thumbnail")
        if isinstance(direct, str):
            return direct
        thumbnails = payload.get("thumbnails") or []
        for candidate in reversed(thumbnails):
            if isinstance(candidate, dict) and isinstance(candidate.get("url"), str):
                return candidate["url"]
        return ""

    def _parse_media(self, payload: dict, source: NormalizedURL) -> MediaInfo:
        is_live = bool(payload.get("is_live")) or payload.get("live_status") in {
            "is_live",
            "is_upcoming",
        }
        if is_live:
            raise EngineError(
                FriendlyError(
                    ErrorKind.LIVE,
                    "Los directos que siguen en emisión no se descargan en esta versión.",
                )
            )
        return MediaInfo(
            media_id=str(payload.get("id") or source.media_id),
            title=str(payload.get("title") or "Vídeo sin título"),
            url=source.url,
            uploader=str(payload.get("uploader") or payload.get("channel") or ""),
            duration=int(payload["duration"]) if payload.get("duration") is not None else None,
            thumbnail_url=self._thumbnail(payload),
            is_live=False,
        )

    def _parse_playlist(self, payload: dict, source: NormalizedURL) -> PlaylistInfo:
        entries: list[PlaylistEntry] = []
        for fallback_position, entry in enumerate(payload.get("entries") or [], start=1):
            if not isinstance(entry, dict):
                continue
            media_id = str(entry.get("id") or "")
            if not media_id:
                continue
            position = int(entry.get("playlist_index") or fallback_position)
            entries.append(
                PlaylistEntry(
                    position=position,
                    media_id=media_id,
                    title=str(entry.get("title") or f"Video {position}"),
                    url=f"https://www.youtube.com/watch?v={media_id}",
                    duration=int(entry["duration"]) if entry.get("duration") is not None else None,
                    thumbnail_url=self._thumbnail(entry),
                )
            )
        if not entries:
            raise EngineError(
                FriendlyError(ErrorKind.UNAVAILABLE, "La playlist no contiene vídeos públicos disponibles.")
            )
        return PlaylistInfo(
            playlist_id=str(payload.get("id") or source.media_id),
            title=str(payload.get("title") or "Playlist sin título"),
            url=source.url,
            uploader=str(payload.get("uploader") or payload.get("channel") or ""),
            thumbnail_url=self._thumbnail(payload) or entries[0].thumbnail_url,
            entries=tuple(entries),
        )

    def download(
        self,
        item: DownloadItem,
        preset: FormatPreset,
        destination: Path,
        position: int | None,
        on_progress: Callable[[ProgressSnapshot], None],
        on_process: Callable[[EngineProcess], None],
    ) -> DownloadResult:
        destination.mkdir(parents=True, exist_ok=True)
        command = self.build_download_command(item, preset, destination, position)
        LOGGER.info("Iniciando descarga %s", item.media_id)
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
        except OSError as exc:
            return DownloadResult(
                JobStatus.FAILED,
                error_message="No se pudo iniciar el motor de descarga.",
                technical_log=str(exc),
            )

        controller = EngineProcess(process)
        on_process(controller)
        output_lines: list[str] = []
        final_path = ""
        assert process.stdout is not None
        for raw_line in process.stdout:
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            if line.startswith(PROGRESS_PREFIX):
                snapshot = self._parse_progress(line[len(PROGRESS_PREFIX) :])
                if snapshot:
                    on_progress(snapshot)
                continue
            if line.startswith(POSTPROCESS_PREFIX):
                on_progress(ProgressSnapshot(JobStatus.POSTPROCESSING, 1.0))
                continue
            if line.startswith(FILE_PREFIX):
                try:
                    final_path = str(json.loads(line[len(FILE_PREFIX) :]))
                except json.JSONDecodeError:
                    final_path = line[len(FILE_PREFIX) :].strip('"')
                continue
            if line.startswith(START_PREFIX):
                continue
            output_lines.append(line)
            if len(output_lines) > 250:
                output_lines.pop(0)
            LOGGER.debug("yt-dlp: %s", line)

        try:
            return_code = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            controller.terminate()
            return_code = process.wait(timeout=5)
        technical = "\n".join(output_lines)
        if controller.stop_requested:
            return DownloadResult(
                JobStatus.INTERRUPTED,
                final_path=final_path,
                error_message="Descarga detenida. El archivo parcial se conserva.",
                technical_log=technical,
            )
        if return_code == 0:
            return DownloadResult(
                JobStatus.COMPLETED,
                final_path=final_path,
                technical_log=technical,
            )
        friendly = classify_engine_error(technical, return_code)
        return DownloadResult(
            JobStatus.FAILED,
            final_path=final_path,
            error_message=friendly.message,
            technical_log=friendly.technical,
        )

    def build_download_command(
        self,
        item: DownloadItem,
        preset: FormatPreset,
        destination: Path,
        position: int | None,
    ) -> list[str]:
        """Build a subprocess argv without interpreting any user text as shell code."""
        command = self._base_command()
        command.extend(definition_for(preset).arguments)
        command.extend(
            [
                "--continue",
                "--no-overwrites",
                "--part",
                "--newline",
                "--progress",
                "--progress-delta",
                "0.5",
                "--progress-template",
                (
                    "download:"
                    + PROGRESS_PREFIX
                    + '{"status":%(progress.status)j,"downloaded_bytes":%(progress.downloaded_bytes)j,'
                    '"total_bytes":%(progress.total_bytes)j,"total_bytes_estimate":%(progress.total_bytes_estimate)j,'
                    '"speed":%(progress.speed)j,"eta":%(progress.eta)j,"filename":%(progress.filename)j}'
                ),
                "--progress-template",
                "postprocess:" + POSTPROCESS_PREFIX + '{"status":%(progress.status)j}',
                "--print",
                "before_dl:" + START_PREFIX + "%(id)j",
                "--print",
                "after_move:" + FILE_PREFIX + "%(filepath)j",
                "-P",
                str(destination),
                "-o",
                output_template(position),
                "--no-playlist",
                "--",
                item.source_url,
            ]
        )
        return command

    @staticmethod
    def _parse_progress(payload: str) -> ProgressSnapshot | None:
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            return None
        downloaded = int(data.get("downloaded_bytes") or 0)
        total_value = data.get("total_bytes") or data.get("total_bytes_estimate")
        total = int(total_value) if total_value else None
        progress = downloaded / total if total and total > 0 else 0.0
        status = (
            JobStatus.POSTPROCESSING
            if data.get("status") == "finished"
            else JobStatus.DOWNLOADING
        )
        return ProgressSnapshot(
            status=status,
            progress=max(0.0, min(1.0, progress)),
            downloaded_bytes=downloaded,
            total_bytes=total,
            speed=float(data["speed"]) if data.get("speed") else None,
            eta=int(data["eta"]) if data.get("eta") is not None else None,
            filename=str(data.get("filename") or ""),
        )
