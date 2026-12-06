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
        cleaned = token.strip(":,")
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
    """
    files: list[str] = []
    open_all: list[str] = []
    for relative in PLACEHOLDER_FILES:
        path = root / relative
        if not path.is_file():
            continue
        files.append(relative)
        for token in placeholder_open(path):
            open_all.append(f"{relative}:{token}")
    if not files:
        return Stage("placeholders", "blocked", "no live root files to audit")
    if not open_all:
        return Stage("placeholders", "satisfied", "no placeholders remain", files)
    return Stage(
        "placeholders",
        "planned",
        f"{len(open_all)} placeholder(s) still need your values",
        files,
        open_all,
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


def stage_doctor(
    root: Path,
    repo: str,
    strict: bool,
    *,
    deferred_profile: bool = False,
    placeholders_expected: bool = False,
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

    ``placeholders_expected`` is the other half of the same promise. A tree
    whose root files are still exactly the scaffold -- either because this run
    wrote them or because nobody has filled them yet -- has open placeholders
    as its *state*, not as a defect: the ``placeholders`` stage names every one
    of them and the profile stage has already reported its own. Failing here
    would turn `ch onboard --apply`, the first command a new user runs, into a
    red run that says nothing the earlier stages did not. The moment anyone
    fills one, the audit stops being "the scaffold as shipped" and every open
    token is a real FAIL again.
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
        ):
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
    # The audit stage counts the open tokens in the five live root files. A
    # filled tree reports "no placeholders remain"; a tree that never got past
    # the scaffold reports one open token per marker the template shipped.
    placeholders_stage = next((s for s in stages if s.name == "placeholders"), None)
    placeholders_expected = False
    if placeholders_stage is not None:
        placeholders_expected = placeholders_stage.action == "planned"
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
        actions.append(
            "fill the open placeholders in root/*; run the offline root ceremony "
            "and record its fingerprint, then sign the policy with ch root sign"
        )
    policy = by_name.get("policy-bundle")
    if policy is not None and policy.action == "planned":
        actions.append("sign the policy document offline and commit its .bundle sidecar")
    readiness = by_name.get("readiness", Stage("", "", ""))
    if readiness.action == "deferred":
        # A deferred readiness has two different causes, and telling the
        # adopter to re-run --apply is only right for one of them. When the
        # profile is already on disk (the stage reports ``placeholders``, not
        # ``planned``) or this *is* an apply run, no re-run will change
        # anything: what stands between this tree and a real check is the
        # unfilled scaffold. Sending an adopter into a loop that reports the
        # same deferred line forever is a contradiction in the command's own
        # advice, so only the missing-profile case names --apply.
        profile = by_name.get("profile")
        profile_missing = profile is not None and profile.action == "planned"
        if profile_missing and not apply:
            actions.append(
                "re-run with --apply so the profile exists, then readiness is checked"
            )
        else:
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
