# Page audit: docs/design/authority/c0-definition.md

Base: `74b3f62` (current-main page; ledger `base_sha`)
Lifecycle: mixed (normative target plus a dated current-implementation section)
Audit state: code-verified
Doc reader: kilo (page-first audit)
Code verifier: kilo (page-first audit)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | Status: "normative target, owner consensus 2026-12-11 … current implementation is conservative and is mapped in Current implementation status" (L3-7) | status | target/current | Status line explicit; target and current sections separated (L161-187) | verified | Labels are explicit. |
| C02 | "C0 is an authority class, not a risk tier … the minimal set whose compromise lets an agent grant itself authority / change who decides / change valid evidence / choose the verdict actuator / fake green" (L11-21) | definition | target | Normative design statement; no code constant to compare | not-applicable | Core target definition. |
| C03 | "C0-C is enumerated by a root-signed manifest of exact files and hashes" (L27-28) | manifest/authority | target | No `root/c0.lock`, C0-C manifest, or C0-C verifier exists (`ls root`, `grep c0.lock`); `root/gates.lock` holds only digests | not-found | Valid-unimplemented target; L205-207 lists it as an open gap. |
| C04 | "Every C0-C change requires a per-change C0Approval: root threshold + two C0-scoped seat proofs … A root-only or singleton approval is invalid" (L38-42) | authority | target | Roles still define `C0` as 0 reviewers + per-change root (`src/change_harness/policy/roles.py:153-162`); no C0-C seat-quorum profile | not-found | Valid-unimplemented target; contradicts the current C0 route, as L64-66 says. |
| C05 | "Every C0-S change requires the same per-change approval … **No C0 standing grant is allowed**; a grant may cover R3 only" (L53-61) | authority | target | `policy/roles.py` has no C0-S profile; live policy has no `c0_delegation`; but code still implements a `C0-SCOPED` standing-grant path (`src/change_harness/root/grants.py:233-237`; `src/change_harness/verification/verify.py:1777-1860`; `tests/unit/admission/test_c0_delegation.py` 33 tests OK) | contradicted | Target is explicit, but the code's C0-SCOPED grant path directly conflicts with "no C0 standing grant". |
| C06 | "C0-S is not routed … the `c0_delegation` verifier branch is disabled and does not independently verify signatures/quorum" (L177-179) | implementation status | current | Branch is present and called when root approval is absent (`verify.py:1532-1546`); `_c0_delegation_errors` verifies grant signature, seat independence, quorum, expiry, coverage (`:1777-1900`); 33 tests pass | contradicted | "Disabled" at most means "not declared by the live policy"; "does not verify signatures/quorum" is false. |
| C07 | "`policies/change-harness.policy.json` currently classifies exactly `root/**`, `spec/**`, and `.github/workflows/**` as C0, with `default_risk: C0`" (L165-167) | policy | current | `policies/change-harness.policy.json`: `c0` list is exactly those three; `default_risk: C0` | verified | Exact match. |
| C08 | "`policies/universal.policy.json` is the consumer floor and has a larger C0 list, including `gate/**` and verifier-core modules" (L168-169) | policy | current | `policies/universal.policy.json` C0 includes `root/**`, `.github/**`, `gate/**`, `spec/**`, verifier/permit/admission modules | verified | Exact match. |
| C09 | "The monolithic `root/gates.lock` pins `GATE_SCRIPT_FILES` and `GATE_SCRIPT_PATTERNS`; changing a pinned R2 file moves the root lock" (L170-173) | pin/behavior | current | Lock stores `gate_scripts_digest`/`gate_workflows_digest` (`root/gates.lock:35-40`); the file sets live in `scripts/check_trust_policy.py:22,451`; digest recomputation is in `tools/gate_digest.py`/`scripts/trusted_tests.py:259` | verified | Wording is imprecise: the lock pins *digests over* those sets, not the sets themselves. |
| C10 | "`src/change_harness/root/grants.py` has a separate non-delegable `PROTECTED_PATH_PATTERNS` barrier" (L174-176) | code/path | current | `src/change_harness/root/grants.py:30-86,133-143`; barrier used at `:218-220` | verified | — |
| C11 | "The live ruleset requires only `test`, `test-311`, and `ledger-integrity` … still has an `always` bypass" (L180-183) | live control | current | Corroborated by `docs/adr/0022-do-not-gate-the-ruler.md:3,50-52`, `docs/design/authority/c0-and-root.md:24`, `docs/design/architecture/repository-layout.md:111`; not re-measured here | unknown | External fact; page uses it correctly as a declared-vs-live gap. |
| C12 | "`services/**` and `deploy/**` are R3; `examples/**` and `templates/**` R2; ordinary tests R2/R1; README/ADRs/design R3" (L84-93,L126-133) | classification | current policy | `policies/change-harness.policy.json` r2 contains `examples/**`, `templates/**`; r1 `tests/**`; r3 `services/**`, `deploy/**`, docs/design; default C0 | verified | Ordinary tests classify R1 by policy, R2 only in the broader "code/test fixture" sense. |
| C13 | "Unknown/unclassified -> C0 (fail closed)" (L108) | behavior | current | `default_risk: C0`; classifier default behavior; `c0_effective_map` reports default-C0 paths | verified | — |
| C14 | Effective-map commands and report classes (L140-159) | command/output | current | `tests/contract/authority/c0_effective_map.py` exists; `--check` exits 0 with `effective C0: 251/1564 (hidden=131, default=25, pin_gaps=0, unpinned_hooks=0)`; `--json` emits hidden/default/pin-coupled/protected/universal-only buckets | verified | Counts are point-in-time; command and classes verified. |
| C15 | "ADR 0002/0005 drift — corrected … no C0 standing grant; C0-C and C0-S require per-change root threshold plus two seats" (L189-211) | design consistency | current | `tests/contract/authority/test_c0_authority_consistency.py` (4 tests OK) checks canonical phrases in ADRs 0002/0005 and removal of old grant phrases; ADR 0002/0005 contain "no C0 standing grant" | verified | Doc consistency is enforced; code still carries the conflicting grant path (C05). |

## Findings

- `C05`/`C06`: the sharpest contradiction. The canonical target rejects any C0 standing grant, and the current-status section says the `c0_delegation` branch is disabled and does not verify signatures/quorum. Current code still has an active `C0-SCOPED` standing-grant implementation: `root/grants.py` requires two distinct seats for that scope, and `verification/verify.py` verifies the grant, seats, quorum, expiry, coverage, and protected prefixes. The live policy does not declare `c0_delegation`, so the path is inert in this deployment, but the code is neither disabled nor non-verifying. This is a target-vs-implementation conflict, not just stale wording.
- `C03`/`C04`: C0-C manifest and per-change root+two-seat approvals are correctly labeled target and correctly absent. No root-signed C0-C manifest exists.
- `C09`: minor wording drift: `root/gates.lock` contains digests, not the `GATE_SCRIPT_FILES`/`GATE_SCRIPT_PATTERNS` constants. The composition behavior (pinned R2 edit moves the lock) is correct.
- `C11`: the live ruleset claim is an external fact and should be re-measured before reuse; the page itself treats C0 as declared-only, which is consistent with the repository's own status docs.
- `C15`: the ADR drift was corrected and is test-enforced, but the code's C0-SCOPED grant support means the implementation has not converged on the canonical model.
- No contradiction found in the policy tier map, default-C0 behavior, protected barrier, or the effective-map tool.

## Proposed disposition

- `drift_type`: `sync-drift`
- `design_disposition`: keep the canonical target; correct the current-status claims about `c0_delegation`; decide whether the C0-SCOPED grant code is dead code to remove or a deliberate transitional path (owner decision).
- `repair_target`: both — doc correction for C06/C09, implementation follow-up for the C0-SCOPED standing-grant path and the C0-C/C0-S migration if the target is to become live.
- `owner_decision`: yes (C0 authority model, standing-grant removal, live ruleset).
- Next action: revise L177-179 to state that the branch is present but not declared by the live policy, record the code-vs-target conflict, and route the C0-C/C0-S migration through the owner queue.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98` (#1001/#1037/#1039/#1045).

### Fixed claims
- C04's "roles.py has C0 0 reviewers + per-change root / no C0 seat-quorum profile" is fixed: `src/change_harness/policy/roles.py:153-167` now routes C0 with 2 reviewers + root plus verifier/adjudicator/merger, and `docs/design/authority/c0-definition.md:179-183` records this. `tests/unit/policy/test_roles.py` and `tests/contract/authority/test_c0_standing_grant_guard.py` updated and pass.
- The "not wired" state of the per-change primitive is fixed: `verify.py:1618-1628` routes a policy `c0_approval` to `_c0_per_change_errors` (`:1875-1997`), which requires a verified live binding and a nonce store (`:1901-1906`) and binds repo/base/head/candidate/policy/epoch/c0_paths/evidence digests; `src/change_harness/root/c0_approval.py:51-71` adds durable `FileNonceStore` (O_EXCL, 0600, fsync). No shipped policy declares `c0_approval` (`test_c0_standing_grant_guard.py:19-26`), so C0 remains not live, as the page says.

### Remaining contradictions
- L66-67 still says "It is not routed in the current reference deployment; the current `C0` route is root-only with zero reviewers" — contradicts L179-183 and `roles.py:153-167` (the earlier paragraph was missed by #1039).
- L181-182 "legacy `c0_delegation` branch is guarded off and does not independently verify signatures/quorum": the legacy branch is still present/callable when a policy declares `c0_delegation` (`verify.py:1999`, `root/grants.py:183-241`, which consumes policy-supplied `signature_valid`/`quorum_ok` plus seat checks). A temp-file probe shows `load_policy` accepts both `c0_delegation` and `c0_approval`; the only guard is the shipped-policy contract test.
- L209-211 still lists "root-threshold and seat-proof nonce replay" as an open implementation gap; the durable nonce store and mandatory nonce binding have landed. Remaining gaps: root-signed C0-C manifest, lock split, required verdict/docs-only coverage, D-13.
- C05 target "No C0 standing grant" still conflicts with code: `root/grants.py:233-237` still supports `C0-SCOPED`, `review/r3_seats.py:75` includes `C0-SCOPED` in delegable risks, and `review/review_policy.py:118-130` still enforces C0 3-of-3 while the target says two C0-scoped seats. No shipped policy declares `c0_delegation`; legacy `_c0_delegation_errors` remains in `verify.py`.

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: active target-vs-code conflicts (`C0-SCOPED`, 3-of-3 review floor, stale doc lines) remain and D11-c0-design is still owner-deferred pending the C0 workstream/live policy; D1's live ruleset remains preview-only owner-gated.

### Owner decisions
- D47 decided the target model (per-change root + two C0-scoped seats, no standing grant); D11-c0-design is owner-deferred to the C0 design workstream and still pending. Owner must authorize removal of the legacy C0-SCOPED/`c0_delegation` path and any live C0 policy/ruleset change.

### Evidence
- `PYTHONPATH=src python3 -m unittest tests.unit.verification.test_c0_per_change tests.unit.root.test_c0_approval tests.contract.authority.test_c0_standing_grant_guard tests.contract.authority.test_c0_authority_consistency tests.unit.policy.test_roles -q` -> 44 tests OK.
- `PYTHONPATH=src python3 tests/contract/authority/c0_effective_map.py --check` -> `c0-effective check: OK`; `root_state_audit.py` unchanged historical-root-no-active-signer.
- Temp-copy `load_policy` probe accepted policies containing `c0_delegation` and `c0_approval`.
