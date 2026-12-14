"""Secret-free runner capability documents and deterministic requirement matching.

A runner capability is the facts another host or CI runner can safely publish
about itself before verification is scheduled: its identity and labels, the OS
and CPU architecture, the runtimes it can execute, the dependency tools it has,
and whether its network is restricted. The document schema is
``change-harness/runner-capability/v0.1``::

    {
      "runner_id": "local-linux-x64",
      "labels": ["self-hosted", "linux", "x64"],
      "os": "linux",
      "arch": "x64",
      "runtimes": {"python": ["3.12"]},
      "tools": {"git": true, "docker": false},
      "network": "unknown",
      "source": "local-inspect"
    }

Local inspection is deliberately narrow. It reads the platform identity, asks
the PATH for a fixed list of tool names, and probes ``<python> --version`` for
known interpreter names. It never reads environment variables, credentials,
home directories, or checkout paths, never runs a test, and never makes a
network call. Executable paths are used only for the version probe and are not
part of the document. ``network`` is therefore ``unknown`` for a local
inspection; only a registered runner may claim ``open`` or ``restricted``.

Matching is independent of any service transport. ``match_requirements`` takes
the verification requirements and one capability document and returns
``compatible``, ``mismatches``, and ``reason``. Requirements are strict: every
listed label must be present, ``selector`` evaluates its ``all``, ``any``, and
``none`` arms, every listed runtime version must be available at major.minor
granularity, and a tool value of ``false`` requires the tool to be absent.
Unknown requirement fields, unknown runtimes, unknown tools, and malformed
values are incompatible rather than silently satisfied.
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable, Mapping
from typing import Any, NoReturn

CAPABILITY_SCHEMA = "change-harness/runner-capability/v0.1"
REQUIREMENTS_SCHEMA = "change-harness/verification-requirements/v0.1"

_CAPABILITY_FIELDS = frozenset(
    {
        "schema",
        "runner_id",
        "labels",
        "os",
        "arch",
        "runtimes",
        "tools",
        "network",
        "source",
    }
)
_REQUIRED_CAPABILITY_FIELDS = _CAPABILITY_FIELDS - {"schema"}
_REQUIREMENT_FIELDS = frozenset({"schema", "labels", "selector", "os", "arch", "runtimes", "tools"})
_SELECTOR_FIELDS = frozenset({"all", "any", "none"})
_OS_VALUES = frozenset({"linux", "macos", "windows", "freebsd", "openbsd", "netbsd", "unknown"})
_ARCH_VALUES = frozenset(
    {
        "x64",
        "x86",
        "arm64",
        "armv7",
        "armv6",
        "ppc64le",
        "s390x",
        "riscv64",
        "unknown",
    }
)
_NETWORK_VALUES = frozenset({"restricted", "open", "unknown"})
_SOURCE_VALUES = frozenset({"local-inspect", "registered", "unknown"})

# A fixed, sorted set of dependency tools whose presence is safe to report as a
# boolean. The list intentionally contains names only; no command is run.
_TOOL_NAMES = (
    "docker",
    "git",
    "npm",
    "pip",
    "pnpm",
    "podman",
    "poetry",
    "uv",
    "yarn",
)
_PYTHON_EXECUTABLES = tuple([f"python3.{minor}" for minor in range(8, 15)] + ["python3", "python"])

_SYSTEM_ALIASES = {
    "linux": "linux",
    "darwin": "macos",
    "macos": "macos",
    "windows": "windows",
    "freebsd": "freebsd",
    "openbsd": "openbsd",
    "netbsd": "netbsd",
}
_MACHINE_ALIASES = {
    "x86_64": "x64",
    "amd64": "x64",
    "x64": "x64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "i386": "x86",
    "i486": "x86",
    "i586": "x86",
    "i686": "x86",
    "x86": "x86",
    "armv6l": "armv6",
    "armv6": "armv6",
    "armv7l": "armv7",
    "armv7": "armv7",
    "ppc64le": "ppc64le",
    "s390x": "s390x",
    "riscv64": "riscv64",
}

_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_RUNNER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_VERSION = re.compile(r"(?P<major>\d{1,3})\.(?P<minor>\d{1,3})(?:\.(?P<patch>\d{1,3}))?\Z")
_SECRET_LIKE = re.compile(
    r"(?:private\s+key|begin\s+[a-z0-9 ]*key|"
    r"gh[pousr]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,}|"
    r"glpat-[a-z0-9_-]{10,}|xox[baprs]-[a-z0-9-]{10,}|"
    r"sk-[a-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_MAX_LABELS = 64
_MAX_VERSIONS = 64
_VERSION_PROBE_TIMEOUT_SECONDS = 3.0
_VERSION_PROBE_PATTERN = re.compile(r"Python\s+(\d+\.\d+(?:\.\d+)?)")


class RunnerCapabilityError(ValueError):
    """A capability or requirements document is malformed or unsafe."""


def _fail(message: str) -> NoReturn:
    raise RunnerCapabilityError(message)


def _text(value: object, name: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a string")
    text = value.strip()
    if not text:
        _fail(f"{name} must be a non-empty string")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        _fail(f"{name} must not contain control characters")
    if _SECRET_LIKE.search(text):
        _fail(f"{name} must not contain secret material")
    if pattern.fullmatch(text) is None:
        _fail(f"{name} is not a safe identifier")
    return text


def _enum(value: object, name: str, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        choices = ", ".join(sorted(allowed))
        _fail(f"{name} must be one of: {choices}")
    return value


def _version(value: object, name: str) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a version string")
    text = value.strip()
    if _SECRET_LIKE.search(text):
        _fail(f"{name} must not contain secret material")
    match = _VERSION.fullmatch(text)
    if match is None:
        _fail(f"{name} must be a dotted version such as 3.12")
    # Capabilities compare runtimes at major.minor granularity. Patch releases
    # are normalized away so 3.12.4 and 3.12 describe the same executable line.
    return f"{int(match.group('major'))}.{int(match.group('minor'))}"


def _version_key(value: str) -> tuple[int, int]:
    major, minor = value.split(".", 1)
    return int(major), int(minor)


def _labels(value: object, name: str) -> list[str]:
    if not isinstance(value, (list, tuple)):
        _fail(f"{name} must be a list of labels")
    if len(value) > _MAX_LABELS:
        _fail(f"{name} must contain at most {_MAX_LABELS} labels")
    labels: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        label = _text(item, f"{name}[{index}]", _IDENTIFIER)
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def _runtimes(value: object, name: str, *, allow_empty: bool) -> dict[str, list[str]]:
    if not isinstance(value, Mapping):
        _fail(f"{name} must be an object mapping runtime names to versions")
    runtimes: dict[str, list[str]] = {}
    for raw_name, raw_versions in sorted(value.items(), key=lambda item: str(item[0])):
        runtime = _text(raw_name, f"{name} runtime", _IDENTIFIER)
        if not isinstance(raw_versions, (list, tuple)):
            _fail(f"{name}.{runtime} must be a list of versions")
        if not raw_versions and not allow_empty:
            _fail(f"{name}.{runtime} must require at least one version")
        if len(raw_versions) > _MAX_VERSIONS:
            _fail(f"{name}.{runtime} must contain at most {_MAX_VERSIONS} versions")
        versions: list[str] = []
        for index, item in enumerate(raw_versions):
            version = _version(item, f"{name}.{runtime}[{index}]")
            if version not in versions:
                versions.append(version)
        runtimes[runtime] = versions
    return runtimes


def _tools(value: object, name: str) -> dict[str, bool]:
    if not isinstance(value, Mapping):
        _fail(f"{name} must be an object mapping tool names to booleans")
    tools: dict[str, bool] = {}
    for raw_name, raw_available in sorted(value.items(), key=lambda item: str(item[0])):
        tool = _text(raw_name, f"{name} tool", _IDENTIFIER)
        if not isinstance(raw_available, bool):
            _fail(f"{name}.{tool} must be a boolean")
        tools[tool] = raw_available
    return tools


def validate_capability(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return a canonical, validated capability document.

    The returned mapping always carries the schema identifier and only the
    fields the schema defines. An unknown field, a malformed value, or a
    secret-looking string raises :class:`RunnerCapabilityError`.
    """

    if not isinstance(document, Mapping):
        _fail("capability must be an object")
    unknown = set(document) - _CAPABILITY_FIELDS
    if unknown:
        _fail(f"capability has unknown fields: {', '.join(sorted(str(name) for name in unknown))}")
    missing = _REQUIRED_CAPABILITY_FIELDS - set(document)
    if missing:
        _fail(f"capability is missing fields: {', '.join(sorted(missing))}")
    schema = document.get("schema", CAPABILITY_SCHEMA)
    if schema != CAPABILITY_SCHEMA:
        _fail(f"capability schema must be {CAPABILITY_SCHEMA}")
    return {
        "schema": CAPABILITY_SCHEMA,
        "runner_id": _text(document["runner_id"], "runner_id", _RUNNER_ID),
        "labels": _labels(document["labels"], "labels"),
        "os": _enum(document["os"], "os", _OS_VALUES),
        "arch": _enum(document["arch"], "arch", _ARCH_VALUES),
        "runtimes": _runtimes(document["runtimes"], "runtimes", allow_empty=True),
        "tools": _tools(document["tools"], "tools"),
        "network": _enum(document["network"], "network", _NETWORK_VALUES),
        "source": _enum(document["source"], "source", _SOURCE_VALUES),
    }


def serialize_capability(capability: Mapping[str, Any], *, indent: int | None = None) -> str:
    """Validate and serialize a capability as deterministic JSON.

    Compact output is sorted and stable, so two collections of the same facts
    produce the same bytes. An indented form is available for inspection.
    """

    document = validate_capability(capability)
    if indent is None:
        return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return json.dumps(document, sort_keys=True, indent=indent, ensure_ascii=False)


def deserialize_capability(text: str) -> dict[str, Any]:
    """Parse and validate a capability JSON document."""

    if not isinstance(text, str):
        _fail("capability must be JSON text")
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        _fail(f"capability is not valid JSON: {exc.msg}")
    if not isinstance(document, Mapping):
        _fail("capability must be a JSON object")
    return validate_capability(document)


def _normalize_os(value: object) -> str:
    if not isinstance(value, str):
        return "unknown"
    return _SYSTEM_ALIASES.get(value.strip().lower(), "unknown")


def _normalize_arch(value: object) -> str:
    if not isinstance(value, str):
        return "unknown"
    return _MACHINE_ALIASES.get(value.strip().lower(), "unknown")


def _current_python_version() -> str | None:
    try:
        return _version(platform.python_version(), "python")
    except RunnerCapabilityError:
        return None


def _python_executable_version(executable: str) -> str | None:
    try:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_VERSION_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    match = _VERSION_PROBE_PATTERN.search(f"{completed.stdout}\n{completed.stderr}")
    if match is None:
        return None
    try:
        return _version(match.group(1), "python")
    except RunnerCapabilityError:
        return None


def _resolve(which: Callable[[str], str | None], name: str) -> str | None:
    try:
        return which(name)
    except (OSError, ValueError):
        return None


def _discover_python_versions(
    which: Callable[[str], str | None],
    version_probe: Callable[[str], str | None],
) -> list[str]:
    found: set[str] = set()
    current = _current_python_version()
    if current is not None:
        found.add(current)
    for name in _PYTHON_EXECUTABLES:
        executable = _resolve(which, name)
        if executable is None:
            continue
        version = version_probe(executable)
        if version is not None:
            try:
                found.add(_version(version, "python"))
            except RunnerCapabilityError:
                continue
    return sorted(found, key=_version_key)


def collect_capability(
    *,
    runner_id: str | None = None,
    labels: Iterable[str] = (),
    python_versions: Iterable[str] | None = None,
    which: Callable[[str], str | None] | None = None,
    version_probe: Callable[[str], str | None] | None = None,
    system: str | None = None,
    machine: str | None = None,
) -> dict[str, Any]:
    """Collect one safe local capability document.

    ``which`` and ``version_probe`` are dependency-injection ports for tests and
    for a host that already knows its executable table. ``python_versions``
    replaces discovery when the caller has an authoritative list. The result
    never contains an executable path, environment value, hostname, or secret.
    """

    resolver = shutil.which if which is None else which
    probe = _python_executable_version if version_probe is None else version_probe
    os_name = _normalize_os(platform.system() if system is None else system)
    arch = _normalize_arch(platform.machine() if machine is None else machine)

    if python_versions is None:
        versions = _discover_python_versions(resolver, probe)
    else:
        normalized: set[str] = set()
        for index, item in enumerate(python_versions):
            normalized.add(_version(item, f"python_versions[{index}]"))
        versions = sorted(normalized, key=_version_key)

    document: dict[str, Any] = {
        "schema": CAPABILITY_SCHEMA,
        "runner_id": runner_id if runner_id is not None else f"local-{os_name}-{arch}",
        "labels": ["self-hosted", os_name, arch, *labels],
        "os": os_name,
        "arch": arch,
        "runtimes": {"python": versions} if versions else {},
        "tools": {name: _resolve(resolver, name) is not None for name in _TOOL_NAMES},
        "network": "unknown",
        "source": "local-inspect",
    }
    return validate_capability(document)


def _validate_selector(value: object) -> dict[str, list[str]]:
    if not isinstance(value, Mapping):
        _fail("selector must be an object with all, any, or none")
    unknown = set(value) - _SELECTOR_FIELDS
    if unknown:
        _fail(f"selector has unknown fields: {', '.join(sorted(str(name) for name in unknown))}")
    if not value:
        _fail("selector must contain at least one of all, any, or none")
    selector: dict[str, list[str]] = {}
    for name in sorted(value):
        labels = _labels(value[name], f"selector.{name}")
        if not labels:
            _fail(f"selector.{name} must list at least one label")
        selector[name] = labels
    return selector


def _validate_requirements(document: object) -> dict[str, Any]:
    if not isinstance(document, Mapping):
        _fail("requirements must be an object")
    unknown = set(document) - _REQUIREMENT_FIELDS
    if unknown:
        _fail(
            f"requirements has unknown fields: {', '.join(sorted(str(name) for name in unknown))}"
        )
    schema = document.get("schema", REQUIREMENTS_SCHEMA)
    if schema != REQUIREMENTS_SCHEMA:
        _fail(f"requirements schema must be {REQUIREMENTS_SCHEMA}")

    requirements: dict[str, Any] = {}
    if "labels" in document:
        requirements["labels"] = _labels(document["labels"], "labels")
    if "selector" in document:
        requirements["selector"] = _validate_selector(document["selector"])
    if "os" in document:
        requirements["os"] = _enum(document["os"], "os", _OS_VALUES)
    if "arch" in document:
        requirements["arch"] = _enum(document["arch"], "arch", _ARCH_VALUES)
    if "runtimes" in document:
        requirements["runtimes"] = _runtimes(document["runtimes"], "runtimes", allow_empty=False)
    if "tools" in document:
        requirements["tools"] = _tools(document["tools"], "tools")
    return requirements


def _result(mismatches: Iterable[str]) -> dict[str, Any]:
    ordered: list[str] = []
    for mismatch in mismatches:
        if mismatch not in ordered:
            ordered.append(mismatch)
    if not ordered:
        return {"compatible": True, "mismatches": [], "reason": "compatible"}
    return {
        "compatible": False,
        "mismatches": ordered,
        "reason": "incompatible: " + "; ".join(ordered),
    }


def match_requirements(
    requirements: Mapping[str, Any] | None,
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    """Match one verification requirements document against a capability.

    The result is deterministic: the same documents always produce the same
    ``mismatches`` order and reason. ``None`` means no requirements. Unknown
    requirement fields, unknown runtimes, and tools the capability did not
    report are mismatches, never implicit successes.
    """

    try:
        runner = validate_capability(capability)
    except RunnerCapabilityError as exc:
        return _result([f"invalid capability: {exc}"])
    try:
        required = _validate_requirements({} if requirements is None else requirements)
    except RunnerCapabilityError as exc:
        return _result([f"invalid requirements: {exc}"])

    mismatches: list[str] = []
    available_labels = set(runner["labels"])

    for label in required.get("labels", []):
        if label not in available_labels:
            mismatches.append(f"missing label: {label}")

    selector = required.get("selector")
    if selector is not None:
        for label in selector.get("all", []):
            if label not in available_labels:
                mismatches.append(f"selector requires label: {label}")
        any_labels = selector.get("any", [])
        if any_labels and not any(label in available_labels for label in any_labels):
            mismatches.append(f"selector matched none of: {', '.join(any_labels)}")
        for label in selector.get("none", []):
            if label in available_labels:
                mismatches.append(f"selector forbids label: {label}")

    if "os" in required and required["os"] != runner["os"]:
        mismatches.append(f"os mismatch: required {required['os']}, runner {runner['os']}")
    if "arch" in required and required["arch"] != runner["arch"]:
        mismatches.append(f"arch mismatch: required {required['arch']}, runner {runner['arch']}")

    for runtime, versions in required.get("runtimes", {}).items():
        available = runner["runtimes"].get(runtime)
        if available is None:
            mismatches.append(f"unknown runtime: {runtime}")
            continue
        for version in versions:
            if version not in available:
                have = ", ".join(available) if available else "none"
                mismatches.append(
                    f"runtime version mismatch: {runtime} {version} unavailable (have: {have})"
                )

    for tool, wanted in required.get("tools", {}).items():
        if tool not in runner["tools"]:
            mismatches.append(f"unknown tool: {tool}")
        elif wanted and not runner["tools"][tool]:
            mismatches.append(f"tool unavailable: {tool}")
        elif not wanted and runner["tools"][tool]:
            mismatches.append(f"tool required to be unavailable: {tool}")

    return _result(mismatches)


__all__ = [
    "CAPABILITY_SCHEMA",
    "REQUIREMENTS_SCHEMA",
    "RunnerCapabilityError",
    "collect_capability",
    "deserialize_capability",
    "match_requirements",
    "serialize_capability",
    "validate_capability",
]
