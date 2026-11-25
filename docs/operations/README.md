# Operations Runbooks

Status: active index (2026-11-23). Scope: operational entry point for this repository.
This index links existing documents. It does not replace design contracts, release
notes, or the active findings registry.

**Current** means the document or script exists at this HEAD. **Target** means a
required or planned capability that is not implemented; no target item below should
be read as available automation.

## Runbook index

| Area | Current document | Current state | Target (not implemented unless noted) |
|---|---|---|---|
| Root key ceremony | [Root key ceremony (T0)](../design/root-ceremony.md); [root_ceremony.ps1](../../scripts/root_ceremony.ps1); public trust in [root/trustees.yaml](../../root/trustees.yaml) | Manual solo 1-of-1 offline ceremony. The script generates the encrypted private key and public key; backup/recovery, rotation, and freeze remain prose. | Pre-published successor key, scheduled restore drill, and revocation publication remain manual processes. |
| R1 admission inputs | [R1 readiness](r1-readiness.md); [check_admission_inputs.py](../../scripts/check_admission_inputs.py) | Verifies a root-signed seat registry and one signed attestation per seat, then runs registry-bound quorum and prints a deterministic JSON verdict. `trusted_evidence --admission-inputs` validates the verdict's subject, signature verification, and digests, and binds them into the evidence bundle. It does not sign, mint permits, or merge. | Producing the verdict inside a main-controlled CI job is target, not wired at this HEAD. |
| R1 root/agent dry run | [R1 root-signed registry and per-agent attestations](r1-root-agent.md); [tools/r1](../../tools/r1/) | One command generates ephemeral cosign-compatible keys, root-signs a two-seat registry, produces DSSE attestations, verifies the quorum, and proves the unsigned, wrong-key, same-seat, self-review, stale-head, and duplicate-principal cases fail closed. Keys stay in a temp directory and are deleted. | Production root signing and digest pinning remain the offline C0/root step; this dry run is not live authority. |
| Consumer root onboarding | [Consumer root onboarding](consumer-root.md); [init_consumer_root.py](../../scripts/init_consumer_root.py); templates in [root/README.md](../../root/README.md); decision in [ADR 0007](../adr/0007-root-is-per-deployment.md) | Manual, template-based. `init_consumer_root.py` scaffolds placeholders and never touches key material; `check_trust_policy.py` takes an explicit `--root-dir` and fails closed without it. The root of trust is per deployment; this repository's `root/` is its own self-hosting instance. | Automated per-deployment validation and a generated acceptance report; both are target, not implemented at this HEAD. |
| doc-harness quickstart | [doc-harness quickstart](doc-harness-quickstart.md); [adopter example](../../examples/adopters/doc-harness/README.md); [R0 profile](../../profiles/doc-harness.json) | Current: a five-stage consumer path from bootstrap to R0 docs shadow/enforce using the unified `change-harness.yaml`. Repository rules are written by `consumer-apply` and verified by `doctor`; the quickstart does not ask for manual repository-rule edits. | Automated acceptance report and broader adopter templates; target, not implemented at this HEAD. |
| Secret and environment policy | [SECURITY.md](../../SECURITY.md); [Trusted verifier](../design/trusted-verifier.md); [Production secrets for R0](../design/production-secrets.md) (historical pre-R0 checklist) | PR jobs are keyless; App/evidence/permit keys are provisioned as repo-scoped Actions secrets. `production-secrets.md` records the historical R0 checklist, not a new policy. | Protected environment or external signer; secret scanning/rotation automation. Tracked as D-08 in the [active findings registry](../reviews/README.md). |
| Heavy-phase ECS runner | [ECS self-hosted runner for doc-harness heavy phases](ecs-runner.md); [install_ecs_runner.py](../../scripts/install_ecs_runner.py); [systemd unit template](../../deploy/systemd/github-actions-runner.service) | One-command, dependency-free installer for a keyless, non-root, ephemeral runner on a systemd host or ECS EC2 instance. `--dry-run` renders the plan, unit, and registration script without network or root. No ECS controller, runner image, autoscaling, or scheduled heavy workflow exists at this HEAD. | Non-root, ephemeral, keyless compute for advisory daily/weekly phases; privileged verify and merge stay on the trusted runner. |
| Branch hygiene | [Branch hygiene](../design/branch-hygiene.md) | Manual rules. `delete_branch_on_merge` is enabled, but there is no CI enforcement or stale-branch reclamation job. | Automated stale-branch detection and same-session cleanup verification. |
| Release | [Change Harness v0.1 release notes](../releases/v0.1.md) | Manual preview notes. No release workflow, tagging automation, or auto-deploy exists in this repository. | Evidence-bound tagged release pipeline. |
| Incident and freeze | [C0 and root: Freeze and incident](../design/c0-and-root.md#freeze-and-incident); [SECURITY.md reporting](../../SECURITY.md) | Emergency stop is manual: root bypass, App suspension, and key rotation. The signed freeze file / gate flag is design intent only. | Implemented signed freeze on a protected ref, gate-level pause, and automatic degrade; not present. |
| Active findings | [docs/reviews/README.md](../reviews/README.md) | The only active findings list. | n/a |
| Reports and snapshots | [docs/reports/README.md](../reports/README.md) | Shadow, audit, smoke, and incident snapshots are described there. | Reports do not become active findings or release approval. |

## Explicit non-claims

The repository does not currently provide:

- release, deploy, or rollback automation;
- a scheduled ruleset/App drift job or automatic freeze;
- automatic secret rotation or a protected-environment secret broker;
- alerting, on-call, or cost/budget circuit breaking;
- branch-hygiene automation beyond the forge's delete-on-merge setting;
- a preconfigured root that a consuming project can inherit (the root is per deployment, ADR 0007).

Do not describe these as operational until a runbook and executable evidence exist.

## Related

- Active findings: [docs/reviews/README.md](../reviews/README.md)
- Historical and point-in-time reports: [docs/reports/README.md](../reports/README.md)
- Project status: [docs/status.md](../status.md)
