# Page audit: docs/design/design-contract.md

Base: `74b3f62`
Lifecycle: target (design synthesis / contract; contains current-status claims)
Audit state: design-judged
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; current-status claims checked against code, policies,
tests, and the live ruleset at `74b3f62`/2026-12-13.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **design synthesis / target contract** ... It is not a live enforcement claim: code, tests, root-owned artifacts, and the live ruleset win over prose." (L3-6) | status | target | Page label is explicit; the audit ledger triages the same page as `report`, which is the wrong lifecycle label. | verified | Page content is correctly labeled; ledger triage label is stale. |
| C02 | Authority: this page is authoritative for product/cross-layer decisions, terminology, invariants, risk classes and module boundaries; domain pages remain authoritative for mechanics; the decision register owns decision state; ADRs are history; do not leave two normative statements. (L8-17) | authority | target | `docs/design/research/design-decision-register.md` and the linked domain pages exist. | verified | A design-authority claim, not a live-control claim. |
| C03 | R1/R2/R3 and C0 are fully defined; R0-preview is the current v0.1 path and not a target risk class; implementation/workflows/keys/UI are out of scope. (L30-50) | scope/status | current + target | `docs/program-status.md:1-12` says the effective deployment is R0-only-preview; `docs/design/admission/role-contract.md:25-32` defines the risk rows; linked target pages exist. | verified | Current/target split is explicit. |
| C04 | "The current `ch demo` is a scaffold that does not yet run the full verdict/permit/ledger path"; the canonical first-value demo is target. (L90-104) | behavior/status | current/target | `src/change_harness/demo.py:1-6,43-100` writes a policy overlay and reviewer plan only; it creates no root/reviewer key, App ID, registry signature, release artifact, permit, or ledger. | verified | Demo is smaller than the target first-value flow. |
| C05 | "The current live ceiling is R0-preview, single-tenant"; OSS complete single-deployment proof and Enterprise custody are targets until §16 closes. (L123-137) | status/authority | current/target | `root/authority.yaml:19-23` (`current_mode: R0-only-preview`); `docs/program-status.md:3-12`; live `main protection` ruleset 27826412 still has no verdict/quorum check. | verified | The table is explicitly not a current-capability claim. |
| C06 | Enterprise managed custody may hold service data keys, audit/retention storage, and short-lived installation tokens, but not root/policy/spec/gate/verifier/merger/ledger/checkpoint/seat/reviewer private keys; a Managed App is a separate vendor trust domain. (L142-155) | authority/custody | target | `docs/design/control-plane/final-control-plane-service.md:107,143-147,153-175,560` states the same boundary. | verified | Design boundary, not a live implementation. |
| C07 | Landing object summary; `landing_object_id` excludes envelope/attempt fields; C0 objects carry the root threshold proof, two C0-scoped seat proofs, and candidate/policy/epoch/C0-path/evidence digests. (L188-210) | schema | target | `docs/design/admission/landing-authority.md` exists and is the named canonical schema; no public schema is implemented. | not-applicable | Target schema reference; correctly not live. |
| C08 | Glossary: evidence/permit/receipt/ledger/root/seat/coverage/trust; "Verdict: `ALLOW | DENY | INCOMPLETE` for adjudication. `PASS` is an evidence-summary result, not a gate verdict." (L212-275) | terminology | target | The current gate still emits/consumes `PASS`/`BLOCKED`: `src/change_harness/verification/publisher.py:1067-1071`, `src/change_harness/cli/audit.py:383,782`; `docs/user-guide.md:269-273` documents PASS/BLOCKED/INCOMPLETE. | verified | Current gate uses the old vocabulary; the page is a target contract. Add a one-line "current gate still uses PASS/BLOCKED" note if readers treat this glossary as current. |
| C09 | C0 is "per-change human/offline root + 2 C0-scoped seats; no standing grant"; "A C0-scoped standing grant or C0 grant route is rejected"; current C0 path has 0 reviewers and is target-only. (L319-373) | authority/quorum | target | `docs/design/admission/role-contract.md:25-37` agrees on 2 seats, no C0 grant, and current 0 reviewers. But `src/change_harness/review/r3_seats.py:45-50` requires C0 3-of-3 with root, and `src/change_harness/root/grants.py:231-241` verifies a `C0-SCOPED` standing-grant path; `src/change_harness/review/review_policy.py:118-123` enforces the 3-of-3 floor. | contradicted | Target design (2 seats/no grant) conflicts with target implementation primitives (3-of-3 plus C0-SCOPED grants). The prior audit already recorded the same conflict for `design/authority/c0-definition.md` C05. |
| C10 | Evidence contract: item subject/producer/method/coverage/trust/result/expiry/digest/signature; required types must be `verified`; collection digest excludes collection_digest/trust/summary; missing/expired/conflicting evidence is `INCOMPLETE`. (L375-423) | evidence/schema | target | Design matches the target evidence pages; current code lacks the collection/policy enforcement. See `docs/design/verification/evidence-collection.md`; `src/change_harness/verification/verify.py` still verifies a different bundle shape. | not-applicable | Target contract; implementation is a separate gap. |
| C11 | Architecture invariants: exact object, single use, candidate binding, evidence binding, no self-graded evidence, coverage honesty, fail closed, append-only order, standard proof. (L504-547) | invariants | target | `src/change_harness/verification/permit.py:149-155,314-337` shows v0.2 candidate-tree permits are opt-in; `docs/operations/gate/permit-and-ledger.md:70-72` says the live path still issues v0.1 and result tree is the PR head. | verified | Target vs opt-in current state is stated. |
| C12 | Module status: LandingPort GitHub first/GitLab target/Gerrit gap; permit TTL 600s cap; v0.2 opt-in and v0.1 default; ledger local records/checkpoints implemented, root-pinned key/default signing/persistent fencing target; single Ed25519 root; v0.1 receipt has no signature/coverage and depends on the permit bundle. (L617-800) | implementation/status | current | `src/change_harness/verification/permit.py:314-315` (600s default/cap); `docs/operations/gate/permit-and-ledger.md:1-4,66-72`; `src/change_harness/verification/receipt.py:283-294,377-379` (no embedded signature; detached bundle is authority); `src/change_harness/root/root_custody.py:179-194` (Ed25519); `src/change_harness/verification/verify.py` current path. | verified | Status paragraph is accurate, including the opt-in/target split. |
| C13 | Deployment modes Demo/Observe/Shadow/Enforce and editions OSS/Enterprise; GitHub first, GitLab second adapter, Gerrit gap; Basic/Standard/Regulated root profiles; Basic must not claim separation if roles share one key, R2+ needs Standard. (L856-882) | deployment/authority | target | Design-only; `docs/design/hosts/host-adapters.md` and the target control-plane pages exist. | not-applicable | Correctly target/current separated. |
| C14 | Draft public profile (ACA + EvidenceCollection, in-toto/DSSE/Sigstore); "The ledger event signature has a cross-language conformance vector; that is evidence of canonicalization, not external interoperability"; v0.1 receipt is not the target public audit object. (L927-988) | assurance/standard | target | `docs/design/verification/public-profile.md:3-7,228-236` calls the profile draft and the R2 vector illustrative; `gate/github/tests/merge_pr.test.mjs:633` has the cross-language ledger-signature fixture; `src/change_harness/verification/receipt.py` has no coverage/signature bundle. | verified | The "cross-language" claim is verified; external producer/consumer remains absent. |
| C15 | Not-live list: R1-R3 routing, v0.2 default candidate-tree enforcement, root-pinned ledger key/default merger signing/persistent fencing/post-merge reconcile, root rotation/revocation/freeze, live root-signed seat registry, R2+ author exclusion, R3 verified independence/candidate binding, C0 2-seat path, EvidenceCollection enforcement, receipt v1 coverage/signature, public receipt schema, local demo first-value workflow, public profile schemas/vectors, Enterprise custody/HA. (L1024-1045) | status/not-live | current | Cross-checked against `docs/program-status.md:14-31`, `docs/operations/gate/permit-and-ledger.md:66-72`, and the current code paths above; the list matches the observed gaps. | verified | This is the strongest part of the page: it does not promote targets. |

## Findings

- `C09` is the material contradiction. The Design Contract and
  `design/admission/role-contract.md` canonically say C0 needs **two**
  C0-scoped seats and **no** C0 standing grant. Current implementation
  primitives enforce **3-of-3 plus root** (`review_policy.py:118-123`,
  `r3_seats.py:45-50`) and verify a `C0-SCOPED` standing-grant path
  (`root/grants.py:231-241`). The C0 page from the earlier audit already
  recorded the grant-path conflict; the 3-of-3 vs 2-seat mismatch is additional
  and directly contradicts this page's `C0Approval` and risk table.
- `C08` is a vocabulary transition, not a false target claim: the current gate
  uses `PASS`/`BLOCKED`, while the target contract uses `ALLOW`/`DENY`. Because
  the page is a target contract, this is not a current contradiction, but the
  glossary does not warn a reader that the live gate still uses the old words.
- `C12`/`C15`: the page's current-status statements (R0-preview, v0.2 opt-in,
  v0.1 receipt, 600s cap, single Ed25519 root, not-live list) are accurate.
- No broken links; all named design pages, ADRs, schemas, and decision-register
  references resolve.
- Target claims correctly not implemented: the public profile schemas/vectors,
  receipt v1, evidence collection/policy, root lifecycle, C0 2-seat path,
  Enterprise custody, and the first-value demo flow. The page says so.
- Bookkeeping: `ledger.jsonl` triages this page as `report`; its content and
  authority are a target design contract. That is a triage-label issue, not a
  page-content defect.

## Dependencies

- All linked design/ADR/spec pages exist.
- `spec/public/profile.md` does not exist yet, but the page presents it as a
  required artifact before a public-profile claim, not as an existing file.
- The decision register and design-assurance plan exist and are linked.

## Proposed disposition

- `drift_type`: sync-drift
- `design_disposition`: evaluate-design
- `repair_target`: both
- `owner_decision`: yes
- Next action: owner reconciles the C0 target (2 seats/no standing grant) with
  `review/r3_seats.py` (3-of-3) and `root/grants.py` (`C0-SCOPED` grants), then
  decides whether to remove the grant code or amend the canonical target. In
  parallel, add a target/current note to C08 for the PASS/BLOCKED vs
  ALLOW/DENY vocabulary and correct the ledger lifecycle label to a design
  contract. Do not describe C0 or the public profile as live before those
  decisions.
