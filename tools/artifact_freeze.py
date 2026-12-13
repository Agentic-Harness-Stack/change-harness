#!/usr/bin/env python3
"""Build and collect one-commit release artifacts without publishing anything.

The tool is deliberately local and non-publishing. It can:

* build the five Python distributions;
* build the control-plane container image as a local tar archive;
* package the control-plane Helm chart from the same commit;
* collect native artifacts produced on their native runners;
* generate CycloneDX SBOMs when ``syft`` is available;
* write a deterministic ``SHA256SUMS``, a machine-readable freeze manifest, and
  a human-readable report that lists missing, blocked, and skipped entries.

It never creates a git tag, creates a GitHub Release, uploads to PyPI, logs in
to a registry, pushes an image or chart, or signs a publishing artifact. A
missing tool or artifact is recorded as ``blocked`` or ``missing`` and makes
``complete`` false; it is never reported as success.

Typical CI flow::

    artifact_freeze.py build --output freeze --skip-native
    artifact_freeze.py collect --output freeze --commit "$GITHUB_SHA" \
        --fail-on-incomplete

The first command runs where Python, Docker, and Helm are available. The second
runs after native jobs have placed their files under ``freeze/native``.
"""

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "change-harness/release-artifact-freeze/v1"
DEFAULT_RELEASE = "v0.2"
DEFAULT_TIMEOUT = 900
MAX_ARTIFACTS = 1000

SUMS_NAME = "SHA256SUMS"
MANIFEST_NAME = "freeze-manifest.json"
MANIFEST_SUM_NAME = "freeze-manifest.json.sha256"
REPORT_NAME = "freeze-report.md"
RESERVED = frozenset({SUMS_NAME, MANIFEST_NAME, MANIFEST_SUM_NAME, REPORT_NAME})

_REQUESTED_GROUPS = ("python", "native", "image", "helm", "sbom")

PACKAGES = (
    ("change-harness", Path("."), "change_harness"),
    ("change-harness-control-plane", Path("services/control-plane"), "change_harness_control_plane"),
    ("change-harness-signer", Path("services/signer"), "change_harness_signer"),
    ("change-harness-publisher", Path("services/publisher"), "change_harness_publisher"),
    ("change-harness-merger", Path("services/merger"), "change_harness_merger"),
)

_COMMIT_RE = re.compile(r"^[0-9a-f]{7,64}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RELEASE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class FreezeError(RuntimeError):
    """A freeze precondition failed; no success claim may be made."""


@dataclass(frozen=True)
class Expected:
    artifact_id: str
    kind: str
    group: str
    pattern: str
    required: bool = True
    dependencies: tuple[str, ...] = ()
    description: str = ""


@dataclass
class Attempt:
    status: str
    reason: str = ""
    path: str | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version(root: Path) -> str:
    document = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = document.get("project", {}).get("version")
    if not isinstance(version, str) or not version.strip():
        raise FreezeError("pyproject.toml has no project.version")
    if version != version.strip() or any(ch.isspace() for ch in version):
        raise FreezeError(f"project.version is not a package version: {version!r}")
    return version


def _git(root: Path, *args: str, timeout: float = 30) -> subprocess.CompletedProcess[str] | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        return subprocess.run(
            [git, "-C", str(root), *args],
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def detect_commit(root: Path) -> str | None:
    result = _git(root, "rev-parse", "HEAD")
    if result is None or result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value if _COMMIT_RE.fullmatch(value) else None


def resolve_commit(root: Path, requested: str | None) -> tuple[str | None, bool]:
    actual = detect_commit(root)
    if requested is not None:
        requested = requested.strip().lower()
        if not _COMMIT_RE.fullmatch(requested):
            raise FreezeError(f"--commit is not a git SHA: {requested!r}")
        if actual is not None and not actual.startswith(requested):
            raise FreezeError(
                f"requested commit {requested} does not match checkout {actual}"
            )
        return actual or requested, actual is not None
    if actual is None:
        return None, False
    return actual, True


def worktree_dirty(root: Path) -> bool:
    """Whether the checkout has tracked changes, or cleanliness is unproven.

    A release manifest claims ``source.dirty: false`` as evidence that the
    artifacts were frozen from an exact, reproducible commit. If ``git status``
    cannot run (no git, timeout, non-zero exit) that claim cannot be made, so
    the checkout must be treated as dirty: the safe answer is "cannot prove
    clean", never "clean". This matches ``_source_is_dirty`` in
    ``scripts/ops/build_action_bundle.py`` and lets ``require_clean`` refuse an
    unverifiable source instead of publishing a false-clean manifest.
    """
    result = _git(root, "status", "--porcelain", "--untracked-files=no")
    if result is None or result.returncode != 0:
        return True
    return bool(result.stdout.strip())


def require_clean(root: Path, allow_dirty: bool) -> bool:
    dirty = worktree_dirty(root)
    if dirty and not allow_dirty:
        raise FreezeError(
            "worktree has tracked modifications; commit them or pass --allow-dirty"
        )
    return dirty


def _version_line(command: list[str], timeout: float) -> str | None:
    if shutil.which(command[0]) is None and not Path(command[0]).is_file():
        return None
    try:
        result = subprocess.run(
            command, text=True, capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    text = (result.stdout or result.stderr).strip().splitlines()
    return text[0] if text else None


def tool_report(root: Path, syft: str | None, timeout: float) -> dict[str, Any]:
    del root
    resolved_syft = syft or shutil.which("syft")
    return {
        "python": sys.version.split()[0],
        "git": _version_line(["git", "--version"], timeout),
        "docker": {
            "path": shutil.which("docker"),
            "version": _version_line(["docker", "--version"], timeout),
        },
        "helm": {
            "path": shutil.which("helm"),
            "version": _version_line(["helm", "version", "--short"], timeout),
        },
        "syft": {
            "path": resolved_syft,
            "version": _version_line([resolved_syft, "version"], timeout)
            if resolved_syft
            else None,
        },
        "build_module": importlib.util.find_spec("build") is not None,
    }


def _run(
    command: list[str],
    *,
    cwd: Path,
    timeout: float,
) -> tuple[subprocess.CompletedProcess[str] | None, str | None]:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd),
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"{' '.join(command[:3])}: {exc}"
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-8:]
        detail = " | ".join(tail) if tail else "no output"
        return None, f"{' '.join(command[:3])} exited {result.returncode}: {detail}"
    return result, None


def _relative(path: Path, root: Path) -> str:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise FreezeError(f"artifact escapes the freeze output: {path}") from exc
    return relative.as_posix()


def _sum_line(digest: str, name: str) -> str:
    if "\n" in name or "\r" in name or "\\" in name:
        raise FreezeError(f"artifact name cannot be represented in SHA256SUMS: {name!r}")
    return f"{digest}  {name}"


def write_sha256sums(output: Path, paths: Iterable[Path]) -> Path:
    target = output / SUMS_NAME
    entries = sorted((_relative(path, output), path) for path in paths)
    lines = [_sum_line(sha256_file(path), relative) for relative, path in entries]
    target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
    return target


def parse_sha256sums(path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        escaped = raw.startswith("\\")
        body = raw[1:] if escaped else raw
        digest, separator, name = body.partition("  ")
        if separator != "  " or not _SHA256_RE.fullmatch(digest) or not name:
            raise FreezeError(f"{path.name}:{number}: malformed checksum line")
        if escaped:
            name = name.replace("\\n", "\n").replace("\\\\", "\\")
        if name.startswith("/") or ".." in Path(name).parts:
            raise FreezeError(f"{path.name}:{number}: unsafe path {name!r}")
        entries.append((digest, name))
    return entries


def _release_valid(release: str) -> str:
    if not _RELEASE_RE.fullmatch(release):
        raise FreezeError(f"release label is not path-safe: {release!r}")
    return release


def expected_artifacts(version: str | None = None) -> tuple[Expected, ...]:
    label = f" ({version})" if version else ""
    python: list[Expected] = []
    for name, _relative_dir, prefix in PACKAGES:
        python.extend(
            (
                Expected(
                    f"python:{name}:wheel",
                    "python-wheel",
                    "python",
                    f"dist/{prefix}-*.whl",
                    description=f"{name} wheel{label}",
                ),
                Expected(
                    f"python:{name}:sdist",
                    "python-sdist",
                    "python",
                    f"dist/{prefix}-*.tar.gz",
                    description=f"{name} sdist{label}",
                ),
            )
        )
    return tuple(python) + (
        Expected(
            "native:windows-zip",
            "native-windows",
            "native",
            "native/change-harness-*-windows-x64.zip",
            description="portable Windows x64 ZIP",
        ),
        Expected(
            "native:windows-zip-sha256",
            "native-checksum",
            "native",
            "native/change-harness-*-windows-x64.zip.sha256",
            description="portable Windows x64 ZIP checksum",
        ),
        Expected(
            "native:linux-deb",
            "native-linux",
            "native",
            "native/change-harness_*_amd64.deb",
            description="Debian/Ubuntu package",
        ),
        Expected(
            "native:linux-rpm",
            "native-linux",
            "native",
            "native/change-harness-*.x86_64.rpm",
            description="Fedora/RHEL package",
        ),
        Expected(
            "image:tar",
            "container-image",
            "image",
            "control-plane-image.tar",
            description="docker-save archive of the control-plane image",
        ),
        Expected(
            "helm:chart",
            "helm-chart",
            "helm",
            "chart/change-harness-control-plane-*.tgz",
            description="packaged Helm chart",
        ),
        Expected(
            "helm:values",
            "helm-values",
            "helm",
            "chart/values.freeze.yaml",
            description="freeze values pinning the local image tag",
        ),
        Expected(
            "sbom:image",
            "sbom",
            "sbom",
            "sbom/image.sbom.cdx.json",
            dependencies=("image",),
            description="CycloneDX SBOM of the image archive",
        ),
        Expected(
            "sbom:native",
            "sbom",
            "sbom",
            "sbom/native.sbom.cdx.json",
            dependencies=("native",),
            description="CycloneDX SBOM of the native artifacts",
        ),
    )


def _scope_enabled(scope: Mapping[str, bool], item: Expected) -> bool:
    return scope.get(item.group, True) and all(
        scope.get(group, True) for group in item.dependencies
    )


def collect_files(output: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(output, followlinks=False):
        dirnames[:] = [name for name in dirnames if name not in {".git", "__pycache__"}]
        for name in filenames:
            path = Path(dirpath) / name
            if path.is_symlink() or not path.is_file():
                continue
            depth = len(path.relative_to(output).parts)
            if depth == 1 and path.name in RESERVED:
                continue
            files.append(path)
    if len(files) > MAX_ARTIFACTS:
        raise FreezeError(
            f"freeze contains {len(files)} files; refusing more than {MAX_ARTIFACTS}"
        )
    return sorted(files, key=lambda path: _relative(path, output))


def _match(files: list[Path], output: Path, pattern: str) -> list[Path]:
    return [
        path for path in files if fnmatch.fnmatchcase(_relative(path, output), pattern)
    ]


def _prepare_output(output: Path, force: bool) -> None:
    if output.exists():
        if not output.is_dir():
            raise FreezeError(f"output is not a directory: {output}")
        if any(output.iterdir()):
            if not force:
                raise FreezeError(
                    f"output is not empty: {output}; pass --force to replace it"
                )
            shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)


def _block_group(
    attempts: dict[str, Attempt], group: str, reason: str
) -> None:
    for item in expected_artifacts():
        if item.group == group or group in item.dependencies:
            attempts[item.artifact_id] = Attempt("blocked", reason)


def build_python(
    root: Path, output: Path, timeout: float
) -> tuple[dict[str, Attempt], list[str]]:
    attempts: dict[str, Attempt] = {}
    notes: list[str] = []
    dist = output / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    _probe, error = _run(
        [sys.executable, "-m", "build", "--version"], cwd=root, timeout=timeout
    )
    if error is not None:
        reason = f"python -m build is unavailable: {error}"
        _block_group(attempts, "python", reason)
        notes.append(reason)
        return attempts, notes
    stop = False
    for name, relative_dir, _prefix in PACKAGES:
        wheel_id = f"python:{name}:wheel"
        sdist_id = f"python:{name}:sdist"
        if stop:
            attempts[wheel_id] = Attempt("blocked", "not built after an earlier package failed")
            attempts[sdist_id] = Attempt("blocked", "not built after an earlier package failed")
            continue
        result, error = _run(
            [
                sys.executable,
                "-m",
                "build",
                "--sdist",
                "--wheel",
                "--outdir",
                str(dist),
            ],
            cwd=root / relative_dir,
            timeout=timeout,
        )
        del result
        if error is not None:
            attempts[wheel_id] = Attempt("blocked", error)
            attempts[sdist_id] = Attempt("blocked", error)
            notes.append(f"{name}: {error}")
            stop = True
    return attempts, notes


def image_tag(commit: str | None) -> str:
    suffix = commit[:12] if commit else "local"
    return f"change-harness-control-plane:freeze-{suffix}"


def build_image(
    root: Path, output: Path, commit: str | None, timeout: float
) -> tuple[dict[str, Attempt], dict[str, Any], list[str]]:
    attempts: dict[str, Attempt] = {}
    metadata: dict[str, Any] = {}
    notes: list[str] = []
    docker = shutil.which("docker")
    if docker is None:
        reason = "docker is not available on PATH"
        _block_group(attempts, "image", reason)
        notes.append(reason)
        return attempts, metadata, notes
    tag = image_tag(commit)
    result, error = _run(
        [
            docker,
            "build",
            "--file",
            "deploy/control-plane/Dockerfile",
            "--tag",
            tag,
            ".",
        ],
        cwd=root,
        timeout=timeout,
    )
    del result
    if error is not None:
        _block_group(attempts, "image", error)
        notes.append(error)
        return attempts, metadata, notes
    archive = output / "control-plane-image.tar"
    result, error = _run(
        [docker, "save", "--output", str(archive), tag], cwd=root, timeout=timeout
    )
    del result
    if error is not None:
        if archive.exists():
            archive.unlink()
        _block_group(attempts, "image", error)
        notes.append(error)
        return attempts, metadata, notes
    inspect, inspect_error = _run(
        [docker, "image", "inspect", "--format", "{{.Id}}", tag],
        cwd=root,
        timeout=timeout,
    )
    metadata["image"] = {
        "tag": tag,
        "archive": "control-plane-image.tar",
        "image_id": inspect.stdout.strip() if inspect is not None and not inspect_error else None,
    }
    return attempts, metadata, notes


def chart_version(version: str) -> str:
    return version.replace(".dev", "-dev.") if ".dev" in version else version


def build_helm(
    root: Path,
    output: Path,
    version: str,
    commit: str | None,
    timeout: float,
) -> tuple[dict[str, Attempt], dict[str, Any], list[str]]:
    attempts: dict[str, Attempt] = {}
    metadata: dict[str, Any] = {}
    notes: list[str] = []
    helm = shutil.which("helm")
    if helm is None:
        reason = "helm is not available on PATH"
        _block_group(attempts, "helm", reason)
        notes.append(reason)
        return attempts, metadata, notes
    chart = root / "deploy" / "control-plane" / "helm" / "change-harness"
    if not chart.is_dir():
        reason = f"Helm chart is missing: {chart}"
        _block_group(attempts, "helm", reason)
        notes.append(reason)
        return attempts, metadata, notes
    chart_dir = output / "chart"
    chart_dir.mkdir(parents=True, exist_ok=True)
    values = chart_dir / "values.freeze.yaml"
    tag = image_tag(commit)
    repository, _, tag_name = tag.partition(":")
    values.write_text(
        "image:\n"
        f"  repository: {repository}\n"
        f"  tag: {tag_name}\n"
        '  digest: ""\n',
        encoding="utf-8",
        newline="\n",
    )
    result, error = _run([helm, "lint", str(chart)], cwd=root, timeout=timeout)
    del result
    if error is not None:
        _block_group(attempts, "helm", error)
        notes.append(error)
        return attempts, metadata, notes
    rendered, error = _run(
        [helm, "template", "change-harness", str(chart), "-f", str(values)],
        cwd=root,
        timeout=timeout,
    )
    if error is not None or rendered is None:
        _block_group(attempts, "helm", error or "helm template produced no output")
        notes.append(error or "helm template produced no output")
        return attempts, metadata, notes
    (chart_dir / "rendered.yaml").write_text(
        rendered.stdout, encoding="utf-8", newline="\n"
    )
    if tag_name not in rendered.stdout:
        reason = f"rendered chart does not reference local image tag {tag_name!r}"
        _block_group(attempts, "helm", reason)
        notes.append(reason)
        return attempts, metadata, notes
    result, error = _run(
        [
            helm,
            "package",
            str(chart),
            "--destination",
            str(chart_dir),
            "--version",
            chart_version(version),
            "--app-version",
            version,
        ],
        cwd=root,
        timeout=timeout,
    )
    del result
    if error is not None:
        _block_group(attempts, "helm", error)
        notes.append(error)
        return attempts, metadata, notes
    archives = sorted(chart_dir.glob("change-harness-control-plane-*.tgz"))
    if len(archives) != 1:
        reason = f"helm package produced {len(archives)} chart archives"
        _block_group(attempts, "helm", reason)
        notes.append(reason)
        return attempts, metadata, notes
    metadata["helm"] = {
        "chart": _relative(archives[0], output),
        "version": chart_version(version),
        "app_version": version,
    }
    return attempts, metadata, notes


def _sbom_attempts(
    output: Path,
    scope: Mapping[str, bool],
    syft: str | None,
    timeout: float,
) -> dict[str, Attempt]:
    attempts: dict[str, Attempt] = {}
    if not scope.get("sbom", True):
        return attempts
    resolved = syft or shutil.which("syft")
    sbom_dir = output / "sbom"
    sbom_dir.mkdir(parents=True, exist_ok=True)
    image = output / "control-plane-image.tar"
    native = output / "native"
    targets: list[tuple[str, str, Path, str]] = []
    if scope.get("image", True):
        targets.append(
            ("sbom:image", f"docker-archive:{image}", sbom_dir / "image.sbom.cdx.json", "image")
        )
    if scope.get("native", True):
        targets.append(
            ("sbom:native", f"dir:{native}", sbom_dir / "native.sbom.cdx.json", "native")
        )
    for artifact_id, source, target, kind in targets:
        if kind == "image" and not image.is_file():
            attempts[artifact_id] = Attempt(
                "blocked", "image tar is missing; SBOM was not generated"
            )
            continue
        if kind == "native" and not (
            native.is_dir() and any(path.is_file() for path in native.rglob("*"))
        ):
            attempts[artifact_id] = Attempt(
                "blocked", "native artifacts are missing; SBOM was not generated"
            )
            continue
        if target.is_file() and resolved is None:
            attempts[artifact_id] = Attempt(
                "present", path=_relative(target, output)
            )
            continue
        if resolved is None:
            attempts[artifact_id] = Attempt(
                "blocked", "syft is not available on PATH; CycloneDX SBOM was not generated"
            )
            continue
        if target.exists():
            target.unlink()
        result, error = _run(
            [
                resolved,
                "scan",
                source,
                "-o",
                f"cyclonedx-json={target}",
                "-q",
            ],
            cwd=output,
            timeout=timeout,
        )
        del result
        if error is not None or not target.is_file():
            if target.exists():
                target.unlink()
            attempts[artifact_id] = Attempt(
                "blocked", error or f"syft did not write {target.name}"
            )
            continue
        attempts[artifact_id] = Attempt(
            "present", path=_relative(target, output)
        )
    return attempts


def finalize(
    output: Path,
    *,
    release: str = DEFAULT_RELEASE,
    version: str,
    commit: str | None,
    commit_verified: bool = False,
    dirty: bool = False,
    scope: Mapping[str, bool] | None = None,
    attempts: Mapping[str, Attempt] | None = None,
    syft: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    generated_at: str | None = None,
    tools: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    release = _release_valid(release)
    scope = {group: True for group in _REQUESTED_GROUPS} if scope is None else dict(scope)
    attempts = dict(attempts or {})
    attempts.update(_sbom_attempts(output, scope, syft, timeout))
    expected = expected_artifacts(version)
    files = collect_files(output)
    entries: list[dict[str, Any]] = []
    consumed: set[str] = set()
    for item in expected:
        enabled = _scope_enabled(scope, item)
        if not enabled:
            entry = _entry(item, "skipped", reason="disabled for this freeze scope")
            entry["required"] = False
            entries.append(entry)
            continue
        attempt = attempts.get(item.artifact_id)
        if attempt is not None and attempt.status in {"blocked", "skipped"}:
            entry = _entry(item, attempt.status, reason=attempt.reason)
            if attempt.status == "skipped":
                entry["required"] = False
            entries.append(entry)
            continue
        if attempt is not None and attempt.status == "present" and attempt.path:
            candidate = output / attempt.path
            if candidate.is_file():
                consumed.add(attempt.path)
                entries.append(_present(item, candidate, output))
            else:
                entries.append(
                    _entry(
                        item,
                        "blocked",
                        reason=f"tool reported {attempt.path} but it is missing",
                    )
                )
            continue
        matches = _match(files, output, item.pattern)
        if len(matches) == 1:
            relative = _relative(matches[0], output)
            consumed.add(relative)
            entries.append(_present(item, matches[0], output))
        elif not matches:
            entries.append(
                _entry(
                    item,
                    "missing",
                    reason=f"no file matched {item.pattern}",
                )
            )
        else:
            entries.append(
                _entry(
                    item,
                    "ambiguous",
                    reason="multiple files matched the expected artifact pattern",
                    matches=[_relative(path, output) for path in matches],
                )
            )
    additional = [
        _additional(path, output)
        for path in files
        if _relative(path, output) not in consumed
    ]
    sums = write_sha256sums(output, files)
    statuses = {entry["status"] for entry in entries if entry["required"]}
    complete = statuses == {"present"}
    summary = {
        "complete": complete,
        "expected": len(entries),
        "present": sum(1 for entry in entries if entry["status"] == "present"),
        "missing": sorted(entry["id"] for entry in entries if entry["status"] == "missing"),
        "blocked": sorted(entry["id"] for entry in entries if entry["status"] == "blocked"),
        "skipped": sorted(entry["id"] for entry in entries if entry["status"] == "skipped"),
        "ambiguous": sorted(entry["id"] for entry in entries if entry["status"] == "ambiguous"),
        "additional_files": len(additional),
        "files": len(files),
    }
    manifest: dict[str, Any] = {
        "schema": SCHEMA,
        "release": release,
        "version": version,
        "generated_at": generated_at or _now(),
        "source": {
            "commit": commit,
            "commit_verified": bool(commit_verified and commit),
            "dirty": bool(dirty),
        },
        "publishing": {
            "authorized": False,
            "tag_created": False,
            "registry_pushed": False,
            "pypi_published": False,
            "github_release_created": False,
        },
        "scope": {group: bool(scope.get(group, True)) for group in _REQUESTED_GROUPS},
        "tools": dict(tools) if tools is not None else tool_report(ROOT, syft, timeout),
        "checksums": {
            "path": SUMS_NAME,
            "sha256": sha256_file(sums),
        },
        "summary": summary,
        "artifacts": entries + additional,
        "notes": [],
    }
    if extra:
        manifest.update(extra)
    manifest_path = output / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (output / MANIFEST_SUM_NAME).write_text(
        f"{sha256_file(manifest_path)}  {MANIFEST_NAME}\n",
        encoding="utf-8",
        newline="\n",
    )
    (output / REPORT_NAME).write_text(
        render_report(manifest), encoding="utf-8", newline="\n"
    )
    return manifest


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _entry(
    item: Expected,
    status: str,
    *,
    reason: str,
    matches: list[str] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": item.artifact_id,
        "kind": item.kind,
        "group": item.group,
        "description": item.description,
        "required": item.required,
        "status": status,
        "pattern": item.pattern,
        "reason": reason,
    }
    if matches is not None:
        entry["matches"] = sorted(matches)
    return entry


def _present(item: Expected, path: Path, output: Path) -> dict[str, Any]:
    return {
        "id": item.artifact_id,
        "kind": item.kind,
        "group": item.group,
        "description": item.description,
        "required": item.required,
        "status": "present",
        "path": _relative(path, output),
        "sha256": sha256_file(path),
        "size": path.stat().st_size,
    }


def _additional(path: Path, output: Path) -> dict[str, Any]:
    relative = _relative(path, output)
    return {
        "id": f"file:{relative}",
        "kind": "additional",
        "group": "additional",
        "description": "file collected outside the expected artifact catalogue",
        "required": False,
        "status": "present",
        "path": relative,
        "sha256": sha256_file(path),
        "size": path.stat().st_size,
    }


def render_report(manifest: Mapping[str, Any]) -> str:
    summary = manifest["summary"]
    source = manifest["source"]
    lines = [
        f"# Artifact freeze — {manifest['release']}",
        "",
        "Status: **non-publishing evidence only**. This run did not create a tag,",
        "a GitHub Release, a registry push, or a PyPI upload.",
        "",
        f"- commit: `{source['commit'] or 'unknown'}`"
        f" (verified: {str(source['commit_verified']).lower()},"
        f" dirty: {str(source['dirty']).lower()})",
        f"- package version: `{manifest['version']}`",
        f"- generated: `{manifest['generated_at']}`",
        f"- complete: **{str(summary['complete']).lower()}**",
        "",
        "## Summary",
        "",
        "| metric | count |",
        "|---|---|",
        f"| expected artifacts | {summary['expected']} |",
        f"| present | {summary['present']} |",
        f"| missing | {len(summary['missing'])} |",
        f"| blocked | {len(summary['blocked'])} |",
        f"| skipped | {len(summary['skipped'])} |",
        f"| ambiguous | {len(summary['ambiguous'])} |",
        f"| additional files | {summary['additional_files']} |",
        f"| files in SHA256SUMS | {summary['files']} |",
        "",
        "## Artifacts",
        "",
        "| status | id | path |",
        "|---|---|---|",
    ]
    for entry in manifest["artifacts"]:
        path = entry.get("path") or entry.get("pattern") or ""
        lines.append(f"| {entry['status']} | `{entry['id']}` | `{path}` |")
    for status in ("missing", "blocked", "skipped", "ambiguous"):
        selected = [entry for entry in manifest["artifacts"] if entry["status"] == status]
        if not selected:
            continue
        lines.extend(("", f"## {status.title()}", ""))
        for entry in selected:
            lines.append(f"- `{entry['id']}`: {entry.get('reason', '')}")
    tools = manifest["tools"]
    lines.extend(
        (
            "",
            "## Tool availability",
            "",
            "| tool | path | version |",
            "|---|---|---|",
        )
    )
    for name in ("docker", "helm", "syft"):
        report = tools.get(name) or {}
        lines.append(
            f"| {name} | `{report.get('path') or 'unavailable'}` |"
            f" `{report.get('version') or 'unavailable'}` |"
        )
    lines.extend(
        (
            "",
            "## Verify",
            "",
            "```bash",
            f"sha256sum -c {SUMS_NAME}",
            "python3 tools/artifact_freeze.py verify"
            f" --release {manifest['release']} --output <freeze-bundle>",
            "```",
            "",
        )
    )
    return "\n".join(lines)


def verify_freeze(
    output: Path,
    *,
    release: str | None = None,
    commit: str | None = None,
    require_complete: bool = False,
) -> list[str]:
    manifest_path = output / MANIFEST_NAME
    if not manifest_path.is_file():
        return [f"missing {MANIFEST_NAME}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read {MANIFEST_NAME}: {exc}"]
    errors: list[str] = []
    if manifest.get("schema") != SCHEMA:
        errors.append(f"unexpected manifest schema: {manifest.get('schema')!r}")
    if release is not None and manifest.get("release") != release:
        errors.append(
            f"release mismatch: manifest {manifest.get('release')!r} != {release!r}"
        )
    if commit is not None and manifest.get("source", {}).get("commit") != commit:
        errors.append(
            "commit mismatch: manifest"
            f" {manifest.get('source', {}).get('commit')!r} != {commit!r}"
        )
    sums = output / SUMS_NAME
    if not sums.is_file():
        errors.append(f"missing {SUMS_NAME}")
    else:
        recorded = manifest.get("checksums", {}).get("sha256")
        actual = sha256_file(sums)
        if recorded != actual:
            errors.append(f"{SUMS_NAME} digest mismatch: {recorded} != {actual}")
        for digest, name in parse_sha256sums(sums):
            path = output / name
            if not path.is_file():
                errors.append(f"listed artifact is missing: {name}")
                continue
            current = sha256_file(path)
            if current != digest:
                errors.append(f"checksum mismatch: {name}: {digest} != {current}")
    manifest_sum = output / MANIFEST_SUM_NAME
    if not manifest_sum.is_file():
        errors.append(f"missing {MANIFEST_SUM_NAME}")
    else:
        entries = parse_sha256sums(manifest_sum)
        if len(entries) != 1 or entries[0][1] != MANIFEST_NAME:
            errors.append(f"{MANIFEST_SUM_NAME} must name only {MANIFEST_NAME}")
        elif entries[0][0] != sha256_file(manifest_path):
            errors.append(f"{MANIFEST_NAME} digest mismatch")
    if require_complete and not manifest.get("summary", {}).get("complete"):
        errors.append("freeze is not complete")
    return errors


def _print_result(manifest: Mapping[str, Any], output: Path, json_output: bool) -> None:
    if json_output:
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return
    summary = manifest["summary"]
    state = "complete" if summary["complete"] else "incomplete"
    print(f"artifact freeze {state}: {summary['present']}/{summary['expected']} expected artifacts")
    if summary["missing"]:
        print("missing: " + ", ".join(summary["missing"]))
    if summary["blocked"]:
        print("blocked: " + ", ".join(summary["blocked"]))
    if summary["skipped"]:
        print("skipped: " + ", ".join(summary["skipped"]))
    if summary["ambiguous"]:
        print("ambiguous: " + ", ".join(summary["ambiguous"]))
    print(f"output: {output}")
    print(f"manifest: {output / MANIFEST_NAME}")


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--commit", default=None)
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--fail-on-incomplete", action="store_true")


def _output(args: argparse.Namespace) -> Path:
    if args.output is not None:
        return args.output.resolve()
    return (args.root.resolve() / "dist" / "freeze" / args.release).resolve()


def command_build(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    if not (root / "pyproject.toml").is_file():
        raise FreezeError(f"not a change-harness checkout: {root}")
    output = _output(args)
    version = read_version(root)
    commit, verified = resolve_commit(root, args.commit)
    dirty = require_clean(root, args.allow_dirty)
    _prepare_output(output, args.force)
    scope = {
        "python": not args.skip_python,
        "native": not args.skip_native,
        "image": not args.skip_image,
        "helm": not args.skip_helm,
        "sbom": not args.skip_sbom,
    }
    attempts: dict[str, Attempt] = {}
    metadata: dict[str, Any] = {}
    notes: list[str] = []
    if scope["python"]:
        built, messages = build_python(root, output, args.timeout)
        attempts.update(built)
        notes.extend(messages)
    if scope["image"]:
        built, image_metadata, messages = build_image(
            root, output, commit, args.timeout
        )
        attempts.update(built)
        metadata.update(image_metadata)
        notes.extend(messages)
    if scope["helm"]:
        built, helm_metadata, messages = build_helm(
            root, output, version, commit, args.timeout
        )
        attempts.update(built)
        metadata.update(helm_metadata)
        notes.extend(messages)
    manifest = finalize(
        output,
        release=args.release,
        version=version,
        commit=commit,
        commit_verified=verified,
        dirty=dirty,
        scope=scope,
        attempts=attempts,
        syft=args.syft,
        timeout=args.timeout,
        generated_at=args.generated_at,
        tools=tool_report(root, args.syft, args.timeout),
        extra={"notes": notes, "build": metadata},
    )
    _print_result(manifest, output, args.json)
    return 1 if args.fail_on_incomplete and not manifest["summary"]["complete"] else 0


def command_collect(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    output = _output(args)
    if not output.is_dir():
        raise FreezeError(f"freeze output does not exist: {output}")
    version = read_version(root)
    commit, verified = resolve_commit(root, args.commit)
    dirty = require_clean(root, args.allow_dirty)
    scope = {group: True for group in _REQUESTED_GROUPS}
    if args.skip_sbom:
        scope["sbom"] = False
    manifest = finalize(
        output,
        release=args.release,
        version=version,
        commit=commit,
        commit_verified=verified,
        dirty=dirty,
        scope=scope,
        syft=args.syft,
        timeout=args.timeout,
        generated_at=args.generated_at,
        tools=tool_report(root, args.syft, args.timeout),
    )
    _print_result(manifest, output, args.json)
    return 1 if args.fail_on_incomplete and not manifest["summary"]["complete"] else 0


def command_verify(args: argparse.Namespace) -> int:
    output = _output(args)
    errors = verify_freeze(
        output,
        release=args.release,
        commit=args.commit,
        require_complete=args.require_complete,
    )
    if errors:
        for error in errors:
            print(f"artifact-freeze: {error}", file=sys.stderr)
        return 1
    print(f"artifact freeze verified: {output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="artifact-freeze",
        description="Build and collect one-commit release artifacts without publishing.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="build Python, image, Helm, and SBOM artifacts")
    _add_common(build)
    build.add_argument("--force", action="store_true", help="replace a non-empty output")
    build.add_argument("--skip-python", action="store_true")
    build.add_argument("--skip-native", action="store_true")
    build.add_argument("--skip-image", action="store_true")
    build.add_argument("--skip-helm", action="store_true")
    build.add_argument("--skip-sbom", action="store_true")
    build.add_argument("--syft", default=None)
    build.add_argument("--generated-at", default=None)
    build.set_defaults(handler=command_build)

    collect = commands.add_parser(
        "collect", help="hash collected artifacts and write the freeze manifest"
    )
    _add_common(collect)
    collect.add_argument("--skip-sbom", action="store_true")
    collect.add_argument("--syft", default=None)
    collect.add_argument("--generated-at", default=None)
    collect.set_defaults(handler=command_collect)

    verify = commands.add_parser("verify", help="verify checksums and the manifest")
    verify.add_argument("--root", type=Path, default=ROOT)
    verify.add_argument("--output", type=Path, default=None)
    verify.add_argument("--release", default=DEFAULT_RELEASE)
    verify.add_argument("--commit", default=None)
    verify.add_argument("--require-complete", action="store_true")
    verify.set_defaults(handler=command_verify)

    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except FreezeError as exc:
        print(f"artifact-freeze: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
