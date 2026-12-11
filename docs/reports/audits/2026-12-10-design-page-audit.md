# Design Audit — 2026-12-10

Status: audit record for the 53 pages present at `3472a07`; corrections landed in PR #762 (merged `00c03e6`). Seven target/research pages added later (landing authority, root-manifest lifecycle, authority philosophy, competitor adoption, external references, evidence collection, verifier provenance) are inventoried in `inventory.md` but were not part of this sweep. This is evidence, not a new implementation claim. Code/tests and the live ruleset win if this record drifts.

## Method

- Read-only audits covered authority/architecture, admission/verification, permits/hosts/control-plane, and adoption/research/history.
- Each current or mixed page was checked against code/tests and, where applicable, the live `main protection` ruleset `27826412`.
- Classification values: `consistent`, `doc stale`, `design gap`, `implementation gap`, `target-only`, `historical/research`, `owner decision`.
- Corrections were applied only for `doc stale`; target and owner-decision findings remain labeled as such.

## Page matrix

| Page | Lifecycle | Classification | Evidence / disposition |
|---|---|---|---|
| [README.md](../../design/README.md) | index | index | Navigation only; no implementation claim. |
| [admission/README.md](../../design/admission/README.md) | index | index | Directory navigation only. |
| [admission/author-principal-mapping.md](../../design/admission/author-principal-mapping.md) | current | current | Fixed: live verdict/enforce read the main-pinned `author:` key; operator variable remains unimplemented. |
| [admission/c0-standing-grants.md](../../design/admission/c0-standing-grants.md) | target | target | Engine exists (`root/grants.py`, `verify.py`); live grant artifact/loader and quorum recomputation absent. |
| [admission/r1-live-admission.md](../../design/admission/r1-live-admission.md) | target | target | R1/R2 routing is real; credential/trust-domain fields do not exist; no QuorumSpec loader; R1 blocked by absent root registry. |
| [admission/reviewer-onboarding.md](../../design/admission/reviewer-onboarding.md) | target | target | Setup cards/status are implemented; `--live`, `sign`, `export-handoff`, and candidate-digest output are target. |
| [admission/role-contract.md](../../design/admission/role-contract.md) | mixed | mixed | Fixed current wiring; reviewer attestations, RootApproval, and hidden tests are live. Remaining: provider-neutral permit fields and R0/R3 policy conflict. |
| [adoption/README.md](../../design/adoption/README.md) | index | index | Directory navigation only. |
| [adoption/adoption-experience.md](../../design/adoption/adoption-experience.md) | target | target | Added a 2026-12-10 current-state correction; the Tier 2-4 plan remains target. |
| [adoption/local-ui.md](../../design/adoption/local-ui.md) | current | current | Fixed `ch onboard`; protection criterion no longer overclaims evidence/permit verification. |
| [adoption/new-project-bootstrap.md](../../design/adoption/new-project-bootstrap.md) | current | current | Fixed verify scope: all planned phases run; tests require a declared JUnit report. |
| [adoption/provisioning-and-onboarding.md](../../design/adoption/provisioning-and-onboarding.md) | target | target | Fixed lightweight seed description; the unified onboarding state machine remains target. |
| [architecture/README.md](../../design/architecture/README.md) | index | index | Directory navigation only. |
| [architecture/directory-structure.md](../../design/architecture/directory-structure.md) | historical | historical | Rewritten as a historical migration rationale; current tree is authoritative. |
| [architecture/factory-product-consumer.md](../../design/architecture/factory-product-consumer.md) | mixed | mixed | Fixed: one product repository, not a separate service repository; managed mode remains target. |
| [architecture/repository-layout.md](../../design/architecture/repository-layout.md) | current | current | Fixed test/ceremony paths, Node 3-target CI, ledger protection truth, and root protection wording. |
| [architecture/runtime-contract.md](../../design/architecture/runtime-contract.md) | current | current | Fixed implemented/remaining list; YAML/`ch init`, image digest, and permit integration remain target. |
| [architecture/source-layout.md](../../design/architecture/source-layout.md) | transitional | transitional | Slice 0 landed; later domain/test moves are owner-authorized/experimental; ADR 0039 remains Proposed. |
| [authority/README.md](../../design/authority/README.md) | index | index | Directory navigation only. |
| [authority/c0-and-root.md](../../design/authority/c0-and-root.md) | current | current | Fixed embedded-root tree, forge-lock target status, and nonce replay gap; documented that ceremony `.ps1` files are neither pinned nor in the unpinned set. |
| [control-plane/README.md](../../design/control-plane/README.md) | index | index | Directory navigation only. |
| [control-plane/final-control-plane-service.md](../../design/control-plane/final-control-plane-service.md) | target | target | Added current-state corrections for SQLite auth, signer-only custody, 33-file service, and current routes; production target remains. |
| [coverage-matrix.md](../../design/coverage-matrix.md) | governance | governance | Updated hidden-test oracle status; gaps remain named. |
| [history/README.md](../../design/history/README.md) | index | index | Directory navigation only. |
| [history/a1-evidence.md](../../design/history/a1-evidence.md) | historical | historical | Fixed authority banner: ADR 0040 is current; 0042/0044 are target. |
| [history/branch-hygiene.md](../../design/history/branch-hygiene.md) | historical | historical | Historical record; no current claim. |
| [history/console-ia.md](../../design/history/console-ia.md) | historical | historical | Historical console design; current console is `local_ui` v1. |
| [history/lightweight-enforce.md](../../design/history/lightweight-enforce.md) | historical | historical | Status now records later enforcement implementation; ADR 0040 still governs. |
| [history/production-secrets.md](../../design/history/production-secrets.md) | historical | historical | Historical record; no current claim. |
| [history/r0-smoke.md](../../design/history/r0-smoke.md) | historical | historical | Historical record; no current claim. |
| [history/retirement-without-key.md](../../design/history/retirement-without-key.md) | historical | historical | Status now records existing classification code and deferred v0.1 authority. |
| [history/root-establishment.md](../../design/history/root-establishment.md) | historical | historical | Status now records existing code and ADR 0040 deferral. |
| [history/root-lifecycle.md](../../design/history/root-lifecycle.md) | historical | historical | Status now records compromised epoch implementation and deferred recovery path. |
| [history/setup-experience.md](../../design/history/setup-experience.md) | historical | historical | Rewritten as historical/duplicate: the wizard never landed; current `ch reviewer setup` is the reviewer-plan command. |
| [history/signature-choice.md](../../design/history/signature-choice.md) | historical | historical | Historical record; no current claim. |
| [hosts/README.md](../../design/hosts/README.md) | index | index | Directory navigation only. |
| [hosts/gh-aw-integration.md](../../design/hosts/gh-aw-integration.md) | target | target | Target integration; canonical module is `src/change_harness/hosts/gh_aw.py`, not the flat shim. |
| [hosts/host-adapters.md](../../design/hosts/host-adapters.md) | mixed | mixed | Fixed active base-ref copy and target-only publisher claim; GitLab is commit-status only; Gerrit is shape-only. |
| [permits/README.md](../../design/permits/README.md) | index | index | Directory navigation only. |
| [permits/ledger.md](../../design/permits/ledger.md) | current | current | Fixed ledger protection/CONSUMED/event schema; write protection and event signing remain gaps. |
| [permits/mechanism-token.md](../../design/permits/mechanism-token.md) | current | current | Fixed token precedence per workflow: pr/enforce/verify accept optional onboarding App token, then `mechanism_token`, then `github.token`; verdict has no onboarding App token input. |
| [permits/merger-identity.md](../../design/permits/merger-identity.md) | current | current | Fixed direct squash merge; auto-merge/merge queue are target; external-id binding remains. |
| [permits/permit-signing.md](../../design/permits/permit-signing.md) | current | current | Fixed local-CLI trust distinction and audit-field sources; ledger is hash-chained but unsigned. |
| [research/README.md](../../design/research/README.md) | index | index | Directory navigation only. |
| [research/design-references.md](../../design/research/design-references.md) | research | research | Reference list; no live claim. |
| [research/oss-integration-backlog.md](../../design/research/oss-integration-backlog.md) | research | research | Fixed contradictory readiness snapshot; current readiness is 12 P0 candidates, 0 gaps. |
| [research/prior-art.md](../../design/research/prior-art.md) | research | research | Addendum dated/historical; obsolete gate-classification must-fix removed. |
| [research/upstream-adoption.md](../../design/research/upstream-adoption.md) | research | research | Fixed compatibility status: OPA shadow-only, in-toto format-only. |
| [verification/README.md](../../design/verification/README.md) | index | index | Directory navigation only. |
| [verification/keyless-signing-mode.md](../../design/verification/keyless-signing-mode.md) | current | current | Fixed cross-mode admission counting: currently unenforced target constraint; POC claim marked historical. |
| [verification/transparency-modes.md](../../design/verification/transparency-modes.md) | current | current | Fixed mode recording as target; online verification is standalone and not admission-wired. |
| [verification/trusted-verifier.md](../../design/verification/trusted-verifier.md) | current | current | Fixed hidden-oracle, ledger hash-chain, RootApproval, merge-group, and live-ruleset status. |
| [verification/verification-profile.md](../../design/verification/verification-profile.md) | current | current | Fixed CI line/counts, supply-check status, and starter-profile paths. |

## Cross-cutting findings

- **Live governance:** required checks are `test`, `test-311`, `ledger-integrity`; the main ruleset has an `always` user bypass and no `change-harness/verdict`/root-approval check. `ledger protection` ruleset `27869340` had no rules and `GET rules/branches/ledger` returned `[]` on 2026-12-10. #672 is closed without applying the control. This is an owner decision/implementation gap, not a docs fix.
- **Authority:** no active root key in the reference repo; `root/forge.lock` and drift enforcement are target-only; root-approval nonce replay is not implemented; ceremony `.ps1` files are not in the pinned set. Owner decisions: root key, C0 quarantine, ADR 0039 ratification.
- **Admission:** reviewer attestation admission, RootApproval verification/upload, and hidden tests are wired; provider-neutral permit fields are not. R1 remains blocked by the absent root-signed registry and admission variables. R0-only `authority.yaml` conflicts with R3-unrestricted policy (G-02).
- **Verification:** hidden-test oracle exists with D-15 same-interpreter residual; ledger events are hash-chained but unsigned (G-07); no live receipt producer (D-19); merge-group check exists but is not required; online transparency mode is not admission-wired (OSS-033).
- **C0 grants:** engine exists, but no live grant artifact/loader, no signature/quorum recomputation in that path, and no structural no-test-change enforcement.
- **Docs hygiene:** historical pages are labeled; research snapshots are dated; target pages are not presented as live. No page met the delete-only criterion, so obsolete material was rewritten or labeled, not silently removed.

## Validation

```bash
PYTHONPATH=src python -m unittest \
  tests.contract.docs.test_design_inventory \
  tests.contract.docs.test_design_truth \
  tests.contract.docs.test_docs_index \
  tests.contract.docs.test_docs_layout \
  tests.contract.docs.test_docs_integrity
python tools/check_docs_integrity.py --root .
git diff --check
```
