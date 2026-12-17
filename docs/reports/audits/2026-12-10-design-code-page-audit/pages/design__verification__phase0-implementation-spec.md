# Page audit: docs/design/verification/phase0-implementation-spec.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target (implementation-ready design spec for path B; not an implementation or live claim)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **implementation-ready design spec**, 2026-12-14. This page specifies the code gates for path B. It does not implement them, hold keys, or authorize live enforcement." (L3-L5) | status/boundary | current design | page is design-only; C0Approval module is unwired (`src/change_harness/root/c0_approval.py:1-4`); no Phase 0 transcript | verified | "implementation-ready" sits beside an unnamed implementation owner (L21). |
| C02 | Related links: R1 plan, R1 checklist, design contract, landing authority, ledger, formal model, public profile (L7-L13) | dependency | current | all seven paths exist | verified | none |
| C03 | Phase 0 completes only with passing positive/negative tests attached to the R1 checklist; no root ceremony/enforce before that; implementation owner `<to be named>` and root/C0 reviewer (L17-L21) | process | target | no transcript or named owner; `docs/operations/root/r1-execution-checklist.md` is a fill-in template | not-found | Owner and evidence trail are absent. |
| C04 | P0-1 C0Approval v2 requires root threshold proof; two C0-scoped seat proofs (distinct principal/key, one verified independent/security); candidate tree, policy/C0-path/epoch, evidence collection/summary/provenance digests, nonce, issued/expiry (L27-L32) | schema/design | target | `docs/design/design-contract.md:369-380` matches; `src/change_harness/root/c0_approval.py:48-75` requires collection/summary but omits `verifier_provenance_digest` and uses direct payload signatures, not the two-level `payload_digest` proof model; `spec/admission/schemas/root-approval.schema.json:5-7` is still root-only | not-found | The merged primitive does not implement the documented payload/proof shape and is not wired. |
| C05 | P0-1 denials (root-only, singleton, one-seat, wrong evidence, wrong tree, stale epoch, replay) and acceptance tests (payload digest recomputation/signature coverage; no policy lowers C0 to one root key) (L33-L47) | test/behavior | target | `src/change_harness/root/c0_approval.py:76-118` covers thresholds, distinct keys/seats/principals, expiry, signature verification, nonce; it has no evidence/tree/epoch comparison; `tests/unit/root/test_c0_approval.py` has 4 tests, none integration-level | not-found | Unit coverage is partial; no production wiring or integration tests. |
| C06 | Current code area: `verification/root_approval.py`, `verification/verify.py`, `policy/roles.py`, `spec/admission/schemas/root-approval.schema.json`, `tests/unit/admission/test_verify_documents_characterization.py` (L37-L39) | dependency | current | all five paths exist; `policy/roles.py` has R0-R3 profiles and no C0 seat profile | verified | none |
| C07 | P0-2: remove `c0_delegation`; no policy profile, role map, or verifier branch may delegate C0 to a standing grant or single signer; R3 grants remain R3-only (L51-L55) | behavior | target | `src/change_harness/verification/verify.py:1777-1798` still contains `_c0_delegation_errors`; no shipped policy enables it (`tests/contract/authority/test_c0_standing_grant_guard.py:17-28`); `policies/*.json` have no `c0_delegation` key | not-found | Dormant path remains; only shipped-policy presence is guarded. |
| C08 | P0-2 acceptance: a policy with `c0_delegation` is rejected at load; a C0 PR remains denied with an R3 grant; R3 grant still works (L57-L61) | test | target | probe at HEAD: `load_policy()` accepts a policy containing `c0_delegation`; no load-time rejection in `src/change_harness/policy/policy.py:627-693` | not-found | The required load-time rejection does not exist. |
| C09 | P0-3: `LEASE_ACQUIRED` is the pre-merge gate; `CONSUMED` only after forge confirmation; takeover after deadline with attempt+1/higher fence; same owner/attempt/fence idempotent; stale/foreign fence and replay denied; post-merge mismatch is `INCIDENT`/`REVERT_PENDING` (L67-L73) | behavior | target | only `tests/formal/landing_model.py:8-12,149-180`; no runtime persistent lease/fencing; `docs/design/design-contract.md:1077-1080` lists it not live | not-found | Model only. |
| C10 | P0-3 acceptance: formal traces mirrored in runtime; crash before/after lease/landing/consumption; takeover/fence/double consume; fencing failure records weaker coverage (L75-L80) | test | target | formal tests cover the state model; no runtime tests or implementation | not-found | Runtime half absent. |
| C11 | P0-4: verifier test result channel outside candidate-controlled code; required inputs/config base-controlled or digest-pinned; `conftest.py`, `sitecustomize.py`, `.pth`, pytest config, startup hooks invalidate/escalate C0-C; ordinary test/fixture edits remain R2 (L86-L97) | behavior | target | hidden/trusted runners exist (`scripts/run_admission_tests.py`; `scripts/trusted_tests.py:331`), with same-interpreter residual limits; policy classifies `conftest.py`/`sitecustomize.py`/`pytest.ini` as R2 and `tests/**` as R1, not C0-C/R2 as stated | not-found | The spec's risk labels conflict with the shipped policy; isolation is partial. |
| C12 | P0-5: ledger events verify against a root-pinned public key, not just shape; merged events signed by default once configured; partial key configuration refuses; unsigned legacy readable but non-authoritative; checkpoint seq+digest and root anchor verified (L101-L109) | behavior | target | `verification/ledger.py:44-143` supports Ed25519 signing/trusted keys; `gate/github/merge_pr.mjs:452-457` refuses partial `GH_LEDGER_*`; no root-pin wiring in `.github`; `design-contract.md:1077` lists root-pinned key not live | not-found | Signing/trusted-key half exists; root pin and default workflow wiring do not. |
| C13 | P0-6: DecisionReceipt before permit; permit binds `decision_receipt_digest`; LandingReceipt post-landing binds decision/permit/landed tree/members/consumption/checkpoint; both DSSE; missing receipt is not success; `RECEIPT_PENDING` visible (L121-L126) | behavior | target | only `verification/receipt.py` v0.1 detached receipt and `scripts/receipt_issue.py`; no DecisionReceipt/LandingReceipt v1 implementation or `RECEIPT_PENDING` state | not-found | Not implemented. |
| C14 | P0-7: R1 selects one registered reviewer seat and R1 evidence policy; R2+ blocked until author/operator exclusion and role quorum; v0.2 candidate tree used for R1 and v0.1 head-tree results refused for new R1 permits; TTL covers freshness+queue (L139-L143) | behavior | target | `spec/admission/schemas/merge-permit.schema.json` accepts v0.2; v0.2 is not the default in `verdict.yml`/enforce; R1+ live path refuses without signed registry/quorum (`trusted_evidence.py:1650-1660`); candidate tree not default | not-found | v0.2 capability exists; R1 routing/candidate default does not. |
| C15 | Phase 0 verification commands (L157-L167) and non-goals/handoff (L171-L186) | command/plan | current/target | all eight test modules exist; command runs 137 tests OK (24 skipped); non-goals/handoff remain target | verified | Commands pass; handoff evidence is absent. |

## Findings

- `C04`/`C05`: the C0Approval v2 primitive is merged but deliberately unwired. Its payload omits `verifier_provenance_digest`, and it signs the canonical payload directly rather than the design contract's two-level `payload_digest` proof structure. The spec should either add those requirements to the implementation or narrow the "implementation-ready" promise.
- `C07`/`C08`: the legacy `c0_delegation` branch remains in `verify.py`; a policy containing `c0_delegation` loads successfully. The contract guard only checks the shipped `policies/*.json` files. The P0-2 "rejected at load" requirement is therefore not met.
- `C11`: P0-4 is not a blank slate. Main-controlled hidden tests and `-S` trusted tests exist, but the runner documents a same-interpreter residual limit, and the policy does not classify `conftest.py`/`sitecustomize.py`/pytest config as C0-C. The spec also says ordinary test/fixture edits remain R2, while the shipped policy classifies `tests/**` as R1. This is a material design/policy conflict for the R1 partner.
- `C12`-`C14`: P0-5 has signing/trusted-key support but no root pin; P0-6 receipts are v0.1 detached only; P0-7 has v0.2 schema support but no R1/candidate default. These are target gaps, correctly labeled not implemented.
- `C15`: the Phase 0 command set is real and passes: `PYTHONPATH=src:services/control-plane python3.12 -m unittest ...` ran 137 tests OK (24 skipped). This is the strongest current evidence on the page.

## Proposed disposition

- `drift_type`: spec-drift plus valid-unimplemented; two target requirements are contradicted by current code/policy.
- `design_disposition`: fix-implementation and update-spec. Keep the Phase 0 workstreams, but make the current-state basis explicit.
- `repair_target`: both.
- `owner_decision`: yes — name the implementation owner; decide whether C0Approval must add `verifier_provenance_digest` and the two-level proof digest; decide whether `tests/**` is R1 or R2 for the R1 partner and whether test startup hooks are C0-C; remove `c0_delegation` from the verifier.
- Next action: wire or explicitly stage C0Approval v2; add a policy-load rejection for `c0_delegation`; reconcile P0-4 with the shipped risk policy; keep the passing Phase 0 command suite as the baseline.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98` (#1001/#1037/#1039/#1045). Page doc changed since base `08a96e85` (code-area, P0-4 tier, R1 pilot scope).

### Fixed claims
- C06 code area updated: `phase0-implementation-spec.md:37-41` now includes `root/c0_approval.py` and seat-registry loaders/binding; all named paths exist (`root-approval.schema.json` is still v0.1 root-only).
- C11 test-tier sentence fixed: `:92-94` now says ordinary test/fixture edits remain R1 and startup hooks/config that alter results are C0-C (no longer R2); shipped policy has `tests/**` in `r1` (`policies/change-harness.policy.json:182`). Remaining gap: shipped policy still puts `conftest.py`/`sitecustomize*.py`/`pytest.ini` in `r2` (`:14,23,33,39`), not C0-C.
- C04/C05 partially fixed: `c0_approval` branch wired (`verify.py:1618-1628,1875-1997`), requires live binding + mandatory nonce store (`:1901-1906`), binds repo/base/head/candidate/policy/epoch/c0_paths_digest/evidence collection+summary digests (`:1919-1975`); durable `FileNonceStore` added (`c0_approval.py:51-71`); tests cover missing binding/nonce store, every bound field mismatch, shared-store replay, and atomic durable file consumption (44 C0 tests OK). No shipped policy declares `c0_approval`, so C0 remains non-live.
- C15 command suite re-run at HEAD: the eight modules pass with 150 tests OK (report noted 137 OK/24 skipped at base).

### Remaining contradictions
- C04/C05 still open: `c0_approval.py` payload requires no `verifier_provenance_digest` and no verified-independence field; signatures cover canonical payload directly (`c0_approval.py:118,142`) rather than the design's two-level `payload_digest` proof; no permit/ledger/receipt digest binding; `root-approval.schema.json` remains v0.1 root-only single-signature.
- C07/C08 P0-2 unmet: `_c0_delegation_errors` still present (`verify.py:1999+`); temp-copy `load_policy` probe accepts both `c0_delegation` and `c0_approval` (no load-time rejection); `test_c0_standing_grant_guard.py:19-26` only guards shipped policies.
- C11 P0-4: startup hooks/config are R2 in shipped policy, not C0-C; hidden-test isolation remains partial (same-interpreter limit).
- C09/C10 P0-3: runtime lease/fencing/post-forge reconcile absent; formal model still has F1/F2 contradictions (foreign-owner consume returns `IDEMPOTENT`; takeover after landing succeeds).
- C12 P0-5: trusted-key support exists (`verification/ledger.py:41+`) but root-pinned ledger key is not live (`ledger.py:552` calls it a follow-up; `docs/operations/r1/current-todo.md:59` pending).
- C13/C14 P0-6/7: public draft receipt schemas/fixtures exist under `spec/public/`, but runtime receipts remain v0.1 detached with no `RECEIPT_PENDING`; v0.2 permit schema exists (`permit.py:153`) but not the R1/candidate-tree default (`current-todo.md:60-61` pending).

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: multiple active contradictions and owner decisions remain (implementation owner unnamed at `:21`; C0Approval payload/proof shape; R1/R2 test-tier/startup-hook policy; remove `c0_delegation`).

### Owner decisions
- Name implementation owner and root/C0 reviewer (`:21`); decide whether C0Approval adds `verifier_provenance_digest` and the two-level proof digest; decide `tests/**` R1/R2 and startup-hook C0-C policy; remove `c0_delegation` from the verifier; authorize Phase 0 workstream.

### Evidence
- `PYTHONPATH=src:services/control-plane python3 -m unittest tests.unit.admission.test_ledger tests.unit.admission.test_permit tests.integration.cli.test_ledger_cli tests.contract.schemas.test_schemas tests.contract.schemas.test_public_schemas tests.contract.schemas.test_public_bundle_fixtures tests.contract.schemas.test_public_negative_fixtures tests.formal.test_landing_model -q` -> 150 tests OK.
- 44-test C0/roles/guard/consistency run passes; `c0_approval.py:87-101` field list has no `verifier_provenance_digest`; policy/load probe as above.
