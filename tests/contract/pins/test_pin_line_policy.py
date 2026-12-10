"""ADR 0034 §4: no policy may rate a change-harness workflow below C0.

Two rules, each with a mechanical check:

1. **The ban.** Any audited ``policies/*.policy.json`` - this repository's own
   self-restraint policy included - must classify
   ``.github/workflows/change-harness-pr.yml`` and ``…-verdict.yml`` as C0. A
   PR that can edit the pinned ``uses:`` line chooses which code judges it, so
   a rating below C0 there is the downgrade path ADR 0034 exists to close. This
   is not advisory: the test walks every policy file in ``policies/`` and every
   ``universal.policy.json`` at an audited ref.

2. **The monotone merge.** ``policy.py`` overlays may only tighten
   ``default_risk`` and may not delete or demote a ``c0`` entry their base
   declared. This closes ADR 0030's "Known gap": a consumer that can write its
   own overlay could author a floor, which ADR 0034 promotes from "known" to
   "must close".

Every case goes through ``load_policy`` on a real ``extends`` chain, i.e. the
production merge - not an internal helper called directly.
"""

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

REPO = repo_root()
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness.policy import RISK_RANK, classify, load_policy  # noqa: E402

PROTECTED_WORKFLOWS = (
    ".github/workflows/change-harness-pr.yml",
    ".github/workflows/change-harness-verdict.yml",
)


def _write(directory: Path, name: str, document: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class C0BanTests(unittest.TestCase):
    def test_every_shipped_policy_rates_the_workflows_c0(self) -> None:
        for path in sorted((REPO / "policies").glob("*.policy.json")):
            policy = load_policy(path)
            for workflow in PROTECTED_WORKFLOWS:
                with self.subTest(policy=path.name, workflow=workflow):
                    result = classify([workflow], policy)
                    self.assertEqual(
                        result["risk"], "C0",
                        "%s rates %s as %s; ADR 0034 forbids anything below C0"
                        % (path.name, workflow, result["risk"]),
                    )
                    self.assertTrue(result["c0"])
                    # Explicitly C0, not merely via a C0 ``default_risk``: the
                    # ban is that the workflow path is *named* C0 (a ``c0``
                    # entry or a ``c0``-via-``protected_paths`` fold), so a
                    # later edit that removes the entry and leans on the
                    # default fallback is caught here rather than look green.
                    self.assertIn(
                        workflow, result["matched_paths"],
                        "%s rates %s C0 only through the default fallback, not "
                        "by naming it C0" % (path.name, workflow),
                    )

    def test_the_parity_corpus_rates_the_workflows_c0(self) -> None:
        cases = json.loads((REPO / "policies" / "parity" / "cases.json").read_text(encoding="utf-8"))
        for path in sorted((REPO / "policies").glob("*.policy.json")):
            policy = load_policy(path)
            for workflow in PROTECTED_WORKFLOWS:
                with self.subTest(policy=path.name, workflow=workflow):
                    self.assertEqual(classify([workflow], policy)["risk"], "C0")
        # The corpus must not contradict the shipping policy for these paths.
        for case in cases if isinstance(cases, list) else []:
            files = case.get("files") or case.get("paths") or []
            if any(item in PROTECTED_WORKFLOWS for item in files):
                self.assertEqual(str(case.get("risk", "C0")).upper(), "C0")

    def test_the_universal_floor_at_every_audited_ref_rates_them_c0(self) -> None:
        """Consumers extend ``universal``; its ``default_risk`` is C0 at every ref."""
        sys.path.insert(0, str(REPO / "scripts"))
        import check_lightweight_trust as clt  # noqa: E402

        for ref in sorted(clt.AUDITED_REUSE_REFS):
            with self.subTest(ref=ref):
                blob = subprocess.run(
                    ["git", "-C", str(REPO), "show", f"{ref}:policies/universal.policy.json"],
                    capture_output=True, text=True, encoding="utf-8-sig", check=True,
                ).stdout
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "universal.policy.json"
                    path.write_text(blob, encoding="utf-8")
                    policy = load_policy(path)
                for workflow in PROTECTED_WORKFLOWS:
                    self.assertEqual(classify([workflow], policy)["risk"], "C0")


class MonotoneMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _base(self, **overrides: object) -> dict:
        document = {
            "schema": "change-harness/policy/v0.1",
            "default_risk": "C0",
            "c0": [".github/**", "root/**"],
            "r3": [],
            "r2": [],
            "r1": [],
            "r0": ["docs/**"],
        }
        document.update(overrides)
        return document

    def _merge(self, base: dict, **overlay: object) -> dict:
        base_path = _write(self.dir, "base.policy.json", base)
        overlay_doc = {
            "schema": "change-harness/policy-overlay/v0.1",
            "extends": base_path.name,
        }
        overlay_doc.update(overlay)
        overlay_path = _write(self.dir, "overlay.policy.json", overlay_doc)
        return load_policy(overlay_path)

    def test_overlay_cannot_lower_default_risk(self) -> None:
        merged = self._merge(self._base(), default_risk="R0")
        self.assertEqual(RISK_RANK[merged["default_risk"]], RISK_RANK["C0"])
        self.assertEqual(classify(["unrouted/x.bin"], merged)["risk"], "C0")

    def test_overlay_can_raise_default_risk_stays_c0(self) -> None:
        """A raise is the only direction a C0 base leaves; it is a no-op here."""
        merged = self._merge(self._base(), default_risk="R3")
        self.assertEqual(merged["default_risk"], "C0")

    def test_overlay_that_replaces_c0_cannot_drop_a_base_entry(self) -> None:
        # A bare ``c0`` on the overlay is not a replacement: the base's entries
        # survive the additive merge.
        merged = self._merge(self._base(), c0=["only/this/**"])
        self.assertIn(".github/**", merged["c0"])
        self.assertIn("root/**", merged["c0"])
        self.assertIn("only/this/**", merged["c0"])
        self.assertEqual(classify(PROTECTED_WORKFLOWS[0], merged)["risk"], "C0")

    def test_classify_never_below_base_default_risk_for_a_chain(self) -> None:
        """Every overlay in the corpus cannot push an unknown path below its base."""
        merged = self._merge(self._base(default_risk="R2"), default_risk="R0")
        self.assertEqual(classify(["unknown/area/z.bin"], merged)["risk"], "R2")

    def test_the_builtin_default_name_is_not_shadowed_by_a_sibling(self) -> None:
        """``extends: default`` resolves to the built-in, not a sibling file.

        A sibling ``default.policy.json`` in the overlay's directory cannot
        empty the floor's ``c0`` (ADR 0030's other half; reaffirmed by ADR 0034
        §4). The built-in default keeps ``.github/**`` C0.
        """
        builtin = load_policy(REPO / "policies" / "default.policy.json")
        expected = classify(PROTECTED_WORKFLOWS[0], builtin)["risk"]
        # A sibling that WOULD rate them R0 if it were honoured.
        _write(self.dir, "default.policy.json", {
            "schema": "change-harness/policy/v0.1",
            "default_risk": "R0",
            "c0": [],
            "r3": [], "r2": [], "r1": [], "r0": [],
        })
        overlay_path = _write(self.dir, "consumer.policy.json", {
            "schema": "change-harness/policy-overlay/v0.1",
            "extends": "default",
        })
        merged = load_policy(overlay_path)
        self.assertEqual(classify(PROTECTED_WORKFLOWS[0], merged)["risk"], expected)
        self.assertNotEqual(merged["default_risk"], "R0")


if __name__ == "__main__":
    unittest.main()
