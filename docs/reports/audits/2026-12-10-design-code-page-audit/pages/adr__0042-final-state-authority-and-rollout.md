# Page audit: docs/adr/0042-final-state-authority-and-rollout.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Accepted owner direction; implementation `none`; current v0.1 is ADR 0040)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct but internally mixed**. The page says `Accepted (owner
direction), **Target**` (L3), and the index records ADR 0042 Accepted /
implementation `none` / scope `target` (`docs/adr/status.json:422-435`;
`docs/adr/README.md:68`). It also says ADR 0040 is the current v0.1 authority
until cutover (L41-47). The target label is correct. However, the Context
blockers use present-tense claims about current service code that the page's own
implementation note has already superseded, and the "18 pinned service files"
count is stale.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Accepted (owner direction), **Target**, 2026-12-09." (L3) | status | target | `docs/adr/0042-final-state-authority-and-rollout.md:3`; `docs/adr/status.json:422-435`; `docs/adr/README.md:19-20,68`. | verified | Correct target label; implementation remains none. |
| C02 | Amends ADR 0041, 0040, 0038, 0037; related ADR 0043, 0044, 0045, #672, ADR 0036 (L4-7). | relationship | target | Page L4-7; `docs/adr/status.json:430-435` records the four `amends` links; ADR 0041/0040/0038/0037 exist with the stated statuses. | verified | Relations are consistent. |
| C03 | Implementation note: the App-JWT/installation-token path is split into `services/signer`; the control plane receives only short-lived installation tokens; `services/publisher`/`services/merger` are separate verification/host interfaces (L8-11). | current-state/architecture | current | `services/signer/README.md:1-15`; `services/control-plane/README.md:25-28,89,132`; `services/control-plane/src/control_plane/__init__.py:5-7`; `services/publisher/src/publisher/__init__.py:1-8`; `services/merger/` exists at base. | verified | Accurate implementation note. |
| C04 | The corpus contains three authority statements: ADR 0040 (Accepted) says v0.1 is no-root and the control plane quarantined; ADR 0038 (Experimental) keeps the service skeleton; ADR 0041 (Accepted target) keeps the full control plane as a separate package/runtime target and sets PPTForge to final R3 while saying it cannot enforce R3 yet (L18-25). | problem/authority | current | `docs/adr/status.json` base: 0040 Accepted/current (366-401), 0038 Experimental/current (345-354), 0041 Accepted/target (404-421); ADR 0040/0038/0041 bodies. | verified | The three-authority problem is real. |
| C05 | Four blockers: (1) App private key is app-global, not per-installation; (2) "`services/control-plane` already signs App JWTs, mints installation tokens, has OAuth/session/CSRF code, and publishes; 'implementation: none' is false"; (3) the current control plane is single-tenant and has no verified permit/evidence publisher; (4) deleting/extracting "the 18 pinned service files" is a C0 lock change with no active root and #672 not applied (L27-37). | problem/dependency | current | (1) external GitHub App model; not testable here. (2) **stale**: the split note (C03) and base code show signer, not control-plane, signs App JWTs (`services/signer/README.md:1-15`); control-plane has OAuth/session/CSRF and publication clients. (3) **partly stale**: `services/publisher` verifies gate-signed evidence/permit (`publisher/__init__.py:1-8,248-305`), but live wiring and multi-tenant service remain absent (`docs/program-status.md:22-28`). (4) **count stale**: 52 control-plane paths are pinned in `scripts/check_trust_policy.py:143-205` (33 under `src/`), not 18. No active root signer and #672 not applied are true (`docs/program-status.md:7-10`; `docs/operations/r1/r1-readiness.md:42`). | contradicted | The blockers are the weakest part of the page: #2 is superseded by the split, #3 should say "not wired/live" rather than "no publisher", and #4's 18-file count is wrong. This violates the ADR's own truth rule (C11). |
| C06 | Decision 1: one current authority (ADR 0040; 0038 experimental; 0037 time-boxed) and one target authority (0042/0041/0043/0044); at cutover 0040/0038/0037 become historical/superseded; no document may claim both at once (L41-47). | authority | target | Page L41-47; `docs/adr/README.md:9-20`; base statuses agree. | verified | Decision is coherent; the roadmap still claims both current v0.1 and final target in ways that conflict (see `roadmap` page). |
| C07 | Final authority layers: the gate (verify/admission/permit/receipt/root) remains hermetic/offline and never imports the service package; the hosted control plane is an optional publisher/UX service package/runtime target; Managed App identities never hold root/reviewer keys; #672 is a hard acceptance gate (L48-54). | authority/security | target | Page L48-54; base gate modules are separate from `services/`; `services/control-plane/README.md:4,236` says single-tenant/not production; #672 not applied (`docs/program-status.md:7-10`). | verified | Correct target boundary; no live service authority. |
| C08 | Root: final state requires an active offline root (or external signer) per deployment; root signs policy/grants/approvals locally; no managed/service/OS-keychain root; ADR 0010 stays Withdrawn; 0028/0029/0031/0033/0034 stay deferred for v1; root loss is re-onboard, not auto-recovery; 0035 stays rejected (L55-59). | authority | target | Page L55-59; base statuses: 0010 Withdrawn (117-119), 0028/29/31/33/34 Deferred (238-250,268-305), 0035 Rejected (310-316); current root is solo 1-of-1 with offline key (`root/trustees.yaml:2-3,7`). | verified | Correct target; root is not active for CI/C0. |
| C09 | Rollout: final policy/profile is the target; PPTForge's first live PR runs final policy at R3; R0/R1/R2 are risk classes and later canaries, not rollout gates; "no shadow" means no advisory product phase, sandbox rehearsal twice; owner accepts R3-first risk; rollback/break-glass rehearsed before the live PR; R0-first requires a new ADR (L60-65). | rollout | target | Page L60-65; PPTForge pilot is not live and repeats R3-first (`docs/operations/pilots/pptforge-pilot.md:3-10,22-23,64-70`); ADR 0041 says the same. | verified | Target is clear; the roadmap still describes a zeren/doc-harness v0.1 pilot (contradiction). |
| C10 | C0/pins: archiving or replacing the service skeleton is a pin-coupled C0 change; it requires the root-backed path and must not silently extend the no-root exception (L66-68). | authority | target | Page L66-68; service files are pinned in `scripts/check_trust_policy.py:143-205`; `root/gates.lock` is the pin input. | verified | The count "18" in C05 is stale; the principle is sound. |
| C11 | Truth rule: a present-tense claim in an ADR/design doc must be backed by implementation or a signed gate artifact; "planned", "target", and "current" must be labeled as such (L69-71). | documentation rule | target | Page L69-71; the ADR's own Context violates this for C05 #2/#3/#4. | verified | The rule is right; the page should apply it to its own blockers. |
| C12 | Consequences: final-state design can be completed now, but production credentials, consumer traffic, Remote UI traffic, and PPTForge live R3 wait for the gates; R3-first is accepted; ADR 0041 no longer read as already running; v0.1 0040/0037/0038 current until cutover; corpus has a clear split; service package/runtime stays in this repository (L75-84). | consequence | target | Page L75-84; `docs/program-status.md:16-31` says the target is not live and lists remaining service items; PPTForge pilot is not live. | verified | Honest gating; no live claim. |
| C13 | Alternatives rejected: keep 0040/0041 both current (two authorities); treat 0041 as live; split the service into its own Git repository; delete the skeleton now; R0-first canary (L88-97). | alternatives | target | Page L88-97; the alternatives are reasoned and consistent with the decisions. | verified | Alternatives are adequate; one could add "keep the service but keep it out of the product build" as a rejected option. |
| C14 | Review record: five roles reviewed the final-state direction; the owner revision resolves current/target ambiguity, retains R3-first, corrects App-key/rollout claims, and defines gates; service package/runtime and App custody are in ADR 0043/0044 (L101-104). | review/status | target | Page L101-104; no separate review artifact was found; ADR status remains Accepted/target; 0043/0044 are Accepted/none. | verified | Self-contained record; no independent review evidence. |

## Findings

- The authority reconciliation is sound and is the most valuable part of the
  page: one current authority (ADR 0040), one target (0041-0044), and an
  explicit cutover rule. This resolves the three-authority ambiguity described
  in the Context.
- C05 is materially stale. The page's own implementation note says the App-JWT
  path moved to `services/signer`; the base code confirms the control plane
  holds no App private key and signs no App JWT. The claim that the control plane
  "already signs App JWTs" is therefore present-tense false. The publisher is a
  separate verified interface, so "no verified permit/evidence publisher" is
  also incomplete; the accurate remaining gap is live wiring/multi-tenancy.
  The "18 pinned service files" count is false: base has 52 control-plane
  paths (33 under `src/`) and 52 control-plane pins (plus
  signer/publisher/merger/templates).
- The page's own truth rule (C11) is violated by C05. This is a documentation
  repair, not a reason to reject the target authority.
- The "no active root key" premise is true in the sense that no usable root
  signer is available in CI and the private key is offline; the repository does
  contain a public root, signed trust policy, and 1-of-1 trustee record
  (`root/trustees.yaml:2-3`; `root/trust-policy.bundle`). The wording should
  distinguish "root artifacts exist" from "an active signer is available".
- C0/pin readiness is weaker than the page assumes: the base `root/gates.lock`
  contains committed conflict markers and is invalid YAML
  (`git show 2420fd8:root/gates.lock:35-41`). That undermines the "C0 lock
  change" path and the #672 gate until repaired.
- Target claims correctly not implemented: final multi-tenant service, Managed
  App HSM/KMS custody, live publisher/merger wiring, PPTForge R3, root ceremony,
  and cutover. These are target, not stale.
- Cross-page contradiction: the roadmap still makes zeren/doc-harness the v0.1
  pilot/cutover and says "no GitLab/Gerrit implementation" and "no deploy/release
  automation" (`docs/roadmap.md:11,40-47,66-72`), which conflicts with ADR 0042's
  PPTForge R3-first target and the implemented adapters/release workflows.

## Dependencies and blockers

- Root ceremony and an active offline signer; #672's verdict/root-approval check
  is not required and an `always` bypass remains (`docs/program-status.md:7-10`;
  `docs/operations/r1/r1-readiness.md:42`).
- Repair of `root/gates.lock` (base conflict markers at lines 35-41) before it
  can serve as the C0 pin input.
- ADR 0043/0044 service contract and Managed App custody; the base service is a
  single-tenant experimental preview with no multi-tenant/HA/HSM/live
  publisher/merger wiring (`docs/program-status.md:22-28`;
  `services/control-plane/README.md:4,94,236`).
- A corrected service-file count and a current-state rewrite of the four
  blockers; otherwise the ADR's own truth rule is not met.
- PPTForge pilot preconditions (per-deployment root, two Apps, required checks,
  sandbox rehearsal, rollback/break-glass) and the first live R3 PR.
- Roadmap/ADR README reconciliation so no page claims current and target at
  once (the rule in C06).
- `#672` is closed but not applied; it remains a hard acceptance gate, not an
  implementation.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Three authority statements, an app-global key premise, a real service skeleton, and a C0 pin deadlock are concrete problems. |
| Authority/security fit | strong | One current/one target, hermetic gate, offline root, App/gate separation, and #672 as a hard gate are the right shape. |
| Advancedness | adequate | The authority reconciliation and truth rule are strong; the technical content is mostly direction and gate definitions, not new mechanism. |
| Dependency readiness | weak | No active root signer, #672 not applied, C0 lock malformed, service target not multi-tenant, and the service count/blocker facts are stale. |
| Operability | weak | The final state is not runnable; cutover, service security gates, and PPTForge activation remain open. |
| Alternatives | strong | Five alternatives are rejected with reasons, including the tempting "both are current" and "R0-first" options. |
| Cost/benefit | moderate | The clarity benefit is high; the implementation cost is a hosted service, root lifecycle, Managed App custody, and a cutover. The target is not v0.1. |

## Proposed disposition

- `recommendation`: **implement-later** (keep the Accepted target; repair the
  stale current-state facts now; implement the final state only after the root,
  #672, C0 lock, service security, and pilot gates).
- `drift_type`: `valid-unimplemented` target plus `sync-drift` in the Context
  (service signing/publisher claims and the 18-file count).
- `repair_target`: both (doc: correct C05/C10 counts and current-state wording;
  implementation: root/#672, C0 lock, service target, pilot gates).
- `owner_decision`: yes (accept/retain the target, root ceremony, #672,
  service security gates, Managed App custody, and PPTForge cutover).
- Prerequisites: (a) correct the service-file count and rewrite blockers #2/#3
  to the post-split state; (b) complete the root ceremony and #672; (c) repair
  `root/gates.lock` and apply the C0 path; (d) complete ADR 0043/0044 service
  security gates and live publisher/merger wiring; (e) satisfy the PPTForge
  pilot preconditions and the R3 sandbox/rollback rehearsal; (f) reconcile the
  roadmap and ADR README with the current/target split.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-02.
- **Pages/claims**: `adr/0042` C03-C12; related `adr/0040`, `0041`, `0043`,
  `0044`, `operations/pilots/pptforge-pilot`, `roadmap`, and existing
  `AR-13` (control-plane quarantine/file count).
- **Decision requested**: Keep ADR 0042 as the single target authority and
  repair its current-state facts, or narrow/replace it because the target
  service/root/rollout is not ready?
- **Options**:
  - A. Keep the target; correct the four blockers (split signer, separate
    publisher, actual 52-file count, root/#672 status) and implement after the
    gates.
  - B. Keep the target but defer the rollout section; make R3-first a separate
    owner decision tied to the PPTForge pilot.
  - C. Revert to a narrower target (no hosted service in the product build) and
    keep only the hermetic gate target; rejected by owner direction.
- **Evidence**: Accepted/target status; current v0.1 ADR 0040; split signer and
  publisher code; 52 pinned service files; no active root signer; #672 not
  applied; malformed base `gates.lock`; PPTForge not live; roadmap conflicts.
- **Recommendation (proposed)**: A. Keep the authority split and R3-first
  target; repair the stale current-state claims now; do not claim cutover or
  production readiness until the root, #672, C0 lock, service security, and
  pilot gates are evidenced.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  root, #672, service target, and PPTForge activation.

---

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(prior audit base `2420fd8`). Read the current page, ADR 0041/0005, `status.json`,
the Phase B kit/examples, `ch policy calibrate`, publisher/signer code, and live
`gh api` state. No source, design, root, workflow, or other page was modified;
only this addendum was appended.

### Claim status

| ID | Prior status | Current status | Evidence | Remaining gap |
|---|---|---|---|---|
| C01 | verified | fixed | `docs/adr/0042-final-state-authority-and-rollout.md:3-5` adds the 2026-12-10 clarification; `docs/adr/status.json` 0042 note and `docs/adr/README.md:68` match; still Accepted/target/implementation `none`. | None in the status label. |
| C02 | verified | verified unchanged; new metadata gap | `:6-7` still lists `0041/0040/0038/0037` under `Amends`. | It still omits `0005`, although `docs/adr/0005-human-minimal-operating-policy.md:41` says 0042 amends it; `0005.amended_by` also omits 0042. The relation is one-way. |
| C03 | verified | verified unchanged | The App-JWT/installation-token split into `services/signer` and the separate publisher/merger interfaces are unchanged. | None. |
| C04 | verified | verified unchanged | The three authority statements remain (ADR 0040 current; ADR 0038 experimental; ADR 0041 target); context `:17-31` now includes the product-R3/consumer-R2 clarification. | The three-statement problem is still real. |
| C05 | contradicted | still open (main finding) | `:26` and `:41` still say "18-file"/"18 pinned" service skeleton. Current `services/control-plane` has 53 files (49 `.py`, 33 under `src/`), and `scripts/check_trust_policy.py:143-199` pins 53 paths (33 under `src/`); the base had 52 files/33 src. `:37` still says `services/control-plane` "already signs App JWTs"; current code puts App JWT signing in `services/signer/src/signer/__init__.py:4-5` and the control plane explicitly never signs one (`services/control-plane/src/control_plane/signer_client/client.py:3-4`). `:39-40` still says "no verified permit/evidence publisher"; `services/publisher/src/publisher/__init__.py:24,256` verifies publisher input. | Rewrite blockers #2/#3 to the post-split state and correct the file/pin count; "no active root key / #672 not applied" remains true. |
| C06 | verified | verified decision; cross-page conflict open | Decision 1 (`:46-52`) is unchanged and coherent. | `docs/roadmap.md:11,40-47,66-72` still names zeren/doc-harness milestones, "no GitLab/Gerrit implementation", and "no deploy/release automation", conflicting with the ADR 0042 target and the implemented adapters/release workflows. |
| C07 | verified | verified unchanged (target) | Gate modules remain separate from `services/`; no live service authority. | None beyond the target boundary. |
| C08 | verified | verified unchanged (target) | Root decisions `:60-64` are unchanged; ADR 0010 Withdrawn and 0028/0029/0031/0033/0034 Deferred statuses still hold. | Root is not active for CI/C0. |
| C09 | verified | fixed by rewrite | `:65-79` now separates product R3 capability from consumer policy: PPTForge may deploy Phase B at an R2 ceiling, `ch policy calibrate` previews the overlay plan, the R2 deployment is not R3 evidence, and the release freeze is unchanged. Verified by `src/change_harness/cli/main.py:2162-2353`, `src/change_harness/policy/calibration.py:51,158` (only profile/risk_overrides/demotions; preview default), `examples/pptforge/phase-b/consumer.policy.json:6`, `examples/pptforge/profiles/r2.json:71`, `docs/operations/release-channels.md:7-18`, and `tests/contract/docs/test_pptforge_policy_reconciliation.py:64-123`. | "A consumer with a real R3 change ... does not lower the ceiling to avoid R3" is policy only; no technical enforcement was found. |
| C10 | verified | verified; dependency fixed; count stale | The pin principle is unchanged. `root/gates.lock` now parses and has no conflict markers at origin/main; the base had conflict markers at lines 35-41 and they were removed in the post-base lock work. | The "18" count in C05 is still stale; 53 paths are pinned now. |
| C11 | verified | verified rule; still violated by C05 | Truth rule `:83-86` is unchanged. | The page's own C05 blockers remain present-tense false. |
| C12 | verified | fixed | Consequences `:87-100` now include the R2 consumer-policy split and keep the release condition; they match `docs/program-status.md:23-30` and release-channels. | Production credentials/traffic and a real PPTForge R3 change remain gated. |
| C13 | verified | fixed | Alternatives `:102-117` add "Remove R3 from the product" and restate the updated R0-first rejection; they match the new decision. | None. |
| C14 | verified | fixed | Review record `:119-126` is updated for the 2026-12-10 clarification. | No separate independent review/owner artifact was found; the record is self-contained. |

### Fixed claims

- C01/C09/C12/C13/C14 are fixed by the #807 rewrite: R3-first is no longer the
  mandatory rollout; R3 is a product capability, a truthful consumer may deploy
  at an R2 ceiling, and the release freeze remains until a real PPTForge R3
  change is live.
- The prior `root/gates.lock` conflict-marker dependency is fixed at
  origin/main; the lock parses and has no conflict markers.
- #672/ruleset remains unchanged: live ruleset 27826412 still requires only
  `test`, `test-311`, `ledger-integrity` with an `always` bypass; #672 is CLOSED.

### Remaining contradictions

- C05 is still the main contradiction: the page's own truth rule (C11) is
  violated by the stale 18-file count and the pre-split App-JWT/publisher
  claims. The count has widened from 52 files/pins at base to 53 now.
- C06's roadmap conflict remains; `docs/roadmap.md` was not updated in this
  range.
- C02's amendment relation is one-way: 0005 says 0042 amends it, but 0042 does
  not claim 0005 and `status.json`/README do not record it.
- C09's new consumer-policy claim is internally consistent, but the
  "do not lower the ceiling to avoid R3" rule has no technical enforcement.

### New claims needing audit

- The 2026-12-10 owner clarification is a new authority claim. It is verified
  across ADR 0041/0042, `status.json`, the ADR README, program status, release
  channels, the pilot page, the Phase B examples, and the contract test; there
  is no separate dated owner artifact beyond those edits.
- `ch policy calibrate` previews the consumer overlay plan: verified in
  `src/change_harness/cli/main.py:2162-2353` and
  `src/change_harness/policy/calibration.py:51,158`; it writes only
  profile/risk_overrides/demotions and leaves `default_risk` at C0.
- The Phase B R2 ceiling is verified by `examples/pptforge/phase-b/consumer.policy.json:6`
  and `examples/pptforge/profiles/r2.json:71`; it makes no R3 claim.
- "Release freeze unchanged" is verified by `docs/operations/release-channels.md:7-18`
  and `docs/program-status.md:23-30`; the `v0.1.0.dev0` prerelease is recorded as
  an exception, not a freeze lift.
- "A consumer with a real R3 change runs it under R3 policy and does not lower
  the ceiling" is a policy statement with no mechanical check; audit should
  confirm it is a review/root-policy obligation rather than an enforced control.
