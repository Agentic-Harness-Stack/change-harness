"""ADR 0034: the pin-line record, and every refusal that makes it bounded.

The claim this file tests is narrow and load-bearing: a pin move is only legal
when it is a *reviewed value* - ``from -> to``, a reason from a closed enum, an
audited establishment record, and an audited ``to`` - applied by the recorded
principal. Every refusal below is a deletion target: remove the guard it names
and the test goes red (mutations of each guard are listed in the PR body).

Structure:

* :class:`RecordShapeTests` - the record's own shape, one violation per case,
  each driving a single guard in ``pin_lines.record_errors``.
* :class:`ApplyTests` - ``ch pin apply`` / ``pin.apply_record``: the refusals
  the ADR enumerates for the CLI (wrong from, unaudited to, to==from, reason
  outside the enum, missing establishment digest, actor mismatch) and the happy
  path that actually rewrites the two ``uses:`` lines.
* :class:`NoEstablishmentTests` - a consumer without an establishment record
  cannot construct any passing record, for every reason in the enum.
* :class:`ReasonEnumTests` - the enum is not free text: a member without an
  implementation fails closed.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.root import pin_lines
from change_harness.root.pin import PINNED_WORKFLOWS, apply_record

FROM = "4e1536cb0d0875b5a6c50c3033e0bb836817bd68"
TO = "260fe9effa16346061df520c8f0eff14bcfc5a04"
OTHER = "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2"
EST = "sha256:" + "ab" * 32
AUDITED_REFS = frozenset({FROM, TO, OTHER})
AUDITED_EST = frozenset({EST})


def a_record(**overrides: object) -> dict:
    record = {
        "schema": pin_lines.PIN_LINE_SCHEMA,
        "slug": "agentic-harness-stack__zeren",
        "deployment": "Agentic-Harness-Stack/LegacyPilot",
        "from": FROM,
        "to": TO,
        "reason": "root-establishment-attested",
        "establishment_record": EST,
        "applied_by": "the-owner",
    }
    record.update(overrides)
    return record


def _errors(record: object) -> list[str]:
    return pin_lines.record_errors(
        record,
        slug="agentic-harness-stack__zeren",
        deployment="Agentic-Harness-Stack/LegacyPilot",
        audited_refs=AUDITED_REFS,
        audited_establishment=AUDITED_EST,
    )


class RecordShapeTests(unittest.TestCase):
    def test_a_complete_record_has_no_errors(self) -> None:
        self.assertEqual(_errors(a_record()), [])

    def test_wrong_schema_is_refused(self) -> None:
        self.assertTrue(any("schema" in e for e in _errors(a_record(schema="x/v9"))))

    def test_missing_deployment_is_refused(self) -> None:
        self.assertTrue(any("deployment" in e for e in _errors(a_record(deployment=""))))

    def test_deployment_mismatch_is_refused(self) -> None:
        self.assertTrue(
            any("deployment" in e for e in _errors(a_record(deployment="someone/else")))
        )

    def test_slug_mismatch_is_refused(self) -> None:
        self.assertTrue(any("slug" in e for e in _errors(a_record(slug="other__repo"))))

    def test_a_malformed_from_is_refused(self) -> None:
        self.assertTrue(any("`from`" in e for e in _errors(a_record(**{"from": "abc"}))))

    def test_a_malformed_to_is_refused(self) -> None:
        errors = _errors(a_record(to="HEAD"))
        self.assertTrue(any("`to`" in e for e in errors), errors)

    def test_to_equals_from_is_not_a_move(self) -> None:
        errors = _errors(a_record(to=FROM))
        self.assertTrue(any("equals" in e for e in errors), errors)

    def test_an_unaudited_to_is_refused(self) -> None:
        """ADR 0030 floor not inverted: `to` must be a reviewed commit."""
        rogue = "f" * 40
        errors = _errors(a_record(to=rogue))
        self.assertTrue(any("not an audited harness commit" in e for e in errors), errors)

    def test_a_reason_outside_the_enum_is_refused(self) -> None:
        errors = _errors(a_record(reason="because-i-say-so"))
        self.assertTrue(any("reason" in e for e in errors), errors)

    def test_a_missing_establishment_digest_is_refused(self) -> None:
        errors = _errors(a_record(establishment_record=""))
        self.assertTrue(any("establishment_record" in e for e in errors), errors)

    def test_an_unaudited_establishment_digest_is_refused(self) -> None:
        unvetted = "sha256:" + "cd" * 32
        errors = _errors(a_record(establishment_record=unvetted))
        self.assertTrue(
            any("establishment record" in e and "not audited" in e for e in errors), errors
        )

    def test_missing_applied_by_is_refused(self) -> None:
        self.assertTrue(any("applied_by" in e for e in _errors(a_record(applied_by=""))))


class ApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "root").mkdir()
        for relative in PINNED_WORKFLOWS:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "jobs:\n"
                "  verdict:\n"
                "    uses: Agentic-Harness-Stack/change-harness/"
                + relative.split("/")[-1]
                + "@" + FROM + "\n",
                encoding="utf-8",
            )
        (self.root / "root" / "lightweight-policy.json").write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1"}), encoding="utf-8"
        )

    def _apply(self, record: object, **overrides: object):
        params = dict(actor="the-owner", audited_refs=AUDITED_REFS,
                      audited_establishment=AUDITED_EST,
                      slug="agentic-harness-stack__zeren")
        params.update(overrides)
        return apply_record(self.root, record, **params)

    def _pinned(self) -> set[str]:
        pins: set[str] = set()
        for relative in PINNED_WORKFLOWS:
            text = (self.root / relative).read_text(encoding="utf-8")
            for line in text.splitlines():
                if "@" in line and "uses:" in line:
                    pins.add(line.rsplit("@", 1)[1].strip())
        return pins

    def test_happy_path_moves_both_pins_and_writes_the_marker(self) -> None:
        result = self._apply(a_record())
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(self._pinned(), {TO})
        self.assertEqual(result.pin, TO)
        marker = json.loads(
            (self.root / "root" / "lightweight-policy.json").read_text(encoding="utf-8")
        )
        self.assertEqual(marker["pin_line"], result.record_digest)

    def test_wrong_from_is_refused(self) -> None:
        """The tree pins TO; a record asking to move FROM->OTHER must refuse."""
        self.assertTrue(self._apply(a_record()).ok)  # now the tree pins TO
        # A second record whose `from` is the original FROM is stale.
        result = self._apply(a_record(to=OTHER))
        self.assertFalse(result.ok)
        self.assertTrue(any("currently pins" in e for e in result.errors), result.errors)

    def test_unaudited_to_is_refused(self) -> None:
        result = self._apply(a_record(to=OTHER), audited_refs=frozenset({FROM, TO}))
        self.assertFalse(result.ok)
        self.assertTrue(any("not an audited harness commit" in e for e in result.errors))

    def test_to_equal_to_from_is_refused(self) -> None:
        result = self._apply(a_record(to=FROM))
        self.assertFalse(result.ok)
        self.assertTrue(any("equals" in e for e in result.errors), result.errors)

    def test_reason_outside_the_enum_is_refused(self) -> None:
        result = self._apply(a_record(reason="maintenance"))
        self.assertFalse(result.ok)
        self.assertTrue(any("reason" in e for e in result.errors), result.errors)

    def test_missing_establishment_digest_is_refused(self) -> None:
        result = self._apply(a_record(establishment_record=""))
        self.assertFalse(result.ok)
        self.assertTrue(any("establishment_record" in e for e in result.errors))

    def test_actor_that_is_not_applied_by_is_refused(self) -> None:
        result = self._apply(a_record(), actor="some-bot")
        self.assertFalse(result.ok)
        self.assertTrue(any("applied_by" in e for e in result.errors), result.errors)

    def test_a_refusal_writes_nothing(self) -> None:
        before = {
            relative: (self.root / relative).read_text(encoding="utf-8")
            for relative in PINNED_WORKFLOWS
        }
        result = self._apply(a_record(), actor="some-bot")
        self.assertFalse(result.ok)
        for relative, text in before.items():
            self.assertEqual((self.root / relative).read_text(encoding="utf-8"), text)

    def test_dry_run_computes_but_does_not_write(self) -> None:
        result = self._apply(a_record(), dry_run=True)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(self._pinned(), {FROM})
        self.assertIn(PINNED_WORKFLOWS[0], result.writes)


class NoEstablishmentTests(unittest.TestCase):
    def test_no_reason_can_admit_without_an_establishment_record(self) -> None:
        """ADR 0034: a consumer without an establishment record has no path.

        For every reason the enum names, a record built without a recorded
        establishment is refused by :func:`cannot_construct_errors`.
        """
        self.assertTrue(pin_lines.PIN_LINE_REASONS)  # the loop must not be empty
        for reason in sorted(pin_lines.PIN_LINE_REASONS):
            with self.subTest(reason=reason):
                record = a_record(reason=reason, establishment_record="")
                errors = pin_lines.cannot_construct_errors(
                    record, has_establishment_record=False,
                    slug="agentic-harness-stack__zeren",
                    deployment="Agentic-Harness-Stack/LegacyPilot",
                )
                self.assertTrue(errors, "a reason admitted with no establishment record")

    def test_an_unaudited_digest_is_refused_even_with_a_record(self) -> None:
        record = a_record(establishment_record="sha256:" + "00" * 32)
        errors = pin_lines.cannot_construct_errors(
            record, has_establishment_record=True,
            slug="agentic-harness-stack__zeren",
            deployment="Agentic-Harness-Stack/LegacyPilot",
        )
        self.assertTrue(any("not audited" in e for e in errors), errors)


class ReasonEnumTests(unittest.TestCase):
    def test_an_implemented_reason_cannot_fail_on_the_unimplemented_branch(self) -> None:
        """The enum today has an implementation for every member."""
        for reason in pin_lines.PIN_LINE_REASONS:
            with self.subTest(reason=reason):
                record = a_record(reason=reason)
                errors = pin_lines.cannot_construct_errors(
                    record, has_establishment_record=True,
                    slug="agentic-harness-stack__zeren",
                    deployment="Agentic-Harness-Stack/LegacyPilot",
                )
                self.assertFalse(any("no implementation" in e for e in errors), errors)

    def test_the_enum_is_exactly_the_implemented_reason(self) -> None:
        self.assertEqual(pin_lines.PIN_LINE_REASONS, frozenset({"root-establishment-attested"}))


if __name__ == "__main__":
    unittest.main()
