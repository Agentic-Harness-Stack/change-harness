# Page audit: docs/adr/0041-final-state-managed-control-plane.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (accepted owner direction, final-state target; v0.1 ADR 0040 remains current)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit. The header says "Accepted (owner direction), Target" and
"Implementation: none. v0.1 ADR 0040 remains the current repository authority" (L3-5).
Every decision is a target statement; the page is not presented as live. The only
labeling wrinkle is that "Implementation: none" coexists with an experimental service
package/image/Helm release, which the ADR calls an experimental skeleton elsewhere.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Accepted (owner direction), Target, 2026-12-09; amended by ADR 0042/0043/0044. Implementation: none. v0.1 ADR 0040 remains the current repository authority until the gates in this decision are met." (L3-5) | status | target | `docs/adr/0041-final-state-managed-control-plane.md:3-5`; `docs/adr/status.json` 0041 (Accepted, implementation `none`, scope `target`, amended_by 0042/0043/0044); `docs/operations/release-channels.md:1-5`. | verified | Correctly target. "Implementation: none" means no production final state; the experimental service preview exists and is not a promotion. |
| C02 | "The final architecture supports GitHub Managed (public), self-hosted GitLab (private), Remote UI, user-owned reviewers, and a hermetic gate. The first live PPTForge PR runs the final policy at R3; R0/R1/R2 are risk classes and later canaries, not rollout gates. No shadow advisory phase." (L43-47) | product/rollout | target | Same page L13-17, L43-47; `docs/adr/0042-final-state-authority-and-rollout.md:60-66,76-77`; `docs/program-status.md:5-10`; `docs/operations/pilots/final-sandbox.md`. | verified | Target is explicit and matches ADR 0042. It directly supersedes ADR 0005's R1-first wording (separate page finding). |
| C03 | "The gate remains hermetic. `verify`, admission, permit, receipt, and root code must not import the control plane, FastAPI, a forge SDK, or any server dependency. The gate remains usable offline and in CI without a control-plane process." (L48-52) | architecture | target/current constraint | `tests/test_control_plane_import_boundary.py:42`; `tests/contract/pins/test_gate_import_closure.py`; core `pyproject.toml:36` points server installs to `services/control-plane`; no server dependency in the core package closure. | verified | The boundary is implemented and tested. It is a current safety property that the target keeps. |
| C04 | "Full control plane is a separate service package/runtime target in this repository ... `change-harness-control-plane` package, with a server entrypoint and `deploy/control-plane` Dockerfile; the helm chart target belongs there too ... one version/release/SBOM/manifest/chart ... not shipped in the core wheel." (L53-65) | packaging/release | target | `services/control-plane/pyproject.toml:6-7,36-41` (package, entrypoints, `server` extra); `deploy/control-plane/Dockerfile`; `deploy/control-plane/helm/change-harness/`; `.github/workflows/release.yml:36,77,115,143,153`; live `v0.1.0.dev0` assets include the control-plane wheel, Helm chart, signer, publisher, merger (prerelease, 2026-12-10). | verified | Package/runtime target is structurally implemented; production service, tenancy, HA, and one formal product manifest remain target. |
| C05 | "Managed App must be split into an adjudicator (`checks:write`, no `contents:write`) and a merger (`contents:write`, no `checks:write`). The App private key is app-global, held in an HSM/KMS by a separate signer/publisher; installation access tokens are per installation/environment." (L66-74) | authority/custody | target | `root/apps.yaml:1-40` (adjudicator App 5871655 checks:write/contents:read; merger App 5875157 contents:write/checks:read, no check creation); `docs/adr/0044-managed-app-key-custody-and-merge-authority.md:29-33`; `services/signer/README.md`; `docs/operations/release-channels.md:40-50` (Managed App HSM/KMS not implemented; signer uses mounted PEM for self-hosted/private). | verified | The adjudicator and merger split is current. App-global HSM/KMS custody is target and explicitly a non-claim today, so public Managed App qualification is blocked. |
| C06 | "Remote UI may show evidence/audit and draft repo/reviewer/grant requests, but it cannot sign or activate grants, approve, or merge. It never receives consumer root keys, reviewer keys, reviewer model tokens, App private keys, or private-deployment GitLab tokens." (L75-80) | authority/boundary | target | `services/control-plane/src/control_plane/remote_ui/web.py:1339-1844` (login, callback, UI, config, evidence, audit, logout routes only); `services/control-plane/src/control_plane/clients.py` has no merge method; `docs/design/control-plane/final-control-plane-service.md:73,91-93,121`; `docs/operations/release-channels.md:35-38`. | verified | The skeleton has no approve/merge/grant-activation route and no service-held key. Drafting is not implemented, so the positive half is target only. |
| C07 | "Reviewers, their model tokens, runners, keys and costs are user-owned. No managed reviewer pool is part of the final state. Reviewer review and signing must be isolated from PR-head code." (L81-83) | product/policy | target | `docs/operations/release-channels.md:55-60` (managed reviewer pools out of scope); `docs/design/architecture/factory-product-consumer.md:1-10` (managed mode target; no managed reviewer pool); admission/attestation architecture does not provision a pool. | verified | Consistent across the product docs. No managed reviewer pool exists; isolation is target design. |
| C08 | "The trusted publisher must verify a gate-signed permit/evidence for the exact repo/base/head/tree before publishing success; it cannot publish green from an injected control-plane Decision ... The publisher does not merge; host-native auto-merge/queue executes merges." (L84-88) | authority/verification | target | `services/publisher/README.md:1-20`; `services/publisher/src/publisher/__init__.py:206-304,453`; `src/change_harness/verification/publisher.py:94,1178,1227`; `services/merger/README.md:1-20`; `docs/operations/release-channels.md:52-54` (publisher/merger packages exist; interfaces not live-wired). | verified | The package-level verifier/publisher and merger split matches the target. Live wiring is absent, as the release note says. |
| C09 | "Evidence. Base-ref tests run in host CI from trusted base-owned configuration; hidden suite remains optional and owner-maintained. Evidence binds base/head/tree/policy/digests, attestation TTL/epoch/revocation, and is replayable. `r3.py` presence checks are not cryptographic authority." (L89-92) | evidence | target | `.github/workflows/base-ref.yml:64-96` (trusted base checkout overlay); `gate/admission-tests` run from `ref: main` at `verdict.yml:89,250-255`; `src/change_harness/review/r3.py:708` (grant signature "not cryptographically verified here"); base permit binds base/head/tree/policy/evidence/epoch (`git show 2420fd8:src/change_harness/verification/permit.py:143-174`). | verified | Base-ref evidence, main-controlled hidden execution, and the r3.py caveat are verified. "Hidden suite remains optional" conflicts with ADR 0005's R1 hidden/verification requirement; this needs one target statement. |
| C10 | "No shadow product. All pre-live rehearsal happens in disposable/sandbox repos. PPTForge is not put into an advisory/shadow period. The first live PR is enforced. If final-state evidence is not ready, do not enable PPTForge." (L93-96) | rollout | target | `docs/adr/0042...:60-66,76-77`; `docs/program-status.md:5-10`; `docs/operations/pilots/final-sandbox.md`; `.github/workflows/policy-shadow.yml` exists but is policy-shadow CI, not a PPTForge advisory phase. | verified | The no-shadow decision is explicit. The only "shadow" named in workflows is policy shadowing, not a product phase. |
| C11 | "#672 (required verdict/root-approval check) is a hard acceptance gate. The v0.1 no-root preview is not evidence that the root-backed path was exercised." (L97-99) | authority/live control | target | Live ruleset 27826412 on 2026-12-10 requires only `test`, `test-311`, `ledger-integrity`; bypass actor User 206904126 has `bypass_mode: always`; no verdict/root check. `gh issue view 672` is CLOSED/COMPLETED. `docs/adr/0037-no-root-reference-bootstrap.md:3-27`; no private root key tracked. | not-applicable | Target precondition correctly not implemented. This is the single hard blocker for the final state and for R3. |
| C12 | "Product and edition model. `change-harness` is one product repository and one build. The open-source base includes the hermetic core and the control-plane service package; commercial/enterprise features are a private, license-gated overlay compiled in the same build system and shipped with the same version/release/SBOM/manifest/chart." (L100-108) | product/packaging | target | Same page L33-39, L100-108; `docs/adr/0043-hosted-service-contract-and-security.md:84-87`; no overlay tree or license-gate implementation was found. | not-applicable | Valid owner product direction; no overlay code exists and the "one SBOM/manifest" artifact is not yet a single formal product manifest. |
| C13 | Consequences: "v0.1 remains honestly described as the current repository state until this ADR's implementation gates pass; this ADR is a target authorization, not a claim that the final state is live ... Directory moves and production service creation require their own security review and, where they touch pins, a C0 lock update." (L112-126) | status/process | target | `docs/operations/release-channels.md:1-5,28-60`; `docs/program-status.md:5-30`; status.json 0043/0044 target/implementation none. | verified | The consequences are accurate and the experimental release is not presented as promotion. The production/security gates remain unmet. |

## Findings

- The final-state target is coherent and materially implemented at the package boundary:
  the hermetic gate test, the separate `change-harness-control-plane` package with a
  `server` extra, the Dockerfile/Helm chart, the adjudicator and merger App split, and the
  publisher/merger packages all exist. What does not exist is production readiness:
  HSM/KMS App-key custody, live publisher/merger wiring, tenancy/HA, GitLab UI, and the
  ADR 0043 gates.
- C11 is the hard blocker. The live ruleset still requires only `test`, `test-311`, and
  `ledger-integrity`, with an `always` bypass; #672 is closed without applying the
  verdict/root check. The final state cannot claim R3 until that control and the root
  ceremony exist.
- C05: the App split is real in `root/apps.yaml`, but the Managed App HSM/KMS path is a
  documented non-claim. The signer package currently consumes a mounted PEM. A public
  project-owned Managed App must wait for HSM/KMS custody and the ADR 0044 review.
- C06: the Remote UI boundary is respected in the skeleton (no approve/merge/sign
  routes), but the target "draft requests" capability is not implemented. This is not a
  security regression; it is unimplemented target scope.
- C08: publisher/merger packages implement the "verify, do not decide/merge" split, but
  the release channel says interfaces are not live-wired. Package presence must not be
  read as production behavior.
- C09: "hidden suite remains optional" is in tension with ADR 0005's R1 requirement for
  hidden/verification tests. The target needs one statement: hidden tests mandatory for
  R1+ or optional per owner policy.
- C12: the enterprise overlay is an owner product decision with no code. The page's
  constraint that the overlay must not alter the gate trust boundary is the right guard,
  but it is unenforced until an overlay exists.
- Target claims correctly not implemented (not stale): C11 (#672), C05 HSM/KMS custody,
  C08 live wiring, C09 optional hidden-suite wording, C12 overlay, and the production
  service/HA/tenancy/GitLab items.

## Dependencies and blockers

- #672/ruleset and the root ceremony (no active root; ADR 0037 exception).
- ADR 0043 security review gates G1-G11; production credentials/traffic require them.
- HSM/KMS App-key custody and a separate signer/publisher; current signer uses a mounted
  PEM for self-hosted/private deployments.
- Managed App registration/qualification split; current Apps are repository-scoped.
- Live publisher/merger wiring; host publication and merge drills.
- Multi-tenant service, persistence/HA, Remote UI auth/tenancy, and private GitLab.
- Two sandbox rehearsals and rollback/break-glass evidence before the first live R3 PR.
- Release freeze: the `v0.1.0.dev0` prerelease is a recorded exception and does not
  authorize another release or a production claim.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The adoption gap (Managed App, hosted UX, private GitLab, user-owned reviewers) is real and the final-state shape is coherent. |
| Authority/security fit | adequate | Hermetic gate, no service keys, split adjudicator and merger, and publisher verification fit. HSM/KMS custody, tenancy, and live wiring are unresolved. |
| Advancedness | strong | The service/core split, permit-bound publisher, and one-build edition model are advanced and well specified. |
| Dependency readiness | weak | #672, root ceremony, HSM/KMS, ADR 0043 gates, live wiring, HA/tenancy, and GitLab are all missing. |
| Operability | weak | No production service/HA/tenancy or Managed App custody; the experimental preview is single-tenant/single-node. |
| Alternatives | adequate | Separate-repository, shadow-phase, gate-library-only, and managed-pool alternatives are all explicitly rejected with reasons. |
| Cost/benefit | high but large | The target is the product's commercial surface, but the remaining security/deployment work is multi-phase and owner-funded. |

## Proposed disposition

- `recommendation`: **implement-later** (the accepted target is valid; implementation is
  gated, not redesigned).
- `drift_type`: `valid-unimplemented` for C05 custody, C08 live wiring, C11 #672, C12
  overlay, and the production service. C09's "optional" hidden suite is a target
  inconsistency to resolve.
- `repair_target`: implementation and process; the ADR itself needs only the C09
  clarification.
- `owner_decision`: yes for the #672/ruleset change, HSM/KMS custody, protected
  environment/secret boundary, and the production security review.
- Prerequisites: (a) apply #672 and remove/scope the `always` bypass; (b) complete the
  ADR 0043 security review G1-G11; (c) implement Managed App HSM/KMS custody and live
  publisher/merger wiring; (d) rehearse sandbox twice and record rollback/break-glass;
  (e) decide hidden-suite mandatory vs optional for R1+.
- Next action: Architecture Review Group packet below. No source, design, workflow, root,
  ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-02.
- **Pages/claims**: `adr/0041` C05, C08, C09, C11, C12; related `adr/0042`/`0043`/`0044`
  and `operations/release-channels`.
- **Decision requested**: Approve the staged path to the final-state service, or keep the
  target advisory until #672 and the security gates pass?
- **Options**:
  - A. Keep the target; sequence #672 -> root ceremony -> ADR 0043 security review ->
    HSM/KMS -> live publisher/merger -> sandbox rehearsal -> PPTForge R3.
  - B. Narrow the first implementation to the experimental single-tenant service and
    defer Managed App/Remote UI/GitLab until after R3.
  - C. Pause the final-state implementation until the owner re-approves the product /
    edition model.
- **Evidence**: hermetic boundary and package split verified; #672/ruleset live gap;
  HSM/KMS non-claim; release freeze/experimental prerelease; ADR 0043 gates.
- **Recommendation (proposed)**: A, with explicit "no production claim" until every gate
  has evidence; C09 hidden-suite status resolved before R3.
- **Decision owner**: owner + architecture/security/delivery review; owner sign-off for
  the authority and key-custody changes.

---

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(prior audit base `2420fd8`). Read the current page, ADR 0042, `status.json`,
`docs/adr/README.md`, the Phase B kit/examples, and the policy-calibration code.
No source, design, root, workflow, or other page was modified; only this
addendum was appended.

### Claim status

| ID | Prior status | Current status | Evidence | Remaining gap |
|---|---|---|---|---|
| C01 | verified | fixed | `docs/adr/0041-final-state-managed-control-plane.md:3-8` now records the 2026-12-10 owner clarification; `docs/adr/status.json` 0041 note includes it; still Accepted/target/implementation `none`. | The clarification has no separate owner-decision artifact; authority rests on the ADR/status edits. |
| C02 | verified | fixed by rewrite | The old R3-first claim is replaced: `:21-31,51-57` say the product supports R3, a consumer may truthfully have no R3 path and deploy at an R2 ceiling, and PPTForge Phase B is such a consumer deployment. Matching docs: ADR 0042:65-77; `docs/program-status.md:12-24`; `docs/operations/release-channels.md:7-18`; `docs/operations/pilots/pptforge-pilot.md:3-15`. Examples: `examples/pptforge/phase-b/consumer.policy.json:6` (`risk_ceiling: R2`), `examples/pptforge/profiles/r2.json:71` (`autonomy_ceiling: R2`). Contract test: `tests/contract/docs/test_pptforge_policy_reconciliation.py:58-123`. | "PPTForge Phase B is such a consumer deployment" is target-only; the pilot is not live (`docs/operations/pilots/pptforge-pilot.md:3,461`). |
| C03 | verified | verified; evidence path moved | The gate import boundary is still tested, but the prior path `tests/test_control_plane_import_boundary.py` no longer exists; current paths are `tests/contract/architecture/test_control_plane_import_boundary.py` and `tests/contract/pins/test_gate_import_closure.py`. | Update the evidence pointer; no claim change. |
| C04 | verified | verified unchanged | `services/control-plane/pyproject.toml`, `deploy/control-plane/Dockerfile`, Helm chart, and release workflow are unchanged in substance. | Production service/tenancy/HA/one formal manifest remain target. |
| C05 | verified | verified unchanged (target) | `root/apps.yaml:1-30` still splits adjudicator 5871655 (`checks: write`, `contents: read`) and merger 5875157 (`contents: write`, `checks: read`); ADR 0044 HSM/KMS custody remains target. | Managed App HSM/KMS custody is a documented non-claim. |
| C06 | verified | verified unchanged (target) | `services/control-plane/src/control_plane/remote_ui/web.py` still has no approve/merge/grant-activation route; `clients.py` has no merge method. | Draft-request capability remains unimplemented target scope. |
| C07 | verified | verified unchanged (target) | `docs/operations/release-channels.md` still excludes managed reviewer pools; admission/attestation architecture does not provision a pool. | Isolation from PR-head code remains target. |
| C08 | verified | verified unchanged (target) | `services/publisher/src/publisher/__init__.py:24,256` still verifies publisher input; publisher/merger remain separate packages. | Live wiring is still absent, as release-channels records. |
| C09 | verified | still open | `:99-101` still says "hidden suite remains optional and owner-maintained"; ADR 0005:54-57,75 requires hidden/verification tests at R1 and hidden tests at R2; the pilot keeps the hidden suite disabled on both tracks (`docs/operations/pilots/pptforge-pilot.md:21-34,70-76`). | One policy statement is still needed: hidden tests mandatory for R1/R2 or optional per owner policy. |
| C10 | verified | fixed by rewrite | `:103-108` now enforces the first live PR "at the deployment's declared ceiling", allows a consumer R2 ceiling, and keeps no-shadow/sandbox/rollback. `docs/operations/final-e2e.md` and the pilot doc match. | No remaining wording conflict; live R3/R2 activation remains gated. |
| C11 | verified | verified unchanged (hard blocker) | Live ruleset 27826412 still requires only `test`, `test-311`, `ledger-integrity`, with an `always` bypass; #672 is CLOSED (2026-12-09) without applying the control. | The root/verdict check and root ceremony remain the hard acceptance gate. |
| C12 | not-applicable | unchanged | No overlay tree or license-gate implementation was found; the one-SBOM/manifest claim remains target. | Valid owner direction, no code. |
| C13 | verified | fixed | Consequences `:133-140` now state that an R2 Phase B deployment makes no R3 claim and does not satisfy the release-freeze condition; `:133-136` keeps v0.1 as the honest current state. | Release freeze remains until PPTForge has a real R3 change live. |

### Fixed claims

- C01/C02/C10/C13 are fixed by the #807 rewrite: the page no longer claims an
  R3-first mandatory rollout. It now separates product R3 capability from
  consumer policy, and the R2 ceiling is pinned by examples and a contract test.
- The 2026-12-10 clarification is consistently repeated in ADR 0042, the status
  registry/README, program status, release channels, the pilot page, and the
  final-e2e page.

### Remaining contradictions

- C09 remains a cross-page contradiction with ADR 0005's R1/R2 hidden-test
  requirements; the pilot's disabled hidden suite makes the "optional" wording
  more visible, not resolved.
- C11 remains the hard blocker: #672 is closed but the live ruleset still lacks
  the verdict/root-approval check and keeps the `always` bypass.
- C05/C08/C12 remain valid target gaps (HSM/KMS custody, live publisher/merger
  wiring, enterprise overlay), not contradictions.
- C02's "PPTForge Phase B is such a consumer deployment" must be read as target;
  the pilot status is explicitly "not live".

### New claims needing audit

- The 2026-12-10 owner clarification (product R3 capability, consumer R2
  ceiling, no consumer R3 claim) is a new authority claim. It is verified across
  the docs/examples/test, but there is no separate dated owner artifact; the
  audit trail is the ADR/status/README edits themselves.
- "A real PPTForge R3 change live remains the release-freeze condition" is
  verified against `docs/operations/release-channels.md:7-18` and
  `docs/program-status.md:23-30`; the recorded `v0.1.0.dev0` exception does not
  lift the freeze.
- "First live PR at the deployment's declared ceiling" is verified against
  `docs/operations/final-e2e.md` and the pilot page.
- C03's evidence pointer is newly stale (test moved under `tests/contract/`).
