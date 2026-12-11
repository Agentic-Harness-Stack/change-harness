"""Bounded local demo for the single-repository v0.2 onboarding path.

The demo writes only a secret-free policy overlay and reviewer plan. It never
creates a root key, reviewer key, App ID, registry signature, or release
artifact.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from .policy.calibration import calibrate
from .review import reviewer_onboarding

DEMO_SCHEMA = "change-harness/demo/v0.1"


def _reviewer_plan() -> dict[str, Any]:
    seats = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
    return {
        "schema": "change-harness/reviewer-plan/v0.1",
        "target_risk": "R2",
        "seats": [
            {
                "seat": seat,
                "owner": f"owner-{index}",
                "agent": f"demo-{index}",
                "principal": f"agent:demo-{index}",
                "vendor": f"vendor-{index}",
                "model_family": f"model-{index}",
                "framework": f"framework-{index}",
                "context": f"context-{index}",
                "execution": "command",
                "signing": "runtime",
            }
            for index, seat in enumerate(seats, start=1)
        ],
    }


def run_demo(root: Path | str | None = None) -> dict[str, Any]:
    """Create a policy + reviewer demo under ``root`` and return its paths."""

    if root is None:
        base = Path(tempfile.mkdtemp(prefix="change-harness-demo-"))
    else:
        base = Path(root).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
    policy_plan = {
        "profile": "demo",
        "risk_overrides": {
            "README.md": "R0",
            "docs/**": "R0",
            "src/demo/**": "R2",
            "tests/**": "R1",
        },
        "demotions": ["risk_overrides[README.md]", "risk_overrides[docs/**]"],
        "risk_ceiling": "R2",
        "default_risk": "C0",
        "c0": ["policies/**"],
    }
    policy = calibrate(
        policy_plan,
        write=True,
        out=base / "policies" / "consumer.policy.json",
    )
    reviewers = reviewer_onboarding.reviewer_setup(
        base,
        plan=_reviewer_plan(),
        write_plan=True,
    )
    readme = base / "README.md"
    readme.write_text(
        "# Change Harness demo\n\n"
        "This directory was created by `ch demo`.\n\n"
        "It contains a reviewable R2 policy overlay and a three-seat reviewer\n"
        "plan. It contains no keys, tokens, registry signature, or host\n"
        "configuration. Continue with the printed next steps.\n",
        encoding="utf-8",
    )
    return {
        "schema": DEMO_SCHEMA,
        "ok": True,
        "root": str(base),
        "policy": policy,
        "reviewers": reviewers,
        "next": [
            "review policies/consumer.policy.json",
            "ask each reviewer owner to generate a key and return only the .pub",
            "root-sign the registry and policy before enabling enforcement",
        ],
    }


__all__ = ["DEMO_SCHEMA", "run_demo"]
