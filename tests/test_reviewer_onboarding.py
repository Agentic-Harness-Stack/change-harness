"""Tests for the deterministic reviewer onboarding and status wizard."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from change_harness import cli
from change_harness.reviewer_onboarding import (
    ReviewerOnboardingError,
    add_reviewer,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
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
