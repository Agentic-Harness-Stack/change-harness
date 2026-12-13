# Owner / Architecture decision queue

> **Post-merge status (2026-12-11T07:32Z):** the table below preserves the
> audit-base finding text. Implementation is now merged: D2 tree/policy and
> author-overlay opt-in (#836/#858), D3 check_run_id/merge_style (#833), D5
> fail-closed/check (#844), D8 calibration guards (#829), D6 L0-L2/R0-R1
> (#874/#879). D2 evidence/grant
> binding remains deferred; D6 remains a gated backlog.

Status: 80/94 owner-approved (D1-D14) as of 2026-12-13; 11 current-main
coverage items remain pending (C0 design, design system, first-value, ADR/public
profile/root runbook). No C0/root/ruleset/live change was made.

| Page | Drift | Proposed disposition | Recommendation | Summary |
|---|---|---|---|---|
| `docs/adr/0001-layout.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0002-agent-native-authority.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0004-c0-minimization.md` | sync-drift | fix-implementation | - | C0 tiering/live gate and R0-only statements stale; known paths still fall to default C0. |
| `docs/adr/0005-human-minimal-operating-policy.md` | valid-unimplemented | evaluate-design | redesign | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0006-local-agent-trust-boundary.md` | sync-drift | fix-implementation | - | Constitutional wording gated; local secret/custody claim conflicts with D-13. |
| `docs/adr/0007-root-is-per-deployment.md` | sync-drift | update-doc | - | Consumer adoption, marker rejection, live seat names and App/host target claims diverge. |
| `docs/adr/0008-gh-aw-agent-execution-adoption.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0009-author-agnostic-admission.md` | sync-drift | fix-implementation | - | Live admission always passes author and omits tree/policy/evidence/grant binding. |
| `docs/adr/0013-c0-change-approval-path.md` | sync-drift | fix-implementation | - | Signature bytes, nonce, C0 digest, schema reader, epoch source, sidecar naming and counts diverge. |
| `docs/adr/0014-consumer-risk-policy-ownership.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0022-do-not-gate-the-ruler.md` | sync-drift | fix-implementation | - | Live required-check bypass means a red check is not an unconditional stop. |
| `docs/adr/0024-rev-1-static-supply.md` | sync-drift | update-doc | - | Policy tiers/coverage and R0 report path diverge; alias/renumber to 0026 remains. |
| `docs/adr/0024-verdict-phase-supply-is-explicit.md` | sync-drift | update-doc | - | Policy tiers and coverage claims stale; D8.3/D8.4 and alias/renumber remain. |
| `docs/adr/0027-evidence-tree-follows-pins.md` | sync-drift | fix-implementation | - | Workflow trusts non-pinned head src; pin counts stale. |
| `docs/adr/0028-root-recovery.md` | valid-unimplemented | defer | - | ADR is Deferred/experimental; recovery code diverges on refs, policy digest, credentials and owner gate. |
| `docs/adr/0033-establishment-only-from-an-external-establishment-record.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0034-the-pin-that-reaches-the-establishment-path.md` | valid-unimplemented | defer | - | Deferred pin movement: applied_at/slug/ancestry/actor/write-back are not enforced. |
| `docs/adr/0036-minimal-c0-trust-base.md` | sync-drift | update-doc | - | Known services/deploy/templates paths still fall to C0; import-closure text is stale. |
| `docs/adr/0038-control-plane-boundary.md` | sync-drift | update-doc | - | Service file count, packaging, persistence/Remote UI and adapters path are stale. |
| `docs/adr/0040-v0-1-authority-decisions.md` | sync-drift | update-doc | - | Layout moves, control-plane quarantine, file counts, tiering and 0024 alias diverge. |
| `docs/adr/0041-final-state-managed-control-plane.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0042-final-state-authority-and-rollout.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0043-hosted-service-contract-and-security.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0044-managed-app-key-custody-and-merge-authority.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0045-local-first-evidence-observation.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0046-root-lifecycle.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0047-verifier-provenance.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/adr/0048-evidence-collection.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/admission/c0-standing-grants.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/admission/landing-authority.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/admission/r1-live-admission.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/admission/reviewer-onboarding.md` | sync-drift | fix-implementation | - | Live tree binding, fixture independence/secret scan, REV codes, candidate digest and reviewer revocation diverge. |
| `docs/design/admission/role-contract.md` | sync-drift | fix-implementation | - | Live admission always enables author overlay and omits tree/policy/evidence/grant binding. |
| `docs/design/adoption/provisioning-and-onboarding.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/architecture/factory-product-consumer.md` | sync-drift | update-doc | - | Release immutability, App Manifest, Gerrit token and consumer-config claims diverge. |
| `docs/design/architecture/repository-layout.md` | sync-drift | fix-implementation | - | Stale entrypoints/pin cells/Node count; gates.lock conflict markers; live ledger ruleset empty. |
| `docs/design/architecture/runtime-contract.md` | sync-drift | update-doc | - | ADR 0045 trace/receipt/coverage target presented as current; runtime-permit integration target. |
| `docs/design/authority/c0-and-root.md` | sync-drift | update-doc | - | Current C0 model largely accurate; target rulesets lost label; gates.lock conflict markers; candidate-tree/App-boundary target. |
| `docs/design/authority/root-manifest-lifecycle.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/control-plane/final-control-plane-service.md` | valid-unimplemented | implement-later | - | Service README/current corrections stale; absolute session timeout 1h not 8h; target remains. |
| `docs/design/hosts/gh-aw-integration.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/permits/ledger.md` | sync-drift | fix-implementation | - | Current result_tree_sha is PR head; gate MERGED lacks merge_style; ledger ruleset empty. |
| `docs/design/permits/merger-identity.md` | sync-drift | update-doc | - | Target landing tuple mismatch; signed-report check is workflow-only; landing work is target. |
| `docs/design/research/competitor-design-adoption.md` | valid-unimplemented | evaluate-design | redesign | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/research/upstream-adoption.md` | valid-unimplemented | evaluate-design | redesign | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/verification/evidence-collection.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/design/verification/keyless-signing-mode.md` | sync-drift | fix-implementation | - | Registry verifier selection and cross-mode admission counting are not enforced; target transparency. |
| `docs/design/verification/transparency-modes.md` | valid-unimplemented | implement-later | - | Mode/result recording, anti-downgrade, and online admission wiring are target; need architecture review. |
| `docs/design/verification/trusted-verifier.md` | sync-drift | fix-implementation | - | Live ruleset/root approval, receipt, ledger signatures and merge-group gaps; several current claims stale. |
| `docs/design/verification/verifier-provenance.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/operations/control-plane-remote-ui.md` | sync-drift | fix-implementation | - | Disabled surface/provider/store requirements and missing-store fail-closed behavior diverge. |
| `docs/operations/final-e2e.md` | sync-drift | fix-implementation | - | Ruleset stage copies desired into current, making the weakening diff vacuous. |
| `docs/operations/gate/permit-and-ledger.md` | sync-drift | fix-implementation | - | check_run_id matching/writing regressed; ch why ledger display absent; check_ledger CLI stale. |
| `docs/operations/gate/promotion-checklist.md` | sync-drift | update-doc | - | Live review control absent; owner decision on required gate-critical reviews. |
| `docs/operations/gate/required-check-audit.md` | sync-drift | fix-implementation | - | Ruleset apply --check drops protected branches/excludes; documented test commands stale. |
| `docs/operations/pilots/pptforge-pilot.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/operations/providers/gitlab-self-hosted.md` | valid-unimplemented | evaluate-design | implement-later | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/operations/r1/r1-canary.md` | sync-drift | update-doc | - | External canary/closed #659 stale; no live R1 artifacts. |
| `docs/operations/r1/r1-root-agent.md` | sync-drift | fix-implementation | - | Python version, author code, node-key/cosign compatibility and stale test path diverge. |
| `docs/operations/root/c0-approval-runbook.md` | sync-drift | update-doc | - | Public-key step, epoch source, sidecar naming, artifact/group names and test paths stale. |
| `docs/operations/start/pilot.md` | sync-drift | update-doc | - | Pilot prerequisite/evidence wording stale; no consumer workflow installation path. |
| `docs/product/README.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/roadmap.md` | valid-unimplemented | evaluate-design | redesign | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/security/README.md` | valid-unimplemented | implement-later | - | HSM/KMS custody target; current security boundary remains local/experimental. |
| `docs/service/README.md` | valid-unimplemented | evaluate-design | defer | Target design evaluated by Design Evaluator; Architecture Review Group decision pending. |
| `docs/operations/policy-calibration.md` | sync-drift | fix-implementation | - | C17 corrected: risk_ceiling/default_risk/c0 now supported; residual --force package/tier loss and unguarded --out; C18 still confirmed. |

## Decision order

1. C0/root/ruleset/live authority packets: AR-07/AR-08/AR-12/AR-18/AR-20 and the owner decisions listed in `architecture-review.md`.
2. Target design roadmap packets: AR-01..AR-06, AR-09..AR-17, AR-19.
3. Doc-only repairs may proceed independently; do not wait for target decisions.

