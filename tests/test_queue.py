from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from tubo_local.models import (
    DownloadResult,
    FormatPreset,
    JobStatus,
    MediaInfo,
    PlaylistEntry,
    PlaylistInfo,
    ProgressSnapshot,
)
from tubo_local.queue import DownloadManager
from tubo_local.storage import HistoryRepository


class FakeEngine:
    def __init__(self, failing_ids: set[str] | None = None) -> None:
        self.failing_ids = failing_ids or set()
        self.calls: list[str] = []

    def download(
        self, item, preset, destination, position, on_progress, on_process
    ) -> DownloadResult:
        self.calls.append(item.media_id)
        on_progress(
            ProgressSnapshot(
                JobStatus.DOWNLOADING,
                0.5,
                downloaded_bytes=50,
                total_bytes=100,
                speed=10,
                eta=5,
            )
        )
        if item.media_id in self.failing_ids:
            return DownloadResult(JobStatus.FAILED, error_message="No disponible")
        final = destination / f"{item.media_id}.mp4"
        return DownloadResult(JobStatus.COMPLETED, final_path=str(final))


def wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repository = HistoryRepository(self.root / "history.sqlite3")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_video_runs_to_completion(self) -> None:
        manager = DownloadManager(FakeEngine(), self.repository)
        job = manager.add_video(
            MediaInfo("BaW_jenozKc", "Prueba", "https://www.youtube.com/watch?v=BaW_jenozKc"),
            FormatPreset.VIDEO_MP4_1080,
            self.root,
        )
        self.assertTrue(
            wait_for(
                lambda: (self.repository.get_job(job.id) or job).status
                == JobStatus.COMPLETED
            )
        )
        loaded = self.repository.get_job(job.id)
        assert loaded is not None
        self.assertEqual(loaded.progress, 1.0)
        manager.shutdown()

    def test_playlist_continues_after_one_failure(self) -> None:
        engine = FakeEngine({"badvideo01"})
        manager = DownloadManager(engine, self.repository)
        playlist = PlaylistInfo(
            "PLabcdefghijk",
            "Lista",
            "https://www.youtube.com/playlist?list=PLabcdefghijk",
            entries=(
                PlaylistEntry(1, "goodvideo1", "Bueno", "https://www.youtube.com/watch?v=goodvideo1"),
                PlaylistEntry(2, "badvideo01", "Malo", "https://www.youtube.com/watch?v=badvideo01"),
                PlaylistEntry(3, "goodvideo2", "Bueno 2", "https://www.youtube.com/watch?v=goodvideo2"),
            ),
        )
        job = manager.add_playlist(
            playlist,
            {1, 2, 3},
            FormatPreset.AUDIO_M4A,
            self.root,
        )
        self.assertTrue(
            wait_for(
                lambda: (self.repository.get_job(job.id) or job).status
                == JobStatus.FAILED
                and len(engine.calls) == 3
            )
        )
        loaded = self.repository.get_job(job.id)
        assert loaded is not None
        self.assertEqual(loaded.completed_count, 2)
        self.assertEqual(engine.calls, ["goodvideo1", "badvideo01", "goodvideo2"])
        manager.shutdown()


if __name__ == "__main__":
    unittest.main()
