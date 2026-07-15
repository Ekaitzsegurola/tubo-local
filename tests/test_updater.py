from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tubo_local.updater import (
    OFFICIAL_KEY_FINGERPRINT,
    EngineUpdater,
    UpdateError,
    UpdateInfo,
    is_newer,
)


class UpdaterTests(unittest.TestCase):
    def test_version_comparison(self) -> None:
        self.assertTrue(is_newer("2026.07.15.123456", "2026.06.09"))
        self.assertFalse(is_newer("2026.06.09", "2026.06.09"))

    def test_checksum_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = root / "yt-dlp"
            candidate.write_bytes(b"official engine")
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            sums = root / "SHA2-256SUMS"
            sums.write_text(f"{digest}  yt-dlp\n", encoding="utf-8")
            EngineUpdater._verify_checksum(candidate, sums)
            sums.write_text(f"{'0' * 64}  yt-dlp\n", encoding="utf-8")
            with self.assertRaises(UpdateError):
                EngineUpdater._verify_checksum(candidate, sums)

    @unittest.skipUnless(shutil.which("gpg"), "GnuPG no disponible")
    def test_vendored_key_has_pinned_fingerprint(self) -> None:
        key = Path(__file__).parents[1] / "src" / "tubo_local" / "resources" / "yt-dlp-public.key"
        result = subprocess.run(
            ["gpg", "--batch", "--with-colons", "--show-keys", str(key)],
            check=True,
            capture_output=True,
            text=True,
        )
        fingerprints = [
            line.split(":")[9]
            for line in result.stdout.splitlines()
            if line.startswith("fpr:")
        ]
        self.assertIn(OFFICIAL_KEY_FINGERPRINT, fingerprints)

    @patch("tubo_local.updater.shutil.which", return_value="/usr/bin/gpg")
    def test_install_replaces_atomically_and_keeps_backup(self, _which) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            engine = root / "yt-dlp"
            engine.write_bytes(b"old engine")
            updater = EngineUpdater(engine)
            info = UpdateInfo("2026.07.15", "asset", "sums", "signature")
            new_bytes = b"new verified engine"
            digest = hashlib.sha256(new_bytes).hexdigest()

            def download(url: str, destination: Path) -> None:
                if destination.name == "yt-dlp":
                    destination.write_bytes(new_bytes)
                elif destination.name == "SHA2-256SUMS":
                    destination.write_text(f"{digest}  yt-dlp\n", encoding="utf-8")
                else:
                    destination.write_bytes(b"signature")

            with patch.object(updater, "_download", side_effect=download), patch.object(
                updater, "_verify_signature"
            ), patch.object(updater, "_probe_candidate", return_value="2026.07.15"):
                version = updater.install(info)
            self.assertEqual(version, "2026.07.15")
            self.assertEqual(engine.read_bytes(), new_bytes)
            self.assertEqual(engine.with_suffix(".previous").read_bytes(), b"old engine")


if __name__ == "__main__":
    unittest.main()
