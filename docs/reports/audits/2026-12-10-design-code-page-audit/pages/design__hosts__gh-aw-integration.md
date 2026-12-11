# Page audit: docs/design/hosts/gh-aw-integration.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Phase 0 advisory scaffold; Phase 1+ target; ADR 0008 Proposed)
Audit state: design-judged
Doc reader: Kilo (batch4-target-4)
Code verifier: Kilo (same pass, read-only inspection at base; no tests executed)

Labeling: **correct but evidence is stale**. The page says "Target design
(Phase 0), not current enforcement" (L3) and "Proposed; ... Phase 0 scaffold
implemented; awaiting ADR + C0/root approval, not Phase 1" (L6). The Phase 0
artifacts exist, but the specific commit hashes, test counts, and "1195 tests
OK" line (L421-430) do not match the base repository. The target label is
correct; the evidence block needs correction.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Target design (Phase 0), not current enforcement." / "Status: Proposed; multi-role review complete; Phase 0 scaffold implemented; awaiting ADR + C0/root approval; not Phase 1." (L3-6) | status | target | Page L3-6; ADR 0008 Proposed/none (`docs/adr/status.json:95-100`); no gh-aw workflow is active in `.github/workflows/` at base; Phase 0 example/checker/tests exist. | verified | Correct target label; Phase 0 is scaffold only. |
| C02 | Adopt gh-aw as the GitHub agent-execution substrate, not the admission controller; gh-aw handles compile/lock, engine execution, read-only agent, sandbox, network allowlist, safe outputs, detection, MCP/gh-proxy, self-hosted runner; change-harness owns policy/evidence/attestation/quorum/permit/exact tree/ledger/root/required check/merge (L14-20). | authority/architecture | target | Page L14-20; ADR 0008 L23-30; design two-plane table (`gh-aw-integration.md:73-78`). | verified | Consistent with ADR 0008; no live authority. |
| C03 | The design changes gh-aw's post-v0.1/M5 positioning, C0, and deployment topology, so it needs an ADR + root/C0 approval; before approval only Phase 0 advisory is allowed and it does not participate in R1/quorum/merge (L20). | authority/gate | target | Page L20; ADR 0008 L39-47; upstream snapshot still says post-v0.1/M5 (`docs/design/research/upstream-adoption.md:261`); R1 is blocked (`docs/operations/r1/r1-readiness.md:18-20`). | verified | Correct gate; no approval exists. |
| C04 | Four-role review: Architect agree with changes; Security/Code Reviewer BLOCK as written; QA conditional; Repo Guardian block/request changes; overall REQUEST CHANGES; v2 fixed the signing, ports, safe-output, subject, C0/ADR/pin/negative issues; no re-review, so Phase 0 is advisory only (L35-43). | review/status | target | Page L35-43; ADR 0008 L66-73; no re-review artifact found. | verified | Correctly blocked; security objection remains. |
| C05 | Target architecture: PR-triggered keyless/read-only gh-aw reviewer → main-controlled attestation workflow (workflow_run, OIDC, protected environment, checkout base/main only) → change-harness evidence/quorum/permit/ledger → change-harness required check + merger (L47-71). | architecture | target | Page L47-71; design §2 diagram; no active `doc-harness-reviewer` or `gh-aw-attest` workflow in `.github/workflows/` at base; examples exist under `examples/gh-aw/`. | not-found | Target only; Phase 1 signer is a template. |
| C06 | Split ports: `AgentPort` (runtime manifest/model claim only), `ReviewerWorkflowPort` (offline compile/lock verification in trusted CI), `AttestationPort` (sign only in trusted signer; verify in change-harness); `AgentPort` has no compile/attest (L92-102). | architecture/ports | target | Page L92-102; no AgentPort/ReviewerWorkflowPort/AttestationPort implementation found in `src/change_harness`; the claim adapter only parses the artifact (`src/change_harness/hosts/gh_aw.py:1-15`). | not-found | Target only. |
| C07 | Provider-neutral workflow manifest: `workflow_id`, source/lock digests, engine name/version, model claim with source/verified, permissions, network/safe-output policy digests, trigger, and opaque `provider_ext` (L104-121). | schema | target | Page L104-121; no workflow manifest schema in `spec/` or implementation; the reviewer example is YAML at `examples/gh-aw/doc-harness-reviewer.md`. | not-found | Target only. |
| C08 | Reviewer workflow source is `.github/workflows/doc-harness-reviewer.md` (not `.github/aw/*.md`); agent job has `contents: read`, no secrets, no writes, `network.allowed: []`, `strict: true`, safe outputs only upload-artifact + advisory `create-check-run`, and no merge/create PR/push/APPROVE (L123-181). | workflow/security | target | Page L123-181; the example has the stated permissions/network/strict/safe outputs (`examples/gh-aw/doc-harness-reviewer.md:1-39`); the static checker returns `ok: true` on the example; no active copy exists in `.github/workflows/`. | verified | Example-level verification; the active consumer path is target. |
| C09 | Reviewer output schema `change-harness/gh-aw-reviewer-output/v1` requires schema/recommendation/findings/authorizes_merge, constrains findings, and says agent output is a claim, not evidence; subject is derived by the signer; findings digest is computed by the signer; recommendation is not merge authority (L184-234). | schema/authority | target | Page L184-234; schema exists at `spec/runtime/schemas/gh-aw-reviewer-output.schema.json`; claim adapter at `src/change_harness/hosts/gh_aw.py`; conformance fixtures under `spec/integrations/gh-aw/reviewer/`. | verified | Schema and adapter exist; no live signer/quorum. |
| C10 | Main-controlled attestation workflow: `.github/workflows/gh-aw-attest.yml` with `workflow_run`, `id-token: write`, `environment: admission`, base/default-branch checkout only, artifact download/schema validation, seat registry lookup, lock/run/head/tree checks, findings digest, protected environment/KMS/HSM/external signer, signed attestation, no merge/write/approve; one attestation per `(seat, subject, run_id)` (L236-286). | workflow/authority | target | Page L236-286; the template exists at `examples/gh-aw/gh-aw-attest.yml` and uses a template-only ephemeral test seed; no active `.github/workflows/gh-aw-attest.yml` at base. | not-found | Target only; template-only key handling must be replaced before activation. |
| C11 | Security model/trust boundary: PR code untrusted; gh-aw reviewer untrusted/read-only; artifact untrusted; signer trusted (main-controlled, protected env/KMS); gate trusted; root constitutional/offline. Required controls include no secrets/write, no `pull_request_target`, no PR checkout in signer, no merge/PR write/APPROVE, lock scanner, advisory check name, change-harness App-bound required check, minimal network, detection as gate input only, engine/model pinning, model provenance unknown → advisory, and fork PRs fail closed (L288-323). | security | target | Page L288-323; example/checker implement the static parts (`tools/gh_aw/check_workflow.py:19-57,95-103`); no live ruleset/signer; fork handling is target. | verified | Controls are coherent; only static/example evidence. |
| C12 | Quorum = N independent workflow runs/seats, each with its own attestation; R1 = one independent reviewer; change-harness orchestrates quorum; required check is a separate App-owned `change-harness/verdict`, not the gh-aw check-run; gh-aw detection/check-run/comment are UX/signals only (L324-330). | quorum/authority | target | Page L324-330; base required check is not live (#672; `docs/program-status.md:7-10`); no gh-aw quorum implementation. | not-found | Target only; R1 is blocked. |
| C13 | Upstream pin/C0: pin fields (id/repo/seam/kind/channel/status/version/ref/commit/digest/license/owner/last_verified/expires/SBOM/compatibility/conformance/fallback/exit); do not vendor/fork or use `gh extension install` as a pin; version >= 0.85.4 and not in a blocked range; monitor GHSA; MIT attribution/SBOM; `gh aw upgrade` is C0/root; C0 set includes workflow sources/locks, `.github/aw/**`, actions-lock, upstream pins/compatibility/SBOM, ADR 0008, and any permission/trigger/secret change (L332-381). | dependency/authority | target | Page L332-381; no gh-aw entry in `upstream/pins.yaml` at base; no installed `gh aw`; base policy C0 is only `.github/workflows/**`, `root/**`, `spec/**`, while `.github/**` and `upstream/**` are R2 (`policies/change-harness.policy.json:7-20,163`). | contradicted | Pin is absent; the C0 set is target-as-current. Accepting it needs a policy + `root/gates.lock` change; version 0.85.4 is an unverified external claim. |
| C14 | Compile/lock/conformance: offline `gh aw compile --strict --validate` + `git diff --exit-code` (or `gh aw list --json`), record source/lock/gh-aw version/commit/actions-lock digest, offline fixtures, and a static checker that rejects merge/PR/push/APPROVE/`pull_request_target`/write perms/secrets/missing target-max/broad network; ECS runner constraints (runs-on + runs-on-slim, ARC DinD/EC2 Docker, no Fargate systemd/Docker socket, no Cloud Hypervisor self-host, non-root, `$RUNNER_TEMP`, egress firewall/fail closed, signer not on ECS) (L383-391). | verification/ops | target | Page L383-391; the static checker exists and passes the example; no `gh aw` binary, compiled lock, or conformance fixtures for an active workflow; ECS guidance is advisory (`docs/operations/pilots/gh-aw-ecs.md:1-5`). | partial | Static checker is implemented; compile/lock/conformance and ECS deployment are target-only. |
| C15 | Phases: Phase 0 advisory (reviewer source/lock, keyless artifact/advisory check, no attestation/quorum/merge); Phase 1 after ADR (main signer, signed attestation, shadow evidence, no enforce); Phase 2 R1 shadow (Kilo author + 1 gh-aw reviewer, 5-10 PRs, seeded defects, no merge); Phase 3 R1 enforce (required check, quorum/permit/ledger, gh-aw still no merge, only after R1 readiness). Phase 0 status claims: claim adapter 52 tests, signer 74, conformance 7, ECS 13, visible 1195 tests OK, static checker ok, still no signing/quorum/permit/merge/R1/pin (L393-430). | rollout/status | target | Page L393-430. Base test counts: claim adapter **52** (`tests/integration/gh_aw/test_gh_aw_claim.py`), signer **64** (`tests/test_gh_aw_attest.py`), conformance **7**, ECS **3** (`test_gh_aw_ecs_doc.py`); total base test functions 5,161, so "1195 tests OK" is not reproducible as a full-suite count. The four cited SHAs (`951c4e2`, `e879aa0`, `9fddc60`, `4edcc7c`) are not valid objects at base. Static checker `ok: true` is reproducible. Still no signing/quorum/permit/merge/R1/pin. | partial | Phase 0 scaffold is real, but the evidence block is stale: commit hashes not found, signer/ECS test counts differ, and 1195 is unverified. The absence claims (no authority/quorum/permit/merge/R1/pin) are verified. |

## Findings

- Phase 0 is real at the artifact level: the reviewer example, signer template,
  claim adapter, static checker, conformance fixtures, and ECS guidance exist.
  The checker passes on the example (`ok: true`), and the example has no
  secrets/write/merge/approve output.
- The Phase 0 status block (C15) is materially stale. The four cited commit
  hashes are not valid objects at base; the signer test count is 64, not 74;
  the ECS test count is 3, not 13; the claim adapter (52) and conformance (7)
  counts match. "Visible 1195 tests OK" is not reproducible as a full-suite
  count (base has 5,161 test functions). This is evidence drift, not a design
  failure, but the page should not cite unverifiable SHAs/counts.
- C13 is target-as-current. The page's C0 set includes `.github/aw/**`,
  actions-lock, and `upstream/pins.yaml`, but the base policy classifies those
  as R2; only `.github/workflows/**`, `root/**`, and `spec/**` are C0.
  Accepting ADR 0008 would require a policy and lock change.
- There is no gh-aw pin at base and no installed `gh aw`. The pin fields and
  `>= 0.85.4`/blocked-range claims are design requirements, not current facts.
- The Phase 1 signer is a template with an explicit ephemeral test seed, not a
  live KMS/HSM signer. The page correctly says not Phase 1.
- The security review is still unresolved (Security BLOCK as written; Repo
  Guardian block/request changes). Phase 0 advisory is the only allowed state.
- Target claims correctly not implemented: active reviewer/signer workflows,
  AgentPort/ports, workflow manifest, quorum integration, signed attestations,
  R1 shadow/enforce, and an active pin. Missing implementation is not stale.

## Dependencies and blockers

- ADR 0008 acceptance, a fresh security re-review, and root/C0 approval; the
  ADR is Proposed and the design says no re-review has happened.
- A complete gh-aw pin with a safe version, digest, SBOM, owner, expiry,
  compatibility, conformance, fallback, and exit; no pin exists at base.
- A policy/`root/gates.lock` change for `.github/aw/**`, actions-lock, and
  `upstream/pins.yaml` if the C0 expansion is accepted; current policy is R2.
- A main-controlled signer with protected environment/KMS/HSM and an active
  `workflow_run` workflow; only templates exist.
- CI wiring for the static checker, compile/lock drift, and negative tests; the
  checker currently passes but is not invoked by CI.
- R1 readiness and #672; the required check is not live and R1 is blocked
  (`docs/program-status.md:7-10`; `docs/operations/r1/r1-readiness.md:18-20,42`).
- A repaired `root/gates.lock` (base conflict markers at lines 35-41) before it
  can pin the new C0 paths.
- A decision on whether gh-aw stays Phase 0-only for v0.1 or changes the
  upstream M5 positioning.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | An agent execution plane with sandbox/safe-output/compiler concerns is real; duplicating it is costly and risky. |
| Authority/security fit | adequate | Two planes, keyless reviewers, main-controlled signer, and "not authority" are correct. The security BLOCK, missing pin, and target C0 classification are unresolved. |
| Advancedness | strong | Safe-output boundaries, split ports, keyless claims, lock/conformance, and negative criteria are advanced. |
| Dependency readiness | weak | ADR Proposed, no pin, no safe version, no active signer, no C0 policy, #672 not applied, R1 blocked, stale evidence block. |
| Operability | adequate (Phase 0) / weak (Phase 1+) | Phase 0 examples/checker/ECS guidance are usable; Phase 1+ signer/quorum/required check are not implemented. |
| Alternatives | adequate | The page has a strong "do not do" list and two-plane boundary, but no explicit alternatives table (safe-outputs-only adapter, custom reviewer, defer). |
| Cost/benefit | moderate | Reuse is valuable; the ongoing pin/advisory/C0/signer burden is real. Phase 0 is cheap and bounded; Phase 1+ is not v0.1. |

## Proposed disposition

- `recommendation`: **implement-later** for Phase 1+; keep Phase 0 advisory
  running. Do not accept or activate the execution plane yet.
- `drift_type`: `valid-unimplemented` target plus `evidence-drift` in the Phase
  0 status block and `sync-drift` for the target-as-current C0 set.
- `repair_target`: both (doc: replace unverifiable SHAs/counts, label the C0
  set target; implementation: pin, policy/lock, signer, CI checker after
  approval).
- `owner_decision`: yes (ADR 0008 re-review/acceptance, C0 reclassification,
  root/C0 approval, and Phase 1 activation).
- Prerequisites: (a) resolve the Security BLOCK and Repo Guardian changes;
  (b) accept ADR 0008; (c) add a complete gh-aw pin and safe-version assertion;
  (d) decide/implement the C0 policy/lock change; (e) implement the main signer
  with KMS/HSM and the active workflow; (f) wire the static/lock/negative tests
  into CI; (g) complete #672 and R1 readiness; (h) correct the Phase 0 evidence
  block; (i) repair `root/gates.lock`.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T4-05.
- **Pages/claims**: `design/hosts/gh-aw-integration` C05-C15; related
  `adr/0008`, `operations/pilots/gh-aw-adoption`, `operations/pilots/gh-aw-ecs`,
  `docs/design/research/upstream-adoption`, `policies/change-harness.policy.json`.
- **Decision requested**: Keep Phase 0 advisory and implement Phase 1+ after
  the pin/ADR/C0/root gates, or defer the execution plane entirely?
- **Options**:
  - A. Keep Phase 0 advisory; correct the evidence block; return ADR 0008 to
    security review and defer Phase 1+.
  - B. Accept ADR 0008 with conditions, implement the pin and C0/lock change,
    then Phase 1 signer/shadow without merge authority.
  - C. Drop gh-aw and keep the existing reviewer path; revisit only if a
    concrete capability gap appears.
- **Evidence**: Phase 0 artifacts and passing static checker; no active
  workflow/signer/pin; uncorroborated SHAs/test counts; target C0 paths are R2;
  security BLOCK unresolved; R1/#672 blocked; malformed base lock.
- **Recommendation (proposed)**: A. Keep Phase 0 advisory; fix the evidence
  block; do not accept the execution plane until the security review, pin, C0
  policy, signer, #672, and R1 gates are evidenced.
- **Decision owner**: owner + architecture/security review; root/C0 sign-off
  for the execution plane and C0 classification.
