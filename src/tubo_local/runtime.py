from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class JavaScriptRuntime:
    kind: str
    path: Path
    version: tuple[int, ...]

    @property
    def yt_dlp_argument(self) -> str:
        return f"{self.kind}:{self.path}"


@dataclass(frozen=True)
class DependencyReport:
    runtime: JavaScriptRuntime | None
    ffmpeg: Path | None
    ffprobe: Path | None
    python: Path | None
    problems: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not self.problems


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", value)
    if not match:
        return ()
    return tuple(int(part) for part in match.groups(default="0"))


def _probe(path: Path) -> tuple[int, ...]:
    try:
        result = subprocess.run(
            [str(path), "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    return _version_tuple((result.stdout or result.stderr).strip()) if result.returncode == 0 else ()


def _candidate_paths(name: str) -> list[Path]:
    candidates: list[Path] = []
    found = shutil.which(name)
    if found:
        candidates.append(Path(found).resolve())

    home = Path.home()
    fixed = [home / ".local" / "bin" / name, Path("/usr/local/bin") / name, Path("/usr/bin") / name]
    if name == "deno":
        fixed.insert(0, home / ".deno" / "bin" / "deno")
    if name == "node":
        fixed.extend(sorted((home / ".nvm" / "versions" / "node").glob("v*/bin/node"), reverse=True))
    for candidate in fixed:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_file() and resolved not in candidates:
            candidates.append(resolved)
    return candidates


def resolve_javascript_runtime() -> JavaScriptRuntime | None:
    requirements = (("deno", (2, 3, 0)), ("node", (22, 0, 0)))
    for kind, minimum in requirements:
        valid: list[JavaScriptRuntime] = []
        for path in _candidate_paths(kind):
            version = _probe(path)
            if version >= minimum:
                valid.append(JavaScriptRuntime(kind, path, version))
        if valid:
            return max(valid, key=lambda runtime: runtime.version)
    return None


def resolve_engine_python() -> Path | None:
    candidates: list[Path] = []
    for name in ("python3.14", "python3.13", "python3.12", "python3.11", "python3"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found).resolve())
    candidates.extend(
        sorted(
            Path.home().glob(".local/share/uv/python/cpython-*/bin/python3.*"),
            reverse=True,
        )
    )
    candidates.extend(Path(f"/usr/bin/python3.{minor}") for minor in range(14, 9, -1))
    candidates.append(Path(sys.executable).resolve())

    valid: list[tuple[tuple[int, ...], Path]] = []
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        version = _probe(resolved)
        if version >= (3, 10, 0):
            valid.append((version, resolved))
    return max(valid, key=lambda entry: entry[0])[1] if valid else None


def dependency_report() -> DependencyReport:
    runtime = resolve_javascript_runtime()
    python = resolve_engine_python()
    ffmpeg_value = shutil.which("ffmpeg") or ("/usr/bin/ffmpeg" if Path("/usr/bin/ffmpeg").exists() else None)
    ffprobe_value = shutil.which("ffprobe") or ("/usr/bin/ffprobe" if Path("/usr/bin/ffprobe").exists() else None)
    ffmpeg = Path(ffmpeg_value).resolve() if ffmpeg_value else None
    ffprobe = Path(ffprobe_value).resolve() if ffprobe_value else None
    problems: list[str] = []
    if runtime is None:
        problems.append("No se encontró Node 22 o Deno 2.3.")
    if python is None:
        problems.append("No se encontró Python 3.10 o posterior para el motor.")
    if ffmpeg is None or ffprobe is None:
        problems.append("No se encontró FFmpeg y ffprobe.")
    return DependencyReport(runtime, ffmpeg, ffprobe, python, tuple(problems))
