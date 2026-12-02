"""Policy classification for shadow evaluation.

A policy is either a full legacy policy (``change-harness/policy/v0.1``) or an
adopter overlay (``change-harness/policy-overlay/v0.1``) that ``extends`` one
or more base policies. Overlays are additive for safety-critical fields:
``c0``, ``protected_paths`` and ``truth_paths`` can only add C0 paths, never
remove or demote a universal C0 rule. Unknown paths still fall through to the
policy's ``default_risk``, which is ``C0`` in the universal default policy.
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

from .verify import digest

RISK_ORDER = ("r3", "r2", "r1", "r0")
RISK_LABELS = {"r3": "R3", "r2": "R2", "r1": "R1", "r0": "R0"}
RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}
RANK_TO_RISK = {rank: risk for risk, rank in RISK_RANK.items()}

POLICY_SCHEMA = "change-harness/policy/v0.1"
OVERLAY_SCHEMA = "change-harness/policy-overlay/v0.1"
SUPPORTED_SCHEMAS = {POLICY_SCHEMA, OVERLAY_SCHEMA}
BUILTIN_POLICY_DIR = Path(__file__).resolve().parents[2] / "policies"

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


def _resolve_extends(value: str, current_dir: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise PolicyError("policy extends entries must be non-empty strings")
    candidate = Path(value)
    if candidate.is_absolute():
        candidates = [candidate]
    else:
        candidates = [
            current_dir / value,
            Path.cwd() / value,
            BUILTIN_POLICY_DIR / value,
        ]
        if not value.endswith(".json"):
            candidates.extend(
                [
                    current_dir / f"{value}.policy.json",
                    Path.cwd() / f"{value}.policy.json",
                    BUILTIN_POLICY_DIR / f"{value}.policy.json",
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


def _merge_policy(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    demotions = _declared_demotions(overlay)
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
                overrides[pattern] = _overlay_risk(
                    current.get(pattern),
                    risk,
                    f"risk_overrides[{pattern!r}]",
                    demotions=demotions,
                    key=f"risk_overrides[{pattern}]",
                )
            merged["risk_overrides"] = overrides
        elif key == "packages":
            merged["packages"] = _merge_packages(
                merged.get("packages"), value, demotions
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


def load_policy(path: Path | str, _seen: frozenset[Path] | None = None) -> dict[str, Any]:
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
            base_path = _resolve_extends(target, resolved.parent)
            base = _merge_policy(base, load_policy(base_path, next_seen))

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

    if "packages" in policy:
        policy["packages"] = _merge_packages(policy["packages"], {})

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


def _path_risk(path: str, policy: dict[str, Any]) -> str | None:
    if _matches(path, _c0_patterns(policy)):
        return "C0"

    override = _risk_override(path, policy)
    if override is not None:
        return override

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
        matched = []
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
