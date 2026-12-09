"""Tests for the advisory self-review check (ADR-0009 decision 4).

This check is deliberately outside admission: ADR-0009 says the gate must not
read an author, so self-review detection lives in a standalone report that
deployments may surface without changing what the gate decides.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.review.self_review import (
    AgentEmailMap,
    check_self_review,
    load_agent_email_map,
)

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40


def _map() -> AgentEmailMap:
    return AgentEmailMap(
        by_email={
            "kilo@agents.local": "agent:kilo",
            "workbuddy@agents.local": "agent:workbuddy",
            "doubao@agents.local": "agent:doubao",
        }
    )


class LoadAgentEmailMapTests(unittest.TestCase):
    def _write(self, payload: object) -> Path:
        tmp = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(payload, tmp)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink, missing_ok=True)
        return Path(tmp.name)

    def test_object_form(self) -> None:
        path = self._write(
            {"agents": {"agent:kilo": "kilo@agents.local"}}
        )
        loaded = load_agent_email_map(path)
        self.assertEqual(loaded.principal_for("kilo@agents.local"), "agent:kilo")

    def test_list_form(self) -> None:
        path = self._write(
            {"agents": [{"principal": "agent:kilo", "email": "kilo@agents.local"}]}
        )
        loaded = load_agent_email_map(path)
        self.assertEqual(loaded.principal_for("kilo@agents.local"), "agent:kilo")

    def test_email_is_case_insensitive(self) -> None:
        path = self._write({"agents": {"agent:kilo": "Kilo@Agents.Local"}})
        loaded = load_agent_email_map(path)
        self.assertEqual(loaded.principal_for("kilo@agents.local"), "agent:kilo")

    def test_rejects_missing_agents_key(self) -> None:
        path = self._write({"principals": {}})
        with self.assertRaises(ValueError):
            load_agent_email_map(path)

    def test_rejects_empty_map(self) -> None:
        path = self._write({"agents": {}})
        with self.assertRaises(ValueError):
            load_agent_email_map(path)

    def test_rejects_invalid_email(self) -> None:
        path = self._write({"agents": {"agent:kilo": "not-an-email"}})
        with self.assertRaises(ValueError):
            load_agent_email_map(path)

    def test_rejects_email_bound_to_two_principals(self) -> None:
        path = self._write(
            {
                "agents": [
                    {"principal": "agent:kilo", "email": "same@agents.local"},
                    {"principal": "agent:workbuddy", "email": "same@agents.local"},
                ]
            }
        )
        with self.assertRaises(ValueError):
            load_agent_email_map(path)


class CheckSelfReviewTests(unittest.TestCase):
    def test_flags_author_who_also_reviewed(self) -> None:
        report = check_self_review(
            [{"sha": SHA_A, "email": "kilo@agents.local"}],
            ["agent:kilo", "agent:workbuddy"],
            _map(),
        )
        self.assertFalse(report.ok)
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(report.findings[0].code, "self-review")
        self.assertEqual(report.findings[0].principal, "agent:kilo")

    def test_passes_when_author_is_not_a_reviewer(self) -> None:
        report = check_self_review(
            [{"sha": SHA_A, "email": "kilo@agents.local"}],
            ["agent:workbuddy", "agent:doubao"],
            _map(),
        )
        self.assertTrue(report.ok)
        self.assertEqual(report.findings, ())

    def test_flags_each_self_reviewed_commit(self) -> None:
        report = check_self_review(
            [
                {"sha": SHA_A, "email": "kilo@agents.local"},
                {"sha": SHA_B, "email": "workbuddy@agents.local"},
            ],
            ["agent:kilo", "agent:workbuddy"],
            _map(),
        )
        self.assertFalse(report.ok)
        self.assertEqual(len(report.findings), 2)

    def test_unattributed_email_is_reported_not_flagged(self) -> None:
        report = check_self_review(
            [{"sha": SHA_A, "email": "stranger@example.com"}],
            ["agent:kilo"],
            _map(),
        )
        self.assertTrue(report.ok)
        self.assertEqual(report.unattributed_emails, ("stranger@example.com",))

    def test_unattributed_emails_are_deduplicated(self) -> None:
        report = check_self_review(
            [
                {"sha": SHA_A, "email": "stranger@example.com"},
                {"sha": SHA_B, "email": "stranger@example.com"},
            ],
            ["agent:kilo"],
            _map(),
        )
        self.assertEqual(report.unattributed_emails, ("stranger@example.com",))

    def test_commit_without_email_is_counted_but_not_flagged(self) -> None:
        report = check_self_review(
            [{"sha": SHA_A}],
            ["agent:kilo"],
            _map(),
        )
        self.assertEqual(report.checked_commits, 1)
        self.assertTrue(report.ok)

    def test_commit_without_sha_is_ignored(self) -> None:
        report = check_self_review(
            [{"email": "kilo@agents.local"}],
            ["agent:kilo"],
            _map(),
        )
        self.assertEqual(report.checked_commits, 0)
        self.assertTrue(report.ok)

    def test_report_dict_carries_the_limitation_note(self) -> None:
        report = check_self_review(
            [{"sha": SHA_C, "email": "kilo@agents.local"}],
            ["agent:kilo"],
            _map(),
        )
        payload = report.as_dict()
        self.assertIn("schema", payload)
        self.assertFalse(payload["ok"])
        # The note is part of the contract: a consumer must not present this as
        # proof of innocence, so it travels with every report.
        self.assertIn("Does not detect forged", payload["note"])


if __name__ == "__main__":
    unittest.main()
