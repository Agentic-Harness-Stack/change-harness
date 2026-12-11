# Page audit: docs/design/research/prior-art.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research/reference snapshot with target adoption decisions
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: research-snapshot labeling, current-versus-target claims in the
adoption matrix and status sections, and whether linked review/ADR/reference pages
exist and are labeled consistently.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Research/reference snapshot. Projects and conclusions are not current authority; see the ADR index." (L3) | status/lifecycle | research | Banner is explicit; the page is under `docs/design/research/`. | verified | Correct research label. |
| C02 | Adopt/adapt/build matrix decisions (merge queue, provenance, policy, identity, root trust, supply chain, test evidence, orchestration, hooks) (L9-43) | decision/reference | target/adoption decision | These are adoption recommendations, not live enforcement; the page later distinguishes current status. Several are reflected in ADR 0045-0048 target designs (`docs/adr/README.md:73-76`). | partial (target decisions; not all implemented) | The matrix is a research decision table, not a current-capability claim. |
| C03 | "In-toto Statement v1 wrapper and a provider-neutral merge-queue primitive are implemented. ... The permit still binds the head tree (`verification/permit.py`), so exact-tree landing authority is not live." (L97) | status | current | `src/change_harness/evidence/intoto.py` and `src/change_harness/review/merge_queue.py` exist; `src/change_harness/verification/permit.py:150-194` binds `head_sha`/`head_tree_sha` and optionally `candidate_tree_sha`; the merge-group workflow exists but the `exact-tree` required check is not configured (`docs/operations/gate/merge-group.md:1-20`). | verified | Accurate current/target split; candidate-tree support exists, required enforcement does not. |
| C04 | "OPA is **still not** the authority, SLSA provenance is **not** mapped, online Sigstore transparency is **off**, and TUF/SPIFFE are **design only**." (L106-114) | status | current (historical implementation snapshot) | The page labels this a 2026-12-10 review snapshot; `docs/design/research/oss-integration-backlog.md:178-186` records OPA shadow/bundle parity, online Sigstore still disabled, and TUF/SPIFFE target-only. | verified as historical snapshot | The paragraph explicitly says "historical implementation snapshot"; not a live claim. |
| C05 | "ADR 0040 defines C0 as `root/**`, `spec/**`, and `.github/workflows/**`; `scripts/**` and `policies/**` are R2." (L112-114) | authority/classification | current | ADR 0040 Q1 states the same three C0 globs (`docs/adr/0040-v0-1-authority-decisions.md:40-48`); `policies/change-harness.policy.json:9-36` shows root/spec and scripts/policies separately. | verified | Corrects the earlier overnight-readiness classification finding. |
| C06 | "Decision: **OPA is the only policy authority; Conftest is the policy test/lint harness.**" (L61) | authority/target | target adoption decision | OPA is still shadow, not authority, per the page's own current-status section; the statement is a target recommendation, not a current enforcement claim. | partial (target vs current) | Should be read as an adoption decision, not as evidence that OPA is authoritative today. |
| C07 | "Current status ... merge-queue integrations remain backlog" (L97-99) and "Adoption order" (L120-145, L170-178) | plan | target/backlog | The primitive exists; the provider-neutral integration and required-check enforcement remain target/backlog. | verified | Correctly separates primitive from integration. |
| C08 | Links to review archive, competitor adoption, authority philosophy, landing authority, external design register, and competitor teardown (L170-178) | dependency | research | All six linked files exist; the review archive labels itself historical, the design pages label target/current. | verified | No broken local link. |

## Findings

- The page's banner and "Current status" section are honest: target adoption
  decisions are separated from implemented primitives, and the 2026-12-10 status
  paragraph is explicitly historical.
- `C06` is the main presentation risk: "OPA is the only policy authority" is a
  target decision, not current enforcement; the same page later says OPA is still
  not the authority. The ADR-target framing should be explicit at the decision line.
- `C03`/`C05` are verified against the current tree and ADR 0040. The merge-group
  workflow exists but the required-check integration is target; the page says
  exact-tree landing is not live, which is accurate.
- No broken markdown links; the linked review archive is historical and the ADR
  pages are target/current as labeled.

## Proposed disposition

- `drift_type`: `research-target-vs-current-status`
- `design_disposition`: `keep-labeled` (research snapshot), with a doc clarification
- `repair_target`: doc
- `owner_decision`: no
- Next action: add "target decision, not current authority" to the OPA decision
  line and keep the historical status snapshot as the current-state evidence.
