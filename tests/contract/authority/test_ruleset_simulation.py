"""G1 simulation: validate a ruleset fixture or an explicit live export.

The default fixture is simulated and never satisfies the live G1 gate. Set
CHANGE_HARNESS_RULESET_JSON to a ruleset JSON export to check that export with
the same assertions; the result remains a config check, not proof that GitHub
enforced it.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
FIXTURE = REPO / "tests" / "fixtures" / "github" / "ruleset-v0.2-simulated.json"
REQUIRED = {
    "test",
    "test-311",
    "ledger-integrity",
    "quality",
    "node-gate",
    "service-authority",
    "promotion-check",
}


class RulesetSimulationTests(unittest.TestCase):
    def load_document(self) -> dict:
        path = os.environ.get("CHANGE_HARNESS_RULESET_JSON")
        if path:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_required_checks_are_covered(self) -> None:
        document = self.load_document()
        checks = {item["context"] for item in document["required_status_checks"]}
        self.assertTrue(REQUIRED <= checks, REQUIRED - checks)

    def test_no_always_bypass_and_merge_queue_enabled(self) -> None:
        document = self.load_document()
        self.assertFalse(document["bypass_actors"])
        self.assertTrue(document["merge_queue"])

    def test_fixture_is_explicitly_simulated(self) -> None:
        if os.environ.get("CHANGE_HARNESS_RULESET_JSON"):
            self.skipTest("validating an explicit live export")
        document = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertIn("simulated", document["name"])
