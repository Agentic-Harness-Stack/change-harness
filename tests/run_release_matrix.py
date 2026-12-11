"""Run and parse the four release suites with expected-skip checks."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT_ENV = {"PYTHONPATH": os.pathsep.join((str(REPO / "src"), str(REPO / "scripts")))}
SERVICE_ENV = {
    "PYTHONPATH": os.pathsep.join(
        (
            str(REPO / "services" / "control-plane" / "src"),
            str(REPO / "services" / "signer" / "src"),
            str(REPO / "services" / "publisher" / "src"),
            str(REPO / "services" / "merger" / "src"),
        )
    )
}
ROOT_SKIPS = 4
SERVICE_SKIPS = 1


def _parse_unittest(output: str) -> tuple[int, int]:
    ran = re.search(r"^Ran (\d+) tests?", output, re.M)
    if not ran:
        raise ValueError("unittest output has no 'Ran N tests' line")
    skipped_match = re.search(r"^OK(?: \(skipped=(\d+)\))?", output, re.M)
    if not skipped_match:
        raise ValueError("unittest output is not OK")
    skipped = int(skipped_match.group(1) or 0)
    return int(ran.group(1)), skipped


def _parse_node(output: str) -> tuple[int, int]:
    passed = re.search(r"(?:ℹ|i) pass (\d+)", output)
    failed = re.search(r"(?:ℹ|i) fail (\d+)", output)
    if not passed or not failed:
        raise ValueError("node test output has no pass/fail summary")
    return int(passed.group(1)), int(failed.group(1))


def _run(command: list[str], env: dict[str, str]) -> str:
    resolved = dict(os.environ)
    resolved.update(env)
    result = subprocess.run(
        command,
        cwd=REPO,
        env=resolved,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        tail = (result.stdout + result.stderr)[-4000:]
        raise SystemExit(f"command failed ({result.returncode}): {command}\n{tail}")
    return result.stdout + result.stderr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-only", action="store_true", help="run only the root suite")
    parser.add_argument("--evidence", type=Path, default=None, help="write JSON evidence here")
    args = parser.parse_args(argv)

    evidence: dict[str, object] = {
        "schema": "change-harness/release-test-matrix/v1",
        "sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
        ).strip(),
    }

    root = _run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], ROOT_ENV)
    ran, skipped = _parse_unittest(root)
    if skipped != ROOT_SKIPS:
        raise SystemExit(f"root suite skipped {skipped}, expected {ROOT_SKIPS}")
    evidence["root"] = {"tests": ran, "skipped": skipped}

    if not args.root_only:
        service = _run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "services/control-plane/tests",
                "-t",
                "services/control-plane/tests",
            ],
            SERVICE_ENV,
        )
        ran, skipped = _parse_unittest(service)
        if skipped != SERVICE_SKIPS:
            raise SystemExit(
                f"service suite skipped {skipped}, expected {SERVICE_SKIPS}"
            )
        evidence["service"] = {"tests": ran, "skipped": skipped}

        node = _run(["npm", "--prefix", "gate/github", "test"], {})
        passed, failed = _parse_node(node)
        if failed:
            raise SystemExit(f"node gate failed {failed} tests")
        evidence["node"] = {"passed": passed, "failed": failed}

        hidden = _run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "gate/admission-tests",
            ],
            ROOT_ENV,
        )
        ran, skipped = _parse_unittest(hidden)
        evidence["hidden"] = {"tests": ran, "skipped": skipped}

    if args.evidence:
        args.evidence.write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
