"""One-seat reviewer fixture test.

This is the pre-root half of the guided reviewer onboarding. It executes a
user-owned command against a deterministic fixture change, reads the structured
findings and signed attestation that the command produced, and verifies:

- the findings bind the fixture repo/base/head/tree;
- the attestation statement binds the same change and the registered seat;
- the DSSE signature verifies against the registered public key;
- the key id is the one in the root registry candidate;
- the attestation is not already expired.

The test is explicitly not admission evidence. It writes only local
``.change-harness/state/reviewer-tests.json`` state (ignored by git) and never
reads a private key or provider token. Root signing remains a separate offline
step.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn

from ..evidence.dsse import envelope_statement, verify_envelope
from .reviewer_onboarding import (
    STATE_RELATIVE,
    STATE_SCHEMA,
    reviewer_status,
)
from ..root import root_sign
from ..verification.attestation import VERDICTS

TEST_SCHEMA = "change-harness/reviewer-test/v0.1"
RESULT_SCHEMA = "change-harness/reviewer-result/v0.1"
FIXTURE_REPO = "change-harness/reviewer-fixture"
FIXTURE_BASE = "1" * 40
FIXTURE_HEAD = "2" * 40
FIXTURE_TREE = "3" * 40
FIXTURE_POLICY = "sha256:" + "4" * 64
FIXTURE_EVIDENCE = "sha256:" + "5" * 64
FIXTURE_CHANGE = "reviewer-fixture"


class ReviewerTestError(ValueError):
    """The test cannot run because its inputs or trusted material are missing."""

    exit_code = 2


def _fail(message: str) -> NoReturn:
    raise ReviewerTestError(message)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_time(value: object, name: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be an ISO-8601 timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    return parsed.astimezone(UTC)


def _read_json(path: Path, name: str) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{name} is missing: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{name} must be a JSON object")
    return data


def _check_findings(document: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if document.get("verdict") not in VERDICTS:
        errors.append("findings.verdict must be APPROVE or REJECT")
    for field, expected in (
        ("repo", FIXTURE_REPO),
        ("base_sha", FIXTURE_BASE),
        ("head_sha", FIXTURE_HEAD),
        ("tree_sha", FIXTURE_TREE),
    ):
        if document.get(field) != expected:
            errors.append(f"findings.{field} does not match the fixture")
    findings = document.get("findings")
    if not isinstance(findings, list):
        errors.append("findings.findings must be a list")
    elif len(findings) > 1000:
        errors.append("findings.findings is too large")
    else:
        for index, item in enumerate(findings):
            if not isinstance(item, dict):
                errors.append(f"findings.findings[{index}] must be an object")
                break
    return errors


def _attestation_envelope(document: Mapping[str, Any]) -> dict[str, Any]:
    envelope = document.get("envelope")
    if envelope is None:
        envelope = document
    if not isinstance(envelope, dict):
        raise ValueError("attestation envelope is not an object")
    return envelope


def _check_statement(
    statement: Mapping[str, Any],
    *,
    row: Mapping[str, Any],
    findings: Mapping[str, Any],
    now: datetime,
) -> list[str]:
    errors: list[str] = []
    expected = {
        "repo": FIXTURE_REPO,
        "base_sha": FIXTURE_BASE,
        "head_sha": FIXTURE_HEAD,
        "tree_sha": FIXTURE_TREE,
        "policy_digest": FIXTURE_POLICY,
        "evidence_bundle_digest": FIXTURE_EVIDENCE,
        "seat": row.get("seat"),
        "principal": row.get("principal"),
        "vendor": row.get("vendor"),
        "model_family": row.get("model_family"),
        "framework": row.get("framework"),
        "context": row.get("context"),
        "verdict": findings.get("verdict"),
    }
    for field, value in expected.items():
        if statement.get(field) != value:
            errors.append(f"attestation.{field} does not match the fixture or seat")
    try:
        issued = _parse_time(statement.get("issued_at"), "issued_at")
        expires = _parse_time(statement.get("expires_at"), "expires_at")
    except (TypeError, ValueError) as exc:
        errors.append(str(exc))
    else:
        if expires <= now:
            errors.append("attestation is expired")
        if issued > now + timedelta(minutes=5):
            errors.append("attestation issued_at is in the future")
        if expires <= issued:
            errors.append("attestation expires_at is not after issued_at")
    return errors


def _check_signature(
    envelope: Mapping[str, Any],
    *,
    key_id: str,
    verifier: Any,
) -> list[str]:
    signatures = envelope.get("signatures")
    if not isinstance(signatures, list) or not signatures:
        return ["attestation has no signatures"]
    errors: list[str] = []
    for index, signature in enumerate(signatures):
        if not isinstance(signature, dict) or signature.get("keyid") != key_id:
            errors.append(f"attestation.signatures[{index}].keyid does not match the seat")
    try:
        if not verify_envelope(dict(envelope), verifier):
            errors.append("attestation signature did not verify")
    except Exception:
        errors.append("attestation signature could not be verified")
    return errors


def _write_state(
    root: Path,
    *,
    seat: str,
    status: str,
    key_id: str,
    detail: str,
    now: datetime,
) -> Path:
    path = root / STATE_RELATIVE
    document: dict[str, Any] = {
        "schema": STATE_SCHEMA,
        "fixture": {},
        "canary": {},
    }
    if path.is_file() and not path.is_symlink():
        try:
            existing = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            existing = {}
        if isinstance(existing, dict) and existing.get("schema") == STATE_SCHEMA:
            for section in ("fixture", "canary"):
                if isinstance(existing.get(section), dict):
                    document[section] = dict(existing[section])
    document["fixture"][seat] = {
        "status": status,
        "key_id": key_id,
        "tested_at": now.isoformat().replace("+00:00", "Z"),
        "detail": detail[:500],
        "test_only": True,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        )
        temp_path = Path(handle.name)
        with handle:
            json.dump(document, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
    except OSError as exc:
        raise ReviewerTestError(f"cannot write reviewer test state: {path}") from exc
    finally:
        try:
            temp_path.unlink()
        except (NameError, OSError):
            pass
    return path


def _http_review(
    *,
    url: str,
    token_env: str | None,
    request_body: Mapping[str, Any],
    timeout: float,
) -> tuple[dict[str, Any] | None, list[str], dict[str, Any]]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None, ["REV-RUNNER-MISSING: --url must be an http(s) URL"], {}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "change-harness-reviewer-test/0.1",
    }
    if token_env:
        token = os.environ.get(token_env)
        if not token:
            return (
                None,
                [f"REV-RUNNER-MISSING: token environment {token_env!r} is empty"],
                {"url": url},
            )
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(dict(request_body), sort_keys=True).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1_048_577)
            status = response.status
    except urllib.error.HTTPError as exc:
        return (
            None,
            [f"REV-COMMAND-FAILED: HTTP reviewer returned {exc.code}"],
            {"url": url, "status": exc.code},
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return (
            None,
            [f"REV-TIMEOUT: HTTP reviewer failed within {timeout:g}s: {exc}"],
            {"url": url},
        )
    if len(raw) > 1_048_576:
        return None, ["REV-OUTPUT-INVALID: HTTP reviewer response is too large"], {"url": url, "status": status}
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return None, [f"REV-OUTPUT-INVALID: HTTP response is not JSON: {exc}"], {"url": url, "status": status}
    if not isinstance(document, dict):
        return None, ["REV-OUTPUT-INVALID: HTTP response must be a JSON object"], {"url": url, "status": status}
    return document, [], {"url": url, "status": status}


def run_fixture_test(
    root: Path | str,
    *,
    seat: str,
    command: str | None = None,
    url: str | None = None,
    token_env: str | None = None,
    attestation: Path | str | None = None,
    findings: Path | str | None = None,
    timeout: float = 180.0,
    cosign: str = "cosign",
    verifier: Any = None,
    now: datetime | None = None,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run one fixture test and return a ``reviewer-test/v0.1`` result."""

    base = Path(root).expanduser().resolve()
    if not isinstance(seat, str) or not seat.strip():
        _fail("seat must be a non-empty string")
    seat = seat.strip()
    has_import = attestation is not None or findings is not None
    if has_import and (attestation is None or findings is None):
        _fail("--attestation and --findings must be provided together")
    modes = sum(
        item is not None and item is not False
        for item in (command, url, has_import)
    )
    if modes != 1:
        _fail("exactly one of --command, --url, or --attestation/--findings is required")
    if command is not None and not command.strip():
        _fail("--command must be non-empty")
    if timeout <= 0 or timeout > 180:
        _fail("--timeout must be greater than 0 and at most 180 seconds")
    started = now or _utc_now()

    status = reviewer_status(base)
    row = next((item for item in status["seats"] if item["seat"] == seat), None)
    if row is None:
        _fail(f"unknown reviewer seat: {seat}")
    if not row.get("valid"):
        _fail("seat is not registered and valid; run ch reviewer status")
    key_id = str(row["key_id"])
    key_path = base / str(row["key_path"])
    if verifier is None:
        if not key_path.is_file():
            _fail(f"reviewer public key is missing: {key_path}")
        cosign_verify = root_sign.cosign_verifier(cosign, key_path)

        def verifier(payload: bytes, keyid: str, signature: bytes) -> bool:
            return cosign_verify(
                payload, base64.b64encode(signature).decode("ascii")
            )

    result: dict[str, Any] = {
        "schema": TEST_SCHEMA,
        "ok": False,
        "test_only": True,
        "seat": seat,
        "key_id": key_id,
        "fixture": {
            "repo": FIXTURE_REPO,
            "base_sha": FIXTURE_BASE,
            "head_sha": FIXTURE_HEAD,
            "tree_sha": FIXTURE_TREE,
            "policy_digest": FIXTURE_POLICY,
            "evidence_bundle_digest": FIXTURE_EVIDENCE,
        },
        "checks": {},
        "errors": [],
        "warnings": [],
        "transport": (
            "command"
            if command is not None
            else "http-json"
            if url is not None
            else "import-attestation"
        ),
        "command": {
            "exit_code": None,
            "stdout": "",
            "stderr": "",
        },
        "state_path": str((base / STATE_RELATIVE).relative_to(base)),
        "next_action": "",
    }

    with tempfile.TemporaryDirectory(prefix="change-harness-reviewer-test-") as tmp:
        fixture = Path(tmp)
        output = fixture / "reviewer-output"
        output.mkdir()
        diff = fixture / "change.diff"
        diff.write_text(
            "diff --git a/README.md b/README.md\n"
            "--- a/README.md\n"
            "+++ b/README.md\n"
            "@@ -1 +1 @@\n"
            "-reviewer fixture\n"
            "+reviewer fixture\n",
            encoding="utf-8",
        )
        findings_path = output / "findings.json"
        attestation_path = output / "attestation.json"
        if has_import:
            findings_path = Path(str(findings)).expanduser().resolve()
            attestation_path = Path(str(attestation)).expanduser().resolve()
            result["import"] = {
                "findings": str(findings_path),
                "attestation": str(attestation_path),
            }
        env = dict(os.environ)
        env.update(
            {
                "CH_REVIEW_SEAT": seat,
                "CH_REVIEW_PRINCIPAL": str(row["principal"]),
                "CH_REVIEW_VENDOR": str(row["vendor"]),
                "CH_REVIEW_MODEL_FAMILY": str(row["model_family"]),
                "CH_REVIEW_FRAMEWORK": str(row["framework"]),
                "CH_REVIEW_CONTEXT": str(row["context"]),
                "CH_REVIEW_KEY_ID": key_id,
                "CH_REVIEW_PUBLIC_KEY": str(key_path),
                "CH_REVIEW_REPO": FIXTURE_REPO,
                "CH_REVIEW_CHANGE_ID": FIXTURE_CHANGE,
                "CH_REVIEW_BASE_SHA": FIXTURE_BASE,
                "CH_REVIEW_HEAD_SHA": FIXTURE_HEAD,
                "CH_REVIEW_TREE_SHA": FIXTURE_TREE,
                "CH_REVIEW_POLICY_DIGEST": FIXTURE_POLICY,
                "CH_REVIEW_EVIDENCE_DIGEST": FIXTURE_EVIDENCE,
                "CH_REVIEW_DIFF": str(diff),
                "CH_REVIEW_OUTPUT_DIR": str(output),
                "CH_REVIEW_FINDINGS": str(findings_path),
                "CH_REVIEW_ATTESTATION": str(attestation_path),
                "CH_REVIEW_FIXTURE_DIR": str(fixture),
            }
        )
        if environment:
            # Runner-owned provider credentials and seat keys are injected into
            # the child environment only; they never enter argv, result JSON, or
            # state files.
            for env_key, env_value in environment.items():
                env[str(env_key)] = str(env_value)
        if command is not None:
            try:
                completed = subprocess.run(
                    command,
                    cwd=str(fixture),
                    env=env,
                    shell=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                result["errors"].append(f"REV-TIMEOUT: reviewer command exceeded {timeout:g}s")
            except OSError as exc:
                result["errors"].append(f"REV-COMMAND-FAILED: {exc}")
            else:
                result["command"] = {
                    "exit_code": completed.returncode,
                    "stdout": (completed.stdout or "")[-4000:],
                    "stderr": (completed.stderr or "")[-4000:],
                }
                if completed.returncode != 0:
                    result["errors"].append(
                        f"REV-COMMAND-FAILED: reviewer command exited {completed.returncode}"
                    )
        elif url is not None:
            request_body = {
                "schema": "change-harness/reviewer-request/v0.1",
                "repo": FIXTURE_REPO,
                "change_id": FIXTURE_CHANGE,
                "base_sha": FIXTURE_BASE,
                "head_sha": FIXTURE_HEAD,
                "tree_sha": FIXTURE_TREE,
                "policy_digest": FIXTURE_POLICY,
                "evidence_bundle_digest": FIXTURE_EVIDENCE,
                "diff": diff.read_text(encoding="utf-8"),
                "reviewer": {
                    "seat": seat,
                    "principal": str(row["principal"]),
                    "vendor": str(row["vendor"]),
                    "model_family": str(row["model_family"]),
                    "framework": str(row["framework"]),
                    "context": str(row["context"]),
                    "key_id": key_id,
                },
            }
            response, transport_errors, http_info = _http_review(
                url=str(url),
                token_env=token_env,
                request_body=request_body,
                timeout=timeout,
            )
            result["http"] = http_info
            result["errors"].extend(transport_errors)
            if response is not None:
                findings = response.get("findings")
                attestation = response.get("attestation")
                if isinstance(findings, dict):
                    findings_path.write_text(
                        json.dumps(findings), encoding="utf-8"
                    )
                if isinstance(attestation, dict):
                    attestation_path.write_text(
                        json.dumps(attestation), encoding="utf-8"
                    )
                if not isinstance(findings, dict):
                    result["errors"].append(
                        "REV-OUTPUT-INVALID: HTTP response.findings must be an object"
                    )
                if not isinstance(attestation, dict):
                    result["errors"].append(
                        "REV-ATTESTATION-BAD: HTTP response.attestation must be an object"
                    )

        if not result["errors"]:
            try:
                findings_document = _read_json(findings_path, "reviewer findings")
            except ValueError as exc:
                result["errors"].append(f"REV-OUTPUT-INVALID: {exc}")
            else:
                result["checks"]["findings"] = True
                result["errors"].extend(_check_findings(findings_document))
                try:
                    attestation_document = _read_json(
                        attestation_path, "reviewer attestation"
                    )
                    envelope = _attestation_envelope(attestation_document)
                    statement = envelope_statement(envelope)
                except (ValueError, KeyError, TypeError) as exc:
                    result["errors"].append(f"REV-ATTESTATION-BAD: {exc}")
                else:
                    result["checks"]["attestation"] = True
                    result["errors"].extend(
                        _check_statement(
                            statement,
                            row=row,
                            findings=findings_document,
                            now=started,
                        )
                    )
                    result["errors"].extend(
                        _check_signature(envelope, key_id=key_id, verifier=verifier)
                    )

    result["ok"] = not result["errors"]
    try:
        state_path = _write_state(
            base,
            seat=seat,
            status="passed" if result["ok"] else "failed",
            key_id=key_id,
            detail="; ".join(result["errors"]) or "ok",
            now=started,
        )
    except ReviewerTestError as exc:
        result["errors"].append(str(exc))
        result["ok"] = False
    else:
        result["state_path"] = str(state_path.relative_to(base))
    result["next_action"] = (
        "ch reviewer status --write-registry, then root-sign the candidate"
        if result["ok"]
        else "fix the reviewer output/attestation and rerun ch reviewer test"
    )
    return result


__all__ = [
    "FIXTURE_BASE",
    "FIXTURE_EVIDENCE",
    "FIXTURE_HEAD",
    "FIXTURE_POLICY",
    "FIXTURE_REPO",
    "FIXTURE_TREE",
    "RESULT_SCHEMA",
    "ReviewerTestError",
    "TEST_SCHEMA",
    "run_fixture_test",
]
