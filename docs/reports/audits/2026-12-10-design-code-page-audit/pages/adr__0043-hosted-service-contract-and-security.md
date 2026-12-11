# Page audit: docs/adr/0043-hosted-service-contract-and-security.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: target (Accepted owner direction; implementation `none`; experimental single-tenant slices exist)
Audit state: design-judged
Doc reader: batch4-target-1 (Design Evaluator)
Code verifier: read-only evidence at base; no tests executed
Target labeling: correct — the ADR says "Target" and "hosted multi-tenant service, live OAuth traffic, HA, and acceptance gates remain unimplemented." One Context sentence ("18-file skeleton") is stale against the 33-source-file experimental service at base.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: Accepted (owner direction), **Target**, 2026-12-09. Amends/supersedes: ADR 0038 ... refines ADR 0041 at cutover." (L3-5) | status/authority | target | `docs/adr/README.md` records 0043 Accepted, implementation `none`; ADR 0038 is Experimental; ADR 0041 is the accepted final-state target. | verified | Correct target label and relationship. |
| C02 | "the service-authority slice adds `services/{signer,publisher,merger}` and the control-plane package boundaries ... App key is no longer in the control plane. The hosted multi-tenant service, live OAuth traffic, HA, and acceptance gates remain unimplemented." (L7-12) | implementation status | current + target | `services/signer/`, `services/publisher/`, `services/merger/` exist; all nine boundary dirs exist; `credentials.py` is a refusal shim and `settings.py:66-77,299-316` rejects App private keys; no multi-tenant/HA code. | verified | Correct implementation note. |
| C03 | "The current `services/control-plane` is an 18-file skeleton: single-tenant, unauthenticated webhook routes, an App-JWT/installation-token client, OAuth/session helpers, and a publisher that accepts an injected `Decision`." (L19-23) | count/status | current | At base `services/control-plane` has 33 source files under `src/control_plane` (52 files total); `docs/design/control-plane/final-control-plane-service.md:541` calls it the "33-file experimental service"; OAuth/session/SQLite/Remote UI wiring is present. | contradicted | Historical/pre-slice count. Replace "18-file" with the current count or label it as the pre-slice state; "publisher accepts an injected Decision" describes the old service path, not the new `services/publisher`. |
| C04 | "Separate service package/runtime target in one product repository ... not shipped in the core `change-harness` wheel and is not in the admission import closure ... one `ch`/server image ... separate processes ... `server` extra." (L27-40) | packaging/authority | target | Core `pyproject.toml` includes only `change_harness*`; `services/control-plane/pyproject.toml` is `change-harness-control-plane` with a `server` extra; `tests/test_control_plane_import_boundary.py:42` passes; `deploy/control-plane/Dockerfile` and helm chart exist. | verified | Packaging boundary is implemented; production runtime is target. |
| C05 | "Versioned API for installation binding, webhook intake, evidence/receipt presentation, reviewer/grant requests, and audit. The gate remains the only decision engine; the service is a publisher/UX surface." (L41-44) | schema/authority | target | No `/v1` router; experimental API has `/healthz`, `/readyz`, `/version`, `/metrics`, webhook routes; gate is the decision engine. | not-applicable | Target-only; correctly not implemented. |
| C06 | "One installation is one tenant binding. The service must enforce cross-tenant isolation for repo/installation metadata, secrets, reviewer/grant requests, audit, and rate limits. It may not share one operator session across tenants." (L45-48) | authority/behavior | target | `tenancy/__init__.py` is a single-deployment `TenantBinding` primitive; no installation/repo binding persistence, cross-tenant isolation, or rate-limit code. | not-applicable | Target-only; correctly not implemented. |
| C07 | "Remote UI uses OAuth/session/CSRF with explicit issuer/audience checks, RBAC, session revocation, secure cookie flags, and tenant-scoped authorization. Webhooks verify per-installation secrets, delivery IDs, replay windows, and idempotency." (L49-52) | authority/security | target | Experimental `auth/`, `oauth.py`, `remote_ui/web.py` exist with OAuth/state/session/revocation and secure cookie flags; no RBAC/tenant-scoped authz/per-installation webhook secrets. | partial | Experimental slice is real; the full target is not. Do not treat the slice as the contract. |
| C08 | "Remote UI is a reader and drafter ... cannot sign or activate grants, approve/merge, hold root/reviewer keys, or receive App private keys. Root signing stays a local/external-signer operation." (L53-56) | authority/permission | target | `remote_ui/web.py` is read/config/evidence/audit; `service.py:5` says the CP "never merges, approves, queues, or mutates repository settings"; no root/reviewer keys in the CP. | verified | Core authority boundary is already respected by the experimental code; target remains. |
| C09 | "The service may request publication, but only a trusted publisher that verifies a gate-signed permit/evidence for the exact repo/base/head/tree may publish success. The control plane cannot mint a green check from an injected `Decision`; the merger verifies the consumed permit before merge." (L57-61) | authority/behavior | target | `services/publisher/src/publisher/__init__.py:1-8` verifies gate-signed evidence, re-reads the host head, publishes at most one status, never merges; `services/merger/src/merger/__init__.py:1-7` requires a consumed permit for the exact tree; `services/control-plane/src/control_plane/service.py:5` still publishes one status itself. | partial | Publisher/merger target is implemented as separate packages; the experimental CP still has a direct publish path and an injected `Decision` path, so the target wiring is not complete. |
| C10 | "Private GitLab uses a self-hosted service with a user-owned bot/token stored in a secret manager, per-deployment webhook secrets, rotation, and replay protection. Remote UI never receives the token." (L62-64) | authority/integration | target | `docs/operations/providers/gitlab-self-hosted.md` is a target guide; experimental GitLab support is commit-status/webhook only; no secret-manager/rotation/replay implementation. | not-applicable | Target-only; correctly not implemented. |
| C11 | "The service owns tenant/installation state, idempotency, audit, retention, backup/restore, HA/SLO, and break-glass records. Audit is anchored and exportable; the service cannot rewrite a gate decision/landing records and the authoritative ledger ..." (L65-69) | authority/persistence | target | Experimental `persistence/store.py` is SQLite with state/session tables; no HA/SLO/backup/retention/break-glass classes; ledger remains outside the service. | partial | Experimental persistence exists; the HA/audit/retention target is absent. |
| C12 | "Production credentials/traffic wait for #672 and root ceremony." (L75) | dependency/gate | current | `docs/adr/README.md` and ADR 0022/0037/0040 record that #672 was closed without applying the ruleset verdict/root-approval control. | contradicted | The named gate cannot be satisfied as written. Replace #672 with the live ruleset/root-approval control (or reopen the issue) before production credentials. |
| C13 | "The 18-file skeleton is not production; parity tests compare pure host adapters/payloads before the in-place upgrade ... no extraction to a second service repository." (L76-81) | migration/authority | target | 33 source files at base; parity tests are in `services/control-plane/tests` and the root import-boundary test; no second repository. | partial | Count stale; migration target and one-repository rule are correct. |
| C14 | "The open-source base repository includes both the hermetic core and this service package ... Commercial/enterprise features are a private, license-gated overlay ... The overlay must not change the gate trust boundary, make the core import the service, or move root/reviewer/model/App private keys into the service." (L82-88) | product/authority | target | No overlay implementation; core wheel excludes the service; App key is in `services/signer`; gate import closure test passes. | not-applicable | Target-only; correctly not implemented. |
| C15 | Consequences: "Remote UI has no authority over grants/merges; root signing remains local ... The service can be multi-tenant without becoming a gate dependency ... migration parity tests gate the in-place upgrade." (L92-99) | authority/security | target | Remote UI authority boundary is respected by the experimental code; service is not imported by the gate; parity tests exist in the service package. | verified | Design consequences are consistent with the code boundary. |

## Dependency findings

- **The service-authority slice is real.** `services/signer`, `services/publisher`, and `services/merger` exist; the CP's `credentials.py` is a refusal shim; `settings.py` rejects App private keys; `tests/test_control_plane_import_boundary.py` passes. The App-key custody split is not a paper claim.
- **The 18-file count is stale.** The base has 33 source files under `services/control-plane/src/control_plane`; the page's own sibling design page calls it "33-file experimental service" (`docs/design/control-plane/final-control-plane-service.md:541`). This is a Context count, not a target defect; update it or label it pre-slice.
- **The production gates are missing, not just the code.** Multi-tenant tenancy, versioned `/v1` API, RBAC/tenant-scoped authz, HA/SLO, retention/backup, HSM/KMS custody (ADR 0044), private GitLab, and the service security review are all absent. The ADR is a valid target, but it cannot be called production-ready.
- **#672 is a dead gate.** ADR 0043 L75 says production credentials/traffic wait for #672. ADR 0022/0037/0040 and `docs/adr/README.md` record that #672 was closed without applying the ruleset verdict/root-approval control. The Architecture Review Group must name a replacement live control.
- **The CP still has a direct publish path.** `services/control-plane/src/control_plane/service.py:5` says the CP publishes exactly one status after dispatch/gate; the target says the CP may request publication, but only `services/publisher` may publish success. This is an implementation gap; the target is not contradicted, but the experimental service must not be mistaken for the contract.
- **Archive/delete is blocked.** Decision 1 allows archiving/deleting obsolete skeleton code "in a C0 pin move with a real root". The reference repo has no active root (ADR 0040 no-root preview), so in-place upgrade behind parity tests is the only currently available path.
- **`root/gates.lock` is invalid YAML** (`root/gates.lock:35-41`), which blocks the pin/release-security half of decision 9 until repaired.
- **Stale adjacent doc:** `services/control-plane/README.md:1,4,235-239` still calls the service a "skeleton" and says the default app factory installs no live OAuth exchange and SQLite is not durable, while the code/page have moved past that. Update it with the implementation note.

## Scorecard

Scale: 1 (poor/absent) to 5 (strong/ready).

| Dimension | Score | Rationale |
|---|---|---|
| Problem validity | 5 | A hosted multi-tenant control plane needs an explicit tenancy/auth/publisher/UI contract; the security gaps named in the review record are real. |
| Authority/security fit | 5 | The gate stays the only decision engine; Remote UI is reader/drafter; publisher verifies; merger verifies the consumed permit; keys stay out of the service. |
| Advancedness | 5 | Multi-tenant isolation, OAuth/CSRF/RBAC, HSM/KMS custody, HA/SLO, private GitLab, and the edition model are a mature target. |
| Dependency readiness | 2 | Only an experimental single-tenant slice exists; tenancy/HA/HSM/GitLab/security review are absent; #672 is closed; `gates.lock` is invalid. |
| Operability | 2 | Target ops docs exist, but there is no production runbook, no HA/SLO, no migration parity evidence, and no live service. |
| Alternatives | 4 | The ADR rejects a second repository, core server deps, service-owned decisions, direct grant configuration, and shared App keys with clear reasons. |
| Cost/benefit | 2 | Very high build/operate cost; long-term product value, but the v0.1 quarantine means the benefit is deferred. |

## Recommendation

**implement-later** (staged, behind the existing experimental quarantine).

Prerequisites:

1. Repair `root/gates.lock` and make the release/pin path verifiable.
2. Replace the `#672` precondition with a live ruleset/root-approval control or reopen #672; record the new gate in ADR 0043.
3. Commission the service security review promised in the Review record; include tenancy isolation, OAuth/CSRF/RBAC, webhook replay/idempotency, secrets, HA, and the publisher/merger split.
4. Implement ADR 0044 HSM/KMS custody and the single app-global key model before any production credentials.
5. Land tenant-scoped persistence/audit/retention, versioned `/v1` API, and the publisher-only publication path; retire the CP's direct publish/injected `Decision` path.
6. Keep the experimental service non-live until G1-G12/§6.3 acceptance gates pass; update the 18-file count and the stale `services/control-plane/README.md`.

## Architecture Review packet (proposed)

- Packet: **AR-B4T1-03** (proposed; not filed in `decisions/architecture-review.md`)
- Pages/claims: `docs/adr/0043-hosted-service-contract-and-security.md` C03, C09, C12-C13.
- Decision requested: Keep the accepted target, but replace the dead `#672` gate, confirm the service security review/HSM prerequisites, and decide whether the experimental CP's direct publish path is retired or rewired to `services/publisher`.
- Audit recommendation: implement-later; do not treat the experimental service as the production contract.
- Prerequisites: valid `gates.lock`; live replacement for #672; service security review; ADR 0044 HSM/KMS; tenant isolation/HA/retention; publisher-only publication; parity tests; current file count and README correction.
- Owner decision: yes (production service, custody, and edition model).
- Evidence: `docs/adr/0043-hosted-service-contract-and-security.md:7-12,19-23,27-99`; `services/control-plane/src/control_plane/credentials.py:1-18`; `services/control-plane/src/control_plane/settings.py:66-77,299-316`; `services/signer/src/signer/__init__.py:1-10`; `services/publisher/src/publisher/__init__.py:1-8`; `services/merger/src/merger/__init__.py:1-7`; `services/control-plane/src/control_plane/service.py:5`; `tests/test_control_plane_import_boundary.py:42`; `docs/design/control-plane/final-control-plane-service.md:541`; `docs/adr/README.md` (0022/0037/0040/0043).
