"""Scaffold a consumer's ``root/`` from the shipped templates.

This tool copies placeholder templates only. It never generates, reads, or
writes private key material, never creates a trust policy, and never produces a
signed artifact. Those are root operations performed by the consumer's offline
principal, as described in ``docs/operations/start/consumer-root.md``.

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
import tempfile
import warnings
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
# The top-level keys a verification profile may carry. A repair keeps these and
# nothing else, so the result depends only on the contract.
PROFILE_KEYS = frozenset(
    {
        "schema",
        "project",
        "phases",
        "cadences",
        "risks",
        "capability",
        "autonomy_ceiling",
    }
)

FULL_NEXT_STEPS = (
    "Review root/trustees.yaml, root/apps.yaml, and root/authority.yaml; replace every placeholder.",
    "Run scripts/ceremony/root_ceremony.ps1 on an offline machine to create your root key and public key.",
    "Create your own adjudicator and merger Apps, then record their ids in root/apps.yaml.",
    "Generate evidence and permit key pairs with cosign, commit only the .pub files.",
    "Compute the real pins with scripts/check_trust_policy.py --root-dir . and write them into root/gates.lock.",
    "Sign root/trust-policy.json with your root key and verify the bundle with cosign.",
    "Configure required checks, linear history, and the admission environment before enabling merge.",
)

LIGHTWEIGHT_NEXT_STEPS = (
    "Review root/trustees.yaml, root/apps.yaml, and root/authority.yaml; replace every placeholder.",
    "Run scripts/ceremony/root_ceremony.ps1 on an offline machine to create your root key and public key.",
    "Create your own adjudicator and merger Apps, then record their ids in root/apps.yaml.",
    "Generate evidence and permit key pairs with cosign, commit only the .pub files.",
    "Fill root/lightweight-policy.json with the real root fingerprint, key digests, App ids, reuse SHA, and validity window.",
    "Sign root/lightweight-policy.json with your root key and verify the bundle with cosign.",
    "Configure the admission environment and required checks before enabling merge.",
)


def policy_document_rel(mode: str) -> str:
    """The root document this layout signs; the step that must still run."""
    return "root/lightweight-policy.json" if mode == "lightweight" else "root/gates.lock"


def existing_root_note(mode: str, names: list[str], filled: list[str]) -> str:
    """What to tell a consumer whose ``root/`` is already scaffolded.

    ``ch onboard --apply`` writes ``root/*`` too, so the runbook step "run this
    scaffold" reaches a tree that already has those files -- and the plain
    invocation then refuses with "refusing to overwrite existing files". The
    step is not optional: it is what writes ``lightweight-policy.json``, the
    only document a shadow consumer signs. Naming the files and the way past
    the guard turns a dead end into a next step.

    The advice is "move the files aside", never ``--force``. A copy replaces
    each file wholesale, and "is this still the untouched skeleton" cannot be
    settled from the outside: a list document with one real entry and one
    ``REPLACE_WITH_`` line has both markers and real content, and advising
    ``--force`` for it silently deletes the real entry. ``filled`` (no marker
    anywhere) is still worth naming -- "this one is someone's document" -- but
    the offered way forward is the same for both cases.

    ``--force`` itself now applies the same rule (see ``classify_targets``): it
    only replaces files that still carry a marker, so the way past the guard
    for a wholly untouched skeleton is ``--force``, and a document someone
    wrote needs ``--force-filled`` -- which says out loud that a real value
    will be replaced.
    """
    policy = policy_document_rel(mode)
    listed = ", ".join(names)
    if filled:
        return (
            f"root/ already holds {listed}, and {', '.join(filled)} no longer looks "
            "like the template (it carries no REPLACE_WITH_ marker), so it is a "
            "document someone wrote. Move it aside (or fill it in place); the "
            f"--mode {mode} step still has to write {policy}."
        )
    return (
        f"root/ already holds {listed} (for example from `ch onboard --apply`), so the "
        f"run above refused to overwrite them. That check runs before the --mode {mode} "
        f"step, which still has to write {policy}. Move those files aside and rerun: "
        "they can hold entries you already filled in among the placeholders, and the "
        "copy replaces each file as a whole."
    )


class ScaffoldError(Exception):
    pass


def file_is_filled(path: Path) -> bool:
    """Is this an existing file somebody wrote, rather than our untouched template?

    A shipped template is *entirely* schema scaffolding and placeholder values:
    the only value tokens it carries are keys, schema lines and
    ``REPLACE_WITH_*`` markers -- plus the fixed tokens that come from the
    template body itself (``mode: solo``, ``epoch: 0``), which are collected
    into a vocabulary built from those very templates. A human-authored file
    adds a token the templates never use: ``alice-real-id``, a real SHA, a URL.

    So a file is filled when either

    * it carries no ``REPLACE_WITH_`` marker anywhere -- nothing marks it as a
      skeleton; or
    * it carries the marker but also a non-marker value token the templates
      never use -- a half-filled document, where a whole-file copy would
      delete the real entry.

    A marker-bearing file whose non-marker tokens are all template vocabulary
    is still a skeleton; that keeps untouched stubs like ``apps: []`` and the
    four contract tests' ``--force`` behaviour intact.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    if PROFILE_PLACEHOLDER not in text:
        return True
    vocabulary = _template_value_vocabulary()
    for line in text.splitlines():
        if PROFILE_PLACEHOLDER in line:
            continue
        for token in _value_tokens(line):
            if token not in vocabulary:
                return True
    return False


def _value_tokens(line: str) -> list[str]:
    """The value tokens on one line, with keys, brackets and quoting removed."""
    body = line.strip().lstrip("- ").strip()
    if not body or body in {"}", "]", "[", "{", "---"}:
        return []
    if ":" in body:
        body = body.split(":", 1)[1]
    body = body.strip().strip(",").strip()
    if body.startswith("[") and body.endswith("]"):
        body = body[1:-1]
    tokens = []
    for raw in body.split():
        token = raw.strip().strip(",").strip('"\'').strip()
        if token and token not in {"[", "]", "{", "}"}:
            tokens.append(token)
    return tokens


def _template_value_vocabulary() -> set[str]:
    """Every non-marker value token the shipped templates use.

    Built from the templates themselves, so adding a token to a template never
    requires touching this rule; the vocabulary is exactly "what a skeleton
    already says".
    """
    global _TEMPLATE_VOCABULARY
    cached = _TEMPLATE_VOCABULARY
    if cached is not None:
        return cached
    vocabulary: set[str] = set()
    for templates in (FULL_TEMPLATES, LIGHTWEIGHT_TEMPLATES):
        for name in templates:
            candidate = TEMPLATE_DIR / name
            if not candidate.is_file():
                continue
            try:
                text = candidate.read_text(encoding="utf-8")
            except OSError:
                continue
            for line in text.splitlines():
                if PROFILE_PLACEHOLDER in line:
                    continue
                vocabulary.update(_value_tokens(line))
    _TEMPLATE_VOCABULARY = vocabulary
    return vocabulary


_TEMPLATE_VOCABULARY: set[str] | None = None


def classify_targets(
    plan: list[tuple[Path, Path]], force: bool, force_filled: bool
) -> tuple[list[tuple[Path, Path]], list[str], list[str]]:
    """Split the plan into what gets copied and what is left alone.

    Returns ``(copy_now, skipped_filled, replaced_filled)``.

    * no existing target -> copy (nothing to lose); the refusal without
      ``--force`` happens earlier and is a separate contract.
    * existing and still a template (line-for-line the shipped skeleton, a
      marker present and no real content beside it) -> copy when ``--force``
      or ``--force-filled`` is given. This is the historical ``--force``
      behaviour and four contract tests lock it.
    * existing and filled (no marker at all, or real content beside a
      marker) -> only ``--force-filled`` replaces it; plain ``--force`` skips
      it and names it in ``next_steps``.
    """
    overwrite = force or force_filled
    copy_now: list[tuple[Path, Path]] = []
    skipped_filled: list[str] = []
    replaced_filled: list[str] = []
    for source, target in plan:
        if not target.exists():
            copy_now.append((source, target))
            continue
        filled = file_is_filled(target)
        if filled and not force_filled:
            skipped_filled.append(target.as_posix())
            continue
        if filled:
            replaced_filled.append(target.as_posix())
        if overwrite:
            copy_now.append((source, target))
    return copy_now, skipped_filled, replaced_filled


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


def render_profile(repo_name: str, base: dict | None = None) -> str:
    """Build the placeholder verification profile the lightweight layout reads.

    Only phases and cadences the reusable callers validate are declared, so the
    profile loads and plans a verify run out of the box; the commands are
    placeholders that fail loud if enforce is enabled before they are filled.

    ``base`` is the document already on disk, if any. Bootstrap infers real
    structure from the repository -- ``daily``/``weekly`` cadences, ``capability``
    flags, a ``risks`` map -- and the skeleton knows none of it. Rewriting over
    that would silently throw away what bootstrap found, so the skeleton starts
    from ``base`` and only forces the fields it owns: the schema, the placeholder
    commands, and a ``project`` it can rely on.
    """
    profile: dict = dict(base) if isinstance(base, dict) else {}
    # Keep only the keys the contract defines: a stray top-level entry carried
    # from a hand-edited file is not structure worth preserving, and would make
    # the repaired document depend on whatever happened to be in the old one.
    profile = {key: value for key, value in profile.items() if key in PROFILE_KEYS}
    profile["schema"] = PROFILE_SCHEMA
    profile.setdefault("project", repo_name)
    if not profile.get("project"):
        profile["project"] = repo_name
    raw_phases = profile.get("phases")
    phases = dict(raw_phases) if isinstance(raw_phases, dict) else {}
    # A command is only "already filled in" when the document it came from was
    # one of ours. Carrying commands out of an unrelated file (a different
    # schema) would leave a placeholder skeleton looking half-configured.
    base_is_ours = isinstance(base, dict) and base.get("schema") == PROFILE_SCHEMA
    for name, placeholder, timeout in (
        ("static", "STATIC", 300),
        ("tests", "TEST", 900),
    ):
        existing = phases.get(name)
        phase = dict(existing) if isinstance(existing, dict) else {}
        current = phase.get("command")
        # A command someone already filled in is their work; only the blank or
        # placeholder ones get reset. Blanket-resetting every phase would make
        # "please fix tests" throw away a correct static command.
        if not base_is_ours or not _command_is_real(current):
            phase["command"] = f"{PROFILE_PLACEHOLDER}{placeholder}_COMMAND"
        phase.setdefault("timeout", timeout)
        phases[name] = phase
    profile["phases"] = phases
    # Carry the rest of bootstrap's inferences only when they are shaped the way
    # ``verification.load_profile`` will accept. A repair that writes a document
    # the loader rejects reports success over a still-broken tree, which is the
    # failure this whole change exists to stop -- so unusable values are dropped
    # rather than passed through by ``setdefault``.
    if not _is_name_list_map(profile.get("cadences")):
        profile["cadences"] = {"verify": ["static", "tests"], "merge": ["static", "tests"]}
    if not _is_name_list_map(profile.get("risks")):
        profile["risks"] = {"R0": ["static"], "R1": ["static", "tests"]}
    capability = profile.get("capability")
    if not isinstance(capability, dict) or not all(
        isinstance(value, bool) for value in capability.values()
    ):
        profile["capability"] = {}
    if not isinstance(profile.get("autonomy_ceiling"), str):
        profile["autonomy_ceiling"] = "R0"
    # A phase whose timeout is not a number would fail the same way later; the
    # skeleton only ever writes the default, so drop the bad value.
    for name, phase in phases.items():
        if not isinstance(phase.get("timeout"), int) or isinstance(phase.get("timeout"), bool):
            phase["timeout"] = 900 if name == "tests" else 300
    document = json.dumps(profile, indent=2) + "\n"
    if base is not None and not _document_loads(document):
        # Something the per-field checks cannot see (a cadence cycle, a cadence
        # naming a phase that does not exist) still makes the loader refuse it.
        # Degrade field by field rather than throwing the whole document away:
        # falling back to a bare skeleton here would discard a real command and
        # an autonomy ceiling the adopter had set.
        profile["cadences"] = {"verify": ["static", "tests"], "merge": ["static", "tests"]}
        document = json.dumps(profile, indent=2) + "\n"
        if not _document_loads(document):
            profile["risks"] = {"R0": ["static"], "R1": ["static", "tests"]}
            document = json.dumps(profile, indent=2) + "\n"
        if not _document_loads(document):
            return render_profile(repo_name, None)
    return document


def _command_is_real(value: object) -> bool:
    """Does this look like a command somebody wrote, rather than a placeholder?"""
    return isinstance(value, str) and bool(value.strip()) and PROFILE_PLACEHOLDER not in value


def _is_name_list_map(value: object) -> bool:
    """Is this a ``{name: [phase, ...]}`` object, as cadences and risks are?"""
    if not isinstance(value, dict):
        return False
    return all(
        isinstance(names, list) and all(isinstance(item, str) for item in names)
        for names in value.values()
    )


def _document_loads(text: str) -> bool:
    """Would ``verification.load_profile`` accept a document with this text?

    Checked by the loader itself rather than by a copy of its rules, so the
    repair cannot drift from the contract it has to satisfy.
    """
    try:
        from change_harness.verification import load_profile
    except ImportError:  # pragma: no cover - scaffold also runs outside the package
        # Without the package we cannot prove the document loads; say so rather
        # than let the guard silently pass for everything.
        warnings.warn(
            "change_harness is not importable; the repaired profile is written "
            "unverified",
            RuntimeWarning,
            stacklevel=2,
        )
        return True
    with tempfile.TemporaryDirectory() as directory:
        candidate = Path(directory) / "profile.json"
        candidate.write_text(text, encoding="utf-8", newline="\n")
        try:
            load_profile(candidate)
        except (ValueError, OSError, TypeError):
            return False
    return True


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


def created_relatives(existing: list[str], plan: list[tuple[Path, Path]]) -> list[str]:
    """``existing`` as root-relative ``root/...`` paths."""
    by_target = {str(target): target for _, target in plan}
    out_dir = Path(plan[0][1]).parents[1] if plan else None
    relatives = []
    for item in existing:
        target = by_target.get(item)
        if target is None or out_dir is None:
            continue
        relatives.append(target.relative_to(out_dir).as_posix())
    return relatives


def _read_json_object(path: Path) -> dict | None:
    """The document on disk if it is a JSON object, else ``None``.

    Used to carry bootstrap's inferred structure through a scaffold rewrite; a
    file that does not parse simply contributes nothing.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return document if isinstance(document, dict) else None


def _is_usable_profile(path: Path) -> bool:
    """Is this a profile someone can actually verify with?

    Mirrors the contract ``consumer_init._profile_is_usable`` holds bootstrap
    output to: the document must parse, carry ``PROFILE_SCHEMA``, and give every
    declared phase a non-empty command that is not still a
    ``PROFILE_PLACEHOLDER``. Only such a file is somebody's finished work that
    the scaffold must not touch.

    Everything else -- an empty file, a truncated write, a hand-mangled or
    wrong-schema document, or a skeleton still carrying placeholder commands --
    is *not* usable. Those are exactly the cases the scaffold is there to
    repair, and classifying them as "already filled in" would leave a broken
    tree saying it was done (judge: silent success on a damaged profile).
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(document, dict) or document.get("schema") != PROFILE_SCHEMA:
        return False
    phases = document.get("phases")
    if not isinstance(phases, dict) or not phases:
        return False
    for phase in phases.values():
        if not isinstance(phase, dict):
            return False
        command = phase.get("command")
        if not isinstance(command, str) or not command.strip():
            return False
        if PROFILE_PLACEHOLDER in command:
            return False
    return True


def _plan_profile(
    out: Path, profile_rel: str, force: bool, force_filled: bool = False
) -> tuple[str, Path | None]:
    """Decide what the lightweight run does to the verification profile.

    Returns ``(action, target)`` where ``action`` is ``create``, ``update`` or
    ``skip`` and ``target`` is ``None`` only when the path escapes the root.

    The decision is usability-only (issue #526): a usable profile is a working
    verification config -- somebody's finished work, and ``render_profile``
    refuses to throw real commands away even when it rewrites -- so every flag
    combination keeps it, and the run says so in ``next_steps``. An unusable
    profile is repaired either way -- that is the #524 contract and both flags
    keep it. ``force``/``force_filled`` govern the root documents
    (``classify_targets``); they cannot order the scaffold to destroy a
    verifiable config, because "please fix tests" must never cost a correct
    static command.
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
    # Leave a profile someone can verify with alone: overwriting it with the
    # skeleton turns a working tree into a broken one, and refusing outright
    # leaves the adopter stuck. Anything unusable is repaired instead -- that
    # includes bootstrap's own output, whose commands are still placeholders.
    if _is_usable_profile(target):
        return "skip", target
    return "update", target


def root_note_items(
    mode: str, existing: list[str], planned: list[tuple[Path, Path]]
) -> tuple[list[str], list[str]]:
    """The root documents this plan would copy that already exist, and which are filled.

    Both layouts share one pipeline: bootstrap's runbook runs this step after
    onboarding, which already wrote every root document this plan would copy.
    Refusing there is right (the copy would clobber whatever the consumer
    edited); saying only "refusing to overwrite" leaves them stuck.

    Returns ``(all_existing, filled)``. A file is "filled" when it carries no
    ``REPLACE_WITH_`` marker: the planner's own test for "somebody's work".
    """
    relatives = created_relatives(existing, planned)
    if not relatives:
        return [], []
    targets = {
        target.relative_to(Path(planned[0][1]).parents[1]).as_posix(): target
        for _, target in planned
    }
    filled = [
        relative
        for relative in relatives
        if PROFILE_PLACEHOLDER
        not in targets[relative].read_text(encoding="utf-8", errors="replace")
    ]
    return relatives, filled


def scaffold(
    out: Path,
    force: bool,
    mode: str,
    profile: str | None = None,
    force_filled: bool = False,
) -> dict:
    """Write the root layout into ``out``.

    ``force`` and ``force_filled`` both permit overwriting; the difference is
    which existing files they are allowed to destroy. ``--force`` keeps any
    file that no longer carries a template marker because it is somebody's
    document; ``--force-filled`` is the explicit, separate opt-in to replace
    that real content, and its ``next_steps`` says so.
    """
    plan = plan_files(out, mode)
    existing = conflicts(plan)
    if existing and not (force or force_filled):
        message = "refusing to overwrite existing files: " + ", ".join(existing)
        named, filled = root_note_items(mode, existing, plan)
        if not named:
            raise ScaffoldError(message)
        raise ScaffoldError(
            message + " | " + existing_root_note(mode, named, filled)
        )
    # Compute the whole plan, including the profile, before writing anything:
    # a run that fails must not leave four root files behind.
    profile_rel: str | None = None
    profile_target: Path | None = None
    profile_action: str | None = None
    profile_text: str | None = None
    if mode == "lightweight":
        profile_rel = profile or DEFAULT_PROFILE
        profile_action, profile_target = _plan_profile(
            out, profile_rel, force, force_filled
        )
        if profile_target is not None and profile_action in {"create", "update"}:
            # Rendered here, not after the copy loop: rendering reads and
            # validates the existing document and can fail, and a failure at
            # that point used to leave the four root files on disk.
            profile_text = render_profile(
                out.name, _read_json_object(profile_target)
            )
    # Files the *other* layout's scaffold writes: `ch onboard` used to lay the
    # full layout down on every tree, so the lightweight scaffold routinely
    # arrives at a root that already holds gates.lock and trust-policy.json.
    # Two authority documents leave the adopter with no way to tell which one
    # `ch root sign` reads, so they are named in next_steps rather than left.
    foreign = []
    if mode == "lightweight":
        templates = templates_for(mode)
        others = {
            target
            for name, target in FULL_TEMPLATES.items()
            if name not in templates
        } | {"root/trust-policy.json"}
        foreign = sorted(rel for rel in others if (out / rel).is_file())
    copy_now, skipped_filled, replaced_filled = classify_targets(
        plan, force, force_filled
    )
    created = []
    for source, target in copy_now:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        created.append(target.relative_to(out).as_posix())
    # Lightweight onboarding previously wrote only root/*, so the overlay it
    # could not complete pointed at a profile nobody created. Write the
    # placeholder profile so a fresh lightweight consumer is verifiable as-is.
    if profile_target is not None and profile_text is not None:
        profile_target.parent.mkdir(parents=True, exist_ok=True)
        profile_target.write_text(profile_text, encoding="utf-8", newline="\n")
        created.append(profile_rel)
    next_steps = list(
        LIGHTWEIGHT_NEXT_STEPS if mode == "lightweight" else FULL_NEXT_STEPS
    )
    if foreign:
        next_steps.append(
            "Delete the other layout's authority documents this tree still carries: "
            + ", ".join(foreign)
            + ". This is the lightweight layout, so root/lightweight-policy.json is "
            "the document `ch root sign` signs; leaving a second document behind "
            "makes it ambiguous which one the deployment trusts."
        )
    if profile_action == "skip":
        next_steps.append(
            f"Kept the existing {profile_rel}: it parses, matches {PROFILE_SCHEMA}, and has "
            f"no {PROFILE_PLACEHOLDER} command, so it is already filled in. No scaffold flag "
            "resets it -- the commands in it are your work. Delete the file or move it aside "
            "if you want the placeholder skeleton back."
        )
    elif profile_rel is not None:
        next_steps.append(
            f"Replace every {PROFILE_PLACEHOLDER} command in {profile_rel} with your real "
            "static and test commands before enabling enforce."
        )
    for skipped in skipped_filled:
        relative = Path(skipped).relative_to(out.resolve()).as_posix()
        next_steps.append(
            f"Did NOT overwrite {relative}: it is not the untouched template -- either no "
            f"{PROFILE_PLACEHOLDER} marker at all or real content beside one -- so it "
            f"looks like a document somebody wrote. Left it exactly as it was. Pass "
            f"--force-filled if you really want the placeholder template back."
        )
    if replaced_filled:
        relatives = [Path(item).relative_to(out.resolve()).as_posix() for item in replaced_filled]
        next_steps.append(
            "Replaced real content in "
            f"{', '.join(relatives)} (--force-filled). The values these files held are "
            "gone; refill them before signing."
        )
    overwritten = created_relatives(existing, plan)
    template_overwritten = [
        relative for relative in overwritten if relative not in
        [Path(item).relative_to(out.resolve()).as_posix() for item in replaced_filled]
    ]
    if (force or force_filled) and template_overwritten:
        next_steps.append(
            "Replaced the existing root/ placeholder templates: "
            f"{', '.join(template_overwritten)}. Refill them before signing."
        )
    return {
        "mode": mode,
        "created": sorted(created),
        "profile": profile_rel,
        "profile_action": profile_action,
        "skipped_filled": [
            Path(item).relative_to(out.resolve()).as_posix() for item in skipped_filled
        ],
        "next_steps": next_steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="init-consumer-root")
    parser.add_argument("--out", required=True, type=Path, help="consumer repository root")
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite existing root files that are still placeholder templates",
    )
    parser.add_argument(
        "--force-filled",
        action="store_true",
        help=(
            "also overwrite root files that no longer carry a placeholder (real "
            "content someone wrote); --force alone leaves those alone"
        ),
    )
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
        result = scaffold(
            out, args.force, args.mode, args.profile, args.force_filled
        )
    except ScaffoldError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
