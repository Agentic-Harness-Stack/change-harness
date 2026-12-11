from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness.cli import main

BASE = "a" * 40
HEAD = "b" * 40
HEAD_TREE = "c" * 40
RESULT_TREE = "d" * 40
LANDED_COMMIT = "e" * 40
OTHER_TREE = "f" * 40
CHANGE = "7"
NOW = "2026-12-11T00:00:00Z"
EXPIRES = "2026-12-11T00:10:00Z"


def make_permit(**overrides: object) -> dict:
    permit: dict[str, object] = {
        "schema": "change-harness/merge-permit/v0.2",
        "permit_id": "permit-7",
        "phase": "consumption",
        "nonce": "n" * 16,
        "repo": "example/change-harness",
        "change_id": CHANGE,
        "contract_digest": "sha256:" + "1" * 64,
        "base_sha": BASE,
        "head_sha": HEAD,
        "head_tree_sha": HEAD_TREE,
        "result_tree_sha": RESULT_TREE,
        "candidate_tree_sha": RESULT_TREE,
        "merge_group_ref": "refs/heads/gh-readonly-queue/main/pr-7",
        "policy_digest": "sha256:" + "2" * 64,
        "gate_digest": "sha256:" + "3" * 64,
        "evidence_bundle_digest": "sha256:" + "4" * 64,
        "authority_set_hash": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "epoch": 1,
        "revocation_digest": "sha256:" + "6" * 64,
        "ledger_seq": 1,
        "issued_at": "2026-12-11T00:00:00Z",
        "expires_at": EXPIRES,
        "consumption_slot": "slot-7",
        "app_id": 1,
        "installation_id": 1,
        "check_run_id": 9,
        "ci_oidc": {},
        "signatures": [],
    }
    permit.update(overrides)
    return permit


def make_observation(**overrides: object) -> dict:
    observation: dict[str, object] = {
        "repo": "example/change-harness",
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "head_tree": HEAD_TREE,
        "candidate_tree": RESULT_TREE,
        "observed_at": NOW,
    }
    observation.update(overrides)
    return observation


def run_raw(argv: list[str]) -> tuple[int, str]:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = main(argv)
    return code, stdout.getvalue()


class LandingCheckCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.permit = self.root / "permit.json"
        self.observation = self.root / "observation.json"
        self.permit.write_text(json.dumps(make_permit()), encoding="utf-8")
        self.observation.write_text(
            json.dumps(make_observation()), encoding="utf-8"
        )

    def run_cli(self, *extra: str) -> tuple[int, dict]:
        code, output = run_raw(
            [
                "landing",
                "check",
                "--permit",
                str(self.permit),
                "--observation",
                str(self.observation),
                "--now",
                NOW,
                *extra,
            ]
        )
        return code, json.loads(output)

    def test_landed_check_exits_zero_and_never_authorizes(self) -> None:
        code, document = self.run_cli(
            "--landed-commit",
            LANDED_COMMIT,
            "--landed-tree",
            RESULT_TREE,
        )
        self.assertEqual(code, 0)
        self.assertEqual(document["state"], "LANDED")
        self.assertEqual(document["mode"], "shadow")
        self.assertFalse(document["authorizes_merge"])
        self.assertFalse(document["authorizes_landing"])
        self.assertFalse(document["executes_merge"])
        self.assertFalse(document["external_actions"])

    def test_landed_tree_mismatch_exits_one(self) -> None:
        code, document = self.run_cli(
            "--landed-commit",
            LANDED_COMMIT,
            "--landed-tree",
            OTHER_TREE,
        )
        self.assertEqual(code, 1)
        self.assertEqual(document["state"], "MISMATCH")
        self.assertFalse(document["authorizes_merge"])

    def test_expired_check_exits_one(self) -> None:
        code, output = run_raw(
            [
                "landing",
                "check",
                "--permit",
                str(self.permit),
                "--observation",
                str(self.observation),
                "--now",
                "2026-12-11T00:20:00Z",
            ]
        )
        document = json.loads(output)
        self.assertEqual(code, 1)
        self.assertEqual(document["state"], "EXPIRED")
        self.assertFalse(document["authorizes_merge"])

    def test_slot_replay_exits_one(self) -> None:
        slots = self.root / "slots.json"
        slots.write_text(
            json.dumps(
                [
                    {
                        "consumption_slot": "slot-7",
                        "landing_object_id": "sha256:" + "9" * 64,
                    }
                ]
            ),
            encoding="utf-8",
        )
        code, document = self.run_cli(
            "--landed-commit",
            LANDED_COMMIT,
            "--landed-tree",
            RESULT_TREE,
            "--consumed-slots",
            str(slots),
        )
        self.assertEqual(code, 1)
        self.assertEqual(document["state"], "SLOT_REPLAY")
        self.assertFalse(document["authorizes_merge"])

    def test_observation_identity_mismatch_is_invalid(self) -> None:
        self.observation.write_text(
            json.dumps(make_observation(head_sha="9" * 40)),
            encoding="utf-8",
        )
        code, document = self.run_cli()
        self.assertEqual(code, 1)
        self.assertEqual(document["state"], "INVALID")
        self.assertFalse(document["authorizes_merge"])

    def test_malformed_input_exits_two_with_a_non_authoritative_error(self) -> None:
        self.permit.write_text("{not json", encoding="utf-8")
        code, output = run_raw(
            [
                "landing",
                "check",
                "--permit",
                str(self.permit),
                "--observation",
                str(self.observation),
            ]
        )
        document = json.loads(output)
        self.assertEqual(code, 2)
        self.assertEqual(document["state"], "INVALID")
        self.assertFalse(document["authorizes_merge"])


if __name__ == "__main__":
    unittest.main()
