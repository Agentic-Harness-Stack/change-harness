# Page audit: docs/design/admission/r1-live-admission.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (design proposal; not current enforcement; R1 remains blocked)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — the banner says "Target design, not current enforcement" and the page consistently says R1 is blocked until a reviewer content-signing capability and root custody mode exist.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Target design, not current enforcement. v0.1 root path is high-assurance/offline; managed custody is not a boundary." (L3) | status/authority | target | ADR 0040 keeps v0.1 R0-only/no-root preview; ADR 0010 (managed root) is Withdrawn; ADR 0042/0044 make managed/HSM custody target, not current. | verified | Correct target banner. |
| C02 | "R1 is one **registered** reviewer plus hidden/verification, not a strong pairwise/independent claim. Author identity and self-review prevention are out of scope (ADR 0009)." (L14-16) | authority/scope | target | ADR 0009 says admission is author-agnostic; `policy/roles.py` defines R1 = 1 reviewer; `docs/design/admission/role-contract.md` says R1/R2 live supply is blocked. | verified | Correct scope; no author/fixer trust claim. |
| C03 | "The R1 gate engine already exists and is exercised in tests. What is missing ... three real, wired inputs: a root that can sign without an offline ceremony, a reviewer that can produce an attestation without manual key handling, and a declared quorum schedule that drives CI." (L18-24) | status | current | `policy/roles.py:191` `route_change`; `verification/attestation.py:369` `verify_quorum`; `verification/admission.py:365,508`; `scripts/check_admission_inputs.py`; `scripts/root_registry.py`; `scripts/root_sign_registry.py`. No `QuorumSpec`, `RootSigner`, or `ReviewerConnector` port. | verified | Engine exists; the three supply gaps are real. |
| C04 | Implemented/missing table: classify, R1=1 routing, quorum, admission, admission-inputs, unsigned registry, offline registry signing, consumer scaffold; missing managed root, reviewer key/attestation, quorum schedule. (L28-44) | capability table | current | All listed implemented symbols/scripts exist; `scripts/init_consumer_root.py` is placeholders-only; no managed-root/connector/quorum-spec implementation. | verified | Table is accurate. |
| C06 | "Three new provider-neutral ports ... RootSigner, ReviewerConnector, QuorumSpec ... wired during `ch onboard` ... engine's verifiers, DSSE envelope, exact-tree binding, and ledger are unchanged." (L46-59) | interface/design | target | No such ports in `src/change_harness`; `ch onboard` exists but does not wire them. | not-applicable | Target-only; correctly not implemented. |
| C07 | R1-A managed root: recovery phrase + deployment id -> KDF -> sealed root material; `RootSigner(key_id, public_key, sign)`; deterministic, same envelope as `root_sign_registry.py`; phrase is root control; no recovery weakening. (L61-131) | authority/custody | target | No `RootSigner`/managed-root code; ADR 0010 withdrawn; ADR 0042/0044 require offline/HSM/external signer. The contract is design-only. | not-applicable | Target-only; custody claims are properly bounded ("not a boundary"). |
| C08 | Custody modes: managed keychain convenience not a boundary; high-assurance offline/HSM/threshold; explicit risk-labeled encrypted file; v0.1 1-of-1, 2-of-3 later; root used only onboarding/registry/trust-policy/revocation/C0-critical. (L113-131) | authority/custody | target | ADR 0042/0044 align: offline root, HSM/KMS target, managed custody not production boundary. No implementation. | verified | Consistent with the authority ADRs; no silent downgrade. |
| C09 | R1-B: reviewer needs a verifiable identity/public key and a DSSE attestation over the exact tree; `ReviewerConnector.identity/public_key/can_sign/review`; `ReviewRequest` carries repo/base/head/tree/policy/evidence/grant. (L133-172) | interface/security | target | `CommandReviewerAdapter` (`review/reviewers.py:481`) and `parse_reviewer_output` (`:333`) exist; no `ReviewerConnector` port; attestation schema has the exact-tree fields. | partial | Adapter exists; the connector/attestation supply is target. |
| C10 | "No connector is a hardcoded default. A code-level audit of the open-source Kilo client runtime ... found no content-signing capability ... Therefore the Kilo connector cannot reuse its GitHub/LLM identity as an attestation key; mode B ... is not available ... provision a separate mode C content-signing key." (L174-192) | external audit/dependency | current evidence + target consequence | The claim is an external source audit (`Kilo-Org/kilocode`); no retained audit artifact exists in this repo. The repo does contain the open-code-review integration spec and the OCR adapter is advisory. | not-found (external) | Material dependency: R1 stays blocked until an external mode C signer exists; the audit should be retained as evidence. |
| C11 | "R1 is one registered reviewer plus hidden/verification ... R2 requires two reviewers with distinct principal and seat, plus the vendor/model/family/framework/context claims that `_distinct_conflict` actually compares. Credential and trust-domain fields do not exist on `Attestation` and are not checked." (L214-225) | authority/schema | current | `_distinct_conflict` (`verification/attestation.py:333`) checks vendor/model_family/framework/context; attestation schema has those fields, no credential/trust_domain; `role-contract.md` says R1/R2 live supply is blocked by the absent registry/admission variables. | verified | Correct; the page does not overclaim independence. |
| C12 | External CLI reviewer (Alibaba Open Code Review): `CommandReviewerAdapter`, JSON/SARIF via `parse_reviewer_output`, configuration only, advisory by default, `can_sign()` false, never carries the verdict; quorum path needs mode A or C signing. (L259-285) | integration/authority | current + target | `CommandReviewerAdapter` and `parse_reviewer_output` exist; `spec/integrations/open-code-review/README.md` exists; the adapter does not sign; OCR output is advisory. | verified | Correct; no quorum claim for OCR. |
| C13 | Quorum spec: "The example below is illustrative; no `QuorumSpec` producer/loader exists and the schema id is not a tracked `spec/` schema. The existing `QuorumPolicy` still consumes the profile/policy inputs directly." (L289-294) | schema/dependency | current | `git grep QuorumSpec` only matches this page (and `docs/design/audit-2026-12-10.md`); no `quorum-spec` schema in `spec/`; `QuorumPolicy` exists. | verified | Correct target-only statement. |
| C14 | Orchestration sequence 1-7; "Today step 3 is carried by the `workflow_run` event chain; the provider-neutral `ForgePort` and `MergeQueuePort` seams already exist for a standalone orchestrator. Moving the orchestrator does not change steps 5 to 7." (L333-349) | dependency/behavior | current | `ForgePort` (`hosts/forge.py:79`) and `MergeQueuePort` (`review/merge_queue.py:174`) exist; workflows use `workflow_run`; check_admission_inputs/trusted_evidence/permit/merger steps exist. | verified | Correct; the movable orchestrator is target. |
| C15 | Fail-closed matrix; two rows "not implemented" (connector allowlist rejection code; reviewer lacks independent content signer). (L373-391) | behavior/status | current | No allowlist rejection code or signer-capability rejection code in the verifier; the page labels them not implemented. | verified | Correct negative disclosure. |
| C16 | Milestones 1-6 and acceptance: fresh repo reaches live R1 tests-only merge with three adopter actions; one registered seat, no human click, conditional risk acceptance; missing registry/signature/tree/signer/token/expiry/quorum fail closed; no factory ids; `root/self-hosted.json` absent; R2/R3 closed. (L393-420) | acceptance | target | No live R1 canary; registry/admission variables absent (`role-contract.md`); `root/self-hosted.json` exists only in the harness and its description says it must be absent from a consumer; ADR 0040 keeps R1+ blocked. | not-applicable | Target-only; the acceptance criteria are appropriate, but the live canary is deferred. |

Claim ID C05 is intentionally absent: the manual-ceremony/fallback context is covered in C03 and the dependency findings, keeping the material-claim table within 15 rows.

## Dependency findings

- **Engine is real; supply is not.** The gate functions and scripts in the table exist (`policy/roles.py:191`, `verification/attestation.py:369`, `verification/admission.py:365,508`, `scripts/check_admission_inputs.py`, `scripts/root_registry.py`, `scripts/root_sign_registry.py`). `QuorumSpec`, `RootSigner`, and `ReviewerConnector` do not exist.
- **Kilo cannot sign today.** The page's code-level audit is external and no audit artifact is retained in this repository; it cannot be independently reproduced from base. The consequence is still correct: the open-source runtime has no DSSE/content-signing interface, so a mode C external KMS/HSM/signer is required before the Kilo connector can enter quorum. Until then, R1 is blocked.
- **No live root-signed registry or admission variables.** `docs/design/admission/role-contract.md` says R1/R2 live supply is blocked by the absent root-signed registry and admission variables; `docs/operations/final-e2e.md:58` says the registry in the activation plan is an unsigned fixture. The page's "R1 remains blocked" is accurate.
- **Custody owner decision is open.** ADR 0010 (managed root/keychain) is Withdrawn; ADR 0042/0044 make offline root/HSM/KMS the target and managed custody not a production boundary. The page is consistent, but the architecture group must choose the v0.1 root custody mode and the 1-of-1 vs threshold path.
- **OCR is correctly advisory.** `CommandReviewerAdapter`/`parse_reviewer_output` exist and the OCR spec is present; the adapter holds no change-harness content key and cannot produce the DSSE attestation. No quorum claim is made.
- **`root/self-hosted.json` is not a contradiction.** It exists in the harness (`root/self-hosted.json`) and says it "must be absent from a consumer tree"; the acceptance criterion is about a fresh consumer tree. The page should say "consumer tree" explicitly to avoid a false positive.
- **`root/gates.lock` is invalid YAML** (`:35-41`), which affects root/pin operations adjacent to the registry and trust-policy signing path; it is not the primary R1 blocker, but it must be repaired before any live root ceremony.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | The manual onboarding burden and the R1 supply gap are real; the page does not lower the R1 bar. |
| Authority/security fit | 4 | Managed custody is explicitly not a boundary; mode C is required; the phrase risk is stated. The open custody choice and external signer are the main risks. |
| Advancedness | 5 | Three provider-neutral ports, a quorum spec, connector capability checks, exact-tree binding, and a fail-closed matrix are advanced. |
| Dependency readiness | 2 | Engine/adapters/scripts exist, but the three supply ports, a root-signed registry, admission variables, and a mode C signer are absent. |
| Operability | 4 | The flows, milestones, acceptance, and fail-closed matrix are detailed; the live canary is still a multi-party operation. |
| Alternatives | 4 | Modes A/B/C, high-assurance fallback, OCR advisory, and the Kilo audit are considered; the design does not assume a hidden hosted signer. |
| Cost/benefit | 3 | High effort and external dependency; high adoption value if mode C signing and custody are funded. |

## Recommendation

**implement-later** (ports/spec/provisioning first; live R1 canary deferred).

Prerequisites:

1. Provision a real mode C content signer (external KMS/HSM/signer) for the Kilo seat, or choose a different B/C connector; record the key in the root-signed registry.
2. Choose the v0.1 root custody mode (high-assurance offline vs managed convenience) and the 1-of-1/2-of-3 path; keep managed custody labeled non-boundary.
3. Add the `RootSigner`, `ReviewerConnector`, and `QuorumSpec` ports/schemas; make `QuorumSpec` produce the existing reviewer-only `QuorumPolicy`.
4. Wire `ch onboard` to build/sign the registry and pin the digest in one run; create the admission variables and root-signed registry.
5. Add the two missing fail-closed codes (connector allowlist; missing independent signer) and negative/replay/stale tests.
6. Run the R1 tests-only canary only after the root registry, admission variables, and mode C signer are live; keep R2/R3 closed until their prerequisites pass.
7. Repair `root/gates.lock` before any root ceremony or pin move.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-05** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/design/admission/r1-live-admission.md` C03, C07-C10, C16.
- Decision requested: Approve the RootSigner/ReviewerConnector/QuorumSpec ports and provisioning path now, defer the live R1 canary until a mode C signer and custody choice exist, or defer the whole design.
- Audit recommendation: implement-later for the ports/spec; live R1 canary deferred.
- Prerequisites: mode C signer; custody decision; root-signed registry; admission variables; QuorumSpec loader; missing fail-closed codes; valid `gates.lock`; negative/replay tests.
- Owner decision: yes (root custody, R1 live authority, and the Kilo connector mode).
- Evidence: `docs/design/admission/r1-live-admission.md:3,14-24,28-44,46-59,113-131,174-192,214-225,289-294,333-349,373-420`; `src/change_harness/policy/roles.py:191`; `src/change_harness/verification/attestation.py:333,369`; `src/change_harness/verification/admission.py:365,508`; `src/change_harness/review/reviewers.py:333,481`; `src/change_harness/hosts/forge.py:79`; `src/change_harness/review/merge_queue.py:174`; `scripts/check_admission_inputs.py`; `scripts/root_registry.py`; `scripts/root_sign_registry.py`; `docs/design/admission/role-contract.md`; `docs/operations/final-e2e.md:58`; `root/self-hosted.json`; `root/gates.lock:35-41`.
