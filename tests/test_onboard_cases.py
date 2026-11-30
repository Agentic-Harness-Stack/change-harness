"""Helper for ``test_onboard.py``: make a scaffolded consumer tree look finished.

Run as a script so the test suite exercises the CLI the way an adopter does,
without importing the module under test into the assertions' process:

    python test_onboard_cases.py fill <root> [--no-bundle]
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

FINGERPRINT = ":".join(["ab"] * 32)
PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE\n"
    "-----END PUBLIC KEY-----\n"
)


def fill(root: Path, bundle: bool) -> None:
    (root / "root").mkdir(exist_ok=True)
    (root / "profiles").mkdir(exist_ok=True)
    evidence = b"-----BEGIN PUBLIC KEY-----\nAA\n-----END PUBLIC KEY-----\n"
    permit = b"-----BEGIN PUBLIC KEY-----\nBB\n-----END PUBLIC KEY-----\n"
    (root / "root" / "trusted-evidence.pub").write_bytes(evidence)
    (root / "root" / "trusted-permit.pub").write_bytes(permit)
    (root / "root" / "trustees.public.pem").write_text(PEM, encoding="utf-8")

    def digest(data: bytes) -> str:
        return "sha256:" + hashlib.sha256(data).hexdigest()

    (root / "root" / "trustees.yaml").write_text(
        "schema: change-harness/root-trustees/v0.1\n"
        "mode: solo\n"
        "threshold: 1\n"
        "trustees:\n"
        "  - id: acme-root\n"
        "    kind: human\n"
        "    key_id: root-2026-01\n"
        f'    fingerprint: "{FINGERPRINT}"\n',
        encoding="utf-8",
    )
    (root / "root" / "apps.yaml").write_text(
        "schema: change-harness/apps/v0.1\n"
        "apps:\n"
        "  - slug: acme-adjudicator\n"
        "    app_id: 1234\n",
        encoding="utf-8",
    )
    (root / "root" / "authority.yaml").write_text(
        "schema: change-harness/authority/v0.1\n"
        "autonomy:\n"
        "  current_risk_ceiling: R0\n",
        encoding="utf-8",
    )
    (root / "root" / "gates.lock").write_text(
        "schema: change-harness/gates-lock/v0.1\n"
        "epoch: 0\n"
        'created_at: "2026-11-30T00:00:00Z"\n'
        "root:\n"
        "  trustees: root/trustees.yaml\n"
        "  public_key: root/trustees.public.pem\n"
        f'  fingerprint: "{FINGERPRINT}"\n'
        f"  public_key_digest: {digest(PEM.encode())}\n",
        encoding="utf-8",
    )
    policy = {
        "schema": "change-harness/trust-policy/v0.1",
        "epoch": 1,
        "root_fingerprint": FINGERPRINT,
        "valid_from": "2026-01-01T00:00:00Z",
        "valid_until": "2030-01-01T00:00:00Z",
        "evidence": {"digest": digest(evidence)},
        "permit": {"digest": digest(permit)},
    }
    (root / "root" / "trust-policy.json").write_text(
        json.dumps(policy, indent=2) + "\n", encoding="utf-8"
    )
    profile = {
        "schema": "change-harness/verification-profile/v0.1",
        "project": root.name,
        "phases": {
            "static": {"command": "true"},
            "tests": {"command": "true"},
        },
        "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
        "risks": {"R0": ["static"], "R1": ["static", "tests"]},
        "capability": {},
        "autonomy_ceiling": "R0",
    }
    (root / "profiles" / "change-harness.json").write_text(
        json.dumps(profile, indent=2) + "\n", encoding="utf-8"
    )
    # The scaffold also ships the two seat files with placeholders. A tree that
    # calls itself filled has to have filled them too, or `ch doctor` will --
    # correctly -- still see the scaffold underneath.
    for seat in ("seat-registry.example.json", "standing-grants.example.json"):
        if (root / "root" / seat).is_file():
            (root / "root" / seat).write_text(
                json.dumps({"schema": f"change-harness/{seat.split('.')[0]}/v0.1", "filled": True})
                + "\n",
                encoding="utf-8",
            )
    if bundle:
        (root / "root" / "trust-policy.bundle").write_text(
            json.dumps({"note": "offline cosign bundle stand-in"}) + "\n",
            encoding="utf-8",
        )


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "fill":
        print("usage: test_onboard_cases.py fill <root> [--no-bundle]", file=sys.stderr)
        return 2
    fill(Path(argv[1]), bundle="--no-bundle" not in argv[2:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
