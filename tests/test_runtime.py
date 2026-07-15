from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from tubo_local.runtime import (
    JavaScriptRuntime,
    _version_tuple,
    resolve_engine_python,
    resolve_javascript_runtime,
)


class RuntimeTests(unittest.TestCase):
    def test_version_parser(self) -> None:
        self.assertEqual(_version_tuple("v22.20.0"), (22, 20, 0))
        self.assertEqual(_version_tuple("deno 2.3.1"), (2, 3, 1))

    def test_finds_supported_python_for_engine(self) -> None:
        self.assertIsNotNone(resolve_engine_python())

    @patch("tubo_local.runtime._probe")
    @patch("tubo_local.runtime._candidate_paths")
    def test_prefers_deno_then_supported_node(self, candidates, probe) -> None:
        def paths(name: str) -> list[Path]:
            return [Path("/tmp/deno")] if name == "deno" else [Path("/tmp/node")]

        candidates.side_effect = paths
        probe.side_effect = lambda path: (2, 3, 0) if path.name == "deno" else (22, 0, 0)
        runtime = resolve_javascript_runtime()
        self.assertEqual(runtime, JavaScriptRuntime("deno", Path("/tmp/deno"), (2, 3, 0)))

    @patch("tubo_local.runtime._probe", return_value=(20, 0, 0))
    @patch("tubo_local.runtime._candidate_paths")
    def test_rejects_old_node(self, candidates, _probe) -> None:
        candidates.side_effect = lambda name: [] if name == "deno" else [Path("/tmp/node")]
        self.assertIsNone(resolve_javascript_runtime())


if __name__ == "__main__":
    unittest.main()
