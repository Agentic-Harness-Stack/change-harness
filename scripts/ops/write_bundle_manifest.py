#!/usr/bin/env python3
"""Write distribution-manifest.json for a pre-staged public image bundle.

The image build copies the same allowlisted public files that
``scripts/ops/build_action_bundle.py`` stages. This helper records their file
hashes and the audited harness refs proven by the build checkout, or prints
those refs for the container build arguments.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _bundle_builder() -> Any:
    script = Path(__file__).with_name("build_action_bundle.py")
    spec = importlib.util.spec_from_file_location("change_harness_build_action_bundle", script)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git_output(source: Path, *args: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(source), *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def _audited_refs_from_git(source: Path) -> list[str]:
    builder = _bundle_builder()
    commit = _git_output(source, "rev-parse", "--verify", "HEAD")
    if not commit or not builder.COMMIT_RE.fullmatch(commit):
        return []
    refs: list[str] = []
    for ref in builder.AUDITED_SOURCE_REFS:
        try:
            completed = subprocess.run(
                ["git", "-C", str(source), "merge-base", "--is-ancestor", ref, commit],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if completed.returncode == 0:
            refs.append(ref)
    return refs


def _parse_refs(value: str, builder: Any) -> list[str]:
    allowed = set(builder.AUDITED_SOURCE_REFS)
    refs = [part for part in re.split(r"[\s,]+", value.strip()) if part]
    unknown = sorted(set(refs) - allowed)
    if unknown:
        raise SystemExit(f"not an audited reuse ref: {', '.join(unknown)}")
    return sorted(set(refs))


def _write_manifest(args: argparse.Namespace) -> None:
    builder = _bundle_builder()
    bundle = Path(args.bundle)
    if not bundle.is_dir():
        raise SystemExit(f"bundle directory not found: {bundle}")
    source_commit = args.source_commit.strip()
    if not builder.COMMIT_RE.fullmatch(source_commit):
        raise SystemExit("--source-commit must be a full Git commit SHA")
    source_dirty = args.source_dirty == "true"
    audited_refs = _parse_refs(args.audited_reuse_refs, builder)
    files: list[dict[str, Any]] = []
    for path in sorted(bundle.rglob("*")):
        if not path.is_file() or path.name == builder.MANIFEST_NAME:
            continue
        relative = path.relative_to(bundle).as_posix()
        data = path.read_bytes()
        files.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    payload = {
        "schema": builder.MANIFEST_SCHEMA,
        "source_commit": source_commit,
        "source_dirty": source_dirty,
        "audited_reuse_refs": audited_refs,
        "file_count": len(files),
        "files": files,
    }
    generated = args.generated_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest = {
        "schema": payload["schema"],
        "source_commit": payload["source_commit"],
        "source_dirty": payload["source_dirty"],
        "audited_reuse_refs": payload["audited_reuse_refs"],
        "generated_at": generated,
        "file_count": payload["file_count"],
        "files": payload["files"],
        "manifest_digest": builder.manifest_digest(payload),
    }
    (bundle / builder.MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="write-bundle-manifest")
    parser.add_argument("--bundle")
    parser.add_argument("--source-commit")
    parser.add_argument("--audited-reuse-refs", default="")
    parser.add_argument("--source-dirty", choices=("true", "false"), default="false")
    parser.add_argument("--generated-at")
    parser.add_argument("--print-audited-refs", action="store_true")
    parser.add_argument("--source", default=".")
    args = parser.parse_args(argv)
    if args.print_audited_refs:
        print(" ".join(_audited_refs_from_git(Path(args.source))))
        return 0
    if not args.bundle or not args.source_commit:
        parser.error("--bundle and --source-commit are required unless --print-audited-refs is used")
    _write_manifest(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
