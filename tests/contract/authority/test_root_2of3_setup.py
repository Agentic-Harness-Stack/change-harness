from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "root_2of3_setup.py"


def _load():
    spec = importlib.util.spec_from_file_location("_root_2of3_setup_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Root2of3SetupTests(unittest.TestCase):
    def test_dry_run_does_not_write_keys_or_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            keys = Path(raw) / ".." / (Path(raw).name + "-keys")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(
                    _load().main(
                        [
                            "--repo",
                            str(repo),
                            "--key-dir",
                            str(keys),
                            "--trustee",
                            "alice",
                            "--trustee",
                            "bob",
                            "--trustee",
                            "carol",
                            "--dry-run",
                        ]
                    ),
                    0,
                )
            text = out.getvalue()
            self.assertIn("root/trustees.alice.pub", text)
            self.assertIn("dry run: no key generated", text)
            self.assertFalse((repo / "root/trustees.2of3.yaml").exists())
            self.assertFalse(keys.exists())

    def test_candidate_shape_has_three_distinct_public_files(self) -> None:
        module = _load()
        document = module._build_document(
            ["trustees.a.pub", "trustees.b.pub", "trustees.c.pub"],
            ["aa", "bb", "cc"],
            ["root-a", "root-b", "root-c"],
            ["alice", "bob", "carol"],
        )
        self.assertEqual(document["threshold"], 2)
        files = [entry["public_key_file"] for entry in document["trustees"]]
        self.assertEqual(len(files), 3)
        self.assertEqual(len(set(files)), 3)
        self.assertEqual(len({entry["fingerprint"] for entry in document["trustees"]}), 3)


if __name__ == "__main__":
    unittest.main()
