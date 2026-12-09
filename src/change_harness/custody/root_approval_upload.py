"""Put the C0 root approval where the verdict run can read it (ADR 0013 鎼?).

ADR 0013 鎼?b/鎼? fixes *what* the verdict job reads: the ``root-approval``
artifact of its own ``workflow_run`` execution, downloaded by name. It never
fixed *how* those two files get there, and ``workflow_run`` cannot write to the
audited run's artifact set. This module is the missing half.

The channel is chosen from what the repository already is, not from what would
be convenient:

* **No new workflow file.** ``tests/test_layout_contract.py`` pins the exact set
  of files under ``.github/workflows/`` and their triggers, and
  ``gate.GATE_WORKFLOW_FILES`` digests every one of them. A second
  ``workflow_dispatch`` workflow would be a new gate input, a new layout row,
  and a new digest pin -- more moving parts than the thing it carries.
* **No new ref namespace.** ``refs/heads/change-approval/<pr>`` (alternative B)
  is the first place an agent with branch-write rights could try to place bytes,
  which is exactly why ADR 0013 鎼? rejected it.

So the owner starts **the verdict workflow itself** with ``workflow_dispatch``
and the PR number, and passes the two files in that run's ``inputs``. The
dispatched run mints its own ``root-approval`` artifact; the real verdict,
triggered by ``workflow_run``, downloads it by name. The dispatch event carries
the bytes, it does not carry authority: the approval still has to verify against
the PR's live ``base``/``head``/``result_tree_sha`` inside
``verify_documents``.

Everything the approver does is one GitHub API call. Nothing here holds a root
key, and nothing here can make an approval verify: a wrong ``head_sha`` is still
the same fail-closed error.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..root import root_sign
from ..verification.root_approval import (
    DOCUMENT_NAME,
    PR_BINDING_NAME,
    RootApprovalError,
    read_document,
)

#: The artifact name ``verdict.yml`` downloads for a C0 change, and the name the
#: upload path mints. One string, two files, both halves required.
ARTIFACT_NAME = "root-approval"
# The sidecar name comes from the signer, not from string concatenation:
# `ch root sign` writes ``<document-without-.json>.bundle`` because it strips
# the suffix first, so a locally built name pointed at a different file than
# the one the owner had just produced. The artifact keeps its fixed name
# because the workflow downloads by name.
BUNDLE_NAME = root_sign.default_bundle_path(Path(DOCUMENT_NAME)).name
#: The workflow that both uploads and consumes the pair. It is the only file
#: allowed to touch it, so there is one writer and one reader.
VERDICT_WORKFLOW = "verdict.yml"

#: Workflow dispatch names the ref, not a sha. GitHub documents ``ref`` for
#: ``workflow_dispatch`` as "the git reference for the workflow", resolved
#: against branches and tags; ``refs/pull/<n>/merge`` is a generated ref in
#: neither namespace, so it is not a supported target. (This repository's own
#: dispatch history has five accepted runs from 2026-11-22, but those runs do
#: not record which ref was sent, so the previous default's behaviour is
#: unestablished rather than proven broken. The change does not need it proven:
#: a ref that is documented-valid costs nothing and removes the question.)
#:
#: The approved commit does not travel in the ref at all: it travels inside the
#: signed document as ``head_sha``, and the upload job refuses a document that
#: is not the PR's live head. Hence the default is the default branch -- ``main``
#: is where this workflow is guaranteed to exist.
#:
#: The consequence that must not be papered over: the dispatched run's check
#: suite and check runs land on ``main``'s head, not on the PR. A green
#: ``root-approval-upload`` therefore says "the pair was stored", never "this PR
#: is approved" -- the run summary says so too.
DEFAULT_REF = "main"


class UploadError(RuntimeError):
    """The pair cannot be offered; nothing was uploaded."""


@dataclass(frozen=True)
class DispatchPlan:
    """A fully-formed ``workflow_dispatch`` request for one PR."""

    pr: int
    ref: str
    inputs: dict[str, str]

    def payload(self) -> dict[str, Any]:
        # GitHub rejects an unknown input, so only the two declared keys travel.
        return {"ref": self.ref, "inputs": dict(self.inputs)}


def _read_bytes(path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise UploadError(f"{label} is unreadable: {exc}") from exc


def load_pair(document_path: Path, bundle_path: Path) -> tuple[dict[str, Any], bytes, bytes]:
    """Read and shape-check the pair before any network call happens.

    The shape check is the *cheapest* real check and the one that saves the owner
    from a dispatch that turns red three jobs later: a file that is not a
    ``root-approval/v0.1`` object, a ``head_sha`` that is not a commit id, or a
    sidecar whose ``document`` does not name ``root-approval.json`` can never
    verify, so refusing here costs one message instead of one CI cycle.
    """

    try:
        document = read_document(document_path)
    except RootApprovalError as exc:
        raise UploadError(str(exc)) from exc
    data = _read_bytes(document_path, DOCUMENT_NAME)
    bundle = _read_bytes(bundle_path, BUNDLE_NAME)

    if document.get("schema") != "change-harness/root-approval/v0.1":
        raise UploadError(
            "root approval schema is not change-harness/root-approval/v0.1"
        )
    head = document.get("head_sha")
    if not isinstance(head, str) or len(head) != 40:
        raise UploadError("root approval head_sha is not a 40-character commit id")
    try:
        envelope = json.loads(bundle.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UploadError(f"{BUNDLE_NAME} is not valid JSON: {exc}") from exc
    if not isinstance(envelope, dict):
        raise UploadError(f"{BUNDLE_NAME} is not a JSON object")
    if envelope.get("document") != DOCUMENT_NAME:
        # ``ch root sign`` names the file it signed. A sidecar for another file
        # is a different approval; refuse rather than rename it.
        raise UploadError(
            f"{BUNDLE_NAME} names {envelope.get('document')!r}, not {DOCUMENT_NAME!r}"
        )
    return document, data, bundle


def dispatch_plan(
    document_path: Path,
    bundle_path: Path,
    *,
    pr: int,
    ref: str | None = None,
    live_head: str | None = None,
) -> DispatchPlan:
    """Build the dispatch for ``pr`` from an already-signed pair.

    ``live_head`` is the PR's head commit as the forge reports it right now. When
    it is given, an approval for any other head is refused before the dispatch:
    a head that has moved under an approval is the one case where a green
    verdict would be certifying a commit the owner never saw. When it is ``None``
    (no forge read was made) the check is skipped here and still enforced by the
    verdict run against the live head and the permit's ``result_tree_sha``.
    """

    if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
        raise UploadError("PR number must be a positive integer")
    document, data, bundle = load_pair(document_path, bundle_path)
    if live_head is not None:
        approved_head = document.get("head_sha")
        if str(approved_head).lower() != str(live_head).lower():
            raise UploadError(
                f"root approval is for head {approved_head}, but PR #{pr} head is "
                f"{live_head}; the PR moved after the approval was built"
            )
    return DispatchPlan(
        pr=pr,
        ref=_resolve_ref(ref),
        inputs={
            # base64 so the JSON body can carry the bytes unchanged and the
            # workflow can decode without depending on multi-line input support.
            "pr": str(pr),
            "root_approval_b64": base64.b64encode(data).decode("ascii"),
            "root_approval_bundle_b64": base64.b64encode(bundle).decode("ascii"),
        },
    )


def _resolve_ref(ref: str | None) -> str:
    """The ref the dispatch runs on, refusing the one GitHub cannot accept.

    ``workflow_dispatch`` validates its ``ref`` against branches and tags. A
    pull/merge ref passes local review and fails at the API with 422, three
    steps after the owner built and signed a document. Refusing it here turns a
    cycle of CI red into one message, and the message names the fix.
    """

    if ref is None or not str(ref).strip():
        return DEFAULT_REF
    candidate = str(ref).strip()
    if candidate.startswith("refs/pull/"):
        raise UploadError(
            f"ref {candidate!r} is not a workflow_dispatch target: GitHub "
            "resolves dispatch refs against branches and tags, and pull/*/merge "
            "and pull/*/head are in neither namespace. The approved commit "
            "travels in the signed document's head_sha, not in the ref; leave "
            f"--ref unset to use {DEFAULT_REF!r}."
        )
    return candidate


#: ``(workflow_file, body) -> None``. In practice a one-line ``gh api`` or a
#: ``urllib`` POST; injected so the tests never touch the network.
DispatchFn = Callable[[str, Mapping[str, Any]], None]

#: ``(repo, pr) -> live head sha``. In practice ``gh api repos/<repo>/pulls/<pr>
#: --jq .head.sha``; injected so ``--print-plan`` and the tests never read a forge.
HeadFn = Callable[[str, int], str]


def pr_binding_bytes(pr: int) -> bytes:
    """The binding file's exact bytes, written beside the pair in the artifact.

    The document schema is frozen and every C0 path is classified from the base
    tree, so the PR number cannot live in the signed document. It lives next to
    it instead, and the verdict run compares it to the PR it is verifying: a
    pair offered for PR A and picked up while verifying PR B is a refusal, not a
    silently ignored input.
    """

    return (json.dumps({"pr": int(pr)}, sort_keys=True) + "\n").encode("utf-8")


def upload(
    document_path: Path,
    bundle_path: Path,
    *,
    pr: int,
    dispatch: DispatchFn,
    ref: str | None = None,
    workflow: str = VERDICT_WORKFLOW,
    repo: str | None = None,
    head: HeadFn | None = None,
    live_head: str | None = None,
) -> DispatchPlan:
    """Offer the pair to the verdict workflow. Returns the plan that was sent.

    The head an approval must name comes from ``live_head`` when the caller
    already knows it (``ch root upload-approval --head``), else from ``head(repo,
    pr)`` when both ``repo`` and ``head`` are supplied. An approval for any other
    commit is refused before anything is dispatched.
    """

    if live_head is None and head is not None and repo is not None:
        live_head = head(repo, pr)
    if live_head is not None:
        live_head = live_head.strip().lower()
        if not _is_commit_sha(live_head):
            raise UploadError(
                f"PR #{pr} head is not a commit id: {live_head!r}; refusing to "
                "upload an approval that cannot be checked against it"
            )
    plan = dispatch_plan(document_path, bundle_path, pr=pr, ref=ref, live_head=live_head)
    try:
        dispatch(workflow, plan.payload())
    except Exception as exc:  # noqa: BLE001 - the caller reports one error shape
        raise UploadError(f"dispatch of {workflow} failed: {exc}") from exc
    return plan


def _is_commit_sha(value: str) -> bool:
    return len(value) == 40 and all(char in "0123456789abcdef" for char in value)


def artifact_files(directory: Path) -> list[Path]:
    """The files a dispatched run must produce for the verdict job to read them.

    All three or none: ``verify_documents`` treats a missing bundle as the same
    C0 error as a missing document, and the verdict run refuses a pair with no
    PR binding. A half-upload is a red PR with a confusing reason, so this is
    what the workflow re-encodes from the inputs and what the tests assert on.
    """

    document = directory / DOCUMENT_NAME
    bundle = directory / BUNDLE_NAME
    binding = directory / PR_BINDING_NAME
    missing = [path.name for path in (document, bundle, binding) if not path.is_file()]
    if missing:
        raise UploadError(
            "root-approval artifact would be incomplete, missing: "
            + ", ".join(sorted(missing))
        )
    return [document, bundle, binding]
