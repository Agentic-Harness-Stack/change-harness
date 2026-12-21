"""ADR 0013 §6 end-to-end: an uploaded approval admits, its absence does not.

The C0 verifier (``tests/test_root_approval.py``) proves ``verify_documents``
reads a document correctly *given* one. This file proves the other half: the
path that puts a document where the verdict job looks.

Everything here runs the real components, not stubs of them:

* the real ``ch root upload-approval`` CLI, with only the HTTP transport
  replaced by the documented ``gh api`` call it would make (the body is
  captured, never sent);
* the real workflow's YAML, parsed, to follow what the dispatched run does with
  the payload: base64-decode into ``root-approval/{document,bundle}`` and upload
  an artifact named ``root-approval``;
* the real ``verdict.yml`` download step, read from the workflow, so a renamed
  artifact or directory is a test failure and not a red PR nobody can explain;
* the real schema, policy, and trust anchors from this tree.

A wrong ``head_sha`` is the acceptance case ADR 0013 asks for: same pipeline,
one character changed, and the answer must be the unchanged C0 error string.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import base64
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

try:  # PyYAML is optional in this repository; the guard below is too.
    import yaml
except ModuleNotFoundError:  # pragma: no cover - exercised on a bare runner
    yaml = None

from change_harness import cli
from change_harness.policy import load_policy
from change_harness.custody.root_approval_upload import (
    ARTIFACT_NAME,
    BUNDLE_NAME,
    DEFAULT_REF,
    VERDICT_WORKFLOW,
    UploadError,
    dispatch_plan,
)
from change_harness.verification.root_approval import PR_BINDING_NAME
from change_harness.verification.verify import C0_APPROVAL_ERROR, digest, verify_documents

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_c0_case  # noqa: E402

REPO_ROOT = repo_root()
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
VERDICT_WORKFLOW_FILE = WORKFLOWS / VERDICT_WORKFLOW

KEY_ID = "root-2026-01"
#: The permit in ``helpers.make_permit`` expires at 2026-11-22T00:12:00Z; the
#: approval window in ``helpers.make_c0_case`` sits inside it.
NOW = datetime(2026, 11, 22, 0, 5, tzinfo=UTC)
SCHEMA_PATH = REPO_ROOT / "spec/admission/schemas/root-approval.schema.json"
POLICY_PATH = REPO_ROOT / "policies/change-harness.policy.json"


def _signing_bytes(document: dict) -> bytes:
    """The bytes ``ch root sign`` hashes and signs: canonical JSON."""

    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))


def _policy() -> dict:
    policy = load_policy(POLICY_PATH)
    # These tests exercise the root-approval/upload path; the shipped policy
    # enables per-change C0Approval, so remove it for the legacy-root fixture.
    policy.pop("c0_approval", None)
    policy["c0_profile"] = "threshold"
    return policy


def _write_pair(directory: Path, document: dict, envelope: dict) -> tuple[Path, Path]:
    """Write the pair exactly as ``build_root_approval.py`` + ``ch root sign`` do."""

    document_path = directory / "root-approval.json"
    document_path.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    bundle_path = directory / BUNDLE_NAME
    # ``ch root sign`` fingerprints the signed payload, not the whole file: the
    # document carries its own ``signature`` field, so the sidecar binds the
    # ``signature``-stripped canonical bytes the verifier re-computes.
    from change_harness.verification import root_approval as _ra

    loaded = json.loads(document_path.read_text(encoding="utf-8"))
    bound = dict(
        envelope,
        fingerprint="sha256:"
        + hashlib.sha256(_ra.approval_signing_bytes(loaded)).hexdigest(),
    )
    bundle_path.write_text(
        json.dumps(bound, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return document_path, bundle_path


def _dispatch_capture():
    """A ``gh api`` stand-in that records the call instead of sending it."""

    calls: list[tuple[str, dict]] = []

    def transport(name: str, body: dict) -> None:
        calls.append((name, body))

    return calls, transport


def _verify_from_files(artifact_dir: Path, permit: dict, bundle: dict, *, override=None,
                       artifact_pr=None, expected_pr=None):
    """``verify_documents`` on exactly the files an artifact download delivers."""

    loaded = json.loads((artifact_dir / "root-approval.json").read_text(encoding="utf-8"))
    sidecar = json.loads((artifact_dir / BUNDLE_NAME).read_text(encoding="utf-8"))
    return verify_documents(
        bundle,
        permit,
        now=NOW,
        root_approval=loaded if override is None else override,
        root_approval_bundle=sidecar,
        root_cosign_verifier=lambda payload, signature: signature == "test-signature",
        root_key_id=KEY_ID,
        root_approval_paths=bundle.get("_c0_paths"),
        root_approval_schema=_schema(),
        root_approval_policy=_policy(),
        root_approval_epoch=1,
        root_approval_pr=expected_pr,
        root_approval_artifact_pr=artifact_pr,
    )


class UploadPathTests(unittest.TestCase):
    """The pair reaches the download step, and the download step is still the real one."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.bundle, permit, self.document, self.envelope = make_c0_case(policy=_policy())
        self.changed_paths = list(self.bundle.pop("_c0_paths"))
        # The fixture digests the bundle WITH its `_c0_paths` convenience key, and
        # the permit binds that digest. Popping the key is how a real bundle is
        # shaped, so the permit's digest is recomputed over the popped bundle --
        # exactly what `verify.py` checks at `permit evidence_bundle_digest`.
        permit["evidence_bundle_digest"] = digest(self.bundle)
        self.permit = permit
        self.document_path, self.bundle_path = _write_pair(
            self.directory, self.document, self.envelope
        )

    def _artifact_from(self, inputs: dict, name: str = "artifact") -> Path:
        artifact_dir = self.directory / name
        artifact_dir.mkdir()
        (artifact_dir / "root-approval.json").write_bytes(
            base64.b64decode(inputs["root_approval_b64"])
        )
        (artifact_dir / BUNDLE_NAME).write_bytes(
            base64.b64decode(inputs["root_approval_bundle_b64"])
        )
        # The upload step writes the binding file next to the pair; reproduce it
        # here rather than hand-building the number, so an input/artifact
        # disagreement is a test failure.
        from change_harness.custody import root_approval_upload

        (artifact_dir / PR_BINDING_NAME).write_bytes(
            root_approval_upload.pr_binding_bytes(int(inputs["pr"]))
        )
        return artifact_dir

    def _verify(self, artifact_dir: Path, *, override=None, expected_pr=None):
        loaded = json.loads((artifact_dir / "root-approval.json").read_text(encoding="utf-8"))
        sidecar = json.loads((artifact_dir / BUNDLE_NAME).read_text(encoding="utf-8"))
        from change_harness.verification import root_approval

        return verify_documents(
            self.bundle,
            self.permit,
            now=NOW,
            root_approval=loaded if override is None else override,
            root_approval_bundle=sidecar,
            root_cosign_verifier=lambda payload, signature: signature == "test-signature",
            root_key_id=KEY_ID,
            root_approval_paths=self.changed_paths,
            root_approval_schema=_schema(),
            root_approval_policy=_policy(),
            root_approval_epoch=1,
            root_approval_pr=expected_pr,
            root_approval_artifact_pr=root_approval.read_pr_binding(
                artifact_dir / PR_BINDING_NAME
            ),
        )

    def test_uploaded_pair_lands_where_verify_downloads_it_and_passes(self) -> None:
        # 1. The real CLI, with the documented transport replaced.
        with mock.patch("shutil.which", return_value="gh"), mock.patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, stdout=b""),
        ):
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(
                    [
                        "root",
                        "upload-approval",
                        "--document",
                        str(self.document_path),
                        "--pr",
                        "364",
                        "--head",
                        self.document["head_sha"],
                        "--repo",
                        "Agentic-Harness-Stack/change-harness",
                    ]
                )
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["ok"], True)

        # 2. The payload the module builds, captured rather than sent.
        from change_harness.custody import root_approval_upload

        calls, transport = _dispatch_capture()
        plan = root_approval_upload.upload(
            self.document_path, self.bundle_path, pr=364, dispatch=transport
        )
        self.assertEqual(calls, [(VERDICT_WORKFLOW, plan.payload())])
        # The default is a dispatchable ref. `refs/pull/364/merge` would be a
        # 422 at the API (see DispatchRefTests); the approved commit is bound
        # by the document's head_sha, not by the ref.
        self.assertEqual(plan.ref, DEFAULT_REF)
        sent = calls[0][1]["inputs"]
        self.assertEqual(sent["pr"], "364")
        self.assertEqual(
            base64.b64decode(sent["root_approval_b64"]),
            self.document_path.read_bytes(),
        )
        self.assertEqual(
            base64.b64decode(sent["root_approval_bundle_b64"]),
            self.bundle_path.read_bytes(),
        )

        # 3. The workflow agrees: declared inputs, decode, artifact name, path.
        if yaml is None:
            self.skipTest("PyYAML is not installed; workflow shape not checked here")
        source = VERDICT_WORKFLOW_FILE.read_text(encoding="utf-8")
        workflow = yaml.safe_load(source)
        on = workflow.get("on") or workflow.get(True)
        self.assertEqual(
            sorted(on["workflow_dispatch"]["inputs"]),
            ["pr", "root_approval_b64", "root_approval_bundle_b64"],
            "declared dispatch inputs drifted from what the CLI sends",
        )
        job = workflow["jobs"]["root-approval-upload"]
        self.assertIn("base64 -d", job["steps"][0]["run"])
        upload_step = next(
            step for step in job["steps"] if str(step.get("uses", "")).startswith("actions/upload-artifact")
        )
        self.assertEqual(upload_step["with"]["name"], ARTIFACT_NAME)
        self.assertIn(
            "root-approval/root-approval.json.bundle",
            upload_step["with"]["path"],
            "the upload step no longer ships the sidecar",
        )
        self.assertIn(
            "root-approval/pr.json",
            upload_step["with"]["path"],
            "the upload step no longer ships the PR binding",
        )

        head = job["steps"][0]["run"]
        # The PR number must reach a file the verifier reads, not just a case
        # statement: `pr.json` is what the verdict run compares against.
        self.assertIn("pr.json", head)
        self.assertIn("$PR_INPUT", head)
        # And the live head must be read and compared, not assumed.
        self.assertIn("pulls/$PR_INPUT", head)
        self.assertIn("is not the PR's live head", head)

        # ③ A green upload must say what it does and does not mean.
        summary = "\n".join(
            str(step.get("run") or "") for step in job["steps"] if "GITHUB_STEP_SUMMARY" in str(step.get("run") or "")
        )
        self.assertIn("not an approval", summary.lower())

        # 4. The consumer: the verify job downloads THAT name into THAT path.

        # 4. The consumer: the verify job downloads THAT name into THAT path.
        self.assertRegex(
            source,
            re.compile(
                r"name: root-approval\s*\n\s*path: \$\{\{ runner\.temp \}\}/root-approval",
            ),
            "verify no longer downloads the root-approval artifact by that name",
        )

        # 5. Deliver the files and verify for real.
        artifact_dir = self._artifact_from(sent)
        self.assertEqual(self._verify(artifact_dir), [])

    def test_no_upload_fails_closed_with_the_unchanged_error(self) -> None:
        errors = verify_documents(
            self.bundle,
            self.permit,
            now=NOW,
            root_approval=None,
            root_approval_bundle=None,
            root_cosign_verifier=None,
            root_key_id=KEY_ID,
            root_approval_paths=self.changed_paths,
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)

    def test_wrong_head_sha_fails_closed_through_the_same_pipeline(self) -> None:
        from change_harness.custody import root_approval_upload

        calls, transport = _dispatch_capture()
        root_approval_upload.upload(
            self.document_path, self.bundle_path, pr=364, dispatch=transport
        )
        artifact_dir = self._artifact_from(calls[0][1]["inputs"], name="artifact-wrong-head")

        original = self.document["head_sha"]
        flipped = original[:-1] + ("0" if original[-1] != "0" else "1")
        tampered = dict(self.document, head_sha=flipped)
        errors = self._verify(artifact_dir, override=tampered)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        # The specific reason is reported too, so a red PR says why.
        self.assertTrue(
            any("head_sha" in reason for reason in errors),
            f"no head_sha reason in {errors}",
        )


class UploadRefusalTests(unittest.TestCase):
    """Every refusal happens before any network call, and none of them is silent."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        _, _, document, envelope = make_c0_case(policy=_policy())
        self.document_path, self.bundle_path = _write_pair(
            self.directory, document, envelope
        )

    def _upload(self, **kwargs):
        from change_harness.custody import root_approval_upload

        calls, transport = _dispatch_capture()
        with self.assertRaises(root_approval_upload.UploadError):
            root_approval_upload.upload(
                kwargs.pop("document", self.document_path),
                kwargs.pop("bundle", self.bundle_path),
                pr=kwargs.pop("pr", 364),
                dispatch=transport,
            )
        self.assertEqual(calls, [], "a refused upload must not reach the network")

    def test_missing_bundle_is_refused(self) -> None:
        self.bundle_path.unlink()
        self._upload()

    def test_sidecar_naming_another_file_is_refused(self) -> None:
        envelope = json.loads(self.bundle_path.read_text(encoding="utf-8"))
        self.bundle_path.write_text(
            json.dumps(dict(envelope, document="other.json")), encoding="utf-8"
        )
        self._upload()

    def test_non_commit_head_sha_is_refused(self) -> None:
        document = json.loads(self.document_path.read_text(encoding="utf-8"))
        self.document_path.write_text(
            json.dumps(dict(document, head_sha="not-a-sha")), encoding="utf-8"
        )
        envelope = json.loads(self.bundle_path.read_text(encoding="utf-8"))
        self.bundle_path.write_text(
            json.dumps(
                dict(
                    envelope,
                    fingerprint="sha256:"
                    + hashlib.sha256(self.document_path.read_bytes()).hexdigest(),
                )
            ),
            encoding="utf-8",
        )
        self._upload()

    def test_bad_pr_number_is_refused(self) -> None:
        self._upload(pr=0)

    def test_cli_reports_refusal_and_exits_non_zero(self) -> None:
        self.bundle_path.unlink()
        err = io.StringIO()
        # `gh` present, so the refusal is the pair's shape and not a missing
        # binary: the two must be distinguishable exit paths.
        with mock.patch("shutil.which", return_value="gh"):
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = cli.main(
                    [
                        "root",
                        "upload-approval",
                        "--document",
                        str(self.document_path),
                        "--pr",
                        "364",
                        "--repo",
                        "Agentic-Harness-Stack/change-harness",
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn("error:", err.getvalue())

    def test_cli_without_gh_refuses_instead_of_silently_skipping(self) -> None:
        err = io.StringIO()
        with mock.patch("shutil.which", return_value=None):
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = cli.main(
                    [
                        "root",
                        "upload-approval",
                        "--document",
                        str(self.document_path),
                        "--pr",
                        "364",
                        "--repo",
                        "o/r",
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("gh is not on PATH", err.getvalue())

    def test_print_plan_never_touches_the_network(self) -> None:
        out = io.StringIO()
        with mock.patch("shutil.which", side_effect=AssertionError("network path taken")):
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                code = cli.main(
                    [
                        "root",
                        "upload-approval",
                        "--document",
                        str(self.document_path),
                        "--pr",
                        "364",
                        "--repo",
                        "o/r",
                        "--print-plan",
                    ]
                )
        self.assertEqual(code, 0)
        plan = json.loads(out.getvalue())
        self.assertEqual(plan["ok"], True)
        self.assertEqual(plan["workflow"], VERDICT_WORKFLOW)
        self.assertIn("nothing was dispatched", plan["note"])
        self.assertEqual(
            plan["endpoint"], f"repos/o/r/actions/workflows/{VERDICT_WORKFLOW}/dispatches"
        )


class DispatchRefTests(unittest.TestCase):
    """``workflow_dispatch`` accepts branch/tag refs only; the plan must not lie.

    GitHub documents dispatch ``ref`` as a git reference resolved against
    branches and tags; ``refs/pull/<n>/merge`` is a generated ref in neither
    namespace. What is *not* established is whether the old default was ever
    dispatched (this repository has five accepted dispatch runs from
    2026-11-22, and they do not record the ref they were sent with), so these
    tests assert the documented-valid shape and the refusal, not a failure
    that was observed. The approved commit travels in the document's
    ``head_sha`` and is checked against the PR's live head by the upload job,
    so the ref carries no authority -- a plan that cannot be dispatched would
    waste a full build-and-sign cycle before the owner learns that.
    """

    def test_default_ref_is_the_default_branch_not_a_pull_ref(self) -> None:
        self.assertEqual(DEFAULT_REF, "main")
        self.assertFalse(DEFAULT_REF.startswith("refs/pull/"))

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        directory = Path(self.tmp.name)
        document = {
            "schema": "change-harness/root-approval/v0.1",
            "head_sha": "a" * 40,
        }
        # A pair the shape check accepts: the ref is decided before any of the
        # signed content matters, which is the point -- a pull ref is
        # undispatchable no matter what the document says.
        self.document_path, self.bundle_path = _write_pair(
            directory, document, {"document": "root-approval.json"}
        )

    def test_plan_without_a_ref_uses_the_default_branch(self) -> None:
        plan = dispatch_plan(
            self.document_path, self.bundle_path, pr=416
        )
        self.assertEqual(plan.ref, DEFAULT_REF)

    def test_pull_refs_are_refused_with_the_reason(self) -> None:
        for ref in ("refs/pull/416/merge", "refs/pull/416/head"):
            with self.subTest(ref=ref):
                with self.assertRaises(UploadError) as caught:
                    dispatch_plan(
                        self.document_path, self.bundle_path, pr=416, ref=ref
                    )
                self.assertIn("branches and tags", str(caught.exception))
                self.assertIn(DEFAULT_REF, str(caught.exception))

    def test_an_explicit_branch_ref_is_kept(self) -> None:
        plan = dispatch_plan(
            self.document_path, self.bundle_path, pr=416, ref=" release/1.0 "
        )
        self.assertEqual(plan.ref, "release/1.0")


class FailClosedInvariantTests(unittest.TestCase):
    """The upload channel cannot be a bypass, and the consumer can now see the pair."""

    def test_upload_job_runs_no_verifier_and_holds_no_secret(self) -> None:
        if yaml is None:
            self.skipTest("PyYAML is not installed; workflow shape not checked here")
        workflow = yaml.safe_load(VERDICT_WORKFLOW_FILE.read_text(encoding="utf-8"))
        job = workflow["jobs"]["root-approval-upload"]
        self.assertEqual(job["if"], "github.event_name == 'workflow_dispatch'")
        self.assertEqual(job["permissions"], {"contents": "read"})
        text = json.dumps(job)
        for forbidden in ("secrets.", "trusted-evidence", "trusted-permit", "report.json"):
            self.assertNotIn(forbidden, text, f"upload job must not use {forbidden}")

    def test_verify_job_is_untouched_by_the_dispatch_trigger(self) -> None:
        if yaml is None:
            self.skipTest("PyYAML is not installed; workflow shape not checked here")
        workflow = yaml.safe_load(VERDICT_WORKFLOW_FILE.read_text(encoding="utf-8"))
        for name in ("inspect", "test", "verify", "merge"):
            condition = workflow["jobs"][name]["if"]
            self.assertIn(
                "github.event.workflow_run.conclusion == 'success'",
                condition,
                f"{name} must stay a workflow_run-only job",
            )
            self.assertNotIn("workflow_dispatch", condition)

    def test_enforce_workflow_downloads_the_same_artifact_for_c0(self) -> None:
        source = (WORKFLOWS / "change-harness-enforce.yml").read_text(encoding="utf-8-sig")
        self.assertRegex(
            source,
            re.compile(
                r"if: needs\.test\.outputs\.risk == 'C0'\s*\n\s*continue-on-error: true"
                r"\s*\n\s*with:\s*\n\s*name: root-approval"
            ),
            "the consumer workflow cannot read the approval it passes to --root-approval",
        )

    # --- ① PR binding: an approval for PR A must not authorize PR B ---------

    def _pair_for_pr(self, directory: Path, pr: int) -> Path:
        """Write the pair plus the binding an upload for ``pr`` would produce."""

        from change_harness.custody import root_approval_upload

        directory.mkdir(parents=True, exist_ok=True)
        bundle, permit, document, envelope = make_c0_case(policy=_policy())
        paths = bundle.pop("_c0_paths")
        permit["evidence_bundle_digest"] = digest(bundle)
        document_path, bundle_path = _write_pair(directory, document, envelope)
        (directory / PR_BINDING_NAME).write_bytes(
            root_approval_upload.pr_binding_bytes(pr)
        )
        self._last = (bundle, permit, paths)
        return directory

    def _verdict_for(self, directory: Path, *, expected_pr, artifact_pr=None):
        from change_harness.verification import root_approval

        bundle, permit, paths = self._last
        if artifact_pr is None:
            artifact_pr = root_approval.read_pr_binding(directory / PR_BINDING_NAME)
        document_path = directory / "root-approval.json"
        return verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=json.loads(document_path.read_text(encoding="utf-8")),
            root_approval_bundle=json.loads(
                (directory / BUNDLE_NAME).read_text(encoding="utf-8")
            ),
            root_cosign_verifier=lambda payload, signature: signature == "test-signature",
            root_key_id=KEY_ID,
            root_approval_paths=paths,
            root_approval_schema=_schema(),
            root_approval_policy=_policy(),
            root_approval_epoch=1,
            root_approval_pr=expected_pr,
            root_approval_artifact_pr=artifact_pr,
        )

    def test_approval_bound_to_another_pr_is_refused(self) -> None:
        """The acceptance case: signed for PR 364, offered to PR 365."""

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = self._pair_for_pr(Path(tmp.name) / "artifact", 364)
        errors = self._verdict_for(directory, expected_pr=365)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("bound to PR #364" in item and "#365" in item for item in errors),
            f"no PR-binding reason in {errors}",
        )
        # Same artifact, same PR: it passes. The refusal above is the binding
        # and nothing else, or this pair of assertions proves nothing.
        self.assertEqual(self._verdict_for(directory, expected_pr=364), [])

    def test_artifact_without_a_pr_binding_is_refused(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = self._pair_for_pr(Path(tmp.name) / "artifact", 364)
        (directory / PR_BINDING_NAME).unlink()
        errors = self._verdict_for(directory, expected_pr=364)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(
            any("carries no PR number" in item for item in errors),
            f"no missing-binding reason in {errors}",
        )

    def test_binding_that_is_not_a_number_is_refused(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = self._pair_for_pr(Path(tmp.name) / "artifact", 364)
        (directory / PR_BINDING_NAME).write_text('{"pr": "364a"}\n', encoding="utf-8")
        errors = self._verdict_for(directory, expected_pr=364)
        self.assertIn(C0_APPROVAL_ERROR, errors)
        self.assertTrue(any("is not a number" in item for item in errors), errors)

    def test_unbound_verdict_still_binds_by_repo_and_commits(self) -> None:
        """No expected PR is the hand-run case; the commit ids still bind."""

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = self._pair_for_pr(Path(tmp.name) / "artifact", 364)
        self.assertEqual(self._verdict_for(directory, expected_pr=None), [])

    def test_upload_refuses_a_pair_for_a_stale_head(self) -> None:
        """The PR moved after the approval was built: refuse before dispatch."""

        from change_harness.custody import root_approval_upload

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        _, _, document, envelope = make_c0_case()
        document_path, bundle_path = _write_pair(directory, document, envelope)
        calls, transport = _dispatch_capture()
        with self.assertRaises(root_approval_upload.UploadError) as caught:
            root_approval_upload.upload(
                document_path,
                bundle_path,
                pr=364,
                dispatch=transport,
                repo="Agentic-Harness-Stack/change-harness",
                head=lambda repo, pr: "f" * 40,
            )
        self.assertEqual(calls, [], "a stale pair must not reach the network")
        self.assertIn("PR moved", str(caught.exception))
        # And the same pair against the head it actually names dispatches.
        plan = root_approval_upload.upload(
            document_path,
            bundle_path,
            pr=364,
            dispatch=transport,
            repo="Agentic-Harness-Stack/change-harness",
            head=lambda repo, pr: document["head_sha"],
        )
        self.assertEqual(calls, [(VERDICT_WORKFLOW, plan.payload())])

    def test_signature_mismatch_still_fails_through_the_uploaded_bytes(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        bundle, permit, document, envelope = make_c0_case()
        document_path, bundle_path = _write_pair(directory, document, envelope)
        paths = bundle.pop("_c0_paths")
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval=json.loads(document_path.read_text(encoding="utf-8")),
            root_approval_bundle=json.loads(bundle_path.read_text(encoding="utf-8")),
            root_cosign_verifier=lambda payload, signature: False,
            root_key_id=KEY_ID,
            root_approval_paths=paths,
            root_approval_schema=_schema(),
            root_approval_policy=_policy(),
            root_approval_epoch=1,
        )
        self.assertIn(C0_APPROVAL_ERROR, errors)


if __name__ == "__main__":
    unittest.main()


class BundleNameAgreementTests(unittest.TestCase):
    """The file `ch root sign` writes must be the file `upload-approval` reads.

    Measured before this test existed: `root_sign.default_bundle_path` returns
    `root-approval.bundle` (it strips `.json` before appending `.bundle`), while
    the upload path looked for `root-approval.json.bundle`. Both halves shipped
    in the same change and no test compared them, so the owner's freshly signed
    sidecar was simply not found.
    """

    def test_sign_and_upload_agree_on_the_sidecar_name(self) -> None:
        from change_harness.custody import root_approval_upload as upload_module
        from change_harness.root.root_sign import default_bundle_path

        document = Path(upload_module.DOCUMENT_NAME)
        self.assertEqual(
            default_bundle_path(document).name,
            upload_module.BUNDLE_NAME,
            "`ch root sign` and `ch root upload-approval` must agree on the "
            "default sidecar name, or the approval the owner just signed is "
            "invisible to the upload",
        )

    def test_the_workflow_artifact_name_is_unchanged(self) -> None:
        # The alignment must not move the name the workflow downloads by.
        from change_harness.custody import root_approval_upload as upload_module

        self.assertEqual(upload_module.ARTIFACT_NAME, "root-approval")
