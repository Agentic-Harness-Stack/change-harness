# Program Status

## 2026-12-20 sync (current state)

- **Goal:** true release remains gated on #962 (live PPTForge deployment with
  root, reviewer keys/runners, both Apps, applied ruleset, and protection
  evidence). `v0.3.2` is a consumer setup preview (`true_release: false`); the
  release freeze and branch rules (`main` + runtime `ledger`) remain in force.
- **C0 profile (ADR 0053 accepted 2026-12-20):** the minimal single-owner
  profile is the current default: protected `main`, required trusted
  `change-harness/verdict`, human approval by a principal outside the agent's
  write/approval scope, and no bypass. The 2-of-3 root + two C0 seats +
  root-signed registry/ceremony profile is optional and valid only with real
  independent custodians, an independent security seat, out-of-band
  fingerprints, and an unbypassable path. The reference repo remains the
  ADR 0040 no-root preview; live enforcement is still 0%.
- **ECS CI:** three self-hosted runners are registered/online. Required checks
  are `test`, `test-311`, and `ledger-integrity`; the Playwright UI browser job
  passed on main in #1090. `evidence`/`verdict` and the other release/platform
  workflows remain disabled; coverage ratchet runs only in manual
  `v02-acceptance`, not in PR/main CI.
- **Phase 0 code:** docs-only verdict workflow coverage is prepared
  (`evidence.yml` has no docs path filter; `verdict.yml` accepts R0, #1141),
  though `evidence`/`verdict` remain disabled and the required check/bypass
  ruleset change is pending. C0 target routing/binding, C0 approval policy
  activation (#1119), C0-Critical manifest validator, registry binding and
  membership checks (#1138/#1152), R3-only standing grants (C0/C0-scoped
  grants rejected), old `c0_delegation` removal, persistent lease/fencing with
  ledger takeover/reconcile (#1108/#1126/#1127), Decision/LandingReceipt and
  C0 digest record bindings (#1129/#1148/#1159/#1161/#1166), and root-pinned
  ledger anchors (#1128/#1142) are merged. The minimal profile does not require
  root-signed locks or a root ceremony; threshold profile remains optional and
  non-live until independent custody exists. Remaining critical-path gates: enable
  `evidence`/`verdict`, make it required, remove bypass, prove C0 negative
  drill, D-15 isolated test/config inputs, ledger signing rollout, and R1
  observe/shadow/enforce.
- **R1 / threshold path:** the minimal path is blocked on ruleset/verification
  activation and human-approval setup; the optional threshold path additionally
  requires independent root custodians, an independent security seat, ceremony,
  and root-signed artifacts. Neither is live.
- **Authoritative running list:** [R1 current TODO](operations/r1/current-todo.md).
  The 2026-12-10 snapshot and percentages below are historical self-estimates,
  not live-enforcement claims; see [R1 readiness](operations/r1/r1-readiness.md)
  for the 2026-12-08 baseline and its sync note.

> 2026-12-13: `v0.3.2` is published as a **consumer setup preview**, not a true
> release. The release gate is a live PPTForge deployment with root, three
> reviewer keys/runners, both Apps, an applied ruleset, and protection evidence;
> see [the v0.3 release gate](releases/v0.3.md) and `releases/status.json`.
>
> Final-state target: ADR 0041-0044. Current implementation remains the v0.1
> R0-only preview; percentages are not a live-enforcement claim.
>
> Declared policy target: `autonomy: R3-unrestricted`/`risk_ceiling: R3`;
> effective reference deployment: `root/authority.yaml` current_mode
> R0-only-preview. R1-R3 are not enabled. #672 was closed without applying the
> control: the ruleset still requires only test/test-311/ledger-integrity with
> an `always` bypass and no verdict/root check; the gate is unmet.
>
> Product capability and consumer policy are separate. The product target
> supports R3; a consumer may truthfully have no effective R3 path. PPTForge
> Phase B may deploy at R2 with the Phase B kit, without claiming R3 and
> without lifting the release freeze.

Last updated 2026-12-10 against `origin/main` `2d54dc3`; test counts are reported by CI, not frozen here. See the release-channel note for what is current v0.1 versus target preview.

## 2026-12-10 deployment/release snapshot

- **Current authority remains ADR 0040**; ADR 0041-0044 are the target and are
  not live.
- **Product R3 vs consumer policy:** the product supports R3; PPTForge Phase B
  may deploy at an R2 ceiling with no effective R3 path. That is consumer
  policy, not an R3 claim, and it does not lift the release freeze.
- **Release exception:** the `v0.1.0.dev0` prerelease/tag was published on
  2026-12-10T10:05:51Z before the freeze was recorded. It is experimental only;
  no R3/production claim and no PyPI publication. Future releases remain frozen
  until PPTForge has a real R3 change live plus the canary/rollback evidence.
- **Implemented target preview**: single-tenant SQLite store, GitHub Remote UI
  OAuth/session wiring, control-plane wheel/image/compose/systemd/Helm, signer
  package plus container/compose/systemd assets, release dry run, Windows/Linux
  native packaging, and the release/native/container/platform workflows.
- **Still not implemented or claimed**: versioned multi-tenant service, HA
  Postgres/object-store/queue, Managed App HSM/KMS custody, live publisher/merger
  wiring, GitLab UI, and the G1-G11/G12 gates in
`docs/design/control-plane/final-control-plane-service.md`.
- **v0.1 distribution gap**: `ch demo`, PyPI trusted publishing, and the `uvx`
  path remain unfinished; the native/service artifacts are target previews, not
  v0.1 production claims. See [release channels](operations/release-channels.md).

## North star

Provider-neutral, agent-native change admission: any human/agent/service may submit; independent reviewer seats review; deterministic verifier produces evidence; root grants authority; humans do not approve every PR. Author identity is not an admission input.

## Completion view

Percentages are weighted against the target architecture, not the preview.

| Workstream | Weight | Complete | Notes |
|---|---:|---:|---|
| Trusted admission core | 25% | 85% | main OIDC, keyless tests, R0 gate, real R1+ gate path, evidence/permit binding, pre-merge tree prediction, hidden-result hardening |
| Agent collaboration | 20% | 72% | routing/quorum/registry/attestation primitives, DSSE PAE verification, per-seat keys, quorum verdict bound into evidence; live registry open |
| Verification framework | 15% | 78% | cadence/profile/execution/artifact digest, merge-tree prediction, structured hidden-test results; no merge_group scheduler |
| Provider neutrality | 15% | 50% | ForgePort + GitHub/GitLab adapters; no Gerrit/integration |
| Secrets/root governance | 15% | 40% | environment secrets done; ADR 0007 root-per-deployment, consumer scaffold, doctor identity checks; live signed registry open |
| Pilot/adoption | 5% | 25% | LegacyPilot is live enforce/R0 with a required verdict; doc-harness is shadow/R1; WorkBuddy is community-only; neither is L5. |
| Operations/observability | 5% | 25% | `ch why` / `ch observe` read-only audit; no dashboard/cost |
| Prior art / standards adoption | 5% | 60% | ADR + in-toto/DSSE/identity/merge-queue/parity, artifact schemas, machine-validated upstream pins |

**Weighted target completion: ~58% (historical self-estimate; weights sum to 105%, normalized ~63%; do not treat as a measured KPI).**
**R0-only preview completeness: ~92% (historical self-estimate; no stated method).**
**L5 target: not achieved.**

Branch state: feature branches are expected; a protected merge queue is target, not current.

## Active review accounting (2026-11-24)

`docs/reviews/README.md` is the only active registry. Nine findings remain:

- **P0**: D-02 (live root-signed seat registry), D-08 (C0 grant/approval/revocation/freeze closure), D-13 (custody outside the agent's account).
- **P1**: D-07 (report signing key and a root-pinned ledger event key; `ledger_seq` can now be derived from a verified ledger), D-19 (default live path still writes unsigned events and does not call the new receipt producer; `pr`/`head_sha` are now commit-bound by the anchored checker), D-20 (author-agnostic docs claim checks the code does not perform).
- **P2**: D-06 (no `merge_group` queue, no auto-revert, receipts are bound but not signed by the receipt itself), D-12 (layer/packaging/README layout), D-15 (hidden tests still share the head Python process).

Closed by evidence this cycle: D-03, D-04, D-09, D-11, D-16, D-17, D-18.

## What already works

- PR code never runs with signing keys; evidence is produced by a main-controlled job.
- Main-run OIDC binds verdict workflow, repository, ref, run id, workflow ref, expiry.
- Shadow admission cannot authorize a non-R0 change; R1+ requires a signature-verified seat registry, reviewer attestations, quorum, and a verification report.
- `check_admission_inputs.py` verifies registry and attestation signatures (DSSE PAE), resolves per-seat keys by `key_id`, and emits a deterministic verdict; `trusted_evidence --admission-inputs` cross-checks its authority hash against the gate.
- Merge is refused before the merger key is used when the predicted merge tree differs from the permit; the landed tree is still checked afterwards.
- Hidden tests run from a main-controlled copy in an isolated subprocess and report through JSON; a replaced `unittest` method fails the gate.
- Permits carry deployment-derived app id, installation id, epoch, gate digest, and a validated revocation-list digest; a non-R0 permit missing any of them is refused.
- `ch why` and `ch observe` explain decisions read-only; explanations never authorize a merge.
- Adoption is runnable in one repository: `docs/operations/start/pilot.md` plus `scripts/pilot_preflight.py`, which refuses a self-hosting tree and lists every missing prerequisite.
- Root ownership is per deployment (ADR 0007): templates, scaffold, and doctor checks keep this repository's own root from being inherited.
- Upstream pins are machine-validated in CI; six emitted artifacts have JSON Schema contracts.

## Remaining order

1. Live root-signed seat registry and per-agent keys (operator; D-02).
2. C0 grant scope verification, RootApproval, revocation and freeze execution (D-08).
3. Report signing key and signed ledger events (needs new key material; D-07).
4. Independent hidden-test oracle outside the head process (D-15).
5. `merge_group` candidate queue, auto-revert path, signed receipts (D-06).
6. Layer/packaging/README restructure (D-12); custody outside this account (D-13).
7. LegacyPilot is live enforce/R0 with a required verdict; doc-harness is shadow/R1; run the remaining doc-harness R1 canary and do not describe either as L5.

## Closed by decision

These were reviewed on 2026-12-09 and are intentionally not tracked as open
issues; the decision is recorded here so closing them does not erase the
evidence.

- **#317 — scripts/ packaging.** Real structural debt, but ADR 0039 keeps
  `scripts/` and `tools/` flat for v0.1. The original size headline is now
  inverted; revisit after v0.1 if packaging causes concrete pain.
- **#321 — line-count hotspot program.** The `<80 lines / CC<15` acceptance
  was a self-imposed heuristic, not a repository rule, CI gate, or ADR. Use
  characterization, import-SCC, closure and pin guardrails instead; do
  behaviour-preserving splits only when touching a function for a real change.
- **#659 — live R1 canary.** Tracked externally as D-02: it needs an operator,
  a root-signed registry and per-agent keys; ADR 0037 records that this
  reference repository has no root private key.
- **#665 — org brand home.** An organization-level branding task, not a
  change-harness gate or code dependency.
- **#324 / #1 — trackers.** The cleanup tracker and v0.1 roadmap are superseded
  by this document and `docs/roadmap.md`; concrete remaining work belongs in
  bounded issues.

## Evidence

- Main: `2d54dc3`.
- Tests: reported by CI; the suite runs on Python 3.12 (source floor 3.12) and CI also installs the package, checks the ledger chain with git anchors, and rehearses the R1 ceremony with the pinned cosign.
- Gate self-check: `python3 scripts/check_trust_policy.py --root-dir . --policy root/trust-policy.json --gates root/gates.lock --trustees root/trustees.yaml --evidence-pub root/trusted-evidence.pub --permit-pub root/trusted-permit.pub` reports `ok: true`.
- No L5 claim; the ceiling is still R0-only containment with executable R1+ primitives.

Prior-art execution: in-toto Statement, DSSE envelope with PAE verification, identity port, merge-queue primitive, OPA parity corpus, and machine-validated upstream pins are implemented; SPIFFE/TUF remain design decisions in ADR 0003 and `docs/design/research/prior-art.md`.
