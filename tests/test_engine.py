from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tubo_local.engine import YtDlpEngine
from tubo_local.models import DownloadItem, FormatPreset, JobStatus, PlaylistInfo
from tubo_local.runtime import DependencyReport, JavaScriptRuntime
from tubo_local.url_utils import normalize_youtube_url


class CompletedProcess:
    def __init__(self, stdout: str, stderr: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.binary = self.root / "yt-dlp"
        self.binary.write_text("placeholder", encoding="utf-8")
        runtime = JavaScriptRuntime("node", Path("/tmp/node"), (22, 0, 0))
        report = DependencyReport(
            runtime,
            Path("/usr/bin/ffmpeg"),
            Path("/usr/bin/ffprobe"),
            Path("/usr/bin/python3"),
            (),
        )
        self.engine = YtDlpEngine(self.binary, report)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_structured_progress_parser(self) -> None:
        payload = json.dumps(
            {
                "status": "downloading",
                "downloaded_bytes": 500,
                "total_bytes": 1000,
                "total_bytes_estimate": None,
                "speed": 100,
                "eta": 5,
                "filename": "/tmp/video.part",
            }
        )
        snapshot = self.engine._parse_progress(payload)
        assert snapshot is not None
        self.assertEqual(snapshot.status, JobStatus.DOWNLOADING)
        self.assertEqual(snapshot.progress, 0.5)
        self.assertEqual(snapshot.eta, 5)

    def test_download_command_keeps_url_as_single_argument(self) -> None:
        malicious = "https://www.youtube.com/watch?v=BaW_jenozKc;touch /tmp/pwned"
        item = DownloadItem.create("job", 1, "BaW_jenozKc", "Test", malicious)
        command = self.engine.build_download_command(
            item, FormatPreset.VIDEO_MP4_1080, self.root, None
        )
        self.assertEqual(command[-1], malicious)
        self.assertEqual(command[-2], "--")
        self.assertIn("--ignore-config", command)
        self.assertIn("--no-plugin-dirs", command)
        self.assertNotIn("shell=True", command)

    @patch("tubo_local.engine.subprocess.run")
    def test_playlist_analysis_uses_flat_json(self, run) -> None:
        payload = {
            "id": "PLabcdefghijk",
            "title": "Lista",
            "entries": [
                {"id": "BaW_jenozKc", "title": "Uno", "playlist_index": 1},
                {"id": "aqz-KE-bpKQ", "title": "Dos", "playlist_index": 2},
            ],
        }
        run.return_value = CompletedProcess(json.dumps(payload))
        result = self.engine.analyze(
            normalize_youtube_url(
                "https://www.youtube.com/playlist?list=PLabcdefghijk"
            )
        )
        self.assertIsInstance(result, PlaylistInfo)
        assert isinstance(result, PlaylistInfo)
        self.assertEqual(len(result.entries), 2)
        command = run.call_args.args[0]
        self.assertIn("--flat-playlist", command)
        self.assertEqual(command[-2], "--")


if __name__ == "__main__":
    unittest.main()
