from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from .models import SourceKind


class URLValidationError(ValueError):
    pass


_ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,128}$")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?)]}"


@dataclass(frozen=True)
class NormalizedURL:
    original: str
    url: str
    source_kind: SourceKind
    media_id: str


def _valid_id(value: str, label: str) -> str:
    if not _ID_RE.fullmatch(value):
        raise URLValidationError(f"El identificador de {label} no es válido.")
    return value


def normalize_youtube_url(raw: str) -> NormalizedURL:
    original = raw.strip()
    if not original:
        raise URLValidationError("Pega un enlace de YouTube.")
    if "://" not in original:
        original = "https://" + original

    parsed = urlsplit(original)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise URLValidationError("Solo se admiten enlaces HTTPS de YouTube.")
    if parsed.username or parsed.password:
        raise URLValidationError("El enlace no puede contener credenciales.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise URLValidationError("El puerto del enlace no es válido.") from exc
    if port not in {None, 80, 443}:
        raise URLValidationError("El enlace usa un puerto no permitido.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in _ALLOWED_HOSTS:
        raise URLValidationError("Este enlace no pertenece a YouTube.")

    query = parse_qs(parsed.query)
    path_parts = [part for part in parsed.path.split("/") if part]

    if host == "youtu.be":
        if not path_parts:
            raise URLValidationError("El enlace corto no contiene un vídeo.")
        video_id = _valid_id(path_parts[0], "video")
        return NormalizedURL(
            raw.strip(),
            f"https://www.youtube.com/watch?v={video_id}",
            SourceKind.VIDEO,
            video_id,
        )

    if parsed.path.rstrip("/") == "/playlist":
        playlist_id = _valid_id(query.get("list", [""])[0], "playlist")
        return NormalizedURL(
            raw.strip(),
            f"https://www.youtube.com/playlist?list={playlist_id}",
            SourceKind.PLAYLIST,
            playlist_id,
        )

    if parsed.path.rstrip("/") == "/watch":
        video_id = _valid_id(query.get("v", [""])[0], "video")
        return NormalizedURL(
            raw.strip(),
            f"https://www.youtube.com/watch?v={video_id}",
            SourceKind.VIDEO,
            video_id,
        )

    if len(path_parts) >= 2 and path_parts[0] in {"shorts", "live", "embed"}:
        video_id = _valid_id(path_parts[1], "video")
        return NormalizedURL(
            raw.strip(),
            f"https://www.youtube.com/watch?v={video_id}",
            SourceKind.VIDEO,
            video_id,
        )

    raise URLValidationError(
        "Usa un enlace de vídeo, Short o playlist pública de YouTube."
    )


def extract_youtube_urls(text: str) -> list[NormalizedURL]:
    stripped = text.strip()
    candidates = [match.rstrip(_TRAILING_PUNCTUATION) for match in _URL_RE.findall(text)]
    if not candidates and stripped:
        candidates = [stripped]

    result: list[NormalizedURL] = []
    seen: set[str] = set()
    errors: list[str] = []
    for candidate in candidates:
        try:
            normalized = normalize_youtube_url(candidate)
        except URLValidationError as exc:
            errors.append(str(exc))
            continue
        if normalized.url not in seen:
            seen.add(normalized.url)
            result.append(normalized)

    if not result:
        raise URLValidationError(errors[0] if errors else "No se encontró ningún enlace válido.")
    return result
