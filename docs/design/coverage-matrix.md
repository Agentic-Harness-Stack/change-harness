# Design Coverage Matrix

Status: current governance map (2026-12-10). This page is not an enforcement
claim. Code, the live ruleset, and root-owned artifacts win over prose.

The matrix answers three questions for each domain: which decision governs it,
where the current/target design lives, and what evidence exists in operations and
code. "Gap" means no complete design/runbook exists yet, not that the behavior is
absent by accident.

| Domain | Decision | Design contract | Operations / runbook | Implementation evidence | Coverage |
|---|---|---|---|---|---|
| Authority and root | [0007](../adr/0007-root-is-per-deployment.md), [0037](../adr/0037-no-root-reference-bootstrap.md), [0040](../adr/0040-v0-1-authority-decisions.md), [0042](../adr/0042-final-state-authority-and-rollout.md), [0046](../adr/0046-root-lifecycle.md) | [c0-and-root](authority/c0-and-root.md), [root-manifest-lifecycle](authority/root-manifest-lifecycle.md), [root-ceremony](../operations/root/root-ceremony.md) | [consumer-root](../operations/start/consumer-root.md), [root-policy](../operations/root/root-policy.md), [root-handoff](../operations/root/root-handoff.md) | `src/change_harness/root/**`, `policies/change-harness.policy.json` | Current: no active root in this repo; target: versioned/thresholded RootManifest lifecycle (0046). |
| C0 and policy | [0036](../adr/0036-minimal-c0-trust-base.md), [0040](../adr/0040-v0-1-authority-decisions.md) | [c0-and-root](authority/c0-and-root.md), [repository-layout](architecture/repository-layout.md) | [c0-approval-runbook](../operations/root/c0-approval-runbook.md), [root-policy](../operations/root/root-policy.md) | `scripts/check_trust_policy.py`, `policies/change-harness.policy.json`, `tests/contract/policy/test_policy.py` | Current, with #672/root-approval gap. |
| Admission and identity | [0009](../adr/0009-author-agnostic-admission.md), [0045](../adr/0045-local-first-evidence-observation.md) | [role-contract](admission/role-contract.md), [author-principal-mapping](admission/author-principal-mapping.md), [reviewer-onboarding](admission/reviewer-onboarding.md) | [r1-readiness](../operations/r1/r1-readiness.md) | `src/change_harness/verification/admission.py`, `review/reviewers.py`, `verification/attestation.py` | Current for shadow/R0; R1+ remains target; 0045 adds coverage/authority target. |
| Verification and evidence | [0005](../adr/0005-human-minimal-operating-policy.md), [0024](../adr/0024-verdict-phase-supply-is-explicit.md), [0047](../adr/0047-verifier-provenance.md), [0048](../adr/0048-evidence-collection.md) | [trusted-verifier](verification/trusted-verifier.md), [verification-profile](verification/verification-profile.md), [keyless-signing-mode](verification/keyless-signing-mode.md), [verifier-provenance](verification/verifier-provenance.md), [evidence-collection](verification/evidence-collection.md) | [independent-verification](../operations/gate/independent-verification.md) | `src/change_harness/verification/verify.py`, `verification/verification.py`, `verification/hidden_tests.py`, `scripts/run_admission_tests.py`, `evidence` schemas | Current v0.1; hidden-test oracle exists, with D-15 residual; verifier provenance/evidence policy are target (0047/0048). |
| Permit and ledger | [0020](../adr/0020-receipt-trust-model.md), [0045](../adr/0045-local-first-evidence-observation.md) | [permit-signing](permits/permit-signing.md), [ledger](permits/ledger.md), [merger-identity](permits/merger-identity.md), [landing-authority](admission/landing-authority.md), [transparency-modes](verification/transparency-modes.md) | [permit-and-ledger](../operations/gate/permit-and-ledger.md) | `src/change_harness/verification/permit.py`, `verification/ledger.py`, `verification/receipt.py` | Current preview; signed ledger/landing-object/checkpoints remain target. |
| Merge and host adapters | [0022](../adr/0022-do-not-gate-the-ruler.md) | [host-adapters](hosts/host-adapters.md) | [merge-group](../operations/gate/merge-group.md), [gitlab-self-hosted](../operations/providers/gitlab-self-hosted.md) | `gate/github/**`, `src/change_harness/hosts/**`, `gitlab_forge.py`, `review/merge_queue.py` | GitHub current; GitLab target; Gerrit has no live runbook (gap). |
| Control plane and Remote UI | [0038](../adr/0038-control-plane-boundary.md), [0041](../adr/0041-final-state-managed-control-plane.md), [0043](../adr/0043-hosted-service-contract-and-security.md), [0044](../adr/0044-managed-app-key-custody-and-merge-authority.md) | [final-control-plane-service](control-plane/final-control-plane-service.md), [host-adapters](hosts/host-adapters.md) | [release channels](../operations/release-channels.md); deployment assets in `deploy/control-plane`, `deploy/signer` | Single-tenant SQLite store, GitHub Remote UI OAuth/session, control-plane image/compose/systemd/Helm, signer assets; publisher/merger not live-wired | Target preview only; production, HA, Managed HSM/KMS, multi-tenant, and G1-G11 are not live. |
| Adoption and onboarding | [0006](../adr/0006-local-agent-trust-boundary.md), [0007](../adr/0007-root-is-per-deployment.md) | [new-project-bootstrap](adoption/new-project-bootstrap.md), [local-ui](adoption/local-ui.md), [adoption-experience](adoption/adoption-experience.md), [provisioning-and-onboarding](adoption/provisioning-and-onboarding.md) | [install](../operations/start/install.md), [bootstrap](../operations/start/bootstrap.md), [github-app-setup](../operations/start/github-app-setup.md), [pilot](../operations/start/pilot.md), [doc-harness-quickstart](../operations/start/doc-harness-quickstart.md) | `src/change_harness/cli/onboard.py`, `local_ui/**`; `ch demo` still absent | Current for local/R0; Tier 0 demo and managed onboarding remain gaps. |
| Final-state rollout | [0042](../adr/0042-final-state-authority-and-rollout.md) | [r1-live-admission](admission/r1-live-admission.md), [c0-standing-grants](admission/c0-standing-grants.md) | [r1-ceremony](../operations/r1/r1-ceremony.md), [r1-root-agent](../operations/r1/r1-root-agent.md), [r1-canary](../operations/r1/r1-canary.md), [pptforge-pilot](../operations/pilots/pptforge-pilot.md), [Phase B R2 kit](../../examples/pptforge/phase-b/README.md) | R1 primitives exist; live admission/roots remain gated | Target: product supports R3; PPTForge may deploy at R2 with no R3 path (Phase B), and a real R3 change live remains the release-freeze condition. Not live. |
| Operations, security, release | [0006](../adr/0006-local-agent-trust-boundary.md), [0037](../adr/0037-no-root-reference-bootstrap.md) | [production-secrets](history/production-secrets.md) (historical), [release channels](../operations/release-channels.md) | [known-gaps](../operations/known-gaps.md), [workflow-boundaries](../operations/gate/workflow-boundaries.md), [zizmor-triage](../operations/history/zizmor-triage.md) | release/native/container/platform workflows, release dry run, container smoke, SBOM/OSV/cosign jobs | Partial; no image secret scan, tagged evidence record, or upgrade/rollback drill. |
| Research and standards | [0003](../adr/0003-reuse-proven-primitives.md), [0045](../adr/0045-local-first-evidence-observation.md) | [prior-art](research/prior-art.md), [authority-philosophy](research/authority-philosophy.md), [competitor-design-adoption](research/competitor-design-adoption.md), [design-references](research/design-references.md), [oss-integration-backlog](research/oss-integration-backlog.md) | [gh-aw-adoption](../operations/pilots/gh-aw-adoption.md), [gh-aw-ecs](../operations/pilots/gh-aw-ecs.md) | `integrations/**`, upstream pins | Reference/target; six-competitor teardown informs 0045; live upstream use is partial. |

## Coverage verdict

- The v0.1 core (C0, admission, verifier, permit/ledger, merge, local onboarding)
  is **coherent but not complete**: the reference repo has no active root, #672
  is closed without the required control, and the hidden-test oracle exists but
  is not isolated from the reporter (D-15).
- The final-state target (R3-capable product with a consumer R2 Phase B path
  allowed, hosted control plane, Remote UI, Managed App) is **specified but not
  implemented**. No target page is evidence of live capability, and the R2 path
  is not R3 evidence.
- ADR 0045 (local-first evidence) is a **Proposed target**: observe/enforce
  separation, split receipt/permit/ACA objects, coverage honesty, capture-only
  hooks, and landing-object/ledger prerequisites are not live.
- ADR 0046-0048 are **Proposed targets**: root lifecycle, verifier-run
  provenance, and evidence collection/policy are not live.
- Known design/operations gaps: Gerrit live path, Managed App HSM/KMS custody
  and rotation runbook, hosted-service operations/security review, image secret
  scan, tagged release evidence, upgrade/rollback drills, HA, and live
  R1/R2/R3 canaries.
- Docs structure Phase 1 (`docs/README.md`) is complete when
  `tests/contract/docs/test_docs_index.py` passes; moving historical pages into an archive is
  Phase 2.
