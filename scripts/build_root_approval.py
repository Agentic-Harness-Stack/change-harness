#!/usr/bin/env python3
"""Build the unsigned C0 root-approval document (ADR 0013 §6 step 2).

This script reads git and two trust-anchor files and writes one JSON object.
It never signs, never calls cosign, and never reads a private key: signing is
``ch root sign``, run by the owner, interactively, with the key on an offline
medium.

It also refuses to write a document that would not verify:

* ``--head`` must equal ``HEAD`` in the checked-out tree. A worktree or
  ``--detach`` checkout pins the bytes being approved; a branch that moved
  between the fetch and the build is exactly the race this check closes.
* ``--head`` must be an ancestor of nothing it cannot see: the result tree is
  read from ``--head`` itself, so the approval binds a tree, not a claim.
* ``--base`` must be the merge base of ``--head`` with ``--main``. ADR 0013 §1:
  the recomputation reads the base tree, so a base that moved with main in the
  same second still fails closed on the verifier's side.

Usage (see ADR 0013 §6 for the full owner flow)::

    python scripts/build_root_approval.py \\
      --repo Agentic-Harness-Stack/change-harness \\
      --base "$BASE" --head "$HEAD" \\
      --base-repo ../change-harness \\
      --gates root/gates.lock --revocations root/revocations.json \\
      --key-id root-2026-01 --ttl 86400 \\
      --out root-approval.json
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from change_harness.verification.root_approval import (  # noqa: E402
    DOCUMENT_NAME,
    MAX_TTL,
    RootApprovalError,
    c0_paths_digest,
    default_classifier,
    load_policy_from_path,
    load_policy_from_tree,
    policy_digest,
)

POLICY_RELATIVE = Path("policies") / "change-harness.policy.json"


class BuildError(RuntimeError):
    """The document cannot be built; nothing was written."""


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if completed.returncode != 0:
        raise BuildError(
            f"git {' '.join(args)} failed: {completed.stderr.strip()}"
        )
    return completed.stdout.strip()


def _changed_paths(repo: Path, base: str, head: str) -> list[str]:
    """Both sides of every rename, so a moved C0 file cannot leave the set."""

    out = git(repo, "diff", "--name-only", "-z", "--no-renames", base, head)
    return [line for line in out.split("\0") if line]


_HARNESS_REF_LINE = re.compile(
    r"^\s*harness-ref:\s*['\"]?([0-9a-f]{40})['\"]?\s*(?:#.*)?$",
    re.MULTILINE,
)
_HARNESS_USES_LINE = re.compile(
    r"^\s*uses:\s*\S*change-harness\S*@([0-9a-f]{40})\s*(?:#.*)?$",
    re.MULTILINE,
)
_BUILTIN_NAMES = ("universal", "default", "change-harness")


def _repo_relative(path: Path, repo: Path) -> str | None:
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return None


def _git_show_optional(repo: Path, spec: str) -> str | None:
    try:
        return git(repo, "show", spec)
    except BuildError:
        return None


def _base_harness_refs(repo: Path, base: str) -> set[str]:
    try:
        listing = git(
            repo, "ls-tree", "-r", "--name-only", base, ".github/workflows"
        )
    except BuildError:
        return set()
    refs: set[str] = set()
    for path in listing.splitlines():
        if not path.endswith((".yml", ".yaml")):
            continue
        text = _git_show_optional(repo, f"{base}:{path}")
        if text is None:
            continue
        for pattern in (_HARNESS_REF_LINE, _HARNESS_USES_LINE):
            refs.update(match.group(1) for match in pattern.finditer(text))
    return refs


def _base_harness_ref(
    args: argparse.Namespace, repo: Path, base: str
) -> str | None:
    explicit = getattr(args, "base_harness_ref", None)
    if explicit:
        return explicit.strip()
    refs = _base_harness_refs(repo, base)
    if len(refs) > 1:
        raise BuildError(
            "base tree workflows pin multiple change-harness refs ("
            + ", ".join(sorted(refs))
            + "); pass --base-harness-ref with the verifier's change-harness commit"
        )
    if len(refs) == 1:
        return next(iter(refs))
    if _git_show_optional(repo, f"{base}:policies/universal.policy.json") is not None:
        return base
    return None


def _harness_repo_for_ref(
    args: argparse.Namespace, repo: Path, ref: str
) -> Path:
    candidates: list[Path] = []
    if getattr(args, "base_repo", None):
        candidates.append(args.base_repo.resolve())
    candidates.extend([repo, REPO.resolve()])
    for candidate in candidates:
        if _git_show_optional(
            candidate, f"{ref}:policies/universal.policy.json"
        ) is not None:
            return candidate
    raise BuildError(
        f"base harness ref {ref} is unavailable in "
        + ", ".join(str(candidate) for candidate in candidates)
        + "; fetch that change-harness commit and point --base-repo at a "
        "change-harness checkout that contains it"
    )


def _extract_builtin_policies(
    harness_repo: Path,
    ref: str,
    policy_document: dict,
    destination: Path,
) -> None:
    names = set(_BUILTIN_NAMES)
    extends = policy_document.get("extends")
    values = [extends] if isinstance(extends, str) else extends if isinstance(extends, list) else []
    for value in values:
        if isinstance(value, str) and "/" not in value and "\\" not in value:
            name = value[:-5] if value.endswith(".json") else value
            if name.endswith(".policy"):
                name = name[:-7]
            if name:
                names.add(name)
    written = 0
    for name in names:
        for filename in (f"{name}.policy.json", f"{name}.json"):
            text = _git_show_optional(harness_repo, f"{ref}:policies/{filename}")
            if text is not None:
                (destination / filename).write_text(text + "\n", encoding="utf-8")
                written += 1
                break
    if written == 0:
        raise BuildError(
            f"base harness policies are unavailable at {ref} in {harness_repo}; "
            "check out/fetch the verifier's change-harness commit and point "
            "--base-repo at that change-harness checkout, or pass "
            "--base-harness-ref <40-char commit> when --base-repo is not the "
            "change-harness repository"
        )


def _load_policy_text(
    text: str,
    relative_path: str,
    builtin_dir: Path | None,
) -> dict:
    with tempfile.TemporaryDirectory(prefix="ch-policy-text-") as raw:
        path = Path(raw) / Path(relative_path).name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return load_policy_from_path(path, builtin_dir=builtin_dir)


def _read_epoch(path: Path, name: str) -> int:
    """Read ``epoch`` from a JSON document or from the flat gates.lock YAML."""

    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise BuildError(f"{name} is unreadable: {exc}") from exc
    if name.endswith(".lock"):
        for line in text.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "epoch":
                try:
                    return int(value.strip())
                except ValueError as exc:
                    raise BuildError(f"{name} epoch is not an integer") from exc
        raise BuildError(f"{name} has no epoch")
    try:
        document = json.loads(text)
        epoch = document["epoch"]
    except (ValueError, KeyError, TypeError) as exc:
        raise BuildError(f"{name} has no readable epoch: {exc}") from exc
    if isinstance(epoch, bool) or not isinstance(epoch, int):
        raise BuildError(f"{name} epoch is not an integer")
    return epoch


def _timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def build(args: argparse.Namespace) -> tuple[dict, dict[str, object]]:
    repo = args.repo_dir.resolve()
    head = git(repo, "rev-parse", "HEAD")
    if head != args.head:
        raise BuildError(
            f"--head {args.head} is not HEAD ({head}); check out the exact PR "
            "head in a disposable worktree before building an approval"
        )
    merge_base = git(repo, "merge-base", args.head, args.main)
    if merge_base != args.base:
        raise BuildError(
            f"--base {args.base} is not the merge base of --head with --main "
            f"({merge_base}); the approval would bind a base the verifier will "
            "not recompute against"
        )
    tree = git(repo, "rev-parse", f"{args.head}^{{tree}}")

    base_repo = args.base_repo.resolve() if args.base_repo else repo
    base_policy_arg = getattr(args, "base_policy", None)
    effective_policy = getattr(args, "policy", None)
    supplied_policy_path: Path | None = None
    supplied_policy_text: str | None = None
    policy_text: str | None = None
    base_policy_path = ""
    base_policy_display = ""
    base_harness_ref: str | None = None
    policy_loaded_from_tree = False

    if base_policy_arg is not None:
        base_file = Path(base_policy_arg).resolve()
        try:
            policy_text = base_file.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise BuildError(f"--base-policy is unreadable: {exc}") from exc
        relative = _repo_relative(base_file, repo)
        base_policy_path = relative or str(base_file)
        base_policy_display = str(base_file)
        if effective_policy is not None:
            supplied_policy_path = Path(effective_policy).resolve()
            try:
                supplied_policy_text = supplied_policy_path.read_text(
                    encoding="utf-8-sig"
                )
            except OSError as exc:
                raise BuildError(f"--policy is unreadable: {exc}") from exc
    elif effective_policy is not None:
        supplied_policy_path = Path(effective_policy).resolve()
        try:
            supplied_policy_text = supplied_policy_path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise BuildError(f"--policy is unreadable: {exc}") from exc
        relative = _repo_relative(supplied_policy_path, repo)
        if relative is None:
            raise BuildError(
                f"--policy {supplied_policy_path} is outside --repo-dir {repo}; "
                "an approval must bind the policy from the PR base tree. Pass "
                "--base-policy <base-tree policy file> explicitly or use a path "
                "inside the checkout whose base commit is being approved."
            )
        base_policy_path = relative
        base_policy_display = str((repo / relative).resolve())
        policy_text = _git_show_optional(repo, f"{args.base}:{relative}")
        if policy_text is None:
            raise BuildError(
                f"base-tree policy is missing at {args.base}:{relative}; "
                f"--policy {supplied_policy_path} cannot be verified against the base commit"
            )
    else:
        base_policy_path = POLICY_RELATIVE.as_posix()
        base_policy_display = str(base_repo / POLICY_RELATIVE)
        policy_text = _git_show_optional(repo, f"{args.base}:{base_policy_path}")
        if policy_text is None:
            policy_path = base_repo / POLICY_RELATIVE
            try:
                policy = load_policy_from_tree(base_repo)
            except RootApprovalError as exc:
                if policy_path.is_file():
                    raise
                raise RootApprovalError(
                    f"base-tree policy is missing: {policy_path}\n"
                    "A consumer checkout does not create this file; the risk "
                    "policy lives in the harness checkout that owns the root. "
                    "Point at it with --base-repo <path to the change-harness "
                    "checkout>, or pass --policy <path to the consumer overlay> "
                    "for a lightweight tree, or place a policy for this tree at "
                    "that path if the consumer is meant to own its own "
                    "classification."
                ) from exc
            policy_loaded_from_tree = True

    if not policy_loaded_from_tree:
        try:
            policy_document = json.loads((policy_text or "").lstrip("\ufeff"))
        except ValueError:
            policy_document = {}
        extends_present = isinstance(policy_document, dict) and "extends" in policy_document
        if extends_present or getattr(args, "base_harness_ref", None):
            base_harness_ref = _base_harness_ref(args, repo, args.base)
            if not base_harness_ref:
                raise BuildError(
                    "cannot determine the base workflow's change-harness universal "
                    f"policy for {base_policy_display}: the base tree pins no "
                    "change-harness ref. Pass --base-harness-ref <40-char commit> "
                    "(with --base-repo pointing at a change-harness checkout that "
                    "contains it) so the expected verifier policy_digest can be "
                    "resolved before signing."
                )
            harness_repo = _harness_repo_for_ref(args, repo, base_harness_ref)
            with tempfile.TemporaryDirectory(prefix="ch-base-builtin-") as raw_builtin:
                builtin_dir = Path(raw_builtin)
                _extract_builtin_policies(
                    harness_repo,
                    base_harness_ref,
                    policy_document if isinstance(policy_document, dict) else {},
                    builtin_dir,
                )
                policy = _load_policy_text(
                    policy_text or "", base_policy_path, builtin_dir
                )
                expected_policy_digest = policy_digest(policy)
                if supplied_policy_text is not None:
                    actual_policy = _load_policy_text(
                        supplied_policy_text, base_policy_path, builtin_dir
                    )
                    actual_policy_digest = policy_digest(actual_policy)
                    if actual_policy_digest != expected_policy_digest:
                        raise BuildError(
                            f"--policy {supplied_policy_path} differs from the base-tree "
                            f"policy at {args.base}:{base_policy_path} "
                            f"(base policy path: {base_policy_display}); expected "
                            f"policy_digest {expected_policy_digest} (base policy resolved "
                            f"with change-harness {base_harness_ref}), actual "
                            f"policy_digest {actual_policy_digest}. Build from the base "
                            "policy or pass --base-policy pointing at the base-tree policy; "
                            "a PR may not approve under a policy it changes."
                        )
        else:
            policy = _load_policy_text(
                policy_text or "", base_policy_path, None
            )
            expected_policy_digest = policy_digest(policy)
            if supplied_policy_text is not None:
                actual_policy = _load_policy_text(
                    supplied_policy_text, base_policy_path, None
                )
                actual_policy_digest = policy_digest(actual_policy)
                if actual_policy_digest != expected_policy_digest:
                    raise BuildError(
                        f"--policy {supplied_policy_path} differs from the base-tree "
                        f"policy at {args.base}:{base_policy_path} "
                        f"(base policy path: {base_policy_display}); expected "
                        f"policy_digest {expected_policy_digest}, actual policy_digest "
                        f"{actual_policy_digest}. Build from the base policy or pass "
                        "--base-policy pointing at the base-tree policy; a PR may not "
                        "approve under a policy it changes."
                    )
    else:
        expected_policy_digest = policy_digest(policy)

    classify = default_classifier(policy)
    paths = _changed_paths(repo, args.base, args.head)

    if args.gates is None or args.revocations is None:
        # A lightweight consumer tree carries neither gates.lock nor a
        # revocations file; its epoch lives in the lightweight policy and must
        # be supplied explicitly. Require the two anchors to be absent
        # together, so a half-specified full-tree call cannot silently take
        # this path.
        if args.gates is not None or args.revocations is not None:
            raise BuildError(
                "--gates and --revocations must be supplied together (a full "
                "root tree) or omitted together (a lightweight tree; pass "
                "--epoch)"
            )
        if args.epoch is None:
            raise BuildError(
                "a lightweight tree has no gates.lock/revocations.json to "
                "read the epoch from; pass --epoch (the lightweight policy's "
                "epoch)"
            )
        epoch = args.epoch
    else:
        epoch = _read_epoch(args.gates, "gates.lock")
        # The verifier reads the live epoch from gates.lock and the revocation
        # list carries the same counter as metadata. gates.lock is the single
        # authority; do not write an epoch the verifier will not compare.
        if args.epoch is not None:
            epoch = args.epoch

    ttl = args.ttl
    if ttl <= 0:
        raise BuildError("--ttl must be positive")
    if timedelta(seconds=ttl) > MAX_TTL:
        raise BuildError(f"--ttl exceeds the 72 hour ceiling ({int(MAX_TTL.total_seconds())}s)")

    now = datetime.now(UTC).replace(microsecond=0)
    return {
        "schema": "change-harness/root-approval/v0.1",
        "repo": args.repo,
        "base_sha": args.base,
        "head_sha": args.head,
        "result_tree_sha": tree,
        "c0_paths_digest": c0_paths_digest(policy, classify, paths),
        "policy_digest": expected_policy_digest,
        "epoch": epoch,
        "nonce": secrets.token_hex(16),
        "approved_at": _timestamp(now),
        "expires_at": _timestamp(now + timedelta(seconds=ttl)),
        "root_key_id": args.key_id,
        # Placeholder, replaced by ``ch root sign`` / the owner. The schema
        # requires the object to exist so a reviewer cannot mistake an unsigned
        # file for a signed one.
        "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "UNSIGNED"},
    }, {
        "base_policy": base_policy_display,
        "base_policy_path": base_policy_path,
        "base_harness_ref": base_harness_ref,
        "policy_digest": expected_policy_digest,
        "changed_paths": len(paths),
        "c0_paths": sum(1 for path in paths if classify(path) == "C0"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the unsigned C0 root-approval document.",
    )
    parser.add_argument("--repo", required=True, help="owner/repo the approval is for")
    parser.add_argument("--base", required=True, help="merge-base commit with --main")
    parser.add_argument("--head", required=True, help="PR head commit; must be HEAD")
    parser.add_argument(
        "--repo-dir", type=Path, default=Path("."),
        help="checkout of --head (default: current directory)",
    )
    parser.add_argument(
        "--base-repo", type=Path, default=None,
        help=(
            "checkout of the base tree (default: --repo-dir). It must contain "
            "policies/change-harness.policy.json, which a consumer checkout "
            "does not create; pass the harness checkout instead."
        ),
    )
    parser.add_argument(
        "--policy", type=Path, default=None,
        help=(
            "effective policy file (e.g. a consumer overlay that extends the "
            "base policy). Required for a lightweight tree; the verifier "
            "loads this same file, so the approval is built over it."
        ),
    )
    parser.add_argument(
        "--base-policy", type=Path, default=None,
        help=(
            "explicit policy file from the PR base tree. When omitted, the "
            "policy is read from --base:--policy (or policies/change-harness.policy.json) "
            "using git; --policy is rejected if it differs from that base blob."
        ),
    )
    parser.add_argument(
        "--base-harness-ref", default=None,
        help=(
            "change-harness commit whose bundled universal policy the base verifier "
            "uses. Derived from base-tree workflow harness-ref/uses pins when omitted; "
            "overlays extending a builtin require it (or an unambiguous pin)."
        ),
    )
    parser.add_argument("--main", default="origin/main", help="main ref (default: origin/main)")
    parser.add_argument(
        "--gates", type=Path, default=None,
        help="root/gates.lock of a full root tree (omit for a lightweight tree)",
    )
    parser.add_argument(
        "--revocations", type=Path, default=None,
        help="root/revocations.json of a full root tree (omit for a lightweight tree)",
    )
    parser.add_argument("--key-id", required=True)
    parser.add_argument(
        "--epoch", type=int, default=None,
        help=(
            "epoch to bind. Read from --gates on a full tree; required "
            "for a lightweight tree (use the lightweight policy's epoch)."
        ),
    )
    parser.add_argument("--ttl", type=int, default=86400, help="seconds (default 86400, max 259200)")
    parser.add_argument(
        "--out", type=Path, default=Path(DOCUMENT_NAME),
        help=f"output path (default: ./{DOCUMENT_NAME}; the file name must stay "
        f"`{DOCUMENT_NAME}` for `ch root sign`'s sidecar to verify)",
    )
    args = parser.parse_args(argv)

    if args.out.name != DOCUMENT_NAME:
        # `verify_root_document` compares the sidecar's `document` field to the
        # file name on disk. A differently named file signs fine and then never
        # verifies; refusing here is cheaper than debugging that later.
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"--out must be named {DOCUMENT_NAME!r} (got {args.out.name!r})",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    try:
        document, summary = build(args)
    except (BuildError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    args.out.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "head_sha": document["head_sha"],
                "result_tree_sha": document["result_tree_sha"],
                **summary,
                "note": "unsigned; sign with `ch root sign --document ...`",
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
