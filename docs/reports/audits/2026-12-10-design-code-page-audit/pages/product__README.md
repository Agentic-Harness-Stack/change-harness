# Page audit: docs/product/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (product definition; current v0.1 remains R0-only)
Audit state: design-judged
Doc reader: Kilo (batch4-target-3)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: explicit and correct. L3 says "Status: target product documentation;
current v0.1 remains R0-only." The final product, editions, and delivery targets
are stated in the future/target sense, and the page links the current status to
`docs/program-status.md`, which says ADR 0041-0044 are target and not live. The
page does not present the hosted service, Managed App, Remote UI, or GitLab
deployment as current.

Code evidence is read at base `2420fd8`; the working tree is `c632d80`.
Post-base changes are noted only where they move a dependency.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: target product documentation; current v0.1 remains R0-only." (L3) | status | target/current | Same page L3; `root/authority.yaml:19-24` (`current_mode: R0-only-preview`, ceiling R0); `docs/program-status.md:3-10,16-17`. | verified | Correct split. |
| C02 | "Final product: one repository, hermetic gate, control-plane service, Managed App, Remote UI, private GitLab." (L5-6) | product scope | target | Monorepo contains `src/change_harness` and `services/control-plane`; the gate import boundary is tested (`tests/test_control_plane_import_boundary.py:19-37`); service package/entrypoints exist (`services/control-plane/pyproject.toml:6-7,36-41`); `deploy/control-plane/Dockerfile` and Helm chart exist; adjudicator and merger Apps are split (`root/apps.yaml:3-36`); Remote UI routes exist (`services/control-plane/src/control_plane/remote_ui/web.py:1349-1845`); GitLab adapter/template exist (`src/change_harness/hosts/gitlab.py`, `templates/hosts/gitlab/gitlab-ci.yml`). | verified | The target is structurally present at the package/adapter level. Production service, Managed App custody, and live GitLab are not. |
| C03 | "Editions: open-source base and a private, license-gated enterprise overlay in the same build." (L7-8) | product/edition model | target | Page L7-8; `docs/adr/0041...:100-108`; `docs/adr/0043...:82-88`. No license-gate code, overlay package, or edition manifest was found; repository "overlay" hits are consumer policy overlays, not the enterprise overlay. | not-found | Valid owner direction, but no implementation or build/licensing design exists. This is the page's main unimplemented sub-claim. |
| C04 | "Current status: [program status] (../program-status.md)." (L9) | link/status | current | `docs/program-status.md:3-10,26-28` exists and says the final-state target is not live; current authority remains ADR 0040. | verified | Link resolves; current status is accurately delegated. |
| C05 | "Product boundary: [factory, product, and consumer modes] (../design/architecture/factory-product-consumer.md)." (L10) | link/architecture | current | `docs/design/architecture/factory-product-consumer.md:3-7` exists; says managed mode is the final-state target, not live in v0.1, and no managed reviewer pool. | verified | Link resolves; boundary is correct. |
| C06 | "Hosted service target: [control-plane design] (../design/control-plane/final-control-plane-service.md)." (L11) | link/status | target | `docs/design/control-plane/final-control-plane-service.md:3-43` is a target specification; it says the production API, multi-tenant service, HA, Managed App HSM/KMS, live OAuth traffic, and §6.3 gates are unimplemented. | verified | Link resolves; target status matches. |
| C07 | "Delivery target: [service domain] (../service/README.md) and [security domain] (../security/README.md)." (L12-13) | link/status | target/current | `docs/service/README.md:3-4` says target service, current experimental skeleton; `docs/security/README.md:3` says current security reference plus final-state target. | verified | Links resolve. The security page's HSM/KMS sentence is broader than the current implementation (see Findings). |
| C08 | "See [ADR 0041] (../adr/0041-final-state-managed-control-plane.md), [ADR 0042] (../adr/0042-final-state-authority-and-rollout.md), and [ADR 0043] (../adr/0043-hosted-service-contract-and-security.md)." (L15-17) | authority/navigation | current | All three ADRs exist and are Accepted target: `docs/adr/0041...:3-5`; `docs/adr/0042...:3`; `docs/adr/0043...:3`. ADR 0044 (Managed App key custody/merge authority) is not linked, though the page names the Managed App. | verified | Navigation gap: add ADR 0044. The page already names the Managed App, whose controlling custody decision is 0044. |
| C09 | "one repository" and "same build" (L5-8) | packaging/release | target | `.github/workflows/release.yml:29-39` derives one version from `pyproject.toml` and builds the core plus `services/control-plane`, `signer`, `publisher`, and `merger` from one tag; the packages are in one repository. | verified | One repository/one build is structurally present. A single formal product SBOM/manifest is still not established (ADR 0041 target). |
| C10 | "hermetic gate" (L5) | architecture/security | current constraint | `tests/test_control_plane_import_boundary.py:19-37` probes that the core import closure does not load `control_plane`, FastAPI/Starlette/uvicorn, githubkit, gitlab, jwt, or requests. | verified | Current safety property holds at base. |
| C11 | "Managed App" as part of the final product (L5-6). | product/authority | target | `root/apps.yaml:3-36` splits adjudicator (`checks:write`, no `contents:write`) and merger (`contents:write`, no `checks:write`). ADR 0041:66-74 and ADR 0044 define app-global HSM/KMS custody, per-installation tokens, and vendor trust. `docs/operations/release-channels.md:39-41` says Managed App HSM/KMS is not implemented; `docs/program-status.md:26-28` lists it as not implemented/claimed. | not-applicable | Target only. The App split exists; public Managed App custody and qualification do not. |
| C12 | "Remote UI" as part of the final product (L5-6). | product/authority | target | Remote UI route functions exist (`services/control-plane/src/control_plane/remote_ui/web.py:1349-1845`); the client module says there is no merge, approval, or grant authority (`services/control-plane/src/control_plane/clients.py:10`). Production multi-tenant auth/tenancy/HA are target (`final-control-plane-service.md:32-43`). | not-applicable | A read-only single-tenant experimental UI exists; the production Remote UI target is not live. |
| C13 | "private GitLab" as part of the final product (L5-6). | product/host | target | `src/change_harness/hosts/gitlab.py:60` and `templates/hosts/gitlab/gitlab-ci.yml:1-3` exist; `docs/operations/release-channels.md:37-44` lists GitLab UI as not live and `docs/program-status.md:26-28` lists GitLab UI/G1-G11 as not implemented. | not-applicable | Adapter/template exist; no live private-GitLab webhook/runner/merge-train path is claimed. |
| C14 | "current v0.1 remains R0-only" (L3). | current status | current | `root/authority.yaml:19-24`; `docs/program-status.md:8-10` (#672 not applied; ruleset lacks verdict/root check). | verified | Current R0-only status is correct. |

## Findings

- The page is correctly labeled and mostly a target index. The final product,
  editions, and delivery links match the accepted target ADRs. The page does
  not overclaim current production behavior.
- C02/C09/C10: the product architecture is materially present. The gate import
  closure test, the separate `change-harness-control-plane` package with a
  `server` extra, `deploy/control-plane` Dockerfile/Helm assets, the
  adjudicator and merger App split, read-only Remote UI routes, and the GitLab
  adapter/template all exist. One release workflow builds the core and service
  packages from one version/tag. That is real structural progress, not just
  prose.
- C03 is the main unsubstantiated product claim. "A private, license-gated
  enterprise overlay in the same build" has no overlay package, no license
  gate, no edition manifest, and no build integration beyond the ADR paragraph.
  The repository's "overlay" matches are consumer policy overlays, not an
  enterprise edition. This needs an owner decision and a build/licensing design
  before it can be treated as product scope.
- C11/C12/C13: the target components are not production-ready. Managed App
  HSM/KMS custody, live publisher/merger wiring, multi-tenant service/HA/GitLab
  UI, and ADR 0043 gates G1-G11 are explicitly unimplemented
  (`docs/program-status.md:26-28`; `docs/operations/release-channels.md:37-44`).
  The page's target label is correct; this is not stale documentation.
- C08: ADR 0044 is missing from the "See" list even though the page names the
  Managed App. The custody/merge-authority decision is the controlling ADR for
  that component. Add it to the page.
- C07: `docs/security/README.md:7` says "App private keys stay in an external
  HSM/KMS signer" without a target qualifier, while
  `docs/operations/release-channels.md:39-41` says the Managed HSM/KMS path is
  not implemented and the current signer uses a mounted PEM. This is an
  adjacent security-page defect; the product page only links it, but the
  product/index chain should not imply current HSM/KMS custody.
- C09: the one-build claim is supported by the release workflow, but a single
  formal product SBOM/manifest/chart is still an ADR 0041 target. Do not read
  the presence of multiple built packages as the final one-artifact contract.
- Target claims correctly not implemented (not stale): C03, C11, C12, C13, and
  the production half of C02/C06. C08 is a navigation omission, not a state
  claim.

## Dependencies and blockers

- ADR 0041/0042/0043/0044 are Accepted target; ADR 0040 remains current. #672,
  the root ceremony, and ADR 0043 §6.3 gates G1-G11 block production
  credentials/traffic (`docs/operations/release-channels.md:43-55`).
- Managed App HSM/KMS custody, app registration/qualification, and a separate
  signer/publisher; the current signer is a mounted-PEM self-hosted/private
  path.
- Live publisher/merger wiring, multi-tenant service/HA, Remote UI auth/tenancy,
  and private GitLab UI/webhook/runner.
- An owner decision and build/licensing design for the enterprise overlay; no
  overlay/license-gate code exists.
- Add the ADR 0044 link to the product page. The adjacent `security` page needs
  its HSM/KMS current/target wording repaired.
- A single formal product SBOM/manifest/chart remains target; release freeze is
  in effect and the `v0.1.0.dev0` prerelease is an experimental exception.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The product surface gap (Managed App, hosted UX, private GitLab, editions) is real and the final-state shape is coherent. |
| Authority/security fit | adequate | The hermetic gate, no service keys, adjudicator and merger split, and Remote UI reader/drafter boundary fit. HSM/KMS custody, tenancy, and live wiring are unproven. |
| Advancedness | adequate | The one-repository/one-build service model and separate package/runtime are advanced; the page itself is an index. |
| Dependency readiness | weak | #672/root, ADR 0043 G1-G11, HSM/KMS, live publisher/merger, HA/tenancy, and GitLab are all missing. |
| Operability | weak | The experimental service is single-tenant/single-node; production operations, SLOs, and Managed App custody are target. |
| Alternatives | adequate | Separate-repository, shadow-phase, gate-library-only, and managed-pool alternatives are rejected in ADR 0041/0042/0043. |
| Cost/benefit | high but large | The product target is the commercial surface; the remaining security/deployment work is multi-phase and owner-funded. |

## Proposed disposition

- `recommendation`: **defer** (page disposition only: keep the target product
  index; do not rewrite it now). The product implementation itself is covered by
  ADR 0041/0043/0044 and is **implement-later**.
- `drift_type`: `valid-unimplemented` for C03, C11-C13, and the production half
  of C02/C06. C08 is a navigation gap.
- `repair_target`: doc (add ADR 0044; add a one-line non-claim for the
  license-gated overlay and Managed App custody) plus implementation elsewhere.
- `owner_decision`: yes for the enterprise edition/license model, Managed App
  custody, and production service gates.
- Prerequisites: (a) add the ADR 0044 link; (b) owner decides the
  overlay/license/edition model and its build integration; (c) complete ADR 0043
  G1-G11, HSM/KMS custody, live publisher/merger, tenancy/HA, and private
  GitLab; (d) apply #672 and complete the root ceremony; (e) repair the
  adjacent `security` page's HSM/KMS current/target wording; (f) keep the
  current R0-only label until cutover.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-07.
- **Pages/claims**: `docs/product/README.md` C03, C08, C11-C13; related
  `adr/0041`, `adr/0043`, `adr/0044`,
  `design/control-plane/final-control-plane-service`,
  `operations/release-channels`, `security/README`.
- **Decision requested**: Keep the product page as the target index and defer
  the edition/overlay and Managed App production claims until the accepted
  target gates pass, or narrow the product definition now?
- **Options**:
  - A. Keep the target page; add ADR 0044 and a non-claim for the overlay;
    defer product implementation to ADR 0041/0043/0044.
  - B. Narrow the page to the experimental single-tenant service and defer the
    Managed App/Remote UI/GitLab/edition model.
  - C. Treat the edition/overlay as an immediate owner decision and require a
    separate build/licensing design before keeping it in the product page.
- **Evidence**: C02/C09/C10 structural implementation; C03 no overlay/license
  code; C11-C13 production gaps; C08 missing ADR 0044; release channels/
  program status non-claims; R0-only authority.
- **Recommendation (proposed)**: A, with C as the prerequisite for the
  edition/overlay wording; no production claim until ADR 0043 G1-G11 and the
  root/#672 gates have evidence.
- **Decision owner**: owner + architecture/security/delivery review; owner
  sign-off for the edition model, Managed App custody, and production service.
