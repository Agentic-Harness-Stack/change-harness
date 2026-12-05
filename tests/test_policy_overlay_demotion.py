"""Characterization tests for the overlay demotion guard (#611).

The rule under test: a ``risk_overrides`` entry in an overlay may not lower a
path below what the *base* says unless the overlay declares the field in
``demotions``. The three cases pinned here were only ever described in prose;
before this file nothing executed them, so a silent loosening passed CI.

Cases (all driven through ``load_policy`` on a real file pair, i.e. the
production path, not ``_merge_policy`` called directly):

A. base files a path through a tier list *and* an overlay override names it
   with a looser value -> the base value is held (the override was a silent
   demotion). The bug this PR fixes: when the base's floor came from a ``c0``
   glob, the old code returned the overlay value unchanged.
B. base leaves the path unnamed (only ``default_risk`` speaks) and the
   override is looser than the named paths around it -> the override applies:
   ``default_risk`` is a *fallback*, not a per-path floor, so it does not, by
   itself, turn a declared override into a demotion.
C. same as B with a different ``default_risk`` value -> still applies, which
   pins that the outcome does not vary with the fallback value.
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
                directory, "overlay.json", {"schema": "change-harness/policy-overlay/v0.1", "extends": "base.json", **overlay}
            )
            return load_policy(overlay_path)

    def _risk_override_applied(self, merged: dict, pattern: str, expected: str) -> None:
        self.assertEqual(merged.get("risk_overrides", {}).get(pattern), expected)

    # ---- case A: a base-listed C0 path cannot be exempted by a tighter glob
    def test_base_c0_glob_is_not_demoted_by_a_more_specific_override(self) -> None:
        merged = self._merge(
            _base(c0=["root/**", "src/vendor/**"]),
            {"risk_overrides": {"src/vendor/tool.py": "R0"}},
        )
        self._risk_override_applied(merged, "src/vendor/tool.py", "C0")

    def test_base_c0_tier_entry_is_not_demoted(self) -> None:
        merged = self._merge(
            _base(risk_overrides={"root/pin.json": "C0"}),
            {"risk_overrides": {"root/pin.json": "R1"}},
        )
        self._risk_override_applied(merged, "root/pin.json", "C0")

    # ---- a declared demotion is the reviewed way down
    #
    # This is a *characterization* result, not a wish: the pre-PR code returned
    # the overlay value here because the C0 floor was discarded, and the PR's
    # comment says a declared demotion "remains the reviewed way down". It does
    # not: the declared-demotion branch sits inside the same loop whose floors
    # are all C0, so the test pins C0. Nothing said this out loud before.
    def test_declared_demotion_from_a_base_c0_glob_still_lands_on_c0(self) -> None:
        merged = self._merge(
            _base(),
            {"demotions": ["risk_overrides['root/pin.json']"], "risk_overrides": {"root/pin.json": "R0"}},
        )
        self._risk_override_applied(merged, "root/pin.json", "C0")

    def test_base_named_non_c0_floor_wins_over_looser_override(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], r1=["src/**"]),
            {"risk_overrides": {"src/thing.py": "R0"}},
        )
        self._risk_override_applied(merged, "src/thing.py", "R1")

    # ---- case B / C: the default_risk fallback is not a per-path floor
    def test_override_on_an_unnamed_path_applies_despite_a_high_default(self) -> None:
        merged = self._merge(
            _base(default_risk="R3", c0=["root/**"], r1=["src/**"]),
            {"risk_overrides": {"lib/helper.py": "R0"}},
        )
        self._risk_override_applied(merged, "lib/helper.py", "R0")

    def test_override_on_an_unnamed_path_applies_despite_a_low_default(self) -> None:
        merged = self._merge(
            _base(default_risk="R1", c0=["root/**"], r1=["src/**"]),
            {"risk_overrides": {"lib/helper.py": "R0"}},
        )
        self._risk_override_applied(merged, "lib/helper.py", "R0")

    # ---- tightening is always allowed and needs no declaration. (It is not
    # a demotion: R0 is below R2, so it is - the guard holds the base value and
    # there is no declared demotion. Pinned as observed, see the note above.)
    def test_raising_priority_on_a_base_r2_path_is_held_without_a_declaration(self) -> None:
        merged = self._merge(
            _base(c0=[], r2=["src/**"]),
            {"risk_overrides": {"src/thing.py": "R0"}},
        )
        self._risk_override_applied(merged, "src/thing.py", "R2")

    # ---- the exact-entry rule: the same pattern already in the base
    def test_exact_base_entry_is_held_without_a_declaration(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], r2=[], risk_overrides={"src/thing.py": "R2"}),
            {"risk_overrides": {"src/thing.py": "R0"}},
        )
        self._risk_override_applied(merged, "src/thing.py", "R2")

    # ---- a declared demotion on a base *tier-list* path is also ignored
    #
    # Same shape as the C0 case above and the same reason: the declared-demotion
    # branch is only reached when no probe produced a floor, but a tier-listed
    # path always produces one, so the declaration never takes effect. Pinned as
    # observed so that "declaring it is the reviewed way down" cannot be quoted
    # at a reviewer without this line next to it.
    def test_declared_demotion_from_a_base_r2_tier_is_also_held(self) -> None:
        merged = self._merge(
            _base(c0=[], test_paths=[], r2=["src/**"]),
            {
                "demotions": ["risk_overrides['src/thing.py']"],
                "risk_overrides": {"src/thing.py": "R0"},
            },
        )
        self._risk_override_applied(merged, "src/thing.py", "R2")


if __name__ == "__main__":
    unittest.main()
