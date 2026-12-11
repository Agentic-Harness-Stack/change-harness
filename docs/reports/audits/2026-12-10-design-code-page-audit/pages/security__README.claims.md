# Page audit: docs/security/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current security reference plus final-state target)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a short index with one status line, one custody assertion, and relative links; all links are treated as path claims.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "Status: current security reference plus final-state target." (L3) | status | mixed | security documentation set | — | pending | Page mixes current reference and target material. |
| C02 | "Threat model, tenant isolation, key custody, and incident/break-glass procedures." (L5-L6) | scope | current | security reference coverage | — | pending | Four topic areas claimed to be covered. |
| C03 | "App private keys stay in an external HSM/KMS signer; the control plane and Remote UI never hold them." (L7-L8) | authority/security | mixed (target custody) | signer boundary; control plane; Remote UI | — | pending | App-key custody invariant. |
| C04 | "Authority boundary: [C0, embedded root, and trusted gate] (../design/authority/c0-and-root.md)." (L9) | path/reference | current | `docs/design/authority/c0-and-root.md` | — | pending | Relative link target must exist. |
| C05 | "Verification: [trusted verifier] (../design/verification/trusted-verifier.md) and [keyless signing mode] (../design/verification/keyless-signing-mode.md)." (L10-L11) | path/reference | current | `docs/design/verification/trusted-verifier.md`, `docs/design/verification/keyless-signing-mode.md` | — | pending | Two verification links. |
| C06 | "Historical R0 secret checklist: [production secrets] (../design/history/production-secrets.md)." (L12) | path/reference | current (historical) | `docs/design/history/production-secrets.md` | — | pending | Explicitly historical, not current guidance. |
| C07 | "Hosted-service security contract: [control-plane design] (../design/control-plane/final-control-plane-service.md)." (L13) | path/reference | current | `docs/design/control-plane/final-control-plane-service.md` | — | pending | Points at the target service contract. |
| C08 | "See [ADR 0006] (../adr/0006-local-agent-trust-boundary.md), [ADR 0037] (../adr/0037-no-root-reference-bootstrap.md), [ADR 0040] (../adr/0040-v0-1-authority-decisions.md), and [ADR 0044] (../adr/0044-managed-app-key-custody-and-merge-authority.md)." (L15-L18) | path/reference | current | four ADR files | — | pending | Four ADR links; exact filenames. |

## Findings

- Not judged. This page is an index; material claims are its status, custody assertion, and link paths.
- Doc-internal consistency: C03's "control plane and Remote UI never hold App private keys" is consistent with the linked control-plane design's custody rule.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: not assessed here.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier or docs checker validates the relative link targets and the signing-custody claim against the named surfaces.
