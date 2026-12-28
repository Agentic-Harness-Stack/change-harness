"""Policy classification for shadow evaluation.

A policy is either a full legacy policy (``change-harness/policy/v0.1``) or an
adopter overlay (``change-harness/policy-overlay/v0.1``) that ``extends`` one
or more base policies. Overlays are additive for safety-critical fields:
``c0``, ``protected_paths`` and ``truth_paths`` can only add C0 paths, never
remove or demote a universal C0 rule. Unknown paths still fall through to the
policy's ``default_risk``, which is ``C0`` in the universal default policy.

The merge is a **monotone meet** (ADR 0034 §4, closing ADR 0030's "Known gap"):
an overlay may not lower ``default_risk`` (``_TIGHTEN_ONLY_FIELDS`` takes the
stricter of base and overlay) and may not delete or demote a ``c0`` entry its
base declared (``_ADDITIVE_LIST_FIELDS`` merges additively). Those two
invariants are what let ADR 0034 refuse the "consumer downgrades ``.github/``"
path: a consumer that can author its own overlay still cannot author a floor.
``tests/test_pin_line_policy.py`` mutation-tests both branches.
"""

from __future__ import annotations

import copy
import fnmatch
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import resources
from ..evidence.canonical import digest

RISK_ORDER = ("r3", "r2", "r1", "r0")
RISK_LABELS = {"r3": "R3", "r2": "R2", "r1": "R1", "r0": "R0"}
RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}
RANK_TO_RISK = {rank: risk for risk, rank in RISK_RANK.items()}

POLICY_SCHEMA = "change-harness/policy/v0.1"
OVERLAY_SCHEMA = "change-harness/policy-overlay/v0.1"
SUPPORTED_SCHEMAS = {POLICY_SCHEMA, OVERLAY_SCHEMA}


def _resource_anchor() -> Path:
    """A path at the historical flat-module depth for data-root resolution.

    ``resources.module_root`` assumes a top-level module under
    ``src/change_harness``. This module is one directory deeper in the
    ``policy`` package, so pass a synthetic historical path to keep checkout,
    installed-share, and frozen lookup semantics unchanged.
    """

    return Path(__file__).resolve().parents[1] / "policy.py"


def _builtin_policy_dir() -> Path:
    """Resolve the shipped policy directory in checkout, install, or freeze."""

    anchor = _resource_anchor()
    found, _tried = resources.locate_dir(
        "policies", module_file=anchor, marker="default.policy.json"
    )
    if found is not None:
        return found
    # Preserve the previous failure mode when no payload is present: callers
    # then report the missing policy by name instead of a resolver error.
    return resources.module_root(anchor) / "policies"


BUILTIN_POLICY_DIR = _builtin_policy_dir()

_ADDITIVE_LIST_FIELDS = {
    "c0",
    "protected_paths",
    "truth_paths",
    "r0",
    "r1",
    "r2",
    "r3",
    "source_paths",
    "test_paths",
    "dependency_paths",
}
# Top-level scalars `_path_risk` reads after the overrides. Each names a path
# family (``test_risk`` for `test_paths`, ``source_risk`` for `source_paths`),
# so lowering one lowers every path the base filed under that family.
_TOP_LEVEL_RISK_FIELDS = ("test_risk", "source_risk")
_DEFAULT_FLOOR = "C0"
_PACKAGE_LIST_FIELDS = (
    "roots",
    "source_globs",
    "test_globs",
    "build_config_globs",
    "dependency_globs",
)
_PACKAGE_RISK_FIELDS = (
    "source_risk",
    "test_risk",
    "build_config_risk",
    "dependency_risk",
    "unknown_risk",
)


class PolicyError(RuntimeError):
    pass


def _read_document(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict):
        raise PolicyError(f"policy must be a JSON object: {path}")
    schema = document.get("schema")
    if schema not in SUPPORTED_SCHEMAS:
        raise PolicyError("unexpected policy schema")
    return document


def _builtin_policy_name(value: str) -> str | None:
    """The built-in policy ``value`` names, if it names one.

    A bare name (``default``, ``universal``, ``default.policy.json``) is the
    harness's own policy, and only the harness may define it. A path
    (``./default``, ``policies/default``, ``../x/default``) is a relative
    reference and is resolved against the overlay's directory.
    """

    name = value[:-len(".json")] if value.endswith(".json") else value
    if name.endswith(".policy"):
        name = name[:-len(".policy")]
    if any(separator in name for separator in ("/", "\\")):
        return None
    return name


def _builtin_policy_path(
    name: str, builtin_dir: Path | None = None
) -> Path | None:
    directory = builtin_dir if builtin_dir is not None else BUILTIN_POLICY_DIR
    for option in (
        directory / f"{name}.policy.json",
        directory / f"{name}.json",
    ):
        if option.is_file():
            return option.resolve()
    return None


def _resolve_extends(
    value: str, current_dir: Path, builtin_dir: Path | None = None
) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise PolicyError("policy extends entries must be non-empty strings")
    candidate = Path(value)
    if candidate.is_absolute():
        candidates = [candidate]
    else:
        # A bare built-in name is answered by the built-in policy before the
        # overlay's own directory is considered. Resolving it locally first let
        # an overlay ship a sibling ``default.policy.json`` and silently
        # replace the floor it extends - with an empty ``c0`` that turned
        # ``.github/**`` into whatever the sibling said (#ADR 0030).
        builtin_name = _builtin_policy_name(value)
        if builtin_name is not None:
            builtin = _builtin_policy_path(builtin_name, builtin_dir)
            if builtin is not None:
                return builtin
        directory = builtin_dir if builtin_dir is not None else BUILTIN_POLICY_DIR
        candidates = [
            current_dir / value,
            Path.cwd() / value,
            directory / value,
        ]
        if not value.endswith(".json"):
            candidates.extend(
                [
                    current_dir / f"{value}.policy.json",
                    Path.cwd() / f"{value}.policy.json",
                    directory / f"{value}.policy.json",
                ]
            )
    for option in candidates:
        if option.is_file():
            return option.resolve()
    raise PolicyError(f"policy extends target not found: {value}")


def _merge_unique(base: list[Any], overlay: list[Any]) -> list[Any]:
    merged: list[Any] = []
    for item in [*base, *overlay]:
        if item not in merged:
            merged.append(item)
    return merged


def _validate_string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PolicyError(f"policy field {field} must be a list of strings")
    return list(value)


def _validate_risk(value: Any, field: str) -> str:
    if not isinstance(value, str) or value not in RISK_RANK:
        raise PolicyError(f"policy field {field} must be one of {sorted(RISK_RANK)}")
    return value


_TIGHTEN_ONLY_FIELDS = frozenset({"default_risk", "risk_ceiling", "autonomy"})


def _strictest_risk(base: Any, overlay: Any, field: str) -> str:
    """Higher-ranked of two risk labels.

    Used where the overlay may not loosen at all: `default_risk` is the only
    backstop for paths the policy has never heard of, so lowering it turns every
    unknown path into R0 and the C0 gate stops applying.
    """
    base_risk = _validate_risk(base, field) if base is not None else None
    overlay_risk = _validate_risk(overlay, field)
    if base_risk is None:
        return overlay_risk
    if RISK_RANK[overlay_risk] > RISK_RANK[base_risk]:
        return overlay_risk
    return base_risk


def _tightest_ceiling(base: Any, overlay: Any, field: str) -> str:
    """Stricter of two ceilings; ``risk_ceiling`` is a cap that only tightens.

    A ceiling bounds the risk a change may reach, so its strictness follows
    ``RISK_RANK`` directly: R0 (rank 0) admits least and is tightest, R3
    admits R0-R3, C0 admits any single-tier change. Lowering the ceiling
    raises the bar; raising it (or writing R3 over a tighter cap) loosens it
    and is refused, leaving the base value in place.
    """
    overlay_risk = _validate_risk(overlay, field)
    if base is None:
        return overlay_risk
    base_risk = _validate_risk(base, field)
    if RISK_RANK[overlay_risk] <= RISK_RANK[base_risk]:
        return overlay_risk
    return base_risk


def _declared_demotions(document: dict[str, Any]) -> set[str]:
    """Field keys the overlay explicitly says it is lowering.

    A demotion is a considered exception, so it has to be written where a
    reviewer will see it rather than hidden inside an ordinary field.
    """
    raw = document.get("demotions", [])
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise PolicyError("policy field demotions must be a list of field names")
    return set(raw)


def _overlay_risk(
    base: Any, overlay: Any, field: str, *, demotions: set[str], key: str
) -> str:
    """Risk for a field that may be lowered, but only when declared.

    Undeclared demotions take the stricter value, so silence tightens rather than
    loosens - the same outcome as before, with the exception spelled out.
    """
    base_risk = _validate_risk(base, field) if base is not None else None
    overlay_risk = _validate_risk(overlay, field)
    if base_risk is None or RISK_RANK[overlay_risk] >= RISK_RANK[base_risk]:
        return overlay_risk
    if key in demotions:
        return overlay_risk
    return base_risk


def _merge_packages(
    base: Any, overlay: Any, demotions: set[str] | None = None
) -> dict[str, Any]:
    if base is None:
        merged: dict[str, Any] = {}
    elif isinstance(base, dict):
        merged = copy.deepcopy(base)
    else:
        raise PolicyError("policy field packages must be an object")
    if not isinstance(overlay, dict):
        raise PolicyError("policy field packages must be an object")
    demotions = demotions or set()
    for key, value in overlay.items():
        if key in _PACKAGE_LIST_FIELDS:
            current = merged.get(key, [])
            current = _validate_string_list(current, f"packages.{key}")
            value = _validate_string_list(value, f"packages.{key}")
            merged[key] = _merge_unique(current, value)
        elif key in _PACKAGE_RISK_FIELDS:
            merged[key] = _overlay_risk(
                merged.get(key),
                value,
                f"packages.{key}",
                demotions=demotions,
                key=f"packages.{key}",
            )
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _validate_packages_shape(packages: Any) -> dict[str, Any]:
    """Validate every schema-declared ``packages`` subfield on the plain path.

    ``_merge_packages`` checks field *values* only inside the loop over the
    overlay's keys. The plain-policy path used to call
    ``_merge_packages(packages, {})``: the empty overlay validated no value at
    all. A scalar ``roots`` or a misspelled ``source_risk: "c0"`` therefore
    loaded cleanly, and ``_package_risk`` silently fell back to its hard-coded
    R2/R1/C0, demoting a path the author had marked C0. The extended path
    validated those same fields, so the two paths disagreed on the very same
    document.

    Run each declared subfield through the same validators the merge path uses,
    without merging (no de-dup, no demotion floor), so a plain policy's values
    are preserved exactly as written while the loader fails closed on a
    malformed shape. Unknown subfields are passed through, matching
    ``_merge_packages``'s handling of keys it does not recognise.
    """
    if not isinstance(packages, dict):
        raise PolicyError("policy field packages must be an object")
    for key in _PACKAGE_LIST_FIELDS:
        if key in packages:
            _validate_string_list(packages[key], f"packages.{key}")
    for key in _PACKAGE_RISK_FIELDS:
        if key in packages:
            _validate_risk(packages[key], f"packages.{key}")
    return packages


def _floor_risk(path: str, base: dict[str, Any]) -> str | None:
    """What ``path`` is under ``base`` before this overlay touches it.

    A path the base does not name falls through to ``default_risk``, and that
    fallback is a *floor*: an overlay override may not go below it without a
    declared ``demotions`` entry. Dropping the fallback here (letting the
    caller decide) is not neutral - it turns "the policy never said" into
    "anything is allowed", which is the fail-open direction.

    This is the counterfactual the old rule was missing: an override is only a
    *definition* if the base had nothing to say about the path. When the base
    already filed it (through `test_paths`/`source_paths`/tier lists) or left
    it to ``default_risk``, an override below that is a demotion.

    ``packages`` is skipped on purpose (see ``_path_risk``), and the package
    classifier's own hard-coded fallbacks (source=R2, test=R1) are folded in
    here so a path the base files as R2 via ``packages.roots`` cannot be
    lowered by an override that the fallback, not a policy field, protects.
    """
    risk = _path_risk(path, base, via_packages=False, via_overrides=False)
    if risk is None:
        from_package = _package_risk_default(path, base)
        if from_package is not None:
            return from_package
        return str(base.get("default_risk", _DEFAULT_FLOOR))
    return risk


def _package_risk_default(path: str, policy: dict[str, Any]) -> str | None:
    """Package-category risk using the classifier's own fallbacks.

    ``_package_risk`` returns ``packages.get(risk_key, fallback)``; a base that
    lists ``source_globs`` but never writes ``source_risk`` still classifies at
    R2. Reading that fallback here keeps the counterfactual honest.
    """
    packages = policy.get("packages")
    if not isinstance(packages, dict):
        return None
    roots = packages.get("roots") or []
    if not isinstance(roots, (list, tuple)):
        return None
    for root in roots:
        if not isinstance(root, str) or not root:
            continue
        root = root.rstrip("/")
        if not _glob_match(path, f"{root}/**"):
            continue
        categories = (
            ("dependency_globs", "dependency_risk", "C0"),
            ("build_config_globs", "build_config_risk", "R2"),
            ("test_globs", "test_risk", "R1"),
            ("source_globs", "source_risk", "R2"),
        )
        for glob_key, risk_key, fallback in categories:
            globs = packages.get(glob_key) or []
            if not isinstance(globs, (list, tuple)):
                continue
            for glob in globs:
                if not isinstance(glob, str):
                    continue
                if _glob_match(path, f"{root}/{glob.lstrip('/')}"):
                    risk = packages.get(risk_key, fallback)
                    if isinstance(risk, str) and risk in RISK_RANK:
                        return risk
                    return fallback
        return None
    return None


def _lowered(before: str, after: str) -> bool:
    """True when ``after`` is a real loosening of ``before``.

    A ``C0`` entry is the strictest thing a path can be, so anything below
    it is a demotion - including for entries the base files through its
    tier lists, which the floor probe measures with `_floor_risk`.
    """
    if before == after:
        return False
    return RISK_RANK[after] < RISK_RANK[before]


def _probe_is_unbounded(pattern: str) -> bool:
    """True for a pattern whose first segment is a wildcard (e.g. ``"**"``)."""
    return pattern.lstrip("/").startswith("*")


def _probe_paths(pattern: str) -> list[str]:
    """Concrete paths a glob like ``pattern`` could cover, for the probe.

    A glob is classified by what it covers, never by its own literal spelling:
    the base does not file the string ``"**"``, but it does file ``src/app.py``
    at R2, and that is what ``{"**": "R0"}`` would lower.
    """
    if not isinstance(pattern, str) or not pattern:
        return []
    bare = pattern.lstrip("/")
    if not any(marker in bare for marker in "*?"):
        return [bare]
    probe = re.sub(r"\*\*?|\?", "probe", bare)
    probe = probe.strip("/").replace("//", "/")
    if not probe:
        return []
    # A leading wildcard has no fixed first segment, so the glob covers every
    # top-level family; probe each so `{"**": "R0"}` cannot hide a hit on
    # `src/**`. A wildcard that starts after a segment is covered by the single
    # representative.
    if bare.startswith("*") and not probe.startswith("probe/"):
        families = ("src", "test", "docs", "packages", "lib", "app", "pkg")
        expanded = [f"{family}/{probe}" for family in families]
        return [*expanded, probe]
    return [probe]


def _base_named_paths(policy: dict[str, Any]) -> list[str]:
    """Patterns the base files, widened to concrete probes, for cross-pattern checks.

    ``tests/**`` is what the base says, so the probe is ``tests/probe``: a
    concrete path the glob describes. Globs are expanded, not dropped.
    """
    named: list[str] = []
    for key in ("source_paths", "test_paths", "dependency_paths") + RISK_ORDER:
        value = policy.get(key) or []
        if isinstance(value, (list, tuple)):
            named.extend(
                str(item) for item in value if isinstance(item, str) and item
            )
    expanded: list[str] = []
    for pattern in named:
        expanded.extend(_probe_paths(pattern))
    seen: set[str] = set()
    unique: list[str] = []
    for path in expanded:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def _overlay_override_risk(
    path: str,
    base: dict[str, Any],
    overlay: str,
    demotions: set[str],
    key: str,
) -> str:
    """Risk for one ``risk_overrides`` entry, demotion-guarded.

    Two cases, decided by whether the base already names this exact pattern:

    * The base sets it: its value is the floor. A lower overlay value is a
      demotion and needs ``key`` in ``demotions``; nothing else (a wider glob,
      a sample path) may be used to argue it down.
    * The base does not: fall back to what the base would say about the paths
      the pattern covers. A value below that is a demotion.

    An *empty* base is the multi-layer case (see below), not a policy that
    says nothing, so it takes the overlay's value as-is.
    """
    overlay_risk = _validate_risk(overlay, f"risk_overrides[{path!r}]")
    exact = (base.get("risk_overrides") or {}).get(path)
    if isinstance(exact, str) and exact in RISK_RANK:
        if not _lowered(exact, overlay_risk) or key in demotions:
            return overlay_risk
        return exact

    # `_merge_policy({}, fully_merged_document)` is how multi-layer `extends`
    # folds an already-merged child into its parent. The empty mapping is not a
    # policy: it names nothing, so it says nothing, and its ``default_risk``
    # fallback must not invent authority over entries that were already settled
    # one layer down. Without this, every override inherited through a chain
    # would be re-floored at C0 (the entry names its own value; the base is
    # silent), i.e. an overlay tree could never loosen anything at all.
    if not base:
        return overlay_risk

    floors: list[str] = []
    for sample in _probe_paths(path):
        floor = _floor_risk(sample, base)
        if floor is not None and _lowered(floor, overlay_risk):
            floors.append(floor)
    if not floors or key in demotions:
        return overlay_risk
    # A no-domain glob (`"**"`) is settled by the cross-pattern pass in
    # `_merge_policy`, which sees every path the base files.
    if _probe_is_unbounded(path):
        return overlay_risk
    sane = [item for item in floors if item != "C0"]
    if sane:
        return max(sane, key=lambda item: RISK_RANK[item])
    # Every lowering floor is C0. Two ways a probe reaches C0: the base
    # *lists* it (a ``c0`` glob or a c0 tier entry, which `_path_risk`
    # reports as ``"C0"``), or the base leaves it unnamed and the
    # ``default_risk`` fallback kicks in. Only a *listed* C0 is a real
    # statement about the path that an override must not silently exempt --
    # base ``c0: ["root/**"]`` plus overlay ``risk_overrides:
    # {"root/pin.json": "R0"}`` has to stay C0. The ``default_risk``
    # fallback is not such a statement: an override cannot itself produce
    # C0 (overrides are R0-R3 only), so a raise above the default is not a
    # loosening and must pass. Without this split, a base whose
    # ``default_risk`` is C0 (the shipped default) rejected every override,
    # including a strict one like R3. A declared ``demotions`` entry remains
    # the reviewed way down for a genuinely listed C0 path.
    if any(_path_risk(sample, base, via_overrides=False) == "C0" for sample in _probe_paths(path)):
        return "C0"
    return overlay_risk


def _merge_policy(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    demotions = _declared_demotions(overlay)
    # The demotion check must ask "what did the base say *before* this overlay
    # touched anything, including its own risk_overrides", so give it a frozen
    # pre-merge copy rather than the dict we are about to write into.
    floor_view = copy.deepcopy(base)
    for key, value in overlay.items():
        if key in {"schema", "extends"}:
            continue
        if key in _ADDITIVE_LIST_FIELDS:
            current = merged.get(key, [])
            current = _validate_string_list(current, key)
            value = _validate_string_list(value, key)
            merged[key] = _merge_unique(current, value)
        elif key == "risk_overrides":
            if not isinstance(value, dict):
                raise PolicyError("policy field risk_overrides must be an object")
            current = merged.get("risk_overrides", {})
            if not isinstance(current, dict):
                raise PolicyError("policy field risk_overrides must be an object")
            overrides = copy.deepcopy(current)
            for pattern, risk in value.items():
                if not isinstance(pattern, str) or not pattern:
                    raise PolicyError("risk_overrides keys must be path patterns")
                overrides[pattern] = _overlay_override_risk(
                    pattern,
                    floor_view,
                    risk,
                    demotions,
                    key=f"risk_overrides[{pattern}]",
                )
            # The per-pattern check cannot see across two patterns (a new
            # `"**": "R0"` beside a new `"src/**": "R3"` looks fine one at a
            # time). Re-check the merged result against every path the base
            # files and hold each lowering overlay pattern at the LOWEST floor
            # it would drop a base path to: holding at the highest would leave
            # the R1/R2 families lowered, holding at the lowest cannot make any
            # base path stricter than it already was.
            holds: dict[str, str] = {}
            for sample in _base_named_paths(floor_view):
                applied = _risk_override(sample, {"risk_overrides": overrides})
                if applied is None:
                    continue
                floor = _floor_risk(sample, floor_view)
                if floor is None or not _lowered(floor, applied):
                    continue
                for pat, risk in value.items():
                    if not isinstance(pat, str) or not _glob_match(sample, pat):
                        continue
                    # A pattern the base already sets is governed by the exact-
                    # entry rule above; re-holding it here against a wider,
                    # unrelated family would loosen that deliberate C0.
                    if pat in (base.get("risk_overrides") or {}):
                        continue
                    if f"risk_overrides[{pat}]" in demotions:
                        continue
                    if not isinstance(risk, str) or not _lowered(floor, risk):
                        continue
                    prior = holds.get(pat)
                    if prior is None or RISK_RANK[floor] < RISK_RANK[prior]:
                        holds[pat] = floor
            for pat, floor in holds.items():
                overrides[pat] = floor
            merged["risk_overrides"] = overrides
        elif key == "packages":
            merged["packages"] = _merge_packages(
                merged.get("packages"), value, demotions
            )
        elif key == "risk_ceiling":
            # audit.py tests `risk > risk_ceiling`, and `risk` is an R0..R3
            # label, so the ceiling's authority is per-R-tier: R3 (the loosest)
            # admits everything and is the neutral ceiling. A ceiling only
            # "switches the check off" when it is R3, so only tightening below
            # R3 is meaningful; R3 is where a no-op ceiling stays.
            merged[key] = _tightest_ceiling(merged.get(key), value, key)
        elif key in _TOP_LEVEL_RISK_FIELDS:
            # `_path_risk` reads these after the overrides, so they lower every
            # path the base filed under the matching `*_paths` family.
            merged[key] = _overlay_risk(
                merged.get(key), value, key, demotions=demotions, key=key
            )
        elif key in _TIGHTEN_ONLY_FIELDS:
            merged[key] = (
                _strictest_risk(merged.get(key), value, key)
                if key == "default_risk"
                else copy.deepcopy(value)
            )
        else:
            merged[key] = copy.deepcopy(value)
    return merged


C0_PROFILES = ("single-owner", "multi-custodian")
C0_PROFILE_ALIASES = {
    "minimal": "single-owner",
    "threshold": "multi-custodian",
}


def normalize_c0_profile(value: Any) -> str:
    """Return the canonical C0 approval profile name; legacy names are aliases."""

    if not isinstance(value, str) or not value.strip():
        raise PolicyError("policy field c0_profile must be a non-empty string")
    profile = C0_PROFILE_ALIASES.get(value, value)
    if profile not in C0_PROFILES:
        raise PolicyError(
            "policy field c0_profile must be one of: "
            f"{', '.join(C0_PROFILES)} (legacy aliases: minimal, threshold)"
        )
    return profile


def load_policy(
    path: Path | str,
    _seen: frozenset[Path] | None = None,
    *,
    builtin_dir: Path | None = None,
) -> dict[str, Any]:
    resolved = Path(path).resolve()
    seen = _seen or frozenset()
    if resolved in seen:
        raise PolicyError(f"policy extends cycle at {resolved}")

    document = _read_document(resolved)
    extends = document.get("extends")
    schema = document.get("schema")

    if extends is not None:
        if isinstance(extends, str):
            targets = [extends]
        elif isinstance(extends, list) and all(isinstance(item, str) for item in extends):
            targets = list(extends)
        else:
            raise PolicyError("policy extends must be a string or a list of strings")
        if not targets:
            raise PolicyError("policy extends must not be empty")

        base: dict[str, Any] = {}
        next_seen = seen | {resolved}
        for target in targets:
            base_path = _resolve_extends(target, resolved.parent, builtin_dir)
            base = _merge_policy(
                base, load_policy(base_path, next_seen, builtin_dir=builtin_dir)
            )

        overlay = dict(document)
        overlay.pop("extends", None)
        policy = _merge_policy(base, overlay)
        policy["schema"] = POLICY_SCHEMA
    else:
        if schema == OVERLAY_SCHEMA:
            raise PolicyError("an overlay policy must declare extends")
        policy = document

    for key in ("c0", "r3", "r2", "r1", "r0", "default_risk"):
        if key not in policy:
            raise PolicyError(f"policy missing {key}")

    # Universal C0 is add-only: protected and truth paths are folded into C0.
    c0 = _validate_string_list(policy.get("c0", []), "c0")
    protected = _validate_string_list(policy.get("protected_paths", []), "protected_paths")
    truth = _validate_string_list(policy.get("truth_paths", []), "truth_paths")
    policy["c0"] = _merge_unique(c0, [*protected, *truth])

    overrides = policy.get("risk_overrides")
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise PolicyError("policy field risk_overrides must be an object")
        for pattern, risk in overrides.items():
            if not isinstance(pattern, str) or not pattern:
                raise PolicyError("risk_overrides keys must be path patterns")
            _validate_risk(risk, f"risk_overrides[{pattern!r}]")

    for key in ("source_risk", "test_risk"):
        if key in policy:
            _validate_risk(policy[key], key)

    # R36: ``packages`` on the plain path was only passed through
    # ``_merge_packages(packages, {})``, whose value validation lives in the
    # overlay-key loop and so never ran. Validate every declared subfield here,
    # the same way the extends path does, so a malformed C0 package risk cannot
    # silently demote to the classifier's R2/R1 fallback.
    if "packages" in policy:
        _validate_packages_shape(policy["packages"])

    if "c0_delegation" in policy:
        raise PolicyError(
            "policy field c0_delegation is forbidden; use per-change c0_approval"
        )

    if "c0_profile" in policy:
        policy["c0_profile"] = normalize_c0_profile(policy.get("c0_profile"))

    if "c0_approval" in policy:
        config = policy.get("c0_approval")
        if not isinstance(config, dict):
            raise PolicyError("policy field c0_approval must be an object")
        for name in ("root_threshold", "seat_threshold"):
            value = config.get(name)
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 2
            ):
                raise PolicyError(
                    f"c0_approval {name} must be an integer >= 2"
                )

    return policy


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def _match(path: str, pattern: str) -> bool:
    if pattern.startswith("/"):
        anchored = pattern[1:]
        if anchored.endswith("/**"):
            return _under(path, anchored[:-3])
        return path == anchored or _under(path, anchored)
    if pattern.endswith("/**"):
        return _under(path, pattern[:-3])
    if pattern.startswith("**/"):
        rest = pattern[3:]
        if "/" not in rest:
            return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], rest)
        return fnmatch.fnmatchcase(path, rest) or path.endswith("/" + rest)
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    return fnmatch.fnmatchcase(path, pattern)


@lru_cache(maxsize=512)
def _glob_regex(pattern: str) -> re.Pattern[str]:
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(".*")
            index += 2
        elif pattern[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    return re.compile("^" + "".join(parts) + "$")


def _glob_match(path: str, pattern: str) -> bool:
    if not isinstance(pattern, str) or not pattern:
        return False
    if pattern.startswith("/"):
        pattern = pattern[1:]
    return _glob_regex(pattern).match(path) is not None


def _matches(path: str, patterns: list[str]) -> bool:
    return any(_match(path, pattern) for pattern in patterns)


def _matches_any(path: str, patterns: list[str]) -> bool:
    return any(_match(path, pattern) or _glob_match(path, pattern) for pattern in patterns)


def _c0_patterns(policy: dict[str, Any]) -> list[str]:
    patterns: list[str] = []
    for key in ("c0", "protected_paths", "truth_paths"):
        value = policy.get(key) or []
        if isinstance(value, (list, tuple)):
            patterns.extend(str(item) for item in value)
    return patterns


def _risk_override(path: str, policy: dict[str, Any]) -> str | None:
    overrides = policy.get("risk_overrides")
    if not isinstance(overrides, dict):
        return None
    matched = [
        risk
        for pattern, risk in overrides.items()
        if isinstance(risk, str) and risk in RISK_RANK and _glob_match(path, pattern)
    ]
    if not matched:
        return None
    return max(matched, key=lambda item: RISK_RANK[item])


def _package_risk(path: str, policy: dict[str, Any]) -> str | None:
    packages = policy.get("packages")
    if not isinstance(packages, dict):
        return None
    roots = packages.get("roots") or []
    if not isinstance(roots, (list, tuple)):
        return None
    for root in roots:
        if not isinstance(root, str) or not root:
            continue
        root = root.rstrip("/")
        if not _glob_match(path, f"{root}/**"):
            continue
        categories = (
            ("dependency_globs", "dependency_risk", "C0"),
            ("build_config_globs", "build_config_risk", "R2"),
            ("test_globs", "test_risk", "R1"),
            ("source_globs", "source_risk", "R2"),
        )
        for glob_key, risk_key, fallback in categories:
            globs = packages.get(glob_key) or []
            if not isinstance(globs, (list, tuple)):
                continue
            for glob in globs:
                if not isinstance(glob, str):
                    continue
                if _glob_match(path, f"{root}/{glob.lstrip('/')}"):
                    risk = packages.get(risk_key, fallback)
                    if isinstance(risk, str) and risk in RISK_RANK:
                        return risk
                    return fallback
        # Inside a package but not a known source/test/config file. Fall through
        # so docs stay R0 and other unknown files use the fail-closed default.
        return None
    return None


def _path_risk(
    path: str,
    policy: dict[str, Any],
    *,
    via_packages: bool = True,
    via_overrides: bool = True,
) -> str | None:
    """Risk the policy assigns ``path``, or ``None`` if nothing names it.

    ``via_overrides=False`` skips ``risk_overrides`` itself (the floor probe
    must measure what the policy says without the entry under test).
    ``via_packages=False`` skips the ``packages`` stage. `_floor_risk` needs
    that: a new override is merged *before* the overlay's own ``packages``
    block, so the base's counterfactual must not let the overlay's package
    roots decide what the base would have said.
    """
    if _matches(path, _c0_patterns(policy)):
        return "C0"

    if via_overrides:
        override = _risk_override(path, policy)
        if override is not None:
            return override

    if via_packages:
        package_risk = _package_risk(path, policy)
        if package_risk is not None:
            return package_risk

    source_paths = policy.get("source_paths") or []
    if isinstance(source_paths, (list, tuple)) and _matches_any(
        path, [str(item) for item in source_paths]
    ):
        return str(policy.get("source_risk", "R2"))

    test_paths = policy.get("test_paths") or []
    if isinstance(test_paths, (list, tuple)) and _matches_any(
        path, [str(item) for item in test_paths]
    ):
        return str(policy.get("test_risk", "R1"))

    for key in RISK_ORDER:
        patterns = policy.get(key) or []
        if isinstance(patterns, (list, tuple)) and _matches(
            path, [str(item) for item in patterns]
        ):
            return RISK_LABELS[key]
    return None


def normalize_paths(paths: list[str]) -> list[str]:
    normalized = []
    for path in paths:
        value = path.replace("\\", "/")
        while value.startswith("./"):
            value = value[2:]
        normalized.append(value)
    return normalized


def classify(paths: list[str], policy: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_paths(paths)
    default_risk = policy["default_risk"]
    explicit = [(path, _path_risk(path, policy)) for path in normalized]
    # Every path carries a risk: an explicit match wins, otherwise the
    # fail-closed default. Unmatched paths must still take part in the
    # strictest-risk aggregation rather than be dropped, or one matched path
    # would let an unmatched path bypass the default C0 escalation.
    resolved = [(path, risk or default_risk) for path, risk in explicit]
    needs_default = any(risk is None for _, risk in explicit)

    if not resolved:
        risk = default_risk
        matched: list[str] = []
    elif needs_default and default_risk not in RISK_RANK:
        # A path actually fell back to an invalid default. Surface the invalid
        # label (rather than KeyError on the rank lookup) so the caller's
        # unknown-risk guard fails closed on it.
        risk = default_risk
        matched = []
    else:
        best_rank = max(RISK_RANK[risk] for _, risk in resolved)
        risk = RANK_TO_RISK[best_rank]
        # matched_paths names only explicit matches at the winning rank;
        # default-fallback paths are not explicit matches.
        matched = [
            path
            for path, path_risk in explicit
            if path_risk is not None and RISK_RANK[path_risk] == best_rank
        ]

    return {
        "schema": "change-harness/shadow-decision/v0.1",
        "profile": policy.get("profile"),
        "autonomy": policy.get("autonomy"),
        "risk": risk,
        "c0": risk == "C0",
        "decision": "ESCALATE" if risk == "C0" else "ALLOW_POLICY_ONLY",
        "evidence_required": True,
        "paths": normalized,
        "matched_paths": matched,
        "policy_digest": digest(policy),
    }


def evaluate_git(repo: Path, base: str, head: str, policy: dict[str, Any]) -> dict[str, Any]:
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "-z", "--no-renames", base, head],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise PolicyError(result.stderr.strip() or "git diff failed")
    paths = [line for line in result.stdout.split("\0") if line]
    report = classify(paths, policy)
    report.update({"repo": str(repo), "base": base, "head": head})
    return report
