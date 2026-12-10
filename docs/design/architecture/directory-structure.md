# Directory structure and migration plan

Status: **Proposed** (expert-reviewed; revised after the control-plane skeleton
landed; no directory moves are authorized by this document). Final-state target:
ADR 0041-0044 (hosted service package/runtime target in this repository, Managed
App, Remote UI); this document remains the v0.1 current layout, no moves. The
current tree and [repository-layout.md](repository-layout.md) remain
authoritative until this plan is accepted and its phases land. The
control-plane boundary is
recorded in [ADR 0038](../../adr/0038-control-plane-boundary.md).

## Related contracts

- [ADR 0001: Target layout and C0 migration](../../adr/0001-layout.md) — accepted
  long-term target; its phases are not implemented yet.
- [Repository layout boundaries](repository-layout.md) — current
  machine-checked top-level contract.
- [Host adapters and control plane](../hosts/host-adapters.md) — host mapping and
  security defaults; ADR 0038 narrows the boundary between the library and the
  service.
- [ADR 0039: Source and test package layout](../../adr/0039-source-and-test-layout.md)
  and [source-layout.md](source-layout.md) — the module-level mapping,
  dependency DAG, cycle-breaking, test ownership, and migration slices.
- [C0 and root](../authority/c0-and-root.md) — authority model; directory moves are C0
  changes.
- [ADR 0036](../../adr/0036-minimal-c0-trust-base.md) — minimal C0 and
  pin-coupled changes.
- [ADR 0037](../../adr/0037-no-root-reference-bootstrap.md) — no-root owner
  bootstrap for this reference repository.
- #672 — ruleset still does not require the C0 verdict/root-approval check.

## Context

At `origin/main` around `6ad3e74`, the tracked tree has 18 contract rows plus
the `.regal` tool config:

```text
.github/  templates/hosts/  deploy/  docs/  examples/  gate/
integrations/  policies/  profiles/  root/  scripts/  services/  spec/
src/  tests/  tools/  upstream/
```

Relevant facts:

- `src/` has 56 top-level modules plus `ui/`; `tests/` has 238 top-level test
  files (245 tracked test paths including `fixtures/`); `scripts/` has 71
  tracked files in `ceremony/`, `ci/`, `ops/`, and the root; `tools/` has 30
  files. ADR 0001's
  five-layer target and `tests/{unit,contract,integration,workflows,...}` are
  not implemented.
- `services/control-plane` now has 18 files: pure host adapters, webhook
  dispatch/settings, injectable outbound clients, and a **FastAPI skeleton**
  with `GET /healthz` and three webhook receivers. FastAPI is optional; the
  app module imports without it and `create_app` fails closed. It is a separate
  `change-harness-control-plane` package with an optional `server` extra and a
  Dockerfile, and it depends on `change-harness`. It is a single-tenant
  experimental service: one deployment is one tenant binding; auth,
  credentials, tenant, service, and audit modules exist, but there is no
  multi-tenant routing, persistence, remote UI, HA, or host mutation from the
  routes, and no dedicated CI/Docker build.
- Service-authority slice (2026-12-09): App-key signing and installation-token
  minting moved to `services/signer`; `services/publisher` and
  `services/merger` are separate verification/host-interface packages. The
  control plane keeps only `signer_client/` (short-lived token cache) and its
  package boundaries are `api/`, `remote_ui/`, `auth/`, `tenancy/`, `audit/`,
  `webhooks/`, `persistence/`, and `publication_requests/`. The Helm skeleton
  is `deploy/control-plane/helm/change-harness/`.
- The scripts/tools authority split moved 14 write/sign/merge/release tools
  from `tools/` to `scripts/ops/`. Thirteen were previously unpinned and are
  now pinned; `opa_bundle.py` moved with its pin. `GATE_SCRIPT_FILES` now has
  159 entries: 11 read-only `tools/` helpers, 14 `scripts/ops/` operator tools,
  and 16 remaining read-only `tools/` helpers in `GATE_UNPINNED_DEV`. Moving a
  pinned entry still changes `root/gates.lock` and is C0 by composition
  (ADR 0036).
- `templates/hosts/github/base-ref.yml` and `pptforge-caller.yml` are pinned consumer
  templates; they are not active workflows.
- `tests/` has no `__init__.py`; `unittest discover -s tests` will run zero
  tests from new subdirectories unless one is added. 182 sites compute
  `parents[1]`; `onboard.py`, the moved `cli/main.py`, `policy/policy.py`, and
  `custody/root_policy.py` (the last three through a resource anchor) reach the
  repository with `parents[2]`-style math. `pyproject.toml` `data-files` and
  `_scripts_dir()` ship/read flat script paths, so a script move can pass
  checkout tests and break the installed CLI.
- The layout target in ADR prose or a docs table is R0/R3; a PR can change the
  tree, target, and ADR together. A target is only a control if it is C0 and
  pinned.

## Decision summary

1. **Do not execute a repository-wide move in v0.1.** Decisions, contract
   truth, CI/package safety, and at most a small control-plane split come
   first.
2. **The gate is hermetic; the control plane is not a gate dependency.** The
   verifier, admission, permit, receipt, and root path must not import the
   service, FastAPI, or a forge SDK. The gate works offline without a
   control-plane process.
3. **Split the control plane into three layers, not "library vs service":**
   - **host-adapter library** — pure adapters, settings-independent parsing and
     status payloads; lives in `src/change_harness/hosts/`, no server
     dependency;
   - **control-plane service skeleton** — the FastAPI app, webhook dispatch,
     settings, and injected clients; remains a separate, experimental,
     single-tenant package in `services/control-plane/`, optional Docker, not
     in the core distribution or gate;
   - **full control plane** — auth, tenancy, persistence, remote UI, HA; a
     separate service package/runtime target in this repository
     (`services/control-plane` + `deploy/control-plane`), built and released
     with the core as one version/release/SBOM/manifest/chart, with its own
     security review. No separate Git repository.
4. **Top-level count is a result, not a KPI.** The service is now a real
   skeleton; deleting it is a product decision, not directory cleanup. Do not
   move pinned files merely to reduce the count.
5. **`templates/hosts/`, `tools/`, and `scripts/` stay for v0.1.** They are pinned
   consumer/gate surfaces; their moves are v0.2 work with path/package
   preconditions. `tools/` is now the read-only dev/evidence tree; authority
   operator tools live in `scripts/ops/`. Nine read-only tools are workflow
   invoked and remain pinned.
6. **One gate distribution; one product build.** In v0.1 the control-plane
   service remains a separate experimental package in this repository because
   it has FastAPI/Docker and independent dependencies; the host-adapter library
   can move into the main package in v0.2. The final product still builds and
   releases core, service, and deploy assets together (one
   version/release/SBOM/manifest/chart), with server dependencies behind the
   optional `server` extra. If the service is dropped, its package/Dockerfile
   go with it; do not fold a server into the core wheel.

## Target end-state

This is the destination once the phases land; it is not a forced top-level
count:

```text
.github/  templates/hosts/  deploy/{control-plane,signer,native,offline,systemd}/  docs/
examples/  gate/  integrations/  policies/  profiles/  root/  scripts/
services/control-plane/  spec/  src/  tests/  tools/  upstream/
```

- `src/change_harness/` is the hermetic core/CLI/gate; it never imports the
  service, FastAPI, or a forge SDK.
- `src/change_harness/hosts/` is the pure host-adapter library (hosts slice
  landed); it has no FastAPI or network dependency and is not in the admission
  import closure.
- Domain slices landed so far: `hosts/` (host adapters plus forge ports and
  GitHub/GitLab forge adapters), `evidence/`, `review/`, `policy/`
  (classifier, identity, roles), `root/` (root signing, custody, establishment
  records, grants, pin lines), `verification/` (verifier, admission, permit,
  ledger, profile, runtime, hidden evidence, root-approval evaluation),
  `custody/` (root-approval upload, root policy, seat registry), and `cli/`
  (the `ch` command implementation with `main`/`__main__`; onboarding,
  adoption, repo-root, audit, and report modules remain flat). Historical flat
  module paths remain re-exporting compatibility shims.
- `services/control-plane/` is the server package target: FastAPI optional,
  single-tenant auth/tenant/credentials skeleton today; auth, tenancy, remote
  UI, and persistence grow here. It imports the core; the core never imports it.
- `deploy/control-plane/` holds the Dockerfile/helm chart and server entrypoint
  target for that package; `deploy/signer/` holds the App-key signer image and
  compose assets, `deploy/native/` the PyInstaller/deb/rpm build, and
  `deploy/offline/` the connected-build/offline-install bundle. The signer's
  file-mounted PEM is self-hosted/private only; the Managed HSM/KMS path is a
  target, not implemented. One `ch`/server image may contain both the CLI and
  the server, but they run as separate processes. One
  version/release/SBOM/manifest/chart covers core + service.
- `templates/hosts/` stays pinned consumer templates or moves to
  `gate/github/templates/` with pins; it does not move to unpinned `examples/`.
- `tools/` is the read-only dev/evidence tree; authority-bearing operator tools
  live in `scripts/ops/`; production gate code lives in `gate/` or `src/`.
- `src/` follows an accepted layering ADR (ADR 0001's five layers or a new
  domain ADR). `custody/` is C0 and pinned; there is no generic `core/` junk
  drawer. Import boundaries are explicit: domain must not import `cli`/`ui`;
  hosts import only `host_contract` and the standard library.
- `tests/` mirrors the chosen layers and keeps the hidden oracle in
  `gate/admission-tests/`.
- `scripts/` is thin entrypoints by lifecycle; `deploy/` holds actual
  deployment assets.

## v0.1 work

### 1. Decision and contract truth

- Accept or revise **ADR 0038**. The current service is a FastAPI skeleton, so
  the honest decision is the three-layer split above; do not call it a library
  with no server, and do not fold the server into the gate.
- Correct the contract rows where they overstate or understate the boundary:
  `adapters`/`services` are already pinned; `tools/` is the read-only
  dev/evidence tree with nine workflow-invoked tools, while `scripts/ops/` is
  the pinned authority/operator tree. The Pinned column is right; new
  production gate code belongs in `gate/`/`src/`.
- Keep `templates/hosts/` top-level for v0.1; it is pinned and consumer-facing.
- Do not move `root/`, `spec/`, `gate/`, `policies/`, `profiles/`, or the docs
  truth files.

### 2. A real layout gate (recommended, optional)

If the owner wants the target to be a control, put the target top-level set in
a **C0, pinned** `spec/repository-layout.json` and make the layout test assert
`actual == target` (excluding `.regal`). Any target change then moves
`root/gates.lock`. If this is not done, the current row test is a visibility
check; do not claim it is an architectural gate.

### 3. Test and package preconditions

Before any v0.2 move:

- Add `__init__.py` to planned test layers and assert the discovered test count
  equals the manifest/test IDs; fix guards that only glob `tests/test_*.py`.
- Replace `parents[1]` path math with one repo-root helper; fix the installed
  `parents[2]` sites; verify `data-files` and `_scripts_dir()` in a
  non-editable wheel.
- Fix hardcoded verifier paths and pin-list constants before
  moving those files.
- Add an import-boundary test: `change_harness` and the admission closure must
  not import `control_plane`, FastAPI, or a forge SDK.

### 4. CI

- Land #675 before any move and freeze new top-level directories.
- Run the control-plane tests in the hosted `service-authority` job that
  installs core + `services/control-plane[server]`; keep packaging and
  import-boundary tests in `test`; use a hosted `ubuntu-latest` job for the
  Docker/import build; do not add jobs to the busy ECS runners.
- Keep `test`, `test-311`, and `ledger-integrity`; add a wheel build/install
  smoke test.
- No root key: owner bootstrap per ADR 0037; #672 was closed without applying the verdict/root-approval control.

## v0.2 migration

After a root key and #672:

1. **Control-plane split (hosts slice landed).** The pure host adapters live in
   `src/change_harness/hosts/`; the service imports the main library and keeps
   the FastAPI app/webhooks/settings/clients in `services/control-plane/`.
   `control_plane.hosts.*` remains a re-exporting compatibility shim for the
   documented service path. Add import-boundary tests and pins. The
   service package stays in this repository; core, service, and
   `deploy/control-plane` build as one release. Do not extract the service to a
   second repository. If the service is not on the roadmap, delete the service
   package and its Dockerfile instead; do not keep a half-service.
2. **Source layering ADR.** Keep ADR 0001's five layers or write a new domain
   ADR. Add `custody/` (C0, pinned) for root/establishment/ledger/permit/pin/
   grants. Define import boundaries and a dependency test.
3. **Tests first.** Add `__init__.py` per layer, the repo-root helper, the
   discovery-count assertion, and move one path-free test slice. Fix manifest
   IDs and guard globs before moving the next slice.
4. **Source second.** Move one low-fan-in domain per PR (start with `review/`
   or `hosts/`); update policy `r2/c0` globs, `GATE_R2_ALLOWLIST`, pins, and
   hardcoded paths in the same PR. Use re-exporting `__init__.py` or a rename;
   a same-named `.py` and package cannot coexist. No shims for dev0 unless a
   module is documented public.
5. **Scripts/tools last.** Fix `data-files`, `_scripts_dir`, flat sibling
   imports, and workflow call sites; then split `scripts/{ci,gate,ops,dev}`.
   The `scripts/ops/` authority split has landed; keep the pin machinery
   (`check_trust_policy`, `live_pins`, `gate_digest`, `check_encoding`,
   `check_docs_integrity`) in `tools/` until last.
6. **Docs last.** Leave `docs/plan.json`, `status.md`, and `roadmap.md` in
   place; moving them changes R3 policy paths and the docs-integrity baseline.
   Update ADR 0001 and this document only after the moves land.

## Acceptance

v0.1:

- ADR 0038 accepted or revised; no half-wired service; no new top-level
  directory.
- The layout contract tells the truth about `services`/`adapters`/`tools`
  pinning and role.
- #675 lands; main CI green; ADR 0037 owner bootstrap is recorded.
- Test/package preconditions are documented and tested before any v0.2 move.
- If the C0 target spec is added, `actual == target` and the target is pinned.

v0.2:

- Discovered tests >= today's count; hidden oracle remains in
  `gate/admission-tests`; no test is silently skipped by subdirectory
  discovery.
- Non-editable wheel install smoke passes (`ch onboard --apply`, policy/schema
  data, flat script lookups).
- The control-plane library/service boundary is enforced by import tests; the
  gate does not import FastAPI, forge SDKs, or the service, and core, service,
  and `deploy/control-plane` build as one release.
- Each moved domain has policy globs, pins, lock, compatibility/rename
  strategy, and import-boundary tests.
- `policy_parity`, `check_trust_policy`, layout/policy/repository/docs tests,
  docs integrity, and encoding pass on every move.

## Risks

| Risk | Mitigation |
| --- | --- |
| C0/pin churn and lock conflicts | one move per PR; regenerate the lock; rebase on current main; owner bootstrap ADR 0037 |
| Control-plane scope creep | ADR 0038 three-layer boundary; no server dependency in the gate; experimental service |
| Service/core version skew or two-repo install cost | one product repository and one build; service package tracks the core version; one version/release/SBOM/manifest/chart |
| Test discovery/path breakage | `__init__.py`, repo-root helper, discovery count, batch moves |
| Installed CLI breakage | `data-files`/`_scripts_dir` smoke in a non-editable wheel |
| Hidden-oracle contamination | never move admission tests into `tests/`; layout test enforces |
| Docs/contract target drift | C0 target spec or keep the row test honest; update in the same PR |
| Main moving under the plan | freeze during a phase; land #675 first; rebase |

## Review record

The first draft was rejected as scoped by the red-team reviewer and accepted
with changes by the chief architect, security/governance, delivery/ops, and
code/DX reviewers. It was based on a commit where the control plane was five
pure host adapters; by `6ad3e74` a FastAPI skeleton, settings, webhooks, and
injectable clients had landed. The revised plan therefore treats the control
plane as a **three-layer boundary**, not "library vs service":

- Host adapters can be a pure library in the main package.
- The FastAPI skeleton is a separate, experimental service package.
- The full control plane is a future package/runtime target in this repository,
  built/released with the core (one version/release/SBOM/manifest/chart); not a
  second service repository.
- The gate never imports any of it.

Other corrections retained from the review: `services/`, `templates/hosts/`, and
`tools/` are already pinned; test subdirectories discover zero tests without
`__init__.py`; installed `parents[2]`/`data-files`/`_scripts_dir` paths break
silently; a docs-only target is self-certifying, so a real target must be C0
and pinned.
