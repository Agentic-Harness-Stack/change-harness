"""Stage a deterministic public Action distribution from a change-harness checkout.

The bundle is a directory suitable for publishing as the public change-harness
Action and Python distribution. This tool only stages bytes: it never publishes,
pushes, tags, uploads, or opens a network connection.

The manifest records the source commit, the generated-at time, a content
``sha256`` for every staged file, and a digest over the manifest payload. File
hashes cover file content only, so timestamps never change them. The manifest
digest covers the schema, source commit and file list but deliberately excludes
``generated_at``, which keeps it stable across runs over the same checkout.
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MANIFEST_SCHEMA = "change-harness/distribution-manifest/v0.1"
MANIFEST_NAME = "distribution-manifest.json"
DEFAULT_MAX_FILE_SIZE = 10 * 1024 * 1024

WORKFLOW_DIR = Path(".github") / "workflows"
WORKFLOW_GLOB = "change-harness-*.yml"
RECURSIVE_DIRS = (
    Path("scripts"),
    Path("src") / "change_harness",
    Path("policies"),
    Path("profiles"),
    Path("spec"),
    Path("gate"),
)
ROOT_TEMPLATE_GLOB = "*.example.*"
ROOT_FILES = ("pyproject.toml", "README.md", "SECURITY.md", "LICENSE")
EXCLUDED_ROOT_FILE = "root/self-hosted.json"

EXCLUDED_DIR_NAMES = frozenset(
    {
        ".git",
        ".change-harness",
        ".change-harness-runtime",
        ".eggs",
        ".idea",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        ".vscode",
        "__pycache__",
        "build",
        "dist",
        "env",
        "htmlcov",
        "node_modules",
        "venv",
    }
)
EXCLUDED_SUFFIXES = (
    ".bak",
    ".bz2",
    ".class",
    ".dll",
    ".dylib",
    ".egg",
    ".exe",
    ".gz",
    ".log",
    ".o",
    ".obj",
    ".orig",
    ".pyc",
    ".pyd",
    ".pyo",
    ".rej",
    ".secret",
    ".secrets",
    ".so",
    ".swp",
    ".tar",
    ".tgz",
    ".tmp",
    ".whl",
    ".xz",
    ".zip",
)
EXCLUDED_FILE_NAMES = frozenset({".ds_store", "thumbs.db"})
KEY_FILE_SUFFIXES = (
    ".der",
    ".jks",
    ".jwk",
    ".keystore",
    ".key",
    ".p8",
    ".pem",
    ".p12",
    ".pfx",
    ".ppk",
)
SECRET_FILE_NAMES = frozenset(
    {
        ".netrc",
        "credentials",
        "credentials.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
    }
)
COMMIT_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
PRIVATE_KEY_BLOCK_RE = re.compile(
    # Match the marker anywhere (not only at line start) and require an actual
    # or escaped newline.  That catches one-line
    # ``KEY = "-----BEGIN ... KEY-----\nMIIB..."`` forms, including
    # double-escaped and unicode/octal newline escapes, without flagging prose
    # that merely names the marker.
    rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[ \t]*"
    rb"(?:\r?\n|\\+(?:[rn]|u000[aA]|u000[dD]|x0[aAdD]|0(?:12|15)))"
)
TOKEN_VALUE_RE = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,})"
)

# Byte-order marks, longest first: the UTF-32LE BOM starts with the UTF-16LE
# BOM, so it must be tested before it.  ``encoding`` names the body codec; the
# BOM itself is returned separately so a sanitizer can preserve it.
BOM_TEXT_ENCODINGS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
# A BOM-less UTF-16/UTF-32 file cannot be identified unambiguously, but any
# plausible text view must still be scanned so the encoding is not a bypass.
BOMLESS_TEXT_ENCODINGS = ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")


def decode_bom_text(data: bytes) -> tuple[str, bytes, str] | None:
    """Decode BOM-marked text as ``(text, bom, encoding)``.

    Returns ``None`` when ``data`` carries no recognized byte-order mark.  A
    recognized BOM with an invalid body raises :class:`UnicodeDecodeError`;
    callers must refuse that file rather than treat it as opaque binary.
    """

    for bom, encoding in BOM_TEXT_ENCODINGS:
        if data.startswith(bom):
            return data[len(bom):].decode(encoding), bom, encoding
    return None


def decode_text_variants(data: bytes) -> list[tuple[str, bytes, str]]:
    """Plausible text views of ``data`` as ``(text, bom, encoding)``.

    BOM-marked files normally have exactly one declared view.  If the body
    after the BOM contains NUL bytes, it may instead be UTF-16/UTF-32 text
    hidden behind a different BOM (for example UTF-8 BOM plus a UTF-16LE
    body).  In that case every strict alternate decode of the body is
    returned too, so a marker cannot hide behind the declared encoding.
    """

    bom_text = decode_bom_text(data)
    if bom_text is not None:
        declared_text, bom, _encoding = bom_text
        variants = [bom_text]
        body = data[len(bom):]
        if b"\x00" in body:
            for encoding in BOMLESS_TEXT_ENCODINGS:
                try:
                    text = body.decode(encoding)
                except UnicodeDecodeError:
                    continue
                if text != declared_text:
                    variants.append((text, b"", encoding))
        return variants
    if b"\x00" not in data:
        return []
    variants: list[tuple[str, bytes, str]] = []
    for encoding in BOMLESS_TEXT_ENCODINGS:
        try:
            variants.append((data.decode(encoding), b"", encoding))
        except UnicodeDecodeError:
            continue
    return variants


def text_scan_blobs(data: bytes) -> list[bytes]:
    """The raw bytes plus every plausible decoded text view, as UTF-8."""

    blobs = [data]
    for text, _bom, _encoding in decode_text_variants(data):
        encoded = text.encode("utf-8")
        if encoded != data:
            blobs.append(encoded)
    return blobs


class BundleError(Exception):
    """A refusal that must leave the output directory untouched."""


def _is_example_name(lower_name: str) -> bool:
    return ".example." in lower_name or lower_name.endswith(".example")


def _is_secret_like(lower_name: str) -> bool:
    if _is_example_name(lower_name) or lower_name.endswith(".pub"):
        return False
    if lower_name.endswith(KEY_FILE_SUFFIXES):
        return True
    if lower_name.startswith(("id_dsa", "id_ecdsa", "id_ed25519", "id_rsa")):
        return True
    if lower_name in SECRET_FILE_NAMES:
        return True
    return lower_name.startswith(".env")


def _excluded_dir(name: str) -> bool:
    return name.casefold() in EXCLUDED_DIR_NAMES


def _excluded_file(name: str, relative: str) -> bool:
    lower = name.casefold()
    if lower in EXCLUDED_FILE_NAMES:
        return True
    if lower.endswith(EXCLUDED_SUFFIXES):
        return True
    if _is_secret_like(lower):
        return True
    if relative == EXCLUDED_ROOT_FILE:
        return True
    return any(part.casefold() in EXCLUDED_DIR_NAMES for part in Path(relative).parts)


def _relative_source_commit(source: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip()
    return value if COMMIT_RE.fullmatch(value) else None


def _resolve_source_commit(source: Path, override: str | None) -> str | None:
    if override is None:
        return _relative_source_commit(source)
    value = override.strip()
    if not COMMIT_RE.fullmatch(value):
        raise BundleError("--source-commit must be a full Git commit SHA")
    return value


def _source_is_dirty(source: Path) -> bool:
    """Whether the checkout has uncommitted changes or status is unknown.

    A failed ``git status`` is treated as dirty: a public release must not
    assume a checkout is clean when it cannot prove it.
    """

    try:
        completed = subprocess.run(
            ["git", "-C", str(source), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    if completed.returncode != 0:
        return True
    return bool(completed.stdout.strip())


def _resolve_generated_at(value: str | None) -> str | None:
    if value is None:
        epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
        if not epoch:
            return None
        try:
            seconds = int(epoch)
            moment = datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError) as exc:
            raise BundleError(
                "SOURCE_DATE_EPOCH must be an in-range integer timestamp"
            ) from exc
        return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BundleError("--generated-at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _check_output_path(source: Path, output: Path, force: bool) -> None:
    source_resolved = source.resolve()
    output_resolved = output.resolve()
    if output.is_symlink():
        raise BundleError("output path is a symlink; refusing to write through it")
    if output_resolved == Path(output_resolved.anchor):
        raise BundleError("output path is a filesystem root; choose a dedicated directory")
    if output_resolved == Path.home().resolve():
        raise BundleError("output path is the home directory; choose a dedicated directory")
    if output_resolved == Path.cwd().resolve():
        raise BundleError("output path is the current directory; choose a dedicated directory")
    if output_resolved == source_resolved or source_resolved in output_resolved.parents:
        raise BundleError("output path is inside the source checkout; choose an external directory")
    if output_resolved in source_resolved.parents:
        raise BundleError("output path contains the source checkout; choose a separate directory")
    if output.exists() or output.is_symlink():
        if not output_resolved.is_dir():
            raise BundleError(f"output path exists and is not a directory: {output}")
        if any(output_resolved.iterdir()) and not force:
            raise BundleError(
                f"output directory is not empty: {output}; pass --force to replace it"
            )


def _walk_tree(source: Path, relative_dir: Path) -> Iterator[tuple[Path, str]]:
    base = source / relative_dir
    if base.is_symlink():
        raise BundleError(f"source path is a symlink: {relative_dir.as_posix()}")
    if not base.exists():
        return
    if not base.is_dir():
        raise BundleError(f"source path is not a directory: {relative_dir.as_posix()}")
    for directory, dirnames, filenames in os.walk(base, followlinks=False):
        current = Path(directory)
        kept: list[str] = []
        for name in sorted(dirnames):
            child = current / name
            if _excluded_dir(name):
                continue
            if child.is_symlink():
                raise BundleError(
                    f"source tree contains a symlink: {child.relative_to(source).as_posix()}"
                )
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            child = current / name
            relative = child.relative_to(source).as_posix()
            if _excluded_file(name, relative):
                continue
            if child.is_symlink():
                raise BundleError(f"source tree contains a symlink: {relative}")
            if child.is_file():
                yield child, relative


def _collect_candidates(source: Path) -> dict[str, Path]:
    candidates: dict[str, Path] = {}

    workflows = source / WORKFLOW_DIR
    if workflows.exists() or workflows.is_symlink():
        if workflows.is_symlink():
            raise BundleError(f"source path is a symlink: {WORKFLOW_DIR.as_posix()}")
        if not workflows.is_dir():
            raise BundleError(f"source path is not a directory: {WORKFLOW_DIR.as_posix()}")
        for pattern in (WORKFLOW_GLOB, "base-ref.yml"):
            for path in sorted(workflows.glob(pattern)):
                relative = path.relative_to(source).as_posix()
                if path.is_symlink():
                    raise BundleError(f"source tree contains a symlink: {relative}")
                if path.is_file() and not _excluded_file(path.name, relative):
                    candidates[relative] = path

    for relative_dir in RECURSIVE_DIRS:
        for path, relative in _walk_tree(source, relative_dir):
            candidates[relative] = path

    root_dir = source / "root"
    if root_dir.exists() or root_dir.is_symlink():
        if root_dir.is_symlink():
            raise BundleError("source path is a symlink: root")
        if not root_dir.is_dir():
            raise BundleError("source path is not a directory: root")
        for path in sorted(root_dir.glob(ROOT_TEMPLATE_GLOB)):
            relative = path.relative_to(source).as_posix()
            if path.is_symlink():
                raise BundleError(f"source tree contains a symlink: {relative}")
            if path.is_file() and not _excluded_file(path.name, relative):
                candidates[relative] = path

    for name in ROOT_FILES:
        path = source / name
        if not path.exists() and not path.is_symlink():
            continue
        if path.is_symlink():
            raise BundleError(f"source tree contains a symlink: {name}")
        if path.is_file():
            candidates[name] = path

    return candidates


def _read_candidate(
    path: Path, relative: str, max_file_size: int
) -> tuple[bytes, str, list[bytes]]:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise BundleError(f"cannot stat {relative}: {exc}") from exc
    if size > max_file_size:
        raise BundleError(
            f"{relative} is {size} bytes, above the {max_file_size}-byte cap"
        )
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise BundleError(f"cannot read {relative}: {exc}") from exc
    if len(data) > max_file_size:
        raise BundleError(
            f"{relative} grew to {len(data)} bytes, above the {max_file_size}-byte cap"
        )
    try:
        bom_text = decode_bom_text(data)
        blobs = text_scan_blobs(data)
    except UnicodeDecodeError as exc:
        raise BundleError(
            f"{relative} has a recognized byte-order mark but is not valid text; "
            "refusing to stage it"
        ) from exc
    if bom_text is not None:
        _text, bom, encoding = bom_text
        if encoding == "utf-8" and b"\x00" in data[len(bom):]:
            raise BundleError(
                f"{relative} has a UTF-8 byte-order mark but a NUL-bearing body; "
                "refusing an ambiguous encoding mismatch"
            )
    for blob in blobs:
        if PRIVATE_KEY_BLOCK_RE.search(blob):
            raise BundleError(
                f"{relative} contains private key material; refusing to stage it"
            )
        if TOKEN_VALUE_RE.search(blob):
            raise BundleError(
                f"{relative} contains a credential-like value; refusing to stage it"
            )
    return data, "sha256:" + hashlib.sha256(data).hexdigest(), blobs


def _contains_local_path(data: bytes, source: Path) -> bool:
    needles = {
        str(source).encode("utf-8"),
        source.as_posix().encode("utf-8"),
        str(source).replace("/", "\\").encode("utf-8"),
    }
    return any(needle in data for needle in needles if needle)


def manifest_digest(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _digest_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Digest the manifest payload, omitting an empty audited-refs field.

    Older bundles without audited refs keep their historical digest shape;
    non-empty audited refs are covered by the digest.
    """

    return {
        key: value
        for key, value in payload.items()
        if key != "audited_reuse_refs" or value
    }


def _parse_audited_reuse_refs(value: str) -> list[str]:
    refs = [part for part in re.split(r"[\s,]+", value.strip()) if part]
    unknown = sorted(set(refs) - set(AUDITED_SOURCE_REFS))
    if unknown:
        raise BundleError(f"not an audited reuse ref: {', '.join(unknown)}")
    return sorted(set(refs))


def write_staged_bundle_manifest(
    bundle_dir: Path,
    *,
    source_commit: str,
    audited_reuse_refs: str = "",
    source_dirty: bool = False,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Write ``distribution-manifest.json`` for a pre-staged public bundle."""

    bundle = Path(bundle_dir)
    if not bundle.is_dir():
        raise BundleError(f"bundle directory does not exist: {bundle}")
    commit = source_commit.strip()
    if not COMMIT_RE.fullmatch(commit):
        raise BundleError("--bundle-source-commit must be a full Git commit SHA")
    refs = _parse_audited_reuse_refs(audited_reuse_refs)
    files: list[dict[str, Any]] = []
    for path in sorted(bundle.rglob("*")):
        if not path.is_file() or path.name == MANIFEST_NAME:
            continue
        relative = path.relative_to(bundle).as_posix()
        data = path.read_bytes()
        files.append(
            {
                "path": relative,
                "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    generated = _resolve_generated_at(generated_at)
    payload = {
        "schema": MANIFEST_SCHEMA,
        "source_commit": commit,
        "source_dirty": source_dirty,
        "audited_reuse_refs": refs,
        "file_count": len(files),
        "files": files,
    }
    manifest = {
        "schema": payload["schema"],
        "source_commit": payload["source_commit"],
        "source_dirty": payload["source_dirty"],
        "audited_reuse_refs": payload["audited_reuse_refs"],
        "generated_at": generated,
        "file_count": payload["file_count"],
        "files": payload["files"],
        "manifest_digest": manifest_digest(_digest_payload(payload)),
    }
    (bundle / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def print_audited_reuse_refs(source: Path) -> list[str]:
    """Print audited source refs that are ancestors of ``source`` HEAD."""

    commit = _relative_source_commit(Path(source))
    return _audited_reuse_refs(Path(source), commit or "")


def _install_bundle(staged: Path, output: Path) -> None:
    if not output.exists():
        os.replace(staged, output)
        return
    if not any(output.iterdir()):
        output.rmdir()
        os.replace(staged, output)
        return
    backup = Path(tempfile.mkdtemp(prefix=f".{output.name}.backup-", dir=output.parent))
    backup.rmdir()
    os.replace(output, backup)
    try:
        os.replace(staged, output)
    except OSError:
        os.replace(backup, output)
        raise
    shutil.rmtree(backup, ignore_errors=True)


AUDITED_SOURCE_REFS = (
    "4e1536cb0d0875b5a6c50c3033e0bb836817bd68",
    "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2",
    "260fe9effa16346061df520c8f0eff14bcfc5a04",
)


def _audited_reuse_refs(source: Path, source_commit: str) -> list[str]:
    """Audited source commits that are ancestors of the packaged source."""

    if not isinstance(source_commit, str) or not source_commit:
        return []
    audited: list[str] = []
    for ref in AUDITED_SOURCE_REFS:
        try:
            result = subprocess.run(
                ["git", "-C", str(source), "merge-base", "--is-ancestor", ref, source_commit],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0:
            audited.append(ref)
    return audited


def stage_bundle(
    source: Path,
    output: Path,
    *,
    force: bool = False,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    generated_at: str | None = None,
    source_commit: str | None = None,
) -> dict[str, Any]:
    source = Path(source).resolve()
    output = Path(output)
    if max_file_size <= 0:
        raise BundleError("max_file_size must be positive")
    if not source.is_dir():
        raise BundleError(f"source directory does not exist: {source}")

    _check_output_path(source, output, force)
    generated = _resolve_generated_at(generated_at)
    commit = _resolve_source_commit(source, source_commit)
    source_dirty = _source_is_dirty(source)
    candidates = _collect_candidates(source)
    if not candidates:
        raise BundleError("no distribution files matched under the source checkout")

    output.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=f".{output.name}.stage-", dir=output.parent))
    files: list[dict[str, Any]] = []
    try:
        for relative, path in sorted(candidates.items()):
            data, digest, scan_blobs = _read_candidate(
                path, relative, max_file_size
            )
            if any(
                _contains_local_path(blob, source) for blob in scan_blobs
            ):
                raise BundleError(
                    f"{relative} embeds the local checkout path; refusing to stage it"
                )
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            files.append({"path": relative, "sha256": digest, "bytes": len(data)})

        payload = {
            "schema": MANIFEST_SCHEMA,
            "source_commit": commit,
            "source_dirty": source_dirty,
            "audited_reuse_refs": _audited_reuse_refs(source, commit),
            "file_count": len(files),
            "files": files,
        }
        manifest = {
            "schema": payload["schema"],
            "source_commit": payload["source_commit"],
            "source_dirty": payload["source_dirty"],
            "audited_reuse_refs": payload["audited_reuse_refs"],
            "generated_at": generated,
            "file_count": payload["file_count"],
            "files": payload["files"],
            "manifest_digest": manifest_digest(_digest_payload(payload)),
        }
        (staged / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        _install_bundle(staged, output)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    return manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build-action-bundle",
        description=(
            "Stage a deterministic public distribution tree. This tool never "
            "publishes, pushes, tags, or uploads anything."
        ),
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="checkout to stage from (default: this script's repository)",
    )
    parser.add_argument("--out", type=Path, help="new output directory")
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing non-empty output directory",
    )
    parser.add_argument(
        "--max-file-size",
        type=int,
        default=DEFAULT_MAX_FILE_SIZE,
        help=f"refuse files larger than this many bytes (default: {DEFAULT_MAX_FILE_SIZE})",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="ISO-8601 timestamp recorded in the manifest (default: now, or SOURCE_DATE_EPOCH)",
    )
    parser.add_argument(
        "--source-commit",
        default=None,
        help="override the source commit recorded in the manifest",
    )
    parser.add_argument(
        "--print-audited-refs",
        action="store_true",
        help="print audited source refs that are ancestors of --source HEAD",
    )
    parser.add_argument(
        "--bundle-dir",
        type=Path,
        default=None,
        help="write distribution-manifest.json for an already-staged public bundle",
    )
    parser.add_argument(
        "--bundle-source-commit",
        default=None,
        help="source commit recorded by --bundle-dir",
    )
    parser.add_argument(
        "--bundle-audited-refs",
        default="",
        help="space- or comma-separated audited refs recorded by --bundle-dir",
    )
    parser.add_argument(
        "--bundle-source-dirty",
        action="store_true",
        help="record source_dirty=true for --bundle-dir",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.print_audited_refs:
            print(" ".join(print_audited_reuse_refs(args.source)))
            return 0
        if args.bundle_dir is not None:
            if not args.bundle_source_commit:
                parser.error("--bundle-source-commit is required with --bundle-dir")
            manifest = write_staged_bundle_manifest(
                args.bundle_dir,
                source_commit=args.bundle_source_commit,
                audited_reuse_refs=args.bundle_audited_refs,
                source_dirty=args.bundle_source_dirty,
                generated_at=args.generated_at,
            )
            out = str(args.bundle_dir)
        else:
            if args.out is None:
                parser.error("--out is required")
            manifest = stage_bundle(
                args.source,
                args.out,
                force=args.force,
                max_file_size=args.max_file_size,
                generated_at=args.generated_at,
                source_commit=args.source_commit,
            )
            out = str(args.out)
    except BundleError as exc:
        print(f"build-action-bundle: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "out": out,
                "file_count": manifest["file_count"],
                "manifest_digest": manifest["manifest_digest"],
                "source_commit": manifest["source_commit"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
