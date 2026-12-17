# Page audit: docs/design/authority/c0-critical-manifest.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target design (P2 C0-C manifest and lock split); not live
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/authority/c0-critical-manifest.md`, `docs/design/authority/c0-definition.md`, `docs/design/authority/c0-and-root.md`, `docs/design/authority/root-continuity.md`, `docs/design/authority/root-manifest-lifecycle.md`, `tests/contract/authority/c0_manifest_preview.py`, `tests/contract/authority/test_c0_manifest_preview.py`, `tests/contract/authority/root_state_audit.py`, `root/trustees.yaml`, `root/gates.lock`.
- Commands run (read-only): `PYTHONPATH=src python3 tests/contract/authority/c0_manifest_preview.py --json`; `PYTHONPATH=src python3 -m unittest tests.contract.authority.test_c0_manifest_preview` (4 OK); `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py`.
- File checks: `root/c0.lock` absent, `gate/r2.lock` absent, `root/gates.lock` present and valid YAML; `root/trustees.yaml` is `mode: solo`, `threshold: 1`, key `root-2026-01`.
- Current preview output: `counts={"c0_c": 43, "c0_s": 60}`, `overlap=[]`, `missing=[]`.
- Design consistency read against the C0-C/C0-S split (`c0-definition.md:114-122`, `:179-186`) and the root profiles rule (`root-manifest-lifecycle.md:43-55`).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **target design**, 2026-12-13. ... It is not live: the reference repository still has no active root, and `root/gates.lock` remains the conservative monolith." (L3-6) | status/authority | current status of target page | `root_state_audit.py` -> `state: historical-root-no-active-signer`, `c0.lock: False`, `signer-available: False`; `root/trustees.yaml:2-3` solo/1; `root/gates.lock` exists. | verified | Target label is correct; root is historical/no active signer. |
| C02 | C0-C is enumerated by a root-signed exact file/hash manifest; keep it small; make R2 pin updates independent; fail closed on missing/stale/inconsistent manifests. (L14-20) | design/goal | target | Target only; consistent with `c0-definition.md:114-122` and `:200-202`. No manifest implementation or schema exists (`spec/` has no c0 manifest schema). | not-applicable | Correctly target; not implemented. |
| C03 | Canonical JSON manifest (YAML must canonicalize identically); C0 is never 1-of-1; example uses Standard 2-of-3; Basic cannot process C0. (L24-36, L212) | schema/profile | target | `root-manifest-lifecycle.md:43-55` defines Basic 1-of-1, Standard 2-of-3, and "C0 ... requires at least Standard ... Basic may not process any C0". | verified | Target design consistent with the root profile rules. |
| C04 | Required fields and invariants: exact `schema`, `repo`, monotonic `epoch`, `root_fingerprint`, `policy_digest`, `root_threshold`, exact kernel closure, merge actuator binding, hidden oracle binding, sorted unique exact hashes, root-threshold signature. (L65-83) | schema | target | Design text only; no c0 manifest schema or verifier in `spec/`/`src/`. | not-applicable | Target; cannot be implemented yet. |
| C05 | "C0-S policy/schema paths are **not** in `c0_paths`. They are governed by the C0-S per-change approval path and the root-signed policy envelope." (L85-86) | classification/authority | target | `c0-definition.md:66-69` says C0-S is not routed and is a scope, not a delegated grant; `:200-202` requires per-change root + two C0-scoped seats for both C0-C and C0-S. | verified | Design is consistent; C0-S routing is not live. |
| C06 | Target lock split: `root/c0.lock` (root-signed C0-C manifest plus bundle) and `gate/r2.lock` (non-root R2 integrity manifest; must not be under `root/`). (L90-94) | path/design | target | Neither file exists at HEAD; `c0-definition.md:117-122` names `root/c0.lock` "or equivalent" and a non-root R2 manifest. | not-applicable | Target; the current monolith is `root/gates.lock`. |
| C07 | C0-C changes require a new root-signed manifest and C0-C approval; R2 changes update `gate/r2.lock` and need no root/C0 approval; lock contents are cross-checked; a missing `root/c0.lock` means legacy `root/gates.lock` remains in force. (L98-106) | behavior | target | Target only. The current `root/gates.lock` is present and includes the full pin set; no c0/r2 split check exists. | not-applicable | Target; fail-closed legacy fallback is correctly specified. |
| C08 | Verification order: load/verify manifest, verify every C0-C hash, detect kernel/merge/oracle additions, verify actuator binding/oracle digest, verify per-change C0Approval (root threshold + two distinct C0-scoped seats), deny on any failure. (L110-123) | behavior | target | Target only; `src/change_harness/root/c0_approval.py:3` says the new verifier is "not yet wired into the C0 admission path". | not-applicable | Target; C0Approval v2 is a primitive, not live admission. |
| C09 | Update flows for C0-C, C0-S, and R2 are separate; C0-S does not rewrite the C0-C manifest. (L127-155) | process | target | Design text; consistent with C0-C/C0-S split in `c0-definition.md:25-40`. | verified | Process design is coherent; not implemented. |
| C10 | Migration: present design/ceremony checklist, add read-only preview, run offline root ceremony, land dual-lock, cut over, remove legacy pin after a full release cycle and rollback rehearsal. (L159-167) | process | target | Design text only; no root ceremony has been executed for a new deployment (`root-continuity.md:115-117`). | not-applicable | Target; phased migration is explicit. |
| C11 | Acceptance: manifest validates; every C0-C path has exactly one hash; missing/invalid/stale fails closed; C0-C requires root threshold + two C0-scoped seats; R2 lock independent; C0-C cannot move into R2; actuator/oracle bound; rollback tested before cutover. (L171-178) | acceptance | target | Design text; consistent with `root-manifest-lifecycle.md:53-56` and `design-contract.md:1062-1065` blockers. | verified | Acceptance criteria are design-consistent, not current behavior. |
| C12 | Read-only preview commands; the preview lists exact C0-C/C0-S candidates with sha256, excludes root READMEs/examples, ordinary tests, CI-only workflows and product paths; fails the contract test on overlap or missing candidates; explicitly not root-signed. (L184-198) | command/behavior | current | `c0_manifest_preview.py:24-63` defines `C0_C_LITERALS`; `:68-72` defines C0-S patterns; `:96-124` builds and reports overlap/missing; `test_c0_manifest_preview.py:28-45` asserts no overlap/missing and exclusion of CI/product paths. Ran 4 OK. | verified | The preview is read-only and non-authority. It includes four `.github/workflows/*` merge/verdict actuators even though it excludes ordinary CI; the page's "merge/verdict actuators" wording covers this. |
| C13 | "At the 2026-12-13 snapshot the preview yields 43 C0-C and 54 C0-S candidates with no overlap and no missing candidates." (L200-202) | count | current snapshot | Current HEAD run: 43 C0-C, **60** C0-S, overlap `[]`, missing `[]`. The 54 count matches commit `fa3ccb45` (the page's last change); six public schema files were added later by `3e463b58` and `b95a2786` under `spec/public/schemas/`. | contradicted | C0-C count is still 43; C0-S count is stale (60 at current main). Update or drop the exact count. |
| C14 | "These are candidate counts, not an approved manifest." and the preview "must not be copied into `root/c0.lock` without the root ceremony and the C0Approval path." (L202-205) | authority | current/target | Preview schema `change-harness/c0-manifest-preview/v0.1`; notes include "Preview only: not root-signed and not authority" (`c0_manifest_preview.py:101-106`); no `root/c0.lock` exists. | verified | Correctly not authority. |
| C15 | Open decisions: kernel boundary/entrypoint, hidden-oracle runner/image ownership, R2 lock location/update owner, root threshold (2-of-3 minimum), whether C0-S shares the C0-C manifest transaction. (L207-214) | design/authority | target | Explicit open list; `root-manifest-lifecycle.md` sets profile defaults but not the kernel/oracle/R2-lock choices. | not-applicable | These are owner/architecture decisions; page correctly says target until decided. |

## Findings

- `C13` — stale current snapshot. The page's "54 C0-S" was correct at `fa3ccb45`, but current main has 60 C0-S candidates because six public profile schemas were published under `spec/public/schemas/` by `3e463b58` and `b95a2786`. The C0-C count (43) and the no-overlap/no-missing result still hold. This is minor doc drift, not a design defect.
- `C12` — the preview's exclusion language is slightly coarse: it excludes ordinary CI and product paths but includes the four merge/verdict workflow actuators. The page's §8 parenthetical already names merge/verdict actuators, so the reader is not misled; a precision edit is optional.
- `C01`/`C06`/`C07` — the page correctly labels itself target and does not claim the split is live. `root/c0.lock` and `gate/r2.lock` are absent; `root/gates.lock` is the conservative monolith. No contradiction with the current root state.
- `C08`/`C11` — the target per-change C0Approval is not live: `src/change_harness/root/c0_approval.py:3` says it is not wired, and the current admission root-approval schema is v0.1 root-only (`spec/admission/schemas/root-approval.schema.json`). This is a correctly labeled target, not a documentation defect.
- `C15` — the five open decisions are real owner/architecture decisions; the page is right not to present them as settled. They should be carried into the P2 design review rather than treated as documentation drift.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (primary; the P2 manifest/lock split is target design), with minor `doc-drift` for the C0-S count in `C13`.
- `design_disposition`: `evaluate-design` (target design is coherent and should go to P2/architecture review); `update-doc` for the stale 54/60 count.
- `repair_target`: doc (count) and none for the target design itself; implementation remains a P2 roadmap item.
- `owner_decision`: yes for the five open decisions in §9 and for adopting the target manifest shape; no for the count fix beyond doc ownership.
- Next action: doc owner changes "54 C0-S" to the current 60 (or removes the exact count and says "43/60 at the time of writing"); architecture owner takes the kernel boundary, hidden-oracle ownership, R2 lock location, threshold, and C0-S transaction questions into P2 review. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`. Page doc unchanged since base `08a96e85`.

### Fixed claims
- C08's "not wired" evidence is fixed: `src/change_harness/root/c0_approval.py:1-6` now says the verifier branch is wired into `verification/verify.py` behind policy opt-in; `verify.py:1618-1628,1875-1997` contains the `c0_approval` branch requiring a verified live binding and nonce store; `c0_approval.py:51-71` adds durable `FileNonceStore`. No shipped policy declares `c0_approval`, so the C0-C manifest/per-change approval remains not live.
- Preview behavior re-verified: `c0_manifest_preview.py --json` yields 43 C0-C and 61 C0-S candidates, overlap `[]`, missing `[]`; `tests.contract.authority.test_c0_manifest_preview` 4 tests OK. C12's exclusions/actuator wording still matches the script. Target manifest/lock split still absent (`root/c0.lock`, `gate/r2.lock` absent; `root/gates.lock` monolith; root audit historical/no signer).

### Remaining contradictions
- `C13` is still stale, and now further: `c0-critical-manifest.md:200` says 43 C0-C / 54 C0-S; report already found 60, and HEAD yields **61** C0-S (43 C0-C holds, overlap/missing empty). Update to 43/61 or drop the exact count.
- C08 target remains non-live: no `root/c0.lock`, no shipped `c0_approval` policy, admission `root-approval.schema.json` remains v0.1 root-only single-signature, and seat-registry digest binding is absent.
- Section 9's five open decisions remain open (kernel boundary/entrypoint, hidden-oracle runner/image ownership, R2 lock location/update owner, root threshold/2-of-3 minimum, whether C0-S shares the C0-C manifest transaction).

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: the stale count contradiction remains and the five §9 owner/architecture decisions are open; D11-c0-design is still pending in the C0 design workstream.

### Owner decisions
- Architecture/owner must decide the five §9 items and adopt the target manifest shape; the count fix is doc-only.

### Evidence
- Preview command: `PYTHONPATH=src python3 tests/contract/authority/c0_manifest_preview.py --json` -> `counts={"c0_c": 43, "c0_s": 61}`, `overlap=[]`, `missing=[]`.
- `PYTHONPATH=src python3 -m unittest tests.contract.authority.test_c0_manifest_preview -q` -> 4 tests OK.
- 44-test C0/roles/guard run passes; `root_state_audit.py` still `historical-root-no-active-signer`; `root/` has no `c0.lock`.
