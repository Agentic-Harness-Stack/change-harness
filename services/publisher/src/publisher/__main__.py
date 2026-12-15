"""Standalone entrypoint for the Change Harness publisher."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from change_harness.verification.publisher import STATUS_SUCCESS, verify_publisher_input

from . import (
    PublicationRequest,
    PublicationTarget,
    PublisherError,
)


def _target(document: object) -> PublicationTarget:
    if not isinstance(document, dict):
        raise PublisherError("request target must be an object")
    return PublicationTarget(**document)


def _verify_file(path: Path) -> int:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        print(
            json.dumps(
                {"ok": False, "error": "request file is not valid JSON"},
                sort_keys=True,
            )
        )
        return 2
    if not isinstance(document, dict):
        print(
            json.dumps(
                {"ok": False, "error": "request file must be a JSON object"},
                sort_keys=True,
            )
        )
        return 2
    try:
        target = _target(document.get("target"))
        request = PublicationRequest(
            target=target,
            bundle=document.get("bundle"),
            permit=document.get("permit"),
            evidence=document.get("evidence"),
            delivery_id=document.get("delivery_id"),
            now=document.get("now"),
            expected_app_id=document.get("expected_app_id"),
            expected_installation_id=document.get("expected_installation_id"),
            public_key=document.get("public_key"),
            trust_policy=document.get("trust_policy"),
            trust_policy_source=document.get("trust_policy_source"),
            trust_policy_root_public_key=document.get(
                "trust_policy_root_public_key"
            ),
            tenant=document.get("tenant"),
        )
    except (PublisherError, TypeError, ValueError) as error:
        print(
            json.dumps(
                {"ok": False, "error": str(error)},
                sort_keys=True,
            )
        )
        return 2
    result = verify_publisher_input(
        request.bundle,
        request.permit,
        request.evidence,
        repo=target.repo,
        base_sha=target.base_sha,
        head_sha=target.head_sha,
        tree_sha=target.tree_sha,
        policy_digest=target.policy_digest,
        check_name=target.check_name,
        expected_app_id=request.expected_app_id,
        expected_installation_id=request.expected_installation_id,
        now=request.now,
        delivery_id=request.delivery_id,
        public_key=request.public_key,
        trust_policy=request.trust_policy,
        trust_policy_source=request.trust_policy_source,
        trust_policy_root_public_key=request.trust_policy_root_public_key,
        tenant=request.tenant,
    )
    print(json.dumps(result.to_dict(), sort_keys=True))
    return (
        0
        if result.status == STATUS_SUCCESS and result.cryptographic_trust
        else 1
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-publisher",
        description="Verified status publisher for Change Harness",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the publisher package without publishing",
    )
    parser.add_argument(
        "--verify-request",
        type=Path,
        default=None,
        metavar="PATH",
        help="verify a request document without a host write",
    )
    args = parser.parse_args(argv)
    if args.check:
        print(
            json.dumps(
                {
                    "ok": True,
                    "role": "publisher",
                    "authorizes_merge": False,
                    "host_writes": "not_performed",
                },
                sort_keys=True,
            )
        )
        return 0
    if args.verify_request is not None:
        return _verify_file(args.verify_request)
    parser.error("one of --check or --verify-request is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
