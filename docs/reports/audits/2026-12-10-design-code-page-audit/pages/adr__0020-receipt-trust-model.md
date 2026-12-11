# Page audit: docs/adr/0020-receipt-trust-model.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted decision with shipped receipt schema/shape code; historical verification record; ADR 0045 terminology amendment)
Audit state: code-verified
Doc reader: Kilo (batch2-doc-3)
Code verifier: Code Verifier (batch 2, pair 4)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Accepted by ADR 0040 (2026-12-09); shipped receipt schema/code." (L3) | status | current | `docs/adr/0040-v0-1-authority-decisions.md:92` lists 0020 as Accepted (shipped); schema and `verification/receipt.py` exist at base | verified | Acceptance record and shipped artifacts both present. |
| C2 | "Merged under the owner's standing instruction that changes to this repository may be landed without per-change root signature." (L5-L6) | authority | current | `docs/adr/0037-no-root-reference-bootstrap.md:20-24` (owner merges C0 under bootstrap); `docs/adr/0040-v0-1-authority-decisions.md:53-57` | verified | Recorded as owner bootstrap, not a general authority change. |
| C3 | "measured against `main` at `e385a54`, synced 2026-11-30" (L7) | baseline | historical | `git cat-file -t e385a54`; commit is `docs(operations): how to verify on a host that is not yours (#461)` | verified | Baseline object exists. |
| C4 | the "receipt" is now called **LandingReceipt** (L11-L12) | terminology/status | current | `docs/adr/0045-local-first-evidence-observation.md:52-56,68-69` | verified | ADR 0045 names LandingReceipt separately. |
| C5 | ADR 0045 adds **DecisionReceipt**; no embedded signature; names a detached bundle; not authority; permit is the only merge authorization (L12-L15) | authority/schema | current | `docs/adr/0045-local-first-evidence-observation.md:52-59`; `gate/github/merge_pr.mjs:248-268` requires permit/report, not a receipt | verified | Receipt remains non-authoritative. |
| C6 | "`receipt.schema.json` required `signatures` to contain at least one entry." (L19) | schema | historical | at `e385a54`: `spec/v0.1/receipt.schema.json:23-33` (`minItems: 1`) | verified | Historical schema state confirmed. |
| C7 | permit schema pins the same array to `const: []` (L20) | schema | current | `spec/admission/schemas/merge-permit.schema.json:62-65`; also `const: []` at `e385a54` | verified | Permit schema has the opposite rule. |
| C8 | "Trust comes only from the external cosign bundle verified by cli.py / merge_pr.mjs; verify.py never reads this array." (L22-L25) | authority/schema | current | quote is `merge-permit.schema.json:65`; but `verification/verify.py:408-415` reads `permit["signatures"]` for revoked key ids; `gate/github/merge_pr.mjs` contains no cosign/verify-blob call | contradicted | The quoted consumer names/paths are stale and the "never reads" sentence is false. |
| C9 | "the only actor that assembles a receipt is the component that performed the merge" (L28-L29) | behavior/authority | current | no production caller of `build_receipt` (only tests and package export); `gate/github/merge_pr.mjs:547-548` writes a ledger event, not a receipt | not-found | There is no receipt producer at base, so the premise has no current instance. |
| C10 | "`signatures` becomes `const: []`." (L50) | schema | current | `spec/admission/schemas/receipt.schema.json:23-26` | verified | Exact. |
| C11 | receipt gains required `permit_bundle_digest` and optional `signed_payload_digest` (L50-L53) | schema/fields | current | `spec/admission/schemas/receipt.schema.json:7,28-37`; `verification/receipt.py:25-46,115-129` | verified | Required/optional status and digest patterns match. |
| C12 | "An agent may assemble the receipt. It still cannot make one authoritative..." (L55-L56) | authority/behavior | current | `build_receipt` adds no signature (`verification/receipt.py:205-290`); `signatures` stays empty; permit remains the authority | verified | Design property holds in code. |
| C13 | L1 shape: `change_harness.receipt.shape_errors` (L64) | path/symbol | current | `change_harness.receipt` is a compatibility shim (`src/change_harness/receipt.py:1-14`); canonical `shape_errors` at `verification/receipt.py:66` | verified | Import path works; canonical location moved. |
| C14 | L2 binding: `permit_id`, `head_sha`, `landed_tree_sha` equal permit's; `git rev-parse <merge_commit_sha>^{tree}` equals `landed_tree_sha` (L65) | fields/behavior | current | `verification/receipt.py` only checks shape (`shape_errors`) and chain links (`chain_errors`); no permit comparison or `git rev-parse` in the module or callers | not-found | No automated L2 verifier; if this is a manual audit step, the ADR should say so. |
| C15 | `cosign verify-blob --key root/trusted-permit.pub --bundle <bundle> <permit.json>`, key digest pinned in `root/gates.lock` (L66) | command/path | current | `scripts/permit_verify.py:10-19` uses `CosignVerifier.verify` with `--insecure-ignore-tlog=true`; `verification/signature.py:60-88`; `root/gates.lock:32` pins `permit_public_key_digest` | verified | Mechanism exists; the exact command adds `--insecure-ignore-tlog=true` and a key-digest argument. |
| C16 | L4 provenance: `sha256` of the bundle file equals `permit_bundle_digest` (L67) | behavior | current | no code compares a bundle file digest to a receipt field; `receipt.py` only validates the digest format | not-found | No automated L4 check at base. |
| C17 | L3 stops a merger lying because the permit's `result_tree_sha` was signed before the merge and L2 compares them (L69-L70) | authority/security | current | permit signing/binding exists (`verification/permit.py:145-175`), but no landing receipt is produced or compared | not-applicable | Trust rationale for a receipt flow that is not exercised at base. |
| C18 | "A receipt never proves anything by itself. Reading one means running L1-L4" (L74-L75) | behavior/authority | current | schema/description says the receipt names a detached bundle and is not authority (`receipt.schema.json:23-37`); permit is required by `merge_pr.mjs:248-268` | verified | Statement is consistent; L2/L4 are manual at base (C14/C16). |
| C19 | `tests/test_receipt.py` previously used an embedded signature as its positive case; now negative (L76-L77) | test behavior | current | base `tests/unit/test_receipt.py:87-98` (empty is valid; embedded signature rejected); at `302f70b` the file was `tests/test_receipt.py` | verified | Path moved to `tests/unit/`; the negative case is present. |
| C20 | non-empty `signatures` no longer validates; no receipts exist because no code produced one (L78-L79) | behavior/status | historical | `git ls-files`/repo search finds no receipt document; no production `build_receipt` caller; `gate/github/merge_pr.mjs` writes ledger events only | verified | No tracked receipt and no producer at base. |
| C21 | `scripts/policy_verify_report.py` and `scripts/trusted_evidence.py` hardcode `"signatures_verified": False` meaning "not checked" (L80-L84) | path/behavior | current | `scripts/policy_verify_report.py:48`; `scripts/trusted_evidence.py:845`; `report.py:36-46` maps False to INCOMPLETE when no errors | verified | Exact fields; semantics match. |
| C22 | "Against a permit issued by `scripts/permit_issue.py` over `fd0725e..ac59bc5` ... a receipt was built and checked" (L88-L89) | historical evidence | historical | both commits exist; no receipt artifact or command transcript is tracked | not-found | Historical run cannot be reproduced from repository artifacts. |
| C23 | `receipt_id rcpt_8157...`, `permit_bundle_dig sha256:f3135bb1f6812...`, `landed_tree 54b94df6af7c` (L92-L95) | schema/evidence | historical | values occur only in the ADR text; no fixture, ledger entry, or receipt file contains them | not-found | Point-in-time values; source artifact absent. |
| C24 | reverse checks reject an embedded signature/missing `permit_bundle_digest`/malformed digest; emptying verifier rules fails 23 assertions (L100-L102) | behavior/test count | current | base tests cover the three negative cases (`tests/unit/test_receipt.py:92-112`); reproduction at implementation commit `302f70b`: setting `shape_errors` to return `[]` makes the suite fail 23 tests; at base the same mutation fails 25 of 31 tests | verified | Historical 23 count reproduced at `302f70b`; current base count differs. |

## Findings

- Verification environment: code was executed from a `git archive` export of base `2420fd8...` (`/tmp/kilo/ch-base-2420fd8`) and, for baseline/historical checks, from exports of `e385a54` and `302f70b`. `PYTHONPATH=src python3 -m unittest tests.unit.test_receipt` at base: 31 tests OK. The 23-failure reproduction was a copy of `302f70b` with `shape_errors` short-circuited to `[]`.
- `C8`: the quoted permit-schema sentence is stale in two ways. `verification/verify.py:408-415` reads `permit["signatures"]` to reject a revoked signature key, so "verify.py never reads this array" is false; and the named consumers are not accurate. `gate/github/merge_pr.mjs` exists but contains no `cosign`/`verify-blob` call; permit signature verification is performed by `admission_cli.py`/`CosignVerifier` (`admission_cli.py:618-628`, `verification/signature.py:60-88`). The receipt schema description was updated to name `permit_verify.py`, but the ADR still quotes the older permit text.
- `C14`/`C16`: the ADR presents four trust layers as "how it is checked", but only L1 shape and chain are implemented in `verification/receipt.py`. There is no receipt verifier that compares `permit_id`/`head_sha`/`landed_tree_sha` to the permit, runs `git rev-parse`, or hashes the detached bundle against `permit_bundle_digest`. L2/L4 are manual audit procedures unless a verifier is added; the ADR should label them that way.
- `C9`/`C20`: there is no receipt producer. `build_receipt` is exported and tested but has no production caller; `gate/github/merge_pr.mjs:541-548` appends a ledger event and prints a result, not a `change-harness/receipt/v0.1` document. The "only actor that assembles a receipt is the merger" premise therefore has no current implementation.
- `C15`: the actual verifier command includes `--insecure-ignore-tlog=true` and requires a trusted key digest (`scripts/permit_verify.py:10-19`; `verification/signature.py:60-88`). The ADR's shorter command is directionally correct but not the exact invocation.
- `C24`: the 23-failure count is historical and exact at the implementation commit `302f70b` (23 tests failed when `shape_errors` was emptied). At audit base the receipt test suite has 31 tests and the same mutation fails 25, so the ADR's count is stale if read as current.
- `C22`/`C23`: the recorded receipt values are unverifiable from the repository. The commit range `fd0725e..ac59bc5` exists, but no permit, receipt, or transcript with `rcpt_8157...` or `sha256:f3135bb1f6812...` is tracked.
- `C4`/`C5`: the ADR 0045 terminology note is accurate. ADR 0045 says a DecisionReceipt "records what was checked and never authorizes" and that only the permit authorizes (`docs/adr/0045-local-first-evidence-observation.md:52-59`). No code contradiction was found.
- `C20`: the "none exist" claim is accurate at base, but it is an absence claim: it can be invalidated by a future producer. The absence of a producer is the stronger current fact.
- Target/design claims correctly not implemented: L2/L4 automation (C14/C16) and a production receipt assembler (C9). The no-embedded-signature rule itself is implemented and enforced by `shape_errors` and the schema.

## Proposed disposition

- `drift_type`: proposed — mixed; the no-embedded-signature decision and the schema fields shipped and are consistent, but the ADR's consumer names and "verify.py never reads" sentence are stale, L2/L4 are described as checks without an implementation, and the historical 23-assertion count no longer matches the base test suite.
- `design_disposition`: proposed — keep the receipt trust model (empty `signatures`, required `permit_bundle_digest`, permit as sole authority); (a) update the ADR and `merge-permit.schema.json` description to name the actual permit verifiers (`admission_cli.py`, `permit_verify.py`, `CosignVerifier`) and to say `verify.py` reads `signatures` only for revocation-key checks; (b) label L2/L4 as manual audit steps, or add a small receipt-binding verifier if automation is intended; (c) record the `--insecure-ignore-tlog=true`/key-digest detail in C15; (d) refresh the 23-count or mark it as the `302f70b` measurement; (e) keep the ADR 0045 LandingReceipt/DecisionReceipt terminology note.
- `repair_target`: doc (ADR text + the permit-schema description); implementation only if the owner wants L2/L4 automated or a receipt producer.
- `owner_decision`: no for the narrative corrections; yes only if the L2/L4 automation or a production receipt producer is promoted from manual procedure to target code.
- Next action: Design Judge confirms the mixed lifecycle and the manual-vs-automated L2/L4 interpretation; no source or ledger files were changed by this verifier.

## Current-main revalidation 2026-12-10T15:30Z

Targets: origin/main `91e32e7` and live main `dd7ea5e` (one commit ahead). Audit base: `2420fd8`. The ADR file is unchanged. No source or existing docs were edited.

### Fixed

- **None.** No receipt claim changed between the audit base and current main. The receipt schema and `verification/receipt.py` are unchanged, and no receipt producer was added.

### Remaining

- **C8 — remaining.** `spec/admission/schemas/merge-permit.schema.json:66` still says "verified by cli.py / merge_pr.mjs; verify.py never reads this array", but `src/change_harness/verification/verify.py:409-416` still reads `permit["signatures"]` for revoked key ids, and `gate/github/merge_pr.mjs` still contains no `cosign`/`verify-blob` call. Permit signature verification is `scripts/permit_verify.py:10-18` through `CosignVerifier` (`verification/signature.py:46-73`).
- **C9 / C20 — remaining.** `build_receipt` is still only defined at `src/change_harness/verification/receipt.py:204`; no production caller exists. `gate/github/merge_pr.mjs:547` still appends a `change-harness/ledger-event/v0.1` event, not a `change-harness/receipt/v0.1` document. The absence of a producer remains the stronger current fact.
- **C14 / C16 — remaining.** `verification/receipt.py` still implements only L1 shape and chain; there is no consumer of `permit_bundle_digest` outside the receipt module, no `permit_id`/`head_sha`/`landed_tree_sha` comparison to the permit, no `git rev-parse <merge_commit_sha>^{tree}`, and no bundle-file digest comparison. L2/L4 remain manual audit steps.
- **C21 — remaining.** `scripts/policy_verify_report.py:48` and `scripts/trusted_evidence.py:845` still hardcode `"signatures_verified": False`; `src/change_harness/report.py:38-46` still maps False to INCOMPLETE when there are no errors.
- **C24 — historical, unchanged.** `tests/unit/test_receipt.py` still has 31 tests (31 OK, 2026-12-10); the 23-failure mutation count remains a `302f70b` measurement, not a current count.
- **C22 / C23 — still not-found.** The historical `fd0725e..ac59bc5` receipt run and the `rcpt_8157...` / `sha256:f3135bb1f6812...` values are still not tracked; no artifact or transcript exists.
- **C17 — still not-applicable.** The trust rationale for a receipt flow is still unexercised because no receipt is produced or compared.
- **C1 / C4 / C5 / C7 / C10-C13 / C15 / C18 / C19 — verified unchanged.** Acceptance/terminology, `signatures: []`, required `permit_bundle_digest`, optional `signed_payload_digest`, the compatibility shim, the negative embedded-signature case, and the detached-bundle mechanism all still hold. C15's exact verifier now adds `--insecure-ignore-tlog=true` (`verification/signature.py:68-73`) and a key digest (`scripts/permit_verify.py:10-18`), as the audit noted.

### New

- **N1 — new adjacent capability: signed local ledger records and checkpoints (#776).** `src/change_harness/verification/ledger.py` now has `sign_ledger_record`, `verify_ledger_record`, and `write_checkpoint`; `tests/unit/admission/test_ledger.py` passes (21 tests OK). This is not a `change-harness/receipt/v0.1` producer: the CLI/admission `LocalLedger(ledger_dir)` call sites still pass no signing key or trusted keys (`admission_cli.py:633,693`; `cli/main.py:3777,3836`), so the default ledger path remains unsigned-legacy. It does not close C9/C14/C16/C20.
- **N2 — current-doc drift in `spec/README.md`.** The receipt row (`spec/README.md:19`) still says "Not implemented" (accurate) but names `tests/test_schemas.py`, which has moved to `tests/contract/schemas/test_schemas.py`; it also describes the ledger as writing `local-ledger-record/v0.1` without mentioning the new signing/checkpoint path.
- **N3 — merge path changed, receipt path not.** `gate/github/merge_pr.mjs:290-321` now validates a candidate tree and prints `candidate_tree_sha`, but still writes only a ledger event. The receipt trust model is not involved.
- **N4 — no ADR/index change.** `docs/adr/0020-receipt-trust-model.md` and its `docs/adr/status.json` entry are unchanged (Accepted/shipped).

### Remaining gaps

- No production receipt assembler and no automated L2/L4 verifier; the ADR should label the latter manual or add a small binding verifier.
- The permit-schema sentence that names the wrong consumers and says `verify.py` never reads `signatures` is still stale.
- The new ledger signing is not wired to the default admission/CLI ledger path, so it does not make receipts authoritative.

## Repair applied 2026-12-11T02:42Z

no producer/automated verifier and local-ledger caveat.
