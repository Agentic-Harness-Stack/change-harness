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
from change_harness.root_approval_upload import (
    ARTIFACT_NAME,
    BUNDLE_NAME,
    DEFAULT_PR_REF,
    VERDICT_WORKFLOW,
)
from change_harness.verify import C0_APPROVAL_ERROR, verify_documents

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import make_c0_case  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
VERDICT_WORKFLOW_FILE = WORKFLOWS / VERDICT_WORKFLOW

KEY_ID = "root-2026-01"
#: The permit in ``helpers.make_permit`` expires at 2026-11-22T00:12:00Z; the
#: approval window in ``helpers.make_c0_case`` sits inside it.
NOW = datetime(2026, 11, 22, 0, 5, tzinfo=UTC)
SCHEMA_PATH = REPO_ROOT / "spec/v0.1/root-approval.schema.json"
POLICY_PATH = REPO_ROOT / "policies/change-harness.policy.json"


def _signing_bytes(document: dict) -> bytes:
    """The bytes ``ch root sign`` hashes and signs: canonical JSON."""

    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))


def _policy() -> dict:
    return load_policy(POLICY_PATH)


def _write_pair(directory: Path, document: dict, envelope: dict) -> tuple[Path, Path]:
    """Write the pair exactly as ``build_root_approval.py`` + ``ch root sign`` do."""

    document_path = directory / "root-approval.json"
    document_path.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    bundle_path = directory / BUNDLE_NAME
    # ``ch root sign`` fingerprints the file it wrote. The shared fixture
    # fingerprints canonical JSON, which is a different serialisation, so the
    # on-disk sidecar is re-bound to the on-disk bytes. Only the fingerprint
    # moves; signature and key id are untouched.
    bound = dict(
        envelope,
        fingerprint="sha256:" + hashlib.sha256(document_path.read_bytes()).hexdigest(),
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


def _verify_from_files(artifact_dir: Path, permit: dict, bundle: dict, *, override=None):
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
        root_approval_document_data=(artifact_dir / "root-approval.json").read_bytes(),
        root_approval_epoch=1,
    )


class UploadPathTests(unittest.TestCase):
    """The pair reaches the download step, and the download step is still the real one."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.bundle, self.permit, self.document, self.envelope = make_c0_case()
        self.changed_paths = list(self.bundle.pop("_c0_paths"))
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
        return artifact_dir

    def _verify(self, artifact_dir: Path, *, override=None):
        loaded = json.loads((artifact_dir / "root-approval.json").read_text(encoding="utf-8"))
        sidecar = json.loads((artifact_dir / BUNDLE_NAME).read_text(encoding="utf-8"))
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
            root_approval_document_data=(artifact_dir / "root-approval.json").read_bytes(),
            root_approval_epoch=1,
        )

    def test_uploaded_pair_lands_where_verify_downloads_it_and_passes(self) -> None:
        # 1. The real CLI, with the documented transport replaced.
        with mock.patch("shutil.which", return_value="gh"), mock.patch(
            "subprocess.run", return_value=subprocess.CompletedProcess([], 0)
        ):
            out = io.StringIO()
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
                        "Agentic-Harness-Stack/change-harness",
                    ]
                )
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(json.loads(out.getvalue())["ok"], True)

        # 2. The payload the module builds, captured rather than sent.
        from change_harness import root_approval_upload

        calls, transport = _dispatch_capture()
        plan = root_approval_upload.upload(
            self.document_path, self.bundle_path, pr=364, dispatch=transport
        )
        self.assertEqual(calls, [(VERDICT_WORKFLOW, plan.payload())])
        self.assertEqual(plan.ref, DEFAULT_PR_REF.format(pr=364))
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
        self.assertEqual(job["steps"][-1]["with"]["name"], ARTIFACT_NAME)
        self.assertIn(
            "root-approval/root-approval.json.bundle",
            job["steps"][-1]["with"]["path"],
            "the upload step no longer ships the sidecar",
        )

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
        from change_harness import root_approval_upload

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
        _, _, document, envelope = make_c0_case()
        self.document_path, self.bundle_path = _write_pair(
            self.directory, document, envelope
        )

    def _upload(self, **kwargs):
        from change_harness import root_approval_upload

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
            root_approval_document_data=document_path.read_bytes(),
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
        from change_harness import root_approval_upload as upload_module
        from change_harness.root_sign import default_bundle_path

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
        from change_harness import root_approval_upload as upload_module

        self.assertEqual(upload_module.ARTIFACT_NAME, "root-approval")
