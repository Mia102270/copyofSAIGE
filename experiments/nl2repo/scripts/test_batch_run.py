from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from batch_run import grading_copy_ignore


class GradingCopyTests(unittest.TestCase):
    def test_excludes_runner_and_disposable_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            tmp_path = Path(temporary)
            source = tmp_path / "workspace"
            destination = tmp_path / "copied"
            keep = (
                "src/package/__init__.py",
                "pkg/build/module.py",
                "tests/test_api.py",
            )
            discard = (
                ".mails/root/packaging/venv/Lib/site-packages/dependency.py",
                ".venv/Lib/site-packages/dependency.py",
                "venv/Lib/site-packages/dependency.py",
                "build/lib/package/__init__.py",
                "dist/package.whl",
                "src/package/__pycache__/module.pyc",
                "src/package.egg-info/PKG-INFO",
            )
            for relative in (*keep, *discard):
                target = source / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(relative, encoding="utf-8")

            shutil.copytree(source, destination, ignore=grading_copy_ignore(source))

            for relative in keep:
                self.assertTrue((destination / relative).is_file())
            for relative in discard:
                self.assertFalse((destination / relative).exists())


if __name__ == "__main__":
    unittest.main()
