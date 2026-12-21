"""ADR 0034 §2B: the gate refuses a ``pin_line`` pointer to an unaudited record.

``scripts/check_lightweight_trust.evaluate_policy`` reads ``pin_line`` from the
consumer's signed lightweight policy and:
* allows its absence;
* refuses a malformed / unaudited digest;
* refuses a pointer to a record that is not present in the tree under check;
* refuses a present record whose shape is wrong.

Each case drives one branch. Removing the branch flips the matching test red.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "check_lightweight_trust.py"
SRC = REPO / "src"
for extra in (str(SRC), str(REPO / "scripts")):
    if extra not in sys.path:
        sys.path.insert(0, extra)


def load_module():
    spec = importlib.util.spec_from_file_location("clt_pin_line_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


FROM = "4e1536cb0d0875b5a6c50c3033e0bb836817bd68"
TO = "260fe9effa16346061df520c8f0eff14bcfc5a04"
EST = "sha256:7b7bb8baa214f7ec6b359e715cb80fa4403fe6e5aaf208847f83e79a4643888d"


def a_record(digest_hint: str = "") -> dict:
    return {
        "schema": "change-harness/pin-line/v0.1",
        "slug": "agentic-harness-stack__legacypilot",
        "deployment": "Agentic-Harness-Stack/LegacyPilot",
        "from": FROM,
        "to": TO,
        "reason": "root-establishment-attested",
        "establishment_record": EST,
        "applied_by": "the-owner",
    }


class PinLineGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _put_record(self, record: dict) -> str:
        directory = self.root / "establishments"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "Agentic-Harness-Stack__LegacyPilot.pin.json"
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return self.module.pin_lines_mod.sha256_digest(path.read_bytes())

    def test_absent_pointer_is_allowed(self) -> None:
        self.assertEqual(self.module._validate_pin_line(self.root, {}), [])

    def test_malformed_pointer_is_refused(self) -> None:
        errors = self.module._validate_pin_line(self.root, {"pin_line": "not-a-digest"})
        self.assertTrue(errors)

    def test_unaudited_pointer_is_refused(self) -> None:
        digest = self._put_record(a_record())
        # Not in the compiled AUDITED_PIN_LINES (empty today) -> refused.
        self.assertNotIn(digest, self.module.AUDITED_PIN_LINES)
        errors = self.module._validate_pin_line(self.root, {"pin_line": digest})
        self.assertTrue(any("AUDITED_PIN_LINES" in e for e in errors), errors)

    def test_an_audited_pointer_to_a_present_record_passes(self) -> None:
        digest = self._put_record(a_record())
        # Drive the branch by substituting one-member audited sets for this call
        # only; both module literals stay empty under the v0.1 quarantine.
        original_lines = self.module.AUDITED_PIN_LINES
        original_establishments = self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS
        self.module.AUDITED_PIN_LINES = frozenset({digest})
        self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS = frozenset({EST})
        try:
            errors = self.module._validate_pin_line(self.root, {"pin_line": digest})
        finally:
            self.module.AUDITED_PIN_LINES = original_lines
            self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS = original_establishments
        self.assertEqual(errors, [], errors)

    def test_an_audited_pointer_to_an_absent_record_is_refused(self) -> None:
        digest = "sha256:" + "ef" * 32
        original = self.module.AUDITED_PIN_LINES
        self.module.AUDITED_PIN_LINES = frozenset({digest})
        try:
            errors = self.module._validate_pin_line(self.root, {"pin_line": digest})
        finally:
            self.module.AUDITED_PIN_LINES = original
        self.assertTrue(any("no establishments/" in e for e in errors), errors)

    def test_an_audited_pointer_to_a_wrong_shape_record_is_refused(self) -> None:
        bad = a_record()
        bad["to"] = "f" * 40  # unaudited target
        digest = self._put_record(bad)
        original_lines = self.module.AUDITED_PIN_LINES
        original_establishments = self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS
        self.module.AUDITED_PIN_LINES = frozenset({digest})
        self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS = frozenset({EST})
        try:
            errors = self.module._validate_pin_line(self.root, {"pin_line": digest})
        finally:
            self.module.AUDITED_PIN_LINES = original_lines
            self.module.pin_lines_mod.AUDITED_ESTABLISHMENT_REFS = original_establishments
        self.assertTrue(any("audited harness commit" in e for e in errors), errors)

    def test_a_consumer_without_a_record_carries_no_pointer(self) -> None:
        self.assertEqual(self.module._validate_pin_line(self.root, {"pin_line": None}), [])


if __name__ == "__main__":
    unittest.main()
