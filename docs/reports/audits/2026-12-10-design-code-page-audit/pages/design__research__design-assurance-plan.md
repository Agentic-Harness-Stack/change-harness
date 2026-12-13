# Page audit: docs/design/research/design-assurance-plan.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: research/governance (target plan; not an implementation or certification plan)
Audit state: design-judged
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the header is explicit: "Status: **research/governance plan**,
2026-12-11 ... It is not a certification, a release claim, or an implementation
plan" (L3-5). Section 5 repeats the non-goals (L149-154). The page does not
present the plan as evidence that the design is externally validated.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: **research/governance plan**, 2026-12-11 ... not a certification, a release claim, or an implementation plan. Code/workflow changes stay with their owners." (L3-5) | status | research | Page L3-5, L149-154 | verified | Correct label. |
| C2 | The design audit can show internal consistency but not field correctness; remaining gaps: no independent expert review, no formal model of landing/root/ledger, no second implementation or external ACA/evidence producer/consumer, no public benchmark, no standards-body acceptance or neutral home (L16-23). | status/gap | current | No TLA+/Alloy model or benchmark artifacts in the tree (`find` for `*.tla`/`*.als`/`*benchmark*` returns none); no external producer/consumer (`docs/design/research/design-decision-register.md:24` marks D8 recommended); standards register has no `conforms` level (`docs/design/research/standards-claim-register.md:10-20`) | verified | The gaps are real; this is a self-declared absence, not an overclaim. |
| C3 | Workstream A: independent design review of exact-tree permit/landing, role separation, root lifecycle, verifier provenance, evidence collection, observe/enforce boundary, standards claims; at least one security/cryptography and one distributed-systems expert; inputs ADR 0045-0048 and core pages; output written verdict/P0/P1/residual risks/public record; no unresolved P0 (L30-46). | process/design | target | Page L30-46; no external review record found under `docs/reviews/` or `docs/reports/` for ADR 0045-0048 | not-applicable | Plan only; not started. |
| C4 | Workstream B: formal model of landing/permit/ledger, candidate/landing tree binding, replay/double-consume, root rotation/revocation/freeze, epoch/checkpoint propagation, batch/partial landing; TLA+ or Alloy; seven listed properties; model-checked bounds and published assumptions (L48-68). | process/design | target | Page L48-68; no model files or model-check configuration in the tree | not-applicable | Plan only; not started. |
| C5 | Workstream C: versioned JSON Schemas for ACA, EvidenceCollection, EvidenceSummary, EvidencePolicy, Permit references, LandingReceipt; independent conformance runner/fixtures; at least one external producer and consumer; mappings to in-toto/SLSA/Sigstore/CycloneDX/SPDX/Git AI; explicit non-interoperable list; external producer/consumer passes positive and rejects negative vectors (L70-90). | process/schema | target | Page L70-90; missing `spec/public/profile.md` and public schemas; no external producer/consumer implementation; conformance vectors are illustrative (`docs/design/verification/conformance-vectors.md:3-4,186,220`) | not-applicable | Plan only. D6/D8 remain recommended (`design-decision-register.md:22,24`). |
| C6 | Workstream D: adversarial benchmark corpus (forged CI check, workflow self-edit, deleted/skipped tests, rebase/squash, stale base, replay, permit/evidence tampering, reviewer collusion, prompt injection, dependency hallucination, redaction failure, batch partial landing); baselines GitHub rulesets/merge queue, required checks, cosign/Sigstore, Chainloop/Witness, Skylos, PR-Agent/OpenQodex; metrics; reproducible public results (L92-108). | process/benchmark | target | Page L92-108; no benchmark corpus, harness, or published results in the tree; G-21 is open (`docs/operations/gate/launch-gates.md:56`) | not-applicable | Plan only; not started. |
| C7 | Workstream E: publish ACA/evidence-policy profile in a neutral venue; keep `change-harness.dev` as a versioned draft until accepted (D6); map claims only at `uses/aligns/partial`; record external responses as evidence; acceptance = public draft, at least one external reviewer, decision on D6/D8 (L110-122). | process/standards | target | Page L110-122; `standards-claim-register.md:10-20` allows only uses/aligns/partial/none and says no `conforms`; D6/D8 recommended (`design-decision-register.md:22,24`) | not-applicable | Plan only; D6/D8 are the blocking external decisions. |
| C8 | Sequencing: (1) independent review, (2) schemas/vectors/first adapter, (3) formal model, (4) adversarial benchmark, (5) standards draft/neutral home, each with the stated gate; "The design docs are the source; this plan does not authorize code changes." (L124-134) | process/sequencing | target | Page L124-134; no phase artifacts exist | not-applicable | Plan only; correctly non-authorizing. |
| C9 | Current status: design audit complete at design level; PR #786 is merged; the design contract synthesizes product/architecture/module decisions (L136-140). | status/history | current | `git log --grep='#786'` -> `9fdee4d docs(design): complete the design-system v2 audit (#786)`; `docs/design/design-contract.md` exists; `docs/reports/audits/2026-12-10-design-page-audit-v2.md` exists | verified | The audit-complete claim is scoped to design level, not external validation. |
| C10 | Decision register: 43 decided, 4 recommended (D6, D8, D16, D38), 0 open, 3 deferred, 1 blocked-on-root (L141-143). | count/status | current | `docs/design/research/design-decision-register.md:15-51` parses to 51 rows: 43 `decided`, 4 `recommended` (D6, D8, D16, D38), 3 `deferred` (D3, D21, D34), 1 `blocked-on-root` (D5), 0 `open` | verified | Exact counts match. |
| C11 | Conformance vectors: the ledger-event signature has a cross-language vector; no external producer/consumer implementation yet (L144-145). | test/status | current | `tests/fixtures/ledger-event-signature.json:1-24`; Python check `tests/unit/admission/test_ledger.py:337-350`; Node check `gate/github/tests/merge_pr.test.mjs:633-665`; no external producer/consumer adapter in `integrations/` (format manifests only) | verified | Cross-language half is current; external adoption is absent. |
| C12 | Independent review/formal model/benchmark not started; standards claim level `uses/aligns/partial` only; no `conforms` (L146-147). | status/standards | current | No review/model/benchmark artifacts; `standards-claim-register.md:10-20` says no `conforms` claim exists | verified | Accurate. |
| C13 | Non-goals: no implementation in this workstream; no certification/conformance/industry-leadership claim before the gates; do not replace implementation/CI/release owners; no new platform dependency for a benchmark (L149-154). | non-goals | target | Page L149-154; no conflicting claim in the page | verified | Correct scope guard. |

## Findings

- The page is correctly labeled research/governance and does not overclaim
  external evidence. Its central claim-that the design audit is internal
  evidence only-is the right boundary.
- `C10` and `C11` are the strongest current-state claims and both verify:
  the decision-register counts are exact, and the ledger-event signature has
  both a Python and a Node verification test against the same fixture.
- `C2`/`C3`/`C4`/`C6`/`C12`: absence claims ("no independent review", "no
  formal model", "no benchmark", "not started") are supported by the absence of
  any artifacts, not by a positive test. That is appropriate for a plan, but a
  future audit should re-check whether an external review was performed outside
  the repository and merely not recorded.
- `C5`/`C7`: the plan's conformance and standards gates correctly depend on
  `spec/public/profile.md`, public schemas, an executable R2 vector, and an
  external producer/consumer. None exist. D6 (neutral home) and D8 (first
  external producer/consumer) are recommended, not decided, so the plan cannot
  close its own gates without owner decisions.
- No design/implementation conflict: the page does not describe code behavior.
  Its current-status section is a snapshot (2026-12-11) and remains accurate at
  base `74b3f62`.
- Target claims correctly not implemented: C3-C8. They are a plan, not a
  current implementation claim.

## Proposed disposition

- `drift_type`: `valid-unimplemented` (the plan is deliberately ahead of the
  evidence and contains no implementation claim).
- `design_disposition`: keep the plan. Do not mark it stale merely because the
  workstreams are unstarted; the page is the tracking surface for that work.
- `repair_target`: none for the page. Future work is external review, a formal
  model, public schemas/vectors, an adversarial benchmark, and a standards
  decision.
- `owner_decision`: yes for D6 (neutral home/namespace), D8 (first external
  producer/consumer), D16 (managed/BYOK assurance), and D38 (reviewer setup
  default). Those are recommendations in the register, not settled.
- Next action: keep the page as the assurance tracker; when an external review,
  model, benchmark, or producer/consumer lands, update section 4 with the
  artifact path and evidence. Do not promote `uses/aligns/partial` to
  `conforms` until the standards-claim-register evidence gate is met.
