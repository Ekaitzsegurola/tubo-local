from __future__ import annotations

import unittest

from tubo_local.models import DownloadMode, FormatPreset
from tubo_local.presets import (
    PRESETS,
    output_template,
    presets_for_mode,
    safe_directory_name,
)


class PresetTests(unittest.TestCase):
    def test_default_mp4_is_h264_aac_and_capped_at_1080(self) -> None:
        arguments = PRESETS[FormatPreset.VIDEO_MP4_1080].arguments
        joined = " ".join(arguments)
        self.assertIn("vcodec^=avc1", joined)
        self.assertIn("acodec^=mp4a", joined)
        self.assertIn("height<=1080", joined)
        self.assertIn("res:1080", arguments)
        self.assertIn("mp4", arguments)

    def test_compatible_video_presets_enforce_their_height_cap(self) -> None:
        for preset, maximum in (
            (FormatPreset.VIDEO_MP4_1080, 1080),
            (FormatPreset.VIDEO_MP4_720, 720),
            (FormatPreset.VIDEO_MP4_480, 480),
        ):
            arguments = " ".join(PRESETS[preset].arguments)
            self.assertIn(f"height<={maximum}", arguments)

    def test_audio_presets_are_separate(self) -> None:
        audio = presets_for_mode(DownloadMode.AUDIO)
        self.assertEqual(
            {definition.preset for definition in audio},
            {FormatPreset.AUDIO_M4A, FormatPreset.AUDIO_MP3},
        )

    def test_safe_playlist_directory_preserves_unicode_and_removes_slashes(self) -> None:
        value = safe_directory_name("Música / verano\x00  2026", "PL123456")
        self.assertEqual(value, "Música _ verano_ 2026 [PL123456]")
        self.assertNotIn("/", value)

    def test_output_templates_include_id_and_order(self) -> None:
        self.assertEqual(output_template(7)[:6], "007 - ")
        self.assertIn("%(id)s", output_template())
        self.assertIn("%(title).150B", output_template())


if __name__ == "__main__":
    unittest.main()
