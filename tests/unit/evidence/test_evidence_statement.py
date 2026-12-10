from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "evidence_statement.py"
BUNDLE = REPO_ROOT / "examples" / "offline-receipt" / "evidence.bundle.json"


def load_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("evidence_statement_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


class EvidenceStatementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_statement_from_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "statement.json"
            code = self.module.main(["--bundle", str(BUNDLE), "--out", str(out)])
            statement = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(statement["_type"], "https://in-toto.io/Statement/v1")
        self.assertEqual(statement["predicateType"], "https://changeharness.dev/evidence/v0.1")
        self.assertFalse(statement["predicate"]["authorizes_merge"])
        self.assertIn("sha256", statement["subject"][0]["digest"])

    def test_digest_only(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.module.main(["--bundle", str(BUNDLE), "--digest"])
        self.assertEqual(code, 0)
        self.assertRegex(stdout.getvalue().strip(), r"^sha256:[0-9a-f]{64}$")

    def test_invalid_bundle_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"schema": "wrong"}', encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.module.main(["--bundle", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("schema", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
