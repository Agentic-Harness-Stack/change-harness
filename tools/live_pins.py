#!/usr/bin/env python3
"""Read-only preflight for the live pins in ``root/gates.lock``.

``gate_scripts_digest`` and ``gate_workflows_digest`` are computed over the
*file sets* ``GATE_SCRIPT_FILES`` / ``GATE_WORKFLOW_FILES``. They are therefore
live bindings, not a snapshot of one tree: a pin that is correct on a PR branch
goes stale as soon as another change to a pinned file lands first, even when
``root/gates.lock`` merges without a textual conflict. Two independently
correct PRs that both edit pinned files therefore have a merge-order dependency.

This tool never writes and never authorizes a merge. It answers one question
for any tree (a checkout, or a worktree holding a simulated merge):

    do the two declared pins equal the digests of the files in THIS tree?

On drift it exits 1 and prints the exact digests to write back, so an agent can
recompute ``root/gates.lock`` on the final merged tree before pushing. The
digest algorithm is imported from the gate itself, so this helper can never
disagree with ``scripts/check_trust_policy.py``.

Usage::

    python3 tools/live_pins.py --root . --json
    python3 tools/live_pins.py --root /tmp/merged-worktree
    python3 tools/live_pins.py --list-inputs --json

Multi-agent SOP before merging several PRs that touch pinned files:

1. ``git fetch --all --prune``.
2. Create a detached worktree and merge ``main`` plus every PR you intend to
   land, in the order you intend to land them.
3. Run ``python3 tools/live_pins.py --root <worktree> --json``.
4. If ``ok:false``, set both digests in ``<worktree>/root/gates.lock`` to
   ``report["expected"]``, then run ``scripts/check_trust_policy.py`` there.
   The **second** PR to land is the one whose pins must be recomputed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# The digest implementation is owned by the gate. Import the real module so the
# preflight cannot drift from check_trust_policy.py. `scripts/` is not yet an
# importable package (#317), hence this single bounded bootstrap. This is a
# developer tool, not gate code, and nothing here authorizes a merge.
sys.path.insert(0, str(REPO / "scripts"))
import check_trust_policy as gate  # noqa: E402

GATES = Path("root/gates.lock")

# Directory digests: computed over a file set, so adding, removing or editing any
# member moves the pin. These are the groups --list-inputs reports.
PINS: dict[str, tuple[str, ...]] = {
    "gate_scripts_digest": gate.GATE_SCRIPT_FILES,
    "gate_workflows_digest": gate.GATE_WORKFLOW_FILES,
}

# Single-file digests. `verifier_digest` pins the canonical verifier, which an
# ordinary change may well edit - and while this list did not name it, the preflight
# reported OK on a tree the gate rejected. A preflight blind to a pin it could have
# computed is worse than one that is merely silent about it.
FILE_PINS: dict[str, str] = {
    "verifier_digest": "src/change_harness/verification/verify.py",
}

# Pins derived from key material. A change to this repository cannot legitimately move
# these, so they are reported rather than recomputed.
EXTERNAL_PINS: tuple[str, ...] = (
    "public_key_digest",
    "evidence_public_key_digest",
    "permit_public_key_digest",
)

_PIN_LINE = re.compile(r"^\s*([A-Za-z0-9_]+):\s*(\S+)\s*$", re.MULTILINE)


def computed_keys() -> tuple[str, ...]:
    """Every pin this tool can derive from the tree it is inspecting."""
    return tuple(PINS) + tuple(FILE_PINS)


def declared_pins(root: Path) -> dict[str, str | None]:
    """Read the two pins from ``root/gates.lock`` without parsing the whole YAML."""
    path = root / GATES
    if not path.is_file():
        return {key: None for key in computed_keys()}
    found = dict(_PIN_LINE.findall(path.read_text(encoding="utf-8")))
    return {key: found.get(key) for key in computed_keys()}


def expected_pins(root: Path) -> tuple[dict[str, str | None], list[str]]:
    """Compute the digests the gate would compute for this exact tree.

    A missing input yields ``None`` for that digest rather than a partial hash:
    a partial digest would be a silent, non-fail-closed answer.
    """
    expected: dict[str, str | None] = {}
    missing: list[str] = []
    for key, files in PINS.items():
        absent = gate.missing_files(root, files)
        missing.extend(absent)
        expected[key] = gate.directory_digest(root, files) if not absent else None
    for key, relative in FILE_PINS.items():
        target = root / relative
        if target.is_file():
            expected[key] = gate.file_digest(target)
        else:
            expected[key] = None
            missing.append(relative)
    return expected, sorted(set(missing))


def inspect(root: Path) -> dict[str, object]:
    """Return the machine-readable preflight report for one tree."""
    declared = declared_pins(root)
    expected, missing = expected_pins(root)
    drift: dict[str, dict[str, str | None]] = {}
    for key in computed_keys():
        if expected[key] is None or declared[key] != expected[key]:
            drift[key] = {"declared": declared[key], "expected": expected[key]}
    return {
        "root": str(root),
        "ok": not drift and not missing,
        "declared": declared,
        "expected": expected,
        "drift": drift,
        "missing": missing,
        "external_pins": list(EXTERNAL_PINS),
        "input_counts": {
            "gate_scripts_files": len(PINS["gate_scripts_digest"]),
            "gate_workflows_files": len(PINS["gate_workflows_digest"]),
        },
    }


def list_inputs() -> dict[str, object]:
    """Expose the pinned file sets, so an agent knows what needs a pin update."""
    groups: dict[str, object] = {}
    total = 0
    for key, files in PINS.items():
        # directory_digest() hashes sorted(files); expose the same order so the
        # listing is deterministic and readable rather than declaration-ordered.
        groups[key] = {"count": len(files), "files": sorted(files)}
        total += len(files)
    return {
        "groups": groups,
        "total": total,
        "note": (
            "Editing any path in these lists requires recomputing the "
            "corresponding pin on the final merged tree, not on a PR branch."
        ),
    }


def _human(report: dict[str, object]) -> str:
    lines = ["live pins: %s" % ("OK" if report["ok"] else "DRIFT"),
             "root: %s" % report["root"]]
    declared = report["declared"]
    expected = report["expected"]
    drift = report["drift"]
    assert isinstance(declared, dict) and isinstance(expected, dict)
    assert isinstance(drift, dict)
    for key in computed_keys():
        if key in drift:
            lines.append("%s:" % key)
            lines.append("  declared = %s" % declared[key])
            lines.append("  expected = %s   <- write this into root/gates.lock" % expected[key])
        else:
            lines.append("%s = %s" % (key, expected[key]))
    missing = report["missing"]
    assert isinstance(missing, list)
    if missing:
        lines.append("missing pinned inputs: %s" % ", ".join(missing))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only preflight for the live pins in root/gates.lock.",
    )
    parser.add_argument(
        "--root", type=Path, default=REPO,
        help="tree to inspect (defaults to this repository); may be a merge-simulation worktree",
    )
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    parser.add_argument(
        "--list-inputs", action="store_true",
        help="list the digest-pinned file sets instead of inspecting a tree",
    )
    args = parser.parse_args(argv)

    if args.list_inputs:
        payload = list_inputs()
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            groups = payload["groups"]
            assert isinstance(groups, dict)
            for key, group in groups.items():
                print("%s: %d files" % (key, group["count"]))
                for relative in group["files"]:
                    print("  %s" % relative)
        return 0

    root = args.root.resolve()
    if not root.is_dir() or not (root / GATES).is_file():
        parser.error("not a usable tree: %s (missing %s)" % (root, GATES))

    report = inspect(root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_human(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
