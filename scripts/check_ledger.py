"""Verify a ledger events file.

Checks the hash chain (each event's ``prev`` is the sha256 of the text before it),
sequence numbering, and CONSUMED/MERGED/FAILED linkage. With ``--repo`` it also
anchors every merge event to git history: the named merge commit must exist, be an
ancestor of the branch, and have the recorded result tree.

It reads files; it never writes to the ledger or the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.verification.ledger import (  # noqa: E402
    check_ledger_text,
    parse_events,
)
from change_harness.verification.ledger_trust import (  # noqa: E402
    resolve_ledger_trusted_keys,
)

# Ledger lines written before the merge_style rule existed. Each is pinned by the
# sha256 of its serialised line, so the exemption covers exactly the events that
# predate the rule: a re-forged history does not reproduce these hashes and gets no
# exemption. This is the same pattern the legacy prefix uses, applied to a rule that
# was added later than the events it judges.
PRE_MERGE_STYLE_LINE_SHA256 = frozenset((
    "4b6d5249bb960b0123e4f91dc9ab31431967fffc4df127333beea832f997a595",
    "b492a55b987e8a1a4fd78548c100d718f609935c421151fe2b4ee101bd4d812d",
    "56a3f41faf3b61c7f491384b2ad05a3fbeaec8bee804aa465efe36b132ca6a86",
    "93e547b85660da0e503933e7b23e7d81e5039e06a33acdbe237c81567c3212aa",
    "e98d91ba5490ef476bf9579fd60df7ece9b50f48290931fd602fc4f3200f72b1",
    "89f51a107adb22e929c789f227693ef849681f71b00eaaa27227fcd74a69e8e8",
    "9f6e7046457499abed3bd2e9c9a49274daaec0758992932cae6fdcbf8da11e4b",
    "ef3760af9259533d01ad0bc15325c351618fa02cd0b66a8267780ca28fdd6f54",
    "a2dbe08c0af1b59788d664b4ae1515191602a92eb23fe409fa76115efc9af754",
    "b47663cccfd003269cb2ffdde1e909a77a9ea63c634be427d40cc9eb91dff62d",
    "37aaa9b59b27b705e0103b1df034a4a6e65d57bc29abbefb06b5815d87e43a5d",
    "eb97ccd2d94b6a1d3fe74c19602917d8ffcbb7a1e01f1e0f71f172e0c6f1921e",
    "17466bc660c7a2ddacc0d112c701916cedf4e824499e996a90a38086f2073274",
    "39cd277c196aeb958f851b20d7d46ea36c9837fd5dbc21073c2bda765568dd3f",
    "e3573b4ef2a0b4f7e30dace484339d6d877b411a83ab7546bf7090e8cc93a25e",
    "a2b6ebc88f25bc75b2856c3a471ffc0917962a746a77bdef0dbca883e74de34d",
    "aba776ab945d3754c4718bca3956d691aad160a26e53dc43c74474669fc25e91",
    "86828fb74f1acc04977fafcb849ccb319a2b284ed0d54359d293f2be2bc4d5b4",
    "4e562a6d8697922b524596d5f7b69aa7fedc4486b706980f7915b70c65d00e32",
    "42ab9a4b5b4988f21ce9d51e8a4115d279840c6a06d2373857fa4c23f649f047",
    "289d60f0b1db092253c534360b8c6951f27f9940d4244c6f90a563256d88ce63",
    "9cb2480d9c6906f677e01b7ec51c89dc7ead789888b3d03fc4b976c0cc3b712c",
    "8415d521b27da7608346f7cd5f7880c6bc21106b11992911988daace43f2aa1c",
    "ace4c7e75c3991de7fd93a62f2d1622cffcbd5972b7590a007fb9e5b66bb61dd",
    "c69ba5f370a9116f55f62abba265c9d9fba6e043de84f547eb09da15bf1c9d89",
    "b96c2ad456a9834a22e365adffab754ae08bd015b5aeb0ac8e961d76da628044",
    "2f0b73ffb6c4abcab52a2d998267ea939787b32b3ecec509cda45e7b51949516",
    "1817e82317a03b7eb989c007d48176bcfc709fa3cdf107b27b73537ed81f1745",
))


Runner = Callable[..., object]
_PR_SUBJECT = re.compile(r"\(#(?P<pr>\d+)\)\s*$")
_MERGE_PR_SUBJECT = re.compile(r"\bMerge pull request #(?P<pr>\d+)\b")


def _git(git: str, repo: Path, *args: str, runner: Runner | None = None):
    run = runner or subprocess.run
    return run(
        [git, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def verify_anchors(
    text: str,
    *,
    repo: Path,
    branch: str,
    repo_name: str | None = None,
    git: str = "git",
    runner: Runner | None = None,
) -> list[str]:
    """Anchor protocol-era merge events to commits that exist and match.

    Legacy events (no ``consumed_seq``) are exempt because the chain check pins
    their exact bytes. Every other MERGED must name a merge commit that exists, is
    on the branch, has two parents, contains the recorded head as a parent, and
    carries the recorded result tree.
    """

    errors: list[str] = []
    present = _git(git, repo, "rev-parse", "--verify", f"{branch}^{{commit}}", runner=runner)
    if getattr(present, "returncode", 1) != 0:
        return [f"branch {branch} is not available in the repository"]
    for index, event, raw_line in parse_events(text):
        if event.get("type") != "MERGED" or "consumed_seq" not in event:
            continue
        commit = event.get("merge_commit_sha")
        tree = event.get("result_tree_sha")
        head = event.get("head_sha")
        if not all(isinstance(value, str) and value for value in (commit, tree)):
            errors.append(f"line {index} has an incomplete merge anchor")
            continue
        if not isinstance(head, str) or not head:
            # head_sha is a required schema field; a MERGED event whose anchor does
            # not name the reviewed commit cannot be tied to anything.
            errors.append(f"line {index} has no head_sha to bind to the merge")
            continue
        if repo_name is not None and event.get("repo") != repo_name:
            errors.append(f"line {index} names a repository other than {repo_name}")
        exists = _git(git, repo, "cat-file", "-e", f"{commit}^{{commit}}", runner=runner)
        if getattr(exists, "returncode", 1) != 0:
            errors.append(f"line {index} names a merge commit that is not in the repository")
            continue
        actual = _git(git, repo, "rev-parse", f"{commit}^{{tree}}", runner=runner)
        if (getattr(actual, "stdout", "") or "").strip() != tree:
            errors.append(f"line {index} records a result tree that the commit does not have")
        reachable = _git(
            git, repo, "merge-base", "--is-ancestor", commit, branch, runner=runner
        )
        if getattr(reachable, "returncode", 1) != 0:
            errors.append(f"line {index} names a merge commit that is not on {branch}")
        errors.extend(
            _head_binding_errors(
                index, event, raw_line=raw_line, git=git, repo=repo, runner=runner
            )
        )
    return errors


def _head_binding_errors(index, event, *, raw_line, git, repo, runner):
    """Tie ``head_sha`` to the merge commit it is recorded against.

    A MERGED event asserts that a specific reviewed commit became a specific commit on
    the branch. Recording both shas is not the same as proving they are related: before
    this check, an event could name any ``head_sha`` at all and still pass, because only
    the merge commit and its tree were verified.

    The verifiable relation depends on how the forge merged:

    * A merge commit has two parents, and the second one is the head that was reviewed.
      That is checkable, and it is what this requires.
    * A squash or rebase produces a commit whose parent is the old branch tip; the
      reviewed head is not reachable from it except through the PR's own records. No
      local git fact can prove the relation, so the event must say so rather than be
      silently accepted.

    So the rule is: two-parent commits must name their second parent as ``head_sha``;
    a single-parent commit must carry ``merge_style`` naming the non-merge style, which
    records that the binding is unverifiable here instead of pretending it held.
    """
    commit = event["merge_commit_sha"]
    head = event["head_sha"]
    style = event.get("merge_style")

    # A line written before this rule cannot satisfy it. The exemption is keyed on the
    # line's own digest, so it covers exactly those events and nothing a later edit
    # could produce. The commit and tree checks below still apply to them.
    pre_rule = hashlib.sha256(raw_line.encode("utf-8")).hexdigest() in \
        PRE_MERGE_STYLE_LINE_SHA256

    parents_out = _git(git, repo, "rev-list", "--parents", "-n", "1", commit,
                      runner=runner)
    if getattr(parents_out, "returncode", 1) != 0:
        return [f"line {index} cannot read the parents of its merge commit"]
    parents = (getattr(parents_out, "stdout", "") or "").split()[1:]

    errors: list[str] = []
    if len(parents) == 2:
        if parents[1] != head:
            errors.append(
                f"line {index} names head_sha {head[:12]}, but the merge commit's "
                f"second parent is {parents[1][:12]}"
            )
        if not pre_rule:
            errors.extend(
                _pr_binding_errors(
                    index, event, commit, style=style, git=git, repo=repo,
                    runner=runner,
                )
            )
        return errors

    if style in ("squash", "rebase"):
        head_exists = _git(git, repo, "cat-file", "-e", f"{head}^{{commit}}",
                           runner=runner)
        if getattr(head_exists, "returncode", 1) != 0:
            errors.append(
                f"line {index} declares a {style} merge but head_sha {head[:12]} "
                "is not a commit in the repository"
            )
        if not pre_rule:
            errors.extend(
                _pr_binding_errors(
                    index, event, commit, style=style, git=git, repo=repo,
                    runner=runner,
                )
            )
        return errors

    if pre_rule:
        # Predates the rule. Demanding a field nobody could have written would fail
        # every historical line without distinguishing a good one from a bad one.
        return []
    return [
        f"line {index} has {len(parents)} parent(s), so head_sha cannot be checked "
        "against them; a non-merge commit must name merge_style as squash or rebase"
    ]


def _pr_binding_errors(index, event, commit, *, style, git, repo, runner):
    """Tie the recorded PR number to the commit the forge actually created.

    A MERGED event names ``pr`` and ``merge_commit_sha``. The head and tree were
    already bound to the commit, but the PR number was not: an event could name
    PR 1 while recording the squash commit of PR 2, and every field would still
    verify. GitHub squash/rebase subjects end in ``(#N)``; GitHub merge commits
    say ``Merge pull request #N``. A protocol-era event whose commit carries no
    such marker cannot prove which PR it came from and is refused.
    """

    pr = event.get("pr")
    if type(pr) is not int or pr < 1:
        return [f"line {index} has no usable PR number to bind to its commit"]
    subject_out = _git(git, repo, "log", "-1", "--format=%s", commit,
                       runner=runner)
    if getattr(subject_out, "returncode", 1) != 0:
        return [f"line {index} cannot read the subject of its merge commit"]
    subject = (getattr(subject_out, "stdout", "") or "").strip()
    match = _PR_SUBJECT.search(subject)
    if match is None:
        match = _MERGE_PR_SUBJECT.search(subject)
    if match is None:
        return [
            f"line {index} cannot bind PR {pr} to a commit whose subject names "
            "no PR number"
        ]
    recorded = int(match.group("pr"))
    if recorded != pr:
        return [
            f"line {index} records PR {pr}, but its merge commit is for PR "
            f"{recorded}"
        ]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-ledger")
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument(
        "--repo",
        required=True,
        type=Path,
        help="repository to anchor merge events against (mandatory: a chain "
        "check without git anchors must never report success)",
    )
    parser.add_argument("--branch", default="origin/main")
    parser.add_argument("--repo-name")
    parser.add_argument("--git", default="git")
    parser.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="verify every event signature against this trusted Ed25519 key; "
        "repeat for earlier signers",
    )
    parser.add_argument(
        "--trust-policy",
        type=Path,
        help="trust-policy.json carrying a root-pinned ledger public key",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        help="deployment root used to resolve the policy's public_key paths "
        "(defaults to --repo)",
    )
    parser.add_argument(
        "--revocations",
        type=Path,
        help="revocation list JSON; signed events using a revoked key_id are refused",
    )
    args = parser.parse_args(argv)
    try:
        text = args.events.read_bytes().decode("utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read ledger: {exc}"}, indent=2), file=sys.stderr)
        return 2
    try:
        if args.ledger_trusted_key or args.trust_policy is not None:
            trusted_keys = resolve_ledger_trusted_keys(
                args.ledger_trusted_key,
                policy_path=args.trust_policy,
                root_dir=args.root_dir or args.repo,
                require_policy_anchor=args.trust_policy is not None,
            )
        else:
            trusted_keys = None
    except ValueError as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, indent=2),
            file=sys.stderr,
        )
        return 2
    revoked_key_ids: list[str] = []
    if args.revocations is not None:
        try:
            revocation_doc = json.loads(args.revocations.read_text(encoding="utf-8"))
            revoked = revocation_doc.get("revoked") if isinstance(revocation_doc, dict) else None
            if not isinstance(revoked, list):
                raise ValueError("revocation list must carry a revoked array")
            for index, entry in enumerate(revoked):
                key_id = entry.get("key_id") if isinstance(entry, dict) else None
                if not isinstance(key_id, str) or not key_id.strip():
                    raise ValueError(f"revocation {index} is missing key_id")
                revoked_key_ids.append(key_id)
        except (OSError, ValueError) as exc:
            print(
                json.dumps(
                    {"ok": False, "error": f"cannot read revocations: {exc}"},
                    indent=2,
                ),
                file=sys.stderr,
            )
            return 2
    errors, legacy = check_ledger_text(
        text, trusted_keys=trusted_keys, revoked_key_ids=revoked_key_ids
    )
    # Anchors are unconditional now that --repo is required. Previously the
    # output could say {"ok": true, "anchors": "skipped"}, which let a caller
    # treat an unverified chain as valid; that state no longer exists.
    anchors = "checked"
    errors.extend(
        verify_anchors(
            text,
            repo=args.repo,
            branch=args.branch,
            repo_name=args.repo_name,
            git=args.git,
        )
    )
    events = len([line for line in text.splitlines() if line.strip()])
    print(
        json.dumps(
            {
                "ok": not errors,
                "events": events,
                "legacy_events": legacy,
                "anchors": anchors,
                "signatures": "verified" if trusted_keys else "not-checked",
                "errors": errors,
            },
            indent=2,
        )
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
