from __future__ import annotations

import unittest

from tubo_local.models import SourceKind
from tubo_local.url_utils import (
    URLValidationError,
    extract_youtube_urls,
    normalize_youtube_url,
)


class URLValidationTests(unittest.TestCase):
    def test_normalizes_watch_url_and_removes_playlist_tracking(self) -> None:
        result = normalize_youtube_url(
            "https://www.youtube.com/watch?v=BaW_jenozKc&list=PL1234567890&utm_source=test"
        )
        self.assertEqual(result.url, "https://www.youtube.com/watch?v=BaW_jenozKc")
        self.assertEqual(result.source_kind, SourceKind.VIDEO)

    def test_normalizes_short_and_shorts(self) -> None:
        short = normalize_youtube_url("youtu.be/BaW_jenozKc?t=12")
        shorts = normalize_youtube_url(
            "https://m.youtube.com/shorts/BaW_jenozKc?feature=share"
        )
        self.assertEqual(short.url, shorts.url)

    def test_normalizes_playlist(self) -> None:
        result = normalize_youtube_url(
            "https://music.youtube.com/playlist?list=PLabcdefghijk"
        )
        self.assertEqual(result.source_kind, SourceKind.PLAYLIST)
        self.assertEqual(
            result.url, "https://www.youtube.com/playlist?list=PLabcdefghijk"
        )

    def test_rejects_suffix_attack_credentials_and_ports(self) -> None:
        invalid = (
            "https://youtube.com.evil.example/watch?v=BaW_jenozKc",
            "https://user:pass@youtube.com/watch?v=BaW_jenozKc",
            "https://youtube.com:444/watch?v=BaW_jenozKc",
            "file:///etc/passwd",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(URLValidationError):
                normalize_youtube_url(value)

    def test_rejects_channels_and_searches(self) -> None:
        for value in (
            "https://www.youtube.com/@example",
            "https://www.youtube.com/results?search_query=test",
        ):
            with self.subTest(value=value), self.assertRaises(URLValidationError):
                normalize_youtube_url(value)

    def test_extracts_and_deduplicates_multiple_links(self) -> None:
        results = extract_youtube_urls(
            "Mira https://youtu.be/BaW_jenozKc y "
            "https://www.youtube.com/watch?v=BaW_jenozKc. "
            "Tambien https://www.youtube.com/playlist?list=PLabcdefghijk"
        )
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
