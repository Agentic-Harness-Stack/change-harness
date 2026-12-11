"""Measure and ratchet branch coverage for the root and service suites.

Usage:
    python tests/coverage_ratchet.py           # check against baseline
    python tests/coverage_ratchet.py --update  # refresh baseline intentionally

Subprocess-only tests are outside this measurement. The root measurement covers
``src/change_harness``; the service measurement covers the service package.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "tests" / "coverage-baseline.json"
ROOT_SOURCE = REPO / "src" / "change_harness"
SERVICE_SOURCE = REPO / "services" / "control-plane" / "src" / "control_plane"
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


def _run_suite(tier: str, source: Path, args: list[str], env: dict[str, str]) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"ch-coverage-{tier}-") as temp:
        data = Path(temp) / f"{tier}.coverage"
        report = Path(temp) / f"{tier}.json"
        run_env = dict(os.environ)
        run_env.update(env)
        run_env["COVERAGE_FILE"] = str(data)
        command = [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--branch",
            f"--source={source}",
            "-m",
            "unittest",
            *args,
        ]
        result = subprocess.run(command, cwd=REPO, env=run_env, check=False)
        if result.returncode != 0:
            raise SystemExit(f"{tier} suite failed under coverage: exit {result.returncode}")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--data-file",
                str(data),
                "-o",
                str(report),
            ],
            cwd=REPO,
            env=run_env,
            check=True,
        )
        payload = json.loads(report.read_text(encoding="utf-8"))
        files: dict[str, float] = {}
        for raw, entry in payload.get("files", {}).items():
            path = Path(raw).resolve()
            try:
                relative = path.relative_to(source.resolve()).as_posix()
            except ValueError:
                continue
            files[relative] = float(entry["summary"]["percent_covered"])
        return {
            "source": source.relative_to(REPO).as_posix(),
            "total": float(payload["totals"]["percent_covered"]),
            "files": files,
        }


def measure() -> dict:
    return {
        "schema": "change-harness/coverage-ratchet/v1",
        "root": _run_suite(
            "root",
            ROOT_SOURCE,
            ["discover", "-s", "tests"],
            ROOT_ENV,
        ),
        "service": _run_suite(
            "service",
            SERVICE_SOURCE,
            [
                "discover",
                "-s",
                "services/control-plane/tests",
                "-t",
                "services/control-plane/tests",
            ],
            SERVICE_ENV,
        ),
    }


def _check(current: dict, baseline: dict) -> list[str]:
    errors: list[str] = []
    for tier in ("root", "service"):
        current_tier = current[tier]
        baseline_tier = baseline[tier]
        if current_tier["total"] + 0.5 < baseline_tier["total"]:
            errors.append(
                f"{tier} total dropped {baseline_tier['total']:.2f} -> "
                f"{current_tier['total']:.2f}"
            )
        for path, expected in baseline_tier["files"].items():
            actual = current_tier["files"].get(path)
            if actual is None:
                errors.append(f"{tier}/{path}: missing from current coverage")
            elif actual + 0.5 < expected:
                errors.append(
                    f"{tier}/{path}: dropped {expected:.2f} -> {actual:.2f}"
                )
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="refresh the baseline")
    args = parser.parse_args(argv)
    current = measure()
    if args.update:
        BASELINE.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"updated {BASELINE}")
        return 0
    if not BASELINE.is_file():
        print(f"missing baseline: {BASELINE}", file=sys.stderr)
        return 2
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    errors = _check(current, baseline)
    if errors:
        print("coverage ratchet failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print(
        f"coverage ratchet ok: root {current['root']['total']:.2f}% "
        f"service {current['service']['total']:.2f}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
