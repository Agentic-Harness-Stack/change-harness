# ADR 0011: Third-party integrations are adapters and a registry

> **Current-state note (2026-12-11):** the layout slice is accepted; the pin
> registry, conformance runner, helper and example layout still diverge from the
> accepted scheme. See the 2026-12-10 audit page; this is not a current
> enforcement claim.

## Status

Accepted for the integration-layout slice.

## Context

Change Harness will integrate more than gh-aw: reviewer runtimes, forges,
identity providers, policy engines, and execution substrates. Today those
surfaces would be scattered across `src`, `tools`, `spec`, `examples`, and
`docs` with no single index. That makes it hard to answer which external project
is trusted, where its adapter lives, what pin it uses, and whether it can
authorize a merge.

## Implementation status (2026-12-11)

- Pin-to-manifest coverage is not enforced; existing integrations that predate
  the layout are grandfathered pending an owner decision.
- The target adapter path is `templates/hosts/`; `adapters/<id>/` is not current
  and must not be used as a live path.
- Manifest `authority: none` is schema-enforced; the C0 classifier is not the
  guard for manifest authority fields.

## Decision

Every external project gets one manifest at `integrations/<id>.json`. The
manifest indexes the adapter, upstream pin, conformance cases, tools, examples,
and docs. It never contains code and never grants authority:

- `authority` is always `none`; third-party approvals, merge calls, check-runs,
  and detection output are evidence inputs, never permission.
- Our adapter lives in `src/change_harness/` (later
  `src/change_harness/adapters/<id>/`); third-party source is not vendored
  without a separate ADR recording license, provenance, digest, and boundary.
- Upstream pins, licenses, and compatibility stay in `upstream/`.
- Contracts and conformance fixtures stay in `spec/integrations/<id>/`.
- Developer/operator helpers stay in `tools/<id>/`; gate code stays in `gate/`.
- Examples stay in `examples/<id>/`; design and operations stay in `docs/`.

Adding an integration requires a manifest, an upstream pin or explicit `null`
while experimental, conformance cases, an example, docs, and tests. Ordinary
manifest updates are R2; changing an authority surface is C0. Unknown paths
still fail closed to C0.

## Consequences

- The integration set is visible from one directory and can be validated in CI.
- A manifest cannot become a shadow admission policy.
- `gh-aw` starts as `authority: none`, `channel: experimental`, with no
  production pin until one is recorded upstream.
