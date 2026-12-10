"""Gate code must not carry another deployment's identity.

ADR 0007 makes App ids, installation ids, and trustee names per deployment. A
gate script that hardcodes them either verifies the wrong App or inherits trust
from a deployment it does not belong to.

``scripts/doctor.py`` is the exemption: it owns the token list it checks for.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import re
import unittest
from pathlib import Path

REPO = repo_root()
SCAN_DIRS = ("scripts", "src", "gate")
SUFFIXES = {".py", ".mjs", ".ps1"}
EXEMPT = {"scripts/doctor.py"}
FORBIDDEN = ("5871655", "5875157", "184585264", "184683283", "ralf003")


class GateIdentityTests(unittest.TestCase):
    def test_gate_code_carries_no_deployment_identity(self) -> None:
        offenders: list[str] = []
        for directory in SCAN_DIRS:
            for path in sorted((REPO / directory).rglob("*")):
                if not path.is_file() or path.suffix not in SUFFIXES:
                    continue
                relative = path.relative_to(REPO).as_posix()
                if relative in EXEMPT:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for token in FORBIDDEN:
                    if re.search(rf"(?<![\w-]){re.escape(token)}(?![\w-])", text):
                        offenders.append(f"{relative}: {token}")
        self.assertEqual(offenders, [], "deployment identity in gate code: " + "; ".join(offenders))


if __name__ == "__main__":
    unittest.main()
