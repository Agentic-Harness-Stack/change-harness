"""Standalone entrypoint for the Change Harness merger."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from . import (
    MergeTarget,
    MergerError,
    PermitState,
    _timestamp,
    merge_precondition_errors,
)


def _verify_state(
    path: Path,
    *,
    expected_app_id: int | None = None,
    expected_installation_id: int | None = None,
    expected_adjudicator_principal: str | None = None,
) -> int:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        print(
            json.dumps(
                {"ok": False, "error": "state file is not valid JSON"},
                sort_keys=True,
            )
        )
        return 2
    if not isinstance(document, dict):
        print(
            json.dumps(
                {"ok": False, "error": "state file must be a JSON object"},
                sort_keys=True,
            )
        )
        return 2
    try:
        target_document = document.get("target")
        state_document = document.get("state")
        if not isinstance(target_document, dict) or not isinstance(
            state_document, dict
        ):
            raise MergerError("target and state must be objects")
        target = MergeTarget(**target_document)
        state = PermitState(**state_document)
        now = _timestamp(
            document.get("now", datetime.now(tz=UTC).isoformat()), "now"
        )
    except (MergerError, TypeError, ValueError) as error:
        print(
            json.dumps(
                {"ok": False, "error": str(error)},
                sort_keys=True,
            )
        )
        return 2
    reasons = ["consumed permit verified"]
    provenance_failures = merge_precondition_errors(
        target,
        state,
        expected_app_id=expected_app_id,
        expected_installation_id=expected_installation_id,
        expected_adjudicator_principal=expected_adjudicator_principal,
    )
    if provenance_failures:
        reasons = [reason for _error, reason in provenance_failures]
    elif not state.consumed:
        reasons = ["permit is not consumed"]
    elif state.verdict != "PASS":
        reasons = [f"permit verdict is {state.verdict}"]
    elif state.expires_at <= now:
        reasons = ["permit is expired"]
    elif (
        state.repo != target.repo
        or state.change_id != target.change_id
        or state.base_sha != target.base_sha
        or state.head_sha != target.head_sha
        or state.result_tree_sha != target.tree_sha
        or state.policy_digest != target.policy_digest
    ):
        reasons = ["consumed permit does not match the host target"]
    ok = reasons == ["consumed permit verified"]
    print(
        json.dumps(
            {
                "ok": ok,
                "reasons": reasons,
                "merge": "not_performed",
                "creates_check_run": False,
            },
            sort_keys=True,
        )
    )
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-merger",
        description="Consumed-permit merger for Change Harness",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the merger package without merging",
    )
    parser.add_argument(
        "--verify-state",
        type=Path,
        default=None,
        metavar="PATH",
        help="validate a permit-state document without a host write",
    )
    parser.add_argument(
        "--expected-app-id",
        type=int,
        default=None,
        help="configured adjudicator GitHub App id the permit state must name",
    )
    parser.add_argument(
        "--expected-installation-id",
        type=int,
        default=None,
        help="configured adjudicator GitHub App installation id the state must name",
    )
    parser.add_argument(
        "--expected-adjudicator-principal",
        default=None,
        help="configured adjudicator principal the state must name for Gerrit",
    )
    args = parser.parse_args(argv)
    if args.check:
        print(
            json.dumps(
                {
                    "ok": True,
                    "role": "merger",
                    "creates_check_run": False,
                    "host_writes": "not_performed",
                },
                sort_keys=True,
            )
        )
        return 0
    if args.verify_state is not None:
        return _verify_state(
            args.verify_state,
            expected_app_id=args.expected_app_id,
            expected_installation_id=args.expected_installation_id,
            expected_adjudicator_principal=args.expected_adjudicator_principal,
        )
    parser.error("one of --check or --verify-state is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
