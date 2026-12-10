from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "src"))
HAVE_NACL = importlib.util.find_spec("nacl") is not None


def load_tool(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


attest = load_tool("gh_aw_attest_under_test", "scripts/ops/gh_aw/attest.py")
gh_check = load_tool("gh_aw_check_under_test", "tools/gh_aw/check_workflow.py")

from change_harness.evidence.dsse import PAYLOAD_TYPE, envelope_statement, pae  # noqa: E402

REPO = "Agentic-Harness-Stack/change-harness"
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
DIGEST = "sha256:" + "d" * 64
ISSUED = "2026-11-25T04:00:00Z"
EXPIRES = "2026-11-25T05:00:00Z"
NONCE = "nonce-1"


def claim_value(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema": attest.SCHEMA,
        "recommendation": "NO_FINDINGS",
        "findings": [],
        "subject_claim": {
            "repo": REPO,
            "pr_number": 42,
            "base_sha": BASE,
            "head_sha": HEAD,
            "tree_sha": TREE,
        },
        "authorizes_merge": False,
    }
    value.update(overrides)
    return value


def context_value(**overrides: object) -> object:
    values: dict[str, object] = {
        "repo": REPO,
        "change_id": "ch-1",
        "pr_number": 42,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "run_id": 123,
        "run_attempt": 1,
        "workflow_ref": (
            f"{REPO}/.github/workflows/doc-harness-reviewer.lock.yml"
            "@refs/heads/main"
        ),
        "event_name": "pull_request",
        "workflow_digest": DIGEST,
        "lock_digest": DIGEST,
        "policy_digest": DIGEST,
        "seat_registry_digest": DIGEST,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "model_claim": "model-a",
        "model_provenance": "self_reported",
        "detection_disposition": "clean",
        "authority_set_hash": DIGEST,
    }
    values.update(overrides)
    return attest.TrustedContext(**values)


def make_test_key(tmp: Path, seed: bytes | None = None) -> tuple[Path, bytes]:
    from nacl.signing import SigningKey

    material = seed or os.urandom(32)
    path = tmp / "gh-aw-test.seed"
    path.write_bytes(material)
    return path, bytes(SigningKey(material).verify_key)


def build_document(
    tmp: Path,
    *,
    claim: object | None = None,
    context: object | None = None,
    key: Path | None = None,
    **overrides: object,
) -> dict[str, object]:
    key_path = key or make_test_key(tmp)[0]
    return attest.build_attestation(
        claim=claim_value() if claim is None else claim,
        context=context_value() if context is None else context,
        signer=attest.Ed25519TestSigner(key_path),
        issued_at=overrides.pop("issued_at", ISSUED),
        expires_at=overrides.pop("expires_at", EXPIRES),
        nonce=overrides.pop("nonce", NONCE),
    )


def cli_args(
    tmp: Path,
    *,
    claim_path: Path | None = None,
    out: Path | None = None,
    key: Path | None = None,
    **overrides: object,
) -> list[str]:
    claim_path = claim_path or tmp / "claim.json"
    if not claim_path.exists():
        claim_path.write_text(json.dumps(claim_value()), encoding="utf-8")
    out = out or tmp / "attestation.json"
    values: dict[str, object] = {
        "--claim": claim_path,
        "--out": out,
        "--repo": REPO,
        "--change-id": "ch-1",
        "--pr-number": "42",
        "--base-sha": BASE,
        "--head-sha": HEAD,
        "--tree-sha": TREE,
        "--run-id": "123",
        "--run-attempt": "1",
        "--workflow-ref": (
            f"{REPO}/.github/workflows/doc-harness-reviewer.lock.yml"
            "@refs/heads/main"
        ),
        "--event-name": "pull_request",
        "--workflow-digest": DIGEST,
        "--lock-digest": DIGEST,
        "--policy-digest": DIGEST,
        "--seat-registry-digest": DIGEST,
        "--seat": "reviewer-1",
        "--principal": "agent-alpha",
        "--vendor": "vendor-a",
        "--model-family": "model-a",
        "--framework": "framework-a",
        "--context": "ctx-a",
        "--model-claim": "model-a",
        "--model-provenance": "self_reported",
        "--detection-disposition": "clean",
        "--authority-set-hash": DIGEST,
        "--issued-at": ISSUED,
        "--expires-at": EXPIRES,
        "--nonce": NONCE,
    }
    if key is not None:
        values["--test-key"] = key
    values.update(overrides)
    argv: list[str] = []
    for name, value in values.items():
        argv.extend([name, str(value)])
    return argv


class ClaimValidationTests(unittest.TestCase):
    def test_valid_claim_passes(self) -> None:
        validated = attest.validate_claim(claim_value())

        self.assertEqual(validated["schema"], attest.SCHEMA)
        self.assertEqual(validated["recommendation"], "NO_FINDINGS")
        self.assertIs(validated["authorizes_merge"], False)

    def test_non_object_rejected(self) -> None:
        for value in ([], "text", 1, None):
            with self.subTest(value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(value)

    def test_missing_required_fields_rejected(self) -> None:
        for name in ("schema", "recommendation", "findings", "authorizes_merge"):
            value = claim_value()
            del value[name]
            with self.subTest(name=name):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(value)

    def test_forbidden_authority_fields_rejected(self) -> None:
        for name, extra in (
            ("verdict", "APPROVE"),
            ("evidence_digest", DIGEST),
            ("merge", True),
        ):
            with self.subTest(name=name):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(**{name: extra}))

    def test_wrong_schema_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.validate_claim(
                claim_value(schema="change-harness/gh-aw-reviewer-output/v2")
            )

    def test_bad_recommendation_rejected(self) -> None:
        for value in ("APPROVE", "NOOP ", "", 1, [], {}):
            with self.subTest(value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(recommendation=value))

    def test_authorizes_merge_must_be_false(self) -> None:
        for value in (True, 0, "false", None):
            with self.subTest(value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(authorizes_merge=value))

    def test_findings_must_be_a_list(self) -> None:
        for value in (None, {}, "finding", 1):
            with self.subTest(value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(findings=value))

    def test_too_many_findings_rejected(self) -> None:
        finding = {"severity": "info", "file": "a.py", "line": 1, "message": "m"}
        with self.assertRaises(attest.AttestationError):
            attest.validate_claim(
                claim_value(findings=[finding] * (attest.MAX_FINDINGS + 1))
            )

    def test_finding_extra_field_rejected(self) -> None:
        finding = {
            "severity": "info",
            "file": "a.py",
            "line": 1,
            "message": "m",
            "verdict": "APPROVE",
        }
        with self.assertRaises(attest.AttestationError):
            attest.validate_claim(claim_value(findings=[finding]))

    def test_finding_required_fields_rejected(self) -> None:
        base = {"severity": "info", "file": "a.py", "line": 1, "message": "m"}
        for name in base:
            finding = dict(base)
            del finding[name]
            with self.subTest(name=name):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(findings=[finding]))

    def test_bad_finding_values_rejected(self) -> None:
        base = {"severity": "info", "file": "a.py", "line": 1, "message": "m"}
        cases = (
            ("severity", "critical"),
            ("severity", None),
            ("severity", {}),
            ("file", ""),
            ("file", 1),
            ("line", -1),
            ("line", True),
            ("line", "1"),
            ("message", ""),
            ("message", "x" * (attest.MAX_MESSAGE + 1)),
            ("rule_id", 1),
            ("fingerprint", 1),
        )
        for name, value in cases:
            finding = dict(base)
            finding[name] = value
            with self.subTest(name=name, value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(findings=[finding]))

    def test_subject_claim_extra_field_rejected(self) -> None:
        subject = dict(claim_value()["subject_claim"])
        subject["base_ref"] = "main"
        with self.assertRaises(attest.AttestationError):
            attest.validate_claim(claim_value(subject_claim=subject))

    def test_bad_subject_values_rejected(self) -> None:
        base = dict(claim_value()["subject_claim"])
        cases = (
            ("repo", 1),
            ("pr_number", 0),
            ("pr_number", True),
            ("base_sha", "abc"),
            ("head_sha", "A" * 40),
            ("tree_sha", "g" * 40),
        )
        for name, value in cases:
            subject = dict(base)
            subject[name] = value
            with self.subTest(name=name, value=value):
                with self.assertRaises(attest.AttestationError):
                    attest.validate_claim(claim_value(subject_claim=subject))


class LoadClaimTests(unittest.TestCase):
    def test_duplicate_keys_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.json"
            path.write_text('{"schema":"a","schema":"b"}', encoding="utf-8")
            with self.assertRaises(attest.AttestationError) as caught:
                attest.load_claim(path)
        self.assertIn("duplicate JSON key", str(caught.exception))

    def test_invalid_json_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(attest.AttestationError):
                attest.load_claim(path)

    def test_non_utf8_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claim.json"
            path.write_bytes(b"\xff\xfe")
            with self.assertRaises(attest.AttestationError):
                attest.load_claim(path)

    def test_missing_file_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.load_claim(Path("does-not-exist.json"))


class SubjectMismatchTests(unittest.TestCase):
    def test_each_mismatch_is_rejected(self) -> None:
        context = context_value()
        cases = {
            "repo": "other/repo",
            "pr_number": 43,
            "base_sha": "e" * 40,
            "head_sha": "e" * 40,
            "tree_sha": "e" * 40,
        }
        for name, value in cases.items():
            subject = dict(claim_value()["subject_claim"])
            subject[name] = value
            claim = attest.validate_claim(claim_value(subject_claim=subject))
            with self.subTest(name=name):
                with self.assertRaises(attest.AttestationError) as caught:
                    attest.verify_subject(claim, context)
                self.assertIn(name, str(caught.exception))

    def test_missing_subject_claim_is_allowed(self) -> None:
        claim = claim_value()
        del claim["subject_claim"]
        attest.verify_subject(attest.validate_claim(claim), context_value())

    def test_partial_subject_claim_matches(self) -> None:
        claim = claim_value(subject_claim={"head_sha": HEAD})
        attest.verify_subject(attest.validate_claim(claim), context_value())


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class BuildAttestationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_document_structure_and_statement_binding(self) -> None:
        key, _ = make_test_key(self.tmp)
        document = build_document(self.tmp, key=key)
        statement = envelope_statement(document["envelope"])

        self.assertEqual(set(document), {"envelope", "compatibility"})
        self.assertEqual(statement["schema"], attest.ATTESTATION_SCHEMA)
        self.assertEqual(statement["repo"], REPO)
        self.assertEqual(statement["pr_number"], 42)
        self.assertEqual(statement["base_sha"], BASE)
        self.assertEqual(statement["head_sha"], HEAD)
        self.assertEqual(statement["tree_sha"], TREE)
        self.assertEqual(statement["run_id"], 123)
        self.assertEqual(statement["run_attempt"], 1)
        self.assertEqual(statement["event_name"], "pull_request")
        self.assertEqual(statement["recommendation"], "NO_FINDINGS")
        self.assertIs(statement["authorizes_merge"], False)
        self.assertEqual(statement["findings_digest"], attest.findings_digest([]))
        expected_claim_digest = "sha256:" + hashlib.sha256(
            attest.canonical_json(attest.validate_claim(claim_value()))
        ).hexdigest()
        self.assertEqual(statement["claim_digest"], expected_claim_digest)

    def test_signature_verifies_with_ephemeral_public_key(self) -> None:
        from nacl.signing import VerifyKey

        key, public = make_test_key(self.tmp)
        document = build_document(self.tmp, key=key)
        statement = envelope_statement(document["envelope"])
        authentication = pae(PAYLOAD_TYPE, attest.canonical_json(statement))
        raw_signature = base64.b64decode(
            document["envelope"]["signatures"][0]["sig"], validate=True
        )

        VerifyKey(public).verify(authentication, raw_signature)
        self.assertEqual(
            document["compatibility"]["key_id"],
            hashlib.sha256(public).hexdigest(),
        )

    def test_output_is_deterministic(self) -> None:
        key, _ = make_test_key(self.tmp)

        first = json.dumps(build_document(self.tmp, key=key), sort_keys=True)
        second = json.dumps(build_document(self.tmp, key=key), sort_keys=True)

        self.assertEqual(first, second)

    def test_findings_digest_binds_findings(self) -> None:
        key, _ = make_test_key(self.tmp)
        first = build_document(self.tmp, key=key)
        second = build_document(
            self.tmp,
            key=key,
            claim=claim_value(
                findings=[
                    {
                        "severity": "error",
                        "file": "src/a.py",
                        "line": 1,
                        "message": "boom",
                    }
                ]
            ),
        )

        first_statement = envelope_statement(first["envelope"])
        second_statement = envelope_statement(second["envelope"])
        self.assertNotEqual(
            first_statement["findings_digest"], second_statement["findings_digest"]
        )
        self.assertNotEqual(
            first["envelope"]["signatures"][0]["sig"],
            second["envelope"]["signatures"][0]["sig"],
        )

    def test_subject_mismatch_blocks_signing(self) -> None:
        key, _ = make_test_key(self.tmp)
        claim = claim_value(subject_claim={"head_sha": "e" * 40})

        with self.assertRaises(attest.AttestationError):
            build_document(self.tmp, key=key, claim=claim)

    def test_bad_timestamps_rejected(self) -> None:
        key, _ = make_test_key(self.tmp)
        cases = (
            ("bad", EXPIRES),
            (ISSUED, "2026-11-25T04:00:00Z"),
            ("2026-11-25T04:00:00", EXPIRES),
        )
        for issued, expires in cases:
            with self.subTest(issued=issued, expires=expires):
                with self.assertRaises(attest.AttestationError):
                    build_document(
                        self.tmp, key=key, issued_at=issued, expires_at=expires
                    )

    def test_empty_nonce_rejected(self) -> None:
        key, _ = make_test_key(self.tmp)
        with self.assertRaises(attest.AttestationError):
            build_document(self.tmp, key=key, nonce="")

    def test_non_callable_signer_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.build_attestation(
                claim=claim_value(),
                context=context_value(),
                signer=object(),  # type: ignore[arg-type]
                issued_at=ISSUED,
                expires_at=EXPIRES,
                nonce=NONCE,
            )


class TrustedContextTests(unittest.TestCase):
    def test_context_rejects_bad_values(self) -> None:
        cases = (
            {"repo": ""},
            {"change_id": ""},
            {"pr_number": 0},
            {"base_sha": "abc"},
            {"head_sha": "A" * 40},
            {"tree_sha": "g" * 40},
            {"run_id": 0},
            {"run_attempt": 0},
            {"event_name": "push"},
            {"workflow_digest": "deadbeef"},
            {"lock_digest": "sha256:short"},
            {"model_provenance": "made_up"},
            {"detection_disposition": "approved"},
            {"authority_set_hash": "sha256:short"},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(attest.AttestationError):
                    context_value(**overrides)


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class SignerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_key_id_is_public_key_digest(self) -> None:
        key, public = make_test_key(self.tmp)
        signer = attest.Ed25519TestSigner(key)

        self.assertEqual(signer.key_id, hashlib.sha256(public).hexdigest())

    def test_signing_is_deterministic(self) -> None:
        key, _ = make_test_key(self.tmp)
        signer = attest.Ed25519TestSigner(key)

        self.assertEqual(signer(b"payload"), signer(b"payload"))

    def test_repr_redacts_key_path(self) -> None:
        key, _ = make_test_key(self.tmp)
        self.assertNotIn(str(key), repr(attest.Ed25519TestSigner(key)))

    def test_missing_key_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.Ed25519TestSigner(self.tmp / "missing.seed").key_id

    def test_pem_material_rejected(self) -> None:
        key = self.tmp / "cosign.key"
        key.write_text("-----BEGIN PRIVATE KEY-----\nabc\n", encoding="utf-8")

        with self.assertRaises(attest.AttestationError) as caught:
            attest.Ed25519TestSigner(key).key_id
        self.assertIn("PEM", str(caught.exception))

    def test_wrong_length_rejected(self) -> None:
        key = self.tmp / "short.seed"
        key.write_bytes(b"x" * 16)

        with self.assertRaises(attest.AttestationError):
            attest.Ed25519TestSigner(key).key_id

    def test_key_under_root_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError) as caught:
            attest.Ed25519TestSigner(REPO_ROOT / "root" / "README.md").key_id
        self.assertIn("root/", str(caught.exception))

    def test_env_loading(self) -> None:
        key, _ = make_test_key(self.tmp)
        signer = attest.load_test_signer(
            environ={attest.TEST_KEY_ENV: str(key)}
        )

        self.assertTrue(signer.key_id)

    def test_production_env_rejected(self) -> None:
        for name in attest.PRODUCTION_KEY_ENVS:
            with self.subTest(name=name):
                with self.assertRaises(attest.AttestationError):
                    attest.load_test_signer(
                        env_name=name, environ={name: "not-read"}
                    )

    def test_non_test_env_prefix_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.load_test_signer(
                env_name="SOME_KEY", environ={"SOME_KEY": "not-read"}
            )

    def test_missing_env_rejected(self) -> None:
        with self.assertRaises(attest.AttestationError):
            attest.load_test_signer(env_name=attest.TEST_KEY_ENV, environ={})


@unittest.skipUnless(HAVE_NACL, "PyNaCl is an optional signer dependency")
class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_cli_writes_deterministic_attestation(self) -> None:
        key, _ = make_test_key(self.tmp)
        first = self.tmp / "first.json"
        second = self.tmp / "second.json"
        first_stdout = io.StringIO()
        first_stderr = io.StringIO()
        second_stdout = io.StringIO()
        second_stderr = io.StringIO()

        with contextlib.redirect_stdout(first_stdout), contextlib.redirect_stderr(first_stderr):
            first_code = attest.main(cli_args(self.tmp, out=first, key=key))
        with contextlib.redirect_stdout(second_stdout), contextlib.redirect_stderr(second_stderr):
            second_code = attest.main(cli_args(self.tmp, out=second, key=key))

        self.assertEqual(first_code, 0, first_stderr.getvalue())
        self.assertEqual(second_code, 0, second_stderr.getvalue())
        self.assertEqual(first.read_bytes(), second.read_bytes())
        summary = json.loads(first_stdout.getvalue())
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["recommendation"], "NO_FINDINGS")
        self.assertTrue(summary["findings_digest"].startswith("sha256:"))

    def test_cli_uses_test_key_env(self) -> None:
        key, _ = make_test_key(self.tmp)
        stdout = io.StringIO()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = attest.main(
                cli_args(self.tmp, key=None),
                environ={attest.TEST_KEY_ENV: str(key)},
            )

        self.assertEqual(code, 0, stderr.getvalue())
        self.assertTrue((self.tmp / "attestation.json").is_file())

    def test_cli_refuses_production_env(self) -> None:
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = attest.main(
                cli_args(
                    self.tmp,
                    key=None,
                    **{"--test-key-env": "CHANGE_HARNESS_ATTEST_KEY"},
                ),
                environ={"CHANGE_HARNESS_ATTEST_KEY": "not-read"},
            )

        self.assertEqual(code, 1)
        self.assertIn("test key env", stderr.getvalue())
        self.assertFalse((self.tmp / "attestation.json").exists())

    def test_cli_refuses_out_equal_to_key(self) -> None:
        key, _ = make_test_key(self.tmp)
        before = key.read_bytes()
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = attest.main(cli_args(self.tmp, out=key, key=key))

        self.assertEqual(code, 1)
        self.assertEqual(key.read_bytes(), before)

    def test_cli_rejects_malformed_claim(self) -> None:
        key, _ = make_test_key(self.tmp)
        claim_path = self.tmp / "bad.json"
        claim_path.write_text('{"schema": "x"}', encoding="utf-8")
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = attest.main(cli_args(self.tmp, claim_path=claim_path, key=key))

        self.assertEqual(code, 1)
        self.assertFalse((self.tmp / "attestation.json").exists())

    def test_cli_rejects_subject_mismatch(self) -> None:
        key, _ = make_test_key(self.tmp)
        claim_path = self.tmp / "mismatch.json"
        claim_path.write_text(
            json.dumps(claim_value(subject_claim={"head_sha": "e" * 40})),
            encoding="utf-8",
        )
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = attest.main(cli_args(self.tmp, claim_path=claim_path, key=key))

        self.assertEqual(code, 1)
        self.assertIn("head_sha", stderr.getvalue())
        self.assertFalse((self.tmp / "attestation.json").exists())

    def test_helper_has_no_network_or_process_imports(self) -> None:
        source = (REPO_ROOT / "scripts" / "ops" / "gh_aw" / "attest.py").read_text(
            encoding="utf-8"
        )

        for token in (
            "import socket",
            "import urllib",
            "import http.client",
            "import requests",
            "import subprocess",
        ):
            self.assertNotIn(token, source)


VALID_ATTEST = (REPO_ROOT / "examples" / "gh-aw" / "gh-aw-attest.yml").read_text(
    encoding="utf-8"
)
VALID_REVIEWER = (
    REPO_ROOT / "examples" / "gh-aw" / "doc-harness-reviewer.md"
).read_text(encoding="utf-8")


class StaticCheckTests(unittest.TestCase):
    def check_attest(self, text: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gh-aw-attest.yml"
            path.write_text(text, encoding="utf-8")
            return gh_check.check_attestation_workflow(path)

    def check_reviewer(self, text: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewer.md"
            path.write_text(text, encoding="utf-8")
            return gh_check.check_source(path)

    def test_template_passes(self) -> None:
        self.assertEqual(self.check_attest(VALID_ATTEST), [])

    def test_pr_head_checkout_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace(
                "ref: ${{ github.event.repository.default_branch }}",
                "ref: ${{ github.event.pull_request.head.sha }}",
            )
        )

        self.assertTrue(any("PR head" in error for error in errors))

    def test_inline_pr_head_ref_rejected(self) -> None:
        text = VALID_ATTEST.replace(
            "      - name: Download the untrusted reviewer claim",
            "      - name: inline checkout\n"
            "        uses: actions/checkout@<40-hex-pin>\n"
            '        with: {ref: "${{ github.event.pull_request.head.sha }}"}\n'
            "\n"
            "      - name: Download the untrusted reviewer claim",
        )
        errors = self.check_attest(text)

        self.assertTrue(any("PR head" in error for error in errors))

    def test_pull_request_target_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("workflow_run:", "pull_request_target:")
        )

        self.assertTrue(
            any("pull_request_target" in error for error in errors)
        )

    def test_missing_persist_credentials_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("          persist-credentials: false\n", "")
        )

        self.assertTrue(any("persist-credentials" in error for error in errors))

    def test_persist_credentials_true_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace(
                "persist-credentials: false", "persist-credentials: true"
            )
        )

        self.assertTrue(any("persist" in error for error in errors))

    def test_write_permission_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("contents: read", "contents: write", 1)
        )

        self.assertTrue(any("contents: write" in error for error in errors))

    def test_missing_environment_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("environment: admission", "environment: none")
        )

        self.assertTrue(any("admission" in error for error in errors))

    def test_missing_id_token_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("id-token: write", "id-token: read")
        )

        self.assertTrue(any("id-token" in error for error in errors))

    def test_merge_constructs_rejected(self) -> None:
        for construct in (
            "merge-pull-request: true",
            "create-pull-request: true",
            "gh pr merge 1",
            "gh pr review --approve",
        ):
            text = VALID_ATTEST.replace(
                "name: gh-aw-attest", f"name: gh-aw-attest\n# {construct}"
            )
            with self.subTest(construct=construct):
                errors = self.check_attest(text)
                self.assertTrue(
                    any("forbidden construct" in error for error in errors)
                )

    def test_secrets_reference_rejected(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace(
                "CHANGE_HARNESS_TEST_SIGNING_KEY:",
                "REVIEWER_KEY: ${{ secrets.REVIEWER_KEY }}\n"
                "          CHANGE_HARNESS_TEST_SIGNING_KEY:",
            )
        )

        self.assertTrue(any("secrets" in error for error in errors))

    def test_download_step_required(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace(
                "actions/download-artifact@", "download-artifact@"
            )
        )

        self.assertTrue(any("download" in error for error in errors))

    def test_helper_reference_required(self) -> None:
        errors = self.check_attest(
            VALID_ATTEST.replace("scripts/ops/gh_aw/attest.py", "attest.py")
        )

        self.assertTrue(
            any("scripts/ops/gh_aw/attest.py" in error for error in errors)
        )

    def test_reviewer_pr_head_reference_rejected(self) -> None:
        text = VALID_REVIEWER.replace(
            "strict: true",
            "strict: true\nref: ${{ github.event.pull_request.head.sha }}",
        )
        errors = self.check_reviewer(text)

        self.assertTrue(any("PR head" in error for error in errors))

    def test_reviewer_merge_construct_rejected(self) -> None:
        text = VALID_REVIEWER.replace(
            "  create-check-run:",
            "  merge-pull-request:\n    max: 1\n  create-check-run:",
        )
        errors = self.check_reviewer(text)

        self.assertTrue(any("merge-pull-request" in error for error in errors))

    def test_reviewer_secret_reference_rejected(self) -> None:
        text = VALID_REVIEWER.replace(
            "  actions: read",
            "  actions: read\n  env:\n    TOKEN: ${{ secrets.REVIEWER_KEY }}",
        )
        errors = self.check_reviewer(text)

        self.assertTrue(any("secrets" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
