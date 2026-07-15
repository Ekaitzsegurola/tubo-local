from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .constants import APP_NAME, ENGINE_API_URL, ENGINE_ASSET_NAME, VERSION
from .runtime import resolve_engine_python


OFFICIAL_KEY_FINGERPRINT = "AC0CBBE6848D6A873464AF4E57CF65933B5A7581"
USER_AGENT = f"{APP_NAME.replace(' ', '')}/{VERSION}"


class UpdateError(RuntimeError):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    asset_url: str
    checksums_url: str
    signature_url: str
    etag: str = ""


@dataclass(frozen=True)
class UpdateCheck:
    info: UpdateInfo | None
    not_modified: bool = False
    etag: str = ""


def _version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value))


def is_newer(candidate: str, current: str) -> bool:
    return _version_key(candidate) > _version_key(current)


class EngineUpdater:
    def __init__(
        self,
        engine_path: Path,
        public_key_path: Path | None = None,
        python_path: Path | None = None,
    ) -> None:
        self.engine_path = engine_path
        self.python_path = python_path or resolve_engine_python() or Path("/usr/bin/python3")
        self.public_key_path = public_key_path or (
            Path(__file__).parent / "resources" / "yt-dlp-public.key"
        )

    def current_version(self) -> str:
        if not self.engine_path.is_file():
            return ""
        try:
            result = subprocess.run(
                [str(self.python_path), str(self.engine_path), "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""

    def check(self, etag: str = "") -> UpdateCheck:
        request = urllib.request.Request(
            ENGINE_API_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
                **({"If-None-Match": etag} if etag else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
                response_etag = response.headers.get("ETag", "")
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return UpdateCheck(None, not_modified=True, etag=etag)
            raise UpdateError(f"GitHub respondió con HTTP {exc.code}.") from exc
        except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
            raise UpdateError("No se pudo consultar la versión del motor.") from exc

        assets = {
            asset.get("name", ""): asset.get("browser_download_url", "")
            for asset in payload.get("assets", [])
            if isinstance(asset, dict)
        }
        missing = [
            name
            for name in (ENGINE_ASSET_NAME, "SHA2-256SUMS", "SHA2-256SUMS.sig")
            if not assets.get(name)
        ]
        if missing:
            raise UpdateError("La publicación oficial no contiene todos los archivos esperados.")
        version = str(payload.get("tag_name") or payload.get("name") or "").strip()
        if not version:
            raise UpdateError("La publicación oficial no indica una versión.")
        return UpdateCheck(
            UpdateInfo(
                version=version,
                asset_url=assets[ENGINE_ASSET_NAME],
                checksums_url=assets["SHA2-256SUMS"],
                signature_url=assets["SHA2-256SUMS.sig"],
                etag=response_etag,
            ),
            etag=response_etag,
        )

    def install(
        self,
        info: UpdateInfo,
        progress: Callable[[str], None] | None = None,
    ) -> str:
        emit = progress or (lambda _message: None)
        if shutil.which("gpg") is None:
            raise UpdateError("GnuPG es necesario para verificar la firma del motor.")
        if not self.public_key_path.is_file():
            raise UpdateError("No se encontró la clave pública oficial de yt-dlp.")

        self.engine_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="tubo-local-update-", dir=self.engine_path.parent
        ) as temporary_name:
            temporary = Path(temporary_name)
            candidate = temporary / ENGINE_ASSET_NAME
            checksums = temporary / "SHA2-256SUMS"
            signature = temporary / "SHA2-256SUMS.sig"

            emit("Descargando el motor oficial")
            self._download(info.asset_url, candidate)
            self._download(info.checksums_url, checksums)
            self._download(info.signature_url, signature)

            emit("Verificando firma GPG")
            self._verify_signature(checksums, signature, temporary / "gnupg")
            emit("Verificando SHA-256")
            self._verify_checksum(candidate, checksums)

            os.chmod(candidate, 0o755)
            version = self._probe_candidate(candidate)
            if not version:
                raise UpdateError("El motor descargado no se puede ejecutar.")

            backup = self.engine_path.with_suffix(".previous")
            if self.engine_path.exists():
                shutil.copy2(self.engine_path, backup)
            os.replace(candidate, self.engine_path)
            os.chmod(self.engine_path, 0o755)
            emit(f"Motor {version} instalado")
            return version

    @staticmethod
    def _download(url: str, destination: Path) -> None:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, destination.open(
                "wb"
            ) as output:
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
        except (OSError, urllib.error.URLError) as exc:
            raise UpdateError("No se pudo descargar un archivo de la publicación oficial.") from exc

    def _verify_signature(self, checksums: Path, signature: Path, home: Path) -> None:
        home.mkdir(mode=0o700)
        import_result = subprocess.run(
            [
                "gpg",
                "--homedir",
                str(home),
                "--batch",
                "--import",
                str(self.public_key_path),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if import_result.returncode != 0:
            raise UpdateError("No se pudo importar la clave de firma oficial.")
        fingerprint_result = subprocess.run(
            [
                "gpg",
                "--homedir",
                str(home),
                "--batch",
                "--with-colons",
                "--fingerprint",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        fingerprints = [
            line.split(":")[9].upper()
            for line in fingerprint_result.stdout.splitlines()
            if line.startswith("fpr:") and len(line.split(":")) > 9
        ]
        if OFFICIAL_KEY_FINGERPRINT not in fingerprints:
            raise UpdateError("La clave de firma no coincide con la identidad fijada.")
        verify_result = subprocess.run(
            [
                "gpg",
                "--homedir",
                str(home),
                "--batch",
                "--verify",
                str(signature),
                str(checksums),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if verify_result.returncode != 0:
            raise UpdateError("La firma GPG de los checksums no es valida.")

    @staticmethod
    def _verify_checksum(candidate: Path, checksums: Path) -> None:
        expected = ""
        for line in checksums.read_text(encoding="utf-8").splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) == 2 and parts[1].lstrip("*") == ENGINE_ASSET_NAME:
                expected = parts[0].lower()
                break
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise UpdateError("No se encontró un checksum válido para yt-dlp.")
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        if digest != expected:
            raise UpdateError("El SHA-256 del motor descargado no coincide.")

    def _probe_candidate(self, candidate: Path) -> str:
        try:
            result = subprocess.run(
                [str(self.python_path), str(candidate), "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""
