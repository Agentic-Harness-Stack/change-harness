from __future__ import annotations

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness.policy import classify, load_policy
from change_harness.verification.verify import digest


def main() -> int:
    parser = argparse.ArgumentParser(prog="policy-report")
    parser.add_argument("--files", required=True, type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()

    files = json.loads(args.files.read_text(encoding="utf-8-sig"))
    paths = [item.get("filename", "") for item in files if item.get("filename")]
    decision = classify(paths, load_policy(args.policy))
    report = {
        "schema": "change-harness/policy-shadow-report/v0.1",
        "report_id": str(uuid.uuid4()),
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "repo": args.repo,
        "pr": args.pr,
        "base": args.base,
        "head": args.head,
        "risk": decision["risk"],
        "c0": decision["c0"],
        "decision": decision["decision"],
        "policy_digest": decision["policy_digest"],
        "paths": paths,
        "verdict": "INCOMPLETE",
        "conclusion": "action_required",
        "authorizes_merge": False,
        "limitations": "policy-only; no evidence, permit, signature, or merge authority",
    }
    digest_input = dict(report)
    digest_input.pop("report_digest", None)
    report["report_digest"] = digest(digest_input)
    report["external_id"] = "chs:" + digest(
        {
            "repo": args.repo,
            "base": args.base,
            "head": args.head,
            "policy": decision["policy_digest"],
        }
    )[7:39]
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

