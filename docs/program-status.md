# Program Status

> Final-state target: ADR 0041-0044. Current implementation remains the v0.1
> R0-only preview; percentages are not a live-enforcement claim.

Last updated against `d2e2785` with `2944` tests.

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
| Pilot/adoption | 5% | 25% | preflight + runbook ready for one-repo adoption; zeren/doc-harness not yet adopted |
| Operations/observability | 5% | 25% | `ch why` / `ch observe` read-only audit; no dashboard/cost |
| Prior art / standards adoption | 5% | 60% | ADR + in-toto/DSSE/identity/merge-queue/parity, artifact schemas, machine-validated upstream pins |

**Weighted target completion: ~58%.**
**R0-only preview completeness: ~92%.**
**L5 target: not achieved.**

Branch state: only `main` and protected `ledger`; `delete_branch_on_merge` enabled.

## Active review accounting (2026-11-24)

`docs/reviews/README.md` is the only active registry. Seven findings remain:

- **P0**: D-02 (live root-signed seat registry), D-08 (C0 grant/approval/revocation/freeze closure).
- **P1**: D-07 (issued-time `ledger_seq`, report signing key, ledger event signatures), D-12 (layer/packaging/README layout), D-13 (custody outside the agent's account), D-15 (hidden tests still share the head Python process).
- **P2**: D-06 (no `merge_group` queue, no auto-revert, unsigned ledger receipts).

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
- Adoption is runnable in one repository: `docs/operations/pilot.md` plus `scripts/pilot_preflight.py`, which refuses a self-hosting tree and lists every missing prerequisite.
- Root ownership is per deployment (ADR 0007): templates, scaffold, and doctor checks keep this repository's own root from being inherited.
- Upstream pins are machine-validated in CI; six emitted artifacts have JSON Schema contracts.

## Remaining order

1. Live root-signed seat registry and per-agent keys (operator; D-02).
2. C0 grant scope verification, RootApproval, revocation and freeze execution (D-08).
3. Report signing key and signed ledger events (needs new key material; D-07).
4. Independent hidden-test oracle outside the head process (D-15).
5. `merge_group` candidate queue, auto-revert path, signed receipts (D-06).
6. Layer/packaging/README restructure (D-12); custody outside this account (D-13).
7. Adopt profiles in zeren/doc-harness with their own roots and run a real R0 merge.

## Evidence

- Main: `d2e2785` plus this change.
- Tests: 2944 (`python -m unittest discover -s tests`), on Python 3.12 and 3.11 in CI; CI also installs the package, checks the ledger chain with git anchors, and rehearses the R1 ceremony with the pinned cosign.
- Gate self-check: `check_trust_policy.py --root-dir .` reports `ok: true`.
- No L5 claim; the ceiling is still R0-only containment with executable R1+ primitives.

Prior-art execution: in-toto Statement, DSSE envelope with PAE verification, identity port, merge-queue primitive, OPA parity corpus, and machine-validated upstream pins are implemented; SPIFFE/TUF remain design decisions in ADR 0003 and `docs/design/prior-art.md`.
