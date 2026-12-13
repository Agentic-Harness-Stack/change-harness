# Page audit: docs/design/ui/product-system-v2/product-brief.md

Base: `74b3f6244283726798a613248e4259de9bccce66`
Lifecycle: target (UI v2 product brief; parent README says target/not live)
Audit state: design-judged
Doc reader: kilo (coverage-3)
Code verifier: kilo (same pass, read-only repo inspection)

Labeling: the brief itself has no status line. Its parent
`docs/design/ui/product-system-v2/README.md:3-5` says "Status: **target design**
(2026-12-11). Not live." The brief correctly keeps Remote UI experimental
(L60-61). Two product definitions need attention: the universal "at least three
seats" rule conflicts with the admission design, and "保护快照" is described as
an evidence bundle although the current snapshot is an unsigned local
observation cache.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | Users: repository owner/maintainer; platform/security operator; auditor/reviewer, with distinct jobs (L5-34). | product/personas | target | Page L5-34; no user research claim; validation says no real users (`validation.md:62-65`) | not-applicable | Target product definition; not an implementation claim. |
| C2 | Top tasks: "is this repo protected?", "what next?", "what is the evidence/freshness?", "who can change trust/root and where?", "can this instance enable R3 and is it healthy?" (L36-42). | product/tasks | target | Page L36-42; matches the v2 page inventory questions (`information-architecture.md:57-66`) | verified | Consistent with the v2 IA. |
| C3 | Success criteria: answer protected/next action within 10 seconds; no internal stage name above the fold unless it explains an outcome; exactly one primary action per blocked state; every state has reason/evidence/handoff; no dead end; remote read-only explicit (L44-51). | product/acceptance | target | Page L44-51; validation sets the same criteria but records no user walkthrough (`validation.md:17-26,62-65`); current local/Remote pages have reason/action/error states | not-applicable | Target acceptance criteria; the 10-second and one-primary claims are unmeasured. |
| C4 | Non-goals include no monitoring dashboard, no replacement for terminal root/App/secret entry, no multi-tenant authorization in this round, no mobile, no marketing page, and "no live Remote UI claim; it remains experimental until a real HTTPS/OAuth instance exists" (L53-61). | scope/status | target/current | Page L53-61; `docs/design/ui/remote-ui.md:3` says experimental and `:247-249` says no live instance/visual unverified; local UI is desktop-only | verified | Correct boundary; Remote UI is still experimental. |
| C5 | Glossary: 保护状态 = fresh protection snapshot + required checks hold; 保护快照 = "the evidence bundle that proves the current protection state"; 阻塞项 = concrete condition preventing protection; Trust = seats/root/policy/credential boundaries; Instance Operations = instance R3/canary/policy/health; handoff = terminal/browser action then re-check; 维护者实例 = deployment root, not consumer repo; capability = permission scope (L65-74). | product/glossary | target | Page L65-74; current state machine uses `protected` only when a fresh snapshot and checks pass (`src/change_harness/hosts/protection.py:28-32,104-160`); the snapshot is a local observations file, not a signed evidence bundle (`hosts/protection.py:1-15`; `src/change_harness/cli/protection.py:300-352`), and the local-ui audit calls it an unsigned local cache, not authority (`pages/design__adoption__local-ui.md`) | contradicted | "保护快照 = evidence bundle" overstates the unsigned local snapshot. Use "observation/snapshot bundle" or reserve "evidence bundle" for signed evidence. |
| C6 | Trust glossary: "Repository-level reviewer seats, root anchors, review policy, and credential boundaries. At least three seats are required; the repository may add more seats when it has resources." (L70) | design/authority | target | Page L70; admission design is risk-profile-based: R1 1, R2 2, R3 owner + independent/security, C0 2 scoped + root (`docs/design/design-contract.md:329-332`); D40 says not a universal three-seat rule (`docs/design/research/design-decision-register.md:56`); reviewer onboarding says three seats is one R3 pilot shape (`docs/design/admission/reviewer-onboarding.md:175`) | contradicted | Same target-vs-target conflict as `flows.md`; the minimum-three rule is not the admission contract. |
| C7 | Instance Operations = Change Harness instance-level R3/canary/policy/health/rollout readiness (L71); 维护者实例 = deployment root, not a consumer repository (L73). | product/scope | target | Page L71-73; local UI maps `root/self-hosted.json` to a self-hosted/deployment view and exposes operations (`local_ui/api.py:257-260,1069-1080`); live Remote UI has no Instance Operations route (`remote_ui/web.py:1710-1983`) | not-applicable | Target page definition; local deployment view exists, Remote page is target-only. |
| C8 | Handoff = sensitive action in terminal/browser, then re-checked in UI; capability = permission scope such as `can_view_trust`, not a fixed human role (L72-74). | product/authority | target | Page L72-74; local UI uses terminal/handoff tasks and no secret inputs; the IA capability matrix uses `can_view_trust`/`can_view_instance_operations` (`information-architecture.md:41-53`) | verified | Definitions match the v2 IA and local UI boundary. |
| C9 | Copy principles: formal declarative labels; outcomes over implementation names; explain technical terms; state what changes/does not change before sensitive actions; never show green without fresh evidence (L76-82). | product/copy | target | Page L76-82; v2 product design system repeats the same status/copy rules (`product-design-system.md:90-111`); local UI status labels are outcome-oriented | verified | Consistent design direction. |
| C10 | "No dead end: empty/error/unauthorized states always offer a next step" and "Remote read-only mode is visually and semantically explicit" (L50-51). | product/behavior | target/current | Page L50-51; local UI has empty/error next actions and Remote UI renders explicit read-only status/error pages; no exhaustive state audit was performed | verified | Direction is implemented in the current shells; the success criterion is not measured per state. |
| C11 | "No live Remote UI claim; it remains experimental until a real HTTPS/OAuth instance exists" (L60-61). | status | current | Page L60-61; `docs/design/ui/remote-ui.md:3,247-249` (experimental, no live instance, visual unverified) | verified | Accurate. |

## Findings

- `C6` is the main contradiction: the brief states a universal minimum of three
  reviewer seats, but the admission design and D40 make seat count
  risk-profile-driven. The same wording appears in `flows.md`, the v2 README,
  IA, page specs, and the v2 design system, so this is a cross-page product
  wording defect, not a one-line typo.
- `C5` overstates the current snapshot. The local protection snapshot is a local
  observation file, not a signed evidence bundle; the local UI audit already
  records that the console "does not read a token, create App/secret/root, or
  execute a merge" and that the snapshot is observations only
  (`pages/design__adoption__local-ui.md`, C19). If the product copy calls it an
  "evidence bundle", a user may infer signed authority it does not have.
- `C1`/`C3`: the brief is a target product document. The 10-second and
  one-primary-action criteria are not measured; validation explicitly says no
  real users participated (`validation.md:62-65`). The page does not claim they
  are measured, so this is not a false current claim.
- `C4`/`C11`: the Remote UI non-goal and experimental status are accurate and
  consistent with `remote-ui.md`.
- `C7`/`C8`: Instance Operations and capability definitions are target product
  structure. The local self-hosted view exists; the live Remote UI page does not.
- No code/design conflict beyond the seat-count and snapshot wording. The
  personas, jobs, copy principles, and non-goals are product direction, not
  implementation claims.

## Proposed disposition

- `drift_type`: `design-conflict` for C6; `sync-drift` for C5's snapshot wording
  (product copy says evidence bundle, implementation is an unsigned local
  observation cache).
- `design_disposition`: keep the brief, but align the Trust glossary with the
  risk-profile model and rename/describe 保护快照 as an observation/snapshot
  bundle unless/until a signed evidence bundle is the source. Fix the same
  seat-count wording in the sibling v2 pages.
- `repair_target`: doc. No implementation change is needed for personas, jobs,
  copy principles, or non-goals.
- `owner_decision`: yes only if the product intentionally wants a universal
  three-seat display rule despite D40; otherwise no, because D40 already decides
  the admission model.
- Next action: replace the minimum-three sentence with the risk-profile rule or
  a clearly scoped R3-pilot exception; clarify 保护快照; then re-run the brief
  against `validation.md` once a real walkthrough exists.
