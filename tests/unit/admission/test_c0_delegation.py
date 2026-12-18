"""The legacy c0_delegation/standing-grant C0 route is removed.

R3 standing grants remain a separate R3 facility. A C0 policy must not load a
standing-grant branch; the target per-change C0 approval path is opt-in through
``c0_approval`` only.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import PolicyError, load_policy
from change_harness.verification.root_approval import RootApprovalError, load_policy_from_path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()


def _policy(**overrides: object) -> dict[str, object]:
    policy: dict[str, object] = {
        "schema": "change-harness/policy/v0.1",
        "profile": "test",
        "c0": ["docs/design/**", "templates/hosts/**"],
        "r3": [],
        "r2": [],
        "r1": [],
        "r0": ["**/*.md"],
        "default_risk": "R1",
    }
    policy.update(overrides)
    return policy


class C0DelegationRemovedTests(unittest.TestCase):
    def _write(self, directory: Path, name: str, document: dict[str, object]) -> Path:
        path = directory / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_policy_loader_rejects_c0_delegation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), "bad.policy.json", _policy(c0_delegation={}))
            with self.assertRaisesRegex(PolicyError, "c0_delegation is forbidden"):
                load_policy(path)

    def test_overlay_cannot_add_c0_delegation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.policy.json", _policy())
            overlay = {
                "schema": "change-harness/policy-overlay/v0.1",
                "extends": "base.policy.json",
                "c0_delegation": {"grant": {}},
            }
            path = self._write(root, "overlay.policy.json", overlay)
            with self.assertRaisesRegex(PolicyError, "c0_delegation is forbidden"):
                load_policy(path)

    def test_root_approval_loader_surfaces_policy_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), "bad.policy.json", _policy(c0_delegation={}))
            with self.assertRaisesRegex(RootApprovalError, "c0_delegation is forbidden"):
                load_policy_from_path(path)

    def test_verifier_has_no_legacy_delegation_branch(self) -> None:
        source = (REPO / "src/change_harness/verification/verify.py").read_text(encoding="utf-8")
        self.assertNotIn("_c0_delegation_errors", source)
        self.assertNotIn("C0 delegation has no standing grant", source)
        self.assertIn("C0 delegation is forbidden", source)

    def test_shipped_policies_do_not_declare_c0_delegation(self) -> None:
        for path in sorted((REPO / "policies").glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("c0_delegation", data, path.name)

    def test_policy_loader_rejects_c0_approval_thresholds_below_two(self) -> None:
        for key in ("root_threshold", "seat_threshold"):
            for value in (1, 0, True, "2"):
                with self.subTest(key=key, value=value), tempfile.TemporaryDirectory() as tmp:
                    path = self._write(
                        Path(tmp),
                        "bad.policy.json",
                        _policy(c0_approval={"root_threshold": 2, "seat_threshold": 2, key: value}),
                    )
                    with self.assertRaisesRegex(PolicyError, f"c0_approval {key}"):
                        load_policy(path)


if __name__ == "__main__":
    unittest.main()
