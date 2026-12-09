# Third-party integrations

`integrations/` is a registry, not a code tree. Each external project gets one
manifest so its adapter, upstream pin, conformance cases, tools, examples, and
docs are visible from one place. Manifests never grant admission authority.

| Surface | Home |
|---|---|
| Our adapter to the external project | `src/change_harness/` now; `src/change_harness/adapters/<name>/` after ADR 0001 extraction |
| Upstream pin, license, provenance | `upstream/pins.yaml` |
| Contract and conformance fixtures | `spec/integrations/<name>/` |
| Developer/operator helpers | `tools/<name>/` (never gate code) |
| Adopter example | `examples/<name>/` |
| Design and operations docs | `docs/design/` and `docs/operations/` |
| Integration manifest | `integrations/<name>.json` |

## Rules

1. `authority` is always `none`: a third-party approval, merge, or check-run is
   evidence input, never permission.
2. The adapter is ours. Do not vendor third-party source unless an ADR records
   the exception, license, provenance, digest, and a non-gate boundary.
3. A new integration needs a manifest, an upstream pin (or an explicit `null`
   while experimental), conformance cases, an example, docs, and tests.
4. Changing an integration's authority surface is C0. Ordinary manifest/path
   updates are reviewed at R2.
5. Unknown paths still fail closed to C0; the manifest does not classify paths.

The manifest contract is
[`spec/admission/schemas/integration-manifest.schema.json`](../spec/admission/schemas/integration-manifest.schema.json).
See ADR 0011 for the decision record.
