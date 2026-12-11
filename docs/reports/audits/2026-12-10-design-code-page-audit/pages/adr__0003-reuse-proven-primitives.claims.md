# Page audit: docs/adr/0003-reuse-proven-primitives.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (accepted normative decisions; no implementation-status section)
Audit state: claims-extracted
Doc reader: batch2-doc-1 (Doc Reader)
Code verifier: unassigned

## Scope notes

- ADR status: **Accepted** (L5). The six Decision bullets are normative current requirements, not statements that the implementation already exists. A downstream code verifier should treat them as current design obligations.
- No amendment, supersession, baseline, or re-measurement section exists in this page.
- Claim IDs are page-local (`A` prefix).
- No code agreement was assessed. Evidence entries name candidate surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| A1 | "Adopt the in-toto Statement v1 envelope; keep a custom predicate until a faithful SLSA mapping is verified." (L9) | schema/behavior | current (normative) | candidate: statement envelope construction, predicate schema | not-checked | Verify Statement v1 envelope is used and no SLSA predicate is claimed before mapping is verified |
| A2 | "Use OPA as the policy authority and Conftest as the policy test harness; do not use Gatekeeper/Kyverno for source admission." (L10) | authority/architecture | current (normative) | candidate: policy evaluation path, policy tests | not-checked | Confirm OPA is the authority and Gatekeeper/Kyverno are absent from source admission |
| A3 | "Adopt SPIFFE/SPIRE identities for agents/services; adapt GitHub/GitLab OIDC as bootstrap/normalization." (L11) | identity/architecture | current (normative) | candidate: identity issuance/bootstrap, OIDC normalization | not-checked | Check agent/service identity source and OIDC's bootstrap-only role |
| A4 | "Adopt TUF-shaped root/targets/snapshot/timestamp metadata for gates, policies, and revocations." (L12) | schema/architecture | current (normative) | candidate: root metadata, policy/revocation metadata | not-checked | Verify four-role TUF shape exists for all three subject classes |
| A5 | "Adapt Bors/Zuul/Prow/GitHub candidate-tree semantics behind a provider-neutral MergeQueuePort." (L13) | architecture/path | current (normative) | candidate: `MergeQueuePort` interface, queue adapters | not-checked | Check a provider-neutral port exists and providers sit behind it |
| A6 | "Do not use agent orchestration frameworks as authority." (L14) | authority | current (normative) | candidate: authority resolution, agent framework integration | not-checked | Verify no orchestration framework can grant or deny admission |
| A7 | "External dependencies require license/security/version pinning and a parity test before authority switch." (L19) | process/authority | current (normative) | candidate: upstream pin files, parity tests | not-checked | Check pin metadata and a parity test gate every authority handoff |
| A8 | "The local classifier remains a shadow oracle during migration; it is not a second authority." (L20) | authority/behavior | current | candidate: classifier call sites, admission decision path | not-checked | Verify classifier output cannot independently authorize admission |
| A9 | "No vendor queue or agent framework becomes the trust root." (L21) | authority | current (normative) | candidate: trust-root configuration | not-checked | Check trust root is repository/root owned, not vendor supplied |

## Findings

- `A1`-`A6` and `A9` are adoption decisions with no implementation-status qualifier; the ADR does not say whether each is shipped, partially shipped, or still target. The code verifier should classify each separately.
- `A8` is the only claim with an explicit current-state assertion ("remains a shadow oracle").
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none identified; the page states no target-only items.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check in-toto/OPA/SPIFFE/TUF/queue-port surfaces and the classifier/authority boundary against A1-A9.
