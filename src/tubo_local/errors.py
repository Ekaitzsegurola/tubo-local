from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ErrorKind(str, Enum):
    INVALID_URL = "invalid_url"
    PRIVATE = "private"
    LOGIN_REQUIRED = "login_required"
    UNAVAILABLE = "unavailable"
    GEO_BLOCKED = "geo_blocked"
    LIVE = "live"
    NETWORK = "network"
    DISK_FULL = "disk_full"
    PERMISSION = "permission"
    FFMPEG = "ffmpeg"
    JAVASCRIPT = "javascript"
    FORMAT = "format"
    OUTDATED_ENGINE = "outdated_engine"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FriendlyError:
    kind: ErrorKind
    message: str
    technical: str = ""


_PATTERNS: tuple[tuple[tuple[str, ...], ErrorKind, str], ...] = (
    (("private video", "video is private"), ErrorKind.PRIVATE, "El vídeo es privado."),
    (
        ("sign in to confirm", "login required", "use --cookies", "members-only"),
        ErrorKind.LOGIN_REQUIRED,
        "YouTube exige iniciar sesión para este contenido. Tubo Local no usa cuentas.",
    ),
    (
        ("not available in your country", "geo-restricted", "geo restricted"),
        ErrorKind.GEO_BLOCKED,
        "El contenido no está disponible en tu región.",
    ),
    (
        ("this live event will begin", "premieres in", "is live"),
        ErrorKind.LIVE,
        "Los directos que siguen en emisión no se descargan en esta versión.",
    ),
    (
        ("no space left on device", "errno 28"),
        ErrorKind.DISK_FULL,
        "No queda espacio suficiente en la unidad de destino.",
    ),
    (
        ("permission denied", "errno 13"),
        ErrorKind.PERMISSION,
        "No hay permiso para escribir en la carpeta elegida.",
    ),
    (
        ("ffmpeg not found", "ffprobe not found", "postprocessing: ffmpeg"),
        ErrorKind.FFMPEG,
        "FFmpeg no está disponible o no pudo procesar el archivo.",
    ),
    (
        ("javascript runtime", "no supported javascript", "ejs"),
        ErrorKind.JAVASCRIPT,
        "No se encontró un runtime JavaScript compatible. Se necesita Node 22 o Deno 2.3.",
    ),
    (
        ("requested format is not available", "no video formats found"),
        ErrorKind.FORMAT,
        "Ese formato no está disponible. Prueba con máxima calidad.",
    ),
    (
        ("unsupported url", "is not a valid url"),
        ErrorKind.INVALID_URL,
        "El enlace no es un vídeo o playlist compatible.",
    ),
    (
        ("video unavailable", "has been removed", "this video is unavailable"),
        ErrorKind.UNAVAILABLE,
        "El vídeo fue eliminado o no está disponible.",
    ),
    (
        ("temporary failure in name resolution", "timed out", "network is unreachable", "http error 5"),
        ErrorKind.NETWORK,
        "No se pudo conectar. Comprueba la red y vuelve a intentarlo.",
    ),
    (
        ("update to a newer version", "please update", "outdated"),
        ErrorKind.OUTDATED_ENGINE,
        "El motor parece desactualizado. Comprueba sus actualizaciones.",
    ),
)


def classify_engine_error(output: str, return_code: int) -> FriendlyError:
    technical = output.strip()[-5000:]
    lowered = technical.lower()
    if return_code in {130, -2, -15}:
        return FriendlyError(
            ErrorKind.CANCELLED,
            "La descarga se detuvo y puede reanudarse más tarde.",
            technical,
        )
    for needles, kind, message in _PATTERNS:
        if any(needle in lowered for needle in needles):
            return FriendlyError(kind, message, technical)
    return FriendlyError(
        ErrorKind.UNKNOWN,
        "La descarga no pudo completarse. Consulta los detalles técnicos.",
        technical,
    )
