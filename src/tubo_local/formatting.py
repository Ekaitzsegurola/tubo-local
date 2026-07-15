from __future__ import annotations

import shutil
from pathlib import Path

from .models import JobStatus


STATUS_LABELS = {
    JobStatus.ANALYZING: "Analizando",
    JobStatus.QUEUED: "En cola",
    JobStatus.DOWNLOADING: "Descargando",
    JobStatus.PAUSED: "Pausada",
    JobStatus.POSTPROCESSING: "Procesando",
    JobStatus.COMPLETED: "Completada",
    JobStatus.FAILED: "Con errores",
    JobStatus.CANCELLED: "Cancelada",
    JobStatus.INTERRUPTED: "Interrumpida",
}


def format_duration(seconds: int | None) -> str:
    if seconds is None:
        return "Duración desconocida"
    hours, remainder = divmod(max(0, seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:d}:{secs:02d}"


def format_bytes(value: float | int | None) -> str:
    if value is None:
        return ""
    number = float(value)
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if abs(number) < 1024 or unit == units[-1]:
            return f"{number:.0f} {unit}" if unit in {"B", "KB"} else f"{number:.1f} {unit}"
        number /= 1024
    return ""


def format_eta(seconds: int | None) -> str:
    if seconds is None:
        return ""
    minutes, secs = divmod(max(0, seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


def disk_free(path: Path) -> int | None:
    candidate = path.expanduser()
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    try:
        return shutil.disk_usage(candidate).free
    except OSError:
        return None
