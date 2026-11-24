"""One read-only preflight for a repository about to adopt Change Harness.

The pieces already exist: the scaffold, the trust policy checker, and the doctor
local checks. What a consumer lacks is one command that says whether the tree is
ready and, when it is not, what is missing.

This never writes, never signs, and never reads a private key.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_SRC = _HERE.parent / "src"
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

import doctor  # noqa: E402

LIVE_FILES = (
    "root/trustees.yaml",
    "root/authority.yaml",
    "root/apps.yaml",
    "root/gates.lock",
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/trusted-evidence.pub",
    "root/trusted-permit.pub",
    "root/trustees.public.pem",
)


def check_root_files(root: Path) -> list[str]:
    missing = [name for name in LIVE_FILES if not (root / name).is_file()]
    if missing:
        return ["missing live root files: " + ", ".join(missing)]
    return []


def check_not_self_hosted(root: Path) -> list[str]:
    if (root / "root" / "self-hosted.json").is_file():
        return ["root/self-hosted.json is present; this is a deployment instance, not a new adopter"]
    return []


def check_placeholders(root: Path) -> list[str]:
    offenders = []
    for name in ("root/trustees.yaml", "root/apps.yaml", "root/authority.yaml", "root/gates.lock"):
        path = root / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "REPLACE_WITH_" in text:
            offenders.append(name)
    if offenders:
        return ["unreplaced placeholders in: " + ", ".join(offenders)]
    return []


def check_gate_pins(root: Path) -> list[str]:
    result = subprocess.run(
        [
            sys.executable,
            str(_HERE / "check_trust_policy.py"),
            "--root-dir",
            str(root),
            "--policy",
            str(root / "root/trust-policy.json"),
            "--gates",
            str(root / "root/gates.lock"),
            "--trustees",
            str(root / "root/trustees.yaml"),
            "--evidence-pub",
            str(root / "root/trusted-evidence.pub"),
            "--permit-pub",
            str(root / "root/trusted-permit.pub"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ["trust policy or gate pins do not match this tree"]
    return []


def check_doctor(root: Path) -> list[str]:
    problems = []
    for name, check in (
        ("root-instance", doctor.check_root_instance),
        ("template-identity", doctor.check_template_identity),
        ("live-root-identity", doctor.check_live_root_identity),
    ):
        status, reason = check(root)
        if status == "FAIL":
            problems.append(f"{name}: {reason}")
    return problems


def preflight(root: Path) -> dict:
    checks = {
        "root-files": check_root_files(root),
        "not-self-hosted": check_not_self_hosted(root),
        "placeholders": check_placeholders(root),
        "gate-pins": check_gate_pins(root),
        "doctor": check_doctor(root),
    }
    failures = [problem for problems in checks.values() for problem in problems]
    return {
        "schema": "change-harness/pilot-preflight/v0.1",
        "repo": str(root),
        "ok": not failures,
        "checks": {name: problems for name, problems in checks.items() if problems},
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pilot-preflight")
    parser.add_argument("--repo", required=True, type=Path, help="checkout to adopt")
    args = parser.parse_args(argv)
    root = args.repo.resolve()
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"not a directory: {root}"}, indent=2), file=sys.stderr)
        return 2
    report = preflight(root)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
