from __future__ import annotations

import os
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path


ROOT = Path(__file__).parents[1]


class PackageTests(unittest.TestCase):
    def test_public_modules_import(self) -> None:
        import tubo_local.app  # noqa: F401
        import tubo_local.engine  # noqa: F401
        import tubo_local.queue  # noqa: F401
        import tubo_local.storage  # noqa: F401
        import tubo_local.ui  # noqa: F401

    def test_application_imports_in_a_clean_process(self) -> None:
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        result = subprocess.run(
            [sys.executable, "-c", "import tubo_local.app"],
            check=False,
            capture_output=True,
            text=True,
            env=environment,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_scripts_are_executable(self) -> None:
        for path in (ROOT / "scripts").glob("*.sh"):
            with self.subTest(path=path.name):
                self.assertTrue(os.access(path, os.X_OK))

    def test_desktop_template_has_required_fields(self) -> None:
        content = (ROOT / "packaging" / "com.sockand.TuboLocal.desktop.in").read_text(
            encoding="utf-8"
        )
        self.assertIn("Type=Application", content)
        self.assertIn("Exec=@EXEC@", content)
        self.assertIn("Icon=com.sockand.TuboLocal", content)
        self.assertIn("Terminal=false", content)

    def test_application_icon_is_valid_svg(self) -> None:
        icon = ROOT / "src" / "tubo_local" / "resources" / "com.sockand.TuboLocal.svg"
        root = ElementTree.parse(icon).getroot()
        self.assertTrue(root.tag.endswith("svg"))

    def test_no_shell_execution_in_python_sources(self) -> None:
        offenders = []
        for path in (ROOT / "src").rglob("*.py"):
            if "shell=True" in path.read_text(encoding="utf-8"):
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
