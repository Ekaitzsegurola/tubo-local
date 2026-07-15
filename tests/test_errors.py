from __future__ import annotations

import unittest

from tubo_local.errors import ErrorKind, classify_engine_error


class ErrorClassificationTests(unittest.TestCase):
    def test_common_errors_are_user_friendly(self) -> None:
        cases = {
            "ERROR: Sign in to confirm you are not a bot": ErrorKind.LOGIN_REQUIRED,
            "ERROR: No space left on device": ErrorKind.DISK_FULL,
            "ERROR: Requested format is not available": ErrorKind.FORMAT,
            "ERROR: This video is unavailable": ErrorKind.UNAVAILABLE,
            "ERROR: ffmpeg not found": ErrorKind.FFMPEG,
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(classify_engine_error(message, 1).kind, expected)

    def test_signal_exit_is_interrupted(self) -> None:
        error = classify_engine_error("Interrupted by user", 130)
        self.assertEqual(error.kind, ErrorKind.CANCELLED)
        self.assertIn("reanud", error.message)


if __name__ == "__main__":
    unittest.main()
