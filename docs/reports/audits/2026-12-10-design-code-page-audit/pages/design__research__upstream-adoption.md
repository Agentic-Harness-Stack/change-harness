# Page audit: docs/design/research/upstream-adoption.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target design (header: "Target design, not current enforcement"; body mixes current-state snapshots)
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: **mixed**. The header says "Target design, not current enforcement.
The target sections supersede the earlier current-state framing; see ADR
0040/0041-0045" (L3). But the body repeatedly states current facts in present
tense, and §17 is a later 2026-12-07 update that contradicts §1/§2/§3/§5/§7.5.
The page is a research design with three generations of state in one file: the
original 2026-11-23 snapshot, the 2026-12-07 registry update, and the target
architecture. It needs a single current/target split.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Target design, not current enforcement. The target sections supersede the earlier current-state framing; see ADR 0040/0041-0045." (L3) | status/labeling | target | `docs/design/research/upstream-adoption.md:3`; `docs/adr/0040-v0-1-authority-decisions.md:1-7`; `docs/adr/status.json` 0041-0045 target. | verified | The header is correct, but the body does not consistently follow it; see C03, C13. |
| C02 | "`upstream/upstream_check.py` 在 CI 中校验 pins（schema、status 字段、digest、license、owner、expiry、fallback），`spec/upstream/schema.json` 是契约" (L6) | tooling | current | `upstream/upstream_check.py:1-120`; `spec/upstream/schema.json`; `.github/workflows/ci.yml:62` (`python3 upstream/upstream_check.py`); `Makefile:48`. | verified | The checker is live in CI. "fallback" is a target field the checker accepts but does not require for production; see C09. |
| C03 | "`upstream/pins.yaml` 全部 pending；没有 compatibility/conformance/SBOM/license；没有 adapter/ports；`upstream/**` 是 C0 ... roadmap 把 upstream 放在 M5，plan 没有节点." (L48-53; also §3 L201) | current state | current | `upstream/pins.yaml` has 15 active pins (2 production, 13 experimental); `upstream/compatibility.json` records all 15; CI runs the checker; §17 says fake pins removed. The old "5 pending / no CI" snapshot is contradicted by the same page's §17 and the data. | contradicted | Stale 2026-11-23 snapshot. §1/§3 were not updated after the 2026-12-07 registry work. |
| C04 | "`upstream/pins.yaml`、`root/gates.lock` 属于 C0 ... 不能把 `upstream/pins.yaml` 整体降级为 R2/R3；这本身是 C0 变更." (L25, L75-93, L441-451) | authority | target/current | `docs/adr/0036-minimal-c0-trust-base.md:105-107` says `upstream/**` is **not** C0 by classification, R2/R3; `docs/adr/0040-v0-1-authority-decisions.md:40-46` C0 is exactly `root/**`, `spec/**`, `.github/workflows/**`; `policies/change-harness.policy.json:163` classifies `upstream/**` as R2; `upstream/README.md:29` says pins/compatibility are R2 data today, C0 only by composition if a pinned file/lock moves. | contradicted | This is the most serious design conflict. The page argues for a C0 classification the current authority explicitly rejects. It is not a doc typo; it needs an owner/ADR decision. |
| C05 | "常规 upstream bump 如果要少人工，应走 **root-signed standing grant + reviewer quorum**，不是改 C0 分类；gate-critical upstream 仍是 C0-critical." (L88-93) | authority/process | target | `src/change_harness/root/grants.py:174-270`; `src/change_harness/verification/verify.py:1777-1846`; `docs/design/admission/c0-standing-grants.md:1-59` (engine exists, live path absent). | not-applicable | Target path is coherent, but no live standing grant exists and no shipped policy declares `c0_delegation`. |
| C06 | Risk routing table: R0 0 reviewers, R1 1 + hidden, R2/R3 2 seats, C0-scoped 2 seats + grant, C0-critical per-change root; author is not an admission input. (L95-116) | authority/policy | target/current | `src/change_harness/policy/roles.py:119-167`; `src/change_harness/verification/admission.py:25-26,365-459`; `docs/design/admission/role-contract.md`; ADR 0009/0010. | verified | Routing primitives match, but the live reference ceiling is R0 and C0-scoped is not a live class. |
| C07 | Runtime evidence must come from a main-controlled runner; PR-side adapters produce raw input only; `EvidencePort` must support raw/provenance/verified. (L118-131) | evidence | target | `docs/design/architecture/runtime-contract.md:5-22`; `.github/workflows/verdict.yml` main-controlled path; `src/change_harness/verification/runtime.py`; no `EvidencePort` module exists. | verified | The main-controlled evidence principle is real; the three-state EvidencePort is target. |
| C08 | v0.1 active subset is cosign + GitHub API/check-run; OPA/in-toto are M1/M2 targets; gh-aw/PR-Agent/GitLab/Tessera/agent adapters are post-v0.1 and not gate. (L179-193, L251-265) | scope | target/current | Actual registry has 13 experimental evidence/CI pins (OPA, Syft, OSV, Conftest, in-toto, actionlint, gitleaks, zizmor, attest, Scorecard, harden-runner, CTRF) plus 2 production; `upstream/compatibility.json` marks OPA `shadow-only`, in-toto `format-only`; §17 says P0/P1. | contradicted | Gate authority is still narrow (OPA/in-toto are not authorities), but the page's "v0.1 active subset" understates the actual registry/CI scope. Reconcile "gate-active" vs "repo-active". |
| C09 | Target pins require `version/ref/commit/digest/license/owner/last_verified/expires/conformance/fallback/exit`; every EvidenceBundle/MergePermit records actual upstream versions. (L322-359) | registry/schema | target | `spec/upstream/schema.json` allows `sbom`, `conformance`, `fallback`, `exit`; `upstream/upstream_check.py` requires production provenance but not these four. All 15 pins are missing `sbom`, `conformance`, `fallback`, and `exit`; no EvidenceBundle/MergePermit records upstream versions. | not-applicable | Target only. The checker enforces a subset; conformance/fallback/exit/SBOM-per-pin are not implemented. |
| C10 | v0.1 compatibility is a single tested tuple, not a matrix; extend later. (L361-379) | compatibility | target | `upstream/compatibility.json` exists with one `v0.1` tuple and scoped entries for all active pins. | verified | The single-tuple design is implemented. |
| C11 | New targets `make upstream-check`, `make upstream-conformance`, `make upstream-sbom`; CI runs check + conformance + SBOM. (L393-410) | CI/tooling | target | `Makefile:48` has `upstream-check` only; `.github/workflows/ci.yml:62` runs the checker; `tools/supply_chain_audit.py` runs SBOM/CVE in CI (`ci.yml:531`) but there is no `upstream-conformance` or `upstream-sbom` target. | not-applicable | Target only. The check is live; conformance/SBOM make targets are not. |
| C12 | "`root/gates.lock` 目前只 pin `verify.py`; 扩展为全部 gate scripts/workflows，或 pin verifier container digest." (L412-417) | trusted-path pin | current/target | `root/gates.lock:14-18` pins the verifier; `:34-38` also has `gate_scripts_digest`/`gate_workflows_digest`, and the file currently contains committed conflict markers, so it is invalid YAML (known P0 in the audit index). | contradicted | "Only pin verify.py" is stale. The lock pins digests too, but is broken and not a valid authority document at base. |
| C13 | "`docs/plan.json` 没有 upstream 节点；H1 exit 也没有 upstream"; roadmap puts upstream at M5. (L167-177; §3 L201) | roadmap/plan | current | `docs/plan.json:196-210` has U0 (registry truth), U1 (OPA parity), U2 (SBOM/CVE/VEX); `docs/roadmap.md:51-63` lists upstream pins/compatibility and upstream-watch. | contradicted | Stale planning snapshot. Phase 0 was partly front-loaded; the page did not update §2.6/§3. |
| C14 | §17 update: registry now has 2 production + 13 experimental pins; fake gh-aw/in-toto/OPA/merge-queue pins removed; CI validates schema/pending/digest/license/owner/expiry; OPA/in-toto are not gate authority; mutable action tags replaced; cosign 3.1.6; SBOM/CVE/licenses, Scorecard, attestations, merge_group exact-tree, upstream-watch, OPA shadow parity. (L660-672) | current update | current | `upstream/pins.yaml` (15 active); `upstream/compatibility.json`; `.github/workflows/ci.yml:62,531`; `.github/workflows/upstream-watch.yml`; `policies/parity/README.md`; `.github/workflows/change-harness-merge-group.yml`. | verified | This is the most accurate current snapshot. Merge-group required-check remains missing; §17 says so. |
| C15 | "恢复 R1-R3 的前置条件: role-contract routing + attestation/quorum; main-controlled independent test evidence; exact-tree prevention; C0/standing grant wiring; upstream registry/conformance/SBOM green; secrets P0 closed." (L491-502) | readiness | target | `docs/operations/r1/r1-readiness.md:19-42`; `docs/design/admission/c0-standing-grants.md:59`; merge-group required-check/auto-revert missing; secrets boundary is partly done; R1 blocked. | not-applicable | Target readiness list is accurate; none of the six conditions is fully live. |

## Findings

- The core design is strong: registry before dependency, seam before
  integration, trusted vs untrusted path, pin-don't-float, narrow v0.1, no fork
  by default, agent-maintained but root-constitutional, and no claim without
  implementation. The Phase 0 registry/checker/compatibility work is real and
  materially useful.
- The page is not one coherent current/target document. §1 and §3 still describe
  the 2026-11-23 "5 pending pins, no CI, fake merge-queue pin" state; §17
  describes the 2026-12-07 state (15 active pins, checker in CI, fake pins
  removed). The header says target, but the stale sections read as current.
  This is exactly the "target page is not compared as implemented" trap: the
  stale current snapshot must not be read as a target implementation claim.
- C04 is a real authority conflict, not a wording issue. The page says
  `upstream/pins.yaml` is C0 and must not be downgraded; ADR 0036/0040, the
  policy, and `upstream/README.md` say `upstream/**` is R2 data today, with C0
  only by composition when a pinned file/lock moves. The target could choose to
  promote pin data to C0, but that requires an explicit ADR/policy decision and
  would change the root's review surface. The page cannot simply assert it.
- The registry is live but not the target registry. All 15 pins lack `sbom`,
  `conformance`, `fallback`, and `exit`; the checker enforces production
  provenance but not those four. Production cosign has a digest/license/owner/
  expiry; the target conformance/fallback/exit discipline is not there.
- `root/gates.lock` is broken at base: it contains committed conflict markers
  and is invalid YAML. The page's "only pin verify.py" statement is also stale
  (the lock has gate-script/workflow digests). The audit index records this as a
  P0 line-based-pin finding. Any target claim about trusted-path pin completeness
  is blocked by the lock repair.
- Merge-group exact-tree workflow exists, but the ruleset does not require it
  and there is no post-merge auto-revert. The page correctly says required-check
  is missing in §17; §6/§7 still present candidate-tree recheck as a target.
- OPA and in-toto are treated honestly: OPA is `shadow-only`, in-toto is
  `format-only`, and the Python classifier remains the authority. The page does
  not falsely claim OPA/DSSE authority. That is good.
- The phase/roadmap statements are stale. `docs/plan.json` now has U0/U1/U2
  planned nodes, and the roadmap lists upstream pins/compatibility and
  upstream-watch. The page's "plan has no node" is no longer true.
- Target claims correctly not implemented: conformance/fallback/exit per pin,
  `make upstream-conformance`/`upstream-sbom`, verifier-container pin, full
  exact-tree required check/auto-revert, live standing grant, secrets P0 closure,
  and OPA/DSSE authority.
- The page is valuable as a research record. It should be repaired/split, not
  archived wholesale.

## Dependencies and blockers

- Owner/ADR decision on C0 classification of `upstream/pins.yaml`; current
  authority says R2 data, C0 by composition. Do not change the policy in this
  audit.
- `root/gates.lock` conflict-marker repair (P0) and a complete trusted-path pin
  policy; the lock is invalid YAML at base.
- #672/ruleset and merge-group required check + post-merge auto-revert.
- Live root-signed standing grant and `c0_delegation` policy for agent-maintained
  upstream bumps.
- Secrets P0: repository-scoped Actions secrets must move to protected
  environment/external signer before untrusted agents run PR workflows.
- OPA authority switch with signed bundle and rollback; DSSE/in-toto A2 C0
  decision; JUnit evidence binding.
- Conformance fixtures/tests and SBOM/retention per pin; fallback/exit and
  expiry drills.
- Plan/roadmap reconciliation and a current/target split in the page.
- Release freeze: no new release/tag from this work.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | Supply-chain absorption, pinning, conformance, and agent-maintained maintenance are real problems; the registry/checker work already reduces risk. |
| Authority/security fit | weak | The page asserts a C0 classification the current authority rejects, the live standing-grant path is absent, and secrets P0 is unresolved. The trusted-path lock is broken. |
| Advancedness | strong | Registry/seam/conformance/gate layering, model-provenance independence, and no-fork/exit rules are advanced and concrete. |
| Dependency readiness | weak | C0 decision, lock repair, standing grant, merge-group required check, OPA authority, DSSE decision, conformance, and secrets P0 are all missing. |
| Operability | adequate | The checker, compatibility tuple, CI wiring, upstream-watch, and SBOM/CVE tooling exist; the full conformance/SBOM make targets and drills do not. |
| Alternatives | adequate | Registry-before-dependency, seam-before-integration, no-fork, and narrow v0.1 are justified; the page does not seriously cost the C0 alternative it rejects. |
| Cost/benefit | moderate | Phase 0 is high-value and mostly done; the full target is a long M4/M5 program and the C0 conflict must be resolved before more automation. |

## Proposed disposition

- `recommendation`: **redesign** (repair the page into a current snapshot plus a
  target design, reconcile the C0 classification with ADR 0036/0040, and narrow
  the v0.1 scope claim; keep the core architecture and Phase 0 work).
- `drift_type`: `sync-drift` for the stale current-state sections; a target
  authority conflict for C04; `valid-unimplemented` for conformance/fallback/
  exit, CI targets, merge-group required check, and OPA/DSSE authority.
- `repair_target`: doc and policy/process; implementation only after the C0 and
  scope decisions.
- `owner_decision`: yes for C0 classification, agent-maintained pin authority,
  and any upstream maintenance grant.
- Prerequisites: (a) owner decides pins C0 vs R2 data and records the decision
  in an ADR/policy; (b) repair `root/gates.lock`; (c) split the page into
  current vs target and delete/annotate the stale 2026-11-23 snapshot; (d) make
  merge-group required and add auto-revert; (e) wire a live standing grant or
  keep manual root review; (f) close secrets P0; (g) decide OPA/DSSE authority;
  (h) add conformance/fallback/exit/SBOM fields and drills; (i) align plan/
  roadmap.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-06.
- **Pages/claims**: `design/research/upstream-adoption` C03-C05, C08-C09,
  C11-C14; related `adr/0036`, `adr/0040`, `adr/0002`, `upstream/README`,
  `operations/r1/r1-readiness`.
- **Decision requested**: Is `upstream/pins.yaml` C0 (page's target) or R2 data
  with C0-by-composition (current ADR 0036/0040)? And is the page's v0.1 scope
  the gate-active subset or the full experimental registry?
- **Options**:
  - A. Keep current classification (R2 data, lock-affecting change C0) and
    rewrite the page accordingly; implement conformance/SBOM/exit as R2 work.
  - B. Promote pin data to C0 by ADR/policy change, accepting a larger root
    review surface; implement the page's target registry as the authority.
  - C. Split: C0 for trusted-path/gate-critical pins, R2 for evidence-only
    experimental pins; update policy and the page together.
- **Evidence**: 15 active pins; 2 production/13 experimental; checker in CI;
  missing sbom/conformance/fallback/exit; invalid `gates.lock`; no live grant;
  merge-group required-check missing; OPA shadow/experimental; plan U0-U2 exists.
- **Recommendation (proposed)**: C or A, with the page split and C04 corrected;
  do not implement the C0 automation until the classification is decided.
- **Decision owner**: owner + architecture/security review; C0/pin policy
  requires owner sign-off.
