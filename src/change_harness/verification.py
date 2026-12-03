"""Verification profiles and cadence planning."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA = "change-harness/verification-profile/v0.1"
CADENCES = ("verify", "merge", "daily", "weekly")
RISKS = ("R0", "R1", "R2", "R3", "C0")
# `C0` is a ceiling value, not a loose label: a policy that files its
# enforcement core under C0 hands R3-class changes to a verification profile,
# and with R3 as the highest legal ceiling every one of them is refused with
# "risk R3 exceeds autonomy ceiling R2". The authority for a C0 change does not
# come from this ceiling anyway (`plan()` returns early with "C0 requires root
# approval"), so allowing it here widens what a profile may *declare*, not what
# it may approve.
CEILINGS = ("R0", "R1", "R2", "R3", "C0")
# The phases a profile can never hand to another job. Tests are the merge
# authority; if a profile could declare them externally satisfied, the report
# would pass with no test result at all. That is the one back door this field
# must not open, so it is refused at construction and at load time.
NEVER_EXTERNAL = frozenset({"tests"})


def _is_never_external(name: str) -> bool:
    """True when ``name`` designates the test phase under any spelling.

    An exact-set membership test is not enough: the schema's phase-name
    pattern encourages dotted names (``tests.unit``), and a profile that
    renames its test phase to one would otherwise slip past
    ``NEVER_EXTERNAL`` and hand the merge authority to another job. The
    comparison is therefore case-insensitive and matches the ``tests``
    prefix at a segment boundary (``tests``, ``tests.unit``, ``Tests.unit``),
    while leaving unrelated names such as ``tests_unit`` alone.
    """
    lowered = name.strip().lower()
    return lowered in NEVER_EXTERNAL or lowered.startswith("tests.")


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _names(value: object, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"{name} must be a list of names")
    return tuple(value)


@dataclass(frozen=True)
class Phase:
    name: str
    command: str
    timeout: int = 600
    junit: str | None = None

    def __post_init__(self) -> None:
        _text(self.name, "phase name")
        _text(self.command, "phase command")
        if isinstance(self.timeout, bool) or not isinstance(self.timeout, int) or self.timeout <= 0:
            raise ValueError("phase timeout must be a positive integer")
        if self.junit is not None:
            _text(self.junit, "phase junit")


@dataclass(frozen=True)
class VerificationProfile:
    project: str
    phases: dict[str, Phase]
    cadences: dict[str, tuple[str, ...]]
    risks: dict[str, tuple[str, ...]]
    capability: dict[str, bool]
    autonomy_ceiling: str
    # Required phases that a separate, pinned CI job covers instead of this
    # report. Empty by default: an undeclared profile keeps the strict
    # behaviour, so no existing caller is silently loosened.
    externally_satisfied: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text(self.project, "project")
        for phase in self.phases.values():
            if not isinstance(phase, Phase):
                raise ValueError("phases must contain Phase instances")
        for cadence, names in self.cadences.items():
            if cadence not in CADENCES:
                raise ValueError(f"unknown cadence: {cadence}")
            for name in names:
                if name not in self.phases:
                    raise ValueError(f"cadence {cadence} references unknown phase: {name}")
        for risk, names in self.risks.items():
            if risk not in RISKS:
                raise ValueError(f"unknown risk: {risk}")
            for name in names:
                if name not in self.phases:
                    raise ValueError(f"risk {risk} references unknown phase: {name}")
        if self.autonomy_ceiling not in CEILINGS:
            raise ValueError("autonomy_ceiling must be R0-R3 or C0")
        if not isinstance(self.externally_satisfied, tuple):
            raise ValueError("externally_satisfied must be a tuple of phase names")
        for name in self.externally_satisfied:
            if _is_never_external(name):
                raise ValueError(
                    f"phase {name!r} can never be externally satisfied: "
                    "tests are the merge authority"
                )
            if name not in self.phases:
                raise ValueError(
                    f"externally_satisfied references unknown phase: {name}"
                )
        # A risk whose *every* required phase is declared externally satisfied
        # has nothing left to check here: ``evaluate`` would compute an empty
        # authority set and ``passed: true`` with no evidence. Refuse that at
        # load time (r99, Bishop B1 on PR #556).
        #
        # An empty required list is NOT refused. ``ch bootstrap`` writes
        # ``risks.R0 = []`` for a project with no docs command, and #291's test
        # ``test_bootstrap_without_docs_phase_passes_doctor`` requires that
        # profile to load and pass. The hole is the combination -- no local
        # phase *and* a declaration that pretends one is covered elsewhere --
        # not an empty class on its own (Bishop B2 narrowed to what is real).
        external = set(self.externally_satisfied)
        for risk, names in self.risks.items():
            # ``names`` empty is a legitimate adopter shape (#291: a project
            # with no docs command bootstraps ``R0 = []``, and ``ch doctor``
            # must pass). It is only a hole when the *same* profile also
            # declares phases external: an empty class plus a delegation claim
            # is a profile contradicting itself, and ``evaluate`` then reports
            # ``passed: true`` for a risk that verified nothing.
            if not names and external:
                raise ValueError(
                    f"risk {risk} requires nothing while externally_satisfied "
                    f"is non-empty: an empty risk class cannot be delegated"
                )
            if names and not (set(names) - external):
                raise ValueError(
                    f"risk {risk} requires only externally_satisfied phases "
                    f"{sorted(set(names))}: nothing would be verified"
                )


_RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}


@dataclass(frozen=True)
class Plan:
    cadence: str
    risk: str
    selected: tuple[str, ...]
    required: tuple[str, ...]
    missing: tuple[str, ...]
    blocked: bool = False
    reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.missing and not self.blocked


@dataclass(frozen=True)
class PhaseResult:
    name: str
    passed: bool
    detail: str = ""


def load_profile(path: Path | str) -> VerificationProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if data.get("schema") != SCHEMA:
        raise ValueError("unexpected verification profile schema")
    phases = {}
    raw_phases = data.get("phases")
    if not isinstance(raw_phases, dict) or not raw_phases:
        raise ValueError("phases must be a non-empty object")
    for name, raw in raw_phases.items():
        if not isinstance(raw, dict):
            raise ValueError(f"phase {name} must be an object")
        phases[name] = Phase(
            name=name,
            command=raw.get("command", ""),
            timeout=raw.get("timeout", 600),
            junit=raw.get("junit"),
        )
    cadences = {}
    raw_cadences = data.get("cadences")
    if not isinstance(raw_cadences, dict):
        raise ValueError("cadences must be an object")
    expanded_cache: dict[str, tuple[str, ...]] = {}

    def expand_cadence(name: str, stack: tuple[str, ...] = ()) -> tuple[str, ...]:
        if name in expanded_cache:
            return expanded_cache[name]
        if name in stack:
            raise ValueError("cadence cycle: " + " -> ".join(stack + (name,)))
        if name not in raw_cadences:
            raise ValueError(f"cadence references unknown name: {name}")
        result: list[str] = []
        for item in _names(raw_cadences[name], f"cadence {name}"):
            if item in raw_cadences:
                result.extend(expand_cadence(item, stack + (name,)))
            elif item in raw_phases:
                result.append(item)
            else:
                raise ValueError(f"cadence {name} references unknown phase: {item}")
        expanded_cache[name] = tuple(dict.fromkeys(result))
        return expanded_cache[name]

    for cadence in raw_cadences:
        cadences[cadence] = expand_cadence(cadence)
    risks = {}
    raw_risks = data.get("risks")
    if not isinstance(raw_risks, dict):
        raise ValueError("risks must be an object")
    for risk, names in raw_risks.items():
        risks[risk] = _names(names, f"risk {risk}")
    capability = data.get("capability", {})
    if not isinstance(capability, dict) or not all(isinstance(v, bool) for v in capability.values()):
        raise ValueError("capability must be a boolean object")
    externally_satisfied = _names(
        data.get("externally_satisfied", []), "externally_satisfied"
    )
    if len(set(externally_satisfied)) != len(externally_satisfied):
        raise ValueError("externally_satisfied must not repeat a phase name")
    return VerificationProfile(
        project=data.get("project", ""),
        phases=phases,
        cadences=cadences,
        risks=risks,
        capability=capability,
        autonomy_ceiling=data.get("autonomy_ceiling", ""),
        externally_satisfied=externally_satisfied,
    )


def plan(profile: VerificationProfile, cadence: str, risk: str) -> Plan:
    if cadence not in profile.cadences:
        raise ValueError(f"cadence is not defined: {cadence}")
    selected = profile.cadences[cadence]
    if risk == "C0":
        # C0 is an unconditional root escalation. It never depends on a
        # profile-defined phase set, so it is resolved before the risks lookup;
        # no phase result can satisfy a C0 change.
        return Plan(cadence, risk, selected, (), (), True, "C0 requires root approval")
    if risk not in profile.risks:
        if risk == "C0":
            # A policy that classifies paths as C0 makes C0 reachable; a
            # profile that never declared it must not crash the run. The
            # escalation is unconditional, so the plan is blocked with the
            # same reason as the early return above.
            return Plan(cadence, risk, selected, (), (), True, "C0 requires root approval")
        raise ValueError(f"risk is not defined: {risk}")
    required = profile.risks[risk]
    missing = tuple(name for name in required if name not in selected)
    if _RISK_RANK[risk] > _RISK_RANK[profile.autonomy_ceiling]:
        return Plan(
            cadence,
            risk,
            selected,
            required,
            missing,
            True,
            f"risk {risk} exceeds autonomy ceiling {profile.autonomy_ceiling}",
        )
    return Plan(cadence=cadence, risk=risk, selected=selected, required=required, missing=missing)


def evaluate(profile: VerificationProfile, plan_value: Plan, results: dict[str, PhaseResult]) -> dict[str, Any]:
    """Evaluate phase results against the risk-required phases.

    A phase is optional for a risk when the risk does not require it: an
    optional phase that did not run is recorded in ``optional_not_run`` and
    does not fail the report. Optionality never excuses a failure. If an
    optional phase ran and failed, the report fails and the phase is listed in
    ``failed`` exactly like a required phase, so a broken phase that the
    cadence selected can never produce ``passed: true``. ``optional_failed``
    is kept in the report for schema compatibility and is always empty: failed
    phases are reported only in ``failed``. R0 and R2/R3 keep their own
    required-phase sets.

    ``externally_satisfied`` (default: empty) names required phases that a
    separate pinned CI job covers, so this report does not demand a result for
    them. It excuses a *missing* result only: a declared phase that arrives
    with a failed result still fails the report, and the declaration never
    lifts ``blocked`` (the autonomy ceiling). ``tests`` cannot appear here; the
    profile refuses to load it.
    """

    external = set(profile.externally_satisfied)
    required = set(plan_value.required)
    satisfied_elsewhere = tuple(sorted(required & external))
    required_here = required - external
    missing = [name for name in plan_value.missing if name not in external]
    failed: list[str] = []
    optional_not_run: list[str] = []
    for name in plan_value.selected:
        result = results.get(name)
        if name not in required:
            if result is None:
                optional_not_run.append(name)
            elif not result.passed:
                failed.append(name)
            continue
        if result is None:
            if name not in required_here:
                continue
            missing.append(name)
        elif not result.passed:
            failed.append(name)
    missing = sorted(set(missing))
    failed = sorted(set(failed))
    optional_not_run = sorted(set(optional_not_run))
    return {
        "schema": "change-harness/verification-report/v0.1",
        "project": profile.project,
        "cadence": plan_value.cadence,
        "risk": plan_value.risk,
        "required": list(plan_value.required),
        "selected": list(plan_value.selected),
        "missing": missing,
        "externally_satisfied": list(satisfied_elsewhere),
        "failed": failed,
        "optional_failed": [],
        "optional_not_run": optional_not_run,
        "blocked": plan_value.blocked,
        "reason": plan_value.reason,
        "passed": not missing and not failed and not plan_value.blocked,
        "autonomy_ceiling": profile.autonomy_ceiling,
        "authorizes_merge": False,
    }
