"""Test file names describe behaviour, never a tracker id or an internal round.

A test module name is read by everyone who opens the repository, including
people who were never inside the process that produced it. ``test_587_...``
names an issue that only the tracker still knows; ``test_coo_r109_...`` names
an internal working round that was never a concept in this repository. Both
are unreadable outside the process, and a repository that is meant to be used
by people outside the process cannot afford them.

What this guard refuses:

* ``test_<digits>_<anything>.py`` -- a tracker number used as the topic.
* ``test_..._r<digits>_...`` and ``test_r<digits>_...`` -- an internal round
  number used as the topic.
* ``test_coo_...`` -- an internal role name used as the topic.

What this guard allows, and why: ``R1`` and ``R3`` are behaviour grades that
this repository defines and exposes (the R1 canary readiness doctor, the R3
authentication surface). They are vocabulary a reader can look up in this
repository, not a pointer into a tracker. The distinction is whether the token
means something *here*; a round number never does.

This is a static check over file names. It cannot tell a good name from a bad
one, only that a tracker id and an internal round are not being used as the
name.
"""

import re
import sys
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import TESTS_ROOT
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import TESTS_ROOT

TESTS = TESTS_ROOT

#: Names a reader can resolve inside this repository. ``r1`` and ``r3`` are
#: behaviour grades; everything else in the protected set is ordinary English.
ALLOWED_GRADE_TOKENS = frozenset({"r1", "r3"})

#: ``test_587_x`` -- a tracker number standing in for a topic.
_TRACKER_PREFIX = re.compile(r"^test_(\d+)_")

#: ``test_anything_r109_more`` -- an internal round number inside the name.
_ROUND_INFIX = re.compile(r"_r(\d+)(?:_|$)")

#: ``test_r109_anything`` -- an internal round number leading the name.
_ROUND_PREFIX = re.compile(r"^test_r(\d+)_")

#: ``test_coo_x`` -- an internal role name standing in for a topic.
_ROLE_PREFIX = re.compile(r"^test_coo_")


def name_offence(filename: str) -> str | None:
    """Return why *filename* is an unreadable test name, or ``None``."""

    stem = filename[:-3] if filename.endswith(".py") else filename
    lowered = stem.lower()

    match = _TRACKER_PREFIX.match(lowered)
    if match:
        return (
            f"{filename}: names tracker item {match.group(1)}; describe the "
            "behaviour the test pins instead of the issue that reported it"
        )

    if _ROLE_PREFIX.match(lowered):
        return (
            f"{filename}: names an internal role; describe the behaviour the "
            "test pins instead of the person who asked for it"
        )

    for pattern, where in ((_ROUND_PREFIX, "leads with"), (_ROUND_INFIX, "contains")):
        match = pattern.search(lowered)
        if not match:
            continue
        token = "r" + match.group(1)
        if token in ALLOWED_GRADE_TOKENS:
            continue
        return (
            f"{filename}: {where} internal round {token}; describe the "
            "behaviour the test pins instead of the round that wrote it"
        )

    return None


class TestTestNamesAreReadable(unittest.TestCase):
    def test_no_test_module_names_a_tracker_item_or_a_round(self) -> None:
        offences = []
        for path in sorted(TESTS.rglob("test_*.py")):
            reason = name_offence(path.name)
            if reason:
                offences.append(reason)

        self.assertEqual(
            [],
            offences,
            "test module names must describe behaviour:\n  " + "\n  ".join(offences),
        )

    def test_the_guard_actually_refuses(self) -> None:
        """A guard that cannot fail is not a guard."""

        refused = [
            "test_587_sigstore_digest.py",
            "test_599_root_evidence_wiring.py",
            "test_coo_r109_seal_mutation.py",
            "test_r109_pin_outgoing_key.py",
            "test_r111_uncovered_refusals.py",
        ]
        for name in refused:
            self.assertIsNotNone(name_offence(name), f"{name} should be refused")

    def test_the_guard_admits_the_repositorys_own_vocabulary(self) -> None:
        admitted = [
            "test_r1_doctor.py",
            "test_r3_seats.py",
            "test_ui_r3.py",
            "test_seal_binds_policy_digest.py",
            "test_pin_uses_outgoing_key.py",
        ]
        for name in admitted:
            self.assertIsNone(name_offence(name), f"{name} should be admitted")


if __name__ == "__main__":
    sys.exit(unittest.main())
