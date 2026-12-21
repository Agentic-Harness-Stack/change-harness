# Page audit: docs/roadmap.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target roadmap (not current enforcement) with stale current/pilot content
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **mixed and contradictory**. The header correctly says "Target
roadmap, not current enforcement. v0.1 is ADR 0040; final state is ADR
0041-0044. PPTForge is the active pilot target; zeren/doc-harness remain
historical/parallel references" (L3-5). But the Goal and Milestones 3/6 still
make zeren/doc-harness the v0.1 pilot/cutover (L11, L40-47, L66-72), and M6/post-
v0.1 still say "no GitLab/Gerrit implementation" and "no deploy/release
automation" while those adapters/workflows already exist. The target label is
correct; the milestone content is not.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Target roadmap, not current enforcement. v0.1 is ADR 0040; final state is ADR 0041-0044. PPTForge is the active pilot target; zeren/doc-harness remain historical/parallel references." (L3-5) | status/authority | target | Page L3-5; `docs/adr/README.md:9-20`; `docs/adr/status.json` base: 0040 current, 0041-0044 target; `docs/program-status.md:1-4,16-17`. | verified | Target label is correct. |
| C02 | "Current enforcement is **R0-only preview**. The L5 agent-native R0-R3 target is below; R1-R3 remain blocked until admission/quorum/verification and secret boundaries are wired." (L7) | status | current | Page L7; `docs/program-status.md:7-10,119`; `docs/operations/r1/r1-readiness.md:18-20`. | verified | Current R0-only containment is true. |
| C03 | "PPTForge is the active pilot target; zeren/doc-harness remain historical/parallel references." (L4-5) | status/pilot | target | Page L4-5; PPTForge pilot is not live and has an activation checklist (`docs/operations/pilots/pptforge-pilot.md:3-10,20-30`); program status says zeren/doc-harness are not yet adopted (`docs/program-status.md:48,84-90`). | contradicted | PPTForge is a target, not live; program status still lists zeren/doc-harness adoption as remaining. "Historical/parallel references" conflicts with the program-status remaining order. |
| C04 | Goal: "make zeren and doc-harness use one change-governance control plane with embedded root, R0-only containment now, and a gated R0-R3 agent-native target with exact-tree evidence." (L11) | goal | target | Page L11; header says PPTForge is active and zeren/doc-harness historical (L3-5); ADR 0042 makes PPTForge's first live PR the R3 target (`docs/adr/0042...:60-65`). | contradicted | The Goal is the old v0.1 storyline. It directly contradicts the header and ADR 0042. |
| C05 | Milestone 0: publish RFC 0001 and schemas; create `root/` with a 1-of-1 trustee and offline key; pin gate/verifier versions in `root/gates.lock`; define C0 paths and policy layers; publish threat model and red-mode notice (L13-19). | milestone | target | Page L13-19; `docs/rfc/0001-change-harness.md` exists; `root/trustees.yaml:2-3` is solo 1-of-1; `root/gates.lock` exists but the base file has conflict markers and is invalid YAML (`git show 2420fd8:root/gates.lock:35-41`); RFC 0001 includes red-mode/threat content. | partial | Root/trust artifacts and RFC exist. The gate/verifier pin is malformed YAML, so M0 is not clean. |
| C06 | Milestone 1: GitHub App least privilege; required check `change-harness/verdict`; App ID + head SHA + tree verification; ChangeContract/EvidenceBundle/PolicyDecision/MergePermit/Receipt; OPA bundle; single-use permit via git-ref CAS ledger; `ch verify` and `ch why` (L21-29). | milestone | target | Page L21-29; workflows and contracts exist; `change-harness/verdict` is **not** a required check and #672 was closed without applying the control (`docs/operations/r1/r1-readiness.md:42`); OPA/`ch verify`/`ch why` exist; permit/evidence objects exist. | partial | Most mechanisms exist, but the required check is not live. The milestone does not distinguish current preview from target enforcement. |
| C07 | Milestone 2: in-toto/DSSE + Sigstore; CI OIDC; test-change rejection for behavior PRs; hidden tests/coverage/mutation; App-ID spoof/stale-head/rebase/stacked-PR negatives; secret scan and fork PR policy (L31-38). | milestone | target | Page L31-38; DSSE/keyless/OIDC/hidden tests/negatives exist in the base; no mutation-testing gate was found; fork refusal exists in `verdict.yml:379`. | partial | Evidence hardening is largely present; mutation testing is not evidenced. |
| C08 | Milestone 3: L5 pilot on zeren/doc-harness; add `change-policy.yml` to both repos; shadow mode; replace duplicate gate scripts; enable agent-native R0-R3 after quorum/verification/secret gates; auto-freeze/auto-revert/budget circuit breaker; cost ledger and routing (L40-47). | milestone | target | Page L40-47; no `change-policy.yml` in either repo; zeren/doc-harness are not adopted (`docs/program-status.md:48,84-90`); PPTForge is the active target; auto-freeze/revert/budget is target. | contradicted | This milestone is stale against the header and ADR 0042. It should be recast as a completed/historical reference or removed, not a live v0.1 milestone. |
| C09 | Milestone 4: `AgentPort` and adapter registry; default seats Kilo/Workbuddy/Qwen/Doubao/OpenClaw; replaceable with Hermes/Codex/Claude Code/OpenHands; independence attestations and witness signing; at most two review seats per PR by default (L49-55). | milestone | target | Page L49-55; no `AgentPort` implementation found; seats are config (`root/authority.yaml:79-82`; `root/agent-emails.json:24-25`); `max_review_seats_per_change: 2` exists (`root/authority.yaml:119`); attestations exist. | partial | Seat config and cap exist; AgentPort/registry and witness signing are target-only. |
| C10 | Milestone 5: `upstream/pins.yaml` and `compatibility.json`; gh-aw adapter (safe-output authorization + decision_evidence); Sigstore/OPA/PR-Agent adapters; recorded fixtures + weekly live canary; `upstream-watch.yml`; upstream-first patch policy (L57-64). | milestone | target | Page L57-64; `upstream/pins.yaml`, `upstream/compatibility.json`, and `.github/workflows/upstream-watch.yml` exist; gh-aw has a claim adapter but no safe-output authority; no PR-Agent adapter; fixtures/canary are partial. | partial | Pins/watch exist; the gh-aw/PR-Agent/decision-evidence parts are target-only. "Upstream-first patch policy" is not a testable current behavior. |
| C11 | Milestone 6: public docs/demo repo/conformance; zeren/doc-harness cutover complete; published cost/incident metrics; no GitLab/Gerrit implementation; no deploy/release automation (L66-72). | milestone | target | Page L66-72; zeren/doc-harness cutover is not done (`docs/program-status.md:48,84-90`); GitLab/Gerrit adapters exist (`src/change_harness/hosts/gitlab.py`, `hosts/gerrit.py`, `gitlab_forge.py`); release/native/container workflows exist (`.github/workflows/release.yml`, `native-build.yml`, `container-smoke.yml`). | contradicted | The "no GitLab/Gerrit" and "no deploy/release automation" outcomes are already exceeded; the zeren/doc-harness cutover is not done and conflicts with PPTForge R3-first. |
| C12 | Post-v0.1: GitLab adapter implementation; Gerrit adapter implementation; optional separate root repository; Postgres/Tessera ledger; hosted control plane; public conformance program (L74-81). | roadmap | target | Page L74-81; GitLab/Gerrit host adapters and docs already exist (`src/change_harness/hosts/gitlab.py`, `hosts/gerrit.py`, `gitlab_forge.py`; `docs/operations/providers/gitlab-self-hosted.md`); hosted control plane is experimental/target; Postgres/Tessera absent; root-repo/conformance target. | contradicted | The page understates implemented GitLab/Gerrit work and places it post-v0.1. Either move it to current/implemented or narrow the post-v0.1 list. |
| C13 | v0.1 target: R0-only containment now and a gated R0-R3 agent-native target with exact-tree evidence (L7, L11, L45). | authority/rollout | target | Page L7, L11, L45; ADR 0042 changes the rollout to PPTForge R3-first, with R0/R1/R2 as risk classes and later canaries (`docs/adr/0042...:60-65`); PPTForge pilot repeats R3-first (`docs/operations/pilots/pptforge-pilot.md:3-10,64-70`). | contradicted | The roadmap's R0→R3 progression conflicts with the owner-accepted R3-first target. This is the central contradiction. |
| C14 | "No GitLab/Gerrit implementation" / "No deploy/release automation" as v0.1 outcomes (L71-72) and the post-v0.1 list (L74-81). | scope | target | Page L71-72, L74-81; GitLab/Gerrit adapters and release/native/container workflows exist at base. | contradicted | The scope list is stale relative to the repository. The page should say "no additional provider implementation in v0.1" or similar, not "none". |

## Findings

- The header's target/current split is correct: v0.1 is ADR 0040 and the final
  state is ADR 0041-0044. The problem is the milestone body, which still tells
  the old zeren/doc-harness v0.1 story.
- C03/C04/C08/C13 are the central contradiction: the header says PPTForge is the
  active pilot and zeren/doc-harness are historical/parallel, but the Goal,
  Milestone 3, and Milestone 6 make zeren/doc-harness the v0.1 pilot and
  cutover. ADR 0042 and the PPTForge activation page both set the first live PR
  to final R3, with R0/R1/R2 as risk classes, not rollout gates. Program status
  still lists zeren/doc-harness adoption as remaining, not historical.
- C11/C12/C14 show the roadmap is behind the repository: GitLab and Gerrit host
  adapters, a GitLab forge adapter, and release/native/container workflows
  already exist. "No GitLab/Gerrit implementation" and "no deploy/release
  automation" are not accurate outcomes, and post-v0.1 lists work that is
  already present.
- C05 is malformed at the pin step: `root/gates.lock` has committed conflict
  markers and is invalid YAML at base. The line-based checker still passes, so
  the roadmap should call out the repair before claiming M0 is complete.
- C06/C07/C09/C10 are mostly target milestones with partial current foundations;
  that is acceptable for a target roadmap, but the page does not distinguish
  current from target and therefore reads as a status claim. The required check
  (`change-harness/verdict`) is still not required, R1 is blocked, and
  AgentPort/PR-Agent/gh-aw authority are target-only.
- The roadmap has no owners, dates, exit criteria, or sequencing logic that
  reconciles the final-state target with the v0.1 preview. A roadmap can be
  high-level, but this one mixes two incompatible plans.
- Target claims correctly not implemented: AgentPort/registry, gh-aw Phase 1+
  authority, PR-Agent adapter, zeren/doc-harness cutover, Postgres/Tessera, and
  public conformance. Missing implementation is not stale documentation.

## Dependencies and blockers

- ADR 0042/0041-0044 final-state target and ADR 0040 current v0.1 authority;
  the roadmap must choose one plan and label the other as historical.
- PPTForge pilot preconditions (per-deployment root, two Apps, required checks,
  sandbox rehearsal, rollback/break-glass) and the first live R3 PR; the pilot
  is not live (`docs/operations/pilots/pptforge-pilot.md:3-10,20-30`).
- #672 and R1 readiness; the required check is not live and R1 is blocked
  (`docs/operations/r1/r1-readiness.md:18-20,42`).
- A valid `root/gates.lock`; the base file has conflict markers at lines 35-41.
- A decision on the zeren/doc-harness reference status: historical, parallel, or
  an actual second pilot. Program status still lists adoption as remaining.
- A corrected post-v0.1 list that accounts for the already-implemented GitLab/
  Gerrit adapters and release automation.
- `docs/plan.json` alignment if it still carries the old milestone sequence;
  no current plan node was found for the final-state PPTForge R3 target.
- An owner/milestone/exit-criteria decision so the roadmap is operable, not just
  a list.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | adequate | The repository needs a target roadmap, and the header correctly separates current/target; but the milestone body is contradictory and stale. |
| Authority/security fit | weak | The page mixes ADR 0040 current authority with an old zeren/doc-harness plan and an R3-first target; a reader cannot tell which plan governs. |
| Advancedness | weak | The milestones are broad feature lists with little sequencing, dependency logic, or exit criteria. |
| Dependency readiness | weak | M0's lock is malformed; #672/R1 are blocked; PPTForge is not live; the pilot/root gates are open. |
| Operability | weak | No owners, dates, cutover plan, or reconciliation with ADR 0042; milestones 3/6 cannot be executed as written. |
| Alternatives | weak | No alternatives or priority trade-offs are presented; the roadmap reads as a single stale plan. |
| Cost/benefit | moderate | A roadmap is valuable, but a contradictory one misleads planning and review; the fix is documentation-only and high leverage. |

## Proposed disposition

- `recommendation`: **redesign** (rewrite the roadmap as two explicit tracks:
  current v0.1/ADR 0040 and final-state/ADR 0042 with PPTForge R3-first; remove
  or mark historical the zeren/doc-harness pilot/cutover; correct the
  GitLab/Gerrit/release claims; repair or note `root/gates.lock`).
- `drift_type`: `sync-drift` / documentation contradiction; not
  `valid-unimplemented` because the target roadmap itself conflicts with the
  accepted target and current code.
- `repair_target`: doc.
- `owner_decision`: yes (which pilot is active, whether zeren/doc-harness is
  historical, R3-first rollout, and the final-state milestone sequence).
- Prerequisites: (a) owner confirms PPTForge vs zeren/doc-harness and the R3-first
  plan; (b) reconcile ADR 0042/0040 and the program status; (c) repair or note
  the malformed `root/gates.lock`; (d) correct the GitLab/Gerrit/release
  statements; (e) add owners, exit criteria, and dependencies for each
  milestone; (f) align `docs/plan.json` if it carries the old sequence.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-07.
- **Pages/claims**: `roadmap` C03-C14; related `adr/0040`, `adr/0041`,
  `adr/0042`, `adr/0043`, `adr/0044`, `operations/pilots/pptforge-pilot`,
  `program-status`, `design/research/upstream-adoption`.
- **Decision requested**: Redesign the roadmap around the final-state/PPTForge
  R3-first target with a clearly separated current v0.1 track, or restore the
  zeren/doc-harness v0.1 plan?
- **Options**:
  - A. Redesign: current v0.1 (ADR 0040) and final-state target (ADR 0042,
    PPTForge R3-first) as separate tracks; mark zeren/doc-harness historical/
    parallel; correct implemented GitLab/Gerrit/release claims.
  - B. Keep the old zeren/doc-harness v0.1 plan; supersede ADR 0042's R3-first
    target with a new ADR. (Owner direction currently rejects this.)
  - C. Minimize the roadmap to a short current-status + dependency list and move
    milestone planning to `docs/plan.json`.
- **Evidence**: header says PPTForge active/zeren historical; Goal/M3/M6 say
  zeren/doc-harness pilot/cutover; ADR 0042 says PPTForge R3-first; GitLab/Gerrit
  adapters and release workflows exist; #672/R1 blocked; malformed base
  `gates.lock`.
- **Recommendation (proposed)**: A. Keep the header direction; rewrite the
  milestones to match ADR 0042 and current code; mark completed/implemented
  items; add owners, exit criteria, and the root/#672/pilot dependencies.
- **Decision owner**: owner + architecture/product review; owner sign-off for
  the active pilot, R3-first rollout, and zeren/doc-harness status.

## Current-main revalidation 2026-12-10T16:00Z

- Revalidated at `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14` (`HEAD` =
  `origin/main`); audit base remains `2420fd8`. The page is unchanged since the
  base, so this appendix corrects the base-time conclusions where live state
  moved, especially the LegacyPilot/doc-harness adoption status.
- Live checks (read-only): `docs/adr/status.json`; live rulesets and check runs
  for `Agentic-Harness-Stack/LegacyPilot` and `Agentic-Harness-Stack/doc-harness`;
  the external `change-harness-pr.yml` / verdict workflows; `root/gates.lock`;
  `scripts/check_trust_policy.py`; adapter files and release workflows.

| Claim | Disposition at `dd7ea5e3` | Current evidence |
|---|---|---|
| C01 header: ADR 0040 v0.1; 0041-0044 target; PPTForge active pilot target; zeren/doc-harness historical/parallel (L3-5) | **mixed: ADR status verified; zeren/doc-harness label contradicted by live state** | `docs/adr/status.json` keeps 0040 current and 0041-0044 target. But live `Agentic-Harness-Stack/LegacyPilot` workflows are active (`change-harness-pr` `mode: enforce`, `autonomy: R0`) and its main ruleset requires `change-harness/verdict` with no bypass; `doc-harness` is an active R1 shadow. Neither is merely historical/parallel. |
| C02 current R0-only preview; R1-R3 blocked (L7) | **verified** | `root/authority.yaml:19-25`; live reference ruleset still lacks verdict/root; LegacyPilot is R0 enforce, not R1-R3. |
| C03 PPTForge active pilot target; zeren/doc-harness historical/parallel (L4-5) | **contradicted / owner decision** | PPTForge pilot page says **not live** (`docs/operations/pilots/pptforge-pilot.md:3-10`), so "active pilot target" is target-only. LegacyPilot is live enforce R0 with a required verdict; doc-harness runs shadow R1. The prior report called this contradicted because zeren/doc-harness were not adopted; the live direction has reversed for LegacyPilot. Owner must decide whether these repos are active adopters or historical references. |
| C04 Goal: make zeren and doc-harness use one control plane (L11) | **partially implemented; not L5** | LegacyPilot uses the control plane in enforce/R0; doc-harness uses it in shadow/R1. The goal's "gated R0-R3 agent-native target" remains target, not live. |
| C05 M0: RFC 0001/schemas; 1-of-1 root; pinned gates; C0 paths; threat model/red-mode (L13-19) | **verified at HEAD; base lock defect fixed** | `docs/rfc/0001-change-harness.md` exists (security/threat model §15; red mode); `root/trustees.yaml` is solo 1-of-1; `root/gates.lock` parses and `check_trust_policy.py` reports `ok: true`; C0/policy layers exist. The base-time malformed-lock finding no longer applies. |
| C06 M1: App least privilege; required `change-harness/verdict`; App/head/tree verification; contracts; OPA; CAS ledger; `ch verify`/`ch why` (L21-29) | **partial** | Mechanisms exist, but the reference repository's live ruleset still does not require `change-harness/verdict`; LegacyPilot's consumer ruleset does. The milestone does not distinguish reference deployment from consumer adoption. |
| C07 M2: DSSE/Sigstore; OIDC; test-change rejection; hidden/coverage/mutation; spoof/stale/rebase/stacked negatives; fork policy (L31-38) | **partial** | DSSE/keyless/OIDC/hidden tests/negatives exist; fork refusal is at `.github/workflows/verdict.yml:379`; no mutation-testing gate was found. |
| C08 M3: L5 pilot on zeren/doc-harness; `change-policy.yml` in both; shadow; replace gate scripts; R0-R3 enablement; auto-freeze/revert/budget (L40-47) | **partially implemented and stale in detail** | LegacyPilot is enforce R0 with a required verdict; doc-harness is shadow R1. Neither external repo has `change-policy.yml`; LegacyPilot uses `profiles/change-harness.json` + `root/risk-policy.overlay.json`, doc-harness uses `profiles/doc-harness.json`. L5 is not enabled; auto-freeze/revert/budget remain target. |
| C09 M4: AgentPort/registry; default seats Kilo, Workbuddy, Qwen, Doubao, OpenClaw; replaceable seats; attestations; max two seats (L49-55) | **partial / owner decision on WorkBuddy** | No `AgentPort` implementation found; seat names exist in `root/authority.yaml`; `max_review_seats_per_change` is explicitly **NOT ENFORCED** there. #812 moved the WorkBuddy bridge to `examples/community/workbuddy` and labels it "community example, unsupported", while the authority file still names `agent:workbuddy` as a default adversarial reviewer. Reconcile the default-seat claim. |
| C10 M5: upstream pins/compatibility; gh-aw safe-output authority; Sigstore/OPA/PR-Agent adapters; fixtures/canary; upstream-watch; upstream-first policy (L57-64) | **partial** | `upstream/pins.yaml`, `upstream/compatibility.json`, and `.github/workflows/upstream-watch.yml` exist; no safe-output authority in `src/change_harness/hosts/gh_aw.py`; no PR-Agent adapter found; fixtures/canary are partial. |
| C11 M6: public docs/demo/conformance; zeren/doc-harness cutover complete; metrics; no GitLab/Gerrit; no deploy/release automation (L66-72) | **contradicted / partially stale** | LegacyPilot is enforce R0 with a required verdict (PR #307 merged with `change-harness/verdict` SUCCESS); doc-harness is shadow R1, so "cutover complete" is not true for both. GitLab/Gerrit adapters exist (`src/change_harness/hosts/gitlab.py`, `gerrit.py`, `gitlab_forge.py`); release/native/container/platform workflows exist. "No GitLab/Gerrit implementation" and "no deploy/release automation" are false as written. |
| C12 Post-v0.1: GitLab/Gerrit adapter implementation; root repo; Postgres/Tessera; hosted control plane; conformance (L74-81) | **stale/understated** | GitLab and Gerrit adapters already exist (392/358/232 lines) and the GitLab self-hosted runbook exists; hosted control plane is target/experimental; Postgres/Tessera and conformance remain target. |
| C13 v0.1 target: R0-only now, gated R0-R3 target (L7, L11, L45) | **needs owner decision; prior R3-first-only reading superseded** | #807 changed ADR 0042 to allow a truthful consumer R2 Phase B track while keeping a real R3 change as the release-freeze condition. Do not repeat the base report's "R3-first-only" conflict as if R2 were still forbidden; the remaining conflict is the roadmap's pilot identity (zeren/doc-harness vs PPTForge). |
| C14 "No GitLab/Gerrit implementation" / "no deploy/release automation" (L71-72) and the post-v0.1 list | **contradicted** | Same code/workflow evidence as C11/C12. The page should say "no additional provider implementation in v0.1" or equivalent, not "none". |

### Correction to base-report conclusions

- The base report's **C11 "zeren/doc-harness cutover is not done"** is now only
  partly true. LegacyPilot is live enforce R0 with a required verdict and a merged PR
  that passed the verdict (#307, 2026-12-09T13:21:26Z). doc-harness is an active
  R1 shadow, not an enforce cutover. The correct finding is "LegacyPilot adopted at
  R0; doc-harness shadow-only; neither is L5".
- The base report's **C03/C04/C08 central contradiction** is real but has
  reversed direction: the header's "historical/parallel" label is now the stale
  part, while the zeren milestone is partly implemented. The page needs a
  two-track rewrite, not a simple "old plan vs new plan" correction.
- The base report's **C13** reliance on "ADR 0042 R3-first" is superseded by the
  2026-12-10 owner clarification in #807 (R2 Phase B consumer track). The
  roadmap still needs an owner decision on pilot identity and milestone shape,
  but not on whether R2 is permitted.
- **M0** is clean at HEAD: the base `root/gates.lock` conflict-marker defect is
  fixed and the trust-policy self-check passes.
- **M3's `change-policy.yml`** is stale: neither live consumer repo uses that
  file; they use verification profiles and policy overlays.
- **WorkBuddy**: the roadmap still lists Workbuddy as a default seat, but #812
  labels the bridge a community/unsupported example and keeps it out of the
  product acceptance/release artifact. Owner decision required.

**Disposition:** `redesign` (two explicit tracks: current/adopted R0 and
PPTForge/final-state target; update M3/M6/C12/C14 and WorkBuddy). Owner
decisions: LegacyPilot/doc-harness classification, PPTForge-vs-adopter framing, and
the WorkBuddy default seat. No source page or live setting was modified.

### Broken links

- This page has no Markdown links and no broken links.
- Repo-level docs-layout check currently fails on
  `examples/community/workbuddy/README.md` (two relative links after the #812
  move), not on this page. Details in `../sync/2026-12-10T1600.md`.
