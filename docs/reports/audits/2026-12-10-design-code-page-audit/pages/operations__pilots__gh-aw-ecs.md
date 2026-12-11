# Structural audit: docs/operations/pilots/gh-aw-ecs.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research/transitional (Phase 0 advisory guidance; nothing approved)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; related links and runbook command paths checked; ADR
0008 status checked; no AWS/GitHub infrastructure queried.

Labeling: **correct**. L3-6 says "Phase 0 advisory guidance (2026-11-25)" and
states that it does not approve the topology, deploy it, or grant signing,
quorum, permit, or merge authority. The non-claims section (L245-263) is explicit
and repeats the absence of deployment, keys, authority, firewall proof, and ADR
approval.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Phase 0 advisory guidance (2026-11-25) ... does not approve the topology, deploy it, or grant signing, quorum, permit, or merge authority." (L3-6) | lifecycle/authority | advisory | Page's label; ADR 0008 status = Proposed/none; runbook consistently says advisory. | verified | No live-authority claim. |
| C02 | Related: gh-aw integration design §7/§10, adoption runbook, ADR 0008, self-hosted runner constraints (L8-10). | dependency/reference | current | `docs/design/hosts/gh-aw-integration.md`, `docs/operations/pilots/gh-aw-adoption.md`, and ADR 0008 exist; ADR 0008 is Proposed. | verified | Correctly does not claim ADR approval. |
| C03 | Topology table: EC2 Docker candidate; ARC DinD candidate/preferred isolation; ECS Fargate unsupported; Cloud Hypervisor not available; do not mix topologies (L12-22). | technical guidance | advisory | Page's advisory comparison; no deployment claimed. | verified as guidance | No parity required for this batch. |
| C04 | Phase 0 constraints: no root/App/evidence/permit keys on the runner; signer/merge/verify stay hosted; non-root ephemeral runner; firewall/sudo fail closed (L24-29, L113-128). | trust boundary | advisory | Page's trust contract; no implementation/deployment claim. | verified as guidance | Strong separation language. |
| C05 | Workflow contract: set both `runs-on` and `runs-on-slim`; no `pull_request_target`; no secrets; `$RUNNER_TEMP`; no direct `${{ github.event.* }}` interpolation (L71-104). | operational guidance | advisory | Page's checklist; no claim a workflow is deployed. | verified as guidance | No authority granted. |
| C06 | Trust boundary: ECS runner is untrusted execution; no root/App/evidence/permit/merger/signing key; no merge/PR/approve; `gh-aw-review-advisory` is not a required check or verdict (L130-157). | authority/security | advisory | Page's non-authority contract; ADR 0008 remains Proposed. | verified as guidance | Explicitly not `change-harness/verdict`. |
| C07 | Dry-run/verification commands use `.github/workflows/doc-harness-reviewer.md` and `python -m unittest tests.test_gh_aw_ecs_doc -v` (L159-173). | command/path | current guidance | `.github/workflows/doc-harness-reviewer.md` does not exist; the example is `examples/gh-aw/doc-harness-reviewer.md`. `tests.test_gh_aw_ecs_doc` is not importable; the test is `tests/integration/gh_aw/test_gh_aw_ecs_doc.py`. | **broken** | Operators following the runbook hit missing paths. |
| C08 | Non-claims: no deployed ECS/EKS/ARC/EC2 runner; no Fargate/systemd/Docker socket on Fargate; no Cloud Hypervisor on self-hosted; no keys; no signer/merge/required check on ECS; no quorum/permit/merge; no firewall proof; no ADR/root/C0 approval; no production readiness (L245-263). | non-claims | current | Consistent with L3-6 and ADR 0008 Proposed. | verified | Model non-claims; no status invention. |

## Structural findings

- The Phase 0 advisory label and the trust-boundary/non-claims sections are
  strong. Nothing in the page claims a deployed runner, a signing key, quorum,
  or merge authority.
- **Broken runbook commands.** The verification section names a workflow path
  and a test module that do not exist at the audit base:
  - `.github/workflows/doc-harness-reviewer.md` is absent; the tracked example is
    `examples/gh-aw/doc-harness-reviewer.md`.
  - `tests.test_gh_aw_ecs_doc` fails import; the test file moved to
    `tests/integration/gh_aw/test_gh_aw_ecs_doc.py`.
  The commands are part of the page's operational contract, so this is a
  material dependency drift, not a cosmetic link.
- The page does not claim ADR 0008 approval; ADR 0008 is still Proposed. That is
  consistent with the "no ADR, root, or C0 approval" non-claim.
- No broken Markdown links; all "Related" pages exist.

## Dependencies

- Markdown links resolve: `design/hosts/gh-aw-integration.md`,
  `operations/pilots/gh-aw-adoption.md`, ADR 0008.
- Broken command dependencies: missing `.github/workflows/doc-harness-reviewer.md`
  and non-importable `tests.test_gh_aw_ecs_doc`.
- `tools/gh_aw/check_workflow.py` exists, but the command should point at the
  tracked example or the consumer workflow that actually exists.

## Disposition

**keep-labeled.** The advisory/Phase 0 status is correct and the non-claims are
exemplary. Repair the runbook commands to the current example/test paths; no
status-label change is needed.
