from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

MAX_ENTRIES = 4
MAX_BYTES = 2 * 1024 * 1024


def fail(message: str) -> None:
    raise SystemExit(message)


def safe_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    return not normalized.startswith("/") and ".." not in normalized.split("/")


def inspect(
    zip_path: Path,
    oidc_verifier: Path | None = None,
    repo: str | None = None,
    ref: str | None = None,
    run_id: str | None = None,
    oidc_token_file: Path | None = None,
    caller_workflow: str | None = None,
    reusable_repo: str | None = None,
    reusable_workflow: str | None = None,
    reusable_sha: str | None = None,
    self_run: bool = False,
    out: Path | None = None,
    audited_run_id: str | None = None,
    audited_ref: str | None = None,
    audited_workflow: str | None = None,
) -> dict:
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if not infos or len(infos) > MAX_ENTRIES:
            fail("artifact entry count is invalid")
        total = 0
        expected = None
        for info in infos:
            if not safe_name(info.filename):
                fail(f"unsafe artifact path: {info.filename}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                fail(f"symlink artifact entry: {info.filename}")
            if info.is_dir():
                continue
            total += info.file_size
            if total > MAX_BYTES:
                fail("artifact exceeds size limit")
            if info.filename == "evidence-raw.json":
                if expected is not None:
                    fail("duplicate evidence-raw.json")
                expected = info
        if expected is None:
            fail("evidence-raw.json is missing")
        data = archive.read(expected)
        if len(data) > MAX_BYTES:
            fail("evidence exceeds size limit")
        evidence = json.loads(data.decode("utf-8-sig"))
        if evidence.get("schema") != "change-harness/evidence-bundle/v0.1":
            fail("unexpected evidence schema")
        if oidc_token_file:
            # The token is no longer written into the bundle: the bundle is an
            # artifact authored by the audited PR, and anything smuggled into
            # `ci_oidc` would be read back as its own claim. The token only
            # travels in this variable and is verified against the identity of
            # the run that presents it (see the self-run contract below).
            presented_token = oidc_token_file.read_text(encoding="utf-8").strip()
        else:
            presented_token = evidence.get("ci_oidc", {}).get("token")
        requested = evidence.get("ci_oidc", {}).get("claimed")
        if requested is None:
            # bundles written before the claimed/verified split carried the
            # claims flat in `ci_oidc`
            requested = {
                key: value
                for key, value in evidence.get("ci_oidc", {}).items()
                if key not in ("token", "verified", "claimed")
            }
        if not presented_token:
            fail("OIDC token is missing")
        if not oidc_verifier or not repo or not ref or not run_id or not caller_workflow:
            fail("OIDC token present without verifier context")
        if self_run:
            if reusable_repo or reusable_workflow or reusable_sha:
                fail("OIDC token present with both self-run and reusable identity context")
        elif not reusable_repo or not reusable_workflow or not reusable_sha:
            fail("OIDC token present without caller/reusable identity context")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jwt", mode="w", encoding="utf-8") as handle:
            handle.write(presented_token)
            token_path = Path(handle.name)
        verifier_args = [
            "--repo", repo,
            "--ref", ref,
            "--run-id", run_id,
            "--caller-workflow", caller_workflow,
        ]
        if self_run:
            verifier_args.append("--self-run")
        else:
            verifier_args.extend([
                "--reusable-repo", reusable_repo,
                "--reusable-workflow", reusable_workflow,
                "--reusable-sha", reusable_sha,
            ])
        try:
            result = subprocess.run(
                [
                    "node", str(oidc_verifier),
                    "--token", str(token_path),
                    *verifier_args,
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
        finally:
            token_path.unlink(missing_ok=True)
        if result.returncode != 0:
            fail(f"OIDC verification failed: {(result.stderr or result.stdout).strip()[:500]}")
        claims = json.loads(result.stdout)
        # The token proves the identity of the run that *presented* it (this job).
        # It says nothing about the run being audited; that link comes from the
        # audit target the caller names and is asserted below.
        evidence["ci_oidc"] = {
            "issuer": claims["iss"],
            "subject": claims["sub"],
            "repo_id": str(claims["repository_id"]),
            "run_id": str(claims["run_id"]),
            "attempt": int(claims["run_attempt"]),
            "workflow_ref": claims["workflow_ref"],
            "ref": claims["ref"],
            "sha": claims["sha"],
            "repository": claims["repository"],
            "event_name": claims["event_name"],
            "verified": True,
            # recorded, unverified: what the audited bundle itself asserted
            "claimed": requested,
        }
        if self_run and audited_run_id:
            return {**evidence, "audited": _audited_binding(evidence, audited_run_id, audited_ref, audited_workflow)}
        return evidence


def _audited_binding(
    evidence: dict,
    audited_run_id: str,
    audited_ref: str | None,
    audited_workflow: str | None,
) -> dict:
    """Check that the artifact describes the run we were asked to audit.

    The claims inside the bundle are recorded, not proven: they are written by a
    job running the audited PR's own head commit. Recomputed by the audit target
    they simply disagree, so this is a binding assertion, not a signature check.
    ``ci_oidc.verified`` therefore never refers to these values.
    """
    recorded = evidence.get("ci_oidc", {}).get("claimed")
    if not isinstance(recorded, dict):
        fail("audited evidence carries no recorded OIDC claims")
    if str(recorded.get("run_id", "")) != str(audited_run_id):
        fail(
            "audited run mismatch: evidence records run "
            f"{recorded.get('run_id')!r}, expected {audited_run_id!r}"
        )
    if audited_ref and recorded.get("ref") != audited_ref:
        fail(f"audited ref mismatch: evidence records {recorded.get('ref')!r}, expected {audited_ref!r}")
    if audited_workflow:
        ref_value = audited_ref or recorded.get("ref", "")
        workflow_ref = recorded.get("workflow_ref", "")
        expected_suffix = f"/{audited_workflow}@{ref_value}"
        if not workflow_ref.endswith(expected_suffix):
            fail(
                "audited workflow mismatch: evidence records "
                f"{workflow_ref!r}, expected ...{expected_suffix}"
            )
    if not recorded.get("sha") or recorded.get("sha") != evidence.get("subject", {}).get("head_sha"):
        fail("audited sha mismatch: recorded OIDC sha does not name the evidence head_sha")
    return {
        "run_id": str(recorded["run_id"]),
        "ref": recorded.get("ref"),
        "workflow_ref": recorded.get("workflow_ref"),
        "sha": recorded.get("sha"),
        "verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="inspect-artifact")
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--oidc-verifier", type=Path)
    parser.add_argument("--repo")
    parser.add_argument("--ref")
    parser.add_argument("--run-id")
    parser.add_argument("--caller-workflow")
    parser.add_argument("--self-run", action="store_true")
    parser.add_argument("--reusable-repo")
    parser.add_argument("--reusable-workflow")
    parser.add_argument("--reusable-sha")
    parser.add_argument("--oidc-token-file", type=Path)
    parser.add_argument("--audited-run-id", help="the workflow_run id whose artifact is under audit")
    parser.add_argument("--audited-ref", help="the audited run's ref, e.g. refs/pull/7/merge")
    parser.add_argument("--audited-workflow", help="the workflow file that produced the artifact")
    args = parser.parse_args()
    evidence = inspect(
        args.zip,
        args.oidc_verifier,
        args.repo,
        args.ref,
        args.run_id,
        args.oidc_token_file,
        args.caller_workflow,
        args.reusable_repo,
        args.reusable_workflow,
        args.reusable_sha,
        args.self_run,
        audited_run_id=args.audited_run_id,
        audited_ref=args.audited_ref,
        audited_workflow=args.audited_workflow,
    )
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
