# Page audit: docs/design/authority/root-continuity.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: mixed (accepted target design plus an explicit current-state audit)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **accepted target design**, 2026-12-13. This is the canonical design ... consolidates ... ADR 0046 ... ADR 0033 ... ADR 0037." (L3-L6) | status/dependency | current design | `docs/adr/status.json`: 0046 Accepted/implementation none; `tests/contract/authority/test_root_continuity.py:17-31`; `docs/design/authority/README.md` links the page | verified | none |
| C02 | "not a live-root claim ... historical 1-of-1 root public key but **no active root private key**; ADR 0037's bootstrap exception is current" (L8-L10) | live-control | current | root audit: `state: historical-root-no-active-signer`, `signer-available: False`; `root/trustees.yaml:2-5`; `docs/operations/root/root-limitations.md:5`; `docs/adr/status.json` 0037 Accepted/transitional | verified | `trustees.yaml` still records offline-encrypted custody, but no active signer exists. |
| C03 | States table (`never-held`, `active`, `rotation-pending`, `lost`, `compromised`, `retired`) and no silent fingerprint reuse (L28-L36) | design/state model | target | ADR 0046 lifecycle; `docs/design/authority/root-manifest-lifecycle.md`; no runtime state machine claimed | verified | Target model only. |
| C04 | Decision matrix for planned rotation, successor, key loss, unknown ledger use, never-held, compromise, 1-of-1 loss (L40-L48) | design | target | ADR 0046; ADR 0033; root-manifest lifecycle | verified | Target only. |
| C05 | Invariants 1-2: root identity is deployment + fingerprint; a new root cannot self-authorize (L52-L57) | authority/design | target | ADR 0046:29-38; ADR 0033:2-5; root continuity contract test | verified | none |
| C06 | Invariant 3: "C0 requires at least Standard. Basic 1-of-1 is pilot-only ... Standard is 2-of-3 root; Regulated is 3-of-5 root" (L58-L60) | authority/design | target | `docs/design/authority/root-manifest-lifecycle.md:43-55`; ADR 0046:32-35; design register D12:76 | verified | ADR 0046:63-64's 2-of-2/2-of-3 is the online checkpoint threshold, not the root profile. |
| C07 | Invariants 4-6: two-sided rotation; out-of-band fingerprint pin; consumers fail closed (L61-L68) | authority/design | target | ADR 0046:4,8,11; ADR 0007 | verified | no `adopt-root`/re-adoption command found. |
| C08 | Invariants 7-9: C0 is per-change root + two C0-scoped seats with no standing grant; external establishment is outside the PR; compromise is not loss (L69-L76) | authority/design | target | `docs/design/authority/c0-definition.md:25-65`; `docs/design/design-contract.md:369-380`; ADR 0033; `docs/design/admission/c0-standing-grants.md:3-21` | verified | Current code retains dormant `_c0_delegation_errors` (`src/change_harness/verification/verify.py:1777-1798`); no shipped policy enables it (`tests/contract/authority/test_c0_standing_grant_guard.py:17-28`). |
| C09 | Invariants 10-12: transparency/revocation; 1-of-1 is never verified separation; no silent new root (L77-L83) | authority/design | target | ADR 0046; `docs/operations/root/root-limitations.md:5-12` | verified | Target only. |
| C10 | External establishment record fields: deployment/outgoing/incoming fingerprints, known_use, one-installation boundary, proof-of-possession, operators, incident/residual risk, verifier output (L87-L99) | schema/design | target | ADR 0033:2,119-149; `docs/operations/root/root-adoption.md:1-10` | verified | Code is deferred/quarantined; audited records are empty. |
| C11 | Consumer re-adoption: pin fingerprint; verify manifest; fail closed; explicit re-adoption; re-verify in-flight work; never accept a root from the same change (L103-L111) | behavior/design | target | ADR 0046:11; `docs/operations/root/new-deployment-root.md:112-118` | verified | No explicit re-adoption command/implementation found. |
| C12 | "Owner decision: path B — the old 1-of-1 root is retired; a new deployment root (Standard 2-of-3) will replace it. No continuity ... The new root has not been provisioned." (L115-L117) | decision/status | current | `docs/operations/root/new-deployment-root.md:5-18`; `docs/operations/root/root-limitations.md:14-15`; root audit shows no new root | verified | New root is planned, not provisioned. |
| C13 | Audit command and output: `state=historical-root-no-active-signer`, fingerprint `c6:6f:...:a3:75`, solo/1-of-1, `R0-only-preview`/`R0`, `c0.lock=false`, external anchor false, signer unavailable (L120-L129) | live-control | current | reproduced by `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py` | verified | Exact match. |
| C14 | Current artifacts: historical root, no active key, ADR 0037 current, ADR 0028/0029/0033/0034 Deferred/Experimental and quarantined, ADR 0046 implementation none, verdict not a required check, no C0 drill, no 2-of-3 profile (L132-L143) | status | current | `root/trustees.yaml`; `docs/adr/status.json`; live ruleset API; `docs/operations/root/root-limitations.md:9-12` | verified | Live ruleset still has a User `always` bypass and lacks `change-harness/verdict`. |
| C15 | Migration plan (L149-L158) including "Accept ADR 0046 and this continuity design"; relationship section maps ADR 0046/0033/0028/0029/0037 (L175-L181) | plan/dependency | target | ADR 0046 is already Accepted (2026-12-13); ADR relationships match `docs/adr/status.json`; the rest maps to target work | contradicted | Step 4 is stale: ADR 0046 is accepted; the page is already the canonical design. |

## Findings

- `C02`/`C13`/`C14`: the current-state section is exact. The audit output was reproduced verbatim, including the fingerprint, `solo/1-of-1`, `R0-only-preview`, `c0.lock=false`, `external-anchor: False`, and `signer-available: False`. The live main ruleset still does not require `change-harness/verdict`, so the page's "verdict is not a live required check" is correct.
- `C06`: the root profile thresholds are not in conflict with ADR 0046. The ADR's "Standard uses 2-of-2" and "Regulated uses 2-of-3" lines describe the online checkpoint, while its root roles and `root-manifest-lifecycle.md:43-55` use Standard 2-of-3 and Regulated 3-of-5. No repair is needed.
- `C08`: the "no C0 standing grant" invariant is correct as target design and is enforced for shipped policies by a contract guard, but the legacy `c0_delegation` branch remains in `verify.py` and a policy carrying `c0_delegation` loads without rejection. Phase 0 P0-2 explicitly removes this path. This is an implementation dependency, not a page drift.
- `C15`: the migration step to "accept ADR 0046" is stale because ADR 0046 was accepted before this page. Change it to "implement ADR 0046" or record the remaining acceptance action.
- `C11`: no consumer `adopt-root`/re-adoption implementation was found. This is correctly labeled target, but the migration plan and consumer section should keep an explicit implementation gap.

## Proposed disposition

- `drift_type`: valid-unimplemented, with one stale migration step.
- `design_disposition`: keep-current (accepted target design); routine doc repair for the migration step.
- `repair_target`: both — doc repair for L149-L158; implementation for RootManifest/checkpoint/rotation/re-adoption and the removal of the dormant C0 delegation path.
- `owner_decision`: yes — root provisioning, ceremony/drill execution, and the Phase 0 C0-delegation removal are owner/implementation decisions; the continuity design itself is already accepted.
- Next action: fix "Accept ADR 0046" to "implement ADR 0046"; keep the current-state audit as the baseline; implement P0-3/P0-5 root lifecycle and remove `c0_delegation` before any C0-live claim.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`. Page doc unchanged since base `08a96e85`.

### Fixed claims
- Current-state claims re-verified verbatim: `root_state_audit.py` still reports `historical-root-no-active-signer`, fingerprint `c6:6f:23:29:...:a3:75`, profile `solo/1-of-1`, authority `R0-only-preview / R0`, `c0.lock=False`, `external-anchor=False`, `signer-available=False`. ADR 0046 is Accepted (design, implementation none); ADR 0037 still the bootstrap exception; ADR 0028/0029/0033/0034 Deferred/Experimental; no active root.
- C08's shipped-policy guard still holds and was extended: `tests/contract/authority/test_c0_standing_grant_guard.py` now rejects both `c0_delegation` and `c0_approval` in shipped policies; the new `c0_approval` branch (`verify.py:1618-1628,1875-1997`) and durable nonce store (`c0_approval.py:51-71`) are opt-in only and do not create a live C0 path. Legacy `_c0_delegation_errors` remains (`verify.py:1999+`).

### Remaining contradictions
- `C15` remains unfixed: `root-continuity.md:152` still says "Accept ADR 0046 and this continuity design" although ADR 0046 is already Accepted (design) and this page is the accepted target design; it should say implement ADR 0046 / record the remaining action.
- C08 caveat still applies: `load_policy` accepts a policy carrying `c0_delegation` (temp-copy probe; no load-time rejection), and legacy `_c0_delegation_errors` remains; only shipped-policy guard and Phase 0 P0-2 removal hold the line.
- Target gaps unchanged: no RootManifest/RootCheckpoint/rotation/re-adoption implementation; permit/ledger lack target fields/events; no active root; path B new Standard 2-of-3 root not provisioned; no consumer `adopt-root` implementation (C11 target).

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible as written: the stale migration-step contradiction remains, and root provisioning/ceremony/drill execution plus Phase 0 `c0_delegation` removal are still owner/implementation actions. The continuity design and path B are already owner-accepted, so after the L152 doc repair and treating root provisioning as deferred execution rather than a new approval, the remaining design is target/deferred.

### Owner decisions
- Owner decision path B is recorded (`root-continuity.md:115-117`; `docs/operations/root/new-deployment-root.md:3-17`): retire old 1-of-1 root, new Standard 2-of-3 deployment root, no continuity claimed, consumers re-adopt.
- Still pending: provision the new root/run ceremony/drills, and complete removal of the legacy C0 delegation path (D11-c0-design workstream pending). Deferred ADRs 0033/0028 remain deferred.

### Evidence
- `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py` output matches above.
- 44-test C0/roles/guard/consistency run passes; temp-copy `load_policy` accepted `c0_delegation` and `c0_approval`.
