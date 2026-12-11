# Page audit: docs/operations/root/root-handoff.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current runbook with pending authority/switch items
Audit state: claims-extracted
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: pending

## Scope notes

- The page is a root-only checklist. Current commands and artifact fields are mixed with explicitly pending decisions (OPA authority switch, R1 enablement, rollback).
- Command blocks are backslash-continued; quotes preserve argument order and values.
- No code-agreement judgment is made in this file; Status and Evidence are left for the Code Verifier.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "This checklist is **root-only**. Agents must not hold or read the root private keys, and must not mark these steps complete without the signed artifacts." (L3-L4) | authority/permissions | current | candidate: root-key custody; handoff completion criteria | pending | Root-only access and signed-artifact completion gate. |
| C02 | "The shadow is already 50/50 on the parity corpus; `scripts/ops/opa_bundle.py` builds, signs, and verifies a bundle. The Python classifier remains the authority until this artifact is reviewed and the switch is deliberate." (L8-L10) | live status/authority | current | candidate: `scripts/ops/opa_bundle.py`; parity corpus; Python classifier authority | pending | Shadow parity status and unchanged current authority. |
| C03 | "python3 scripts/ops/opa_bundle.py build --opa /path/to/opa --out /tmp/policy-bundle.tar.gz --revision \"$(git rev-parse HEAD)\"" (L14-L17) | command/path | current | candidate: `scripts/ops/opa_bundle.py build`; bundle output path | pending | Build is explicitly any-operator/CI. |
| C04 | "COSIGN_PASSWORD='...' python3 scripts/ops/opa_bundle.py sign --cosign /path/to/cosign --key /root/keys/opa-bundle.key --bundle /tmp/policy-bundle.tar.gz --out /tmp/policy-bundle.tar.gz.bundle" (L20-L24) | command/security | current | candidate: bundle signing; `/root/keys/opa-bundle.key` | pending | Sign only on root machine; key never passed to an agent. |
| C05 | "python3 scripts/ops/opa_bundle.py verify --cosign /path/to/cosign --key /root/keys/opa-bundle.pub --bundle /tmp/policy-bundle.tar.gz --signature /tmp/policy-bundle.tar.gz.bundle" (L27-L31) | command | current | candidate: bundle verification with public key | pending | Public-key verification of bundle and sidecar. |
| C06 | "Record the bundle SHA-256, signature digest, key id, OPA version, and revision. The switch and rollback are a separate C0 change; do not enable authority from this handoff alone." (L34-L36) | fields/authority | current + target | candidate: bundle record; C0 change path | pending | Five recorded values; switch/rollback separate. |
| C07 | "python3 scripts/root_registry.py --keys-dir keys --roster roster.json --out root/seat-registry.candidate.json" (L42-L45) | command/path | current | candidate: `scripts/root_registry.py`; candidate registry path | pending | Candidate built from public keys and roster only. |
| C08 | "PYTHONPATH=src python3 scripts/root_sign_registry.py --registry root/seat-registry.candidate.json --key /root/keys/seat-registry.key --key-id \"$(sha256sum /root/keys/seat-registry.pub \| cut -d' ' -f1)\" --out root/seat-registry.json" (L48-L52) | command/path | current | candidate: `scripts/root_sign_registry.py`; signed registry path | pending | Offline signing; key-id computed from public key. |
| C09 | "PYTHONPATH=src python3 scripts/root_sign_registry.py --registry root/seat-registry.json --verify --public-key /root/keys/seat-registry.pub --known-key-id \"$(sha256sum /root/keys/seat-registry.pub \| cut -d' ' -f1)\"" (L55-L59) | command/validation | current | candidate: registry verify mode; known-key-id binding | pending | Envelope and binding verification with public key only. |
| C10 | "PYTHONPATH=src python3 -c \"from change_harness.registry import load_seat_registry; load_seat_registry('root/seat-registry.json')\"" (L61-L62) | command/import | current | candidate: `change_harness.registry.load_seat_registry` | pending | Import/load check against the signed registry. |
| C11 | "python3 scripts/r1_doctor.py --deployment <deployment> --config change-harness.yaml --profile profiles/doc-harness.r1.example.json --registry root/seat-registry.json --keys-dir keys --hidden-tests hidden_tests" (L68-L75) | command | current | candidate: `scripts/r1_doctor.py`; named config/profile/registry/keys dirs | pending | Read-only canary doctor invocation and flag set. |
| C12 | "A missing signature, stale digest, missing per-agent key, or fewer than two independent seats is a blocker; `r1_doctor.py` reports the exact reason." (L77-L78) | behavior/count | current | candidate: `r1_doctor.py` blocker checks | pending | Four blocker classes; fewer than two seats. |
| C13 | "- Root keys stay offline; agents receive only public keys and short-lived delegated grants." / "- Record key ids, registry version/epoch, bundle digest, and expiry." / "- Revoke/rotate by publishing a new signed registry/bundle; keep the previous known-good artifact for rollback." / "- Do not relax `r1_doctor.py` or the quorum checks to make a canary pass." (L82-L87) | security/process | current | candidate: key custody; registry metadata; rotation/rollback | pending | Four custody/rotation rules. |
| C14 | "- OPA authority switch and rollback rehearsal." / "- R1 live reviewer quorum with root-signed seats and per-agent attestations." / "- The remaining GitHub attestation flag, dependency-review, and Grype decisions are external-plan/product choices, not root-key work." (L91-L93) | scope/status | target | candidate: OPA switch; R1 live quorum; external product decisions | pending | What this handoff unblocks; the three residual decisions are explicitly not root-key work. |

## Findings

- C02 is the key live-status claim: the Python classifier remains authority while the OPA switch is pending.
- C03-C05 give exact build/sign/verify commands and paths; C06 adds the separate C0 change boundary.
- C08-C11 give the signed-registry and doctor commands; C12 gives the exact blocker conditions.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: C02's OPA authority switch and C14's R1 live quorum are presented as pending/unblocked work, not current state.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to compare C01-C14 against `scripts/ops/opa_bundle.py`, `scripts/root_registry.py`, `scripts/root_sign_registry.py`, and `scripts/r1_doctor.py`.
