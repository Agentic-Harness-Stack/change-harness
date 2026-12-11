# Page audit: docs/adr/0002-agent-native-authority.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (accepted target; current containment R0-only per ADR 0040)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit. L3-5 says "Accepted for the target architecture; ADR 0040
... target only; current containment is R0-only" and "R0-only remains the
current containment until independent tests, mandatory seat registry, and the
secret boundary land". The status index agrees: 0002 is Accepted with
implementation `partial` and the note "current containment is R0-only"
(`docs/adr/status.json:35-40`). The page is not presented as live R1-R3
admission.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted for the target architecture; **ADR 0040 (2026-12-09):** target only; current containment is R0-only" (L3-5) | status | target/current | `docs/adr/0002-agent-native-authority.md:3-5`; `docs/adr/status.json:35-40`; `root/authority.yaml:20-23` (`current_mode: R0-only-preview`, `current_risk_ceiling: R0`); `docs/operations/r1/r1-readiness.md:19`. | verified | Labeling is correct. ADR 0002 is target, not a live authority claim. |
| C02 | "R0-R3 changes are admitted by a deterministic verifier plus an independent signed agent quorum; there is no per-PR human review." (L11) | authority | target | `src/change_harness/policy/roles.py:119-167` (risk profiles and reviewer counts); `src/change_harness/verification/admission.py:25-26,365-459` (quorum + grant path); `docs/operations/r1/r1-readiness.md:19` (R1 live gate blocked). | not-applicable | Target only. The live reference deployment is R0-only; R1-R3 are not enabled. |
| C03 | "R3 additionally requires a root-signed standing grant covering the paths and two independent attestations." (L12) | authority | target | `src/change_harness/policy/roles.py:141-151` (R3 needs 2 reviewers and root authority); `src/change_harness/verification/admission.py:429-459` (`_ROOT_RISKS` require a verified grant); `src/change_harness/root/grants.py:174-270` (grant scope/seat checks). | verified | Primitives exist; the live root-signed registry and grant are absent (`docs/operations/r1/r1-readiness.md:32-33`). |
| C04 | "C0-scoped changes require a root-signed standing grant, two independent agent attestations, and deterministic evidence." (L13) | authority | target | `src/change_harness/root/grants.py:232-241` (C0-scoped needs two distinct seats); `src/change_harness/verification/verify.py:1777-1830` (C0 delegation reads `base_policy["c0_delegation"]`); no shipped policy contains `c0_delegation` (`docs/design/admission/c0-standing-grants.md:59`). | not-applicable | Target semantics are not represented as a live risk class. `roles.py` models `C0` as 0 reviewers + root; C0-scoped exists only behind an absent policy block. |
| C05 | "C0-critical changes (root, gate/verifier, signing keys, agent permissions, required checks) require per-change root approval or an explicit root bypass and must never be self-authorized by an agent." (L14) | authority/security | target/current guard | `src/change_harness/root/grants.py:22-86` (hard-protected paths); `src/change_harness/verification/verify.py:26-47,1777-1846` (verifier's own protected-prefix barrier); `tests/unit/admission/test_c0_delegation.py`. | verified | The delegation barrier is implemented and independently duplicated in the verifier. The per-change root path still lacks the live #672 required check. |
| C06 | "`RolePlan.root_required` means 'root authority is required'; it does not mean a human review per PR. R3 can satisfy it with a signed standing grant." (L18) | semantics | target | `src/change_harness/policy/roles.py:141-151,248`; `src/change_harness/verification/admission.py:429-459`. | verified | The field is a role-plan flag; the live admission path still requires a grant verifier and a real grant. |
| C07 | "The R0-only gate is temporary containment, not the product target." (L19) | product/status | target/current | `root/authority.yaml:20-23` (current R0, target R3); `docs/program-status.md:4-8`; `docs/adr/0040-v0-1-authority-decisions.md:40-46`. | verified | Correctly self-qualified. The current reference deployment is the containment state. |
| C08 | "Opening R1-R3 requires: mandatory seat registry, policy/evidence-bound attestations, independent test evidence, merge queue/candidate-tree recheck, and the protected-environment/external-signer secret boundary." (L20) | readiness | target | `src/change_harness/verification/attestation.py:191-216,369-413` (registry-bound quorum); `docs/operations/r1/r1-readiness.md:32-42`; `src/change_harness/verification/hidden_evidence.py`; `.github/workflows/change-harness-merge-group.yml`; `scripts/merge_group_check.py`. | not-applicable | Some pieces exist: hidden tests, environment secrets, merge-group workflow. Missing: live root-signed registry, independent hidden oracle, merge-group required check, and auto-revert. |
| C09 | "A missing grant, registry, quorum, or signature fails closed." (L21) | security | target/current guard | `src/change_harness/verification/admission.py:197-260,429-459`; `src/change_harness/root/grants.py:174-250`; `src/change_harness/verification/attestation.py:369-413`. | verified | Fail-closed behavior is implemented in primitives and tests. The live path does not yet supply a registry or grant, so it refuses rather than admits. |
| C10 | "C0-critical ... must never be self-authorized by an agent." (L14) | security | target/current guard | `src/change_harness/root/grants.py:22-86` (root/, .github/, spec/, policy, verifier files are not delegable); `src/change_harness/verification/verify.py:26-47,1832-1846`. | verified | The two independent barriers are present; no live grant can cover C0-critical paths. |

## Findings

- The target is coherent and the primitives are real: `roles.py` encodes the
  R0-R3/C0 routing, `admission.py` composes reviewer routing, seat-registry
  quorum, verification, and grant authority, and `grants.py` plus the verifier
  implement an independent non-delegable C0 barrier. This is more than a
  paper target, but it is not live admission.
- The live reference deployment remains R0-only (`root/authority.yaml:20-23`;
  `docs/program-status.md:4-8`). R1 is blocked by the absent root-signed seat
  registry and per-agent content keys (`docs/operations/r1/r1-readiness.md:19,32-33`).
  The current R0-only status is correctly stated, not hidden.
- C04 is the material design/implementation gap. The page says C0-scoped changes
  use a grant plus two independent attestations, but `roles.py` has no
  C0-scoped class: `C0` is 0 reviewers + root. The C0-scoped behavior exists
  only in `verify._c0_delegation_errors`, gated on a `c0_delegation` policy
  block that no shipped policy contains (`docs/design/admission/c0-standing-grants.md:59`).
  A target reader can therefore believe the C0-scoped path is routed when it is
  not. Either add the routing or state that C0-scoped is a target alias for the
  R3 grant path.
- Hard blockers are external and authority-level, not design errors: #672 was
  closed without applying the verdict/root-approval check; the live ruleset
  requires only `test`, `test-311`, and `ledger-integrity`, with an `always`
  bypass (`docs/operations/r1/r1-readiness.md:42`). No active root key exists.
- The secret boundary portion is materially done: the `admission` environment
  exists, ten environment secret names are uploaded, repository-scoped copies
  were deleted, and doctor passes (`docs/operations/r1/r1-readiness.md:15,29-30`).
  That removes one of ADR 0002's five opening conditions.
- Target claims correctly not implemented: live R1-R3 admission, a live
  root-signed seat registry, a live standing grant, C0-scoped routing, the
  independent hidden oracle, the merge-group required check, and #672.
- No stale-document finding: ADR 0002 is short and its status language matches
  the index and the deployment state.

## Dependencies and blockers

- ADR 0005 (human-minimal policy), ADR 0009 (author-agnostic admission), the
  role contract, and `docs/design/admission/c0-standing-grants.md` define the
  routing this page summarizes.
- Root-signed seat registry and per-agent content-signing keys; R1 remains
  blocked until both exist (`docs/operations/r1/r1-readiness.md:32-33`).
- Root key/ceremony; ADR 0037's no-root exception is still the reference state.
- #672 and the live ruleset: the verdict/root-approval check is not required and
  the bypass actor remains. This is the hard precondition for any root-backed
  C0 claim.
- Live standing-grant delivery: one root-signed grant path, signature/scope/
  expiry verification, and a policy that declares `c0_delegation`.
- Independent test evidence: hidden tests are main-computed but not yet an
  independent oracle (`docs/operations/r1/r1-readiness.md:16,38`).
- Merge queue/candidate-tree required check and post-merge auto-revert
  (`docs/operations/r1/r1-readiness.md:41`).
- Protected environment/external signer boundary: environment secrets are done;
  the root key and high-assurance custody are not.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The human-per-PR bottleneck is real, and the target gives a coherent agent-native path without removing root from the constitution. |
| Authority/security fit | adequate | Fail-closed routing, distinct-seat quorum, and a duplicated non-delegable C0 barrier fit. R1+ is not live, C0-scoped routing is absent, and no root key exists. |
| Advancedness | strong | Role routing, registry-bound quorum, grant-scoped C0, and a verifier-owned protected-path barrier are advanced and testable. |
| Dependency readiness | weak | Live registry, grant, root, #672, independent oracle, and merge-group required check are all missing. |
| Operability | weak | The reference deployment cannot operate above R0; every R1+ path refuses on missing authority inputs. |
| Alternatives | adequate | The target is constrained by ADR 0005/0009 and the C0 design; no cheaper route is proposed, but the design does not depend on a new authority object. |
| Cost/benefit | high but gated | The benefit is the product's core velocity claim; the remaining work is authority/security plumbing with owner-only gates. |

## Proposed disposition

- `recommendation`: **implement-later** (the target is valid and the primitives
  exist; activation is gated by owner/root work, not by a redesign).
- `drift_type`: `valid-unimplemented` for live R1-R3, registry, grant, C0-scoped
  routing, independent oracle, and merge-group required check.
- `repair_target`: implementation and process; one doc clarification for
  C0-scoped vs C0-critical routing.
- `owner_decision`: yes for #672/ruleset, root key/custody, and the standing-grant
  delivery model.
- Prerequisites: (a) create and root-sign the seat registry and per-agent
  content-signing keys; (b) choose one standing-grant delivery path and add the
  live `c0_delegation` policy; (c) apply #672 and remove/scope the `always`
  bypass; (d) make the hidden oracle independent; (e) make the merge-group
  candidate tree a required check and add auto-revert; (f) decide whether
  C0-scoped is a distinct routed class or an R3 grant alias.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-01.
- **Pages/claims**: `adr/0002` C02-C09; related `adr/0005`, `adr/0009`,
  `design/admission/role-contract`, `design/admission/c0-standing-grants`,
  `operations/r1/r1-readiness`.
- **Decision requested**: Activate R1 first under a root-signed registry and
  reviewer-only quorum, or keep R0-only until every ADR 0002 opening condition
  has live evidence?
- **Options**:
  - A. Stage R1 activation first with one registered reviewer + hidden/
    verification, then R2/R3 only after the full registry/grant/merge-queue
    evidence.
  - B. Keep R0-only until the root venue, #672, and all five opening conditions
    are live; do not stage a partial ceiling.
  - C. Narrow the target to R0-R1 and defer R2/R3 until the final-state service
    and Managed App custody exist.
- **Evidence**: role/quorum/grant primitives and fail-closed tests exist; R1 live
  gate is blocked; root-signed registry and per-agent keys are missing; #672 is
  closed without the required check; environment secrets are done.
- **Recommendation (proposed)**: A, with an explicit "R1 only" ceiling and no
  R2/R3 claim until the root registry, grant delivery, independent oracle, and
  merge-group required check are evidenced.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  #672, root custody, and any change to the C0-scoped routing.
