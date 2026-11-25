"""One-command proof of the R1 root-signed registry and per-agent attestations.

The run is self-contained and uses ephemeral keys only:

1. generate a test root key and two independent agent keys in a temp directory;
2. build a two-seat roster and a root-signed ``seat-registry/v0.1`` document;
3. produce two DSSE attestations through ``scripts/agent_attest.py``;
4. verify the registry signature, each seat-bound attestation signature, and
   the quorum through ``scripts/check_admission_inputs.py``;
5. prove the invalid variants fail closed: unsigned registry, wrong key id,
   same seat, self-review, stale head, and duplicate principal.

Every key lives in the temp directory and the CLI deletes it when the run ends.
No production key, repository path, or network is used. The function form is
importable so tests can assert the artifacts and the cleanup behaviour.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[1]
for _entry in (str(_HERE), str(_REPO / "src"), str(_REPO / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import agent_attest  # noqa: E402
import agent_keygen  # noqa: E402
import check_admission_inputs  # noqa: E402
import node_keys  # noqa: E402
import root_registry  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
STALE_HEAD = "e" * 40
TREE = "c" * 40
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "r1-root-agent-e2e"
AUTHOR = "agent:author"
ISSUED = "2026-11-25T00:00:00Z"
EXPIRES = "2026-11-25T06:00:00Z"
NOW = datetime(2026, 11, 25, 1, 0, tzinfo=UTC)
DEFAULT_NODE = "node"

ROSTER: dict[str, dict[str, str]] = {
    "kilo": {
        "seat": "primary_reviewer",
        "principal": "agent:kilo",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
    },
    "workbuddy": {
        "seat": "adversarial_reviewer",
        "principal": "agent:workbuddy",
        "vendor": "vendor-b",
        "model_family": "model-b",
        "framework": "framework-b",
        "context": "ctx-b",
    },
}


def _write_json(path: Path, document: object) -> None:
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _ephemeral_password() -> str:
    # 43 URL-safe characters; never printed, written, or passed on a command line.
    return secrets.token_urlsafe(32)


def _generate_keys(
    workdir: Path, password: str, *, node: str
) -> tuple[node_keys.NodeSigner, dict[str, node_keys.NodeSigner], dict[str, dict[str, str]]]:
    agent_infos = agent_keygen.generate_keypairs(
        workdir / "keys" / "agents",
        ["kilo", "workbuddy"],
        password=password,
        backend="node",
        node=node,
    )
    root_info = agent_keygen.generate_keypairs(
        workdir / "keys" / "root",
        ["root"],
        password=password,
        backend="node",
        node=node,
    )[0]
    by_agent = {info["agent"]: info for info in agent_infos}
    signers = {
        name: node_keys.NodeSigner(
            Path(info["private_key"]),
            Path(info["public_key"]),
            password,
            node=node,
        )
        for name, info in by_agent.items()
    }
    root_signer = node_keys.NodeSigner(
        Path(root_info["private_key"]),
        Path(root_info["public_key"]),
        password,
        node=node,
    )
    return root_signer, signers, by_agent


def _attestation_signer(
    signer: node_keys.NodeSigner, *, key_id: str | None = None
):
    def sign(payload: bytes):
        return agent_attest.Signature(
            signature=signer.sign_bytes(payload),
            key_id=key_id or signer.key_id,
        )

    return sign


def _build_attestation(
    signer: node_keys.NodeSigner,
    *,
    attestation_id: str,
    seat: str,
    principal: str,
    vendor: str,
    model_family: str,
    framework: str,
    context: str,
    head: str = HEAD,
    key_id: str | None = None,
) -> dict[str, Any]:
    return agent_attest.build_attestation(
        signer=_attestation_signer(signer, key_id=key_id),
        attestation_id=attestation_id,
        change_id=CHANGE,
        repo=REPO,
        base_sha=BASE,
        head_sha=head,
        seat=seat,
        principal=principal,
        vendor=vendor,
        model_family=model_family,
        framework=framework,
        context=context,
        verdict="APPROVE",
        issued_at=ISSUED,
        expires_at=EXPIRES,
        tree_sha=TREE,
    )


def _write_attestations(path: Path, documents: Sequence[dict[str, Any]]) -> None:
    _write_json(path, [document["envelope"] for document in documents])


def _binding(
    by_agent: dict[str, dict[str, str]],
    agent: str,
    *,
    seat: str,
    principal: str | None = None,
) -> dict[str, str]:
    binding = dict(ROSTER[agent])
    binding["seat"] = seat
    if principal is not None:
        binding["principal"] = principal
    binding["key_id"] = by_agent[agent]["key_id"]
    return binding


def _signed_registry(
    path: Path,
    *,
    root_signer: node_keys.NodeSigner,
    bindings: Sequence[dict[str, str]],
) -> None:
    document = {
        "schema": root_registry.SCHEMA,
        "version": 1,
        "epoch": 1,
        "bindings": list(bindings),
    }
    signed = root_registry.sign_registry(
        document,
        key_id=root_signer.key_id,
        signer=root_signer.sign_bytes,
    )
    _write_json(path, signed)


def _evaluate(
    *,
    registry_path: Path,
    attestations_path: Path,
    root_signer: node_keys.NodeSigner,
    by_agent: dict[str, dict[str, str]],
    node: str,
    head: str = HEAD,
    required_seats: int = 2,
    author: str = AUTHOR,
) -> dict[str, Any]:
    keyring = {
        info["key_id"]: Path(info["public_key"])
        for info in by_agent.values()
    }
    return check_admission_inputs.evaluate(
        registry_path=registry_path,
        attestations_path=attestations_path,
        repo=REPO,
        change_id=CHANGE,
        base_sha=BASE,
        head_sha=head,
        required_seats=required_seats,
        author_principal=author,
        registry_verifier=root_signer.verifier(),
        keyring=keyring,
        verifier_for_key=lambda path: node_keys.verifier_for(path, node=node),
        now=NOW,
    )


def _summary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": result["ok"],
        "accepted_principals": result["accepted_principals"],
        "required_seats": result["required_seats"],
        "missing_seats": result["missing_seats"],
        "registry_signature_verified": result["registry"]["signature_verified"],
        "registry_signature_key_id": result["registry"]["signature_key_id"],
        "attestation_keys": result["attestation_keys"],
        "authority_set_hash": result["authority_set_hash"],
        "rejections": [item["code"] for item in result["rejections"]],
    }


def _case(
    name: str, result: dict[str, Any] | None = None, error: Exception | None = None
) -> dict[str, Any]:
    if error is not None:
        return {
            "name": name,
            "rejected": True,
            "codes": [],
            "error": str(error),
        }
    assert result is not None
    return {
        "name": name,
        "rejected": not result["ok"],
        "codes": [item["code"] for item in result["rejections"]],
        "error": "",
    }


def run_e2e(workdir: Path, *, node: str = DEFAULT_NODE) -> dict[str, Any]:
    """Run every positive and negative case under an existing ``workdir``."""

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    password = _ephemeral_password()
    root_signer, signers, by_agent = _generate_keys(workdir, password, node=node)

    roster_path = workdir / "roster.json"
    _write_json(roster_path, ROSTER)

    agent_keys_dir = workdir / "keys" / "agents"
    registry = root_registry.build_registry(
        agent_keys_dir,
        roster_path,
        version=1,
        epoch=1,
        signer=root_signer.sign_bytes,
        key_id=root_signer.key_id,
    )
    registry_path = workdir / "seat-registry.json"
    root_registry.write_registry(registry, registry_path, agent_keys_dir)

    valid = [
        _build_attestation(
            signers["kilo"], attestation_id="att-kilo", **ROSTER["kilo"]
        ),
        _build_attestation(
            signers["workbuddy"],
            attestation_id="att-workbuddy",
            **ROSTER["workbuddy"],
        ),
    ]
    attestations_path = workdir / "attestations.json"
    _write_attestations(attestations_path, valid)

    positive = _summary(
        _evaluate(
            registry_path=registry_path,
            attestations_path=attestations_path,
            root_signer=root_signer,
            by_agent=by_agent,
            node=node,
        )
    )

    negative: list[dict[str, Any]] = []

    unsigned = root_registry.build_registry(
        agent_keys_dir, roster_path, version=1, epoch=1
    )
    unsigned_path = workdir / "unsigned-registry.json"
    root_registry.write_registry(unsigned, unsigned_path, agent_keys_dir)
    try:
        result = _evaluate(
            registry_path=unsigned_path,
            attestations_path=attestations_path,
            root_signer=root_signer,
            by_agent=by_agent,
            node=node,
        )
        negative.append(_case("unsigned_registry", result))
    except Exception as exc:  # the loader fails closed before quorum
        negative.append(_case("unsigned_registry", error=exc))

    wrong = [
        _build_attestation(
            signers["workbuddy"],
            attestation_id="att-wrong-key-id",
            key_id=by_agent["kilo"]["key_id"],
            **ROSTER["kilo"],
        )
    ]
    wrong_path = workdir / "attestations-wrong-key-id.json"
    _write_attestations(wrong_path, wrong)
    negative.append(
        _case(
            "wrong_key_id",
            _evaluate(
                registry_path=registry_path,
                attestations_path=wrong_path,
                root_signer=root_signer,
                by_agent=by_agent,
                node=node,
                required_seats=1,
            ),
        )
    )

    same_seat_registry = workdir / "seat-registry-same-seat.json"
    _signed_registry(
        same_seat_registry,
        root_signer=root_signer,
        bindings=[
            _binding(by_agent, "kilo", seat="shared_reviewer"),
            _binding(by_agent, "workbuddy", seat="shared_reviewer"),
        ],
    )
    same_seat_attestations = workdir / "attestations-same-seat.json"
    _write_attestations(
        same_seat_attestations,
        [
            _build_attestation(
                signers["kilo"],
                attestation_id="att-same-seat-kilo",
                **{**ROSTER["kilo"], "seat": "shared_reviewer"},
            ),
            _build_attestation(
                signers["workbuddy"],
                attestation_id="att-same-seat-workbuddy",
                **{**ROSTER["workbuddy"], "seat": "shared_reviewer"},
            ),
        ],
    )
    negative.append(
        _case(
            "same_seat",
            _evaluate(
                registry_path=same_seat_registry,
                attestations_path=same_seat_attestations,
                root_signer=root_signer,
                by_agent=by_agent,
                node=node,
            ),
        )
    )

    self_review_attestations = workdir / "attestations-self-review.json"
    _write_attestations(
        self_review_attestations,
        [
            _build_attestation(
                signers["kilo"],
                attestation_id="att-self-review",
                **ROSTER["kilo"],
            )
        ],
    )
    negative.append(
        _case(
            "self_review",
            _evaluate(
                registry_path=registry_path,
                attestations_path=self_review_attestations,
                root_signer=root_signer,
                by_agent=by_agent,
                node=node,
                required_seats=1,
                author=ROSTER["kilo"]["principal"],
            ),
        )
    )

    negative.append(
        _case(
            "stale_head",
            _evaluate(
                registry_path=registry_path,
                attestations_path=attestations_path,
                root_signer=root_signer,
                by_agent=by_agent,
                node=node,
                head=STALE_HEAD,
            ),
        )
    )

    duplicate_registry = workdir / "seat-registry-duplicate-principal.json"
    _signed_registry(
        duplicate_registry,
        root_signer=root_signer,
        bindings=[
            _binding(by_agent, "kilo", seat="seat_one"),
            _binding(
                by_agent,
                "workbuddy",
                seat="seat_two",
                principal=ROSTER["kilo"]["principal"],
            ),
        ],
    )
    duplicate_attestations = workdir / "attestations-duplicate-principal.json"
    _write_attestations(
        duplicate_attestations,
        [
            _build_attestation(
                signers["kilo"],
                attestation_id="att-duplicate-kilo",
                **{**ROSTER["kilo"], "seat": "seat_one"},
            ),
            _build_attestation(
                signers["workbuddy"],
                attestation_id="att-duplicate-workbuddy",
                **{
                    **ROSTER["workbuddy"],
                    "seat": "seat_two",
                    "principal": ROSTER["kilo"]["principal"],
                },
            ),
        ],
    )
    negative.append(
        _case(
            "duplicate_principal",
            _evaluate(
                registry_path=duplicate_registry,
                attestations_path=duplicate_attestations,
                root_signer=root_signer,
                by_agent=by_agent,
                node=node,
            ),
        )
    )

    registry_text = registry_path.read_text(encoding="utf-8")
    attestations_text = attestations_path.read_text(encoding="utf-8")
    return {
        "ok": bool(positive["ok"])
        and all(case["rejected"] for case in negative),
        "workdir": str(workdir),
        "positive": positive,
        "negative": negative,
        "private_material_in_registry": _looks_private(registry_text),
        "private_material_in_attestations": _looks_private(attestations_text),
    }


def _looks_private(text: str) -> bool:
    upper = text.upper()
    return "PRIVATE" in upper or "-----BEGIN" in text


def run_ephemeral(*, node: str = DEFAULT_NODE) -> dict[str, Any]:
    """Run under a fresh temp directory and always delete it."""

    workdir = Path(tempfile.mkdtemp(prefix="ch-r1-e2e-"))
    try:
        report = run_e2e(workdir, node=node)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    report["workdir"] = str(workdir)
    report["cleaned"] = not workdir.exists()
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="r1-e2e",
        description=(
            "Prove the root-signed registry and per-agent attestation path with "
            "ephemeral keys, including every fail-closed negative case."
        ),
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="keep the ephemeral directory for inspection (it contains no plaintext keys)",
    )
    parser.add_argument("--node", default=DEFAULT_NODE)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.keep:
            workdir = Path(tempfile.mkdtemp(prefix="ch-r1-e2e-"))
            report = run_e2e(workdir, node=args.node)
            report["cleaned"] = False
            report["workdir"] = str(workdir)
        else:
            report = run_ephemeral(node=args.node)
    except Exception as exc:
        print(
            json.dumps({"ok": False, "error": str(exc), "type": type(exc).__name__}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())