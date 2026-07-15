from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tubo_local.models import (
    DownloadItem,
    DownloadJob,
    FormatPreset,
    JobStatus,
    SourceKind,
)
from tubo_local.storage import HistoryRepository, SCHEMA_VERSION, SettingsStore


def make_job(directory: Path, count: int = 1) -> tuple[DownloadJob, list[DownloadItem]]:
    job = DownloadJob.create(
        "https://www.youtube.com/watch?v=BaW_jenozKc",
        SourceKind.VIDEO if count == 1 else SourceKind.PLAYLIST,
        "Video de prueba",
        "",
        FormatPreset.VIDEO_MP4_1080,
        directory,
    )
    items = [
        DownloadItem.create(
            job.id,
            index,
            f"videoid{index}",
            f"Video {index}",
            f"https://www.youtube.com/watch?v=videoid{index}",
        )
        for index in range(1, count + 1)
    ]
    return job, items


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repository = HistoryRepository(self.root / "history.sqlite3")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_schema_and_round_trip(self) -> None:
        job, items = make_job(self.root)
        self.repository.create_job(job, items)
        loaded = self.repository.get_job(job.id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.preset, FormatPreset.VIDEO_MP4_1080)
        self.assertEqual(len(loaded.items), 1)
        with self.repository._connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(version, SCHEMA_VERSION)

    def test_aggregate_playlist_with_partial_failure(self) -> None:
        job, items = make_job(self.root, count=2)
        self.repository.create_job(job, items)
        self.repository.update_item(items[0].id, status=JobStatus.COMPLETED, progress=1.0)
        self.repository.update_item(
            items[1].id,
            status=JobStatus.FAILED,
            progress=0.4,
            error_message="No disponible",
        )
        aggregated = self.repository.aggregate_job(job.id)
        assert aggregated is not None
        self.assertEqual(aggregated.status, JobStatus.FAILED)
        self.assertEqual(aggregated.completed_count, 1)
        self.assertAlmostEqual(aggregated.progress, 0.7)

    def test_active_downloads_become_interrupted(self) -> None:
        job, items = make_job(self.root)
        job.status = JobStatus.DOWNLOADING
        items[0].status = JobStatus.DOWNLOADING
        self.repository.create_job(job, items)
        changed = self.repository.mark_active_interrupted()
        self.assertEqual(changed, 1)
        loaded = self.repository.get_job(job.id)
        assert loaded is not None
        self.assertEqual(loaded.status, JobStatus.INTERRUPTED)
        self.assertEqual(loaded.items[0].status, JobStatus.INTERRUPTED)

    def test_settings_are_merged_and_saved_atomically(self) -> None:
        settings_path = self.root / "config" / "settings.json"
        settings = SettingsStore(settings_path, {"a": 1, "b": True})
        settings.update(a=2, title="áudio")
        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["a"], 2)
        self.assertEqual(loaded["title"], "áudio")
        reloaded = SettingsStore(settings_path, {"a": 1, "b": True})
        self.assertTrue(reloaded.get("b"))


if __name__ == "__main__":
    unittest.main()
