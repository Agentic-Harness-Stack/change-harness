"""``ch onboard``: walk a fresh consumer through the manual onboarding steps.

New-adopter path (see ``docs/operations/README.md``) is four steps after
install: ``ch bootstrap`` wire the workflows, create two GitHub Apps and copy
their ids, scaffold ``root/`` and fill every ``REPLACE_WITH_`` placeholder, then
``ch doctor``. Steps two and three are where a first run stalls: nothing told
the adopter which placeholder was still open, or that the profile the wiring
reads had never been created.

This command keeps every interactive step interactive -- it never creates,
reads, or writes key material, never signs anything, and never invents an App
id -- and automates only what is mechanically decidable:

* copy the ``root/`` templates when they are absent (``init_consumer_root``);
* write the placeholder verification profile the wiring reads, when absent;
* report, per file, which ``REPLACE_WITH_`` placeholders are still open;
* report whether ``root/trust-policy.json`` (or ``root/lightweight-policy.json``)
  has a sidecar bundle to verify with ``ch root verify``;
* run the same readiness check ``ch doctor`` runs, off the network.

It is staged and re-entrant. Each stage probes the tree first: a stage whose
work is already done is reported ``satisfied`` with the reason, so running the
command twice is a no-op and prints the same surface. The default is a plan:
nothing is written until ``--apply``. That matches ``ch plan``/``ch apply``.

Exit codes:

* ``0``: nothing failed (a deferred placeholder is not a failure yet, and a
  plan whose profile is still to be written reports readiness ``deferred``
  rather than failing on a file it just promised to create);
* ``1``: a stage failed (an unreadable file, a missing bundle, a gate failure);
* ``2``: the tree cannot be onboarded at all (this deployment's own instance).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Sequence
from .. import resources
from ..hosts.consumer_config import ConsumerConfigError, load_document

SCHEMA = "change-harness/onboard/v0.1"
PLACEHOLDER = "REPLACE_WITH_"
TEMPLATE_INFIX = ".example."
SELF_HOSTED_MARKER = "root/self-hosted.json"

# The files a consumer fills after scaffolding. Ordered so the report reads in
# the order the runbook asks for them.
# Scope rule: everything the scaffold copies into root/ with placeholders in it.
# Kept identical to scripts/doctor.py's LIVE_ROOT_NAMES so the audit stage and
# the readiness check cannot disagree about what "the scaffold" means.
PLACEHOLDER_FILES = (
    "root/trustees.yaml",
    "root/apps.yaml",
    "root/authority.yaml",
    "root/gates.lock",
    "root/trust-policy.json",
    "root/seat-registry.example.json",
    "root/standing-grants.example.json",
    # A lightweight tree carries this instead of root/trust-policy.json.
    "root/lightweight-policy.json",
)

# The two layouts a consumer may be scaffolded in, and the single document that
# `ch root sign` signs in each. A tree carries one: the full layout signs
# `root/trust-policy.json`, the lightweight layout signs
# `root/lightweight-policy.json`.
#
# ADR 0032: the layout is an *explicit input*, not a derived fact. Its authority
# is the `layout:` key `ch bootstrap` writes into `change-harness.yaml`; the
# files on disk are only the *check* against it. Nothing here infers the layout
# from `--mode` or from which file happens to exist -- `detect_layout` is the
# single resolver every stage reads, so a second detector cannot drift from it.
LAYOUTS = {
    "full": ("trust-policy.json", "gates.lock"),
    "lightweight": ("lightweight-policy.json",),
}
LAYOUT_MARKERS = {
    "full": ("trust-policy.json", "gates.lock"),
    "lightweight": ("lightweight-policy.json",),
}

# The files only one layout ships. A tree carrying any of the other layout's
# names has two roots in it: the scaffold wrote one, the adopter (or the other
# scaffold) wrote the other, and no check downstream can tell which to sign.
LIVE_ROOT_NAMES = (
    "trustees.yaml",
    "apps.yaml",
    "authority.yaml",
    "gates.lock",
    "trust-policy.json",
    "seat-registry.example.json",
    "standing-grants.example.json",
    "lightweight-policy.json",
)


def foreign_root_files(root: Path, layout: str) -> list[str]:
    """The other layout's live files this ``root/`` still carries, sorted.

    A full tree signs ``root/trust-policy.json``; a leftover
    ``root/lightweight-policy.json`` is a second authority. A lightweight tree
    signs ``root/lightweight-policy.json`` and ships neither ``gates.lock`` nor
    ``trust-policy.json``, so a leftover of either is the same mistake. (The
    remaining full-only names -- ``seat-registry.example.json`` and
    ``standing-grants.example.json`` -- are copied by *both* scaffolds and are
    ordinary placeholders in either layout, so they are never foreign.) The
    same set drives both the placeholder audit (foreign files are not counted
    as the adopter's work) and readiness (a tree holding two authorities is
    blocked), so the two cannot disagree about what "two layouts" means.
    """
    own = LAYOUT_MARKERS[layout]
    # Copied by *both* scaffolds, so present in either layout by design.
    both_copied = ("trustees.yaml", "apps.yaml", "authority.yaml", "seat-registry.example.json", "standing-grants.example.json")
    # Every live name one layout may hold that the full layout ships minus this
    # tree's own markers and the files both scaffolds write is the other
    # layout's leftover.
    others = {
        name
        for name in LIVE_ROOT_NAMES
        if name not in own and name not in both_copied
    }
    present = [f"root/{name}" for name in others if (root / "root" / name).is_file()]
    return sorted(present)


CONFIG_FILE = "change-harness.yaml"

# The layout a tree with no root/ files at all is scaffolded with (ADR 0032).
# Only consulted when there is nothing on disk to contradict it; the choice is
# then recorded in ``layout:`` so it is an input from that point on.
FRESH_TREE_LAYOUT = "lightweight"


def _is_fresh_tree(root: Path) -> bool:
    """True when ``root/`` holds nothing at all, so there is no layout to contradict.

    *Any* file under ``root/`` -- not only the names this module knows -- makes
    this an established tree. One unknown file (``root/root-eid``,
    ``root/notes.md``) is a fact the run must not overwrite with a scaffold
    chosen for it: ADR 0032 forbids guessing which layout a tree means, and a
    tree somebody already put something in is exactly where a guess would land
    on their work.
    """
    root_dir = root / "root"
    if root_dir.is_dir():
        return not any(_iter_files(root_dir))
    # No ``root/`` directory: only a live root file sitting directly at the
    # repository top level makes this an established tree.
    return not any((root / name).is_file() for name in LIVE_ROOT_NAMES)


def _iter_files(directory: Path) -> "list[Path]":
    """Every regular file under ``directory``, recursively (symlinks not followed)."""
    found: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and not path.is_symlink():
            found.append(path)
    return found


def recorded_layout(root: Path) -> str | None:
    """The ``layout:`` value ``change-harness.yaml`` carries, or ``None``.

    Read with the strict consumer-config loader, so an unusable config fails the
    run the same way every other ``ch`` command would rather than being
    hand-parsed here. Only the one key is consulted: another field of a config
    that predates this ADR need not be complete for ``ch onboard`` to name the
    layout.
    """
    path = root / CONFIG_FILE
    if not path.is_file():
        return None
    try:
        document = load_document(path)
    except ConsumerConfigError as exc:
        # A config this command cannot parse is a named blocker, not a crash:
        # every caller of ``recorded_layout`` is a ``ch`` command that promises
        # a JSON document with the error in it. The loader's message already
        # names the line, so it is passed through unchanged.
        raise OnboardError(f"{CONFIG_FILE} cannot be read: {exc}") from exc
    value = document.get("layout") if isinstance(document, dict) else None
    return value if isinstance(value, str) else None


def _record_layout_key(root: Path, layout: str) -> bool:
    """Write ``layout: <layout>`` into the config when the key is absent.

    Only called for a tree ``_is_fresh_tree`` accepted, so the run is deciding
    a layout that had no on-disk counterpart. Recording it is what makes the
    choice an input from here on (ADR 0032): the next ``ch`` command reads the
    key instead of re-deriving it. A line is appended, never a document
    rewritten, because the file may carry comment and ordering conventions the
    adopter wrote by hand.
    """
    path = root / CONFIG_FILE
    if recorded_layout(root) is not None:
        return False
    existing = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    # ``newline="\n"`` keeps a file the adopter saved with LF from being
    # rewritten with the platform's CRLF (and vice versa): the loader accepts
    # both, but a diff that flips every line for one key is noise the adopter
    # has to review. The BOM the read above tolerated is dropped, as it is on
    # every config the harness writes.
    _write_bytes_safely(
        path, root, (existing + f"layout: {layout}\n").encode("utf-8")
    )
    return True


def detect_layout(root: Path) -> str:
    """Name the tree's layout from its ``layout:`` key (ADR 0032).

    The key is the authority. A tree that already carries root/ files and no
    key is **not** guessed at: the failure names every way to set it, because a
    silent guess is exactly the ``--mode``-means-two-things defect the ADR
    removes. The one exception is a tree with no root/ files at all -- there is
    nothing to contradict, so the fresh default is used and recorded. When the
    key is present the on-disk files are checked against it, never used to
    override it.
    """
    layout = recorded_layout(root)
    if layout is None and _is_fresh_tree(root):
        # The tree has no root/ yet, so scaffolding it is not a choice between
        # two existing authorities: every target lands for the first time.
        # ADR 0032 fixes the default here as lightweight (what bootstrap has
        # always told a fresh adopter to scaffold); what it forbids is guessing
        # which of two on-disk roots is meant, and there are none. The run
        # records ``layout:`` so no later command has to infer it.
        return FRESH_TREE_LAYOUT
    if layout is None:
        raise OnboardError(
            f"{CONFIG_FILE} has no layout: key, so this tree does not say which "
            "root layout it means. Set it explicitly -- run `ch bootstrap --layout "
            "full` (root/gates.lock + root/trust-policy.json) or `ch bootstrap "
            "--layout lightweight` (root/lightweight-policy.json), or add the key "
            "by hand to match the root/ files you already have. ch onboard never "
            "guesses it (ADR 0032)."
        )
    if layout not in LAYOUTS:
        raise OnboardError(
            f"{CONFIG_FILE} records layout: {layout!r}, which is neither "
            f"{' nor '.join(sorted(LAYOUTS))}; fix the key or re-run "
            "`ch bootstrap --layout full|lightweight`"
        )
    return layout

# Policy documents that carry their own root signature as a sidecar bundle.
# A tree carries one of them depending on the scaffold mode.
POLICY_DOCUMENTS = (
    "root/trust-policy.json",
    "root/lightweight-policy.json",
)

# The profile the shipped wiring reads. Mirrors ``DEFAULT_PROFILE`` in
# ``scripts/consumer_init.py`` and ``scripts/init_consumer_root.py``.
DEFAULT_PROFILE = "profiles/change-harness.json"

# The only stages that write. ``placeholders`` and ``policy-bundle`` report;
# listing their files under ``would_write`` would promise edits we never make.
WRITING_STAGES = frozenset({"root-scaffold", "profile"})

class OnboardError(Exception):
    """A stage could not complete; carries the operator-facing reason."""


@dataclass
class Stage:
    name: str
    action: str  # applied | satisfied | open | placeholders | planned | blocked
    detail: str
    files: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "action": self.action,
            "detail": self.detail,
            "files": sorted(self.files),
            "open": sorted(self.open),
        }


def _resource_anchor() -> Path:
    """A path at the historical flat-module depth for data-root resolution.

    ``resources.module_root`` assumes a top-level module under
    ``src/change_harness``. The onboarding implementation moved one directory
    deeper into the ``cli`` package, so pass a synthetic historical path to
    keep checkout, installed-share, and frozen lookup semantics unchanged.
    """

    return Path(__file__).resolve().parents[1] / "onboard.py"


def _scripts_dir() -> Path:
    """Locate ``scripts/`` in a checkout, an install, or a frozen bundle.

    All three layouts are answered by :mod:`change_harness.resources` so this
    stays in lock-step with ``cli._scripts_dir``: a checkout keeps the scripts
    beside ``src``, an install puts them under ``<sysconfig data>/share/
    change-harness``, and a frozen bundle keeps them at its runtime root. When
    none exists the error names every path that was tried.
    """
    found, tried = resources.locate_dir(
        "scripts",
        module_file=_resource_anchor(),
        marker="init_consumer_root.py",
        override=os.environ.get(resources.SCRIPTS_ENV),
    )
    if found is not None:
        return found
    raise OnboardError(
        "cannot find init_consumer_root.py; run from a change-harness source "
        "checkout or set CHANGE_HARNESS_SCRIPTS; looked in "
        + ", ".join(str(path) for path in tried)
    )


def _load_script(name: str) -> ModuleType:
    path = _scripts_dir() / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"change_harness_onboard_{name}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - import plumbing
        raise OnboardError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def _rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:  # pragma: no cover - all callers pass in-tree paths
        return path.as_posix()


def _check_write_target(path: Path, root: Path) -> None:
    """Refuse a symlink write target or a parent symlink that escapes the root."""

    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise OnboardError("refusing to write outside the repository") from exc
    resolved_root = root.resolve()
    current = resolved_root
    for part in relative.parts[:-1]:
        current = current / part
        if not current.is_symlink():
            continue
        try:
            current.resolve(strict=True).relative_to(resolved_root)
        except (OSError, ValueError) as exc:
            raise OnboardError(
                "refusing to write through a symlink outside the repository: "
                f"{relative.as_posix()}"
            ) from exc
    if path.is_symlink():
        raise OnboardError(
            f"refusing to write through a symlink: {relative.as_posix()}"
        )


def _write_bytes_safely(path: Path, root: Path, payload: bytes) -> None:
    """Write via temp file + os.replace, never following a target symlink."""

    _check_write_target(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    resolved_root = root.resolve()
    try:
        parent = path.parent.resolve(strict=True)
        parent.relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise OnboardError("refusing to write outside the repository") from exc
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=parent
    )
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, 0o644)
        os.replace(temporary_path, parent / path.name)
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def policy_document(root: Path) -> Path | None:
    for relative in POLICY_DOCUMENTS:
        candidate = root / relative
        if candidate.is_file():
            return candidate
    return None


def recorded_profile(root: Path) -> str | None:
    """The ``profile:`` path ``change-harness.yaml`` records, when usable.

    A consumer that picked a non-default profile (for example ``profiles/r2.json``)
    is already wired; onboarding must not report its default placeholder profile
    as a missing write. The value is a repository-relative JSON path.
    """

    path = root / CONFIG_FILE
    if not path.is_file():
        return None
    try:
        document = load_document(path)
    except ConsumerConfigError:
        return None
    if not isinstance(document, dict):
        return None
    value = document.get("profile")
    if not isinstance(value, str):
        return None
    candidate = value.strip().replace("\\", "/")
    if not candidate or candidate == "auto":
        return None
    if candidate.startswith("/") or (len(candidate) > 2 and candidate[1] == ":"):
        return None
    parts = [part for part in candidate.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        return None
    if not candidate.endswith(".json"):
        return None
    return "/".join(parts)


def profile_path(root: Path) -> Path:
    return root / (recorded_profile(root) or DEFAULT_PROFILE)


def _plan_files(root: Path, layout: str | None = None) -> list[tuple[Path, Path]]:
    module = _load_script("init_consumer_root")
    try:
        return module.plan_files(root, layout or detect_layout(root))
    except module.ScaffoldError as exc:
        # ``init_consumer_root`` reports a missing or non-template file by
        # raising ``ScaffoldError``; translate it into the operator-facing
        # ``OnboardError`` so the stage shows the scaffold's own message.
        raise OnboardError(str(exc)) from exc


def templates_present(root: Path, layout: str | None = None) -> list[str]:
    """Return the live files the scaffold already produced.

    Probe the *targets*, not the ``.example.`` templates. ``root/seat-registry``
    and ``root/standing-grants`` keep their ``.example.`` suffix as their live
    name, so a glob for that suffix matches a finished tree and reports it as
    unfinished scaffolding.
    """
    return sorted(
        _rel(path, root)
        for _source, path in _plan_files(root, layout)
        if path.is_file()
    )


def template_sources(root: Path, layout: str | None = None) -> dict[str, Path]:
    """Map each live ``root/`` file the scaffold copies to the template it came from.

    Taken from ``plan_files``' source->target mapping rather than guessed from
    the filename: two of the targets (``root/seat-registry.example.json`` and
    ``root/standing-grants.example.json``) keep the ``.example.`` infix as their
    *live* name, so stripping it or globbing for it names the wrong file. Keys
    are root-relative posix paths, the spelling ``PLACEHOLDER_FILES`` uses.
    """
    try:
        plan = _plan_files(root, layout)
    except OnboardError:
        return {}
    return {_rel(target, root): source for source, target in plan}


def placeholder_open(path: Path) -> list[str]:
    """Return the distinct ``REPLACE_WITH_...`` tokens in ``path``.

    A missing file is not a placeholder failure: it is reported by the stage
    that creates it. Unreadable files raise so the caller can fail closed.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    found: list[str] = []
    for token in text.replace('"', " ").replace("'", " ").split():
        # Bracketed YAML lists keep their punctuation: ``[agent:REPLACE_WITH_X]``
        # is the same placeholder as a bare ``REPLACE_WITH_X``; so is ``[agent:``
        # as the last thing before its token. Drop list punctuation first, then
        # a ``<role>:`` prefix, so the token starts where ``REPLACE_WITH_`` does.
        cleaned = token.strip(":,])")
        if PLACEHOLDER in cleaned and not cleaned.startswith(PLACEHOLDER):
            cleaned = cleaned[cleaned.index(PLACEHOLDER):]
        # ``sha256:REPLACE_WITH_COMPUTED_DIGEST`` is one placeholder to the
        # doctor (``PLACEHOLDER_PATTERN``), so it must be one here too: a
        # spelling the audit and the readiness check disagree on makes the
        # deferred set unmatchable and turns a fresh scaffold red.
        if cleaned.startswith("sha256:"):
            cleaned = cleaned[len("sha256:"):]
        if cleaned.startswith(PLACEHOLDER) and cleaned not in found:
            found.append(cleaned)
    return found


def _self_hosted_reason(root: Path) -> str | None:
    marker = root / SELF_HOSTED_MARKER
    if not marker.is_file():
        return None
    try:
        payload = json.loads(marker.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return (
            f"{SELF_HOSTED_MARKER} exists and is not readable JSON; this tree "
            "may not be onboarded as a consumer"
        )
    kind = payload.get("kind") if isinstance(payload, dict) else None
    return (
        f"{SELF_HOSTED_MARKER} exists (kind={kind!r}): this is a deployment "
        "instance, not a consumer tree; ch onboard refuses to modify it. "
        "Onboard a repository that adopted change-harness, not change-harness itself."
    )


def _copy_missing(root: Path, module: ModuleType) -> list[str]:
    """Copy the scaffold targets that do not exist yet; return them.

    The adopter's state, not a decision we make: whatever is already on disk is
    kept byte for byte, and only the gaps the runbook promised are filled. This
    is the same set ``plan`` announces, minus what exists. Symlinked targets are
    refused rather than followed.
    """
    created: list[str] = []
    for source, target in module.plan_files(root, detect_layout(root)):
        _check_write_target(target, root)
        if target.exists():
            continue
        _write_bytes_safely(target, root, source.read_bytes())
        created.append(_rel(target, root))
    return created


def stage_root_scaffold(root: Path, apply: bool, layout: str | None = None) -> Stage:
    name = "root-scaffold"
    # ``run`` reads the layout once, before the profile stage can write
    # anything; a direct caller (tests) gets the tree's own answer.
    layout = layout or detect_layout(root)
    planned = _plan_files(root, layout)
    policy_name = LAYOUTS[layout][0]
    policy_target = root / "root" / policy_name
    # Refuse symlinked destinations (and parent symlinks that escape the root)
    # before any stage can copy through one, including the scaffold script.
    for _source, target in planned:
        _check_write_target(target, root)
    _check_write_target(policy_target, root)
    _check_write_target(profile_path(root), root)
    # Any target present means the stage has to look at the run, not shrug:
    # skipping only when *every* target exists is what left a half-filled tree
    # permanently reporting ``satisfied`` with a file still missing.
    existing = templates_present(root, layout)
    # The signed document is not part of ``plan_files`` for either layout
    # (``scaffold`` never copies it), so a tree missing only that file still
    # matches on length and would report ``satisfied`` while the document it is
    # told to sign is absent.
    policy_missing = not policy_target.is_file()
    if len(existing) == len(planned) and not policy_missing:
        return Stage(name, "satisfied", "root templates already present", existing)
    module = _load_script("init_consumer_root")
    if not apply:
        written = [_rel(target, root) for _source, target in planned]
        target = root / "root" / policy_name
        # The policy document is only "extra" when this layout's template set
        # does not already produce it. Ask ``planned`` by path, not by string
        # membership in ``written``: the fact this depends on is the listing
        # shape of ``init_consumer_root.plan_files``, so encode it as one. The
        # lightweight layout ships the policy as a template (already in
        # ``planned``); the full layout does not, and its signed document is
        # copied here instead.
        planned_targets = {target for _source, target in planned}
        if not target.exists() and target not in planned_targets:
            written.append(f"root/{policy_name}")
        return Stage(
            name,
            "planned",
            f"would copy the root/ templates of the {layout} layout and its policy "
            "template (placeholders only; no keys)",
            written,
        )
    # ``scaffold`` refuses to overwrite a live tree as a whole, and a tree this
    # command is *supposed* to be able to finish is the common case: the two
    # layouts share four file names, so a partial root is normal. Try it once
    # for the whole set, then fill only the gaps. When nothing is missing the
    # scaffold cannot be refusing our own tree, so its error -- which also
    # covers "this is a deployment instance" -- is propagated unchanged.
    try:
        result = module.scaffold(root, False, layout)
    except Exception as exc:  # pylint: disable=broad-except
        if module.conflicts(module.plan_files(root, layout)):
            result = {"created": _copy_missing(root, module)}
        else:
            raise OnboardError(str(exc)) from exc
    created = list(result["created"])
    # ``init_consumer_root --mode lightweight`` already laid the policy template
    # down (it is one of ``LIGHTWEIGHT_TEMPLATES``). The full layout has no
    # template for its signed document in the scaffold, so copy it here (never
    # overwriting) to keep ``ch onboard --apply`` the only command between a
    # fresh tree and an offline ``ch root sign``.
    target = root / "root" / policy_name
    if not target.exists():
        template = _scripts_dir().parent / "root" / f"{policy_name[: -len('.json')]}.example.json"
        if not template.is_file():
            raise OnboardError(
                f"policy template for the {layout} layout is missing from the harness "
                f"(looked for {template})"
            )
        _write_bytes_safely(target, root, template.read_bytes())
        created.append(f"root/{policy_name}")
    return Stage(
        name,
        "applied",
        f"copied the root/ templates of the {layout} layout and its policy "
        "template (placeholders only; no keys)",
        created,
    )


def stage_profile(root: Path, apply: bool) -> Stage:
    name = "profile"
    module = _load_script("init_consumer_root")
    target = profile_path(root)
    relative = _rel(target, root)
    if target.is_file():
        open_tokens = placeholder_open(target)
        if open_tokens:
            # Scaffolding writes a profile whose commands are placeholders by
            # design, so a re-run right after --apply lands here. That is not
            # "not done yet" -- it is the state the adopter has to fill, and
            # the placeholder audit reports it. ``open`` is reserved for a
            # stage that is not finished and that no other stage reports.
            return Stage(
                name,
                "placeholders",
                "profile exists but its commands are still placeholders",
                [relative],
                open_tokens,
            )
        return Stage(name, "satisfied", "profile exists and has no placeholders", [relative])
    if not apply:
        return Stage(name, "planned", "would write the placeholder verification profile", [relative])
    _write_bytes_safely(
        target, root, module.render_profile(root.name).encode("utf-8")
    )
    return Stage(name, "applied", "wrote the placeholder verification profile", [relative])


def stage_placeholder_audit(root: Path, layout: str | None = None) -> Stage:
    """Report open placeholders; this stage never writes.

    A placeholder that survives is not a failure -- the adopter has to fill it
    offline with values this command is not allowed to invent. It is reported so
    the runbook does not have to be re-derived from ``ch doctor`` output.

    ``planned`` means *the tree is still the scaffold as shipped*: every file
    with an open token is still byte-identical to the template it was copied
    from. Those tokens are what the scaffold planted, not a defect. ``blocked``
    means at least one open token sits in a file the adopter has already
    touched: ADR 0023 D5, the moment anything is filled the tree is no longer
    the scaffold and every remaining token is a hard FAIL.
    """
    sources = template_sources(root, layout)
    # The signed document is the one live root file the scaffold's own
    # ``plan_files`` does not name (``init_consumer_root`` lays it down in
    # lightweight mode, this module in full mode), so its template is found by
    # name in the harness. The tree's recorded ``layout:`` key decides which
    # template to compare against, so a lightweight adopter is never measured
    # against the *full* layout's policy template (which would mark their
    # untouched scaffold as "touched" and turn the first run red).
    layout = layout or detect_layout(root)
    policy_name = LAYOUTS[layout][0]
    policy_source = _scripts_dir().parent / "root" / f"{policy_name[: -len('.json')]}.example.json"
    files: list[str] = []
    open_by_file: dict[str, list[str]] = {}
    touched: list[str] = []
    # The other layout's authority documents (and the full layout's
    # ``gates.lock``, which a lightweight tree does not ship): readiness names
    # them as the thing to delete, and counting their tokens as "the adopter's
    # work" would turn a one-file mistake into "23 placeholders you must fill".
    # The set is shared with readiness so the two stages agree on it.
    foreign = set(foreign_root_files(root, layout))
    for relative in PLACEHOLDER_FILES:
        path = root / relative
        if not path.is_file() or relative in foreign:
            # The other layout's authority document is not part of this tree's
            # scaffold: readiness names it as the thing to delete, and counting
            # its tokens as "the adopter's work" would turn a one-file mistake
            # into "23 placeholders you must fill".
            continue
        files.append(relative)
        tokens = placeholder_open(path)
        if not tokens:
            continue
        source: Path | None
        if relative == f"root/{policy_name}":
            source = policy_source
        else:
            source = sources.get(relative)
        # Every token is reported, wherever it is: a file the adopter touched
        # makes the tree ``blocked``, it does not stop its remaining tokens
        # from being named. ``open_by_file`` keeps only the tokens that may be
        # deferred -- those in a file still byte-identical to its template.
        open_by_file[relative] = tokens
        # No template, or a template we cannot read, fails closed: the token is
        # then reported as the adopter's open work, never as the scaffold's.
        if source is None or not source.is_file():
            touched.append(relative)
            continue
        try:
            if path.read_bytes() != source.read_bytes():
                touched.append(relative)
        except OSError:  # pragma: no cover - unreadable file fails closed
            touched.append(relative)
    # Tokens are reported wherever they are: a file that has been touched is
    # ``blocked`` because of that, not because its own tokens stop counting.
    flat = [
        f"{relative}:{token}"
        for relative in files
        for token in open_by_file.get(relative, [])
    ]
    if not files:
        return Stage("placeholders", "blocked", "no live root files to audit")
    if not flat:
        return Stage("placeholders", "satisfied", "no placeholders remain", files)
    if touched:
        return Stage(
            "placeholders",
            "blocked",
            f"{len(flat)} placeholder(s) still need your values in a tree that "
            "already has filled files ("
            + ", ".join(sorted(touched))
            + "); that is no longer the unfilled scaffold, so every open token "
            "is a hard FAIL: fill them all before deploying",
            files,
            flat,
        )
    return Stage(
        "placeholders",
        "planned",
        f"{len(flat)} placeholder(s) still need your values",
        files,
        flat,
    )


def stage_policy_bundle(root: Path, strict: bool) -> Stage:
    """Check the policy document has a bundle ``ch root verify`` can read.

    This never signs and never verifies cryptographically (that needs the root
    public key and ``cosign``, which are the operator's). It answers only
    whether the sidecar exists and still matches the document.
    """
    document = policy_document(root)
    if document is None:
        return Stage("policy-bundle", "blocked", "no policy document yet")
    relative = _rel(document, root)
    bundle = document.with_name(document.stem + ".bundle")
    if not bundle.is_file():
        return Stage(
            "policy-bundle",
            "planned",
            "policy document has no sidecar bundle; sign it offline with ch root sign",
            [relative],
        )
    # A bundle still counts when the document has moved on: the verifier
    # refuses a stale signature, so the next action is to re-sign, not to
    # pretend the bundle is absent.
    if not strict:
        return Stage(
            "policy-bundle",
            "satisfied",
            "sidecar bundle present; verify it offline with ch root verify",
            [relative, _rel(bundle, root)],
        )
    return Stage(
        "policy-bundle",
        "satisfied",
        "sidecar bundle present",
        [relative, _rel(bundle, root)],
    )


def _doctor_placeholder_names(reason: str) -> set[str]:
    """The ``file:token`` pairs one doctor reason names.

    ``check_live_root_identity`` builds its FAIL as
    ``"... : " + "; ".join(f"{name}: {token}", ...)``, where ``name`` is the
    file's *basename*. Parsing it back is what lets readiness compare the
    doctor's own verdict with the audit's, instead of trusting the audit alone.
    """
    marker = "unfilled scaffold placeholders (fill or remove them before deploying): "
    index = reason.find(marker)
    if index < 0:
        return set()
    tail = reason[index + len(marker):]
    names: set[str] = set()
    for item in tail.split("; "):
        name, sep, token = item.partition(": ")
        if not sep:
            continue
        names.add(f"{name.strip()}:{token.strip()}")
    return names


def _audit_names(open_items: Sequence[str]) -> set[str]:
    """The audit's ``root/<file>:TOKEN`` items as the doctor spells them.

    The doctor names the file by basename (``apps.yaml``) and writes a digest
    placeholder in full (``sha256:REPLACE_WITH_COMPUTED_DIGEST``), while the
    audit keeps the root-relative path and the token alone. Both spellings are
    deliberately stable: the audit's is what the adopter greps for, the
    doctor's is its own output. Align them here rather than bending either.
    """
    names: set[str] = set()
    for item in open_items:
        relative, _, token = item.partition(":")
        if token.startswith(PLACEHOLDER):
            token = "sha256:" + token if token == "REPLACE_WITH_COMPUTED_DIGEST" else token
        names.add(f"{relative.rsplit('/', 1)[-1]}:{token}")
    return names


def stage_doctor(
    root: Path,
    repo: str,
    strict: bool,
    *,
    layout: str | None = None,
    deferred_profile: bool = False,
    placeholders_expected: Sequence[str] = (),
) -> tuple[Stage, bool]:
    """Run the local readiness checks ``ch doctor`` runs, off the network.

    Returns the stage and whether it counts as a failure. A network-dependent
    check cannot decide a local tree, so this never calls GitHub: it runs the
    doctor's local layer only. A remote warning is not surfaced here at all,
    because no token was used and claiming otherwise would overstate the check.

    ``deferred_profile`` is true only when this is a plan run whose profile
    stage already reported ``planned``: the readiness check cannot run yet
    because the file ``--apply`` would write does not exist. That is a deferred
    check, not a failure -- reporting it blocked would make the first command a
    new adopter runs fail on the work the same command just promised to do.
    A profile that exists is always checked for real, deferred or not.

    ``placeholders_expected`` is the other half of the same promise: the open
    tokens the audit found in files that are still byte-identical to their
    template. A tree whose root files are still exactly the scaffold -- either
    because this run wrote them or because nobody has filled them yet -- has
    open placeholders as its *state*, not as a defect: the ``placeholders``
    stage names every one of them and the profile stage has already reported
    its own. Failing here would turn `ch onboard --apply`, the first command a
    new user runs, into a red run that says nothing the earlier stages did
    not. The moment anyone fills anything, the audit stops reporting ``planned``
    and this tuple is empty, so every open token is a real FAIL again -- and
    readiness is deferred only when the doctor's own FAIL names exactly these
    tokens, so a different FAIL is never excused by them.
    """
    module = _load_script("doctor")
    # The layout comes from the tree's ``layout:`` key, never from its files.
    # A tree with no key cannot be checked, and that is a named blocker rather
    # than a guess that silently picks a policy document to sign (ADR 0032).
    try:
        layout = layout or detect_layout(root)
    except OnboardError as exc:
        return Stage("readiness", "blocked", str(exc)), True
    foreign = foreign_root_files(root, layout)
    if foreign:
        # Two layouts in one tree: one of the two policy documents is not the
        # one `ch root sign` takes, and nothing says which. Readiness cannot be
        # decided on a tree whose root has two authorities; the fix is to remove
        # the file the other scaffold wrote, not to fill both.
        return (
            Stage(
                "readiness",
                "blocked",
                "the root holds both layouts' authority documents ("
                + ", ".join(foreign)
                + "); a tree signs exactly one policy document -- delete the "
                "files the other scaffold wrote, then re-run",
            ),
            True,
        )
    target = profile_path(root)
    if not target.is_file():
        if deferred_profile:
            return (
                Stage(
                    "readiness",
                    "deferred",
                    "profile would be written by --apply; readiness not yet checkable",
                    [_rel(target, root)],
                ),
                False,
            )
        return (
            Stage("readiness", "blocked", f"profile is missing: {_rel(target, root)}"),
            True,
        )
    result = module.run_doctor(
        repo,
        "admission",
        target,
        token=None,
        root_dir=root,
    )
    status = str(result.get("local_status"))
    checks = [
        check
        for check in result.get("checks", [])
        if str(check.get("layer")) == "local"
    ]
    failures = [c for c in checks if str(c.get("status")) == "FAIL"]
    if failures:
        detail = "; ".join(f"{c['name']}: {c['reason']}" for c in failures)
        if placeholders_expected and all(
            "unfilled scaffold placeholders" in str(c.get("reason")) for c in failures
        ) and set().union(
            *(_doctor_placeholder_names(str(c.get("reason"))) for c in failures)
        ) == _audit_names(placeholders_expected):
            return (
                Stage(
                    "readiness",
                    "deferred",
                    "the root is still the unfilled scaffold; fill its "
                    "placeholders, then `ch doctor` must pass before "
                    "deploying: " + detail,
                ),
                False,
            )
        return Stage("readiness", "blocked", f"local readiness FAIL: {detail}"), True
    return (
        Stage(
            "readiness",
            "satisfied",
            f"local readiness {status} (remote layer not checked: no token)",
            [_rel(target, root)],
        ),
        False,
    )


def run(
    root: Path,
    *,
    apply: bool,
    repo: str,
    strict: bool = False,
) -> dict[str, Any]:
    """Run every stage in order and return the JSON document the CLI prints.

    ``strict`` is accepted for the CLI surface; it does not weaken anything.
    Neither an open placeholder nor an absent bundle is a hard failure even
    under ``--strict``: both need the operator's offline work, and a command
    that cannot be run to completion without a key would stop the walk early.
    """
    root = root.resolve()
    marker = _self_hosted_reason(root)
    if marker is not None:
        return {
            "schema": SCHEMA,
            "ok": False,
            "mode": "apply" if apply else "plan",
            "repo": repo,
            "root": str(root),
            "refused": SELF_HOSTED_MARKER,
            "errors": [marker],
            "stages": [],
            "next": [],
        }
    stages: list[Stage] = []
    errors: list[str] = []
    # Read once, before any stage writes: every stage must agree on the layout
    # the tree says it has, and a stage that wrote a file first must not change
    # the answer for the next one. The layout is the tree's recorded ``layout:``
    # key (ADR 0032), not something inferred from the files or from ``--mode``:
    # a tree without one stops the run with a message that says how to set it.
    try:
        layout = detect_layout(root)
    except OnboardError as exc:
        # No layout to read: no stage that needs one can run, and the readiness
        # check must not pick a policy document on the tree's behalf. Report it
        # once, as a blocked stage, and return the same document shape as any
        # other failed run.
        message = str(exc)
        errors.append(message)
        stages.append(Stage("layout", "blocked", message))
        return {
            "schema": SCHEMA,
            "ok": False,
            "mode": "apply" if apply else "plan",
            "repo": repo,
            "root": str(root),
            "stages": [stage.as_dict() for stage in stages],
            "open": [],
            "written" if apply else "would_write": [],
            "errors": errors,
            "next": [
                "set the tree's layout: run `ch bootstrap --layout full` or "
                "`ch bootstrap --layout lightweight`, or add the key by hand"
            ],
        }
    for factory in (
        lambda: stage_root_scaffold(root, apply, layout=layout),
        lambda: stage_profile(root, apply),
        lambda: stage_placeholder_audit(root, layout),
        lambda: stage_policy_bundle(root, strict),
    ):
        try:
            stages.append(factory())
        except OnboardError as exc:
            errors.append(str(exc))
            stages.append(Stage("stage", "blocked", str(exc)))
    # A plan run whose profile stage announced ``planned`` will write the
    # profile on --apply; the readiness check must wait for that rather than
    # call the file's absence a failure. Any other state still fails loudly.
    profile_stage = next((s for s in stages if s.name == "profile"), None)
    deferred_profile = False
    if profile_stage is not None and not apply:
        deferred_profile = profile_stage.action == "planned"
    # The audit stage counts the open tokens in every live root file, and its
    # ``planned`` action is reserved for a tree that is still exactly the
    # scaffold (every token sits in a file byte-identical to its template). A
    # filled tree reports "no placeholders remain", and a half-filled one
    # reports ``blocked``; both leave nothing to defer for.
    placeholders_stage = next((s for s in stages if s.name == "placeholders"), None)
    placeholders_expected: Sequence[str] = ()
    if placeholders_stage is not None and placeholders_stage.action == "planned":
        placeholders_expected = tuple(placeholders_stage.open)
    try:
        readiness, failed = stage_doctor(
            root,
            repo,
            strict,
            layout=layout,
            deferred_profile=deferred_profile,
            placeholders_expected=placeholders_expected,
        )
    except OnboardError as exc:  # pragma: no cover - script load failure only
        errors.append(str(exc))
        stages.append(Stage("readiness", "blocked", str(exc)))
        failed = True
    else:
        stages.append(readiness)
        if failed:
            errors.append(readiness.detail)
    if apply:
        # What this run actually touched, not what the audit happened to list.
        writes = sorted(
            {
                path
                for stage in stages
                if stage.action == "applied"
                for path in stage.files
            }
        )
    else:
        # Plan mode announces what ``--apply`` would write, which is only the
        # stages that write. An audit stage that lists files never writes them,
        # and printing them here would promise edits this command will not make.
        writes = sorted(
            {
                path
                for stage in stages
                if stage.action == "planned"
                and stage.name in WRITING_STAGES
                for path in stage.files
            }
        )
    if apply and recorded_layout(root) is None:
        # ``detect_layout`` only returned a default because there was nothing
        # on disk (``_is_fresh_tree``); the run that is writing files must also
        # write down the choice, or the next command has to guess again.
        try:
            recorded = _record_layout_key(root, layout)
        except OnboardError as exc:
            # The config is unreadable, so the key cannot be recorded; the
            # files this run wrote stay (they are the adopter's scaffold), and
            # the error shape is the same as any other blocked run.
            errors.append(str(exc))
            stages.append(Stage("layout", "blocked", str(exc)))
            recorded = False
        if recorded:
            writes = sorted({*writes, CONFIG_FILE})
    return {
        "schema": SCHEMA,
        "ok": not errors,
        "mode": "apply" if apply else "plan",
        "repo": repo,
        "root": str(root),
        "stages": [stage.as_dict() for stage in stages],
        "open": [item for stage in stages for item in stage.open],
        "written" if apply else "would_write": writes,
        "errors": errors,
        "next": _next_actions(stages, apply),
    }


def _next_actions(stages: Sequence[Stage], apply: bool) -> list[str]:
    actions: list[str] = []
    by_name = {stage.name: stage for stage in stages}
    scaffold = by_name.get("root-scaffold")
    if scaffold is not None and scaffold.action == "planned":
        actions.append("re-run with --apply to copy the root/ templates")
    placeholders = by_name.get("placeholders", Stage("", "", ""))
    if placeholders.open:
        actions.append("fill the open placeholders in root/*")
    policy = by_name.get("policy-bundle")
    if policy is not None and policy.action == "planned":
        actions.append("sign the policy document offline and commit its .bundle sidecar")
    readiness = by_name.get("readiness", Stage("", "", ""))
    if readiness.action == "deferred":
        # Only a plan run that will write the profile is cured by --apply. Any
        # other deferred readiness is the adopter's own work, and naming
        # --apply there would send them round a loop that changes nothing.
        profile = by_name.get("profile")
        profile_missing = profile is not None and profile.action == "planned"
        if profile_missing and not apply:
            actions.append(
                "re-run with --apply so the profile exists, then readiness is checked"
            )
        elif not placeholders.open:
            # An unfilled scaffold is already named above; saying it twice is
            # noise, and the one thing the run cannot do for itself is pass.
            actions.append(
                "fill the open placeholders in root/*, then re-run ch doctor until "
                "it passes (no --apply run can clear them for you)"
            )
    if readiness.action == "blocked":
        blocked = by_name["readiness"]
        if "profile is missing" in blocked.detail:
            actions.append("apply the plan (--apply) so the profile exists, then re-run")
        else:
            actions.append("fix the readiness FAIL(s) above, then re-run ch onboard")
    if not actions and apply:
        actions.append("nothing left to apply; keep the offline root ceremony and signing manual")
    return actions
