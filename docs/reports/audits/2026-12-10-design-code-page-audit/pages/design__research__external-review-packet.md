# Page audit: docs/design/research/external-review-packet.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target/review packet; not a review result
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/research/external-review-packet.md`, `docs/design/design-contract.md`, `docs/design/authority/c0-definition.md`, `docs/design/admission/landing-authority.md`, `docs/design/verification/public-profile.md`, `spec/public/README.md`, `spec/public/profile.md`, `docs/design/verification/conformance-vectors.md`, `docs/design/research/design-decision-register.md`, `tests/contract/docs/test_public_profile_fixtures.py`, `tests/formal/landing_model.py`, `tests/unit/admission/test_ledger.py`, `gate/github/tests/merge_pr.test.mjs`.
- Commands run (read-only): `PYTHONPATH=src python3 -m unittest tests.contract.docs.test_public_profile_fixtures` (3 OK); `PYTHONPATH=src python3 -m unittest tests.formal.test_landing_model` (10 OK); inspect `spec/public/schemas/*.json` `$id`s; count decision register statuses (51 unique decisions: 43 decided, 4 recommended, 0 open).
- History check: `git log --oneline --reverse 2420fd8..HEAD` shows the packet (`ea8c24cb`) before the public profile publication commits (`3e463b58`, `b95a2786`, `230755e8`, `f5538b79`).
- Code-blocker check: `grep` finds `c0_delegation` still in `src/change_harness/verification/verify.py:1532,1777`; `root-approval.schema.json` is still v0.1 root-only; `src/change_harness/root/c0_approval.py:3` says the new verifier is not wired.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **review packet**, 2026-12-13. This prepares an independent review; it is not a review result, certification, or claim of external validation." (L3-4) | status | current label | No external review result or certification artifact exists; the page is labeled review packet. | verified | Label is honest. |
| C02 | Evidence index: design contract = "target synthesis"; C0 model = "target, current route not live"; landing model = "target/current gap labels". (L39-41) | status index | current | `docs/design/design-contract.md:3-4` ("design synthesis / target contract"); `docs/design/authority/c0-definition.md:3-5,66-69` (normative target, C0-S not routed, current C0 0 reviewers); `docs/design/admission/landing-authority.md:3-5` (reviewed target design, not current implementation). | verified | Index labels match the linked pages. |
| C03 | "Public profile \| `docs/design/verification/public-profile.md` \| draft target" (L42) | status index | current | `docs/design/verification/public-profile.md:3-6` now says "design source for published public draft v1" and the normative publication is `spec/public/profile.md`; `spec/public/README.md:3-7` says "published public draft v1", authorized by the root principal. | contradicted | Stale label: the public profile is published as v1 draft, not merely a draft target. |
| C04 | "R2 design corpus \| `docs/design/verification/fixtures/public-profile/` \| executable design fixtures" (L43) | path/status | current | Fixture directory exists; `tests/contract/docs/test_public_profile_fixtures.py` validates the five fixtures; 3 tests OK. | verified | — |
| C05 | "Fixture test \| `tests/contract/docs/test_public_profile_fixtures.py` \| passes locally" (L44) | test | current | Ran the test: 3 OK (expected PASS/INCOMPLETE for all five fixtures). | verified | — |
| C06 | "Formal bounded model \| `tests/formal/landing_model.py` \| bounded model; not TLA+" (L45) | path/status | current | `tests/formal/landing_model.py:1-13` calls itself a bounded executable model, not production code; `tests/formal/test_landing_model.py` runs 10 OK. | verified | — |
| C07 | "Conformance vectors \| `docs/design/verification/conformance-vectors.md` \| illustrative + one executable corpus" (L46) | status | current | `conformance-vectors.md:3-6` says target design fixtures and that the R2 public-profile corpus now has executable design fixtures; vectors remain illustrative. | verified | — |
| C08 | "Ledger signature vector \| `tests/fixtures/ledger-event-signature.json` \| cross-language Node/Python" (L47) | path/test | current | Python: `tests/unit/admission/test_ledger.py:337-352` verifies the vector; Node: `gate/github/tests/merge_pr.test.mjs:633-` "cross-language ledger signature fixture verifies". | verified | — |
| C09 | "Design decision register \| `docs/design/research/design-decision-register.md` \| 43 decided, 4 recommended, 0 open" (L48) | count | current | Unique decision rows: 51 total; 43 `decided`, 4 `recommended`, 3 `deferred`, 1 `blocked-on-root`, 0 `open`. | verified | Counts are correct; the register also has deferred/blocked decisions. |
| C10 | "C0 code blockers \| `docs/design/design-contract.md` §16 \| recorded, not fixed" (L49) | status | current | `design-contract.md:1062-1065` records the `c0_delegation` path and root-only `root-approval` schema as blockers; `verify.py:1532,1777` still has `c0_delegation`; schema is v0.1 root-only. HEAD `08a96e85` adds `root/c0_approval.py` but its docstring says it is not wired. | verified | Correctly not fixed; new primitive does not remove the blocker. |
| C11 | "Reviewers must assume all target capabilities are **not live** unless a current implementation test or root-owned artifact proves otherwise." (L51-52) | review stance | current | No live root (`root_state_audit.py` historical-root-no-active-signer); live ceiling R0-preview (`root/authority.yaml:16-20`; `design-contract.md:1083-1084`). | verified | Consistent with the current R0-preview state. |
| C12 | Conformance protocol: implement/consume EvidenceCollection/Policy/Summary; reject missing required type, wrong candidate, forged signer, one-seat quorum, expired evidence, tampered collection, replay; DSSE/JCS; bind VerificationBundle; publish test evidence. (L58-68) | protocol | target | Design protocol. The five executable R2 fixtures cover missing type, wrong candidate, forged signer, and one seat; expired/tampered/replay remain illustrative vectors, not executable fixtures. | not-applicable | Target protocol; do not describe the corpus as full conformance. |
| C13 | Benchmark protocol: forged check, self-graded test, wrong candidate, stale base, replay, permit tampering, duplicate/non-independent seat, root freeze, key rotation, prompt-injection-in-repo, partial landing; baselines and metrics. (L72-82) | benchmark | target | Design benchmark; no benchmark results or external reproduction exist. | not-applicable | Correctly target; must not be reported as a result. |
| C14 | Known external blockers: D8, D6, "`spec/public/profile.md` and versioned JSON Schema `$id` publication", C0Approval v2, lease/fencing, test isolation, root-pinned ledger key implementation, TLA+/Alloy, independent review, benchmark. (L86-91) | blockers | current | D8/D6 remain open in `design-decision-register.md:22,24,102`; C0Approval v2 is unwired (`root/c0_approval.py:3`), lease/fencing/test isolation/ledger key are not live (`design-contract.md:1077-1079`). But `spec/public/profile.md` is now published as v1 draft (`spec/public/README.md:3-7`; `spec/public/profile.md:3-10`), and six schemas have versioned `$id`s under `spec/public/schemas/` (`test_public_schemas.py:41-58` asserts the `$id` prefix). | contradicted | The publication part of the blocker is stale; the remaining design/external-validation blockers are still real. |
| C15 | "Until these close, the design may be described as **target/internal**, not 'externally validated', 'industry-leading', or 'conforms'." (L93-94) | status/claim | current | No external producer/consumer, independent consumer, benchmark, or TLA+/Alloy artifact exists; publication is a draft, not conformance. | verified | Correct caution; keep it while D8/benchmark remain open. |

## Findings

- `C03`/`C14` — stale publication status. The packet was authored before the public profile publication (`ea8c24cb` precedes `3e463b58` and `b95a2786`). Current main has `spec/public/profile.md` and six `spec/public/schemas/*.schema.json` files with versioned `$id`s, and `spec/public/README.md:3-7` states the C0 publication is authorized by the root principal. The evidence-index row "draft target" and the §5 blocker that lists "`spec/public/profile.md` and versioned JSON Schema `$id` publication" should be updated. The remaining blocker is D6 (neutral namespace/home) and external producer/consumer validation, not publication existence.
- `C03` — cross-page contradiction. `docs/design/verification/public-profile.md:60,73-76` still says "schema `$id` is not yet published" and "not a published C0 schema", while `spec/public/README.md:3-7` says the v1 draft is published and root-authorized. `docs/design/verification/schemas/README.md:3-5` also says the schemas are "not published C0 contracts" and still require root/C0 approval. The owner must reconcile which statement is canonical; the packet currently inherits the stale one.
- `C10` — correct blocker. HEAD `08a96e85` adds `src/change_harness/root/c0_approval.py`, but it is explicitly unwired; `verify.py` still has `_c0_delegation_errors` and the published `root-approval` schema remains v0.1 root-only. The packet is right to keep C0Approval v2 in the blocker list.
- `C09` — verified. The register's 43/4/0 count is correct; it also contains 3 deferred and 1 blocked-on-root decisions that the packet does not mention but does not misstate.
- `C12` — the executable R2 corpus does not cover expired evidence, tampered collection, or replay as fixtures; the protocol correctly asks an external producer/consumer to satisfy them, but no interop claim should be made from the current corpus alone.
- `C04`/`C05`/`C06`/`C07`/`C08` — all evidence-index paths, test claims, and the bounded-model label are accurate.

## Proposed disposition

- `drift_type`: `doc-drift` for the publication-status label and blocker (`C03`, `C14`); the rest of the packet is target/internal and correctly not-live.
- `design_disposition`: `update-doc` (evidence index row, §5 blocker wording), while keeping the target/review-packet status.
- `repair_target`: doc.
- `owner_decision`: yes for the root/publication owner: confirm whether the v1 public profile/schemas are root-authorized as `spec/public/README.md` states. If yes, update the packet, `docs/design/verification/public-profile.md`, and `docs/design/verification/schemas/README.md`; if no, correct `spec/public/README.md` and the publication claim first.
- Next action: doc owner changes the public-profile row to "published v1 draft (spec/public/profile.md); no conformance/interop claim", and changes the blocker to "D6 neutral namespace; external producer/consumer; versioned conformance vectors". Root owner confirms publication authorization. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

**Basis.** `HEAD` = live `origin/main` = `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`.
#998 (`01443f24`, commit `faa4350b`, merged 2026-12-15) changed
`spec/public/README.md`, `spec/public/profile.md`, `spec/public/schemas/*`
(including a new `dsse-envelope.schema.json`), fixtures, and tests; it did
**not** change this packet. Read-only checks at 5d98d0fd:

- `spec/public/README.md:3-19` — published public draft v1, owner-bootstrap
  (not root-signed C0 approval), six wire-object schemas + DSSE envelope
  schema, ACA planned; `spec/public/profile.md:3-13` repeats the label.
- Schema `$id`s under `https://changeharness.dev/spec/public/v1/` in all seven
  `spec/public/schemas/*.schema.json`; asserted by
  `tests/contract/schemas/test_public_schemas.py:40-58` (4 tests OK).
- Fixture/schema/bundle/negative tests: `test_public_profile_fixtures` 3 OK,
  `test_public_bundle_fixtures` 4 OK, `test_public_negative_fixtures` 1 OK;
  `test_landing_model` 10 OK (22 total). Decision register count re-parsed:
  51 unique decisions — 43 decided, 4 recommended, 3 deferred, 1
  blocked-on-root, 0 open.
- C0 progress since packet: #1001 (per-change branch opt-in), #1037 (binding +
  shared nonce-store tests), #1039 (`roles.py` C0 2 reviewers + root;
  `src/change_harness/policy/roles.py`), #1045 (`FileNonceStore` in
  `src/change_harness/root/c0_approval.py:51-70`). No shipped
  `policies/*.json` declares `c0_approval`; guard test asserts absence
  (`tests/contract/authority/test_c0_standing_grant_guard.py:15-24`).
  `_c0_delegation_errors` remains (`verify.py:1999+`); `root-approval.schema.json`
  remains v0.1 root-only.

| Claim | Status at 5d98d0fd | Evidence |
|---|---|---|
| C01 review-packet status (L3-4) | verified | No review result/certification artifact; status label honest. |
| C02 evidence-index labels (L39-41) | verified | `design-contract.md:3-4` synthesis/target; `c0-definition.md:3-5` normative target and route not live; `landing-authority.md:3-5` reviewed target design. |
| C03 public-profile row "draft target" (L42) | contradicted | Page now labels itself design source for **published public draft v1** (`docs/design/verification/public-profile.md:3-9`); normative `spec/public/profile.md:3-10` is published v1 draft. Row should say "published v1 draft (spec/public/profile.md); design rationale in docs/design/verification/public-profile.md". |
| C04 R2 executable corpus (L43) | verified | Five `docs/design/verification/fixtures/public-profile/r2-*.json`; validated by fixture test. |
| C05 fixture test passes (L44) | verified | 3 tests OK on 2026-12-17. |
| C06 formal bounded model (L45) | verified | `tests/formal/landing_model.py:1-18`; 10 tests OK. |
| C07 conformance vectors (L46) | verified | `conformance-vectors.md:3-6` updated by #998: executable R2 corpus, illustrative vectors remain. |
| C08 ledger signature vector (L47) | verified | Python `tests/unit/admission/test_ledger.py:337-352`; Node `gate/github/tests/merge_pr.test.mjs:874`. |
| C09 decision register 43/4/0 (L48) | verified | 51 unique rows: 43 decided, 4 recommended, 0 open (+3 deferred, 1 blocked-on-root). |
| C10 C0 blockers recorded, not fixed (L49) | verified blocker; partial progress | `design-contract.md:1062-1067` still records `c0_delegation` and root-only `root-approval` schema; `verify.py:1999+` and `spec/admission/schemas/root-approval.schema.json` confirm. Target branch/routing/binding/nonce primitives merged (#1001/#1037/#1039/#1045) but no policy enables them and no live root. |
| C11 target not live (L51-52) | verified | `root/authority.yaml:19-21` `current_mode: R0-only-preview`, ceiling R0; live ruleset `main protection` requires only test/test-311/ledger-integrity and has an always `User` bypass (gh api 2026-12-17). |
| C12 conformance protocol (L58-68) | verified target / partial corpus | Five executable fixtures cover missing type, wrong candidate, forged signer, one seat; expired/tampered/replay remain illustrative, not executable. |
| C13 benchmark protocol (L72-82) | verified target | No benchmark harness/results or external reproduction in tree. |
| C14 known blockers (L86-91) | contradicted (stale publication bullet; C0 bullet partial) | `spec/public/profile.md` + seven versioned `$id` schemas are published (`spec/public/README.md:3-19`), so the publication-existence bullet is false. C0Approval v2 is partially implemented (#1001/#1037/#1039/#1045) but not policy-enabled/live; lease/fencing, test isolation, root-pinned ledger still open. D6/D8 remain recommended (`design-decision-register.md:22,24`); no TLA+/Alloy, independent review, or benchmark artifact. |
| C15 target/internal, not externally validated (L93-94) | verified | No external producer/consumer or independent review result; D8/D6 recommended. |

### Findings

- **Stale publication status (C03, C14).** The packet predates #998. It should
  point readers to `spec/public/profile.md` as the normative published v1
  draft, add `spec/public/README.md`/schemas to the evidence index, and remove
  "`spec/public/profile.md` and versioned JSON Schema `$id` publication" from
  §5 blockers. Remaining blocker there is D6 neutral namespace, not
  publication existence.
- **C0 blocker wording needs status precision.** C0Approval v2 now has a
  merged opt-in branch, binding checks, two-reviewer/root role routing, and a
  durable `FileNonceStore` (#1001/#1037/#1039/#1045), but no shipped policy
  enables `c0_approval`, no active root exists, and the legacy
  `c0_delegation`/root-only schema remain. The bullet "C0Approval v2, ..."
  should say "activation/remaining Phase 0 gates" rather than imply no code
  exists.
- **Cross-page:** `docs/design/verification/public-profile.md` still carries
  stale pre-#998 text (schema `$id` unpublished, missing `issued_at`,
  receipt/bundle field drift); `docs/design/verification/schemas/README.md`
  now has aligned publication status but its local draft validation claim is
  false. The packet's evidence index should not cite those as current
  normative artifacts without the spec pointers.
- `C09` count is correct but the register's V3 recommendations table repeats
  D6/D8/D16; unique-ID count is 51, not 54.

### Proposed disposition (2026-12-17)

- `drift_type`: `sync-drift`/`doc-drift` for C03/C14 and the missing
  `spec/public` evidence row; rest of packet is target/review-packet and
  correctly not live.
- `design_disposition`: `update-doc`.
- `repair_target`: doc.
- `owner_decision`: yes for D6 (neutral namespace/home), D8 (first external
  producer/consumer), and root owner confirmation of the owner-bootstrap
  publication wording/ceremony; no new code owner decision for the packet.
- Close verdict: **close as `update-doc`** after fixing L42, §5 L88-90, and
  adding `spec/public` artifacts; no source change required for this page.
- Next action: update evidence index row/L88 blocker; keep C0Approval v2
  wording as "activation + remaining Phase 0 gates"; link
  `spec/public/profile.md` and schemas. No source or ledger edits from this
  report.
