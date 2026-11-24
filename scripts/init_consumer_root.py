"""Scaffold a consumer's ``root/`` from the shipped templates.

This tool copies placeholder templates only. It never generates, reads, or
writes private key material, never creates a trust policy, and never produces a
signed artifact. Those are root operations performed by the consumer's offline
principal, as described in ``docs/operations/consumer-root.md``.

It also refuses to scaffold over the Change Harness repository's own root: a tree
that carries ``root/self-hosted.json`` is a deployment instance, not a consumer.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "root"

TEMPLATES = {
    "trustees.example.yaml": "root/trustees.yaml",
    "apps.example.yaml": "root/apps.yaml",
    "authority.example.yaml": "root/authority.yaml",
    "gates.example.yaml": "root/gates.lock",
    "seat-registry.example.json": "root/seat-registry.example.json",
    "standing-grants.example.json": "root/standing-grants.example.json",
}

TEMPLATE_INFIX = ".example."

NEXT_STEPS = (
    "Review root/trustees.yaml, root/apps.yaml, and root/authority.yaml; replace every placeholder.",
    "Run scripts/root_ceremony.ps1 on an offline machine to create your root key and public key.",
    "Create your own adjudicator and merger Apps, then record their ids in root/apps.yaml.",
    "Generate evidence and permit key pairs with cosign, commit only the .pub files.",
    "Compute the real pins with scripts/check_trust_policy.py --root-dir . and write them into root/gates.lock.",
    "Sign root/trust-policy.json with your root key and verify the bundle with cosign.",
    "Configure required checks, linear history, and the admission environment before enabling merge.",
)


class ScaffoldError(Exception):
    pass


def resolve_out(path: Path) -> Path:
    out = path.resolve()
    if not out.is_dir():
        raise ScaffoldError(f"--out must be an existing directory: {out}")
    return out


def check_not_self_hosted(out: Path) -> None:
    marker = out / "root" / "self-hosted.json"
    if marker.exists():
        raise ScaffoldError(
            f"{marker} exists: this is a deployment instance, not a consumer tree"
        )


def plan_files(out: Path) -> list[tuple[Path, Path]]:
    missing = [name for name in TEMPLATES if not (TEMPLATE_DIR / name).is_file()]
    if missing:
        raise ScaffoldError(f"missing templates in {TEMPLATE_DIR}: {', '.join(sorted(missing))}")
    plan = []
    for name, relative in TEMPLATES.items():
        if TEMPLATE_INFIX not in name:
            raise ScaffoldError(f"refusing to copy a non-template file: {name}")
        plan.append((TEMPLATE_DIR / name, out / relative))
    return plan


def conflicts(plan: list[tuple[Path, Path]]) -> list[str]:
    return [str(target) for _, target in plan if target.exists()]


def scaffold(out: Path, force: bool) -> dict:
    plan = plan_files(out)
    existing = conflicts(plan)
    if existing and not force:
        raise ScaffoldError("refusing to overwrite existing files: " + ", ".join(existing))
    created = []
    for source, target in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        created.append(target.relative_to(out).as_posix())
    return {"created": sorted(created), "next_steps": list(NEXT_STEPS)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="init-consumer-root")
    parser.add_argument("--out", required=True, type=Path, help="consumer repository root")
    parser.add_argument("--force", action="store_true", help="overwrite existing root files")
    args = parser.parse_args(argv)
    try:
        out = resolve_out(args.out)
        check_not_self_hosted(out)
        result = scaffold(out, args.force)
    except ScaffoldError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
