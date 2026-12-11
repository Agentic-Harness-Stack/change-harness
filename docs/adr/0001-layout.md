# ADR 0001: Target layout and C0 migration

## Status

Accepted as the long-term target layout; implementation is phased. **2026-12-11
owner ratification:** the owner-authorized domain/test/service moves that landed
after the 2026-12-09 snapshot are the **current experimental domain layout**;
they are not the five-layer target below. No further directory moves are
authorized without a new ADR. ADR 0040's 2026-12-09 flat-tree/no-move snapshot is
historical; see its 2026-12-11 amendment. See also
[ADR 0038](0038-control-plane-boundary.md) and
[docs/design/architecture/directory-structure.md](../design/architecture/directory-structure.md)
for the staged control-plane boundary and historical migration rationale. The
module/test mapping is in [ADR 0039](0039-source-and-test-layout.md) and
[docs/design/architecture/source-layout.md](../design/architecture/source-layout.md).
The current top-level contract is `docs/design/architecture/repository-layout.md`.

## Current implementation status (2026-12-11)

The tree is not flat and is not yet the target five-layer tree:

- `src/change_harness/` has the experimental domain packages `policy`,
  `evidence`, `root`, `verification`, `custody`, `hosts`, `review`, `cli`, and
  `local_ui`, plus flat compatibility shims for historical import paths.
- `tests/` is split into `unit`, `contract`, `integration`, `workflows`,
  `package`, `e2e`, and `fixtures`; service tests live under
  `services/control-plane/tests`.
- `gate/github/` holds the pinned Node gate, and `gate/admission-tests/` holds
  the main-controlled admission tests.
- `scripts/` and `tools/` are split by authority; the pinned closure and
  compatibility paths still constrain further moves.

ADR 0039 is the accepted framework for this experimental layout. ADR 0001's
`domain`/`ports`/`application`/`adapters` tree remains a long-term target
sketch, not a move authorization or a description of the current tree.

## Context

The repository is a prototype-grade modular monolith. The top-level split (`src`, `tests`, `spec`, `docs`, `root`, `upstream`) is correct, but `src` is flat, `scripts` mixes production gates with development utilities, docs have duplicate status/review surfaces, and tests are mostly unit-level. Moving directories changes C0 pins (`src/**`, `scripts/**`, `.github/**`, `policies/**`, `root/gates.lock`) and breaks gate/trust verification if treated as cleanup.

## Decision

Target layout:

```text
src/change_harness/{domain,ports,application,adapters,cli}
gate/github/              # pinned production Node gate, package.json + tests
gate/admission-tests/              # pinned main-controlled admission tests; never tests/
scripts/{ci,ops/root,dev} # thin entrypoints only
tests/{unit,contract,integration,workflows,package,e2e,fixtures} # PR-editable tests
spec/{README.md,v0.1,conformance}
docs/{README.md,rfc,adr,design,operations,reviews,reports,releases}
policies/                 # canonical/self policy
profiles/                 # canonical examples
examples/{local,adopters,root}
upstream/{README.md,pins.yaml,compatibility.json,sbom,decisions}
root/                     # real anchors and root-owned config only
```

Rules:

1. Truth reconciliation precedes any directory move.
2. Extract behavior into `src` before moving files; keep compatibility facades.
3. Directory moves are C0/root migrations, not cleanup.
4. Make gate pin patterns recursive and fail on unpinned new gate files; regenerate `gates.lock`, and re-sign the trust policy only when its key/fingerprint/policy content changes.
5. Keep `root/authority.yaml`, `root/apps.yaml`, and `root/*.example.*` as root-owned/config in v0.1. Moving templates to `examples/root` is a deferred Phase 2 architecture change, not a cleanup step.
6. Node production gates live in `gate/github`, never in a dev-only `tools/` tree.
7. Do not create empty test directories; add the test target and fixtures first.
8. Main-controlled admission tests live in `gate/admission-tests/`; `tests/` is PR-editable and must never host them.
9. No microservices or multi-repository split for v0.1.

## Phases

- Phase 0: truth/status/ADR/review registry; no file moves.
- Phase 1: docs/tests/scripts boundaries; extract scripts into `src`; move Node gates with package/tests/pins; move the main-controlled admission tests to `gate/admission-tests/`.
- Phase 2: `src` layering; root/examples separation remains deferred until an owner-approved architecture change; compatibility shims; regenerate pins and root signature.
- Phase 3: packaging/community/CI hardening; install/demo/examples; only then claim community-ready.

## Consequences

The target is an auditable layered modular monolith. Until the migration completes, the current tree remains authoritative and C0 changes must not leave unresolved gate-pin or truth-doc drift.
