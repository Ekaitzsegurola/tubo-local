from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from tubo_local.storage import HistoryRepository, SettingsStore
from tubo_local.thumbnails import ThumbnailCache
from tubo_local.ui import MainWindow


class DummyManager:
    current_job_id = ""
    active = False

    def pause_current(self) -> bool:
        return False

    def resume_current(self) -> bool:
        return False

    def stop_current(self) -> bool:
        return False

    def retry_job(self, _job_id: str) -> int:
        return 0


class DummyEngine:
    @staticmethod
    def version() -> str:
        return "2026.06.09"


@unittest.skipUnless(os.environ.get("DISPLAY"), "Se necesita una pantalla X11")
class UISmokeTests(unittest.TestCase):
    def test_main_window_renders_empty_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            application = Gtk.Application(application_id="com.sockand.TuboLocal.Test")
            application.register(None)
            application.settings = SettingsStore(
                root / "settings.json", {"output_dir": str(root), "check_updates": False}
            )
            application.repository = HistoryRepository(root / "history.sqlite3")
            application.manager = DummyManager()
            application.engine = DummyEngine()
            application.thumbnail_cache = ThumbnailCache(root / "thumbnails")
            application.load_thumbnail = lambda *_args: None
            application.check_for_updates = lambda **_kwargs: None
            application.open_path = lambda _path: None
            application.request_close = lambda _parent: True
            window = MainWindow(application)
            self.assertEqual(window.get_title(), "Tubo Local")
            self.assertEqual(window.stack.get_visible_child_name(), "downloads")
            window.destroy()


if __name__ == "__main__":
    unittest.main()
