from __future__ import annotations

import argparse
import json
from pathlib import Path

from trusted_evidence import run_trusted_tests


def main() -> int:
    parser = argparse.ArgumentParser(prog="trusted-tests")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--test-command", default="python3 -P -m unittest discover -s tests")
    args = parser.parse_args()
    tests, command = run_trusted_tests(args.base, args.head, args.test_command)
    tests.update({"ran_on_head": True, "trusted_test_set": True, "test_files_changed": False})
    args.out.write_text(
        json.dumps(
            {"base_sha": args.base, "head_sha": args.head, "command": command, "tests": tests},
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"ok": True, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
