"""Deterministic calibration of a consumer risk-policy overlay.

``ch policy calibrate`` turns a small JSON plan into a
``change-harness/policy-overlay/v0.1`` document that extends the universal
floor. The plan names only what a consumer owns: a profile label, the
``risk_overrides`` it wants, and the ``demotions`` it is deliberately asking
for. Unknown paths keep falling through to the universal ``default_risk`` of
``C0``; this command never lowers that backstop.

Safety properties:

* The only file read is the plan. Private keys and root documents are never
  opened, and nothing is signed.
* The universal C0 floor cannot be overridden or demoted. A plan that asks to
  lower one is refused instead of silently writing an overlay the engine will
  hold at C0 anyway.
* An override the engine would hold above the requested value is refused, so
  the written overlay always says exactly what the preview shows. Deliberate
  lowering must be declared with ``risk_overrides[<pattern>]`` in
  ``demotions``.
* Unknown plan keys, unknown demotion keys, and C0 override values fail closed.
* Output is deterministic: overrides are sorted, demotions are sorted, and the
  JSON key order is fixed.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .policy import (
    BUILTIN_POLICY_DIR,
    OVERLAY_SCHEMA,
    PolicyError,
    _path_risk,
    _probe_is_unbounded,
    _probe_paths,
    classify,
    load_policy,
)

CALIBRATION_SCHEMA = "change-harness/policy-calibration/v0.1"
DEFAULT_OUTPUT = Path("policies/consumer.policy.json")
UNIVERSAL_POLICY = BUILTIN_POLICY_DIR / "universal.policy.json"
UNIVERSAL_NAME = "universal"
PROTECTED_OUTPUT_NAMES = frozenset(
    {"universal.policy.json", "change-harness.policy.json"}
)
UNEXPRESSIBLE_FIELDS = ("packages", "r0", "r1", "r2", "r3")
RISK_CHOICES = ("R0", "R1", "R2", "R3")
C0 = "C0"
PLAN_KEYS = frozenset(
    {"profile", "risk_overrides", "demotions", "risk_ceiling", "default_risk", "c0"}
)
DEMOTION_PREFIX = "risk_overrides["

# A fixed, language-agnostic sample. The families mirror the ones the policy
# documentation uses so a reviewer compares the same rows from run to run.
PREVIEW_PATHS = (
    "README.md",
    "docs/guide.md",
    "src/app.py",
    "tests/test_app.py",
    ".github/workflows/ci.yml",
    "policies/consumer.policy.json",
    "unknown/area/file.xyz",
)


class CalibrationError(ValueError):
    """A plan the calibrator refuses to turn into an overlay."""


def _validate_profile(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise CalibrationError("plan field profile must be a non-empty string")
    return value.strip()


def _validate_risk_ceiling(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in RISK_CHOICES:
        raise CalibrationError(
            "plan field risk_ceiling must be one of R0, R1, R2, R3"
        )
    return value


def _validate_default_risk(value: Any) -> str | None:
    if value is None:
        return None
    if value != C0:
        raise CalibrationError("plan field default_risk must be C0")
    return value


def _validate_c0(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise CalibrationError("plan field c0 must be a list of path patterns")
    patterns: list[str] = []
    for raw in value:
        if not isinstance(raw, str) or not raw.strip():
            raise CalibrationError("plan field c0 must be a list of path patterns")
        pattern = raw.strip()
        if "\\" in pattern or "\0" in pattern:
            raise CalibrationError("c0 patterns must use POSIX paths and no NUL")
        if _probe_is_unbounded(pattern):
            raise CalibrationError(
                f"c0 pattern {pattern!r} is a catch-all; name the path family"
            )
        patterns.append(pattern)
    return sorted(set(patterns))


def _validate_overrides(value: Any) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise CalibrationError("plan field risk_overrides must be an object")
    overrides: dict[str, str] = {}
    for raw_pattern, raw_risk in value.items():
        if not isinstance(raw_pattern, str) or not raw_pattern.strip():
            raise CalibrationError("risk_overrides keys must be non-empty path patterns")
        pattern = raw_pattern.strip()
        if "\\" in pattern:
            raise CalibrationError(
                f"risk_overrides[{pattern!r}] must use POSIX '/' separators"
            )
        if "\0" in pattern:
            raise CalibrationError("risk_overrides keys must not contain NUL")
        if raw_risk == C0:
            raise CalibrationError(
                f"risk_overrides[{pattern!r}] cannot be C0: C0 is the fail-closed "
                "floor and the unknown-path default, not an override value"
            )
        if not isinstance(raw_risk, str) or raw_risk not in RISK_CHOICES:
            raise CalibrationError(
                f"risk_overrides[{pattern!r}] must be one of R0, R1, R2, R3"
            )
        overrides[pattern] = raw_risk
    return overrides


def _demotion_pattern(key: str) -> str:
    if not (key.startswith(DEMOTION_PREFIX) and key.endswith("]")):
        raise CalibrationError(
            "demotions entries must name a plan override as "
            "'risk_overrides[<pattern>]'"
        )
    pattern = key[len(DEMOTION_PREFIX) : -1]
    if not pattern or pattern.startswith(("'", '"')):
        # The merge compares the bare pattern key; a quoted spelling silently
        # does nothing, so refuse the plan instead of writing a false signal.
        raise CalibrationError(
            "demotions entries must use the bare pattern spelling "
            "'risk_overrides[<pattern>]'"
        )
    return pattern


def _validate_demotions(value: Any, overrides: dict[str, str]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise CalibrationError("plan field demotions must be a list of strings")
    demotions: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, str) or not raw.strip():
            raise CalibrationError("plan field demotions must be a list of strings")
        key = raw.strip()
        pattern = _demotion_pattern(key)
        if pattern not in overrides:
            raise CalibrationError(
                f"demotion {key!r} does not match any pattern in risk_overrides"
            )
        if _probe_is_unbounded(pattern):
            raise CalibrationError(
                f"demotion {key!r} is a catch-all pattern: name the path family "
                "you intend to lower"
            )
        if key in seen:
            raise CalibrationError(f"duplicate demotion {key!r}")
        seen.add(key)
        demotions.append(key)
    return sorted(demotions)


def validate_plan(
    document: Any,
) -> tuple[
    str | None,
    dict[str, str],
    list[str],
    str | None,
    str | None,
    list[str],
]:
    """Validate a plan and return its normalized fields."""

    if not isinstance(document, dict):
        raise CalibrationError("calibration plan must be a JSON object")
    unknown = sorted(set(document) - PLAN_KEYS)
    if unknown:
        raise CalibrationError(
            "plan has unsupported key(s): " + ", ".join(sorted(unknown))
        )
    profile = _validate_profile(document.get("profile"))
    overrides = _validate_overrides(document.get("risk_overrides"))
    demotions = _validate_demotions(document.get("demotions"), overrides)
    risk_ceiling = _validate_risk_ceiling(document.get("risk_ceiling"))
    default_risk = _validate_default_risk(document.get("default_risk"))
    c0 = _validate_c0(document.get("c0"))
    return profile, overrides, demotions, risk_ceiling, default_risk, c0


def build_overlay(
    profile: str | None,
    overrides: dict[str, str],
    demotions: list[str],
    risk_ceiling: str | None = None,
    default_risk: str | None = None,
    c0: list[str] | None = None,
) -> dict[str, Any]:
    """The exact overlay document the plan asks for."""

    document: dict[str, Any] = {"schema": OVERLAY_SCHEMA}
    if profile is not None:
        document["profile"] = profile
    document["extends"] = UNIVERSAL_NAME
    if risk_ceiling is not None:
        document["risk_ceiling"] = risk_ceiling
    if default_risk is not None:
        document["default_risk"] = default_risk
    if c0:
        document["c0"] = sorted(c0)
    document["demotions"] = list(demotions)
    document["risk_overrides"] = {
        pattern: overrides[pattern] for pattern in sorted(overrides)
    }
    return document


def render_overlay(document: dict[str, Any]) -> str:
    """Serialize an overlay with a stable, reviewable layout."""

    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def _load_universal() -> dict[str, Any]:
    if not UNIVERSAL_POLICY.is_file():
        raise CalibrationError(
            f"the universal policy is not installed: {UNIVERSAL_POLICY}"
        )
    return load_policy(UNIVERSAL_POLICY)


def _check_c0_targets(overrides: dict[str, str], base: dict[str, Any]) -> None:
    """Refuse a pattern whose own probe is a universal C0 path.

    A broad pattern such as ``src/**`` may incidentally cover a C0 module (the
    universal floor lists exact harness modules), and the classifier still
    holds that path at C0. That is the documented floor behavior, not a
    demotion. A pattern whose representative path is itself C0 - ``root/**``,
    ``.github/workflows/**``, or an exact C0 module - is asking for something
    the floor will never grant, so refuse it instead of writing a misleading
    overlay.
    """

    for pattern in sorted(overrides):
        for probe in _probe_paths(pattern) or [pattern]:
            if _path_risk(probe, base, via_overrides=False) == C0:
                raise CalibrationError(
                    f"risk_overrides[{pattern!r}] targets a universal C0 path; "
                    "C0 paths cannot be overridden or demoted"
                )


def _check_effective_overrides(
    requested: dict[str, str],
    demotions: list[str],
    merged: dict[str, Any],
) -> None:
    """Refuse plans whose values the universal floor would hold elsewhere.

    The merge is the source of truth: comparing what the plan asked for with
    what ``load_policy`` produced catches both a demotion held at the base
    value and a catch-all held at the lowest floor across families. Writing
    the plan anyway would make the overlay say one thing while the classifier
    does another.
    """

    effective = merged.get("risk_overrides") or {}
    if not isinstance(effective, dict):
        raise CalibrationError("merged policy has a malformed risk_overrides object")
    declared = set(demotions)
    for pattern in sorted(requested):
        wanted = requested[pattern]
        actual = effective.get(pattern)
        if actual == wanted:
            continue
        if actual == C0:
            if f"risk_overrides[{pattern}]" in declared:
                raise CalibrationError(
                    f"cannot demote universal C0 path pattern {pattern!r}: "
                    "C0 is the floor"
                )
            raise CalibrationError(
                f"risk_overrides[{pattern!r}] would be held at C0 by the "
                "universal floor"
            )
        raise CalibrationError(
            f"risk_overrides[{pattern!r}] asked for {wanted} but the universal "
            f"floor holds it at {actual}; declare "
            f"'risk_overrides[{pattern}]' in demotions to lower it deliberately"
        )


def _demotion_is_inert(
    pattern: str,
    merged: dict[str, Any],
    silent: dict[str, Any],
) -> bool:
    """True when declaring the demotion did not change the merged value.

    The silent merge is the same overlay with ``demotions`` emptied. Comparing
    the two uses the engine's own cross-pattern hold, so a demotion that only
    matters through a wider family (``docs/**`` releasing ``docs/design/**``)
    is not reported as inert.
    """

    final = merged.get("risk_overrides") or {}
    held = silent.get("risk_overrides") or {}
    if not isinstance(final, dict) or not isinstance(held, dict):
        return False
    return final.get(pattern) == held.get(pattern)


def _preview(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in PREVIEW_PATHS:
        old = classify([path], before)["risk"]
        new = classify([path], after)["risk"]
        rows.append(
            {
                "path": path,
                "before": old,
                "after": new,
                "changed": old != new,
            }
        )
    return rows


def _write_overlay(path: Path, text: str) -> None:
    """Write atomically, so a failure never leaves a half-written overlay."""

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        prefix=path.name + ".",
        suffix=".tmp",
        dir=path.parent,
        delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _refuse_protected_output(path: Path) -> None:
    if path.name in PROTECTED_OUTPUT_NAMES:
        raise CalibrationError(
            f"refusing to overwrite protected policy {path}; "
            "choose a consumer overlay path"
        )


def _refuse_unexpressible_replacement(path: Path) -> None:
    """Refuse to silently drop fields the calibration plan cannot express."""

    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalibrationError(
            f"cannot safely replace {path}: existing overlay is not readable JSON"
        ) from exc
    if not isinstance(existing, dict):
        raise CalibrationError(f"cannot safely replace {path}: expected a JSON object")
    blocked = [key for key in UNEXPRESSIBLE_FIELDS if key in existing]
    if blocked:
        raise CalibrationError(
            f"refusing to replace {path}: existing overlay contains fields the "
            f"calibration plan cannot preserve ({', '.join(blocked)}); edit it "
            "manually or use a different output"
        )


def calibrate(
    document: Any,
    *,
    write: bool = False,
    out: Path | str = DEFAULT_OUTPUT,
    force: bool = False,
) -> dict[str, Any]:
    """Validate ``document``, preview the merged policy, and optionally write.

    Nothing is written before validation and the merged-policy check succeed,
    so a refused plan leaves the target untouched.
    """

    profile, overrides, demotions, risk_ceiling, default_risk, c0 = validate_plan(document)
    overlay = build_overlay(
        profile,
        overrides,
        demotions,
        risk_ceiling=risk_ceiling,
        default_risk=default_risk,
        c0=c0,
    )
    base = _load_universal()
    _check_c0_targets(overrides, base)
    silent_overlay = dict(overlay)
    silent_overlay["demotions"] = []
    silent: dict[str, Any] | None = None

    with tempfile.TemporaryDirectory(prefix="ch-policy-calibrate.") as raw:
        candidate = Path(raw) / "consumer.policy.json"
        candidate.write_text(render_overlay(overlay), encoding="utf-8")
        try:
            merged = load_policy(candidate)
        except (OSError, PolicyError) as exc:
            raise CalibrationError(
                f"the plan does not produce a loadable policy: {exc}"
            ) from exc
        if demotions:
            silent_path = Path(raw) / "consumer.silent.json"
            silent_path.write_text(render_overlay(silent_overlay), encoding="utf-8")
            try:
                silent = load_policy(silent_path)
            except (OSError, PolicyError) as exc:
                raise CalibrationError(
                    f"the plan does not produce a loadable policy: {exc}"
                ) from exc

    _check_effective_overrides(overrides, demotions, merged)
    if merged.get("default_risk") != C0:
        raise CalibrationError(
            "calibration must leave default_risk at C0; refusing to write"
        )
    if risk_ceiling is not None and merged.get("risk_ceiling") != risk_ceiling:
        raise CalibrationError(
            f"risk_ceiling asked for {risk_ceiling} but the merged policy holds "
            f"{merged.get('risk_ceiling')!r}"
        )
    merged_c0 = merged.get("c0") or []
    if not isinstance(merged_c0, list) or any(item not in merged_c0 for item in c0):
        raise CalibrationError("the merged policy did not retain the requested c0 paths")
    if classify(["unknown/area/file.xyz"], merged)["risk"] != C0:
        raise CalibrationError(
            "unknown paths no longer classify as C0; refusing to write"
        )

    warnings = [
        f"demotion {key} is inert: it does not change the merged override"
        for key in demotions
        if silent is not None
        and _demotion_is_inert(_demotion_pattern(key), merged, silent)
    ]

    preview = _preview(base, merged)
    output = Path(out)
    written = False
    if write:
        _refuse_protected_output(output)
        if output.exists() and not force:
            raise CalibrationError(
                f"{output} already exists; rerun with --force to replace it"
            )
        if output.exists() and force:
            _refuse_unexpressible_replacement(output)
        _write_overlay(output, render_overlay(overlay))
        written = True

    changes = [
        f"{row['path']}: {row['before']} -> {row['after']}"
        for row in preview
        if row["changed"]
    ]
    return {
        "schema": CALIBRATION_SCHEMA,
        "ok": True,
        "written": written,
        "output": str(output),
        "profile": profile,
        "extends": UNIVERSAL_NAME,
        "default_risk": C0,
        "risk_ceiling": overlay.get("risk_ceiling"),
        "c0": overlay.get("c0", []),
        "risk_overrides": overlay["risk_overrides"],
        "demotions": overlay["demotions"],
        "overlay": overlay,
        "preview": preview,
        "changes": changes,
        "warnings": warnings,
    }


def render_human(result: dict[str, Any]) -> str:
    lines = [
        "policy calibration preview",
        f"output: {result['output']}",
        f"extends: {result['extends']}",
    ]
    if result.get("profile"):
        lines.append(f"profile: {result['profile']}")
    lines.append(f"default_risk: {result['default_risk']} (unknown paths)")
    if result.get("risk_ceiling"):
        lines.append(f"risk_ceiling: {result['risk_ceiling']}")
    if result.get("c0"):
        lines.append(f"additive c0: {len(result['c0'])}")
    lines.append(
        "risk_overrides: %d; demotions: %d"
        % (len(result["risk_overrides"]), len(result["demotions"]))
    )
    lines.append("")
    lines.append(f"{'path':<34} {'before':<7} after")
    for row in result["preview"]:
        marker = "*" if row["changed"] else " "
        lines.append(
            f"{marker} {row['path']:<32} {row['before']:<7} {row['after']}"
        )
    if result["changes"]:
        lines.append("")
        lines.append("changed:")
        lines.extend(f"  {item}" for item in result["changes"])
    if result["warnings"]:
        lines.append("")
        lines.append("warnings:")
        lines.extend(f"  {item}" for item in result["warnings"])
    lines.append("")
    if result["written"]:
        lines.append(f"wrote {result['output']}")
    else:
        lines.append(
            f"plan only; nothing written. --write would write {result['output']}"
        )
    return "\n".join(lines) + "\n"


__all__ = [
    "CALIBRATION_SCHEMA",
    "CalibrationError",
    "DEFAULT_OUTPUT",
    "PLAN_KEYS",
    "PREVIEW_PATHS",
    "RISK_CHOICES",
    "UNIVERSAL_NAME",
    "build_overlay",
    "calibrate",
    "render_human",
    "render_overlay",
    "validate_plan",
]
