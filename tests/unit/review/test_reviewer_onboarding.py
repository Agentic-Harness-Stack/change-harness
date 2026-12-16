"""Tests for the deterministic reviewer onboarding and status wizard."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from change_harness import cli
from change_harness.reviewer_onboarding import (
    ReviewerOnboardingError,
    add_reviewer,
)

REPO_ROOT = repo_root()
SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")

PUBLIC_KEY_A = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESldSi/08p2KiXOvKL98SrXU2Qrwf
/Y99bXveujJVfKlHfwxehFQaKu3gZXKcT2YqK0T/2PVM4EklvepYP6vBmQ==
-----END PUBLIC KEY-----
"""

PUBLIC_KEY_B = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAETAlcSthvpPfnzUWvDN7GGisUqQLy
7/hbbwFPaftqgcIUk5iGS4KmV2x9zDiuqrbDfpNLCajjIZ5kCW2KJlYPVQ==
-----END PUBLIC KEY-----
"""

PUBLIC_KEY_C = """-----BEGIN PUBLIC KEY-----
""" + base64.b64encode(b"\x30" + bytes(range(1, 64))).decode("ascii") + """
-----END PUBLIC KEY-----
"""

PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgsecretmaterial
-----END PRIVATE KEY-----
"""


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def key_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class ReviewerOnboardingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._pythonpath = mock.patch.dict(
            os.environ,
            {"PYTHONPATH": str(REPO_ROOT / "src")},
        )
        self._pythonpath.start()
        self.addCleanup(self._pythonpath.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.imports = self.tmp / "imports"
        self.key_a = write_text(self.imports / "agent-a.pub", PUBLIC_KEY_A)
        self.key_b = write_text(self.imports / "agent-b.pub", PUBLIC_KEY_B)
        self.key_c = write_text(self.imports / "agent-c.pub", PUBLIC_KEY_C)

    def add(
        self,
        agent: str,
        seat: str,
        *,
        public_key: Path | None = None,
        principal: str | None = None,
        vendor: str | None = None,
        model_family: str | None = None,
        framework: str | None = None,
        context: str | None = None,
        extra: list[str] | None = None,
    ) -> tuple[int, str, str]:
        return run_cli(
            [
                "reviewer",
                "add",
                "--root",
                str(self.repo),
                "--agent",
                agent,
                "--seat",
                seat,
                "--principal",
                principal if principal is not None else f"agent:{agent}",
                "--vendor",
                vendor if vendor is not None else f"vendor-{agent}",
                "--model-family",
                model_family if model_family is not None else f"model-{agent}",
                "--framework",
                framework if framework is not None else f"framework-{agent}",
                "--context",
                context if context is not None else f"context-{agent}",
                "--public-key",
                str(public_key or self.key_a),
                *(extra or []),
            ]
        )

    def add_three(
        self,
        *,
        adversarial_vendor: str | None = None,
        adversarial_framework: str | None = None,
    ) -> None:
        code, _stdout, stderr = self.add(
            "primary", "primary_reviewer", public_key=self.key_a
        )
        self.assertEqual(code, 0, stderr)
        code, _stdout, stderr = self.add(
            "adversarial",
            "adversarial_reviewer",
            public_key=self.key_b,
            vendor=adversarial_vendor,
            framework=adversarial_framework,
        )
        self.assertEqual(code, 0, stderr)
        code, _stdout, stderr = self.add(
            "contracts", "contracts_reviewer", public_key=self.key_c
        )
        self.assertEqual(code, 0, stderr)

    def status(self, *extra: str) -> tuple[int, dict, str]:
        code, stdout, stderr = run_cli(
            ["reviewer", "status", "--root", str(self.repo), "--json", *extra]
        )
        document = json.loads(stdout) if stdout.strip() else {}
        return code, document, stderr

    def roster(self) -> dict:
        return json.loads((self.repo / "root" / "seat-roster.json").read_text("utf-8"))

    def test_imports_public_key_and_writes_roster(self) -> None:
        code, stdout, stderr = self.add("primary", "primary_reviewer")

        self.assertEqual(code, 0, stderr)
        document = json.loads(stdout)
        self.assertEqual(document["agent"], "primary")
        self.assertEqual(document["key_id"], key_id(PUBLIC_KEY_A))
        self.assertFalse(document["generated"])
        stored = self.repo / "root" / "reviewer-pubkeys" / "primary.pub"
        self.assertEqual(stored.read_text("utf-8"), PUBLIC_KEY_A)
        self.assertEqual(
            self.roster()["primary"],
            {
                "seat": "primary_reviewer",
                "principal": "agent:primary",
                "vendor": "vendor-primary",
                "model_family": "model-primary",
                "framework": "framework-primary",
                "context": "context-primary",
            },
        )

    def test_private_pem_is_rejected_without_writes(self) -> None:
        private = write_text(self.imports / "agent.key", PRIVATE_KEY)

        code, _stdout, stderr = self.add(
            "primary", "primary_reviewer", public_key=private
        )

        self.assertEqual(code, 1)
        self.assertIn("private-key material", stderr)
        self.assertFalse((self.repo / "root" / "seat-roster.json").exists())
        self.assertFalse((self.repo / "root" / "reviewer-pubkeys").exists())

    def test_duplicate_seat_principal_and_key_are_rejected(self) -> None:
        code, _stdout, stderr = self.add(
            "primary", "primary_reviewer", public_key=self.key_a
        )
        self.assertEqual(code, 0, stderr)

        code, _stdout, stderr = self.add(
            "second", "primary_reviewer", public_key=self.key_b
        )
        self.assertEqual(code, 1)
        self.assertIn("duplicate seat", stderr)

        code, _stdout, stderr = self.add(
            "third",
            "adversarial_reviewer",
            public_key=self.key_b,
            principal="agent:primary",
        )
        self.assertEqual(code, 1)
        self.assertIn("duplicate principal", stderr)

        code, _stdout, stderr = self.add(
            "fourth",
            "adversarial_reviewer",
            public_key=self.key_a,
            principal="agent:fourth",
        )
        self.assertEqual(code, 1)
        self.assertIn("duplicate key_id", stderr)
        self.assertEqual(sorted(self.roster()), ["primary"])

    def test_missing_and_unknown_fields_are_rejected(self) -> None:
        code, _stdout, stderr = self.add(
            "primary", "primary_reviewer", vendor=""
        )
        self.assertEqual(code, 1)
        self.assertIn("vendor", stderr)

        with self.assertRaises(ReviewerOnboardingError):
            add_reviewer(
                self.repo,
                agent="primary",
                seat="author",
                principal="agent:primary",
                vendor="vendor",
                model_family="model",
                framework="framework",
                context="context",
                public_key=self.key_a,
            )

    def test_three_seat_status_is_valid_and_independent(self) -> None:
        self.add_three()

        code, document, stderr = self.status()

        self.assertEqual(code, 0, stderr)
        self.assertTrue(document["valid"])
        self.assertTrue(document["complete"])
        self.assertEqual(
            [row["seat"] for row in document["seats"]], list(SEATS)
        )
        self.assertEqual(
            [row["agent"] for row in document["seats"]],
            ["primary", "adversarial", "contracts"],
        )
        self.assertEqual(
            [row["key_id"] for row in document["seats"]],
            [key_id(PUBLIC_KEY_A), key_id(PUBLIC_KEY_B), key_id(PUBLIC_KEY_C)],
        )
        self.assertEqual(document["independence"]["duplicates"], [])
        self.assertEqual(document["missing_seats"], [])
        self.assertTrue(document["registry_candidate"]["ready"])

    def test_shared_independence_dimensions_are_invalid_unless_waived(self) -> None:
        self.add_three(
            adversarial_vendor="vendor-primary",
            adversarial_framework="framework-primary",
        )

        code, document, _stderr = self.status()

        self.assertEqual(code, 1)
        self.assertFalse(document["valid"])
        duplicate_dimensions = {
            item["dimension"] for item in document["independence"]["duplicates"]
        }
        self.assertEqual(duplicate_dimensions, {"vendor", "framework"})
        self.assertTrue(
            any("independence dimension vendor" in error for error in document["errors"])
        )

        write_text(
            self.repo / "root" / "review-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/review-policy/v0.1",
                    "allowed_seats": list(SEATS),
                    "rules": {
                        "R3": {"required": 2, "of": 3, "waivers": ["vendor", "framework"]}
                    },
                }
            ),
        )

        code, document, _stderr = self.status()

        self.assertEqual(code, 0)
        self.assertTrue(document["valid"])
        self.assertEqual(
            {item["dimension"] for item in document["independence"]["duplicates"]},
            {"vendor", "framework"},
        )
        self.assertTrue(
            all(item["waived"] for item in document["independence"]["duplicates"])
        )
        self.assertTrue(any("waived" in warning for warning in document["warnings"]))

    def write_reviewer_state(
        self,
        *,
        fixture_status: str = "passed",
        canary_status: str | None = None,
        key_ids: dict[str, str] | None = None,
    ) -> None:
        ids = key_ids or {
            "primary_reviewer": key_id(PUBLIC_KEY_A),
            "adversarial_reviewer": key_id(PUBLIC_KEY_B),
            "contracts_reviewer": key_id(PUBLIC_KEY_C),
        }
        document: dict = {
            "schema": "change-harness/reviewer-state/v0.1",
            "fixture": {
                seat: {"status": fixture_status, "key_id": identifier}
                for seat, identifier in ids.items()
            },
        }
        if canary_status is not None:
            document["canary"] = {
                seat: {"status": canary_status, "key_id": identifier}
                for seat, identifier in ids.items()
            }
        state_path = self.repo / ".change-harness" / "state" / "reviewer-tests.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(document), encoding="utf-8")

    def test_status_distinguishes_registered_test_and_ready_states(self) -> None:
        self.add_three()

        code, document, stderr = self.status()

        self.assertEqual(code, 0, stderr)
        self.assertEqual(document["overall_state"], "test_pending")
        self.assertTrue(document["valid"])
        self.assertFalse(document["ready"])
        self.assertTrue(
            all(row["state"] == "test_pending" for row in document["seats"])
        )

        code, document, stderr = self.status("--check")
        self.assertEqual(code, 1)
        self.assertFalse(document["check"]["passed"])

        self.write_reviewer_state()
        code, document, _stderr = self.status()
        self.assertEqual(document["overall_state"], "ready_for_root")
        self.assertFalse(document["ready"])
        self.assertTrue(
            all(row["state"] == "registry_pending" for row in document["seats"])
        )
        handoff = document["root_handoff"]
        self.assertTrue(handoff["cosign_command"].startswith("python scripts/root_sign_registry.py "))
        self.assertIn("ch root sign-registry", handoff["local_envelope_command"])
        self.assertNotIn("PRIVATE KEY", json.dumps(handoff))

        (self.repo / "root" / "seat-registry.json").write_text(
            json.dumps(
                {
                    "schema": "change-harness/seat-registry/v0.1",
                    "bindings": [],
                    "signature": {
                        "key_id": "root",
                        "payload": "eA==",
                        "digest": "sha256:" + "0" * 64,
                        "value": "c2ln",
                    },
                }
            ),
            encoding="utf-8",
        )
        code, document, _stderr = self.status()
        self.assertEqual(document["overall_state"], "canary_pending")
        self.assertFalse(document["ready"])

        self.write_reviewer_state(canary_status="passed")
        code, document, stderr = self.status("--check")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(document["overall_state"], "ready")
        self.assertTrue(document["ready"])
        self.assertTrue(document["check"]["passed"])
        self.assertTrue(all(row["state"] == "ready" for row in document["seats"]))

    def test_failed_or_stale_reviewer_state_blocks_readiness(self) -> None:
        self.add_three()
        self.write_reviewer_state(fixture_status="failed")

        code, document, stderr = self.status("--check")

        self.assertEqual(code, 1, stderr)
        self.assertEqual(document["overall_state"], "blocked")
        self.assertTrue(
            all(row["state"] == "test_failed" for row in document["seats"])
        )

        self.write_reviewer_state(
            key_ids={
                "primary_reviewer": "0" * 64,
                "adversarial_reviewer": key_id(PUBLIC_KEY_B),
                "contracts_reviewer": key_id(PUBLIC_KEY_C),
            }
        )
        code, document, _stderr = self.status()
        self.assertEqual(document["overall_state"], "test_pending")
        self.assertTrue(
            any("key changed" in warning for warning in document["warnings"])
        )

    def test_incomplete_status_exits_one(self) -> None:
        code, _stdout, stderr = self.add(
            "primary", "primary_reviewer", public_key=self.key_a
        )
        self.assertEqual(code, 0, stderr)

        code, document, stderr = self.status()

        self.assertEqual(code, 1, stderr)
        self.assertFalse(document["valid"])
        self.assertEqual(
            document["missing_seats"], ["adversarial_reviewer", "contracts_reviewer"]
        )

    def test_missing_cosign_exits_two(self) -> None:
        prefix = self.tmp / "offline" / "reviewer"
        prefix.parent.mkdir()
        argv = [
            "reviewer",
            "add",
            "--root",
            str(self.repo),
            "--agent",
            "primary",
            "--seat",
            "primary_reviewer",
            "--principal",
            "agent:primary",
            "--vendor",
            "vendor",
            "--model-family",
            "model",
            "--framework",
            "framework",
            "--context",
            "context",
            "--generate-key",
            str(prefix),
            "--cosign",
            str(self.tmp / "no-such-cosign"),
        ]
        with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "test-password"}):
            code, _stdout, stderr = run_cli(argv)

        self.assertEqual(code, 2, stderr)
        self.assertIn("cosign executable not found", stderr)
        self.assertFalse((self.repo / "root" / "seat-roster.json").exists())

    def test_generate_requires_password_and_keeps_private_key_outside_repo(self) -> None:
        fake = self.fake_cosign()
        prefix = self.tmp / "offline" / "reviewer"
        prefix.parent.mkdir()
        argv = [
            "reviewer",
            "add",
            "--root",
            str(self.repo),
            "--agent",
            "primary",
            "--seat",
            "primary_reviewer",
            "--principal",
            "agent:primary",
            "--vendor",
            "vendor",
            "--model-family",
            "model",
            "--framework",
            "framework",
            "--context",
            "context",
            "--generate-key",
            str(prefix),
            "--cosign",
            str(fake),
        ]
        with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": ""}):
            code, _stdout, stderr = run_cli(argv)
        self.assertEqual(code, 2, stderr)
        self.assertIn("COSIGN_PASSWORD", stderr)
        self.assertFalse(Path(f"{prefix}.key").exists())

        with mock.patch.dict(os.environ, {"COSIGN_PASSWORD": "test-password"}):
            code, stdout, stderr = run_cli(argv)

        self.assertEqual(code, 0, stderr)
        self.assertNotIn("PRIVATE", stdout)
        self.assertNotIn("SECRET", stdout)
        self.assertNotIn("PRIVATE", stderr)
        private = Path(f"{prefix}.key")
        self.assertTrue(private.is_file())
        self.assertIn("PRIVATE", private.read_text("utf-8"))
        stored = self.repo / "root" / "reviewer-pubkeys" / "primary.pub"
        self.assertEqual(stored.read_text("utf-8"), PUBLIC_KEY_C)
        self.assertEqual(list(self.repo.rglob("*.key")), [])
        self.assertEqual(self.roster()["primary"]["seat"], "primary_reviewer")

    def test_registry_candidate_is_written_unsigned_and_never_overwrites_signed(self) -> None:
        self.add_three()

        code, document, stderr = self.status("--write-registry")

        self.assertEqual(code, 0, stderr)
        self.assertTrue(document["registry_candidate"]["written"])
        candidate_path = self.repo / "root" / "seat-registry.json"
        candidate = json.loads(candidate_path.read_text("utf-8"))
        self.assertEqual(candidate["schema"], "change-harness/seat-registry/v0.1")
        self.assertNotIn("signature", candidate)
        self.assertEqual(
            [binding["seat"] for binding in candidate["bindings"]], sorted(SEATS)
        )
        self.assertEqual(
            [binding["key_id"] for binding in candidate["bindings"]],
            [key_id(PUBLIC_KEY_B), key_id(PUBLIC_KEY_C), key_id(PUBLIC_KEY_A)],
        )

        code, document, stderr = self.status("--write-registry")
        self.assertEqual(code, 0, stderr)
        self.assertFalse(document["registry_candidate"]["written"])
        self.assertIn("up to date", document["registry_candidate"]["reason"])

        signed = dict(candidate)
        signed["signature"] = {
            "key_id": "root",
            "payload": "eA==",
            "digest": "sha256:" + "0" * 64,
            "value": "c2ln",
        }
        candidate_path.write_text(json.dumps(signed), encoding="utf-8")

        code, document, _stderr = self.status("--write-registry")

        self.assertEqual(code, 2)
        self.assertFalse(document["registry_candidate"]["written"])
        self.assertIn("signed", document["registry_candidate"]["reason"])
        self.assertEqual(
            json.loads(candidate_path.read_text("utf-8"))["signature"]["key_id"],
            "root",
        )

    def reviewer_command(self, *, bad: bool = False) -> str:
        script = self.tmp / "reviewer-command.py"
        script.write_text(
            f"""#!/usr/bin/env python3
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.evidence.dsse import create_envelope

head = "2" * 40
if {bad!r}:
    head = "9" * 40
findings = {{
    "schema": "change-harness/reviewer-result/v0.1",
    "verdict": "APPROVE",
    "repo": "change-harness/reviewer-fixture",
    "base_sha": "1" * 40,
    "head_sha": head,
    "tree_sha": "3" * 40,
    "findings": [],
}}
statement = {{
    "attestation_id": "att-fixture",
    "change_id": "reviewer-fixture",
    "repo": "change-harness/reviewer-fixture",
    "base_sha": "1" * 40,
    "head_sha": head,
    "tree_sha": "3" * 40,
    "seat": os.environ["CH_REVIEW_SEAT"],
    "principal": os.environ["CH_REVIEW_PRINCIPAL"],
    "vendor": os.environ["CH_REVIEW_VENDOR"],
    "model_family": os.environ["CH_REVIEW_MODEL_FAMILY"],
    "framework": os.environ["CH_REVIEW_FRAMEWORK"],
    "context": os.environ["CH_REVIEW_CONTEXT"],
    "verdict": "APPROVE",
    "issued_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    "policy_digest": os.environ["CH_REVIEW_POLICY_DIGEST"],
    "evidence_bundle_digest": os.environ["CH_REVIEW_EVIDENCE_DIGEST"],
}}
envelope = create_envelope(
    statement,
    lambda pae: (os.environ["CH_REVIEW_KEY_ID"], b"fixture-signature"),
)
out = Path(os.environ["CH_REVIEW_OUTPUT_DIR"])
(out / "findings.json").write_text(json.dumps(findings), encoding="utf-8")
(out / "attestation.json").write_text(json.dumps({{"envelope": envelope}}), encoding="utf-8")
""",
            encoding="utf-8",
        )
        return f"{sys.executable} {script}" + (" bad" if bad else "")

    def valid_plan(self) -> dict:
        return {
            "schema": "change-harness/reviewer-plan/v0.1",
            "target_risk": "R3",
            "seats": [
                {
                    "seat": seat,
                    "owner": f"owner-{index}",
                    "agent": f"reviewer-{index}",
                    "principal": f"agent:reviewer-{index}",
                    "vendor": f"vendor-{index}",
                    "model_family": f"model-{index}",
                    "framework": f"framework-{index}",
                    "context": f"context-{index}",
                    "execution": "command",
                    "signing": "runtime",
                }
                for index, seat in enumerate(SEATS, start=1)
            ],
        }

    def test_setup_writes_secret_free_plan_and_handoff(self) -> None:
        from change_harness.review import reviewer_onboarding

        document = reviewer_onboarding.reviewer_setup(
            self.repo,
            plan=self.valid_plan(),
        )

        self.assertTrue(document["ok"])
        self.assertEqual(
            document["plan_path"], ".change-harness/reviewer-plan.json"
        )
        plan_path = self.repo / ".change-harness" / "reviewer-plan.json"
        self.assertTrue(plan_path.is_file())
        written = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(written["schema"], "change-harness/reviewer-plan/v0.1")
        self.assertEqual([row["seat"] for row in written["seats"]], list(SEATS))
        self.assertEqual(len(document["handoff"]), 3)
        for row in document["handoff"]:
            self.assertIn("--public-key", row["import_public_key"])
            self.assertIn("ch reviewer test", row["fixture_test"])
            self.assertNotIn("private", json.dumps(row).lower())
        self.assertNotIn("token", json.dumps(written).lower())

    def test_setup_accepts_r2_plan_for_a_future_r3_capable_consumer(self) -> None:
        from change_harness.review import reviewer_onboarding

        plan = self.valid_plan()
        plan["target_risk"] = "R2"
        document = reviewer_onboarding.reviewer_setup(
            self.repo,
            plan=plan,
            write_plan=False,
        )
        self.assertTrue(document["ok"])
        self.assertEqual(document["plan"]["target_risk"], "R2")
        self.assertEqual(len(document["handoff"]), 3)

    def test_setup_rejects_duplicate_seat_and_secret_fields(self) -> None:
        from change_harness.review import reviewer_onboarding

        plan = self.valid_plan()
        plan["seats"][1]["seat"] = plan["seats"][0]["seat"]
        with self.assertRaises(reviewer_onboarding.ReviewerOnboardingError):
            reviewer_onboarding.reviewer_setup(self.repo, plan=plan)

        plan = self.valid_plan()
        plan["seats"][0]["api_token"] = "not-allowed"
        with self.assertRaisesRegex(
            reviewer_onboarding.ReviewerOnboardingError, "secret material"
        ):
            reviewer_onboarding.reviewer_setup(self.repo, plan=plan)

    def test_setup_no_write_keeps_handoff_offline(self) -> None:
        from change_harness.review import reviewer_onboarding

        document = reviewer_onboarding.reviewer_setup(
            self.repo,
            plan=self.valid_plan(),
            write_plan=False,
        )
        self.assertTrue(document["ok"])
        self.assertFalse(
            (self.repo / ".change-harness" / "reviewer-plan.json").exists()
        )

    def test_fixture_test_passes_and_updates_local_state(self) -> None:
        from change_harness.review import reviewer_testing

        self.add_three()
        result = None
        for seat in SEATS:
            result = reviewer_testing.run_fixture_test(
                self.repo,
                seat=seat,
                command=self.reviewer_command(),
                verifier=lambda _payload, _keyid, _signature: True,
            )
            self.assertTrue(result["ok"], result["errors"])

        assert result is not None
        self.assertEqual(result["seat"], "contracts_reviewer")
        self.assertTrue(result["test_only"])
        self.assertEqual(
            result["fixture"]["base_sha"],
            reviewer_testing.FIXTURE_BASE,
        )
        state = json.loads(
            (self.repo / ".change-harness" / "state" / "reviewer-tests.json").read_text(
                "utf-8"
            )
        )
        for seat in SEATS:
            self.assertEqual(state["fixture"][seat]["status"], "passed")
            self.assertTrue(state["fixture"][seat]["test_only"])

        code, document, _stderr = self.status()
        self.assertEqual(code, 0)
        self.assertEqual(document["overall_state"], "ready_for_root")
        for row in document["seats"]:
            self.assertEqual(row["state"], "registry_pending")

    def test_setup_human_handoff_uses_attestation_paths(self) -> None:
        from change_harness.review import reviewer_onboarding

        plan = self.valid_plan()
        plan["seats"][0]["execution"] = "human"
        plan["seats"][0]["signing"] = "advisory"
        document = reviewer_onboarding.reviewer_setup(
            self.repo,
            plan=plan,
            write_plan=False,
        )
        human = next(
            row for row in document["handoff"] if row["seat"] == plan["seats"][0]["seat"]
        )
        self.assertEqual(human["execution"], "human")
        self.assertIn("--attestation", human["fixture_test"])
        self.assertIn("--findings", human["fixture_test"])
        self.assertNotIn("--command", human["fixture_test"])

    def test_fixture_test_accepts_imported_attestation(self) -> None:
        from change_harness.review import reviewer_onboarding, reviewer_testing
        from change_harness.evidence.dsse import create_envelope

        self.add_three()
        row = next(
            item
            for item in reviewer_onboarding.reviewer_status(self.repo)["seats"]
            if item["seat"] == "adversarial_reviewer"
        )
        payload = self.tmp / "imported"
        payload.mkdir()
        findings = {
            "schema": "change-harness/reviewer-result/v0.1",
            "verdict": "APPROVE",
            "repo": reviewer_testing.FIXTURE_REPO,
            "base_sha": reviewer_testing.FIXTURE_BASE,
            "head_sha": reviewer_testing.FIXTURE_HEAD,
            "tree_sha": reviewer_testing.FIXTURE_TREE,
            "findings": [],
        }
        statement = {
            "attestation_id": "import-fixture",
            "change_id": reviewer_testing.FIXTURE_CHANGE,
            "repo": reviewer_testing.FIXTURE_REPO,
            "base_sha": reviewer_testing.FIXTURE_BASE,
            "head_sha": reviewer_testing.FIXTURE_HEAD,
            "tree_sha": reviewer_testing.FIXTURE_TREE,
            "seat": row["seat"],
            "principal": row["principal"],
            "vendor": row["vendor"],
            "model_family": row["model_family"],
            "framework": row["framework"],
            "context": row["context"],
            "verdict": "APPROVE",
            "issued_at": "2026-12-10T00:00:00Z",
            "expires_at": "2099-12-10T00:00:00Z",
            "policy_digest": reviewer_testing.FIXTURE_POLICY,
            "evidence_bundle_digest": reviewer_testing.FIXTURE_EVIDENCE,
        }
        envelope = create_envelope(
            statement,
            lambda _pae: (row["key_id"], b"import-fixture-signature"),
        )
        findings_path = payload / "findings.json"
        attestation_path = payload / "attestation.json"
        findings_path.write_text(json.dumps(findings), encoding="utf-8")
        attestation_path.write_text(
            json.dumps({"envelope": envelope}), encoding="utf-8"
        )
        result = reviewer_testing.run_fixture_test(
            self.repo,
            seat="adversarial_reviewer",
            attestation=attestation_path,
            findings=findings_path,
            verifier=lambda _payload, _keyid, _signature: True,
            now=datetime(2026, 12, 10, tzinfo=UTC),
        )
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["transport"], "import-attestation")

    def test_fixture_test_accepts_http_json_with_signed_attestation(self) -> None:
        from change_harness.review import reviewer_testing
        from change_harness.evidence.dsse import create_envelope

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                reviewer = body["reviewer"]
                head = body["head_sha"]
                statement = {
                    "attestation_id": "http-fixture",
                    "change_id": body["change_id"],
                    "repo": body["repo"],
                    "base_sha": body["base_sha"],
                    "head_sha": head,
                    "tree_sha": body["tree_sha"],
                    "seat": reviewer["seat"],
                    "principal": reviewer["principal"],
                    "vendor": reviewer["vendor"],
                    "model_family": reviewer["model_family"],
                    "framework": reviewer["framework"],
                    "context": reviewer["context"],
                    "verdict": "APPROVE",
                    "issued_at": "2026-12-10T00:00:00Z",
                    "expires_at": "2099-12-10T00:00:00Z",
                    "policy_digest": body["policy_digest"],
                    "evidence_bundle_digest": body["evidence_bundle_digest"],
                }
                envelope = create_envelope(
                    statement,
                    lambda _pae: (reviewer["key_id"], b"http-fixture-signature"),
                )
                payload = json.dumps(
                    {
                        "findings": {
                            "schema": "change-harness/reviewer-result/v0.1",
                            "verdict": "APPROVE",
                            "repo": body["repo"],
                            "base_sha": body["base_sha"],
                            "head_sha": head,
                            "tree_sha": body["tree_sha"],
                            "findings": [],
                        },
                        "attestation": {"envelope": envelope},
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, _format: str, *args: object) -> None:
                return

        self.add_three()
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        try:
            result = reviewer_testing.run_fixture_test(
                self.repo,
                seat="adversarial_reviewer",
                url=f"http://127.0.0.1:{server.server_address[1]}/review",
                verifier=lambda _payload, _keyid, _signature: True,
                now=datetime(2026, 12, 10, tzinfo=UTC),
            )
        finally:
            thread.join(timeout=2)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["transport"], "http-json")

    def test_fixture_test_fails_closed_on_binding_mismatch(self) -> None:
        from change_harness.review import reviewer_testing

        self.add_three()
        result = reviewer_testing.run_fixture_test(
            self.repo,
            seat="adversarial_reviewer",
            command=self.reviewer_command(bad=True),
            verifier=lambda _payload, _keyid, _signature: True,
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("findings.head_sha" in error for error in result["errors"]))
        state = json.loads(
            (self.repo / ".change-harness" / "state" / "reviewer-tests.json").read_text(
                "utf-8"
            )
        )
        self.assertEqual(state["fixture"]["adversarial_reviewer"]["status"], "failed")
        code, document, _stderr = self.status()
        self.assertEqual(code, 0)  # status remains valid; test state is separate
        self.assertEqual(document["overall_state"], "blocked")

    def dual_plan(
        self,
        *,
        seats: tuple[str, ...] = ("primary_reviewer", "adversarial_reviewer"),
        target_risk: str = "R2",
        assurance: str = "dual",
    ) -> dict:
        return {
            "schema": "change-harness/reviewer-plan/v0.1",
            "assurance": assurance,
            "target_risk": target_risk,
            "seats": [
                {
                    "seat": seat,
                    "owner": f"owner-{index}",
                    "agent": f"reviewer-{index}",
                    "principal": f"agent:reviewer-{index}",
                    "vendor": f"vendor-{index}",
                    "model_family": f"model-{index}",
                    "framework": f"framework-{index}",
                    "context": f"context-{index}",
                    "execution": "command",
                    "signing": "runtime",
                }
                for index, seat in enumerate(seats, start=1)
            ],
        }

    def add_dual_pair(self) -> None:
        code, _stdout, stderr = self.add(
            "kilo",
            "primary_reviewer",
            public_key=self.key_a,
            principal="agent:kilo",
            vendor="vendor-kilo",
            model_family="model-kilo",
            framework="framework-kilo",
            context="context-kilo",
        )
        self.assertEqual(code, 0, stderr)
        code, _stdout, stderr = self.add(
            "workbuddy",
            "adversarial_reviewer",
            public_key=self.key_b,
            principal="agent:workbuddy",
            vendor="vendor-workbuddy",
            model_family="model-workbuddy",
            framework="framework-workbuddy",
            context="context-workbuddy",
        )
        self.assertEqual(code, 0, stderr)

    def test_dual_two_of_two_r2_plan_status_and_registry_readiness(self) -> None:
        from change_harness.review import reviewer_onboarding

        document = reviewer_onboarding.reviewer_setup(
            self.repo, plan=self.dual_plan()
        )
        self.assertTrue(document["ok"])
        self.assertEqual(document["assurance"], "dual")
        self.assertEqual(document["reviewer_count"], 2)
        self.assertEqual(len(document["handoff"]), 2)
        written = json.loads(
            (self.repo / ".change-harness" / "reviewer-plan.json").read_text(
                "utf-8"
            )
        )
        self.assertEqual(written["assurance"], "dual")
        self.assertEqual(written["reviewer_count"], 2)
        self.assertEqual(len(written["seats"]), 2)

        write_text(
            self.repo / "root" / "review-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/review-policy/v0.1",
                    "assurance": "dual",
                    "allowed_seats": [
                        "primary_reviewer",
                        "adversarial_reviewer",
                    ],
                    "rules": {"R2": {"required": 2, "of": 2, "waivers": []}},
                }
            ),
        )
        self.add_dual_pair()

        code, status, stderr = self.status()
        self.assertEqual(code, 0, stderr)
        self.assertTrue(status["valid"])
        self.assertTrue(status["complete"])
        self.assertEqual(status["assurance"], "dual")
        self.assertEqual(status["reviewer_count"], 2)
        self.assertEqual(status["required_seats"], 2)
        self.assertEqual(
            [row["seat"] for row in status["seats"]],
            ["primary_reviewer", "adversarial_reviewer"],
        )
        self.assertEqual(status["missing_seats"], [])
        self.assertTrue(status["registry_candidate"]["ready"])

        code, status, stderr = self.status("--write-registry")
        self.assertEqual(code, 0, stderr)
        self.assertTrue(status["registry_candidate"]["written"])
        candidate = json.loads(
            (self.repo / "root" / "seat-registry.json").read_text("utf-8")
        )
        self.assertEqual(len(candidate["bindings"]), 2)
        self.assertEqual(
            [binding["seat"] for binding in candidate["bindings"]],
            ["adversarial_reviewer", "primary_reviewer"],
        )

    def test_dual_assurance_from_consumer_config_supports_kilo_and_workbuddy(self) -> None:
        write_text(
            self.repo / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/pptforge\n"
            "mode: enforce\n"
            "autonomy: R2\n"
            "assurance: dual\n"
            "reviewers:\n"
            "  kilo_reviewer:\n"
            "    principal: agent:kilo\n"
            "  workbuddy_reviewer:\n"
            "    principal: agent:workbuddy\n",
        )
        code, _stdout, stderr = self.add(
            "kilo",
            "kilo_reviewer",
            public_key=self.key_a,
            principal="agent:kilo",
            vendor="vendor-kilo",
            model_family="model-kilo",
            framework="framework-kilo",
            context="context-kilo",
        )
        self.assertEqual(code, 0, stderr)
        code, status, _stderr = self.status()
        self.assertEqual(code, 1)
        self.assertEqual(status["assurance"], "dual")
        self.assertEqual(status["missing_seats"], ["workbuddy_reviewer"])
        code, _stdout, stderr = self.add(
            "workbuddy",
            "workbuddy_reviewer",
            public_key=self.key_b,
            principal="agent:workbuddy",
            vendor="vendor-workbuddy",
            model_family="model-workbuddy",
            framework="framework-workbuddy",
            context="context-workbuddy",
        )
        self.assertEqual(code, 0, stderr)
        code, status, stderr = self.status()
        self.assertEqual(code, 0, stderr)
        self.assertTrue(status["valid"])
        self.assertEqual(status["assurance"], "dual")
        self.assertEqual(
            [row["seat"] for row in status["seats"]],
            ["kilo_reviewer", "workbuddy_reviewer"],
        )

    def test_dual_status_accepts_explicit_assurance_without_plan(self) -> None:
        self.add_dual_pair()

        code, status, stderr = self.status("--assurance", "dual")

        self.assertEqual(code, 0, stderr)
        self.assertTrue(status["valid"])
        self.assertEqual(status["assurance"], "dual")
        self.assertEqual(status["reviewer_count"], 2)

    def test_dual_missing_seat_and_duplicate_vendor_context_are_blocked(self) -> None:
        from change_harness.review import reviewer_onboarding

        reviewer_onboarding.reviewer_setup(self.repo, plan=self.dual_plan())
        code, _stdout, stderr = self.add(
            "kilo",
            "primary_reviewer",
            public_key=self.key_a,
            vendor="shared-vendor",
            model_family="model-kilo",
            framework="framework-kilo",
            context="shared-context",
        )
        self.assertEqual(code, 0, stderr)

        code, status, _stderr = self.status()
        self.assertEqual(code, 1)
        self.assertFalse(status["valid"])
        self.assertFalse(status["complete"])
        self.assertEqual(status["missing_seats"], ["adversarial_reviewer"])

        code, _stdout, stderr = self.add(
            "workbuddy",
            "adversarial_reviewer",
            public_key=self.key_b,
            vendor="shared-vendor",
            model_family="model-workbuddy",
            framework="framework-workbuddy",
            context="shared-context",
        )
        self.assertEqual(code, 0, stderr)
        code, status, _stderr = self.status()
        self.assertEqual(code, 1)
        self.assertFalse(status["valid"])
        self.assertEqual(
            {item["dimension"] for item in status["independence"]["duplicates"]},
            {"vendor", "context"},
        )

    def test_dual_plan_rejects_duplicate_seat_vendor_context_and_bad_counts(self) -> None:
        from change_harness.review import reviewer_onboarding

        cases: list[dict] = []
        duplicate_seat = self.dual_plan()
        duplicate_seat["seats"][1]["seat"] = duplicate_seat["seats"][0]["seat"]
        cases.append(duplicate_seat)
        duplicate_vendor = self.dual_plan()
        duplicate_vendor["seats"][1]["vendor"] = duplicate_vendor["seats"][0]["vendor"]
        cases.append(duplicate_vendor)
        duplicate_context = self.dual_plan()
        duplicate_context["seats"][1]["context"] = duplicate_context["seats"][0]["context"]
        cases.append(duplicate_context)
        cases.append(self.dual_plan(seats=("primary_reviewer",)))
        cases.append(
            self.dual_plan(
                seats=("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
            )
        )
        cases.append(self.dual_plan(target_risk="R3"))
        cases.append(self.dual_plan(assurance="single"))

        for plan in cases:
            with self.subTest(plan=plan), self.assertRaises(
                reviewer_onboarding.ReviewerOnboardingError
            ):
                reviewer_onboarding.build_reviewer_plan(plan)

    def test_dual_blocks_root_required_c0_policy_fail_closed(self) -> None:
        from change_harness.review import reviewer_onboarding

        reviewer_onboarding.reviewer_setup(self.repo, plan=self.dual_plan())
        self.add_dual_pair()
        write_text(
            self.repo / "root" / "review-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/review-policy/v0.1",
                    "allowed_seats": list(SEATS),
                    "rules": {
                        "R2": {"required": 2, "of": 2},
                        "C0": {"required": 3, "of": 3, "root": True},
                    },
                }
            ),
        )

        code, status, _stderr = self.status()

        self.assertEqual(code, 1)
        self.assertFalse(status["valid"])
        self.assertTrue(
            any(
                "C0 requires 3-of-3" in error and "only 2" in error
                for error in status["errors"]
            ),
            status["errors"],
        )

    def test_default_plan_and_status_preserve_three_seat_behavior(self) -> None:
        from change_harness.review import reviewer_onboarding

        plan = self.valid_plan()
        self.assertNotIn("assurance", plan)
        document = reviewer_onboarding.reviewer_setup(self.repo, plan=plan)

        self.assertEqual(document["assurance"], "triple")
        self.assertEqual(document["reviewer_count"], 3)
        self.assertEqual(len(document["handoff"]), 3)
        written = json.loads(
            (self.repo / ".change-harness" / "reviewer-plan.json").read_text(
                "utf-8"
            )
        )
        self.assertEqual(written["assurance"], "triple")
        self.assertEqual(written["reviewer_count"], 3)

        self.add_three()
        code, status, stderr = self.status()
        self.assertEqual(code, 0, stderr)
        self.assertTrue(status["valid"])
        self.assertEqual(status["assurance"], "triple")
        self.assertEqual(status["required_seats"], 3)
        self.assertEqual([row["seat"] for row in status["seats"]], list(SEATS))

    def fake_cosign(self) -> Path:
        path = self.tmp / "fake-cosign"
        script = f"""#!/usr/bin/env python3
import os
import pathlib
import sys

if sys.argv[1:2] != ["generate-key-pair"]:
    raise SystemExit(2)
prefix = pathlib.Path(sys.argv[sys.argv.index("--output-key-prefix") + 1])
if os.environ.get("COSIGN_PASSWORD") != "test-password":
    print("bad password", file=sys.stderr)
    raise SystemExit(3)
pathlib.Path(str(prefix) + ".key").write_text(
    "-----BEGIN ENCRYPTED COSIGN PRIVATE KEY-----\\nSECRET-MATERIAL\\n"
    "-----END ENCRYPTED COSIGN PRIVATE KEY-----\\n",
    encoding="utf-8",
)
pathlib.Path(str(prefix) + ".pub").write_text({PUBLIC_KEY_C!r}, encoding="utf-8")
"""
        path.write_text(script, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return path


if __name__ == "__main__":
    unittest.main()
