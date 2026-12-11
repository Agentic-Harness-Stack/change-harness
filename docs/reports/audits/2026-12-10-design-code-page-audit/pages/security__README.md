# Page audit: docs/security/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current security reference plus final-state target)
Audit state: code-verified
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: kilo (batch3-verify-8, independent)

## Verification basis

- Read: `docs/security/README.md`, `docs/design/authority/c0-and-root.md`, `docs/design/verification/trusted-verifier.md`, `docs/design/verification/keyless-signing-mode.md`, `docs/design/history/production-secrets.md`, `docs/design/control-plane/final-control-plane-service.md`, `docs/adr/0006-local-agent-trust-boundary.md`, `docs/adr/0037-no-root-reference-bootstrap.md`, `docs/adr/0040-v0-1-authority-decisions.md`, `docs/adr/0044-managed-app-key-custody-and-merge-authority.md`, `services/control-plane/src/control_plane/settings.py`, `services/control-plane/src/control_plane/signer_client/client.py`, `services/control-plane/src/control_plane/remote_ui/`, `deploy/signer/README.md`.
- Link targets were checked with file existence tests; no live service, HSM/KMS, or OAuth flow was exercised. Static inspection only.
- Working tree is at `c632d80`; the cited files are unchanged from base `2420fd8a` except for audit artifacts.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: current security reference plus final-state target." (L3) | status | mixed | The mixed status is accurate: current controls exist (e.g. `services/control-plane/src/control_plane/settings.py:315-318,364-369` refuses App private keys; `docs/design/control-plane/final-control-plane-service.md:3-43` labels the hosted contract target/experimental), while the linked HSM/KMS custody remains target (`docs/design/control-plane/final-control-plane-service.md:35-39`; `deploy/signer/README.md:12-19`). | verified | Page is correctly labeled mixed, not current-only. |
| C02 | "Threat model, tenant isolation, key custody, and incident/break-glass procedures." (L5-L6) | scope | current | The linked control-plane contract has a threat model (`docs/design/control-plane/final-control-plane-service.md:612-632`), tenant isolation and break-glass sections (`:353-382`, `:266-282`), and key-custody rules (`:89-105,146-169,612-632`); `docs/design/authority/c0-and-root.md` covers the root/freeze/incident boundary. | verified | Coverage is mostly target-spec coverage, consistent with the mixed status. |
| C03 | "App private keys stay in an external HSM/KMS signer; the control plane and Remote UI never hold them." (L7-L8) | authority/security | mixed (target custody) | The no-key invariant is implemented: `services/control-plane/src/control_plane/settings.py:315-318,364-369` raises on App private-key settings; `services/control-plane/src/control_plane/signer_client/client.py:1-6` says the control plane never sees a key and requests a short-lived token; `docs/adr/0044-managed-app-key-custody-and-merge-authority.md:22-32` states the HSM/KMS target. The HSM/KMS custody itself is not implemented: `deploy/signer/README.md:12-19` says the deployment mounts a PEM and the Managed App HSM/KMS path is not implemented. | verified | Current control-plane/Remote UI invariant verified; HSM/KMS custody is target and already labeled mixed, so not a contradiction. |
| C04 | "Authority boundary: [C0, embedded root, and trusted gate] (../design/authority/c0-and-root.md)." (L9) | path/reference | current | `docs/design/authority/c0-and-root.md` exists and states the C0/root/trusted-gate boundary (`:1-30,151-188`). | verified | Relative link target exists. |
| C05 | "Verification: [trusted verifier] (../design/verification/trusted-verifier.md) and [keyless signing mode] (../design/verification/keyless-signing-mode.md)." (L10-L11) | path/reference | current | Both files exist; `trusted-verifier.md:1-8` states current implementation notes and remaining gaps; `keyless-signing-mode.md:1-9` records the implemented keyless mode. | verified | Both link targets exist. |
| C06 | "Historical R0 secret checklist: [production secrets] (../design/history/production-secrets.md)." (L12) | path/reference | current (historical) | `docs/design/history/production-secrets.md:1-3` is explicitly historical and says R0 is not a live required check today. | verified | Correctly labeled historical. |
| C07 | "Hosted-service security contract: [control-plane design] (../design/control-plane/final-control-plane-service.md)." (L13) | path/reference | current | `docs/design/control-plane/final-control-plane-service.md:1-43` exists and is the hosted-service target contract. | verified | Link target exists; the contract is target, matching the page's mixed status. |
| C08 | "See [ADR 0006] (../adr/0006-local-agent-trust-boundary.md), [ADR 0037] (../adr/0037-no-root-reference-bootstrap.md), [ADR 0040] (../adr/0040-v0-1-authority-decisions.md), and [ADR 0044] (../adr/0044-managed-app-key-custody-and-merge-authority.md)." (L15-L18) | path/reference | current | All four ADR files exist at the cited paths; ADR 0006 states the local-agent boundary (`:20-28`), ADR 0044 states managed App key custody and the adjudicator and merger split (`:20-32`), and ADR 0037/0040 exist in `docs/adr/`. | verified | Four link targets exist. |

## Findings

- `C03`: split the claim when repairing if the page later stops being mixed. The current, enforced invariant is "the control plane and Remote UI never hold App private keys" (settings rejection plus signer client). "Keys stay in an external HSM/KMS signer" is the ADR 0044 target; the shipped signer is a self-hosted/private experimental deployment that mounts a PEM (`deploy/signer/README.md:12-19`). The page's own mixed status and the linked target spec make this a correctly labeled target, not a contradiction.
- `C02`: the threat model, tenant isolation, and break-glass procedures are mostly in the target control-plane contract, not in a current production service. The bullet is acceptable as a domain map but should not be read as evidence that the service is live.
- `C04`-`C08`: every relative link target exists. No broken-link drift.
- `C06`: production-secrets is correctly marked historical; it still contains factory App ids and should not be used as a consumer checklist.
- Unverifiable from this tree: live HSM/KMS custody, live OAuth/Remote UI traffic, and any deployed control-plane behavior. No target claim was treated as a contradiction.
- Design/implementation conflict: none against the page's stated mixed lifecycle. The HSM/KMS gap is already declared as target in the linked ADRs/spec and the signer README.
- Target claims correctly not implemented: Managed App HSM/KMS custody, multi-tenant service, and live production OAuth traffic, all explicitly target in `docs/design/control-plane/final-control-plane-service.md:32-43`.

## Proposed disposition

- `drift_type`: proposed `none` for the page as written; the only gap (HSM/KMS custody) is already labeled target and is a `valid-unimplemented` item in ADR 0044/final-control-plane-service, not a current-page contradiction.
- `design_disposition`: proposed `keep-current` (mixed status is accurate). Do not rename or narrow the links; optionally make the C03 bullet explicitly say "target: HSM/KMS signer" while keeping the current no-key invariant.
- `repair_target`: none.
- `owner_decision`: no (target custody is already an accepted ADR, with implementation tracked in the control-plane/signer plans).
- Next action: none for this audit. If the owner wants the page to be a current-only security reference, move the HSM/KMS and hosted-service bullets into a clearly marked target section; that is a separate editorial decision.
