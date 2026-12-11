from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = repo_root() / "scripts" / "attach_oidc.py"


class AttachOidcTests(unittest.TestCase):
    def test_attaches_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "in.json"
            target = Path(tmp) / "out.json"
            token = Path(tmp) / "token"
            source.write_text(
                json.dumps({"schema": "change-harness/evidence-bundle/v0.1", "ci_oidc": {"issuer": "x"}}),
                encoding="utf-8",
            )
            token.write_text("header.payload.signature", encoding="utf-8")
            subprocess.run(
                [sys.executable, str(SCRIPT), "--in", str(source), "--out", str(target), "--token-file", str(token)],
                check=True,
            )
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["ci_oidc"]["token"], "header.payload.signature")


if __name__ == "__main__":
    unittest.main()
