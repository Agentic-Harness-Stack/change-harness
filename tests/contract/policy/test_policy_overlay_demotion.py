"""Characterization tests for the overlay demotion guard (#611).

The rule under test: a ``risk_overrides`` entry in an overlay may not lower a
path below what the *base* says unless the overlay declares that specific
pattern in ``demotions``. #611 shipped the fix with no test at all; before this
file nothing executed these paths, so a silent loosening passed CI.

Every case goes through ``load_policy`` on a real base/overlay file pair
(``extends``), i.e. the production merge, not ``_merge_policy`` called
directly.

Cases:

A. The bug #611 fixes: base files a path as C0 through a *glob*
   (``c0: ["src/vendor/**"]``) and an overlay names it with a looser, more
   specific pattern. Before #611 the overlay value was returned unchanged;
   now the C0 floor is held.
B. Base files the path as C0 through an exact ``risk_overrides`` entry ->
   also held.
C. Base files it through an R1/R2 tier list -> held at that tier.
D. Base leaves the path unnamed: the override applies whatever
   ``default_risk`` is (pinned with R1 and R3), i.e. ``default_risk`` is a
   fallback, not a per-path floor.
E. An exact base entry is held without a declaration and released once the
   pattern is declared. The key spelling matters: ``risk_overrides[<pattern>]``
   with no quotes. (An earlier revision of this file used
   ``risk_overrides['<pattern>']`` and concluded the declaration "never takes
   effect" - that was the test's key being wrong, not the code. Both spellings
   are pinned below so the next reader does not repeat the mistake.)
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import load_policy


def _write(directory: Path, name: str, document: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _base(**overrides: object) -> dict:
    document = {
        "schema": "change-harness/policy/v0.1",
        "default_risk": "R3",
        "c0": ["root/**"],
        "r3": [],
        "r2": [],
        "r1": [],
        "r0": [],
        "test_paths": ["test/**"],
        "risk_overrides": {},
    }
    document.update(overrides)
    return document


class OverlayDemotionGuardTests(unittest.TestCase):
    """Uses a real extends chain so ``load_policy`` runs the merge."""
    def _merge(self, base: dict, overlay: dict) -> dict:
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            _write(directory, "base.json", base)
            overlay_path = _write(
                directory,
                "overlay.json",
                {"schema": "change-harness/policy-overlay/v0.1", "extends": "base.json", **overlay},
            )
            return load_policy(overlay_path)

    def _applied(self, merged: dict, pattern: str, expected: str) -> None:
        self.assertEqual(merged.get("risk_overrides", {}).get(pattern), expected)

    # ---- A: a base-listed C0 glob floor survives a more specific override
    def test_base_c0_glob_is_not_demoted_by_a_more_specific_override(self) -> None:
        merged = self._merge(
            _base(c0=["root/**", "src/vendor/**"]),
            {"risk_overrides": {"src/vendor/tool.py": "R0"}},
        )
        self._applied(merged, "src/vendor/tool.py", "C0")

    def test_base_c0_glob_with_a_raise_still_holds_c0(self) -> None:
        """The complement of the demotion case: even a *raise* over a listed C0
        is not a silent exemption.

        A listed C0 is the base's statement that the path needs a root
        approval; an override that moves it to R3 (a tighter risk label) still
        bypasses that statement, so it is held until declared. Without this
        direction the new file's A-section only observed the R0 demotion, and
        a mutation that pinned *every* override to C0 (`if True`) stayed green
        here - it was caught only by the older `test_policy_demotion_guard`.
        """
        merged = self._merge(
            _base(c0=["root/**", "src/vendor/**"]),
            {"risk_overrides": {"src/vendor/tool.py": "R3"}},
        )
        self._applied(merged, "src/vendor/tool.py", "C0")

    def test_a_default_c0_base_still_lets_a_raise_apply(self) -> None:
        """A path reached only by the ``default_risk`` C0 fallback is not a
        listed statement, so tightening it to R3 must apply.

        An override cannot itself produce C0 (values are R0-R3), so a raise
        over the default is never a loosening. This is the exact regression a
        mutation that pinned every C0-floored override back to C0 (the shipped
        ``default_risk`` is C0) would reintroduce, and it must be caught
        without relying on the older ``test_policy_demotion_guard`` file.
        """
        merged = self._merge(
            _base(default_risk="C0", c0=["root/**"]),
            {"risk_overrides": {"vendor3/tool.py": "R3"}},
        )
        self._applied(merged, "vendor3/tool.py", "R3")

    def test_declaring_the_pattern_still_releases_a_c0_glob_floor(self) -> None:
        """Subtest, not a wish: a declared pattern drops even a C0 glob floor.

        So the guard is "silence holds the line", not "C0 is unreachable".
        Both halves matter to a root reviewer deciding what the guard buys.
        """
        merged = self._merge(
            _base(c0=["root/**", "src/vendor/**"]),
            {
                "demotions": ["risk_overrides[src/vendor/tool.py]"],
                "risk_overrides": {"src/vendor/tool.py": "R0"},
            },
        )
        self._applied(merged, "src/vendor/tool.py", "R0")

    # ---- B / C: exact entries and tier lists
    def test_base_c0_tier_entry_is_not_demoted(self) -> None:
        merged = self._merge(
            _base(risk_overrides={"root/pin.json": "C0"}),
            {"risk_overrides": {"root/pin.json": "R1"}},
        )
        self._applied(merged, "root/pin.json", "C0")

    def test_base_named_non_c0_floor_wins_over_looser_override(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], r1=["src/**"]),
            {"risk_overrides": {"src/thing.py": "R0"}},
        )
        self._applied(merged, "src/thing.py", "R1")

    # ---- the declared-demotion key: bare pattern, no quotes
    def test_exact_base_entry_is_held_without_a_declaration(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], risk_overrides={"root/pin.json": "C0"}),
            {"risk_overrides": {"root/pin.json": "R0"}},
        )
        self._applied(merged, "root/pin.json", "C0")

    def test_exact_base_entry_is_released_by_the_bare_pattern_key(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], risk_overrides={"root/pin.json": "C0"}),
            {
                "demotions": ["risk_overrides[root/pin.json]"],
                "risk_overrides": {"root/pin.json": "R0"},
            },
        )
        self._applied(merged, "root/pin.json", "R0")

    def test_quoted_pattern_key_does_not_declare_the_demotion(self) -> None:
        """``risk_overrides['x']`` is not the key the merge compares against.

        Pinned because it cost a reviewer round: the quoted form silently does
        nothing, and the natural reading of the code suggests it should work.
        """
        merged = self._merge(
            _base(c0=[], test_paths=[], risk_overrides={"root/pin.json": "C0"}),
            {
                "demotions": ["risk_overrides['root/pin.json']"],
                "risk_overrides": {"root/pin.json": "R0"},
            },
        )
        self._applied(merged, "root/pin.json", "C0")

    # ---- D: default_risk is a per-path floor for unnamed paths
    #
    # This is the fail-closed half of the guard, and #611's first revision
    # broke it: `_floor_risk` returned `None` for a path the base never names,
    # and the caller skipped every such probe, so an overlay could drop an
    # unnamed path to R0 with no declaration. Pinned in both directions here -
    # held at `default_risk` when undeclared, released when declared - so the
    # fallback cannot be quietly dropped again.
    def test_override_on_an_unnamed_path_is_held_at_a_high_default(self) -> None:
        merged = self._merge(
            _base(default_risk="R3", c0=["root/**"], r1=["src/**"]),
            {"risk_overrides": {"lib/helper.py": "R0"}},
        )
        self._applied(merged, "lib/helper.py", "R3")

    def test_override_on_an_unnamed_path_is_held_at_a_low_default(self) -> None:
        merged = self._merge(
            _base(default_risk="R1", c0=["root/**"], r1=["src/**"]),
            {"risk_overrides": {"lib/helper.py": "R0"}},
        )
        self._applied(merged, "lib/helper.py", "R1")

    def test_unnamed_path_is_released_when_the_pattern_is_declared(self) -> None:
        merged = self._merge(
            _base(default_risk="R3", c0=["root/**"], r1=["src/**"]),
            {
                "demotions": ["risk_overrides[lib/helper.py]"],
                "risk_overrides": {"lib/helper.py": "R0"},
            },
        )
        self._applied(merged, "lib/helper.py", "R0")


class MultiLayerChainTests(unittest.TestCase):
    """`extends` chains re-merge each child through `_merge_policy({}, child)`.

    That empty base is how the loader folds an already-merged layer into its
    parent. It is not a policy and names nothing, so it must not re-floor the
    entries the child already settled - otherwise every override inherited two
    layers down is pinned at C0 and an overlay chain can never loosen at all.
    Caught in review round 3 as a regression from the C0 hold added in round 1.
    """

    def _chain(self, mid: dict, top: dict) -> dict:
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            base = {
                "schema": "change-harness/policy/v0.1",
                "default_risk": "R2",
                "c0": ["root/**"],
                "r3": [],
                "r2": [],
                "r1": [],
                "r0": [],
                "test_paths": [],
                "risk_overrides": {},
            }
            _write(directory, "base.json", base)
            _write(directory, "mid.json", {"schema": "change-harness/policy-overlay/v0.1",
                                           "extends": "base.json", **mid})
            _write(directory, "top.json", {"schema": "change-harness/policy-overlay/v0.1",
                                           "extends": "mid.json", **top})
            return load_policy(directory / "top.json")

    def test_an_override_inherited_through_a_chain_keeps_its_value(self) -> None:
        merged = self._chain(
            {"risk_overrides": {"src/a.py": "R2"}},
            {"risk_overrides": {"src/b.py": "R2"}},
        )
        self.assertEqual(merged["risk_overrides"].get("src/a.py"), "R2")
        self.assertEqual(merged["risk_overrides"].get("src/b.py"), "R2")

    def test_a_chain_override_demotion_is_still_held(self) -> None:
        merged = self._chain(
            {"risk_overrides": {"src/a.py": "R2"}},
            {"risk_overrides": {"src/a.py": "R0"}},
        )
        self.assertEqual(merged["risk_overrides"].get("src/a.py"), "R2")


if __name__ == "__main__":

    unittest.main()