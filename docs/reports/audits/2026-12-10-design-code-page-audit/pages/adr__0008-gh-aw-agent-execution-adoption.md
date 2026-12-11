# Page audit: docs/adr/0008-gh-aw-agent-execution-adoption.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Proposed ADR; Phase 0 scaffold exists, adoption decision not accepted)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct**. The page says `状态：Proposed` (L3) and the index records
ADR 0008 Proposed / implementation `none` (`docs/adr/status.json:95-100`;
`docs/adr/README.md:38`). The design page also says Phase 0 only, not current
enforcement (`docs/design/hosts/gh-aw-integration.md:3-6,20`). The adoption
decision is not presented as current authority.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "状态：Proposed" / "日期：2026-11-25" / related pages (L3-5) | status | target | `docs/adr/0008-gh-aw-agent-execution-adoption.md:3-5`; `docs/adr/status.json:95-100`; `docs/adr/README.md:38`; related pages exist under `docs/design/`. | verified | Correct Proposed label. |
| C02 | change-harness already owns admission/evidence/permit/ledger/quorum/merge; building its own sandbox, multi-engine adapter, safe outputs, compiler, and action pin would duplicate work and enlarge the attack surface (L9). | design rationale | target | Page L9; the existing gate owns those objects (`docs/design/architecture/runtime-contract.md`; `src/change_harness/verification/`); Phase 0 has a claim adapter only, not an execution/authority path. | verified | Rationale is coherent; the external gh-aw feature list (L11-19) is not independently verified here. |
| C03 | gh-aw (MIT) provides Markdown/frontmatter compilation, read-only agent jobs/sandbox/network allowlist, safe-outputs, threat detection, multiple engines, custom safe-output jobs, and a self-hosted runner spec (L11-19). | external capability | target | External `github/gh-aw`; research commit `8efe395` named at `docs/design/hosts/gh-aw-integration.md:10` is not present in this repository (`git cat-file -t 8efe395` fails at base). | not-found | External dependency claim; needs a pinned, reviewed upstream reference before use. |
| C04 | Adopt gh-aw as the GitHub agent-execution substrate; do not replace change-harness admission (L23). | authority | target | Page L23-30; `docs/design/hosts/gh-aw-integration.md:14-20,73-88`; no gh-aw workflow is active in `.github/workflows/` at base. | not-applicable | Correctly target/Proposed; no adoption authority is live. |
| C05 | gh-aw runs only reviewer/agent flows and emits keyless structured artifacts; change-harness's main-controlled signer validates and signs the attestation (L25-26). | authority/security | target | Page L25-26; the conceptual boundary is repeated in the design (`gh-aw-integration.md:47-71`); the active signer workflow and `gh-aw-attest` workflow do not exist in `.github/workflows/` at base. | not-found | Target only. Phase 1 signer is a template, not an active workflow. |
| C06 | change-harness retains policy, evidence, quorum, permit, exact tree, ledger, required check, and merge authority (L27). | authority | target | Page L27; current gate does own these (`src/change_harness/verification/verify.py`, `permit.py`, `ledger.py`), but not through gh-aw. | verified | The ownership statement is consistent with the architecture; no gh-aw path is wired. |
| C07 | gh-aw merge, GitHub APPROVE, check-run, and detection are not authority (L28). | authority | target | Page L28; design prohibits these (`gh-aw-integration.md:80-88,301-316`); the gh-aw example has no merge/approve output (`examples/gh-aw/doc-harness-reviewer.md:22-39`); current ruleset does not require a gh-aw check (`docs/operations/r1/r1-readiness.md:42`). | verified | Sound boundary; not live because gh-aw is Phase 0 only. |
| C08 | No signing key in a PR-triggered workflow; the attestation signer does not checkout or execute PR head (L29-30). | security | target | Page L29-30; design §2.2/§6 (`gh-aw-integration.md:80-88,263-274`); the template checks out the default branch only (`examples/gh-aw/gh-aw-attest.yml:40-43`); the static checker rejects secrets and PR-head constructs (`tools/gh_aw/check_workflow.py:19-57,95-103`). | verified | Template-level rule is implemented; no live signer exists. |
| C09 | New long-lived GitHub agent execution plane (L34). | architecture impact | target | Page L34; no gh-aw runner/workflow is deployed at base (`docs/operations/pilots/gh-aw-ecs.md:1-5` says advisory only). | not-applicable | Target only. |
| C10 | New C0 assets: `.github/workflows/*.md`, `*.lock.yml`, `.github/aw/**`, actions-lock, and `upstream/pins.yaml` (L35). | authority/classification | target | Page L35; ADR 0036/0040 current C0 is `{root/**, spec/**, .github/workflows/**}` (`policies/change-harness.policy.json:7-11`). `.github/**` and `upstream/**` are R2 in the same policy (`:12-20,163`). | contradicted | C0 classification is target-as-current if read as live. Accepting ADR 0008 requires a policy + `root/gates.lock` change for `.github/aw/**` and `upstream/pins.yaml`; the executable classifier does not cover them at base. |
| C11 | Changes gh-aw's post-v0.1/M5 positioning in `upstream-adoption.md` (L36). | dependency/positioning | target | Page L36; the upstream snapshot still puts gh-aw at post-v0.1/M5 (`docs/design/research/upstream-adoption.md:261`). | verified | Correct target impact; the upstream page will become stale if ADR 0008 is accepted. |
| C12 | R1 remains constrained by `r1-readiness.md` blockers; this ADR is not a shortcut to R1 (L37). | status/dependency | current | Page L37; R1 live gate is blocked and `change-harness/verdict` is not a required check (`docs/operations/r1/r1-readiness.md:18-20,42`); #672 was closed without applying the ruleset control (`docs/program-status.md:7-10`). | verified | Correct; no R1 authority is granted. |
| C13 | Preconditions: root/C0 approval, complete non-placeholder pin (MIT/commit/digest/SBOM/owner/expiry/compatibility/conformance/fallback/exit), safe version >= first unaffected and not blocked, main-controlled signer + protected environment/KMS/HSM, static scanner/lock drift/negative tests, Phase 0 advisory only, and R1 readiness before enforce (L41-47). | acceptance | target | Page L41-47. At base there is no gh-aw entry in `upstream/pins.yaml` (`grep gh-aw` returns none); no active signer workflow; the static checker exists but is not invoked by CI (see `pages/operations__pilots__gh-aw-adoption.md` C10); Phase 0 advisory artifacts exist; R1 is blocked. | partial | Only Phase 0 advisory is met. The pin, safe version assertion, signer, CI scanner, root/C0 approval, and R1 readiness are open. |
| C14 | Positive/negative consequences: reuse sandbox/safe outputs/compiler, reduce duplication, unify write boundary, reviewer artifacts can enter quorum; costs are experimental/advisory risk, GitHub-only, generated-lock C0 approval surface, custom safe-output/signer privilege boundary, and ongoing pin/upgrade monitoring (L51-64). | risk/benefit | target | Page L51-64; the risk list matches the design's prohibitions and the external advisory concern (`docs/design/hosts/gh-aw-integration.md:447-458`). | verified | Honest risk statement; no overclaim. |
| C15 | Multi-role review: Architect agree with changes; Security BLOCK as written; QA conditional; Repo Guardian block/request changes; v2 converged but needs re-review before root approval (L68-73). | review/status | target | Page L68-73; the design repeats the same review and says no re-review has happened (`docs/design/hosts/gh-aw-integration.md:35-43`); no review artifact for the re-review was found. | verified | Correctly blocked; the ADR remains Proposed and the security objection is unresolved. |

## Findings

- The decision is correctly labeled Proposed and the two-plane boundary is
  sound: gh-aw executes agents, change-harness owns admission. The page does not
  claim the substrate is live.
- C10 is the material classification conflict. The ADR calls
  `.github/aw/**`, actions-lock, and `upstream/pins.yaml` "new C0 assets", but
  the base policy classifies `.github/**` and `upstream/**` as R2. The C0
  expansion is a valid target only after a policy and lock change; until then a
  reader can mistake a target classification for the live one.
- C13 is mostly unmet. There is no gh-aw pin, no active signer, no safe-version
  evidence, no root/C0 approval, and the Phase 0 static checker is not wired
  into CI. Phase 0 advisory is the only implemented precondition.
- The external capability claims (C03) and the security-advisory/version facts
  are not verifiable in this repository. The cited research commit `8efe395`
  does not exist at base, so the pin/version work must start from a fresh
  reviewed upstream snapshot.
- C07/C08 are verified at the template/checker level, not at a live workflow
  level. The example has no secrets, no write permission, and no merge/approve
  output; the checker rejects the forbidden constructs.
- The multi-role review is unresolved: Security BLOCK as written and Repo
  Guardian block/request changes are recorded, and the page itself says a
  re-review is required before root approval.
- Target claims correctly not implemented: the adopted substrate, active
  reviewer/signer workflows, quorum integration, permit/merge authority,
  safe-version pin, and R1 enforce.

## Dependencies and blockers

- ADR 0008 acceptance and a re-review that resolves the Security BLOCK and Repo
  Guardian request changes (L68-73; design L35-43).
- Root/C0 approval and #672's verdict/root-approval check; the live ruleset
  still lacks the check and has an `always` bypass (`docs/program-status.md:7-10`;
  `docs/operations/r1/r1-readiness.md:42`).
- A complete gh-aw pin in `upstream/pins.yaml` with commit/digest/SBOM/owner/
  expiry/compatibility/conformance/fallback/exit; no gh-aw pin exists at base.
- A fixed safe gh-aw version not in a blocked range, with advisory monitoring;
  no version assertion or installed `gh aw` exists in the repository.
- A policy and `root/gates.lock` change for `.github/aw/**`, actions-lock, and
  `upstream/pins.yaml` if the C0 expansion is accepted; the current policy is
  R2 for those paths.
- A main-controlled signer with protected environment/KMS/HSM and the CI
  static/lock/negative tests; the signer and workflows are templates only.
- R1 readiness, a live root-signed seat registry, and per-agent keys; R1 is
  blocked independently of gh-aw (`docs/operations/r1/r1-readiness.md:18-20`).
- A repaired `root/gates.lock`: the base file contains committed conflict
  markers and is not valid YAML (`git show 2420fd8:root/gates.lock:35-41`), so
  it cannot be used as a trusted pin input for this adoption.
- ADR 0008's C0/upstream scope change must be reconciled with
  `docs/design/research/upstream-adoption.md:261` and ADR 0040's current
  authority.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Duplicating a sandbox/engine/safe-output layer is a real cost and attack surface; using a proven substrate is plausible. The security review still blocks the current design. |
| Authority/security fit | adequate | Two planes, keyless reviewers, main-controlled signing, and "gh-aw is not authority" are correct. The unresolved Security BLOCK, missing pin, and target C0 classification keep this from strong. |
| Advancedness | strong | Safe-output boundaries, split ports, keyless claims, lock/conformance, and C0 treatment are advanced and well scoped. |
| Dependency readiness | very weak | ADR not accepted; no pin; no safe version; no root/C0; #672 not applied; signer and CI checker not live; R1 blocked. |
| Operability | weak | Phase 0 is advisory only; there is no active gh-aw workflow, signer, runner, or pin. The ECS guidance is explicitly advisory. |
| Alternatives | adequate | The page argues for adoption over building a sandbox and forbids substituting gh-aw for admission, but it has no explicit alternatives table (e.g., safe-outputs-only adapter, defer, custom reviewer). |
| Cost/benefit | moderate | Reuse is attractive, but the long-term execution plane, C0 approval surface, and pin/advisory monitoring are real costs. Not a v0.1 authority change. |

## Proposed disposition

- `recommendation`: **defer** the adoption/Phase 1 decision; keep the existing
  Phase 0 advisory-only scaffold. Do not present gh-aw as an adopted substrate.
- `drift_type`: `valid-unimplemented` target plus `evidence-drift` for the
  target-as-current C0 classification and the missing pin/version evidence.
- `repair_target`: both (doc: label C0/pin/signer as target until accepted;
  implementation: pin, policy/lock, signer, CI checker after approval).
- `owner_decision`: yes (ADR 0008 acceptance, root/C0 approval, C0
  reclassification, and the security re-review).
- Prerequisites: (a) re-review and resolve the Security BLOCK and Repo Guardian
  request changes; (b) accept ADR 0008 through the root/C0 path; (c) add a
  complete gh-aw pin with a safe version and advisory monitoring; (d) decide and
  implement the C0 classification/lock change for `.github/aw/**`, actions-lock,
  and `upstream/pins.yaml`; (e) implement the main-controlled signer and CI
  static/lock/negative tests; (f) complete #672 and R1 readiness; (g) repair
  `root/gates.lock`.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-01.
- **Pages/claims**: `adr/0008` C01-C15; related `design/hosts/gh-aw-integration`
  C01-C15, `operations/pilots/gh-aw-adoption`, `docs/design/research/upstream-adoption`.
- **Decision requested**: Accept ADR 0008 and the gh-aw execution-plane
  adoption now (with conditions), keep Phase 0 advisory and defer the decision,
  or drop gh-aw and keep a custom reviewer path?
- **Options**:
  - A. Keep Phase 0 advisory; defer adoption until the security re-review, pin,
    C0/root approval, #672, and R1 readiness land.
  - B. Accept ADR 0008 now, but implement only Phase 1 after the pin and
    main-controlled signer exist; keep Phase 0 non-authoritative.
  - C. Do not adopt gh-aw; retain the existing reviewer path and revisit only
    if a concrete capability gap appears.
- **Evidence**: Proposed status and `implementation: none`; unresolved Security
  BLOCK; no gh-aw pin; target C0 paths are R2 in the base policy; no active
  signer/workflow; R1 blocked; `root/gates.lock` malformed; Phase 0 examples and
  checker exist.
- **Recommendation (proposed)**: A in v0.1. Phase 0 may continue as advisory
  evidence; no adoption, quorum, permit, or merge authority until the
  prerequisites are evidenced.
- **Decision owner**: owner + architecture/security review; root/C0 sign-off
  for the execution plane and C0 classification.
