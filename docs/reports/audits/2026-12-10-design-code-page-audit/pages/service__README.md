# Page audit: docs/service/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target service documentation (current service is an experimental single-tenant slice; the page is an index/role map, not a live contract)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — §Status says "target service documentation; the current service is an experimental skeleton." The only stale word is "skeleton": the experimental service is now 33 source files with durable SQLite/OAuth/Remote UI slices, not the old 18-file skeleton.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: target service documentation; the current service is an experimental skeleton." (L3-4) | status | current + target | The service is experimental/quarantined (ADR 0040; ADR 0043 implementation note); it is no longer the pre-slice 18-file skeleton — 33 source files under `services/control-plane/src/control_plane`. | partial | "Skeleton" understates the current experimental slice; "experimental" is correct. |
| C02 | "`services/control-plane` ... webhooks, publication intake, tenant-scoped Remote UI reads ... no App/root/reviewer private key; calls the signer." (L8-10) | role/custody | target/current | `credentials.py:1-18` is a refusal shim; `settings.py:66-77,299-316` rejects App private keys; the CP has webhook/publication/Remote UI modules. | verified | Custody claim is true. |
| C03 | "`services/signer` ... signs GitHub App JWTs, mints short-lived installation tokens ... the only App private-key holder." (L11) | role/custody | current | `services/signer/src/signer/__init__.py:1-10` says it holds one App private key, signs JWTs, returns installation tokens; the CP calls `signer_client`. | verified | True. |
| C04 | "`services/publisher` ... verifies gate-signed artifacts, re-reads the host head, publishes one status ... no private key; no merge." (L12) | role/behavior | current | `services/publisher/src/publisher/__init__.py:1-8` says it verifies gate-signed evidence, re-reads the host head, publishes at most one status, never merges; no key. | verified | True. |
| C05 | "`services/merger` ... verifies a consumed permit for the exact result tree and merges ... no check creation; no App key." (L13) | role/behavior | current | `services/merger/src/merger/__init__.py:1-7` requires a consumed permit bound to repo/base/head/result tree/policy digest, re-reads the head, and cannot create a verdict. | verified | True. |
| C06 | "The control-plane package boundaries are `api/`, `remote_ui/`, `auth/`, `tenancy/`, `audit/`, `webhooks/`, `persistence/`, `signer_client/`, and `publication_requests/`." (L15) | path | current | All nine directories exist under `services/control-plane/src/control_plane/`. | verified | True. |
| C07 | Target bullets: "Versioned API, tenancy/auth/audit, persistence/migrations, Remote UI, and HA/SLO." (L17-18) | scope | target | No `/v1` router, no multi-tenant isolation/HA/SLO; SQLite persistence exists; Remote UI is experimental. | not-applicable | Target-only; correctly not implemented. |
| C08 | Links: final control plane, host adapters, control-plane Remote UI/upgrade, private GitLab, product/security domain, ADR 0041/0043. (L19-28) | navigation | current | All linked files exist at base (`docs/design/control-plane/final-control-plane-service.md`, `docs/design/hosts/host-adapters.md`, `docs/operations/control-plane-remote-ui.md`, `docs/operations/control-plane-upgrade.md`, `docs/operations/providers/gitlab-self-hosted.md`, `docs/product/README.md`, `docs/security/README.md`, ADR 0041/0043). | verified | True; useful index. |
| C09 | "See ADR 0041 ... and ADR 0043." (L27-28) | authority/decision | current | ADR 0041/0043 are Accepted target ADRs; ADR 0040 remains the current v0.1 authority; ADR 0043 says the hosted service is unimplemented. | verified | Correct; the page does not claim the target is live. |

## Dependency findings

- **The role/custody table is accurate.** The CP holds no App key (`credentials.py` refusal shim; `settings.py` rejects private-key variables), the signer is the sole JWT/installation-token holder, the publisher verifies and publishes one status without merging, and the merger requires a consumed exact-tree permit without creating checks. These are real code boundaries, not just prose.
- **The experimental service is more than a skeleton.** `services/control-plane` has 33 source files and durable SQLite/session/OAuth/Remote UI slices (`docs/design/control-plane/final-control-plane-service.md:541` calls it the "33-file experimental service"). The page's "skeleton" label is stale, but "experimental" is the right status. Update the word, not the target.
- **Adjacent docs are stale in the same direction.** `services/control-plane/README.md:1,4,235-239` still calls the service a skeleton and says the default app factory installs no live OAuth exchange and SQLite is not durable. That contradicts the current code and the sibling design page. The service README should link to the current-state correction rather than repeat "skeleton".
- **The target service is not the experimental service.** Versioned API, tenant isolation, HA/SLO, migrations/backup, private GitLab, and the service security review are absent; ADR 0043 is implementation `none`. The page's target bullets are correctly future tense.
- **The CP direct-publish path is a target gap.** `services/control-plane/src/control_plane/service.py:5` says the experimental CP publishes one status itself. The target table assigns publication to `services/publisher`; the CP should request publication, not publish success. The page is a target role map, so this is an implementation gap, not a contradiction, but the current experimental path should not be treated as the contract.
- **No blockers specific to the page.** The links resolve; the role split is verified; the target is governed by ADR 0043. The only page-level action is status wording and a pointer to the current-state correction.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 3 | It is an index/role map, not an independent problem statement; the role split itself is useful. |
| Authority/security fit | 5 | The custody and authority table is accurate and matches ADR 0043/0044. |
| Advancedness | 2 | Navigation/role map; low design sophistication by design. |
| Dependency readiness | 3 | The experimental roles/boundaries exist; the target service (tenancy/HA/API) does not. |
| Operability | 2 | No procedures; it links to the operations pages. |
| Alternatives | 1 | Not applicable to an index page. |
| Cost/benefit | 4 | Cheap, useful target index; one stale status word. |

## Recommendation

**defer** (page disposition only; no design work now).

Prerequisites:

1. Keep the page as the target service index; do not rewrite the role table.
2. Replace "experimental skeleton" with "experimental single-tenant service" and link the current-state correction in `docs/design/control-plane/final-control-plane-service.md`.
3. Update `services/control-plane/README.md` (not this page) when the experimental slice stabilizes; do not duplicate its status here.
4. Revisit the target bullets only when ADR 0043's production gates/security review make the versioned API/tenancy/HA real.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-08** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/service/README.md` C01, C07, C09.
- Decision requested: Keep the page as a target service index; no redesign. Confirm that the role/custody table is the target contract and that the current experimental service is not the production contract.
- Audit recommendation: defer page changes; the service target itself is covered by AR-B4T1-03 (ADR 0043) and is implement-later.
- Prerequisites: status wording update; current-state correction link; ADR 0043 gates/security review for the target bullets.
- Owner decision: no (documentation/index only; the service target is an ADR 0043 owner decision).
- Evidence: `docs/service/README.md:3-28`; `services/control-plane/src/control_plane/credentials.py:1-18`; `services/control-plane/src/control_plane/settings.py:66-77,299-316`; `services/signer/src/signer/__init__.py:1-10`; `services/publisher/src/publisher/__init__.py:1-8`; `services/merger/src/merger/__init__.py:1-7`; `services/control-plane/src/control_plane/service.py:5`; `docs/design/control-plane/final-control-plane-service.md:541`; `services/control-plane/README.md:1,4,235-239`; `docs/adr/0041`, `docs/adr/0043`.
