"""#1328/#1329: reviewer request binding digest and DSSE artifact shape."""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts"))
if str(REPO / "scripts" / "ops") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts" / "ops"))

import check_admission_inputs  # noqa: E402
import collect_reviewer_attestations  # noqa: E402
import subject_evidence  # noqa: E402
import trusted_evidence  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(repo, "config", "user.name", "test")
    _git(repo, "config", "user.email", "test@example.com")


class ReviewerBindingDigestContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.consumer = self.root / "consumer"
        _init_repo(self.consumer)
        (self.consumer / "docs").mkdir()
        (self.consumer / "docs" / "a.md").write_text("base\n", encoding="utf-8")
        _git(self.consumer, "add", "-A")
        _git(self.consumer, "commit", "-q", "-m", "base")
        self.base_sha = _git(self.consumer, "rev-parse", "HEAD")
        (self.consumer / "src").mkdir()
        (self.consumer / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        (self.consumer / "docs" / "a.md").write_text("head\n", encoding="utf-8")
        _git(self.consumer, "add", "-A")
        _git(self.consumer, "commit", "-q", "-m", "head")
        self.head_sha = _git(self.consumer, "rev-parse", "HEAD")

    def test_template_binding_digest_matches_enforce_formula(self) -> None:
        subject = subject_evidence.build_subject_evidence(
            self.consumer, self.base_sha, self.head_sha, "merge-base"
        )
        digest = subject_evidence.reviewer_evidence_digest(
            repo="owner/consumer",
            change_id="42",
            base_sha=self.base_sha,
            head_sha=self.head_sha,
            subject=subject,
        )
        paths = []
        for item in subject["files"]:
            for key in ("path", "previous_filename"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    paths.append(value)
        binding = {
            "repo": "owner/consumer",
            "change_id": "42",
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "tree_sha": subject["tree_sha"],
            "paths": paths,
        }
        expected = "sha256:" + hashlib.sha256(
            json.dumps(
                binding, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")
        ).hexdigest()
        self.assertEqual(digest, expected)

    def test_subject_evidence_cli_writes_reviewer_binding_digest(self) -> None:
        subject_out = self.root / "subject.json"
        binding_out = self.root / "binding.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / "subject_evidence.py"),
                "--repo", str(self.consumer),
                "--base", self.base_sha,
                "--head", self.head_sha,
                "--baseline", "merge-base",
                "--out", str(subject_out),
                "--reviewer-binding-out", str(binding_out),
                "--binding-repo", "owner/consumer",
                "--binding-change-id", "42",
                "--binding-base-sha", self.base_sha,
                "--binding-head-sha", self.head_sha,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue(completed.stdout)
        binding_document = json.loads(binding_out.read_text(encoding="utf-8"))
        subject = json.loads(subject_out.read_text(encoding="utf-8"))
        self.assertEqual(binding_document["schema"], "change-harness/reviewer-binding/v0.1")
        self.assertEqual(
            binding_document["evidence_bundle_digest"],
            subject_evidence.reviewer_evidence_digest(
                repo="owner/consumer",
                change_id="42",
                base_sha=self.base_sha,
                head_sha=self.head_sha,
                subject=subject,
            ),
        )
        self.assertEqual(binding_document["binding"]["paths"], ["docs/a.md", "src/app.py"])


class ReviewerDSSEArtifactShapeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.payload = {
            "attestation_id": "att-" + "1" * 32,
            "change_id": "42",
            "repo": "owner/consumer",
            "base_sha": BASE,
            "head_sha": HEAD,
            "seat": "primary_reviewer",
            "principal": "agent:primary",
            "vendor": "vendor",
            "model_family": "family",
            "framework": "framework",
            "context": "context",
            "verdict": "APPROVE",
            "issued_at": "2026-12-28T00:00:00Z",
            "expires_at": "2026-12-29T00:00:00Z",
            "tree_sha": "c" * 40,
            "policy_digest": "sha256:" + "4" * 64,
            "evidence_bundle_digest": "sha256:" + "5" * 64,
            "grant_id": None,
        }
        encoded = base64.b64encode(
            json.dumps(self.payload, sort_keys=True).encode("utf-8")
        ).decode("ascii")
        envelope = {
            "payloadType": "application/vnd.in-toto+json",
            "payload": encoded,
            "signatures": [{"sig": "signed-bytes", "keyid": "key-123"}],
        }
        self.attestation = {
            **envelope,
            "envelope": envelope,
            "compatibility": {"key_id": "key-123"},
        }

    def test_collector_and_loaders_accept_flattened_dsse_artifact(self) -> None:
        artifacts = self.root / "artifacts"
        seat_dir = artifacts / "reviewer-evidence-primary_reviewer"
        seat_dir.mkdir(parents=True)
        (seat_dir / "attestation.json").write_text(
            json.dumps(self.attestation), encoding="utf-8"
        )
        collected, errors = collect_reviewer_attestations.parse_artifact_tree(artifacts)
        self.assertEqual(errors, [])
        self.assertEqual(len(collected), 1)
        flattened = collected[0]
        self.assertNotIn("payloadType", flattened)
        self.assertNotIn("envelope", flattened)
        self.assertEqual(flattened["signature"], "signed-bytes")
        self.assertEqual(flattened["key_id"], "key-123")
        normalized = self.root / "attestations.json"
        normalized.write_text(json.dumps(collected), encoding="utf-8")
        parsed = check_admission_inputs.load_attestations(normalized)
        self.assertEqual(parsed[0].signature, "signed-bytes")
        self.assertEqual(parsed[0].key_id, "key-123")
        trusted_errors, trusted_parsed = trusted_evidence.load_attestations(normalized)
        self.assertEqual(trusted_errors, [])
        self.assertEqual(trusted_parsed[0].signature, "signed-bytes")
        self.assertEqual(trusted_parsed[0].key_id, "key-123")

    def test_trusted_evidence_directly_normalizes_dsse_envelopes(self) -> None:
        raw = self.root / "raw.json"
        raw.write_text(json.dumps([self.attestation]), encoding="utf-8")
        errors, parsed = trusted_evidence.load_attestations(raw)
        self.assertEqual(errors, [])
        self.assertEqual(parsed[0].attestation_id, self.payload["attestation_id"])
        self.assertEqual(parsed[0].signature, "signed-bytes")
        self.assertEqual(parsed[0].key_id, "key-123")


class AdmissionInputsWorkflowGuardTests(unittest.TestCase):
    def test_enforce_workflow_guards_empty_admission_inputs(self) -> None:
        text = (REPO / ".github" / "workflows" / "change-harness-enforce.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn(
            '--admission-inputs "${{ steps.quorum-inputs.outputs.admission_inputs }}"',
            text,
        )
        self.assertIn("QUORUM_ADMISSION_INPUTS", text)
        self.assertIn("admission inputs path is missing or empty", text)
        self.assertIn("admission inputs path is not a regular file", text)


if __name__ == "__main__":
    unittest.main()
