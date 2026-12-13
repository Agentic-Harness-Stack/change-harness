from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from .verification.ledger import (
    LocalLedger,
    load_signing_key,
    parse_trusted_keys,
)
from .report import build_report, write_report
from .verification.signature import CosignVerifier
from .verification.verify import (
    load_live_bindings,
    load_live_bindings_lightweight,
    strict_json_loads,
    verify_documents,
)

def _read(path: Path) -> tuple[bytes, dict]:
    data = path.read_bytes()
    # Fail closed on ambiguous JSON: duplicate keys and non-finite constants
    # make the signed bytes and the parsed object mean different things to
    # different readers. A ValueError here must be caught by the caller and
    # surfaced as a structured refusal, never as a last-wins decision.
    return data, strict_json_loads(data.decode("utf-8-sig"))

def _live_trust_bindings(args: argparse.Namespace) -> tuple[dict | None, list[str]]:
    """Load the live anchors, failing closed as a verification error.

    A missing or unreadable anchor set means the permit cannot be shown to be
    current, so the report must carry that error rather than silently skipping
    the comparison.
    """

    try:
        if args.lightweight_policy is not None:
            return load_live_bindings_lightweight(args.lightweight_policy), []
        return load_live_bindings(args.gates, args.revocations), []
    except (ValueError, OSError, TypeError, AttributeError) as exc:
        # ``load_live_bindings_lightweight`` raises TypeError for a non-int
        # epoch and AttributeError when the JSON top level is not an object
        # (``policy.get(...)``). Both mean the live anchors cannot be shown to
        # be current, so they belong in the verification report rather than in
        # a traceback that escapes before ``--report-out`` is written. The
        # product CLI already handles these; this admission entrypoint must
        # stay in step with it.
        return None, [f"live trust anchors unavailable: {exc}"]

def _verify_signature(
    payload: bytes,
    bundle: Path | None,
    public_key: Path | None,
    key_digest: str | None,
    cosign: str,
    label: str,
) -> tuple[bool, list[str]]:
    if bundle is None:
        return False, []
    if public_key is None:
        return False, [f"{label} signature bundle requires a public key"]
    if not key_digest:
        return False, [f"{label} signature bundle requires a trusted public key digest"]
    result = CosignVerifier(public_key, cosign, key_digest).verify_bytes(payload, bundle)
    if result.ok:
        return True, []
    return False, [f"{label} signature verification failed: {result.detail}"]

def _ledger_key_material(
    args: argparse.Namespace, *, require_signing: bool
) -> tuple[object | None, dict[str, str] | None]:
    trusted = parse_trusted_keys(
        getattr(args, "ledger_trusted_key", []) or []
    )
    path = getattr(args, "ledger_key_file", None)
    if path is None:
        if require_signing:
            raise ValueError("--ledger-key-file is required for a signed ledger")
        return None, trusted or None
    name = getattr(
        args, "ledger_passphrase_env", "CHANGE_HARNESS_LEDGER_PASSPHRASE"
    )
    passphrase = os.environ.get(name) if isinstance(name, str) else None
    if not passphrase:
        raise ValueError(
            f"ledger passphrase environment variable {name} is not set or empty"
        )
    key = load_signing_key(path, passphrase)
    trusted.setdefault(key.key_id, key.public_key_b64)
    return key, trusted


def _open_ledger(
    args: argparse.Namespace,
    ledger_dir: Path,
    *,
    require_signing: bool = False,
) -> tuple[LocalLedger, dict[str, str] | None]:
    key, trusted = _ledger_key_material(args, require_signing=require_signing)
    if key is not None and trusted:
        ledger = LocalLedger(ledger_dir, signing_key=key, trusted_keys=trusted)
    elif key is not None:
        ledger = LocalLedger(ledger_dir, signing_key=key)
    elif trusted:
        ledger = LocalLedger(ledger_dir, trusted_keys=trusted)
    else:
        ledger = LocalLedger(ledger_dir)
    return ledger, trusted


def _ledger_epoch_floor(
    ledger_dir: Path | None, trusted_keys: dict[str, str] | None = None
) -> int | None:
    if ledger_dir is None:
        return None
    if trusted_keys:
        return LocalLedger(ledger_dir, trusted_keys=trusted_keys).max_epoch()
    return LocalLedger(ledger_dir).max_epoch()

def _add_root_approval_arguments(parser: argparse.ArgumentParser) -> None:
    """ADR 0013 §4c: the C0 approval pair, plus the trust anchors it needs.

    The approval is read only when the permit's ``risk_class`` is ``C0``. The
    other arguments are the trust anchors the approval is checked against: the
    base tree the digests are recomputed from, the trustee key id, and the
    cosign binary. There is no default for any of them that would make an
    unapproved C0 change pass.
    """

    parser.add_argument(
        "--root-approval",
        type=Path,
        help="root-approval document (required for a C0 permit)",
    )
    parser.add_argument(
        "--root-approval-bundle",
        type=Path,
        help="ch root sign sidecar for --root-approval (required with it)",
    )
    parser.add_argument(
        "--base-tree",
        type=Path,
        help="base-tree checkout; digests and the schema are read from here",
    )
    parser.add_argument(
        "--root-key-id",
        help="trusted root key id from root/trustees.yaml (required for C0)",
    )
    parser.add_argument(
        "--head-tree",
        type=Path,
        default=None,
        help=(
            "checkout of the change being verified. Required for the root "
            "establishment path, which compares base against head; without it "
            "the establishment path declines to judge and every C0 change fails "
            "exactly as before"
        ),
    )
    parser.add_argument(
        "--mechanism-dir",
        type=Path,
        default=None,
        help=(
            "the executing mechanism's checkout ($GITHUB_ACTION_PATH): an "
            "establishment record is read from here and nowhere else (ADR "
            "0033). Defaults to $GITHUB_ACTION_PATH; absent, an attested "
            "establishment declines to judge and no other path is affected"
        ),
    )
    parser.add_argument(
        "--establishment-deployment",
        default=None,
        help=(
            "the deployment's own resolved name, compared to the establishment "
            "record's deployment field. Never read from the record"
        ),
    )
    parser.add_argument(
        "--establishment-owner",
        default=None,
        help=(
            "the actor entitled to install a root, as established by the caller "
            "from a token - never from a commit message or a document field. "
            "This is only asking whether this login MAY act on --repository; "
            "it does not prove the login is who pushed. Absent, the "
            "establishment path declines to judge"
        ),
    )
    parser.add_argument(
        "--repository",
        default=None,
        help=(
            "the repository being changed, as owner/name. The establishment "
            "path asks --gate-token whether the actor may act on THIS "
            "repository; naming it explicitly keeps the question from being "
            "answered about a fork or about whatever the checkout is pointing at"
        ),
    )
    parser.add_argument(
        "--gate-token",
        default=None,
        help=(
            "token used to ask GitHub whether the establishment owner may act "
            "on --repository (default: $GITHUB_TOKEN). Never passed to the "
            "verifier itself, so it cannot leak into evidence"
        ),
    )
    parser.add_argument(
        "--root-public-key",
        type=Path,
        default=Path("root/trustees.public.pem"),
        help="pinned root public key (default: root/trustees.public.pem)",
    )
    parser.add_argument(
        "--root-ledger",
        type=Path,
        default=None,
        help=(
            "local copy of the ledger's events.jsonl, used to answer whether "
            "the root the base tree pins was ever used. Without it the ledger "
            "is taken from --ledger-dir, then the GitHub ledger branch of "
            "--repository; if none is readable, the establishment path treats "
            "the ledger as absent, which refuses a keyless retirement"
        ),
    )
    parser.add_argument(
        "--root-public-key-digest",
        help="trusted root public key digest (default: gates.lock schemas.public-key)",
    )
    parser.add_argument(
        "--root-approval-paths",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "a changed path of the change this approval covers (repeatable); "
            "the C0 set is recomputed over these"
        ),
    )
    parser.add_argument(
        "--root-approval-pr",
        help=(
            "the PR whose verdict is being produced; compared to the PR number "
            "[in brackets] the artifact was uploaded for. Without it, the "
            "approval is still bound to repo/base/head/tree"
        ),
    )
    parser.add_argument(
        "--root-approval-policy",
        type=Path,
        default=None,
        help=(
            "effective policy file the gate classifies with (e.g. a consumer "
            "overlay); defaults to the base-tree policy"
        ),
    )
    parser.add_argument(
        "--root-approval-schema",
        type=Path,
        default=None,
        help="root-approval schema file; defaults to the base-tree schema",
    )

def _gates_lock_value(gates: Path, *keys: str) -> str | None:
    """Read a scalar from ``root/gates.lock`` (flat ``key: value`` lines)."""

    try:
        text = gates.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    for name in keys:
        match = re.search(r"^\s*%s:\s*(\S+)\s*$" % re.escape(name), text, re.MULTILINE)
        if match is not None:
            return match.group(1)
    return None

def _gates_lock_section_value(gates: Path, section: str, key: str) -> str | None:
    r"""Read ``<key>: value`` only from under the top-level ``<section>:`` block.

    ``_gates_lock_value`` is segment-blind: a bare ``^\s*key:`` search matches
    the *first* occurrence anywhere in the file, regardless of which section it
    lives in. ``root/gates.lock`` has both ``schemas.public-key`` (a JSON-schema
    digest) and ``root.public_key_digest`` (the root signing key digest). The
    schema pin is unrelated to the root key and may legitimately change, so a
    segment-blind lookup can silently feed the wrong digest to C0 verification
    and turn every root approval red. Scope the lookup to the owning section so
    the two can never be confused.
    """

    try:
        text = gates.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    current: str | None = None
    indent: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = len(line) - len(line.lstrip())
        if leading == 0:
            # Top-level ``<section>:`` header (value, if any, is ignored).
            header = stripped.split(":", 1)[0] if ":" in stripped else None
            current = header
            indent = None
            continue
        if current != section:
            continue
        if indent is None:
            indent = leading
        if leading != indent:
            continue
        name, sep, value = stripped.partition(":")
        if sep and name.strip() == key and value.strip():
            return value.strip().split()[0]
    return None

def _establishment_authority(
    args: argparse.Namespace,
) -> Callable[[str | None], bool | None] | None:
    """Build the "may this actor act on this repository" question, or nothing.

    `None` when no actor is claimed or nothing can answer: the establishment
    path then declines to judge, which is the same outcome as today's refusal.

    The question is pinned to the repository named by ``--repository`` and the
    token in ``--gate-token``. Both are arguments rather than environment reads
    for one reason: a pull request can influence its own environment, and the
    answer here decides whether a root may be installed. The caller has to name
    the repository being changed; nothing in the diff does.

    Only ``admin`` and ``maintain`` count. ``write`` is not enough to install a
    root: it lets an account push a branch, not change the repository's trust
    configuration. A role that the API does not report is ``None`` (unknown),
    not ``False`` (refused), so a network failure declines to judge rather than
    reporting an entitlement that was never checked. Both refuse, and the
    difference is what the caller gets told.
    """

    repository = getattr(args, "repository", None)
    token = getattr(args, "gate_token", None) or os.environ.get("GITHUB_TOKEN")
    if not repository or not token:
        return None

    permitted = {"admin", "maintain"}

    def ask(actor: str | None) -> bool | None:
        if not actor:
            return None
        url = "https://api.github.com/repos/%s/collaborators/%s/permission" % (
            repository, urllib.parse.quote(str(actor), safe=""))
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.load(response)
        except (urllib.error.URLError, OSError, ValueError):
            return None
        role = payload.get("role_name") if isinstance(payload, dict) else None
        if role not in permitted and role != "admin":
            return False
        return True

    return ask

def _root_approval_inputs(
    args: argparse.Namespace, permit: dict
) -> dict:
    """Collect the keyword arguments ``verify_documents`` needs for a C0 permit.

    Returns an empty dict for a non-C0 permit so the approval path costs
    nothing on the hot path. For C0, a missing input is passed through as its
    absence: ``verify_documents`` turns absence into the C0 error, which is the
    fail-closed behaviour ADR 0013 requires. This function never guesses a key
    id, an epoch, or a public key digest.
    """

    if str(permit.get("risk_class") or "").strip().upper() != "C0":
        return {}

    from .verification import root_approval as approval_module

    lightweight = args.lightweight_policy is not None
    if lightweight:
        # The signed lightweight policy is the single trust anchor and carries
        # the epoch directly; there is no gates.lock to read it from.
        try:
            policy_object = json.loads(
                args.lightweight_policy.read_text(encoding="utf-8-sig")
            )
            vote_epoch = policy_object.get("epoch")
        except (OSError, ValueError, TypeError, AttributeError):
            # A non-object top level makes ``policy_object.get`` raise
            # AttributeError. Degrade to "no epoch" so verify_documents
            # surfaces a normal C0 error (ADR 0013) instead of crashing the
            # whole command; ``_live_trust_bindings`` already reports the
            # binding failure. Matches the product CLI's implementation.
            vote_epoch = None
    else:
        vote_epoch = _gates_lock_value(args.gates, "epoch")
    # The root public-key digest is the sha256 of the root signing key. It is
    # pinned at ``root.public_key_digest`` and MUST be read from the ``root:``
    # section only: ``schemas.public-key`` is an unrelated JSON-schema digest
    # that a segment-blind lookup would otherwise pick up first.
    public_key_digest = args.root_public_key_digest or _gates_lock_section_value(
        args.gates, "root", "public_key_digest"
    )
    document = None
    bundle = None
    if args.root_approval is not None:
        try:
            _, document = _read(args.root_approval)
        except (OSError, ValueError):
            # Surfaced as a normal C0 error by verify_documents below.
            document = None
    if args.root_approval_bundle is not None:
        try:
            _, bundle = _read(args.root_approval_bundle)
        except (OSError, ValueError):
            bundle = None

    root_approval_epoch = None
    if isinstance(vote_epoch, int) and not isinstance(vote_epoch, bool):
        root_approval_epoch = int(vote_epoch)
    elif vote_epoch is not None:
        try:
            root_approval_epoch = int(vote_epoch)
        except (TypeError, ValueError):
            root_approval_epoch = None

    # A C0 permit carries the anchor comparison itself; if we cannot see the
    # live anchor, the C0 branch must report that rather than pass.
    from .root import root_sign

    verifier = None
    cosign_ready = shutil.which(args.cosign) is not None or Path(args.cosign).exists()
    if args.root_public_key is None or not args.root_public_key.is_file():
        verifier = None
    elif not cosign_ready:
        verifier = None
    elif lightweight:
        # In the lightweight layout the root public key is itself the top
        # trust anchor on the protected branch: nothing above it can pin its
        # digest, so it is used directly rather than checked against a digest.
        verifier = root_sign.cosign_verifier(args.cosign, args.root_public_key)
    elif public_key_digest:
        actual = "sha256:" + hashlib.sha256(
            args.root_public_key.read_bytes()
        ).hexdigest()
        if actual == public_key_digest:
            verifier = root_sign.cosign_verifier(args.cosign, args.root_public_key)

    return {
        "root_approval": document,
        "root_approval_bundle": bundle,
        "root_cosign_verifier": verifier,
        # The identity of the key the verifier was built against, so the
        # establishment path can refuse a recovery unless it is the *base*
        # root's key. In the lightweight layout the key is the anchor itself;
        # otherwise the caller's pinned digest is what the verifier was
        # checked against.
        "root_public_key": args.root_public_key,
        "root_public_key_digest": (
            public_key_digest if not lightweight else None),
        "root_key_id": args.root_key_id,
        "root_approval_paths": list(args.root_approval_paths or []),
        "base_tree": args.base_tree,
        "root_approval_schema_path": args.root_approval_schema,
        "root_approval_policy_path": args.root_approval_policy,
        "root_approval_epoch": root_approval_epoch,
        "root_approval_pr": getattr(args, "root_approval_pr", None),
        "root_approval_artifact_pr": (
            approval_module.read_pr_binding(
                Path(args.root_approval).parent / approval_module.PR_BINDING_NAME
            )
            if args.root_approval is not None
            else None
        ),
        "head_tree": args.head_tree,
        "establishment_owner": args.establishment_owner,
        "establishment_authority": _establishment_authority(args),
        "establishment_mechanism_dir": _establishment_mechanism_dir(args),
        "establishment_repository": getattr(args, "repository", None),
        "establishment_deployment": getattr(args, "establishment_deployment", None),
        **_root_ledger_inputs(args),
    }

def _establishment_mechanism_dir(args: argparse.Namespace) -> Path | None:
    """The executing mechanism's checkout, where an establishment record lives.

    ADR 0033 §1: the record is read from ``$GITHUB_ACTION_PATH`` - the same copy
    ``AUDITED_REUSE_REFS`` and the universal policy are read from - and never
    from the base or head tree. An explicit ``--mechanism-dir`` wins; otherwise
    the environment variable the runner sets is used. ``None`` means the record
    side cannot be read, which refuses an attested establishment and touches no
    other path.

    Deliberately **not** inferred from ``reuse.ref``: the ref names which
    harness commit runs, and the checkout that *is* running is the only copy
    that can be honestly called the executing commit.
    """

    explicit = getattr(args, "mechanism_dir", None)
    if explicit is not None:
        return Path(explicit)
    value = os.environ.get("GITHUB_ACTION_PATH")
    if value:
        return Path(value)
    return None

def _root_ledger_inputs(args: argparse.Namespace) -> dict:
    """The ledger text for the establishment path's evidence, or why there is none.

    Only a keyless retirement consults it, and that path is C0, so this costs
    nothing on the ordinary hot path. The sources are tried in order: an
    explicit ``--root-ledger`` file, a ledger-dir checkout, then the GitHub
    ledger branch. Returning both keys empty is legal and means "nobody
    supplied a ledger", which verify turns into absent evidence and refuses -
    the caller never gets a silent ``not-involved``.
    """

    explicit = getattr(args, "root_ledger", None)
    if explicit is not None:
        return _read_root_ledger(explicit, "root-ledger")

    ledger_dir = getattr(args, "ledger_dir", None)
    if ledger_dir is not None:
        candidate = Path(ledger_dir) / "ledger" / "events.jsonl"
        if not candidate.is_file():
            candidate = Path(ledger_dir) / "events.jsonl"
        if candidate.is_file():
            return _read_root_ledger(candidate, "ledger-dir")

    repository = getattr(args, "repository", None)
    token = getattr(args, "gate_token", None) or os.environ.get("GITHUB_TOKEN")
    if repository and token:
        return _fetch_root_ledger(repository, token)
    return {}

def _read_root_ledger(path: Path, source: str) -> dict:
    try:
        return {"root_ledger_text": Path(path).read_text(encoding="utf-8")}
    except OSError as exc:
        return {"root_ledger_error": "the %s ledger is unreadable: %s" % (source, exc)}

def _fetch_root_ledger(repository: str, token: str) -> dict:
    """Read ``ledger/events.jsonl`` from the ``ledger`` branch, as the script does.

    The same endpoint ``scripts/root_activation_evidence.py`` reads, so the
    shipped evidence tool and this path see one ledger. Every failure is an
    error string, never an empty document: a missing branch is "no events" only
    if it is read as such, and it is not read as such here.
    """

    url = "https://api.github.com/repos/%s/contents/ledger/events.jsonl?ref=ledger" % repository
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.load(response)
    except Exception as exc:  # noqa: BLE001 - every failure is "not read"
        code = getattr(exc, "code", None)
        if isinstance(code, int):
            return {"root_ledger_error":
                    "the ledger branch could not be read (HTTP %s)" % code}
        return {"root_ledger_error": "the ledger could not be read: %s" % (exc,)}
    if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
        return {"root_ledger_error": "the ledger response is not a file object"}
    try:
        text = base64.b64decode(payload["content"]).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        return {"root_ledger_error": "the ledger content could not be decoded: %s"
                % (exc,)}
    return {"root_ledger_text": text}

def _add_verify_parser(sub: argparse._SubParsersAction) -> None:
    verify = sub.add_parser("verify", help="verify an evidence bundle and permit")
    verify.add_argument("--bundle", required=True, type=Path)
    verify.add_argument("--permit", required=True, type=Path)
    verify.add_argument("--report-out", type=Path)
    verify.add_argument("--ledger-dir", type=Path)
    verify.add_argument("--request-id")
    verify.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    verify.add_argument(
        "--ledger-checkpoint",
        type=Path,
        help="signed ledger checkpoint to verify against --ledger-dir",
    )
    verify.add_argument("--signature-bundle", type=Path)
    verify.add_argument("--public-key", type=Path)
    verify.add_argument("--public-key-digest")
    verify.add_argument("--permit-signature-bundle", type=Path)
    verify.add_argument("--permit-public-key", type=Path)
    verify.add_argument("--permit-public-key-digest")
    verify.add_argument("--cosign", default="cosign")
    verify.add_argument("--gates", type=Path, default=Path("root/gates.lock"))
    verify.add_argument("--revocations", type=Path, default=Path("root/revocations.json"))
    verify.add_argument("--lightweight-policy", type=Path)
    verify.add_argument(
        "--expected-workflow-path", default=".github/workflows/verdict.yml"
    )
    verify.add_argument(
        "--expected-app-id",
        type=int,
        help="configured adjudicator GitHub App id the permit must name",
    )
    verify.add_argument(
        "--expected-installation-id",
        type=int,
        help="configured adjudicator GitHub App installation id the permit must name",
    )
    _add_root_approval_arguments(verify)

def _add_consume_parser(sub: argparse._SubParsersAction) -> None:
    consume = sub.add_parser("consume", help="verify and consume a permit")
    consume.add_argument("--bundle", required=True, type=Path)
    consume.add_argument("--permit", required=True, type=Path)
    consume.add_argument("--request-id", required=True)
    consume.add_argument("--ledger-dir", required=True, type=Path)
    consume.add_argument(
        "--ledger-key-file",
        type=Path,
        help="passphrase-encrypted ledger signing key (separate from the root key)",
    )
    consume.add_argument(
        "--ledger-passphrase-env",
        default="CHANGE_HARNESS_LEDGER_PASSPHRASE",
        metavar="NAME",
        help="environment variable holding the ledger key passphrase",
    )
    consume.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key; repeat for earlier signers",
    )
    consume.add_argument("--signature-bundle", required=True, type=Path)
    consume.add_argument("--public-key", required=True, type=Path)
    consume.add_argument("--public-key-digest", required=True)
    consume.add_argument("--permit-signature-bundle", required=True, type=Path)
    consume.add_argument("--permit-public-key", required=True, type=Path)
    consume.add_argument("--permit-public-key-digest", required=True)
    consume.add_argument("--cosign", default="cosign")
    consume.add_argument("--gates", type=Path, default=Path("root/gates.lock"))
    consume.add_argument("--revocations", type=Path, default=Path("root/revocations.json"))
    consume.add_argument("--lightweight-policy", type=Path)
    consume.add_argument(
        "--expected-workflow-path", default=".github/workflows/verdict.yml"
    )
    consume.add_argument(
        "--expected-app-id",
        type=int,
        help="configured adjudicator GitHub App id the permit must name",
    )
    consume.add_argument(
        "--expected-installation-id",
        type=int,
        help="configured adjudicator GitHub App installation id the permit must name",
    )
    _add_root_approval_arguments(consume)

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m change_harness.admission_cli",
        description="Admission-only evidence/permit verification. No product CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    _add_verify_parser(sub)
    _add_consume_parser(sub)
    return parser


def _run_verify(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    try:
        bundle_bytes, bundle = _read(args.bundle)
        permit_bytes, permit = _read(args.permit)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "errors": [f"malformed input: {exc}"]}, indent=2))
        return 1
    bindings, binding_errors = _live_trust_bindings(args)
    try:
        _key, ledger_trusted = _ledger_key_material(
            args, require_signing=False
        )
        ledger_floor = _ledger_epoch_floor(args.ledger_dir, ledger_trusted)
    except ValueError as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
        return 1
    errors = verify_documents(
        bundle,
        permit,
        live_bindings=bindings,
        expected_workflow_path=args.expected_workflow_path,
        epoch_floor=ledger_floor,
        expected_app_id=args.expected_app_id,
        expected_installation_id=args.expected_installation_id,
        **_root_approval_inputs(args, permit),
    )
    errors.extend(binding_errors)
    evidence_ok, evidence_errors = _verify_signature(
        bundle_bytes,
        args.signature_bundle,
        args.public_key,
        args.public_key_digest,
        args.cosign,
        "evidence",
    )
    permit_ok, permit_errors = _verify_signature(
        permit_bytes,
        args.permit_signature_bundle,
        args.permit_public_key,
        args.permit_public_key_digest,
        args.cosign,
        "permit",
    )
    errors.extend(evidence_errors)
    errors.extend(permit_errors)
    signatures_verified = evidence_ok and permit_ok
    consumption = None
    if args.ledger_dir:
        if not args.request_id:
            parser.error("--request-id is required with --ledger-dir")
        if ledger_trusted:
            ledger = LocalLedger(
                args.ledger_dir, trusted_keys=ledger_trusted
            )
        else:
            ledger = LocalLedger(args.ledger_dir)
        result = ledger.lookup(permit, args.request_id)
        if ledger_trusted and result.state in (
            "UNSIGNED_LEGACY",
            "SIGNATURE_INVALID",
            "BINDING_MISMATCH",
            "CORRUPT",
        ):
            errors.append(f"ledger record is not authoritative: {result.reason}")
        consumption = {
            "checked": True,
            "state": result.state,
            "consumed": result.ok and result.state == "CONSUMED",
        }
        if args.ledger_checkpoint is not None:
            checkpoint_errors = ledger.verify_checkpoint(args.ledger_checkpoint)
            errors.extend(
                f"ledger checkpoint: {error}" for error in checkpoint_errors
            )
    elif args.ledger_checkpoint is not None:
        parser.error("--ledger-checkpoint is required with --ledger-dir")
    report = build_report(
        bundle,
        permit,
        errors,
        consumption=consumption,
        signatures_verified=signatures_verified,
    )
    if args.report_out:
        write_report(args.report_out, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return report["exit_code"]


def _run_consume(args: argparse.Namespace) -> int:
    try:
        bundle_bytes, bundle = _read(args.bundle)
        permit_bytes, permit = _read(args.permit)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "state": "REFUSED", "errors": [f"malformed input: {exc}"]}, indent=2, sort_keys=True))
        return 1
    bindings, binding_errors = _live_trust_bindings(args)
    try:
        ledger, ledger_trusted = _open_ledger(
            args, args.ledger_dir, require_signing=False
        )
        ledger_floor = _ledger_epoch_floor(args.ledger_dir, ledger_trusted)
    except ValueError as exc:
        print(json.dumps({"ok": False, "state": "REFUSED", "errors": [str(exc)]}, indent=2, sort_keys=True))
        return 1
    errors = verify_documents(
        bundle,
        permit,
        live_bindings=bindings,
        expected_workflow_path=args.expected_workflow_path,
        epoch_floor=ledger_floor,
        expected_app_id=args.expected_app_id,
        expected_installation_id=args.expected_installation_id,
        **_root_approval_inputs(args, permit),
    )
    errors.extend(binding_errors)
    if permit.get("phase") != "consumption":
        errors.append("permit phase is not consumption")
    evidence_ok, evidence_errors = _verify_signature(
        bundle_bytes,
        args.signature_bundle,
        args.public_key,
        args.public_key_digest,
        args.cosign,
        "evidence",
    )
    permit_ok, permit_errors = _verify_signature(
        permit_bytes,
        args.permit_signature_bundle,
        args.permit_public_key,
        args.permit_public_key_digest,
        args.cosign,
        "permit",
    )
    errors.extend(evidence_errors)
    errors.extend(permit_errors)
    if errors or not (evidence_ok and permit_ok):
        print(json.dumps({"ok": False, "state": "REFUSED", "errors": errors}, indent=2, sort_keys=True))
        return 1
    result = ledger.consume(permit, args.request_id)
    print(
        json.dumps(
            {"ok": result.ok, "state": result.state, "reason": result.reason, "record": result.record},
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if result.ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "verify":
        return _run_verify(args, parser)
    if args.command == "consume":
        return _run_consume(args)
    parser.error("unknown command")


if __name__ == "__main__":
    raise SystemExit(main())
