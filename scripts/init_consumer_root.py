"""Scaffold a consumer's ``root/`` from the shipped templates.

This tool copies placeholder templates only. It never generates, reads, or
writes private key material, never creates a trust policy, and never produces a
signed artifact. Those are root operations performed by the consumer's offline
principal, as described in ``docs/operations/consumer-root.md``.

Two layouts are supported:

* ``full`` (default): the self-hosting layout with ``gates.lock`` plus the R1
  seat-registry and standing-grant placeholders.
* ``lightweight``: the GitHub-hosted reusable-enforce layout with a single
  root-signed ``lightweight-policy.json`` and no gate-script pins.

It also refuses to scaffold over the Change Harness repository's own root: a tree
that carries ``root/self-hosted.json`` is a deployment instance, not a consumer.

In ``lightweight`` mode the scaffold also writes the verification profile the
enforce layout reads (``profiles/change-harness.json`` by default). Before this,
the lightweight path wrote only ``root/*``, so a fresh consumer that followed
only the lightweight runbook had an overlay that pointed at a profile nothing had
created (``ch verify-profile`` then failed with ``profile not found``). The
profile is a placeholder skeleton: it declares the ``static``/``tests`` phases
and ``verify``/``merge`` cadences the reusable workflows require, but every
command is a ``REPLACE_WITH_`` placeholder the adopter must fill before enforce.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "root"

FULL_TEMPLATES = {
    "trustees.example.yaml": "root/trustees.yaml",
    "apps.example.yaml": "root/apps.yaml",
    "authority.example.yaml": "root/authority.yaml",
    "gates.example.yaml": "root/gates.lock",
    "seat-registry.example.json": "root/seat-registry.example.json",
    "standing-grants.example.json": "root/standing-grants.example.json",
}

LIGHTWEIGHT_TEMPLATES = {
    "trustees.example.yaml": "root/trustees.yaml",
    "apps.example.yaml": "root/apps.yaml",
    "authority.example.yaml": "root/authority.yaml",
    "lightweight-policy.example.json": "root/lightweight-policy.json",
}

TEMPLATE_INFIX = ".example."

# The lightweight enforce layout reads one verification profile. Mirrors
# ``DEFAULT_PROFILE`` in ``consumer_init`` and the default in the reusable
# ``change-harness-pr.yml`` caller so the three never disagree.
DEFAULT_PROFILE = "profiles/change-harness.json"
# Shared with the bootstrap skeletons so a placeholder is recognisable by the
# same marker every other generator uses.
PROFILE_PLACEHOLDER = "REPLACE_WITH_"
PROFILE_SCHEMA = "change-harness/verification-profile/v0.1"

FULL_NEXT_STEPS = (
    "Review root/trustees.yaml, root/apps.yaml, and root/authority.yaml; replace every placeholder.",
    "Run scripts/root_ceremony.ps1 on an offline machine to create your root key and public key.",
    "Create your own adjudicator and merger Apps, then record their ids in root/apps.yaml.",
    "Generate evidence and permit key pairs with cosign, commit only the .pub files.",
    "Compute the real pins with scripts/check_trust_policy.py --root-dir . and write them into root/gates.lock.",
    "Sign root/trust-policy.json with your root key and verify the bundle with cosign.",
    "Configure required checks, linear history, and the admission environment before enabling merge.",
)

LIGHTWEIGHT_NEXT_STEPS = (
    "Review root/trustees.yaml, root/apps.yaml, and root/authority.yaml; replace every placeholder.",
    "Run scripts/root_ceremony.ps1 on an offline machine to create your root key and public key.",
    "Create your own adjudicator and merger Apps, then record their ids in root/apps.yaml.",
    "Generate evidence and permit key pairs with cosign, commit only the .pub files.",
    "Fill root/lightweight-policy.json with the real root fingerprint, key digests, App ids, reuse SHA, and validity window.",
    "Sign root/lightweight-policy.json with your root key and verify the bundle with cosign.",
    "Configure the admission environment and required checks before enabling merge.",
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


def templates_for(mode: str) -> dict[str, str]:
    return LIGHTWEIGHT_TEMPLATES if mode == "lightweight" else FULL_TEMPLATES


def render_profile(repo_name: str) -> str:
    """Build the placeholder verification profile the lightweight layout reads.

    Only phases and cadences the reusable callers validate are declared, so the
    profile loads and plans a verify run out of the box; the commands are
    placeholders that fail loud if enforce is enabled before they are filled.
    """
    profile = {
        "schema": PROFILE_SCHEMA,
        "project": repo_name,
        "phases": {
            "static": {"command": f"{PROFILE_PLACEHOLDER}STATIC_COMMAND", "timeout": 300},
            "tests": {"command": f"{PROFILE_PLACEHOLDER}TEST_COMMAND", "timeout": 900},
        },
        "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
        "risks": {"R0": ["static"], "R1": ["static", "tests"]},
        "capability": {},
        "autonomy_ceiling": "R0",
    }
    return json.dumps(profile, indent=2) + "\n"


def plan_files(out: Path, mode: str) -> list[tuple[Path, Path]]:
    templates = templates_for(mode)
    missing = [name for name in templates if not (TEMPLATE_DIR / name).is_file()]
    if missing:
        raise ScaffoldError(f"missing templates in {TEMPLATE_DIR}: {', '.join(sorted(missing))}")
    plan = []
    for name, relative in templates.items():
        if TEMPLATE_INFIX not in name:
            raise ScaffoldError(f"refusing to copy a non-template file: {name}")
        plan.append((TEMPLATE_DIR / name, out / relative))
    return plan


def conflicts(plan: list[tuple[Path, Path]]) -> list[str]:
    return [str(target) for _, target in plan if target.exists()]


def _is_placeholder_profile(path: Path) -> bool:
    """A profile this scaffold may replace: one it wrote and nobody filled in.

    The scaffold's own output is the one thing it can rewrite without losing an
    adopter's work, and the marker it writes is ``PROFILE_PLACEHOLDER``. A file
    that no longer carries it is the adopter's real profile.
    """
    try:
        return PROFILE_PLACEHOLDER in path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def _plan_profile(out: Path, profile_rel: str, force: bool) -> tuple[str, Path | None]:
    """Decide what the lightweight run does to the verification profile.

    Returns ``(action, target)`` where ``action`` is ``create``, ``update`` or
    ``skip`` and ``target`` is ``None`` only when the path escapes the root.
    """
    target = (out / profile_rel).resolve()
    try:
        target.relative_to(out.resolve())
    except ValueError as exc:
        raise ScaffoldError(
            f"--profile must resolve inside the repository root: {profile_rel}"
        ) from exc
    if not target.exists():
        return "create", target
    if force:
        return "update", target
    # Bootstrap already writes a real profile on this exact path. Overwriting it
    # with placeholders turns a working tree into a broken one, and refusing
    # outright leaves the adopter stuck; leave it alone and say so.
    if not _is_placeholder_profile(target):
        return "skip", target
    return "update", target


def scaffold(out: Path, force: bool, mode: str, profile: str | None = None) -> dict:
    plan = plan_files(out, mode)
    existing = conflicts(plan)
    if existing and not force:
        raise ScaffoldError("refusing to overwrite existing files: " + ", ".join(existing))
    # Compute the whole plan, including the profile, before writing anything:
    # a run that fails must not leave four root files behind.
    profile_rel: str | None = None
    profile_target: Path | None = None
    profile_action: str | None = None
    if mode == "lightweight":
        profile_rel = profile or DEFAULT_PROFILE
        profile_action, profile_target = _plan_profile(out, profile_rel, force)
    created = []
    for source, target in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        created.append(target.relative_to(out).as_posix())
    # Lightweight onboarding previously wrote only root/*, so the overlay it
    # could not complete pointed at a profile nobody created. Write the
    # placeholder profile so a fresh lightweight consumer is verifiable as-is.
    if profile_target is not None and profile_action in {"create", "update"}:
        profile_target.parent.mkdir(parents=True, exist_ok=True)
        profile_target.write_text(render_profile(out.name), encoding="utf-8", newline="\n")
        created.append(profile_rel)
    next_steps = list(
        LIGHTWEIGHT_NEXT_STEPS if mode == "lightweight" else FULL_NEXT_STEPS
    )
    if profile_action == "skip":
        next_steps.append(
            f"Kept the existing {profile_rel}: it has no {PROFILE_PLACEHOLDER} command, so it "
            "is already filled in. Pass --force to replace it with the placeholder skeleton."
        )
    elif profile_rel is not None:
        next_steps.append(
            f"Replace every {PROFILE_PLACEHOLDER} command in {profile_rel} with your real "
            "static and test commands before enabling enforce."
        )
    return {
        "mode": mode,
        "created": sorted(created),
        "profile": profile_rel,
        "profile_action": profile_action,
        "next_steps": next_steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="init-consumer-root")
    parser.add_argument("--out", required=True, type=Path, help="consumer repository root")
    parser.add_argument("--force", action="store_true", help="overwrite existing root files")
    parser.add_argument(
        "--mode",
        choices=("full", "lightweight"),
        default="full",
        help="root layout (default: full)",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help=(
            "lightweight only: repository-relative path for the generated "
            f"verification profile (default: {DEFAULT_PROFILE})"
        ),
    )
    args = parser.parse_args(argv)
    try:
        out = resolve_out(args.out)
        check_not_self_hosted(out)
        result = scaffold(out, args.force, args.mode, args.profile)
    except ScaffoldError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
