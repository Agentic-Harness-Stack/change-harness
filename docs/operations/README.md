# Operations Runbooks

Status: active index (2026-11-23). Scope: operational entry point for this repository.
This index links existing documents. It does not replace design contracts, release
notes, or the active findings registry.

**Current** means the document or script exists at this HEAD. **Target** means a
required or planned capability that is not implemented; no target item below should
be read as available automation.

**Before you rely on anything here, read [known-gaps.md](known-gaps.md).** It lists
places where this deployment does not yet match what the runbooks describe. Those
are open, observed gaps, not historical notes.

## Domain indexes

- [Start and onboarding](start/README.md)
- [Root operations](root/README.md)
- [R1 operations](r1/README.md)
- [Gate and CI operations](gate/README.md)
- [Pilot operations](pilots/README.md)
- [Provider operations](providers/README.md)
- [Historical operations records](history/README.md)
- [Known gaps](known-gaps.md)

## New adopter: read in this order

If you are adopting Change Harness in a repository of your own, this is the path.
Skip the runbook table below until step 4.

| # | Step | Read |
|---|---|---|
| 0 | Install a native artifact (or the developer package) and confirm `ch` runs | [install.md](start/install.md) |
| 1 | Scaffold the consumer wiring (`ch bootstrap`) | [bootstrap.md](start/bootstrap.md) |
| 2 | Create the two GitHub Apps and record their IDs | [github-app-setup.md](start/github-app-setup.md) |
| 3 | Create your deployment's root and fill the placeholders | [consumer-root.md](start/consumer-root.md) |
| 3b | Only if no policy is discovered, draft the classification | [root-policy.md](root/root-policy.md) |
| 4 | Run the readiness check and fix what it reports | [doctor.md](start/doctor.md) |

After step 4 you have a working **shadow** setup: it reports, it does not block.
Everything past that point is about raising autonomy, and the runbook table below
is the right place to look.

Step 3b is conditional and usually skipped: `ch bootstrap` writes
`policies/consumer.policy.json`, and that is what the gate discovers. Read it
only when discovery finds nothing, or when you want your directories classified
one by one rather than through the shipped overlay.

What the order is *not*: steps 2 and 3 are independent of each other and can be
done in either order or in parallel. Step 0 must come first because every later
command needs `ch`. Step 4 last, because it checks the output of 1–3.

## Runbook index

| Area | Current document | Current state | Target (not implemented unless noted) |
|---|---|---|---|
| Root key ceremony | [Root key ceremony (T0)](root/root-ceremony.md); [root_ceremony.ps1](../../scripts/ceremony/root_ceremony.ps1); public trust in [root/trustees.yaml](../../root/trustees.yaml) | Manual solo 1-of-1 offline ceremony. The script generates the encrypted private key and public key; backup/recovery, rotation, and freeze remain prose. | Pre-published successor key, scheduled restore drill, and revocation publication remain manual processes. |
| R1 admission inputs | [R1 readiness](r1/r1-readiness.md); [check_admission_inputs.py](../../scripts/check_admission_inputs.py) | Verifies a root-signed seat registry and one signed attestation per seat, then runs registry-bound quorum and prints a deterministic JSON verdict. `trusted_evidence --admission-inputs` validates the verdict's subject, signature verification, and digests, and binds them into the evidence bundle. It does not sign, mint permits, or merge. | Producing the verdict inside a main-controlled CI job is target, not wired at this HEAD. |
| Consumer root onboarding | [Consumer root onboarding](start/consumer-root.md); [init_consumer_root.py](../../scripts/init_consumer_root.py); templates in [root/README.md](../../root/README.md); decision in [ADR 0007](../adr/0007-root-is-per-deployment.md) | Manual, template-based. `init_consumer_root.py` scaffolds placeholders and never touches key material; `check_trust_policy.py` takes an explicit `--root-dir` and fails closed without it. The root of trust is per deployment; this repository's `root/` is its own self-hosting instance. | Automated per-deployment validation and a generated acceptance report; both are target, not implemented at this HEAD. |
| Consumer risk classification | [Root policy](root/root-policy.md); [Policy calibration](policy-calibration.md); [ADR 0014](../adr/0014-consumer-risk-policy-ownership.md); [ADR 0023](../adr/0023-live-root-placeholder-scope.md) | `ch root policy` drafts a policy from the repository's own directories, validates it against `spec/admission/schemas/policy-profile.schema.json`, loads it through `load_policy()`, and writes nothing unless `--apply` is given. `ch policy calibrate` turns a small JSON plan into a reviewed `policies/consumer.policy.json` overlay that extends `universal`; it previews representative paths and writes only with `--write`. The gate discovers `policies/change-harness.policy.json` or the single `policies/*.policy.json`; `ch bootstrap` writes the latter as an overlay on the universal floor. | Inventing classification for paths the repository has not created; the command reports `default_risk` instead and leaves the choice to the root principal. |
| Root adoption (lost key) | [Root adoption](root/root-adoption.md); [check_establishment_record.py](../../scripts/check_establishment_record.py); decision in [ADR 0033](../adr/0033-establishment-only-from-an-external-establishment-record.md) | **Quarantined in v0.1:** no record is audited and the former LegacyPilot records were removed. The adoption-side procedure and PR template remain for the deferred path; it admits nothing by itself (the verifier's R1-R7 does). | Automated record generation; the checker does not yet compare `policy_sha` against the base tree's sealed policy by itself |
| Pilot adoption | [Pilot adoption](start/pilot.md); [pilot_preflight.py](../../scripts/pilot_preflight.py) | One repository, R0-only containment: scaffold, replace placeholders, root ceremony, environment secrets and Apps, ruleset, `pilot_preflight.py`, then two docs-only canaries. R1+ stays blocked until a root-signed seat registry and a standing grant exist. | Running two pilots (zeren, doc-harness) in parallel; each needs its own root ceremony and App identities. |
| PPTForge pilot activation | [PPTForge pilot activation](pilots/pptforge-pilot.md); [base-ref template](../../templates/hosts/github/base-ref.yml); [PPTForge caller](../../templates/hosts/github/pptforge-caller.yml) | Activation checklist for two truthful tracks: the R3 final-state track (a real R3 change) and the Phase B R2 track (no effective R3 path). The product supports R3; the R2 ceiling is consumer policy, not an R3 claim, and the release freeze remains until a real R3 change is live (ADR 0042 clarification). Templates are not active until copied and pinned. | Run the sandbox matrix twice before the first enforced PR on either track; no live claim until the declared-ceiling evidence, C0 evidence, and rollback drill pass. An R3 claim needs the first enforced R3 PR. |
| Phase B R2 deployment kit | [Phase B kit](../../examples/pptforge/phase-b/README.md); [R2 config](../../examples/pptforge/change-harness.r2.yaml); [R2 profile](../../examples/pptforge/profiles/r2.json) | Consumer-policy kit with `risk_ceiling: R2`, universal R3 docs demoted with declared `demotions`, and no effective R3 path. Paired with an R2 consumer config/profile; no App IDs, root keys, or live claims. | Apply B1-B5 in PPTForge; no live claim until the B5 R2 canary and C0 rejection are recorded. R2 does not lift the release freeze. |
| Base-ref sandbox | [Base-ref sandbox](pilots/base-ref-sandbox.md); `tools/base_ref_sandbox.py` | Local evidence rehearsal for base/head overlay, test tamper/deletion, timeout, replay, digests. Not OS-isolated and not merge authority. | Run before PPTForge activation; collect the negative matrix. |
| Final sandbox | [Final sandbox](pilots/final-sandbox.md); `tools/final_sandbox.py` | Combines the base-ref and GitLab matrices; requires R3/C0/negative cases and digest parity. Evidence only, not live or merge authority. | Run before the first PPTForge PR on either track; the R3 track requires the R3 rehearsal. |
| Final E2E | [Final E2E](final-e2e.md); `tools/final_state_e2e.py` | Fake-port end-to-end base-ref → reviewers → publisher → verdict → ruleset → R3 PPTForge readiness. Not live evidence. | Run the matrix before the first PPTForge PR on either track; the R3 activation stage is not the R2 kit. |
| Required-check audit | [Required-check audit](gate/required-check-audit.md); `tools/required_check_audit.py` | Offline audit of ruleset required checks, app binding, bypass actors and enforcement for #672. It does not write rulesets. | Audit the live ruleset before enforcement. |
| v0.2 release acceptance | [v0.2 release acceptance local matrix](v0.2-release-acceptance.md); `tests/run_release_matrix.py` | Deterministic local matrix for policy R2/no effective R3, reviewer quorum, C0 grants, publisher/merger fake-host fail-closed, upgrade drill local mode, docs/pins/trust, and an optional artifact manifest. Live GitHub/App/OAuth/root checks are blocked, not passed. | Run before assembling live v0.2 canary evidence; no release claim until the live gates are recorded. |

| Control-plane Remote UI | [Control-plane Remote UI](control-plane-remote-ui.md); [compose](../../deploy/control-plane/compose.yaml); [env example](../../deploy/control-plane/control-plane.env.example) | Single-tenant, read-only pages over SQLite with GitHub OAuth login, durable OAuth state/session logout revocation, and a `__Host-` cookie boundary. HTTPS, one instance per tenant; no multi-tenant authorization or HA. | Run the live OAuth/TLS drill in the runbook; no managed service or multi-tenant claim. |
| Control-plane publisher/merger wire | [Publisher and merger wire](control-plane-publication-wire.md); `control_plane.publication_requests.coordinator` | Testable coordinator/adapters bind intake rows to the separate publisher and merger packages with injected hosts/verifiers. Publication success is never merge authority; intake is still in-memory and has no HTTP trigger. | Run a host publication/merge drill with real verifiers before any production claim. |
| Control-plane backup/upgrade | [Backup, upgrade, rollback](control-plane-upgrade.md); [local drill](../../deploy/control-plane/drill/control_plane_upgrade_drill.py) | SQLite backup via the backup API, image-digest rollback, schema v1→v2 support, and a bounded scratch drill (existing local image or no-Docker local runtime) that checks health/UI without real OAuth and fails closed on a newer schema. The service store is a read model; the ledger remains the authority. | Execute and record the drill on a clean host with the real previous and new image digests before a production upgrade. |
| Private GitLab | [Private GitLab](providers/gitlab-self-hosted.md); [GitLab adapter template](../../templates/hosts/gitlab/gitlab-ci.yml) | Self-hosted bot/token, MR webhook, commit status/MWPS; no GitHub App; token in protected variables. | Validate sandbox MR positive/C0/timeout; no live claim until private runner and rules are configured. |
| Private Gerrit | [Private Gerrit](providers/gerrit-private.md); [preflight tool](../../tools/gerrit_preflight.py); [sandbox](../../tools/gerrit_sandbox.py); [CI template notes](../../templates/hosts/gerrit/README.md) | Phase A partial: gitweb/remote/.gitreview parsing, read-only preflight (`ch gerrit preflight` and local console endpoint/button), read-only Forge, `/a/` + XSSI handling, fail-closed mapping, lifecycle observations/event store/reconciler, authenticated `GerritPollingWorker` library wired to `ControlPlaneService.handle_event`, Checks CheckInput + Verified publisher, write-after-read verification, topic/relation/stale-base guards, bounded `poll_forever` loop, supervised worker process entrypoint with signal handling/gate module, strict SSH stream-events source, gateway token, offline matrix, Jenkinsfile template. | Live signed-evidence CI wiring, Phase B permit-principal issuance/verifier wiring and production merger credentials (opt-in GerritSubmitHost/provenance gate partial); no live team project write claim. |
| Reviewer onboarding/runner | [Reviewer onboarding and runner](r1/reviewer-runner.md); [reviewer templates](../../templates/hosts/reviewers/README.md); `ch reviewer add/status/run` | User-owned 3 reviewer seats, cosign keys, protected GitHub/GitLab reviewer workflows and model tokens; `ch reviewer run` executes a seat against a PR diff through http-json, WorkBuddy Managed Agent, WorkBuddy Code CLI personal headless mode, or Kilo Cloud, signs locally, and uploads evidence without a local host. change-harness only enrolls, verifies attestations and displays status. | Build/validate reviewer runner examples and collect a 2-of-3 sandbox attestation; no managed reviewer pool. |
| Permit and ledger semantics | [Permit and ledger semantics](gate/permit-and-ledger.md) | What each permit audit field means, how the ledger assigns sequence numbers (a permit's `ledger_seq` is advisory; `CONSUMED.seq`/`MERGED.consumed_seq` are the trail), and where the tree is compared. | — |
| Secret and environment policy | [SECURITY.md](../../SECURITY.md); [Trusted verifier](../design/verification/trusted-verifier.md); [Production secrets for R0](../design/history/production-secrets.md) (historical pre-R0 checklist) | PR jobs are keyless; App/evidence/permit keys are provisioned as repo-scoped Actions secrets. `production-secrets.md` records the historical R0 checklist, not a new policy. | Protected environment or external signer; secret scanning/rotation automation. Tracked as D-08 in the [active findings registry](../reviews/README.md). |
| Branch hygiene | [Branch hygiene](../design/history/branch-hygiene.md) | Manual rules. `delete_branch_on_merge` is enabled, but there is no CI enforcement or stale-branch reclamation job. | Automated stale-branch detection and same-session cleanup verification. |
| Launch gates | [Launch gates](gate/launch-gates.md) | Maps each material target-state README claim to an executable gate and status (`verified`, `partial`, `open`, `blocked`). It is a checklist, not evidence that a gate passed. | Every P0 gate verified before launch. |
| Release | [Change Harness v0.1 release notes](../releases/v0.1.md); [release workflow](../../.github/workflows/release.yml); [native build](../../.github/workflows/native-build.yml); [artifact freeze](release-artifact-freeze.md) | A `v*` tag builds the core and service wheels/sdists plus the Windows portable ZIP and Linux deb/rpm from one frozen one-folder payload, verifies version parity and clean install smokes, and publishes a GitHub release with checksums, a native SBOM, and cosign signatures. The same tag pushes the image to GHCR by digest, packages the one Helm chart with that digest in a release values file, and signs the image evidence. PyPI upload is opt-in via `vars.PYPI_PUBLISH` and uses trusted publishing with PEP 740 attestations; there is no long-lived token and no auto-deploy. A follow-up job verifies the published core through `uvx`. Manual `workflow_dispatch` is a non-publishing dry run of the wheel/native build; a tag remains the only publish path. `artifact-freeze.yml` is a separate manual, non-publishing build/collect step that produces SHA-256 manifests and lists missing or blocked artifacts; it creates no tag and publishes nothing. `v0.1.0.dev0` is a GitHub artifact preview with the target service artifacts as experimental; PyPI was not published. See [release channels](release-channels.md). | The first tagged evidence record, PyPI verification of all five packages, and an upgrade/rollback drill. |
| Release setup | [Release setup and next-tag runbook](release-setup.md); [preview.6 tag incident](../reports/audits/2026-12-10-v0.1.0-preview.6-tag-incident.md) | Phase B owner-side runbook for five PyPI pending trusted publishers, the tag-only `pypi` environment, `PYPI_PUBLISH=true`, the `v*` tag ruleset, preflight, next-tag commands, and failure handling. It does not authorize a release while the freeze is active. | Configure and execute it only after the freeze lifts; no tag until every precondition passes. |
| Release channels | [Release channels](release-channels.md) | Separates the v0.1 core/native preview from the target service and signer previews; states non-claims (multi-tenant, HA, Managed HSM, publisher/merger live) and the evidence gates. | Owner cutover/release-scope decision plus G1-G11 evidence. |
| Platform smoke | [Platform smoke workflow](../../.github/workflows/platform-smoke.yml) | CI installs the core wheel and runs `ch version`, `ch --help`, the UI asset check, and the runtime/UI/CLI server tests on Ubuntu, Windows, and macOS with Python 3.12. | Python 3.11 support remains a decision; more platform-specific tests can be added as failures are fixed. |
| Deployment profiles | [Deploy assets](../../deploy/README.md); [native packages](../../deploy/native/README.md) | Matrix of Windows portable, Linux package, local console, GitHub Action, self-hosted runner, control-plane, and offline profiles. The control-plane image and native artifacts are built in CI; the recorded release digests remain the acceptance gate. | Clean-host verification and recorded artifact digests for every profile. |
| Known gaps | [Known gaps](known-gaps.md) | Open: two self-hosted runners serve the PR ECS jobs, so one hanging checkout stalls the queue; `ecs-runner.md` names `trusted_evidence.py` as forbidden on the ECS runner while hosted `evidence.yml` runs the differently-named `ci_evidence.py`, which reads as a contradiction; the process publishing `change-harness/verdict` has no `cosign`; the package needs Python 3.11+ (50 `datetime.UTC` imports) and only `ubuntu-latest` and the self-hosted runners happening to be new enough keeps it running. Each entry names the run or measurement that showed it. | Close them and replace the entry with what changed and what proved it. |
| Incident and freeze | [C0 and root: Freeze and incident](../design/authority/c0-and-root.md#freeze-and-incident); [SECURITY.md reporting](../../SECURITY.md) | Emergency stop is manual: root bypass, App suspension, and key rotation. The signed freeze file / gate flag is design intent only. | Implemented signed freeze on a protected ref, gate-level pause, and automatic degrade; not present. |
| gh-aw agent execution (Proposed) | [gh-aw integration](../design/hosts/gh-aw-integration.md); [ADR 0008](../adr/0008-gh-aw-agent-execution-adoption.md); [adoption runbook](pilots/gh-aw-adoption.md) | Phase 0 advisory only: keyless reviewer artifact + advisory check. No signing, quorum, permit, merge, or R1 authority. | main-controlled signer, pinned gh-aw release/SBOM, compile/lock conformance, static no-write scanner, negative tests, ADR/root approval. |
| gh-aw ECS runner (Proposed) | [gh-aw ECS guidance](pilots/gh-aw-ecs.md) | Phase 0 advisory topology notes only: EC2 Docker or ARC DinD; Fargate unsupported; Cloud Hypervisor not self-hosted; runner holds no keys. No deployed ECS runner and no AWS/GitHub verification. | main-controlled signer stays hosted; ECS topology approval, live firewall verification, and runner-image probes remain manual and unproven. |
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
## Complete operations page index

The runbook table above is the short entry path. This index is the completeness
check: `tests/test_docs_index.py` requires every page in this operations tree to
be linked from the README of its domain, and every domain to be linked here. Status follows the document's own banner; **target** pages are not
live automation.

### Current runbooks

- [Install](start/install.md)
- [Bootstrap](start/bootstrap.md)
- [Creating the GitHub Apps](start/github-app-setup.md)
- [Consumer root onboarding](start/consumer-root.md)
- [Environment and R1 readiness doctor](start/doctor.md)
- [Pilot adoption](start/pilot.md)
- [doc-harness quickstart](start/doc-harness-quickstart.md)
- [Root policy](root/root-policy.md)
- [Root handoff](root/root-handoff.md)
- [Root adoption after key loss](root/root-adoption.md)
- [C0 root-approval runbook](root/c0-approval-runbook.md)
- [Workflow boundary guard](gate/workflow-boundaries.md)
- [Launch gates](gate/launch-gates.md)
- [Permit and ledger semantics](gate/permit-and-ledger.md)
- [Known gaps](known-gaps.md)
- [Base-ref sandbox](pilots/base-ref-sandbox.md)
- [Final sandbox](pilots/final-sandbox.md)
- [Promotion checklist](gate/promotion-checklist.md)
- [Merge-group exact-tree check](gate/merge-group.md)
- [Required-check audit](gate/required-check-audit.md)
- [v0.2 release acceptance local matrix](v0.2-release-acceptance.md)
- [ECS self-hosted runner](gate/ecs-runner.md)
- [Release artifact freeze](release-artifact-freeze.md)

### R1, target, and final-state runbooks

- [R1 readiness](r1/r1-readiness.md)
- [R1 ceremony](r1/r1-ceremony.md)
- [R1 root-signed registry](r1/r1-root-agent.md)
- [R1 canary](r1/r1-canary.md)
- [Reviewer onboarding and runner](r1/reviewer-runner.md)
- [Control-plane publisher and merger wire](control-plane-publication-wire.md)
- [PPTForge pilot activation](pilots/pptforge-pilot.md)
- [Private GitLab self-hosted operation](providers/gitlab-self-hosted.md)
- [Private Gerrit self-hosted operation](providers/gerrit-private.md)
- [Private Gerrit protected CI template notes](../../templates/hosts/gerrit/README.md)
- [gh-aw adoption](pilots/gh-aw-adoption.md)
- [gh-aw ECS guidance](pilots/gh-aw-ecs.md)
- [Root seat registry candidate](root/root-registry.md)

### Point-in-time and historical records

- [Cosign 3.1.6 upgrade](history/cosign-3.1.6-upgrade.md) — applied upgrade record.
- [Independent verification](gate/independent-verification.md) — point-in-time
  machine check from 2026-11-30.
- [R1 verdict smoke](history/verdict-r1-smoke.md) — historical no-op marker.
- [Zizmor triage](history/zizmor-triage.md) — point-in-time triage record.
