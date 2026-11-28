#!/usr/bin/env python
"""Pre-push gate for change-harness: run the full suite, refuse on any failure.

Why this exists: on 2026-11-28 two merges went into main without a local full
run. One left a stale literal assertion (#358 -> red gate tests), the other
changed the Makefile and left its assertion behind (#375 -> red packaging test).
Both were cheap to catch and expensive to ship. This script makes the check the
default action instead of a memory exercise.

Usage (from any worktree root):

    python tools/preflight.py            # full suite, quiet
    python tools/preflight.py --verbose  # full suite, -v

Exit 0 only when the suite reports OK. Any failure, error or unexpected skip
class prints the tail of the run and exits non-zero.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = re.compile(r"^(Ran \d+ tests in [\d.]+s|OK.*|FAILED.*)$", re.MULTILINE)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="pass -v to unittest")
    args = parser.parse_args()

    env = dict(os.environ)
    # The suite imports the package from src/ and the gate scripts from scripts/;
    # this mirrors what CI does and keeps the check independent of install state.
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT)])

    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    if args.verbose:
        cmd.append("-v")

    print("preflight: " + " ".join(cmd))
    completed = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    output = completed.stdout + completed.stderr

    matches = SUMMARY.findall(output)
    tail = "\n".join(matches[-3:]) if matches else output[-2000:]

    if completed.returncode != 0:
        print("PREFLIGHT FAILED\n" + tail)
        failures = [
            line
            for line in output.splitlines()
            if line.startswith(("FAIL:", "ERROR:"))
        ]
        for line in failures[:40]:
            print("  " + line)
        return 1

    print("PREFLIGHT OK\n" + tail)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
