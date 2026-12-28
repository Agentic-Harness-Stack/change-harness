from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import uuid
from collections.abc import Callable, Iterable
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path

from change_harness import __version__
from change_harness.verification.admission import AdmissionRequest, admit_with_policy
from change_harness.verification.attestation import Attestation, QuorumPolicy, SeatRegistry
from change_harness.custody.registry import SeatRegistryError, load_seat_registry
from change_harness.root.grant_authority import (
    GrantAuthorityError,
    load_grant_authority,
)
from change_harness.policy.roles import Reviewer
from change_harness.evidence.test_manifest import (
    TestManifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)
from change_harness.policy import classify, load_policy
from change_harness.verification import VerificationProfile, load_profile, plan
from change_harness.verification.verification_report import (
    load_report,
    validate_report,
    verify_report_signature,
)
from change_harness.verification.verify import digest
from change_harness.evidence.dsse import PAYLOAD_TYPE as DSSE_PAYLOAD_TYPE

ADMISSION_SCHEMA = "change-harness/admission-shadow/v0.1"
ADMISSION_INPUTS_SCHEMA = "change-harness/admission-inputs/v0.1"
QUORUM_RISKS = frozenset({"R1", "R2", "R3", "C0"})
_SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
DEFAULT_ADMISSION_PROFILE = (
    Path(__file__).resolve().parents[1] / "profiles" / "change-harness.json"
)
LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})


SUBJECT_EVIDENCE_SCHEMA = "change-harness/subject-evidence/v0.1"
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_PATCH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_STATUS_RE = re.compile(r"^[ACDMRTUXB](?:\d+)?$")
# Mirrors `scripts/subject_evidence.BASELINE_MODES`. `given` keeps the legacy
# contract (base_sha == requested base); `merge-base` lets base_sha be the
# merge-base while `base_input_sha` still has to name the requested base.
_SUBJECT_BASELINES = frozenset({"given", "merge-base"})


def subject_evidence_required(environ: dict[str, str] | None = None) -> bool:
    """Return True when CI must supply a keyless subject-evidence artifact."""

    env = os.environ if environ is None else environ
    if env.get("CHANGE_HARNESS_REQUIRE_SUBJECT_EVIDENCE", "").lower() in {"1", "true", "yes"}:
        return True
    if env.get("GITHUB_ACTIONS", "").lower() == "true":
        return True
    return env.get("CI", "").lower() in {"1", "true", "yes"}


def subject_paths(files: object) -> list[str]:
    """Return every logical path named by subject or legacy file records."""

    paths: list[str] = []
    if not isinstance(files, list):
        return paths
    for item in files:
        if not isinstance(item, dict):
            continue
        path = item.get("path") or item.get("filename")
        previous = item.get("previous_filename")
        if isinstance(path, str) and path:
            paths.append(path)
        if isinstance(previous, str) and previous:
            paths.append(previous)
    return paths


def validate_subject_evidence(subject: object, *, base: str, head: str) -> list[str]:
    """Validate keyless subject evidence before it replaces git diff/fetch.

    ``base`` is the commit the caller asked for, so it must match the evidence's
    recorded input. The evidence's ``base_sha`` is the baseline the diff was
    taken against and may be a merge-base, so it is only compared to ``base``
    when the artifact declares the legacy ``given`` baseline.
    """

    errors: list[str] = []
    if not isinstance(subject, dict):
        return ["subject evidence is not a JSON object"]
    if "schema" in subject and subject.get("schema") != SUBJECT_EVIDENCE_SCHEMA:
        errors.append("subject evidence schema mismatch")
    baseline = subject.get("baseline")
    base_input = subject.get("base_input_sha")
    if base_input is not None:
        if baseline not in _SUBJECT_BASELINES:
            errors.append("subject evidence baseline is invalid")
        elif base_input != base:
            errors.append("subject evidence base input mismatch")
        elif baseline == "given" and subject.get("base_sha") != base_input:
            errors.append("subject evidence base mismatch")
    elif subject.get("base_sha") != base:
        errors.append("subject evidence base mismatch")
    if subject.get("head_sha") != head:
        errors.append("subject evidence head mismatch")
    tree = subject.get("tree_sha")
    if not isinstance(tree, str) or not _SHA_RE.fullmatch(tree):
        errors.append("subject evidence tree_sha is invalid")
    patch = subject.get("patch_digest")
    if not isinstance(patch, str) or not _PATCH_RE.fullmatch(patch):
        errors.append("subject evidence patch_digest is invalid")
    files = subject.get("files")
    if not isinstance(files, list):
        errors.append("subject evidence files must be a list")
        return errors
    if not files:
        errors.append("subject evidence files must not be empty")
    seen: set[str] = set()
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            errors.append(f"subject evidence files[{index}] is not an object")
            continue
        path = item.get("path")
        status = item.get("status")
        previous = item.get("previous_filename")
        if not isinstance(path, str) or not path:
            errors.append(f"subject evidence files[{index}] path is invalid")
        elif path in seen:
            errors.append(f"subject evidence files[{index}] path is duplicated")
        else:
            seen.add(path)
        if not isinstance(status, str) or not _STATUS_RE.fullmatch(status):
            errors.append(f"subject evidence files[{index}] status is invalid")
        elif status[:1] in {"R", "C"} and not isinstance(previous, str):
            errors.append(
                f"subject evidence files[{index}] previous_filename is required"
            )
        if previous is not None and (not isinstance(previous, str) or not previous):
            errors.append(
                f"subject evidence files[{index}] previous_filename is invalid"
            )
    return errors


def load_subject_evidence(
    path: Path | str, *, base: str, head: str
) -> tuple[list[str], dict | None]:
    """Load and validate a keyless subject-evidence artifact."""

    try:
        subject = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"subject evidence invalid: {exc}"], None
    errors = validate_subject_evidence(subject, base=base, head=head)
    if errors:
        return errors, None
    return [], subject


def validate_raw_subject(raw_subject: object, subject: dict) -> list[str]:
    """Reject raw evidence whose claimed tree or patch disagrees with the artifact."""

    errors: list[str] = []
    if not isinstance(raw_subject, dict):
        return ["raw evidence subject is missing"]
    raw_tree = raw_subject.get("tree_sha")
    if not isinstance(raw_tree, str) or raw_tree != subject.get("tree_sha"):
        errors.append("raw evidence tree does not match subject evidence")
    raw_patch = raw_subject.get("patch_digest")
    if not isinstance(raw_patch, str) or raw_patch != subject.get("patch_digest"):
        errors.append("raw evidence patch does not match subject evidence")
    return errors


def _git_subject(base: str, head: str) -> tuple[str, str]:
    """Local/test-only fallback; the CI path must not run git diff or fetch."""

    tree = ""
    patch = ""
    try:
        tree = subprocess.run(
            ["git", "rev-parse", f"{head}^{{tree}}"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        tree = ""
    try:
        patch = "sha256:" + hashlib.sha256(
            subprocess.run(
                ["git", "diff", "--binary", "--no-ext-diff", base, head],
                check=True,
                capture_output=True,
            ).stdout
        ).hexdigest()
    except (OSError, subprocess.CalledProcessError):
        patch = ""
    return tree, patch


_RAN_LINE = re.compile(r"^Ran (?P<count>\d+) tests? in ")
# unittest prints every non-empty category on the result line, in a fixed
# order, and omits the empty ones: ``OK (skipped=3, expected failures=1)``,
# ``FAILED (skipped=25, errors=62)``. A grammar that only knows
# ``failures=`` and ``errors=`` reads a failing run with any skip as "no
# result line" and reports an abort (LegacyPilot #271: 1131 tests, real failures,
# filed as `summary_seen: false`). Each category is parsed by name, so the
# order and the subset unittest chooses do not matter.
_SUMMARY_HEAD = re.compile(
    r"^(?P<word>OK|FAILED|NO TESTS RAN)(?: \((?P<details>[^)]*)\))?$"
)
_SUMMARY_DETAIL = re.compile(
    r"^\s*(?P<key>skipped|failures|errors|expected failures|unexpected successes)"
    r"\s*=\s*(?P<count>\d+)\s*$"
)


def _parse_summary_line(line: str) -> dict | None:
    """Return the result line as counts, or ``None`` if it is not one."""
    head = _SUMMARY_HEAD.match(line)
    if head is None:
        return None
    word = head.group("word")
    details = head.group("details")
    if word == "FAILED" and details is None:
        # unittest never prints a bare FAILED; its line always carries the
        # categories. Something else printed this word.
        return None
    # "NO TESTS RAN" is what unittest prints in place of OK for an empty
    # suite: a seen summary with nothing run, so the zero-collected rule names
    # it instead of "aborted".
    counts = {"ok": word == "OK"}
    if details is not None:
        if not details.strip():
            return None
        for item in details.split(","):
            part = _SUMMARY_DETAIL.match(item)
            if part is None:
                return None
            counts[part.group("key")] = int(part.group("count"))
    return counts


def _scan_test_summary(output: str) -> tuple[int | None, int | None, int | None, bool]:
    """Read the unittest counts that are actually present in ``output``."""

    collected: int | None = None
    skipped: int | None = None
    failed: int | None = None
    summary_seen = False
    for line in output.splitlines():
        if collected is None and (ran := _RAN_LINE.match(line)) is not None:
            collected = int(ran.group("count"))
        elif (summary := _parse_summary_line(line)) is not None:
            summary_seen = True
            if summary["ok"]:
                skipped = summary.get("skipped", 0)
                failed = 0
            else:
                # Errors and unexpected successes both fail the run; a FAILED
                # line reports skips only when there were some, so the count
                # stays unknown rather than zero when unittest omitted it.
                failed = (
                    summary.get("failures", 0)
                    + summary.get("errors", 0)
                    + summary.get("unexpected successes", 0)
                )
                if "skipped" in summary:
                    skipped = summary["skipped"]
                elif failed == 0:
                    # Only "NO TESTS RAN" gets here: a summary with no failure
                    # category and nothing run. Record zero skips so the counts
                    # stay arithmetic; the zero-collected rule fails it.
                    skipped = 0
    # ``skipped`` is read from whichever summary line carries it. unittest
    # omits it when nothing skipped, so a FAILED line without ``skipped=``
    # leaves the count unknown rather than zero.
    return collected, skipped, failed, summary_seen


def parse_tests(output: str, returncode: int) -> dict:
    """Summarise a unittest run without inventing counts it did not see.

    Every field is either read from the output or reported as unknown. The
    previous version derived ``failed: 1`` from *any* non-zero exit and
    ``collected: max(collected, 1)`` from an empty output, so three different
    situations produced byte-identical evidence (night board round 19):

    * the interpreter never started,
    * the suite aborted after printing ``Ran N tests`` but before the result
      line,
    * exactly one test failed.

    All three read as "1 failed", and the artifact carried nothing that could
    tell them apart - the #414 bundle reported ``collected: 2481, failed: 1,
    skipped: 0`` for a run that never printed a result line at all. A count
    that a gate acts on must mean one thing.
    """

    collected, skipped, failed, summary_seen = _scan_test_summary(output)
    if collected is None:
        return {
            "collected": None,
            "passed": None,
            "failed": None,
            "skipped": None,
            "summary_seen": summary_seen,
            "reason": "no 'Ran N tests' line: the test runner produced no result",
        }
    if not summary_seen:
        return {
            "collected": collected,
            "passed": None,
            "failed": None,
            "skipped": None,
            "summary_seen": False,
            "reason": (
                f"test runner aborted after 'Ran {collected} tests' "
                "without an OK/FAILED result line"
            ),
        }
    if failed == 0:
        return {
            "collected": collected,
            "passed": collected - skipped,
            "failed": 0,
            "skipped": skipped,
            "summary_seen": True,
        }
    return {
        "collected": collected,
        "passed": None,
        "failed": failed,
        "skipped": skipped,
        "summary_seen": True,
    }


_TEST_EVIDENCE_FIELDS = (
    "ran_on_head",
    "trusted_test_set",
    "collected",
    "passed",
    "failed",
    "skipped",
    "junit_digest",
    "log_digest",
    "test_files_changed",
    # Carried out of the trusted suite so the bundle can name the tests it
    # skipped. Without it the raw evidence kept only the summary count, so a
    # run whose skips came from the trusted suite reached the gate as
    # `skipped: 3` with no ids at all and the blocked names lived in no
    # artifact (night board Q4, round 17).
    "skipped_ids",
)


def evidence_tests_payload(tests: dict) -> dict:
    """Copy only the test fields allowed by the evidence-bundle schema."""

    payload = {
        "ran_on_head": True,
        "trusted_test_set": True,
        "test_files_changed": False,
    }
    for key in _TEST_EVIDENCE_FIELDS:
        if key in tests:
            payload[key] = tests[key]
    return payload


def _id_list(tests: dict, key: str, errors: list[str]) -> list[str] | None:
    if key not in tests:
        errors.append(f"trusted test evidence is missing {key}")
        return None
    value = tests[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"trusted test evidence {key} must be a list of strings")
        return None
    return list(value)


def _expected_manifest(ids: list[str]) -> TestManifest:
    return TestManifest(
        ids=tuple(ids),
        digest="sha256:" + "0" * 64,
        file_count=0,
        files=(),
    )


HIDDEN_TESTS_SCHEMA = "change-harness/hidden-tests/v0.1"


def _ids_digest(ids: list[str]) -> str:
    if not ids:
        return ""
    return manifest_digest(_expected_manifest(sorted(set(ids))))


def _hidden_id_list(
    hidden: dict,
    key: str,
    errors: list[str],
    *,
    required: bool = True,
) -> list[str] | None:
    if key not in hidden:
        if required:
            errors.append(f"hidden test evidence is missing {key}")
        return None
    value = hidden[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"hidden test evidence {key} must be a list of strings")
        return None
    if len(set(value)) != len(value):
        errors.append(f"hidden test evidence {key} must not contain duplicates")
        return None
    return list(value)


def validate_hidden_tests(hidden: dict, *, head: str) -> list[str]:
    """Reject hidden-test evidence that is not a clean pass on the exact head.

    Self-reported missing/unexpected IDs are never trusted: both are recomputed
    from the expected/actual ID sets, and the ID digests are recomputed rather
    than accepted from the report.
    """

    errors: list[str] = []
    if not isinstance(hidden, dict):
        return ["hidden test evidence is not a JSON object"]
    if "schema" in hidden and hidden.get("schema") != HIDDEN_TESTS_SCHEMA:
        errors.append("hidden test evidence schema mismatch")
    if hidden.get("ok") is not True:
        errors.append("hidden test evidence is not ok")
    if hidden.get("authorizes_merge") is not False:
        errors.append("hidden test evidence must not authorize merge")
    if hidden.get("head") != head:
        errors.append("hidden test evidence head mismatch")
    if hidden.get("failed") != 0:
        errors.append("hidden tests failed")
    if hidden.get("skipped") != 0:
        errors.append("hidden tests skipped cases")
    collected = hidden.get("collected")
    if not isinstance(collected, int) or isinstance(collected, bool) or collected <= 0:
        errors.append("hidden tests collected no cases")
        collected = None

    expected_ids = _hidden_id_list(hidden, "expected_ids", errors)
    actual_ids = _hidden_id_list(hidden, "actual_ids", errors)
    reported_missing = _hidden_id_list(hidden, "missing_ids", errors, required=False)
    reported_unexpected = _hidden_id_list(hidden, "unexpected_ids", errors, required=False)
    if expected_ids is None or actual_ids is None:
        return errors
    if not expected_ids:
        errors.append("hidden test evidence has no expected ids")
    if not actual_ids:
        errors.append("hidden test evidence has no actual ids")
    if not expected_ids or not actual_ids:
        return errors

    expected_set = set(expected_ids)
    actual_set = set(actual_ids)
    missing = sorted(expected_set - actual_set)
    unexpected = sorted(actual_set - expected_set)
    if missing:
        errors.append("hidden tests missing expected ids: " + ", ".join(missing))
    if unexpected:
        errors.append("hidden tests reported unexpected ids: " + ", ".join(unexpected))
    if reported_missing is not None and sorted(reported_missing) != missing:
        errors.append("hidden test evidence missing_ids mismatch")
    if reported_unexpected is not None and sorted(reported_unexpected) != unexpected:
        errors.append("hidden test evidence unexpected_ids mismatch")
    if collected is not None and collected != len(actual_ids):
        errors.append("hidden test evidence collected count does not match actual ids")

    expected_digest = _ids_digest(expected_ids)
    actual_digest = _ids_digest(actual_ids)
    reported_expected_digest = hidden.get("expected_digest")
    if (
        isinstance(reported_expected_digest, str)
        and reported_expected_digest
        and reported_expected_digest != expected_digest
    ):
        errors.append("hidden test evidence expected_digest does not match expected_ids")
    reported_actual_digest = hidden.get("actual_digest")
    if (
        isinstance(reported_actual_digest, str)
        and reported_actual_digest
        and reported_actual_digest != actual_digest
    ):
        errors.append("hidden test evidence actual_digest does not match actual_ids")
    return errors


def _string_ids(hidden: dict, key: str) -> list[str]:
    value = hidden.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _hidden_count(hidden: dict, key: str) -> int:
    value = hidden.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def hidden_tests_payload(hidden: dict, *, head: str) -> dict:
    """Return the schema-pinned hidden-test summary with recomputed digests."""

    collected = _hidden_count(hidden, "collected")
    failed = _hidden_count(hidden, "failed")
    skipped = _hidden_count(hidden, "skipped")
    passed = _hidden_count(hidden, "passed")
    if "passed" not in hidden:
        passed = max(collected - failed - skipped, 0)
    return {
        "report_digest": digest(hidden),
        "head_sha": head,
        "collected": collected,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "expected_digest": _ids_digest(_string_ids(hidden, "expected_ids")),
        "actual_digest": _ids_digest(_string_ids(hidden, "actual_ids")),
    }


def hidden_tests_required(
    environ: dict[str, str] | None = None, *, risk: str | None = None
) -> bool:
    """Return True when hidden-test evidence is mandatory.

    R1 tests-only changes always require the main-controlled hidden oracle,
    even outside CI. Environment-driven requirement remains the default for
    other risk classes so R0 behavior is unchanged.
    """

    if risk is not None and str(risk).strip().upper() == "R1":
        return True
    env = os.environ if environ is None else environ
    if env.get("CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS", "").lower() in {"1", "true", "yes"}:
        return True
    return env.get("GITHUB_ACTIONS", "").lower() == "true" or env.get(
        "CI", ""
    ).lower() in {"1", "true", "yes"}


R1_TEST_INTEGRITY_FIELDS = ("removed_test_ids", "weakened_test_ids")


def validate_r1_oracle(
    tests: dict, *, files: object, hidden: dict | None
) -> list[str]:
    """Fail closed when an R1 tests-only change reduces or omits the oracle.

    The trusted test producer compares base and head test IDs and assertion
    counts with AST only. This gate requires those integrity fields, rejects a
    reported removal or weakening, rejects a committed deletion/rename of a
    ``tests/`` file, and requires the main-controlled hidden-test verdict.
    """

    errors: list[str] = []
    if not isinstance(tests, dict):
        return ["R1 test evidence is missing"]
    for key in R1_TEST_INTEGRITY_FIELDS:
        value = tests.get(key)
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in value
        ):
            errors.append(f"R1 test evidence {key} must be a list of strings")
        elif value:
            errors.append(f"R1 test evidence reports {key}: " + ", ".join(value))
    if hidden is None:
        errors.append("R1 change requires hidden test evidence")
    if isinstance(files, list):
        for item in files:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            status = item.get("status")
            previous = item.get("previous_filename")
            if not isinstance(status, str):
                continue
            if (
                status[:1] == "D"
                and isinstance(path, str)
                and path.startswith("tests/")
            ):
                errors.append(f"R1 tests-only change deletes a test file: {path}")
            if (
                status[:1] in {"R", "C"}
                and isinstance(previous, str)
                and previous.startswith("tests/")
                and not (isinstance(path, str) and path.startswith("tests/"))
            ):
                errors.append(
                    "R1 tests-only change moves a test file out of tests/: "
                    f"{previous} -> {path}"
                )
    return errors


def load_hidden_tests(
    path: Path | str | None,
    *,
    head: str,
    required: bool = True,
) -> tuple[list[str], dict | None]:
    """Load hidden-test evidence and fail closed when CI requires it."""

    if path is None:
        if required:
            return ["hidden test evidence is required in CI but was not provided"], None
        return [], None
    try:
        hidden = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"hidden test evidence invalid: {exc}"], None
    errors = validate_hidden_tests(hidden, head=head)
    if errors:
        return errors, None
    return [], hidden


def validate_admission_inputs(
    document: object,
    *,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str | None = None,
) -> list[str]:
    """Validate a quorum verdict produced by ``scripts/check_admission_inputs.py``."""

    if not isinstance(document, dict):
        return ["admission inputs must be a JSON object"]
    errors: list[str] = []
    if document.get("schema") != ADMISSION_INPUTS_SCHEMA:
        errors.append("admission inputs schema mismatch")
    subject = document.get("subject")
    if not isinstance(subject, dict):
        errors.append("admission inputs subject is missing")
    else:
        if subject.get("repo") != repo:
            errors.append("admission inputs repo mismatch")
        if str(subject.get("change_id")) != change_id:
            errors.append("admission inputs change_id mismatch")
        if subject.get("base_sha") != base or subject.get("head_sha") != head:
            errors.append("admission inputs base/head mismatch")
        if tree is not None and subject.get("tree_sha") != tree:
            errors.append("admission inputs tree mismatch")
        if document.get("decision") not in (None, "PASS"):
            errors.append("admission inputs decision is not PASS")
    if document.get("ok") is not True:
        errors.append("admission inputs did not pass")
    if document.get("missing_seats") != 0:
        errors.append("admission inputs report missing seats")
    required_seats = document.get("required_seats")
    if isinstance(required_seats, bool) or not isinstance(required_seats, int) or required_seats < 1:
        errors.append("admission inputs require a positive required_seats")
    accepted = document.get("accepted_principals")
    if (
        not isinstance(accepted, list)
        or not accepted
        or not all(isinstance(item, str) and item for item in accepted)
    ):
        errors.append("admission inputs lack accepted principals")
    registry = document.get("registry")
    if not isinstance(registry, dict):
        errors.append("admission inputs registry metadata is missing")
    else:
        if registry.get("signature_verified") is not True:
            errors.append("admission inputs registry signature is not verified")
        if not _is_sha256(registry.get("digest")):
            errors.append("admission inputs registry digest is invalid")
    if not _is_sha256(document.get("attestation_set_digest")):
        errors.append("admission inputs attestation set digest is invalid")
    if not _is_sha256(document.get("authority_set_hash")):
        errors.append("admission inputs authority set hash is invalid")
    return errors


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))


def admission_inputs_payload(document: dict) -> dict:
    registry = document["registry"]
    return {
        "verdict_digest": digest(document),
        "authority_set_hash": document["authority_set_hash"],
        "attestation_set_digest": document["attestation_set_digest"],
        "registry_digest": registry["digest"],
        "registry_version": registry.get("version"),
        "registry_epoch": registry.get("epoch"),
        "registry_signature_key_id": registry.get("signature_key_id"),
        "accepted_principals": list(document["accepted_principals"]),
        "required_seats": document["required_seats"],
    }


def load_admission_inputs(
    path: Path | str | None,
    *,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str | None = None,
    required: bool = False,
) -> tuple[list[str], dict | None]:
    """Load the quorum verdict and fail closed when a quorum-bearing risk needs it."""

    if path is None:
        if required:
            return ["admission quorum inputs are required for this risk class"], None
        return [], None
    target = Path(path)
    if target.is_dir():
        return [f"admission inputs invalid: path is a directory: {target}"], None
    if not target.is_file():
        return [f"admission inputs invalid: path is missing: {target}"], None
    try:
        document = json.loads(target.read_text(encoding="utf-8-sig"))
    except OSError:
        return [f"admission inputs invalid: path is unreadable: {target}"], None
    except ValueError as exc:
        return [f"admission inputs invalid: {exc}"], None
    errors = validate_admission_inputs(
        document,
        repo=repo,
        change_id=change_id,
        base=base,
        head=head,
        tree=tree,
    )
    if errors:
        return errors, None
    return [], admission_inputs_payload(document)


def validate_test_evidence(test_evidence: dict, *, base: str, head: str) -> list[str]:
    """Reject test evidence whose expected and actual test IDs do not match."""

    errors: list[str] = []
    if not isinstance(test_evidence, dict):
        return ["trusted test evidence is not a JSON object"]
    if test_evidence.get("base_sha") != base or test_evidence.get("head_sha") != head:
        errors.append("trusted test evidence base/head mismatch")
    tests = test_evidence.get("tests")
    if not isinstance(tests, dict):
        errors.append("trusted test evidence tests block is missing")
        return errors
    if tests.get("ran_on_head") is not True or tests.get("trusted_test_set") is not True:
        errors.append("trusted test evidence is not bound to head")
    if tests.get("failed") or tests.get("collected", 0) == 0:
        errors.append("trusted tests failed")
    # Skip evidence: the zero-skip rule, tightened so the count can no longer
    # stand in for the ids. `skipped` must be derivable from `skipped_ids`, and
    # any named skip blocks the run on its own -- a bundle that reports
    # `skipped: 0` while listing skipped ids is internally inconsistent and
    # must fail closed instead of being read as "nothing was skipped".
    skipped_ids = tests.get("skipped_ids")
    if skipped_ids is None:
        errors.append("trusted test evidence is missing skipped_ids")
        skipped_ids = []
    elif not isinstance(skipped_ids, list) or not all(
        isinstance(item, str) and item for item in skipped_ids
    ):
        errors.append("trusted test evidence skipped_ids must be a list of test ids")
        skipped_ids = []
    else:
        skipped_ids = list(skipped_ids)
    reported_skipped = tests.get("skipped", 0)
    if isinstance(reported_skipped, bool) or not isinstance(reported_skipped, int):
        errors.append("trusted test evidence skipped must be an integer")
        reported_skipped = 0
    if reported_skipped != len(skipped_ids):
        # Fail closed on the ambiguity itself, not only on the skips it hides.
        errors.append(
            "trusted tests skipped count does not match skipped_ids "
            f"({reported_skipped} vs {len(skipped_ids)})"
        )
    if skipped_ids:
        errors.append(
            "trusted tests skipped cases: " + ", ".join(str(item) for item in skipped_ids)
        )
    expected_ids = _id_list(tests, "expected_ids", errors)
    actual_ids = _id_list(tests, "actual_ids", errors)
    reported_missing = _id_list(tests, "missing_ids", errors)
    reported_unexpected = _id_list(tests, "unexpected_ids", errors)
    expected_digest = tests.get("expected_digest")
    if not isinstance(expected_digest, str) or not expected_digest:
        errors.append("trusted test evidence is missing expected_digest")
        expected_digest = None

    if expected_ids is None or actual_ids is None:
        return errors
    if not expected_ids:
        errors.append("trusted test evidence has no expected ids")
        return errors
    if not actual_ids:
        errors.append("trusted test evidence has no actual ids")
        return errors

    expected_canonical = expected_ids == sorted(set(expected_ids))
    if not expected_canonical:
        errors.append("trusted test expected_ids must be sorted and unique")
    if actual_ids != sorted(set(actual_ids)):
        errors.append("trusted test actual_ids must be sorted and unique")
    if not expected_canonical:
        return errors

    manifest = _expected_manifest(expected_ids)
    if expected_digest is not None:
        computed = manifest_digest(manifest)
        if expected_digest != computed:
            errors.append("trusted test expected_digest does not match expected_ids")

    missing = list(missing_expected(actual_ids, manifest))
    unexpected = list(unexpected_ids(actual_ids, manifest))
    if missing:
        errors.append("trusted tests missing expected ids: " + ", ".join(missing))
    if unexpected:
        errors.append("trusted tests reported unexpected ids: " + ", ".join(unexpected))
    if reported_missing is not None and reported_missing != missing:
        errors.append("trusted test evidence missing_ids mismatch")
    if reported_unexpected is not None and reported_unexpected != unexpected:
        errors.append("trusted test evidence unexpected_ids mismatch")
    if tests.get("collected") != len(expected_ids):
        errors.append("trusted test evidence collected count does not match expected ids")
    return errors


def failure_report(
    repo: str,
    head: str,
    base: str,
    errors: list[str],
    *,
    app_id: int | None = None,
    installation_id: int | None = None,
) -> dict:
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    external = "chf:" + digest({"repo": repo, "base": base, "head": head})[7:39]
    inputs = {"repo": repo, "base_sha": base, "head_sha": head}
    if app_id is not None:
        inputs["app_id"] = app_id
    if installation_id is not None:
        inputs["installation_id"] = installation_id
    report = {
        "schema": "change-harness/verify-report/v0.1",
        "report_id": str(uuid.uuid4()),
        "generated_at": now,
        "tool": {"name": "change-harness", "version": __version__},
        "inputs": inputs,
        "verification": {
            "scope": "trusted-verifier",
            "structural_ok": False,
            "signatures_verified": False,
            "errors": errors,
        },
        "consumption": {"checked": False, "state": "NOT_CHECKED", "consumed": False},
        "verdict": "FAIL",
        "conclusion": "failure",
        "exit_code": 1,
        "external_id": external,
        "authorizes_merge": False,
        "check_run": None,
    }
    digest_input = dict(report)
    digest_input.pop("report_digest", None)
    report["report_digest"] = digest(digest_input)
    return report


def _admission_error(risk: str, reasons: Iterable[str]) -> dict:
    return {
        "schema": ADMISSION_SCHEMA,
        "ok": False,
        "risk": str(risk).upper(),
        "selected": [],
        "required": [],
        "missing": [],
        "reasons": list(reasons),
        "authorizes_merge": False,
        "authority_set_hash": "",
        "verification_passed": False,
    }


def _shadow_error(risk: str, exc: BaseException) -> dict:
    return _admission_error(
        risk, [f"admission shadow could not be computed: {exc}"]
    )


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _shadow_request(
    *,
    risk: str,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str,
    paths: list[str],
    policy: dict,
) -> AdmissionRequest:
    return AdmissionRequest(
        risk=risk,
        base_sha=base,
        head_sha=head,
        tree_sha=tree,
        policy_digest=digest(policy),
        evidence_bundle_digest=digest(
            {
                "repo": repo,
                "change_id": change_id,
                "base_sha": base,
                "head_sha": head,
                "tree_sha": tree,
                "paths": list(paths),
            }
        ),
    )


def _shadow_plan(
    profile: VerificationProfile, risk: str
) -> tuple[list[str], list[str], list[str], bool, list[str]]:
    selected: list[str] = []
    required: list[str] = []
    missing: list[str] = []
    plan_ok = False
    plan_reasons: list[str] = []
    try:
        planned = plan(profile, "verify", risk)
    except ValueError as exc:
        plan_reasons.append(f"verification plan could not be computed: {exc}")
    else:
        selected = list(planned.selected)
        required = list(planned.required)
        missing = list(planned.missing)
        plan_ok = planned.ok
        if planned.reason:
            plan_reasons.append(planned.reason)
        plan_reasons.extend(
            f"verify cadence is missing required phase: {name}" for name in planned.missing
        )
    return selected, required, missing, plan_ok, plan_reasons


def admission_shadow(
    *,
    profile_path: Path | str,
    risk: str,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str,
    paths: list[str],
    policy: dict,
    now: datetime | str,
) -> dict:
    """Record the policy-derived admission decision as a non-authorizing shadow.

    The shadow is fail-closed: a profile load, admission, or verification-plan
    error becomes an explicit ``ok: false`` record. It never authorizes a merge
    and never grants authority, so callers must treat it as evidence only.
    """
    try:
        profile: VerificationProfile = load_profile(profile_path)
        request = _shadow_request(
            risk=risk,
            repo=repo,
            change_id=change_id,
            base=base,
            head=head,
            tree=tree,
            paths=paths,
            policy=policy,
        )
        decision = admit_with_policy(
            request,
            paths=paths,
            policy=policy,
            available_reviewers=(),
            attestations=(),
            quorum_policy=None,
            registry=None,
            signature_verifier=None,
            grant_verifier=None,
            now=now,
            profile=profile,
            mode="shadow",
        )
    except Exception as exc:  # fail closed on any shadow computation error
        return _shadow_error(risk, exc)

    selected, required, missing, plan_ok, plan_reasons = _shadow_plan(profile, risk)
    reasons = _unique([*decision.reasons, *plan_reasons])
    return {
        "schema": ADMISSION_SCHEMA,
        "ok": decision.ok and plan_ok,
        "risk": decision.role_plan.risk,
        "selected": selected,
        "required": required,
        "missing": missing,
        "reasons": reasons,
        "authorizes_merge": False,
        "authority_set_hash": decision.authority_set_hash,
        "verification_passed": decision.verification_passed,
    }


def _derive_reviewers(attestations: Iterable[Attestation]) -> tuple[Reviewer, ...]:
    reviewers: dict[str, Reviewer] = {}
    for attestation in attestations:
        if not isinstance(attestation, Attestation):
            continue
        reviewers.setdefault(
            attestation.principal,
            Reviewer(
                principal=attestation.principal,
                vendor=attestation.vendor,
                model_family=attestation.model_family,
                framework=attestation.framework,
                context=attestation.context,
                seats=frozenset({attestation.seat}),
            ),
        )
    return tuple(reviewers.values())


def _normalize_attestation_item(item: object) -> dict:
    if not isinstance(item, dict):
        raise ValueError("not an object")
    if "payloadType" not in item and "payload" not in item:
        return item
    if item.get("payloadType") != DSSE_PAYLOAD_TYPE:
        raise ValueError("DSSE payloadType is not supported")
    payload = item.get("payload")
    if not isinstance(payload, str):
        raise ValueError("DSSE payload is missing")
    try:
        decoded = base64.b64decode(payload, validate=True)
        document = json.loads(decoded)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"DSSE payload is invalid: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError("DSSE payload must be an object")
    signatures = item.get("signatures")
    if not isinstance(signatures, list) or len(signatures) != 1:
        raise ValueError("DSSE envelope must carry exactly one signature")
    signature = signatures[0]
    if not isinstance(signature, dict):
        raise ValueError("DSSE envelope signature must be an object")
    sig = signature.get("sig")
    if not isinstance(sig, str) or not sig:
        raise ValueError("DSSE envelope signature is empty")
    document = dict(document)
    document["signature"] = sig
    keyid = signature.get("keyid")
    if isinstance(keyid, str) and keyid:
        document["key_id"] = keyid
    if document.get("schema") == "change-harness/attestation/v0.1":
        document.pop("schema")
    return document


def load_attestations(
    path: Path | str,
) -> tuple[list[str], tuple[Attestation, ...]]:
    """Load reviewer attestations from a JSON list or ``{"attestations": [...]}``.

    Every attestation must already be signed; signature trust is checked by the
    injected verifier during admission, not by this loader.
    """

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"attestations invalid: {exc}"], ()
    if isinstance(data, dict):
        items = data.get("attestations")
    elif isinstance(data, list):
        items = data
    else:
        return ["attestations must be a JSON list or an object with attestations"], ()
    if not isinstance(items, list) or not items:
        return ["attestations must be a non-empty list"], ()

    allowed = {field.name for field in fields(Attestation)}
    attestations: list[Attestation] = []
    errors: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"attestations[{index}] is not an object")
            continue
        try:
            document = _normalize_attestation_item(item)
        except ValueError as exc:
            errors.append(f"attestations[{index}] is invalid: {exc}")
            continue
        unknown = sorted(set(document) - allowed)
        if unknown:
            errors.append(
                f"attestations[{index}] has unknown fields: {', '.join(unknown)}"
            )
            continue
        try:
            attestations.append(Attestation(**document))
        except (TypeError, ValueError) as exc:
            errors.append(f"attestations[{index}] is invalid: {exc}")
    if errors:
        return errors, ()
    return [], tuple(attestations)


_QUORUM_POLICY_FIELDS = (
    "required_seats",
    "require_distinct_vendor",
    "require_distinct_model_family",
    "require_distinct_framework",
    "require_distinct_context",
)


def load_quorum_policy(
    path: Path | str,
) -> tuple[list[str], QuorumPolicy | None]:
    """Load a reviewer-only quorum policy from trusted CLI input."""

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"quorum policy invalid: {exc}"], None
    if not isinstance(data, dict):
        return ["quorum policy must be a JSON object"], None
    unknown = sorted(set(data) - set(_QUORUM_POLICY_FIELDS))
    if unknown:
        return [f"quorum policy has unknown fields: {', '.join(unknown)}"], None
    values: dict[str, object] = {
        name: True
        for name in _QUORUM_POLICY_FIELDS
        if name != "required_seats"
    }
    values.update(
        {name: data[name] for name in _QUORUM_POLICY_FIELDS if name in data}
    )
    if "required_seats" not in data:
        return ["quorum policy must declare required_seats"], None
    try:
        policy = QuorumPolicy(**values)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        return [f"quorum policy invalid: {exc}"], None
    return [], policy


def verify_signed_registry(
    registry_path: Path | str | None,
    signature_path: Path | str | None,
    public_key_path: Path | str | None,
    public_key_digest: str | None,
    *,
    cosign: str = "cosign",
) -> list[str]:
    """Verify a detached signature over the seat-registry document.

    No registry is considered trusted without a supplied signature bundle, a
    trusted public key, and that key's expected digest. There is no fallback to
    an unsigned or locally generated registry.
    """

    missing = [
        name
        for name, value in (
            ("--seat-registry", registry_path),
            ("--seat-registry-signature-bundle", signature_path),
            ("--seat-registry-public-key", public_key_path),
            ("--seat-registry-public-key-digest", public_key_digest),
        )
        if not value
    ]
    if missing:
        return [
            "signed seat registry requires " + ", ".join(missing)
        ]
    from change_harness.verification.signature import CosignVerifier

    result = CosignVerifier(
        Path(str(public_key_path)), cosign, public_key_digest
    ).verify(Path(str(registry_path)), Path(str(signature_path)))
    if not result.ok:
        return [f"seat registry signature verification failed: {result.detail}"]
    return []


def cosign_attestation_verifier(
    public_keys_dir: Path | str | None,
    *,
    cosign: str = "cosign",
) -> Callable[[Attestation], bool]:
    """Return a fail-closed cosign verifier for signed attestations.

    Each attestation is verified against ``<public_keys_dir>/<key_id>.pub``
    using the canonical payload from :mod:`agent_attest`. Missing keys,
    missing tooling, or a non-zero cosign result all fail closed.
    """

    directory = Path(str(public_keys_dir)) if public_keys_dir else None

    def verify(attestation: Attestation) -> bool:
        if directory is None or not isinstance(attestation, Attestation):
            return False
        if not attestation.key_id:
            return False
        key_path = directory / f"{attestation.key_id}.pub"
        if not key_path.is_file():
            return False
        try:
            from agent_attest import canonical_payload
            from change_harness.evidence.dsse import PAYLOAD_TYPE, pae
        except Exception:
            return False
        try:
            payload = pae(PAYLOAD_TYPE, canonical_payload(attestation))
        except Exception:
            return False
        try:
            with tempfile.TemporaryDirectory(
                prefix="change-harness-attest-verify-"
            ) as tmp:
                payload_path = Path(tmp) / "payload.json"
                signature_path = Path(tmp) / "payload.sig"
                payload_path.write_bytes(payload)
                signature_path.write_text(
                    attestation.signature, encoding="utf-8"
                )
                result = subprocess.run(
                    [
                        cosign,
                        "verify-blob",
                        "--key",
                        str(key_path),
                        "--signature",
                        str(signature_path),
                        "--insecure-ignore-tlog=true",
                        str(payload_path),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
        except OSError:
            return False
        return result.returncode == 0

    return verify


def admission_gate(
    *,
    profile_path: Path | str,
    risk: str,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str,
    paths: list[str],
    policy: dict,
    now: datetime | str,
    attestations: Iterable[Attestation] = (),
    registry: SeatRegistry | None = None,
    quorum_policy: QuorumPolicy | None = None,
    signature_verifier: Callable[[Attestation], bool] | None = None,
    registry_verified: bool = False,
    verification: dict | None = None,
    available_reviewers: Iterable[Reviewer] | None = None,
    grant_id: str | None = None,
    grant_verifier: Callable[[str], bool] | None = None,
) -> dict:
    """Compute a real, non-authorizing gate admission for R1+ changes.

    The gate requires a verified signed seat registry, reviewer attestations, a
    quorum policy, and an attestation signature verifier. Any missing input
    fails closed. The returned record still never authorizes a merge; it only
    carries quorum authority for the permit/verification layers.
    """

    normalized = str(risk).strip().upper()
    if normalized == "R0":
        return _admission_error(
            normalized, ["gate admission is only defined for R1+ changes"]
        )

    failures: list[str] = []
    if not registry_verified:
        failures.append("signed seat registry was not verified")
    if not isinstance(registry, SeatRegistry):
        failures.append("seat registry is required for a gate admission")
    if not isinstance(quorum_policy, QuorumPolicy):
        failures.append("quorum policy is required for a gate admission")
    if not callable(signature_verifier):
        failures.append("attestation signature verifier is required")
    attestation_items = tuple(attestations)
    if not attestation_items:
        failures.append(f"{normalized} gate admission requires reviewer attestations")
    if failures:
        return _admission_error(normalized, failures)

    try:
        profile: VerificationProfile = load_profile(profile_path)
        artifact_digest = None
        if isinstance(verification, dict):
            value = verification.get("artifact_digest")
            if isinstance(value, str) and value:
                artifact_digest = value
        request = AdmissionRequest(
            risk=normalized,
            base_sha=base,
            head_sha=head,
            tree_sha=tree,
            policy_digest=digest(policy),
            evidence_bundle_digest=digest(
                {
                    "repo": repo,
                    "change_id": change_id,
                    "base_sha": base,
                    "head_sha": head,
                    "tree_sha": tree,
                    "paths": list(paths),
                }
            ),
            verification=verification,
            artifact_digest=artifact_digest,
            grant_id=grant_id,
        )
        reviewers = (
            tuple(available_reviewers)
            if available_reviewers is not None
            else _derive_reviewers(attestation_items)
        )
        decision = admit_with_policy(
            request,
            paths=paths,
            policy=policy,
            available_reviewers=reviewers,
            attestations=attestation_items,
            quorum_policy=quorum_policy,
            registry=registry,
            signature_verifier=signature_verifier,
            grant_verifier=grant_verifier,
            now=now,
            profile=profile,
            mode="gate",
        )
    except Exception as exc:  # fail closed on any gate computation error
        return _admission_error(
            normalized, [f"gate admission could not be computed: {exc}"]
        )

    selected: list[str] = []
    required: list[str] = []
    missing: list[str] = []
    plan_ok = False
    plan_reasons: list[str] = []
    try:
        planned = plan(profile, "verify", normalized)
    except ValueError as exc:
        plan_reasons.append(f"verification plan could not be computed: {exc}")
    else:
        selected = list(planned.selected)
        required = list(planned.required)
        missing = list(planned.missing)
        plan_ok = planned.ok
        if planned.reason:
            plan_reasons.append(planned.reason)
        plan_reasons.extend(
            f"verify cadence is missing required phase: {name}"
            for name in planned.missing
        )

    reasons = _unique([*decision.reasons, *plan_reasons])
    authority = decision.authority_set_hash
    if not authority:
        reasons.append("gate admission requires a non-empty authority_set_hash")
    elif authority == LEGACY_AUTHORITY_SET_HASH:
        reasons.append("gate admission authority_set_hash is the legacy placeholder")
    ok = (
        decision.ok
        and plan_ok
        and bool(authority)
        and authority != LEGACY_AUTHORITY_SET_HASH
    )
    quorum = decision.quorum
    accepted_principals = (
        list(quorum.accepted_principals) if quorum is not None else []
    )
    required_seats = quorum.required_seats if quorum is not None else 0
    return {
        "schema": ADMISSION_SCHEMA,
        "ok": ok,
        "risk": decision.role_plan.risk,
        "selected": selected,
        "required": required,
        "missing": missing,
        "reasons": reasons,
        "authorizes_merge": False,
        "authority_set_hash": authority,
        "verification_passed": decision.verification_passed,
        "accepted_principals": accepted_principals,
        "required_seats": required_seats,
    }


def verify_verification_report(
    path: Path | str | None,
    *,
    profile_path: Path | str,
    risk: str,
    base: str,
    head: str,
    tree: str,
    cadence: str = "verify",
    require_artifact_digest: bool = True,
    require_signature: bool = False,
    signature_bundle: Path | str | None = None,
    public_key: Path | str | None = None,
    public_key_digest: str | None = None,
    cosign: str = "cosign",
) -> tuple[dict | None, dict | None, list[str]]:
    """Load and validate an R1+ verification report against the subject.

    A missing report, a malformed report, a report bound to another profile,
    risk, cadence, base, head, tree, or artifact, and an unsigned report when a
    signature is required all fail closed. The returned summary is what the
    evidence bundle and permit carry; it never authorizes a merge by itself.
    """

    if path is None:
        return None, None, [f"{risk} change requires a verification report"]

    report, errors = load_report(path)
    if report is None:
        return None, None, errors

    try:
        profile = load_profile(profile_path)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return None, None, [f"verification profile invalid: {exc}"]

    errors.extend(
        validate_report(
            report,
            profile=profile,
            cadence=cadence,
            risk=risk,
            base=base,
            head=head,
            tree=tree,
            require_artifact_digest=require_artifact_digest,
        )
    )

    if require_signature or signature_bundle is not None:
        errors.extend(
            verify_report_signature(
                path,
                signature_bundle=signature_bundle,
                public_key=public_key,
                public_key_digest=public_key_digest,
                cosign=cosign,
            )
        )

    summary = {
        "report_digest": digest(report),
        "cadence": report.get("cadence"),
        "risk": report.get("risk"),
        "passed": report.get("passed"),
        "artifact_digest": report.get("artifact_digest", ""),
        "profile_digest": report.get("profile_digest", ""),
        "base_sha": report.get("base_sha"),
        "head_sha": report.get("head_sha"),
        "tree_sha": report.get("tree_sha"),
    }
    return report, summary, errors


def main() -> int:
    parser = argparse.ArgumentParser(prog="trusted-evidence")
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--files", type=Path)
    parser.add_argument("--subject-evidence", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--test-evidence", required=True, type=Path)
    parser.add_argument("--hidden-tests", type=Path)
    parser.add_argument("--admission-inputs", type=Path)
    parser.add_argument("--verification-report", type=Path)
    parser.add_argument("--verification-report-signature-bundle", type=Path)
    parser.add_argument("--verification-report-public-key", type=Path)
    parser.add_argument("--verification-report-public-key-digest")
    parser.add_argument(
        "--require-verification-report-signature", action="store_true"
    )
    parser.add_argument("--admission-profile", type=Path)
    parser.add_argument("--seat-registry", type=Path)
    parser.add_argument("--seat-registry-signature-bundle", type=Path)
    parser.add_argument("--seat-registry-public-key", type=Path)
    parser.add_argument("--seat-registry-public-key-digest")
    parser.add_argument("--attestations", type=Path)
    parser.add_argument("--quorum-policy", type=Path)
    parser.add_argument("--attestation-public-keys-dir", type=Path)
    parser.add_argument("--standing-grants", type=Path)
    parser.add_argument("--standing-grants-bundle", type=Path)
    parser.add_argument("--standing-grants-public-key", type=Path)
    parser.add_argument("--grant-id")
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument("--app-id", type=int)
    parser.add_argument("--installation-id", type=int)
    parser.add_argument("--out-evidence", required=True, type=Path)
    parser.add_argument("--out-report", required=True, type=Path)
    args = parser.parse_args()

    raw = json.loads(args.raw.read_text(encoding="utf-8-sig"))
    errors: list[str] = []
    subject_artifact: dict | None = None
    files: object = []
    requires_subject = subject_evidence_required()

    if args.subject_evidence is not None:
        subject_errors, subject_artifact = load_subject_evidence(
            args.subject_evidence, base=args.base, head=args.head
        )
        errors.extend(subject_errors)
    elif args.files is not None:
        if requires_subject:
            errors.append("subject evidence is required in CI")
        try:
            files = json.loads(args.files.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            errors.append(f"file list invalid: {exc}")
    else:
        errors.append("either --subject-evidence or --files is required")

    if subject_artifact is not None:
        files = subject_artifact["files"]
        actual_tree = subject_artifact["tree_sha"]
        actual_patch = subject_artifact["patch_digest"]
    else:
        actual_tree = ""
        actual_patch = ""
        if args.subject_evidence is None and args.files is not None and not requires_subject:
            actual_tree, actual_patch = _git_subject(args.base, args.head)
            if not actual_tree:
                errors.append("trusted verifier could not resolve the head tree")
            if not actual_patch:
                errors.append("trusted verifier could not compute the patch digest")

    paths = subject_paths(files)
    policy = load_policy(args.policy)
    decision = classify(paths, policy)
    risk = decision["risk"]
    subject = raw.get("subject", {})
    if raw.get("repo") != args.repo:
        errors.append("raw evidence repo mismatch")
    if not isinstance(subject, dict):
        errors.append("raw evidence subject is missing")
    else:
        if subject.get("base_sha") != args.base or subject.get("head_sha") != args.head:
            errors.append("raw evidence base/head mismatch")
        if subject_artifact is not None:
            errors.extend(validate_raw_subject(subject, subject_artifact))
    if risk != "C0" and raw.get("verdict") != "PASS":
        errors.append("raw evidence verdict is not PASS")
    if raw.get("change_id") != args.pr:
        errors.append("raw evidence change_id mismatch")
    oidc = raw.get("ci_oidc", {})
    if oidc.get("verified") is not True:
        errors.append("raw evidence lacks verified OIDC provenance")
    elif oidc.get("repository") != args.repo:
        errors.append("raw evidence OIDC repository mismatch")
    quorum_inputs: dict | None = None
    quorum_errors, quorum_inputs = load_admission_inputs(
        args.admission_inputs,
        repo=args.repo,
        change_id=args.pr,
        base=args.base,
        head=args.head,
        tree=actual_tree or None,
        required=False,
    )
    errors.extend(quorum_errors)
    if risk == "R0" and any(path.startswith("tests/") for path in paths):
        errors.append("test files changed in a behavior-bearing change")
    verification = None
    verification_report: dict | None = None
    verification_report_errors: list[str] = []
    profile_path = args.admission_profile or DEFAULT_ADMISSION_PROFILE
    if risk == "R0":
        # R0 behaviour is unchanged: a report is optional, and when one is
        # supplied only the legacy structural checks apply.
        if args.verification_report:
            try:
                report = json.loads(
                    args.verification_report.read_text(encoding="utf-8-sig")
                )
                if report.get("schema") != "change-harness/verification-report/v0.1":
                    errors.append("verification report schema mismatch")
                if report.get("risk") != decision["risk"]:
                    errors.append("verification report risk mismatch")
                if report.get("passed") is not True:
                    errors.append("verification report is not passing")
                if report.get("authorizes_merge") is not False:
                    errors.append("verification report must not authorize merge")
                verification_report = report
                verification = {
                    "report_digest": digest(report),
                    "cadence": report.get("cadence"),
                    "risk": report.get("risk"),
                    "passed": report.get("passed"),
                    "artifact_digest": report.get("artifact_digest", ""),
                }
            except (OSError, ValueError) as exc:
                errors.append(f"verification report invalid: {exc}")
    elif risk == "C0":
        # C0 is an unconditional root escalation; it never uses the tests-only
        # verification report. It is blocked by the missing root-signed
        # registry and quorum, so no report is required or recorded here.
        verification_report = None
        verification = None
    else:
        verification_report, verification, verification_report_errors = verify_verification_report(
            args.verification_report,
            profile_path=profile_path,
            risk=risk,
            base=args.base,
            head=args.head,
            tree=actual_tree,
            cadence="verify",
            require_artifact_digest=True,
            require_signature=args.require_verification_report_signature,
            signature_bundle=args.verification_report_signature_bundle,
            public_key=args.verification_report_public_key,
            public_key_digest=args.verification_report_public_key_digest,
            cosign=args.cosign,
        )
    try:
        test_evidence = json.loads(args.test_evidence.read_text(encoding="utf-8-sig"))
        if not isinstance(test_evidence, dict):
            raise ValueError("trusted test evidence must be a JSON object")
        tests = test_evidence.get("tests", {})
        if not isinstance(tests, dict):
            tests = {}
        command = test_evidence.get("command", "")
        if not isinstance(command, str):
            command = ""
        errors.extend(validate_test_evidence(test_evidence, base=args.base, head=args.head))
    except (OSError, ValueError) as exc:
        tests, command = {"collected": 0, "passed": 0, "failed": 1, "skipped": 0}, ""
        errors.append(f"trusted test evidence invalid: {exc}")

    hidden: dict | None = None
    hidden_errors, hidden = load_hidden_tests(
        args.hidden_tests,
        head=args.head,
        required=hidden_tests_required(risk=risk),
    )
    errors.extend(hidden_errors)
    if risk == "R1":
        errors.extend(validate_r1_oracle(tests, files=files, hidden=hidden))

    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    admission = None
    if not errors:
        if risk == "C0":
            # C0's authority is the root approval, validated later in cli
            # consume/verify. It carries no R1+ admission, report, or quorum.
            pass
        elif risk == "R0":
            admission = admission_shadow(
                profile_path=profile_path,
                risk=risk,
                repo=args.repo,
                change_id=args.pr,
                base=args.base,
                head=args.head,
                tree=actual_tree,
                paths=paths,
                policy=policy,
                now=now,
            )
            if admission["ok"] is not True:
                detail = "; ".join(admission["reasons"]) or "no reasons recorded"
                errors.append(f"admission shadow did not pass: {detail}")
        else:
            gate_errors: list[str] = []
            registry = None
            attestations: tuple[Attestation, ...] = ()
            quorum_policy_obj: QuorumPolicy | None = None
            verifier = None
            if (
                args.seat_registry is None
                or args.attestations is None
                or args.quorum_policy is None
            ):
                gate_errors.append(
                    f"{risk} change requires a signed seat registry, reviewer "
                    "attestations, and a quorum policy; live R1+ admission "
                    "remains blocked until a root-signed registry is supplied"
                )
            else:
                signature_errors = verify_signed_registry(
                    args.seat_registry,
                    args.seat_registry_signature_bundle,
                    args.seat_registry_public_key,
                    args.seat_registry_public_key_digest,
                    cosign=args.cosign,
                )
                gate_errors.extend(signature_errors)
                if not signature_errors:
                    try:
                        registry = load_seat_registry(args.seat_registry)
                    except SeatRegistryError as exc:
                        gate_errors.append(f"seat registry invalid: {exc}")
                attestation_errors, attestations = load_attestations(
                    args.attestations
                )
                gate_errors.extend(attestation_errors)
                policy_errors, quorum_policy_obj = load_quorum_policy(
                    args.quorum_policy
                )
                gate_errors.extend(policy_errors)
                if args.attestation_public_keys_dir is None:
                    gate_errors.append(
                        "--attestation-public-keys-dir is required for "
                        "attestation signature verification"
                    )
                else:
                    verifier = cosign_attestation_verifier(
                        args.attestation_public_keys_dir,
                        cosign=args.cosign,
                    )
            grant_authority = None
            if gate_errors:
                errors.extend(gate_errors)
            else:
                if args.standing_grants is not None or args.standing_grants_bundle is not None:
                    if (
                        args.standing_grants is None
                        or args.standing_grants_bundle is None
                        or args.standing_grants_public_key is None
                    ):
                        gate_errors.append(
                            "--standing-grants, --standing-grants-bundle, and "
                            "--standing-grants-public-key must be provided together"
                        )
                    else:
                        try:
                            grant_authority = load_grant_authority(
                                args.standing_grants,
                                args.standing_grants_bundle,
                                public_key_path=args.standing_grants_public_key,
                                cosign=args.cosign,
                            )
                        except GrantAuthorityError as exc:
                            gate_errors.append(f"standing grant invalid: {exc}")
                if not gate_errors and risk == "R3" and args.grant_id is None:
                    gate_errors.append("--grant-id is required for R3 admission")
            if gate_errors:
                errors.extend(gate_errors)
            else:
                admission = admission_gate(
                    profile_path=profile_path,
                    risk=risk,
                    repo=args.repo,
                    change_id=args.pr,
                    base=args.base,
                    head=args.head,
                    tree=actual_tree,
                    paths=paths,
                    policy=policy,
                    now=now,
                    attestations=attestations,
                    registry=registry,
                    quorum_policy=quorum_policy_obj,
                    signature_verifier=verifier,
                    registry_verified=True,
                    verification=verification_report,
                    grant_id=args.grant_id,
                    grant_verifier=grant_authority,
                )
                if admission["ok"] is not True:
                    detail = (
                        "; ".join(admission["reasons"]) or "no reasons recorded"
                    )
                    errors.append(f"admission gate did not pass: {detail}")
                if quorum_inputs is not None and (
                    quorum_inputs["authority_set_hash"]
                    != admission.get("authority_set_hash")
                ):
                    errors.append(
                        "admission inputs authority_set_hash does not match the "
                        "gate decision"
                    )

    if risk in QUORUM_RISKS and risk != "C0" and args.admission_inputs is None:
        errors.append("admission quorum inputs are required for this risk class")

    errors.extend(verification_report_errors)

    if errors:
        report = failure_report(
            args.repo,
            args.head,
            args.base,
            errors,
            app_id=args.app_id,
            installation_id=args.installation_id,
        )
        args.out_report.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    evidence = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": str(uuid.uuid4()),
        "nonce": uuid.uuid4().hex,
        "repo": args.repo,
        "change_id": args.pr,
        "contract_digest": digest({"intent": f"CI evidence for {args.pr}", "risk_class": decision["risk"], "paths": paths}),
        "subject": {
            "base_sha": args.base,
            "head_sha": args.head,
            "tree_sha": actual_tree,
            "patch_digest": actual_patch,
        },
        "policy": {
            "bundle_digest": digest(policy),
            "engine_version": "trusted-policy-v0.1",
            "risk_class": decision["risk"],
        },
        "producer": {
            "seat": "verifier",
            "principal": "service:change-harness",
            "vendor": "change-harness",
            "model": "trusted-evidence",
            "framework": "change-harness",
        },
        "verifier": {
            "id": "trusted-evidence",
            "version": "0.1",
            "kind": "ci",
            "independence": "main-controlled",
        },
        "execution": {
            "runner_id": "main-verifier",
            "started_at": now,
            "ended_at": now,
            "commands": [
                {
                    "argv": shlex.split(command, posix=os.name != "nt"),
                    "exit_code": 0 if tests.get("failed", 1) == 0 else 1,
                }
            ],
        },
        "ci_oidc": {
            key: oidc.get(key)
            for key in (
                "issuer",
                "subject",
                "repo_id",
                "run_id",
                "attempt",
                "workflow_ref",
                "ref",
                "sha",
                "repository",
                "event_name",
                "verified",
            )
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": now},
        "test_set_digest": tests.get("expected_digest", ""),
        "tests": evidence_tests_payload(tests),
        "verdict": "PASS",
        "signatures": [],
        "created_at": now,
    }
    if admission is not None:
        evidence["admission"] = admission
    if verification is not None:
        evidence["verification"] = verification
    if hidden is not None:
        evidence["hidden_tests"] = hidden_tests_payload(hidden, head=args.head)
    if quorum_inputs is not None:
        evidence["admission_quorum"] = quorum_inputs
    args.out_evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "risk": decision["risk"], "out": str(args.out_evidence)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
