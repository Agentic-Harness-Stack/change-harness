"""Policy classification for shadow evaluation."""

from __future__ import annotations

import fnmatch
import json
import subprocess
from pathlib import Path
from typing import Any

from .verify import digest

RISK_ORDER = ("r3", "r2", "r1", "r0")
RISK_LABELS = {"r3": "R3", "r2": "R2", "r1": "R1", "r0": "R0"}


class PolicyError(RuntimeError):
    pass


def load_policy(path: Path | str) -> dict[str, Any]:
    policy = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if policy.get("schema") != "change-harness/policy/v0.1":
        raise PolicyError("unexpected policy schema")
    for key in ("c0", "r3", "r2", "r1", "r0", "default_risk"):
        if key not in policy:
            raise PolicyError(f"policy missing {key}")
    return policy


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def _match(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return _under(path, pattern[:-3])
    if pattern.startswith("**/"):
        rest = pattern[3:]
        if "/" not in rest:
            return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], rest)
        return fnmatch.fnmatchcase(path, rest) or path.endswith("/" + rest)
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    return fnmatch.fnmatchcase(path, pattern)


def _matches(path: str, patterns: list[str]) -> bool:
    return any(_match(path, pattern) for pattern in patterns)


def normalize_paths(paths: list[str]) -> list[str]:
    normalized = []
    for path in paths:
        value = path.replace("\\", "/")
        while value.startswith("./"):
            value = value[2:]
        normalized.append(value)
    return normalized


def classify(paths: list[str], policy: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_paths(paths)
    c0_paths = [path for path in normalized if _matches(path, policy["c0"])]
    risk = policy["default_risk"]
    matched: list[str] = []
    if c0_paths:
        risk = "C0"
        matched = c0_paths
    else:
        for key in RISK_ORDER:
            matched = [path for path in normalized if _matches(path, policy[key])]
            if matched:
                risk = RISK_LABELS[key]
                break
    return {
        "schema": "change-harness/shadow-decision/v0.1",
        "profile": policy.get("profile"),
        "autonomy": policy.get("autonomy"),
        "risk": risk,
        "c0": risk == "C0",
        "decision": "ESCALATE" if risk == "C0" else "ALLOW_POLICY_ONLY",
        "evidence_required": True,
        "paths": normalized,
        "matched_paths": matched,
        "policy_digest": digest(policy),
    }


def evaluate_git(repo: Path, base: str, head: str, policy: dict[str, Any]) -> dict[str, Any]:
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "-z", "--no-renames", base, head],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise PolicyError(result.stderr.strip() or "git diff failed")
    paths = [line for line in result.stdout.split("\0") if line]
    report = classify(paths, policy)
    report.update({"repo": str(repo), "base": base, "head": head})
    return report

