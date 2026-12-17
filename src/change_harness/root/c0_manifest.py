"""Validation for the target C0-Critical manifest.

No manifest is live yet. This module validates a proposed manifest without
reading private keys or writing locks; callers inject signature verification.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

SCHEMA = "change-harness/c0-critical-manifest/v0.1"
KINDS = frozenset({"root", "invariant", "kernel", "merge", "oracle"})
SignatureVerifier = Callable[[bytes, dict[str, Any]], bool]


def canonical_payload(manifest: dict[str, Any]) -> bytes:
    payload = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def load_c0_manifest(path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Load a manifest JSON object without verifying its signature."""
    if not path.is_file():
        return None, [f"manifest not found: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"manifest is unreadable: {exc}"]
    if not isinstance(data, dict):
        return None, ["manifest must be a JSON object"]
    return data, []


def verify_c0_manifest_file(
    path: Path,
    repo: Path,
    verify_signature: SignatureVerifier,
    **kwargs: Any,
) -> list[str]:
    manifest, errors = load_c0_manifest(path)
    if errors or manifest is None:
        return errors
    return verify_c0_manifest(manifest, repo, verify_signature, **kwargs)


def verify_c0_manifest(
    manifest: dict[str, Any],
    repo: Path,
    verify_signature: SignatureVerifier,
    *,
    expected_repo: str | None = None,
    expected_epoch: int | None = None,
    expected_policy_digest: str | None = None,
    expected_root_fingerprint: str | None = None,
    minimum_root_threshold: int = 2,
) -> list[str]:
    errors: list[str] = []
    if manifest.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")
    if expected_repo is not None and manifest.get("repo") != expected_repo:
        errors.append("repo does not match the checkout")
    epoch = manifest.get("epoch")
    if not isinstance(epoch, int) or epoch < 1:
        errors.append("epoch must be a positive integer")
    elif expected_epoch is not None and epoch != expected_epoch:
        errors.append("epoch does not match the expected epoch")
    root_fp = manifest.get("root_fingerprint")
    if not isinstance(root_fp, str) or not root_fp:
        errors.append("root_fingerprint is required")
    elif expected_root_fingerprint is not None and root_fp != expected_root_fingerprint:
        errors.append("root_fingerprint does not match the expected root")
    policy_digest = manifest.get("policy_digest")
    if not isinstance(policy_digest, str) or not policy_digest:
        errors.append("policy_digest is required")
    elif expected_policy_digest is not None and policy_digest != expected_policy_digest:
        errors.append("policy_digest does not match the policy envelope")
    threshold = manifest.get("root_threshold")
    if not isinstance(threshold, dict):
        errors.append("root_threshold must be an object")
    else:
        value = threshold.get("threshold")
        if not isinstance(value, int) or value < minimum_root_threshold:
            errors.append(f"root threshold must be at least {minimum_root_threshold}")
        if not isinstance(threshold.get("key_ids"), list) or len(threshold.get("key_ids", [])) < minimum_root_threshold:
            errors.append("root_threshold key_ids are incomplete")
    kernel = manifest.get("kernel")
    if not isinstance(kernel, dict) or not kernel.get("entrypoint"):
        errors.append("kernel.entrypoint is required")
    actuator = manifest.get("merge_actuator")
    if not isinstance(actuator, dict) or actuator.get("required") is not True:
        errors.append("merge_actuator must be required")
    if isinstance(actuator, dict) and (not actuator.get("app_id") or not actuator.get("check_name")):
        errors.append("merge_actuator app_id/check_name are required")
    oracle = manifest.get("hidden_oracle")
    if not isinstance(oracle, dict) or not oracle.get("image_digest") or not oracle.get("tests_digest"):
        errors.append("hidden_oracle image/tests digests are required")

    paths = manifest.get("c0_paths")
    seen: set[str] = set()
    kernel_paths: set[str] = set()
    if not isinstance(paths, list) or not paths:
        errors.append("c0_paths must be a non-empty list")
        paths = []
    for entry in paths:
        if not isinstance(entry, dict):
            errors.append("c0_paths entry must be an object")
            continue
        raw = entry.get("path")
        kind = entry.get("kind")
        digest = entry.get("sha256")
        if not isinstance(raw, str) or not raw or raw.startswith("/") or ".." in Path(raw).parts:
            errors.append(f"invalid c0 path: {raw!r}")
            continue
        if raw in seen:
            errors.append(f"duplicate c0 path: {raw}")
        seen.add(raw)
        if kind not in KINDS:
            errors.append(f"invalid c0 kind for {raw}: {kind!r}")
        if kind == "kernel":
            kernel_paths.add(raw)
        target = repo / raw
        if not target.is_file():
            errors.append(f"c0 path missing: {raw}")
            continue
        actual = "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()
        if digest != actual:
            errors.append(f"c0 path digest mismatch: {raw}")
    if kernel and isinstance(kernel, dict):
        for kp in kernel.get("paths", []) or []:
            path = kp.get("path") if isinstance(kp, dict) else kp
            if path not in seen:
                errors.append(f"kernel path not in c0_paths: {path}")
    listed_paths: list[str] = [
        str(entry.get("path"))
        for entry in paths
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    ]
    if listed_paths != sorted(listed_paths):
        errors.append("c0_paths must be sorted")
    signature = manifest.get("signature")
    if not isinstance(signature, dict):
        errors.append("signature is required")
    elif not verify_signature(canonical_payload(manifest), signature):
        errors.append("manifest signature is not trusted")
    if errors:
        return errors
    # root threshold + two C0-scoped seat proofs for changes are checked by the
    # C0 approval path; this function intentionally does not create authority.
    return []
