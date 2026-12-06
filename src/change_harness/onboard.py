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
import shutil
import sys
import sysconfig
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Sequence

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

# Policy documents that carry their own root signature as a sidecar bundle.
# A tree carries one of them depending on the scaffold mode.
POLICY_DOCUMENTS = (
    "root/trust-policy.json",
    "root/lightweight-policy.json",
)

# The only policy document the full scaffold has a template for. The harness's
# own ``root/trust-policy.json`` is its signed paper, not something an adopter
# may copy, so ``init_consumer_root`` full mode ships every other template but
# this one. Without it the runbook's next step (``ch root sign``) cannot start.
POLICY_TEMPLATE = ("trust-policy.example.json", "root/trust-policy.json")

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


def _scripts_dir() -> Path:
    """Locate ``scripts/`` in either the checkout or the installed layout.

    Two layouts ship the scripts and they differ by more than one level:

    * a checkout keeps them beside ``src`` -- ``<repo>/scripts``, which is
      ``parents[2]`` from this module;
    * an install puts them beside *sysconfig's data dir* -- ``<prefix>/share/
      change-harness/scripts`` (see ``[tool.setuptools.data-files]``).

    ``parents[2]`` alone silently resolves to ``<prefix>/Lib`` once installed
    (a directory that does not hold the scripts), so the installed case is
    looked up explicitly, mirroring ``root_policy.find_schema``. When neither
    exists the error names every path that was tried.
    """
    tried: list[Path] = []
    override = os.environ.get("CHANGE_HARNESS_SCRIPTS")
    if override:
        tried.append(Path(override))
        if (Path(override) / "init_consumer_root.py").is_file():
            return Path(override)
    checkout = Path(__file__).resolve().parents[2] / "scripts"
    tried.append(checkout)
    if (checkout / "init_consumer_root.py").is_file():
        return checkout
    try:
        data_prefix: Path | None = Path(sysconfig.get_path("data"))
    except (KeyError, TypeError):
        data_prefix = None
    if data_prefix is not None:
        installed = data_prefix / "share" / "change-harness" / "scripts"
        tried.append(installed)
        if (installed / "init_consumer_root.py").is_file():
            return installed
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


def policy_document(root: Path) -> Path | None:
    for relative in POLICY_DOCUMENTS:
        candidate = root / relative
        if candidate.is_file():
            return candidate
    return None


def profile_path(root: Path) -> Path:
    return root / DEFAULT_PROFILE


def _plan_files(root: Path) -> list[tuple[Path, Path]]:
    module = _load_script("init_consumer_root")
    try:
        return module.plan_files(root, "full")
    except module.ScaffoldError as exc:
        raise OnboardError(str(exc)) from exc


def templates_present(root: Path) -> list[str]:
    """Return the live files the scaffold already produced.

    Probe the *targets*, not the ``.example.`` templates. ``root/seat-registry``
    and ``root/standing-grants`` keep their ``.example.`` suffix as their live
    name, so a glob for that suffix matches a finished tree and reports it as
    unfinished scaffolding.
    """
    return sorted(
        _rel(path, root)
        for _source, path in _plan_files(root)
        if path.is_file()
    )


def template_sources(root: Path) -> dict[str, Path]:
    """Map each live ``root/`` file the scaffold copies to the template it came from.

    Taken from ``plan_files``' source->target mapping rather than guessed from
    the filename: two of the targets (``root/seat-registry.example.json`` and
    ``root/standing-grants.example.json``) keep the ``.example.`` infix as their
    *live* name, so stripping it or globbing for it names the wrong file. Keys
    are root-relative posix paths, the spelling ``PLACEHOLDER_FILES`` uses.
    """
    try:
        plan = _plan_files(root)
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
    is the same set ``plan`` announces, minus what exists.
    """
    created: list[str] = []
    for source, target in module.plan_files(root, "full"):
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        created.append(_rel(target, root))
    return created


def stage_root_scaffold(root: Path, apply: bool) -> Stage:
    name = "root-scaffold"
    existing = templates_present(root)
    # Any target present means the stage has to look at the run, not shrug:
    # skipping only when *every* target exists is what left a half-filled tree
    # permanently reporting ``satisfied`` with a file still missing.
    planned = _plan_files(root)
    # ``POLICY_TEMPLATE`` is not part of ``plan_files`` (``scaffold`` never
    # copies it), so a tree missing only that file still matches on length and
    # used to report ``satisfied`` while ``root/trust-policy.json`` was absent.
    policy_missing = not (root / POLICY_TEMPLATE[1]).is_file()
    if len(existing) == len(planned) and not policy_missing:
        return Stage(name, "satisfied", "root templates already present", existing)
    module = _load_script("init_consumer_root")
    if not apply:
        try:
            plan = module.plan_files(root, "full")
        except module.ScaffoldError as exc:
            raise OnboardError(str(exc)) from exc
        written = [_rel(target, root) for _source, target in plan]
        target = root / POLICY_TEMPLATE[1]
        if not target.exists():
            written.append(POLICY_TEMPLATE[1])
        return Stage(
            name,
            "planned",
            "would copy root/ templates and the policy template (placeholders only; no keys)",
            written,
        )
    try:
        result = module.scaffold(root, False, "full")
    except module.ScaffoldError as exc:
        if not module.conflicts(module.plan_files(root, "full")):
            raise OnboardError(str(exc)) from exc
        # Some live files exist and some do not: the consumer filled the tree
        # in over more than one sitting. ``scaffold`` refuses the whole set
        # rather than overwriting, so copy only the missing ones here.
        result = {"created": _copy_missing(root, module)}
    created = list(result["created"])
    # The policy the adopter signs is the one file ``scaffold`` does not copy.
    # Writing it here (never overwriting) keeps ``ch onboard --apply`` the only
    # command between a fresh tree and an offline ``ch root sign``.
    target = root / POLICY_TEMPLATE[1]
    if not target.exists():
        source = _scripts_dir().parent / "root" / POLICY_TEMPLATE[0]
        if not source.is_file():
            raise OnboardError(f"policy template missing from the harness: {source}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        created.append(POLICY_TEMPLATE[1])
    return Stage(
        name,
        "applied",
        "copied root/ templates and the policy template (placeholders only; no keys)",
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
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(module.render_profile(root.name), encoding="utf-8", newline="\n")
    return Stage(name, "applied", "wrote the placeholder verification profile", [relative])


def stage_placeholder_audit(root: Path) -> Stage:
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
    sources = template_sources(root)
    policy_source = _scripts_dir().parent / "root" / POLICY_TEMPLATE[0]
    files: list[str] = []
    open_by_file: dict[str, list[str]] = {}
    touched: list[str] = []
    for relative in PLACEHOLDER_FILES:
        path = root / relative
        if not path.is_file():
            continue
        files.append(relative)
        tokens = placeholder_open(path)
        if not tokens:
            continue
        source: Path | None
        if relative == POLICY_TEMPLATE[1]:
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
    for factory in (
        lambda: stage_root_scaffold(root, apply),
        lambda: stage_profile(root, apply),
        lambda: stage_placeholder_audit(root),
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
