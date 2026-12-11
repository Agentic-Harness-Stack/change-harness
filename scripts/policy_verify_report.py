from __future__ import annotations

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness import __version__
from change_harness.verification.verify import digest


def main() -> int:
    parser = argparse.ArgumentParser(prog="policy-verify-report")
    parser.add_argument("--policy-report", required=True, type=Path)
    parser.add_argument("--app-id", type=int, required=True)
    parser.add_argument("--installation-id", type=int, required=True)
    args = parser.parse_args()
    policy = json.loads(args.policy_report.read_text(encoding="utf-8-sig"))
    report = {
        "schema": "change-harness/verify-report/v0.1",
        "report_id": str(uuid.uuid4()),
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "tool": {"name": "change-harness", "version": __version__},
        "inputs": {
            "repo": policy["repo"],
            "change_id": policy.get("pr"),
            "permit_id": None,
            "permit_digest": None,
            "bundle_digest": None,
            "base_sha": policy.get("base"),
            "head_sha": policy.get("head"),
            "head_tree_sha": None,
            "result_tree_sha": None,
            "contract_digest": None,
            "policy_digest": policy.get("policy_digest"),
            "gate_digest": None,
            "evidence_bundle_digest": None,
            "authority_set_hash": None,
            "epoch": None,
            "revocation_digest": None,
            "nonce": None,
            "app_id": args.app_id,
            "installation_id": args.installation_id,
        },
        "verification": {
            "scope": "policy-only",
            "structural_ok": True,
            "signatures_verified": False,
            "errors": [],
        },
        "consumption": {"checked": False, "state": "NOT_CHECKED", "consumed": False},
        "verdict": "INCOMPLETE",
        "conclusion": "action_required",
        "exit_code": 3,
        "authorizes_merge": False,
        "check_run": None,
        "limitations": "policy-only; no evidence, permit, signature, or merge authority",
    }
    material = {
        "repo": report["inputs"]["repo"],
        "base": report["inputs"]["base_sha"],
        "head": report["inputs"]["head_sha"],
        "policy": report["inputs"]["policy_digest"],
    }
    report["external_id"] = "chp:" + digest(material)[7:39]
    digest_input = dict(report)
    digest_input.pop("report_digest", None)
    report["report_digest"] = digest(digest_input)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
