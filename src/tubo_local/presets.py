from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .models import DownloadMode, FormatPreset


@dataclass(frozen=True)
class PresetDefinition:
    preset: FormatPreset
    label: str
    mode: DownloadMode
    arguments: tuple[str, ...]
    description: str


PRESETS: dict[FormatPreset, PresetDefinition] = {
    FormatPreset.VIDEO_MP4_1080: PresetDefinition(
        FormatPreset.VIDEO_MP4_1080,
        "MP4 compatible hasta 1080p",
        DownloadMode.VIDEO,
        (
            "--format",
            "bv[vcodec^=avc1][height<=1080]+ba[acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a][height<=1080]",
            "--format-sort-reset",
            "--format-sort",
            "res:1080",
            "--merge-output-format",
            "mp4",
            "--embed-metadata",
        ),
        "Buena calidad, tamaño razonable y amplia compatibilidad.",
    ),
    FormatPreset.VIDEO_MP4_720: PresetDefinition(
        FormatPreset.VIDEO_MP4_720,
        "MP4 compatible hasta 720p",
        DownloadMode.VIDEO,
        (
            "--format",
            "bv[vcodec^=avc1][height<=720]+ba[acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a][height<=720]",
            "--format-sort-reset",
            "--format-sort",
            "res:720",
            "--merge-output-format",
            "mp4",
            "--embed-metadata",
        ),
        "Ahorra espacio manteniendo una imagen nítida.",
    ),
    FormatPreset.VIDEO_MP4_480: PresetDefinition(
        FormatPreset.VIDEO_MP4_480,
        "MP4 compatible hasta 480p",
        DownloadMode.VIDEO,
        (
            "--format",
            "bv[vcodec^=avc1][height<=480]+ba[acodec^=mp4a]/b[ext=mp4][vcodec^=avc1][acodec^=mp4a][height<=480]",
            "--format-sort-reset",
            "--format-sort",
            "res:480",
            "--merge-output-format",
            "mp4",
            "--embed-metadata",
        ),
        "Para archivos pequeños o pantallas modestas.",
    ),
    FormatPreset.VIDEO_MAXIMUM: PresetDefinition(
        FormatPreset.VIDEO_MAXIMUM,
        "Máxima calidad disponible",
        DownloadMode.VIDEO,
        (
            "--format",
            "bv*+ba/b",
            "--merge-output-format",
            "mkv",
            "--embed-metadata",
        ),
        "Puede generar archivos grandes o usar MKV.",
    ),
    FormatPreset.AUDIO_M4A: PresetDefinition(
        FormatPreset.AUDIO_M4A,
        "M4A, mejor opción habitual",
        DownloadMode.AUDIO,
        (
            "--format",
            "m4a/bestaudio/best",
            "--extract-audio",
            "--audio-format",
            "m4a",
            "--embed-metadata",
        ),
        "Evita conversiones innecesarias cuando YouTube ofrece M4A.",
    ),
    FormatPreset.AUDIO_MP3: PresetDefinition(
        FormatPreset.AUDIO_MP3,
        "MP3 compatible",
        DownloadMode.AUDIO,
        (
            "--format",
            "bestaudio/best",
            "--extract-audio",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "--embed-metadata",
        ),
        "Convierte el audio a MP3 VBR sin inventar calidad adicional.",
    ),
}


def presets_for_mode(mode: DownloadMode) -> tuple[PresetDefinition, ...]:
    return tuple(definition for definition in PRESETS.values() if definition.mode == mode)


def definition_for(preset: FormatPreset) -> PresetDefinition:
    return PRESETS[preset]


def _truncate_utf8(value: str, max_bytes: int) -> str:
    raw = value.encode("utf-8")
    if len(raw) <= max_bytes:
        return value
    return raw[:max_bytes].decode("utf-8", errors="ignore").rstrip()


def safe_directory_name(title: str, media_id: str) -> str:
    normalized = unicodedata.normalize("NFC", title)
    normalized = re.sub(r"[\\/\x00-\x1f]", "_", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip(" .")
    if not normalized or normalized in {".", ".."}:
        normalized = "Playlist"
    normalized = _truncate_utf8(normalized, 100)
    return f"{normalized} [{media_id}]"


def output_template(position: int | None = None) -> str:
    title = "%(title).150B [%(id)s].%(ext)s"
    return f"{position:03d} - {title}" if position is not None else title
