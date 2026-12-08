from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli, hidden_evidence, protection, r3, r3_seats, registry

CONFIG = '''\
schema: change-harness/consumer/v0.1
repo: acme/app
mode: enforce
layout: lightweight
autonomy: R3
profile: profiles/r3.json
required_checks:
  - change-harness/verdict
reviewers:
  primary_reviewer:
    seat: primary_reviewer
  adversarial_reviewer:
    seat: adversarial_reviewer
'''
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "autonomy_ceiling": "R3",
    "risks": {"R3": ["tests"], "R2": ["tests"], "R1": ["tests"], "R0": ["tests"]},
    "phases": {"tests": {"command": "true"}},
    "cadences": {"verify": ["tests"], "merge": ["tests"]},
}
SEATS = ["primary_reviewer", "adversarial_reviewer", "contracts_reviewer"]
POLICY = r3_seats.build_review_policy(SEATS)
REGISTRY = registry.sign_registry(
    r3_seats.build_seat_registry_candidate(
        [
            {
                "seat": seat,
                "principal": f"agent:{seat}",
                "vendor": f"vendor-{index}",
                "model_family": f"model-{index}",
                "framework": f"framework-{index}",
                "context": f"context-{index}",
                "key_id": f"key-{index}",
            }
            for index, seat in enumerate(SEATS)
        ]
    ),
    key_id="root",
    signer=lambda _payload: "test-signature",
)
GRANT = r3_seats.build_standing_grant_candidate(
    grant_id="r3-test",
    scopes=[
        {
            "paths": ["docs/**"],
            "risk": "R1",
            "required_seats": SEATS[:2],
        }
    ],
    valid_from="2026-01-01T00:00:00Z",
    valid_until="2027-01-01T00:00:00Z",
    required_seats=SEATS,
    forbidden_paths=["root/**"],
)
GRANT["signature"] = "test-signature"
HIDDEN = {
    "schema": "change-harness/hidden-tests/v0.1",
    "repo": "acme/hidden-tests",
    "ref": "b" * 40,
    "test_ids": ["test_r3_alpha"],
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class R3PreflightTests(unittest.TestCase):
    def make_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write(root / "change-harness.yaml", CONFIG)
        write(root / "profiles" / "r3.json", json.dumps(PROFILE))
        write(
            root / "root" / "authority.yaml",
            "schema: change-harness/authority/v0.1\nautonomy:\n  current_risk_ceiling: R3\n",
        )
        write(root / "root" / "review-policy.json", json.dumps(POLICY))
        write(root / "root" / "seat-registry.json", json.dumps(REGISTRY))
        write(root / "root" / "standing-grants.json", json.dumps(GRANT))
        write(root / "root" / "hidden-tests.json", json.dumps(HIDDEN))
        write(
            root / r3.HIDDEN_EVIDENCE_FILE,
            json.dumps(
                {
                    "binding": "root/hidden-tests.json",
                    "results": {"test_r3_alpha": {"status": "pass"}},
                    "pinned_digest": hidden_evidence.binding_digest(HIDDEN),
                }
            ),
        )
        write(root / "root" / "lightweight-policy.json", json.dumps({"epoch": 1}))
        write(root / "root" / "trustees.public.pem", "public")
        return root

    def test_missing_config_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            document = r3.preflight(Path(tmp), "acme/app")
        self.assertFalse(document["ready"])
        self.assertTrue(document["blockers"])

    def test_complete_fixture_is_ready(self) -> None:
        root = self.make_root()
        state = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(state, ignore_errors=True))
        repo_id = protection.repo_key(root, "acme/app")
        write(
            state / "repos" / repo_id / "canary.json",
            json.dumps(
                {
                    "positive": {"status": "pass"},
                    "negative": {"status": "pass"},
                }
            ),
        )
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            document = r3.preflight(root, "acme/app")
        self.assertTrue(document["ready"], document["blockers"])

    def test_hidden_test_binding_requires_an_immutable_commit(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "hidden-tests.json",
            json.dumps(
                {
                    "schema": "change-harness/hidden-tests/v0.1",
                    "repo": "acme/hidden-tests",
                    "ref": "main",
                    "test_ids": ["test_r3_alpha"],
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("hidden_tests", [item["id"] for item in document["blockers"]])

    def test_detached_grant_bundle_is_accepted(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps({key: value for key, value in GRANT.items() if key != "signature"}),
        )
        write(root / "root" / "standing-grants.bundle", "bundle")
        document = r3.preflight(root, "acme/app")
        self.assertNotIn(
            "standing_grant", [item["id"] for item in document["blockers"]]
        )

    def test_invalid_registry_bindings_block(self) -> None:
        root = self.make_root()
        broken = dict(REGISTRY)
        broken["bindings"] = [
            {
                "seat": "primary_reviewer",
                "principal": "agent:one",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k",
            },
            {
                "seat": "primary_reviewer",
                "principal": "agent:two",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k2",
            },
            {
                "seat": "third",
                "principal": "agent:three",
                "vendor": "v",
                "model_family": "m",
                "framework": "f",
                "context": "c",
                "key_id": "k",
            },
        ]
        write(root / "root" / "seat-registry.json", json.dumps(broken))
        document = r3.preflight(root, "acme/app")
        self.assertIn("seat_registry", [item["id"] for item in document["blockers"]])

    def test_empty_grant_scope_blocks(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps({**GRANT, "scopes": []}),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("standing_grant", [item["id"] for item in document["blockers"]])

    def test_c0_policy_is_required(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "review-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/review-policy/v0.1",
                    "allowed_seats": SEATS,
                    "rules": {"R3": {"required": 2, "of": 3, "waivers": []}},
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("review_policy", [item["id"] for item in document["blockers"]])

    def test_expired_standing_grant_blocks(self) -> None:
        root = self.make_root()
        write(
            root / "root" / "standing-grants.json",
            json.dumps(
                {
                    **GRANT,
                    "valid_from": "2019-01-01T00:00:00Z",
                    "valid_until": "2020-01-01T00:00:00Z",
                }
            ),
        )
        document = r3.preflight(root, "acme/app")
        self.assertIn("standing_grant", [item["id"] for item in document["blockers"]])

    def test_private_source_reference_blocks(self) -> None:
        root = self.make_root()
        write(
            root / ".github" / "workflows" / "bad.yml",
            "uses: Agentic-Harness-Stack/change-harness/.github/workflows/x.yml@sha\n",
        )
        state = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(state, ignore_errors=True))
        with mock.patch.dict(os.environ, {"CHANGE_HARNESS_STATE": str(state)}):
            document = r3.preflight(root, "acme/app")
        self.assertIn("distribution_source", [item["id"] for item in document["blockers"]])

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code = cli.main(["r3", "preflight", "--repo", tmp, "--json"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
