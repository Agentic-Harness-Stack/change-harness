from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from inspect_artifact import inspect


def evidence() -> dict:
    return {"schema": "change-harness/evidence-bundle/v0.1", "repo": "x/y"}


class InspectTests(unittest.TestCase):
    def _zip(self, entries):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "artifact.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)
        return tmp, path

    def test_valid(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", json.dumps(evidence()))])
        try:
            self.assertEqual(inspect(path)["repo"], "x/y")
        finally:
            tmp.cleanup()

    def test_traversal(self) -> None:
        tmp, path = self._zip([("../evidence-raw.json", "{}")])
        try:
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_symlink(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "artifact.zip"
        try:
            with zipfile.ZipFile(path, "w") as archive:
                info = zipfile.ZipInfo("evidence-raw.json")
                info.external_attr = (0o120777 << 16)
                archive.writestr(info, "{}")
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()

    def test_bad_schema(self) -> None:
        tmp, path = self._zip([("evidence-raw.json", "{}")])
        try:
            with self.assertRaises(SystemExit):
                inspect(path)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
