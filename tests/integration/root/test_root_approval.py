"""ADR 0013: the C0 root-approval path in ``verify_documents``.

The fixture below is a *correct* approval built from the same primitives the
owner's offline flow uses: ``digest`` for both digests, the canonical-JSON bytes
``ch root sign`` signs, and the frozen ``change-harness/root-signature/v0.1``
sidecar shape. The verifier is injected, so the suite never needs cosign.

Every negative vector changes exactly one field of that fixture, so a failure
names the binding it broke rather than "something is wrong".
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.verification import root_approval
from change_harness.policy import load_policy
from change_harness.verification.verify import (
    C0_APPROVAL_ERROR,
    digest,
    verify_documents,
)

sys.path.insert(0, str(TESTS_ROOT))
from helpers import (  # noqa: E402
    add_complete_admission,
    make_bundle,
    make_permit,
)

REPO_ROOT = repo_root()
SCHEMA_PATH = REPO_ROOT / "spec/admission/schemas/root-approval.schema.json"
POLICY_PATH = REPO_ROOT / "policies/universal.policy.json"
KEY_ID = "root-2026-01"
#: ``make_permit`` expires at 2026-11-22T00:12:00Z. The approval window must
#: sit inside the permit's, so the vectors below only ever vary the field under
#: test.
NOW = datetime(2026, 11, 22, 0, 5, tzinfo=UTC)

#: A path the universal floor classifies C0 (unmatched paths fail closed to its
#: default_risk C0), plus one it does not.
C0_PATH = "scripts/build_root_approval.py"
NON_C0_PATH = "docs/adr/0013-c0-change-approval-path.md"


def _policy() -> dict:
    return load_policy(POLICY_PATH)


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))


def _signing_bytes(document: dict) -> bytes:
    """The bytes the root signature covers and the verifier re-checks.

    Delegates to the production function so build and verify in the suite can
    never drift from the real ``signature``-stripped canonical form.
    """

    return root_approval.approval_signing_bytes(document)


def _file_bytes(document: dict) -> bytes:
    """The full canonical file contents, including the ``signature`` field."""

    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _good_signer(payload: bytes, signature: str) -> bool:
    return signature == "test-signature"


def make_c0_pair(
    *,
    permit: dict,
    policy: dict | None = None,
    paths: list[str] | None = None,
    envelope_overrides: dict | None = None,
) -> tuple[dict, dict]:
    base_policy = policy if policy is not None else _policy()
    classify = root_approval.default_classifier(base_policy)
    changed = paths if paths is not None else [C0_PATH, NON_C0_PATH]
    document = {
        "schema": "change-harness/root-approval/v0.1",
        "repo": permit["repo"],
        "base_sha": permit["base_sha"],
        "head_sha": permit["head_sha"],
        "result_tree_sha": permit["result_tree_sha"],
        "c0_paths_digest": root_approval.c0_paths_digest(base_policy, classify, changed),
        "policy_digest": root_approval.policy_digest(base_policy),
        "epoch": 1,
        "nonce": "0123456789abcdef0123456789abcdef",
        "approved_at": "2026-11-22T00:00:00Z",
        "expires_at": "2026-11-23T00:00:00Z",
        "root_key_id": KEY_ID,
        "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "test-signature"},
    }
    payload = _signing_bytes(document)
    envelope = {
        "schema": "change-harness/root-signature/v0.1",
        "document": "root-approval.json",
        "key_id": KEY_ID,
        "fingerprint": "sha256:" + hashlib.sha256(payload).hexdigest(),
        "signature": "test-signature",
    }
    if envelope_overrides:
        envelope.update(envelope_overrides)
    return document, envelope


def make_c0_case() -> tuple[dict, dict, dict, dict]:
    bundle = make_bundle()
    bundle["policy"]["risk_class"] = "C0"
    authority = add_complete_admission(bundle)
    permit = make_permit(bundle)
    permit["risk_class"] = "C0"
    permit["authority_set_hash"] = authority
    document, envelope = make_c0_pair(permit=permit)
    return bundle, permit, document, envelope


def c0_errors(
    bundle: dict,
    permit: dict,
    document: dict | None,
    envelope: dict | None,
    *,
    verifier=_good_signer,
    epoch: int | None = 1,
    key_id: str | None = KEY_ID,
    paths: list[str] | None = None,
    now: datetime = NOW,
    bindings: dict | None = None,
) -> list[str]:
    return verify_documents(
        bundle,
        permit,
        now=now,
        live_bindings=bindings,
        root_approval=document,
        root_approval_bundle=envelope,
        root_cosign_verifier=verifier,
        root_key_id=key_id,
        root_approval_paths=paths if paths is not None else [C0_PATH, NON_C0_PATH],
        root_approval_schema=_schema(),
        root_approval_policy=_policy(),
        root_approval_epoch=epoch,
    )


class C0ApprovalTests(unittest.TestCase):
    def test_c0_requires_root_approval(self) -> None:
        """The original test, kept: absence still fails with the same string."""

        bundle, permit, _, _ = make_c0_case()
        self.assertIn(
            C0_APPROVAL_ERROR,
            c0_errors(bundle, permit, None, None),
        )

    def test_complete_c0_approval_passes(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        self.assertEqual(c0_errors(bundle, permit, document, envelope), [])

    def test_single_owner_uses_root_approval_even_when_threshold_policy_present(self) -> None:
        policy = load_policy(REPO_ROOT / "policies/change-harness.policy.json")
        self.assertEqual(policy.get("c0_profile"), "single-owner")
        self.assertIn("c0_approval", policy)
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        permit["authority_set_hash"] = authority
        paths = ["root/trustees.yaml", "docs/a.md"]
        document, envelope = make_c0_pair(permit=permit, policy=policy, paths=paths)
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=document,
            root_approval_bundle=envelope,
            root_cosign_verifier=_good_signer,
            root_key_id=KEY_ID,
            root_approval_paths=paths,
            root_approval_schema=_schema(),
            root_approval_policy=policy,
            root_approval_epoch=1,
        )
        self.assertEqual(errors, [])

    def test_single_owner_missing_root_approval_fails_closed(self) -> None:
        policy = load_policy(REPO_ROOT / "policies/change-harness.policy.json")
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        permit["authority_set_hash"] = authority
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval_policy=policy,
            root_approval_paths=["root/trustees.yaml"],
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("root-approval document is required" in e for e in errors))

    def test_c0_document_without_bundle_fails(self) -> None:
        """Vector 1: the pair is atomic (ADR 0013 §7)."""

        bundle, permit, document, _ = make_c0_case()
        errors = c0_errors(bundle, permit, document, None)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("signature bundle is required" in item for item in errors), errors
        )

    def test_recorded_c0_binding_must_match_verified_approval(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        permit["root_key_id"] = KEY_ID
        permit["c0_approval_digest"] = root_approval.approval_payload_digest(document)
        self.assertEqual(c0_errors(bundle, permit, document, envelope), [])
        permit["c0_approval_digest"] = "sha256:" + "0" * 64
        errors = c0_errors(bundle, permit, document, envelope)
        self.assertIn(
            "permit c0_approval_digest does not match the verified root approval",
            errors,
        )
        permit["c0_approval_digest"] = root_approval.approval_payload_digest(document)
        permit["root_key_id"] = "root-other"
        errors = c0_errors(bundle, permit, document, envelope)
        self.assertIn(
            "permit root_key_id does not match the verified root approval",
            errors,
        )

    def test_c0_approval_for_another_head_fails(self) -> None:
        """Vector 2: one character off the head must fail closed."""

        bundle, permit, document, envelope = make_c0_case()
        moved = dict(document)
        moved["head_sha"] = ("f" if document["head_sha"][0] != "f" else "e") + document[
            "head_sha"
        ][1:]
        errors = c0_errors(bundle, permit, moved, envelope)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("head_sha does not match the change" in item for item in errors), errors
        )

    def test_c0_approval_with_wrong_c0_paths_digest_fails(self) -> None:
        """Vector 3: approving a C0 set, then editing the list."""

        bundle, permit, document, envelope = make_c0_case()
        tampered = dict(document)
        tampered["c0_paths_digest"] = digest({"c0": []})
        errors = c0_errors(bundle, permit, tampered, envelope)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("c0_paths_digest" in item for item in errors), errors
        )

    def test_c0_approval_with_unknown_field_fails(self) -> None:
        """Vector 4: additionalProperties: false is enforced."""

        bundle, permit, document, envelope = make_c0_case()
        widened = dict(document)
        widened["paths"] = ["src/change_harness/verify.py"]
        errors = c0_errors(bundle, permit, widened, envelope)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("paths is not allowed" in item for item in errors), errors)

    def test_c0_approval_with_bad_signature_fails(self) -> None:
        """Vector 5: signature verified, never trusted as a label."""

        bundle, permit, document, envelope = make_c0_case()
        errors = c0_errors(bundle, permit, document, envelope, verifier=lambda _p, _s: False)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("signature did not verify" in item for item in errors), errors)

    def test_c0_approval_with_missing_cosign_fails(self) -> None:
        """Vector 6: no verifier is `unavailable`, which is an error."""

        bundle, permit, document, envelope = make_c0_case()
        errors = c0_errors(bundle, permit, document, envelope, verifier=None)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("cannot be checked" in item for item in errors), errors)

    def test_c0_approval_after_epoch_bump_fails(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        errors = c0_errors(bundle, permit, document, envelope, epoch=2)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("epoch" in item for item in errors), errors)

    def test_revoked_root_key_rejects_c0_approval(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        bindings = {
            "epoch": permit["epoch"],
            "revocation_digest": permit["revocation_digest"],
            "gate_digest": permit["gate_digest"],
            "revoked_key_ids": (KEY_ID,),
        }
        errors = c0_errors(bundle, permit, document, envelope, bindings=bindings)
        self.assertTrue(any("revoked" in item for item in errors), errors)

    def test_c0_approval_expired_fails(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        errors = c0_errors(
            bundle, permit, document, envelope, now=datetime(2026, 11, 24, tzinfo=UTC)
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("expired" in item for item in errors), errors)

    def test_c0_approval_with_too_long_ttl_fails(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        long_lived = dict(document)
        long_lived["expires_at"] = "2026-11-27T00:00:01Z"
        errors = c0_errors(bundle, permit, long_lived, envelope)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("72 hours" in item for item in errors), errors)

    def test_c0_approval_with_wrong_key_id_fails(self) -> None:
        bundle, permit, document, envelope = make_c0_case()
        errors = c0_errors(bundle, permit, document, envelope, key_id="root-2019-09")
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("not the trusted root key" in item for item in errors), errors)

    def test_c0_approval_bundle_must_bind_these_bytes(self) -> None:
        bundle, permit, document, _ = make_c0_case()
        _, other_envelope = make_c0_pair(permit={**permit, "head_sha": "d" * 40})
        errors = c0_errors(bundle, permit, document, other_envelope)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("does not bind the signed payload" in item for item in errors), errors
        )

    def test_renamed_c0_path_cannot_shrink_the_c0_set(self) -> None:
        """A rename reports only the new name; the caller must pass both sides.

        Without ``--no-renames`` path names, moving a C0 file out of a C0
        pattern would drop it from the recomputed set while the approval still
        claims the old digest -- or, worse, the new digest would silently match
        a smaller C0 set.
        """

        bundle, permit, document, envelope = make_c0_case()
        # The approval was built over the full name set.
        errors = c0_errors(bundle, permit, document, envelope)
        self.assertEqual(errors, [])
        # A consumer that passes only the new name sees a different C0 set.
        errors = c0_errors(
            bundle,
            permit,
            document,
            envelope,
            paths=[NON_C0_PATH],
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("c0_paths_digest" in item for item in errors), errors)

    def test_non_c0_permit_ignores_the_approval_arguments(self) -> None:
        bundle = make_bundle()
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(
            verify_documents(
                bundle,
                permit,
                now=NOW,
                root_approval=None,
                root_approval_bundle=None,
                root_cosign_verifier=None,
                root_key_id=None,
            ),
            [],
        )


class RootApprovalModuleTests(unittest.TestCase):
    def test_schema_reader_accepts_the_real_document(self) -> None:
        _, permit, document, _ = make_c0_case()
        self.assertEqual(
            root_approval._schema_errors(document, _schema()),
            [],
        )

    def test_schema_reader_rejects_short_nonce(self) -> None:
        _, _, document, _ = make_c0_case()
        bad = dict(document, nonce="short")
        reasons = root_approval._schema_errors(bad, _schema())
        self.assertTrue(any("nonce" in reason for reason in reasons), reasons)

    def test_schema_reader_fails_closed_on_unknown_keyword(self) -> None:
        schema = dict(_schema())
        schema["dependentRequired"] = {}
        with self.assertRaises(root_approval.RootApprovalError):
            root_approval._schema_errors({}, schema)

    def test_missing_cosign_names_the_tool_and_the_remedy(self) -> None:
        """② `unavailable` must not read as "trust could not be established".

        `ch root verify` with no cosign used to print `unavailable` plus a raw
        ``[WinError 2]``/``FileNotFoundError``. A newcomer cannot tell "this
        machine has no cosign" from "the trust chain is broken". The verdict
        stays fail-closed -- still unavailable, still not ok -- but the detail
        names the missing tool and one thing to do about it.
        """

        from unittest import mock

        bundle, permit, document, envelope = make_c0_case()
        errors = root_approval.inspect(
            document_path=None,
            bundle_path=None,
            target={},
            base_tree=REPO_ROOT,
            epoch=1,
            root_key_id=KEY_ID,
            public_key=None,
            public_key_digest=None,
        )
        self.assertEqual(errors, ["root-approval document was not supplied"])

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        document_path = directory / "root-approval.json"
        document_path.write_bytes(_file_bytes(document))
        bundle_path = directory / "root-approval.bundle"
        bundle_path.write_text(json.dumps(envelope), encoding="utf-8")
        # The key digest is real, so the failure is reached at the cosign step.
        pem = REPO_ROOT / "root" / "trustees.public.pem"
        if not pem.is_file():  # pragma: no cover - the tree always ships it
            self.skipTest("root/trustees.public.pem is not in this tree")
        digest_hex = "sha256:" + hashlib.sha256(pem.read_bytes()).hexdigest()
        target = {
            "repo": permit["repo"],
            "base_sha": permit["base_sha"],
            "head_sha": permit["head_sha"],
            "result_tree_sha": permit["result_tree_sha"],
        }
        with mock.patch("shutil.which", return_value=None):
            errors = root_approval.inspect(
                document_path=document_path,
                bundle_path=bundle_path,
                target=target,
                base_tree=REPO_ROOT,
                epoch=1,
                root_key_id=KEY_ID,
                public_key=pem,
                public_key_digest=digest_hex,
                cosign="cosign-does-not-exist-anywhere",
                now=NOW,
                changed_paths=[C0_PATH, NON_C0_PATH],
            )
        self.assertTrue(
            any("cosign is not on PATH" in item for item in errors),
            f"the missing cosign is not named: {errors}",
        )
        self.assertTrue(
            any("--cosign" in item for item in errors),
            f"no remedy is offered: {errors}",
        )

    def test_verify_result_for_a_missing_cosign_is_still_unavailable(self) -> None:
        """`ch root verify` path: FileNotFoundError becomes an explained unavailable."""

        from change_harness.root import root_sign

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        _, _, document, envelope = make_c0_case()
        document_path = directory / "root-approval.json"
        document_path.write_bytes(_file_bytes(document))
        bundle_path = directory / "root-approval.bundle"
        bundle_path.write_text(
            json.dumps(
                dict(
                    envelope,
                    fingerprint="sha256:"
                    + hashlib.sha256(document_path.read_bytes()).hexdigest(),
                )
            ),
            encoding="utf-8",
        )

        def boom(payload, signature):
            raise FileNotFoundError(2, "The system cannot find the file specified")

        result = root_sign.verify_root_document(
            document_path,
            bundle_path,
            verifier=boom,
        )
        # Fail-closed is unchanged: a missing tool is still unavailable, and
        # unavailable is still not ok. Only the detail is allowed to change.
        self.assertEqual(result.verdict, root_sign.VERDICT_UNAVAILABLE)
        self.assertIn("cosign is not on PATH", result.detail)
        self.assertIn("--cosign", result.detail)

    def test_build_script_document_shape(self) -> None:
        """The builder's output is what the verifier expects, field for field."""

        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "build_root_approval", REPO_ROOT / "scripts" / "build_root_approval.py"
        )
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # The builder and the verifier must agree on the file name a sidecar
        # bundle is validated against (`verify_root_document` compares it to
        # `document.name`), or a correctly signed approval would never verify.
        self.assertEqual(module.DOCUMENT_NAME, "root-approval.json")
        self.assertEqual(
            root_approval.DOCUMENT_NAME, module.DOCUMENT_NAME
        )


if __name__ == "__main__":
    unittest.main()
