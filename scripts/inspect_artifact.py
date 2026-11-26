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
            evidence.setdefault("ci_oidc", {})["token"] = oidc_token_file.read_text(encoding="utf-8").strip()
        token = evidence.get("ci_oidc", {}).get("token")
        if not token:
            fail("OIDC token is missing")
        if not oidc_verifier or not repo or not ref or not run_id or not caller_workflow:
            fail("OIDC token present without verifier context")
        if self_run:
            if reusable_repo or reusable_workflow or reusable_sha:
                fail("OIDC token present with both self-run and reusable identity context")
        elif not reusable_repo or not reusable_workflow or not reusable_sha:
            fail("OIDC token present without caller/reusable identity context")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jwt", mode="w", encoding="utf-8") as handle:
            handle.write(token)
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
        }
        return evidence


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
    )
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
