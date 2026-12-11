# Page audit: docs/adr/0011-third-party-integrations.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (accepted integration-layout rules + one target adapter path + initial `gh-aw` state)
Audit state: claims-extracted
Doc reader: batch2-doc-1 (Doc Reader)
Code verifier: unassigned

## Scope notes

- ADR status: **Accepted for the integration-layout slice** (L5). The layout, authority, tier, and intake rules are normative current requirements for that slice.
- The adapter location `src/change_harness/adapters/<id>/` is explicitly deferred with "(later ...)" (L25), so it is target.
- `gh-aw` is described with "starts as" (L41), an initial-state claim, not a claim about later state.
- Claim IDs are page-local (`B` prefix).
- No code agreement was assessed. Evidence entries name candidate surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| B1 | "Every external project gets one manifest at `integrations/<id>.json`." (L18-19) | path/count | current (normative) | candidate: `integrations/` directory | not-checked | Verify exactly one manifest per external project at the stated path |
| B2 | "The manifest indexes the adapter, upstream pin, conformance cases, tools, examples, and docs." (L19-20) | schema/fields | current (normative) | candidate: integration manifest schema | not-checked | Check all six indexed categories are represented |
| B3 | "It never contains code and never grants authority" (L20) | schema/authority | current (normative) | candidate: manifest schema, admission consumers | not-checked | Verify manifest carries no code and no authority field |
| B4 | "`authority` is always `none`; third-party approvals, merge calls, check-runs, and detection output are evidence inputs, never permission." (L22-23) | field/authority | current (normative) | candidate: manifest `authority` field, admission path | not-checked | Check authority is valued `none` and third-party outputs cannot authorize |
| B5 | "Our adapter lives in `src/change_harness/` (later `src/change_harness/adapters/<id>/`)" (L24-25) | path | current (normative) with target sub-path | candidate: `src/change_harness/`, adapters directory | not-checked | Verify adapters live under `src/change_harness/` and whether the per-id subtree exists yet |
| B6 | "third-party source is not vendored without a separate ADR recording license, provenance, digest, and boundary." (L25-26) | process/path | current (normative) | candidate: vendored source, ADR index | not-checked | Check no vendored third-party source lacks a separate ADR |
| B7 | "Upstream pins, licenses, and compatibility stay in `upstream/`." (L27) | path | current (normative) | candidate: `upstream/` | not-checked | Verify pins/licenses/compatibility files live there |
| B8 | "Contracts and conformance fixtures stay in `spec/integrations/<id>/`." (L28) | path | current (normative) | candidate: `spec/integrations/` | not-checked | Verify contracts and fixtures per id |
| B9 | "Developer/operator helpers stay in `tools/<id>/`; gate code stays in `gate/`." (L29) | path | current (normative) | candidate: `tools/`, `gate/` | not-checked | Check helpers are not under gate or src |
| B10 | "Examples stay in `examples/<id>/`; design and operations stay in `docs/`." (L30) | path | current (normative) | candidate: `examples/`, `docs/` | not-checked | Check example and docs placement |
| B11 | "Adding an integration requires a manifest, an upstream pin or explicit `null` while experimental, conformance cases, an example, docs, and tests." (L32-33) | process/count | current (normative) | candidate: integration intake checks, CI validation | not-checked | Verify each required artifact is enforced for a new integration |
| B12 | "Ordinary manifest updates are R2; changing an authority surface is C0. Unknown paths still fail closed to C0." (L34-35) | authority/tier | current (normative) | candidate: policy risk mapping, fail-closed classifier | not-checked | Check manifest paths map to R2, authority changes to C0, unknown paths to C0 |
| B13 | "The integration set is visible from one directory and can be validated in CI." (L39) | behavior | current (normative) | candidate: `integrations/`, CI validation job | not-checked | Verify CI validation exists and covers the integration set |
| B14 | "`gh-aw` starts as `authority: none`, `channel: experimental`, with no production pin until one is recorded upstream." (L41-42) | field/status | current (initial state) | candidate: `integrations/gh-aw.json` | not-checked | Check `gh-aw` manifest authority/channel/pin values |

## Findings

- `B1` and `B2` couple a count ("one manifest") to a fixed path and index shape; both are directly testable against the tree.
- `B4` is the central authority claim: an integration manifest can index evidence but never permit a merge.
- `B5` is the only explicit target item; the rest are current layout rules.
- `B14` is scoped by "starts", so later `gh-aw` changes would not contradict the ADR unless the initial-state record is absent.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: `B5`'s per-id adapter sub-path may legitimately be absent.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to inspect `integrations/`, schema/authority behavior, directory layout, and `gh-aw` manifest against B1-B14.
