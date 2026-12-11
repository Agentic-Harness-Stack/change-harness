# Page audit: docs/adr/0005-human-minimal-operating-policy.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (accepted target operating policy; current containment is R0-only per ADR 0040/0037)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit. The header says "target operating policy; current containment is
R0-only" (L5), and the risk table, one-time actions, and consequences keep target
versus current separate. The defect is not missing labeling; it is that the page was
never reconciled with ADR 0042's owner revision to R3-first.

Code evidence is read at base `2420fd8`. The working tree is `c632d80`; post-base
#773/#776 are noted only where they move a dependency, never as base implementation.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted by owner delegation on 2026-11-23 as the default operating policy. ADR 0040: target operating policy; current containment is R0-only." (L5) | status/authority | current + target | `docs/adr/0005-human-minimal-operating-policy.md:5`; `docs/adr/status.json` 0005 (Accepted, partial, amended_by `["0009"]`); `docs/adr/0040-v0-1-authority-decisions.md:3-5`; `docs/program-status.md:5-10`; `root/authority.yaml:20-23`. | verified | The split is explicit, but status.json records only 0009 as the amendment. ADR 0042 (R3-first) is not reflected here or in the index. |
| C02 | "Use a protected GitHub Environment named `admission` with deployment restricted to `main` ... Move App/evidence/permit/merger secrets into the environment; delete repository-scoped copies ... No required environment reviewers." (L19-23) | live control/secrets | current | Live `gh api` 2026-12-10: environment `admission` exists; deployment branch policies = only `main`; environment secrets = the 10 App/evidence/permit secrets; repository secrets = `[]`; protection rules = branch policy only (no required reviewers). Workflows use `environment: admission` at `verdict.yml:329,905` and `change-harness-enforce.yml:475,1368`. | verified | The live environment, branch restriction, secret location, and absence of reviewer gates match the decision. |
| C03 | "Root custody is managed by auto-detecting the OS keychain ... TPM is optional ... production roots use offline/HSM or an external signer ... Start 1-of-1; 2-of-3 threshold is an upgrade." (L27-30) | authority/custody | target | `src/change_harness/root/root_custody.py:1-10,500-560` (KeychainStore, encrypted file, memory); `root/trustees.yaml:2-10` (mode solo, threshold 1, offline-encrypted-file); no active root private key and #672 control absent (live 2026-12-10). | verified | Engine and declaration exist; no root ceremony has exercised them. 2-of-3 remains an upgrade, not a current control. |
| C04 | Risk table: R1 one reviewer + hidden tests; R2 two independent reviewers + runtime evidence; R3 two + root-signed standing grant; C0-scoped grant + quorum; C0-critical root only. (L36-45) | quorum/classification | target | `src/change_harness/review/review_policy.py:105-133` (R2 >=2, R3 >=2-of-3, C0 unanimous/root); `src/change_harness/verification/admission.py:25-26,429-449` (`R3` and `C0` require a verified grant); `docs/design/admission/role-contract.md:30-32`. | verified | The engine enforces the reviewer counts and the R3/C0 grant requirement; the live path passes `grant_verifier=None`, so R3/C0 cannot pass today. |
| C05 | "Grants carry paths, risk, seats, TTL, revocation epoch, and policy/evidence bindings." (L31) | schema/fields | target | `root/standing-grants.example.json:1-11`; `src/change_harness/root/grants.py:163-168,187-241`; `spec/admission/schemas/standing-grant.schema.json:1-60`; `docs/design/admission/c0-standing-grants.md:16-35`. | contradicted | Paths, risk, seats, and TTL exist. No `revocation_epoch`, policy binding, or evidence binding exists in the grant schema or example. The design page's own schema omits them too. |
| C06 | "First target is R1 tests-only. R2/R3 remain closed until their prerequisites are proven in a live canary." (L45) | rollout | target | `docs/adr/0042-final-state-authority-and-rollout.md:60-66,76-77,96` (R3-first is accepted; R0/R1/R2 are later canaries); `docs/adr/0024-verdict-phase-supply-is-explicit.md:186-196` (records the earlier R2-opening conflict); `policies/change-harness.policy.json:4-5` (declared target `R3-unrestricted`/`R3`); `root/authority.yaml:20-21` (effective R0-only preview). | contradicted | Direct target-target conflict. ADR 0042 is the later owner direction and has not been applied as an amendment to ADR 0005; ADR 0024 already records the mismatch. |
| C07 | "Hidden tests: main-controlled hidden test directory/runner, not PR-writable; hidden-test changes are C0." (L60-63) | classification/verification | target | `gate/admission-tests` is executed from a `ref: main` checkout (`verdict.yml:89,250-255`); existing hidden files are pinned in `scripts/check_trust_policy.py:128-129`, so editing them moves `root/gates.lock` and is C0 by composition. A newly added file under `gate/admission-tests/` classifies **R2** under `policies/change-harness.policy.json:12` (`gate/**`), not C0. Expected IDs are derived by `scripts/run_admission_tests.py:1-20`, not stored separately. | contradicted | Main-controlled execution is implemented. "Hidden-test changes are C0" is only true for the two already-pinned files; additions are R2, and there is no separate expected-ID artifact to classify. |
| C08 | "One content-signing key/identity per reviewer seat; no shared agent secret ... DSSE + cosign key-based attestations for v0.1; keyless Fulcio/Rekor is deferred ... Reviewer connector code is loaded only from a root-signed allowlist." (L49-56) | identity/signing | target | `src/change_harness/verification/attestation.py:96-120` (seat, principal, vendor, model, framework, context, key_id/identity, tree/policy/evidence/grant fields); `src/change_harness/verification/keyless.py:1-15` (mode C keyless/GitHub OIDC exists); `src/change_harness/review/reviewer_onboarding.py:586,827` (candidate registry then root signing); no root-signed connector allowlist or connector loader was found. | verified | The attestation shape, per-seat key fields, and root-signing workflow exist. The connector allowlist is target and absent. Keyless exists for hosted trusted paths, not as the offline/private default. |
| C09 | "Public tests plus main-only hidden tests ... Verification report is a required verdict input before R1 is enabled." (L60-63) | verification pipeline | target | `verdict.yml:250-303` (trusted tests, hidden tests, verification report) and `:751` (`--hidden-tests`); `scripts/verification_report.py`; `profiles/change-harness.json` (R1=tests, R2/R3 include static/docs/tests). | verified | The verdict workflow builds the report from main-controlled trusted and hidden results and feeds it to verification. |
| C10 | "Provider-neutral candidate-tree queue first ... Permit binds candidate tree, queue entry/epoch/batch ... Landed tree must equal the tested candidate tree." (L67-70) | merge/authority | target | `src/change_harness/merge_queue.py`, `src/change_harness/review/merge_queue.py`; `.github/workflows/change-harness-merge-group.yml:1-20`; base `2420fd8` permit has `head_tree_sha`/`result_tree_sha`/`evidence_bundle_digest` but no candidate tree (`git show 2420fd8:src/change_harness/verification/permit.py:143-174`). Post-base 9ed5142 (#773) adds `candidate_tree_sha`. | verified | Merge-group machinery exists; candidate-tree binding was not in the audit base and is only beginning to land after it. Queue entry/batch fields remain target. |
| C11 | "Daily failure freezes new auto-merge; weekly failure blocks release promotion. A budget breaker freezes automation before cost overrun." (L74-77) | cost/operations | target | ADR text only. `root/authority.yaml:36-37` marks `require_auto_freeze` and `require_budget_breaker` as `NOT ENFORCED (v0.2 target)`; no budget/freeze implementation was found in `src/`, `scripts/`, or workflows. | not-found | Valid target, not implemented and not scheduled beyond the v0.2 declaration. |
| C12 | "One-time human actions ... After these, no human per-PR review or merge is part of the target path." (L89-96) | rollout/authority | target | Environment/secrets half is live (C02); hidden-test ownership, root signing, required checks, and merge-queue enablement are not all complete. Live ruleset 27826412 requires only `test`, `test-311`, `ledger-integrity` with an `always` bypass; #672 is CLOSED/COMPLETED without the verdict/root check. | not-applicable | Owner-action plan, not a current behavior. The "no human per-PR" outcome is blocked by #672 and the absent root. |
| C13 | "The R0 preview remains active until the one-time actions and R1 canary complete. Opening R1/R2 without these controls would violate the trust model." (L100) | rollout/status | current | `root/authority.yaml:20-23` (current R0-only preview, R1-R3 blocked); `docs/program-status.md:5-10`; but ADR 0042 rejects an R1-first canary and sets R3-first (`docs/adr/0042...:60-66,96`). | contradicted | The current R0-only state is correct. The R1-canary sequencing is contradicted by the later owner revision; this is the same conflict as C06. |

## Findings

- The material defect is C06/C13: ADR 0042 (Accepted, 2026-12-09) chose R3-first for
  PPTForge and made R0/R1/R2 later risk classes, while ADR 0005 still says R1 is the
  first target and R2/R3 stay closed. ADR 0024 already documents that the code moved
  past ADR 0005's canary wording. ADR 0005's status line and `status.json` do not record
  0042 as an amendment, so the corpus has two incompatible rollout policies.
- C05 is a concrete schema/design gap. ADR 0005 requires grants to carry a revocation
  epoch plus policy/evidence bindings; the grant schema, example, and the
  `c0-standing-grants` design page carry none of the three. Root-lifecycle design
  additionally expects grants to carry an epoch and to be invalidated by rotation.
- C07: "hidden tests are C0" is only partly true. The two tracked hidden test files are
  pin-coupled C0; new files under `gate/admission-tests/` classify R2. This matters
  because the page treats hidden-test ownership as a C0 root decision.
- C11: the daily/weekly freeze and budget breaker are unimplemented declarations. They
  are correctly target, but the page gives no owner, milestone, or design page for
  them, so they are dead-letter commitments rather than a ready dependency.
- Verified positives: the `admission` environment, its `main`-only branch policy, the
  ten environment-scoped secrets, and the empty repository secret list all match C02.
  The reviewer/quorum engine matches C04; the verification report pipeline matches C09.
- Target claims correctly not implemented (not stale): C03's 2-of-3 upgrade, C05's
  missing grant bindings, C10's queue binding, C11's budget breaker, C12's remaining
  owner actions. C07's hidden-test tier is not merely unimplemented; the current
  classifier gives a different answer than the target statement.

## Dependencies and blockers

- ADR 0042 owner revision must be treated as controlling for rollout, or reverted; ADR
  0005 needs an amendment and `status.json` needs `amended_by: ["0009", "0042"]`.
- Live ruleset 27826412 lacks the verdict/root-approval check and has an `always`
  bypass; #672 is closed without applying it. This blocks R1/R3/C0 enforcement and the
  "no human per-PR" outcome.
- No active root key or root ceremony; root signing, seat registry, grants, and
  C0-critical approvals remain unexercised (ADR 0037/0040).
- Grant schema lacks the epoch/policy/evidence fields required by this page and by the
  root-lifecycle design; the root-lifecycle page's rotation/invalidation rules cannot
  be met by the current grant object.
- Hidden-test tier and expected-ID ownership need an explicit decision before C0
  classification can be claimed.
- Budget breaker and daily/weekly freeze need an owner and an implementation location.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The policy problem (human-minimal admission without giving agents root) is real and the risk/quorum partition is coherent. |
| Authority/security fit | adequate | Hermetic gate, reviewer separation, environment secrets, and root-only C0-critical fit the threat model. Grant-field gaps and the unresolved rollout conflict weaken it. |
| Advancedness | strong | The risk tiers, standing grants, exact-tree permit, and fail-closed rules are well beyond a simple CI gate. |
| Dependency readiness | weak | #672, no root, missing grant fields, hidden-test tier, and no freeze/budget implementation remain. |
| Operability | weak | The live deployment is R0-only; daily/weekly failure handling and cost control do not exist. |
| Alternatives | adequate | ADR 0042 supplies an alternative rollout; ADR 0024 records the previous R2-opening choice. The corpus has not chosen one amendment path. |
| Cost/benefit | high but broad | The policy is central to the product, but the remaining work spans owner ceremony, schema changes, and new operational controls. |

## Proposed disposition

- `recommendation`: **redesign** (amend the policy page and index; do not implement
  the R1-first rollout as written).
- `drift_type`: `design-conflict` (ADR 0005 R1-first vs ADR 0042 R3-first) plus
  `valid-unimplemented` for the grant fields, hidden-test tier, budget breaker, and
  freeze controls.
- `repair_target`: both. Doc/status repairs for C01/C05/C06/C07/C11/C13; schema and
  implementation work for the grant fields, hidden-test classification, and cost
  controls.
- `owner_decision`: yes. Only the owner can choose ADR 0042's R3-first direction over
  ADR 0005's R1-first staging, ratify a grant schema change, and fund/assign the
  operational controls.
- Prerequisites: (a) owner records 0042 as the controlling rollout (or reverts it);
  (b) add `revocation_epoch`/policy/evidence bindings to the grant schema or delete the
  claim; (c) decide whether new hidden tests are C0 and how expected IDs are owned;
  (d) assign the budget breaker and freeze controls; (e) do not enable R1/R3 until
  #672 and the root ceremony are live.
- Next action: Architecture Review Group packet below. No source, design, root, ledger,
  or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-01.
- **Pages/claims**: `adr/0005` C05-C07, C11-C13; related `adr/0024` and `adr/0042`.
- **Decision requested**: Which rollout policy is authoritative, and what is the
  minimum grant/operational schema before R1/R3 can be claimed?
- **Options**:
  - A. Amend ADR 0005 to ADR 0042's R3-first rollout, add 0042 to its status, and add
    the missing grant fields as target work.
  - B. Keep ADR 0005's R1-first canary and pause/revert ADR 0042's R3-first direction.
  - C. Split ADR 0005 into a stable policy core plus a separate rollout decision, and
    defer the grant-field/budget questions.
- **Evidence**: C06/C13 conflict; live ruleset/#672; grant schema absence; hidden-test
  classification; `root/authority.yaml` R0-only.
- **Recommendation (proposed)**: A, with the budget breaker and freeze controls marked
  deferred rather than claimed, and a separate hidden-test C0 decision.
- **Decision owner**: owner with architecture/security review; 2/3 quorum; owner
  sign-off for the authority change.

---

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(prior audit base `2420fd8`). Read the current page, `docs/adr/status.json`,
`docs/adr/README.md`, ADR 0041/0042, policy/schema code, and live `gh api` state.
No source, design, root, workflow, or other page was modified; only this addendum
was appended.

### Claim status

| ID | Prior status | Current status | Evidence | Remaining gap |
|---|---|---|---|---|
| C01 | verified | partially fixed | `docs/adr/0005-human-minimal-operating-policy.md:5-15` now says target policy, ADR 0040 current v0.1 authority, ADR 0041-0044 final-state target, ADR 0009 Proposed, no active root; `docs/adr/status.json:71-80` is Accepted/partial/target with `amended_by ["0040"]`; `docs/adr/README.md:35` agrees. | `docs/adr/0005-human-minimal-operating-policy.md:41` says "amended by ADR 0040/0042", but `status.json` and the README list only 0040, and `docs/adr/0042-final-state-authority-and-rollout.md:6-7` does not list 0005 under `Amends`. The 0042 amendment is one-way. |
| C02 | verified | verified unchanged | Live 2026-12-10T15:11Z: `admission` environment exists; protection rules are branch policy only (no reviewers); deployment branch policies return only `main`; 10 `CHANGE_HARNESS_*` environment secrets; repository secrets `total_count: 0`; workflows still use `environment: admission` at `verdict.yml:329,905` and `change-harness-enforce.yml:475,1368`. | None. |
| C03 | verified | verified unchanged (target) | Page `:41` still records the legacy keychain proposal amended by 0040/0042; `root/trustees.yaml:2-10` is solo/1-of-1/offline-encrypted-file; ADR 0037 records no active root. | 2-of-3 remains an upgrade; no root ceremony. |
| C04 | verified | verified unchanged | `src/change_harness/review/review_policy.py:104-133` still enforces R2 >= 2, R3 >= 2-of-3, C0 >= 3-of-3 with root; `src/change_harness/verification/admission.py` still requires a verified grant for R3/C0. | The live path still passes `grant_verifier=None`, so R3/C0 cannot pass today. |
| C05 | contradicted | still open | `spec/admission/schemas/standing-grant.schema.json:6-60` and `root/standing-grants.example.json:1-12` still omit `revocation_epoch`, policy binding, and evidence binding; `src/change_harness/root/grants.py` defines no such fields. | The page (`:45`) still requires fields the schema does not define. |
| C06 | contradicted | still open | Page still says "First target is R1 tests-only. R2/R3 remain closed..." (`:59`) and waits for the "R1 canary" (`:114`). ADR 0041:51-57 and ADR 0042:65-77 now say the product supports R3 and a consumer may deploy at an R2 ceiling with no R3 path; R0-R3 are risk classes, not rollout gates. | No amendment to 0005. The R1-first target is stale against the 2026-12-10 product-R3/consumer-R2 clarification as well as the earlier R3-first revision. |
| C07 | contradicted | still open | Page still says hidden tests and expected-ID changes are C0 (`:75`). `policies/change-harness.policy.json:25` still classifies `gate/**` as R2; only the two pinned hidden files are C0 by composition (`scripts/check_trust_policy.py:128-129`). | New files under `gate/admission-tests/` still classify R2; no separate expected-ID artifact exists. |
| C08 | verified | verified unchanged | Attestation schema/per-seat key fields and root-signing workflow unchanged; no connector allowlist loader was found. | Connector allowlist remains target. |
| C09 | verified | verified unchanged | `verdict.yml` trusted/hidden/verification pipeline, `scripts/verification_report.py`, and profiles are unchanged. | None. |
| C10 | verified | verified unchanged; one item improved | `src/change_harness/verification/permit.py:148` now carries `candidate_tree_sha` (post-base #773). | Queue entry/epoch/batch binding remains target. |
| C11 | not-found | still open | `root/authority.yaml:36-37` still marks `require_auto_freeze` and `require_budget_breaker` as `NOT ENFORCED (v0.2 target)`; no implementation was found in `src/`, `scripts/`, or workflows. | No owner, milestone, or design location. |
| C12 | not-applicable | unchanged | Owner-action list unchanged; environment half is live, but root signing, #672, and merge-queue enablement are incomplete. | "No human per-PR" remains blocked by #672 and the absent root. |
| C13 | contradicted | still open | Page still keeps the R0 preview until the R1 canary (`:114`); ADR 0041:51-57 and ADR 0042:65-77 now define product R3/consumer R2. | Same conflict as C06. |

### Fixed claims

- C01 status/authority text is corrected: target policy, ADR 0040 current v0.1,
  ADR 0041-0044 final-state target, ADR 0009 Proposed, no active root. The index
  row and `status.json` note agree.
- C02, C03, C04, C08, C09, C10, and C12 remain verified or correctly
  target/not-applicable.
- No previously verified claim became newly false; the C06/C13 conflict was
  already recorded and now also omits the 2026-12-10 consumer-R2 clarification.

### Remaining contradictions

- C05/C07/C11 remain open as designed gaps.
- C06/C13 remain direct target-target conflicts: ADR 0005 still stages R1 first
  while ADR 0041/0042 define a product R3 capability and a consumer R2 ceiling.
- C01 amendment metadata is still inconsistent: 0005 says 0042 amends it; 0042
  does not claim 0005; `status.json`/README list only 0040. The reciprocity test
  (`tests/contract/docs/test_adr_index.py:77-85`) cannot catch this because 0042
  does not declare the relation.

### New claims needing audit

- `docs/adr/0005-human-minimal-operating-policy.md:41` "amended by ADR
  0040/0042": either add `0042` to `0005.amended_by` and `0005` to
  `0042.amends` (plus the README row), or remove 0042 from the sentence.
- The 2026-12-10 product-R3/consumer-R2 clarification is absent from 0005. If
  0005 remains the target operating policy, it needs an amendment sentence or an
  explicit historical-only qualifier for its R1-first rollout.
