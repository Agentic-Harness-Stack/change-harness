# Page audit: docs/adr/0039-source-and-test-layout.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: proposed design (Slice 0 normative; wider layout is a candidate)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the status against `docs/adr/README.md`, `docs/adr/status.json`, and ADR 0040 Q3.
- Checked the related ADR and design-document paths at base.
- Checked the hosted `service-authority` job named in the implementation note.
- Did not verify the SCC refactor, test moves, or packaging behavior.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: Proposed, 2026-12-09; only Slice 0 is normative (ADR 0040 Q3); the 56-module map is a candidate." (L3) | lifecycle/status | proposed/target | `docs/adr/status.json` has 0039 `Proposed`, implementation `partial`, note "Slice 0 only ... 56-module/238-test map is a non-normative candidate"; ADR 0040 Q3 says only Slice 0 plus a candidate framework. | verified | The status is precise about what is normative and what is candidate. |
| C2 | "Implementation note (2026-12-09): the hosted `service-authority` job now installs `-e . -e "services/control-plane[server]"`, runs the service discovery/count guard and tests, and gates the required `test` check." (L4-L8) | implementation note | current | `.github/workflows/ci.yml` has a `service-authority` job that installs the package/service extra, runs service tests, and the `test` job depends on it; the service tests are under `services/control-plane/tests`. | verified | The note is an implementation claim, but it is current and checkable. |
| C3 | "Related: ADR 0001 ..., ADR 0036 ..., ADR 0037 ..., ADR 0038 ..., `docs/design/architecture/source-layout.md`, `docs/design/architecture/directory-structure.md`." (L9-L11) | dependency | proposed | All four ADRs and both design paths exist at base. | verified | No broken link or path. |
| C4 | "ADR 0001 is a target sketch: a 13-line tree and five `src` layer names with no module, test, or dependency map." (L15-L16) | history/label | historical context | ADR 0001 is Accepted and is described in the ADR index as amended by ADR 0040 (current flat tree authoritative; no moves; target sketch). | verified | The "target sketch" framing matches the current ADR index. |
| C5 | "only Slice 0 is normative now" and the Slice 0 list (canonical extraction, SCC/import test, packaging prerequisites) (L31-L44) | target/decision | target | `src/change_harness/canonical.py` and its tests exist at base; this audit does not re-run the full Slice 0 acceptance suite. | not-applicable | Correctly labeled target/normative scope; implementation evidence is outside this structural audit. |
| C6 | "ADR 0001 remains the accepted target sketch. ADR 0039 does not replace its `src` decision by implication." (L65-L68) | authority/label | proposed | ADR 0001 is Accepted; ADR 0039 is Proposed. The sentence preserves ADR 0001's decision state rather than claiming a replacement. | verified | Consistent with the ADR index and ADR 0040. |
| C7 | "No source/scripts/tools/service moves before the gates ... The service stays separate and experimental." (L57-L64) | target/timing | target | ADR 0040 Q3 says no directory moves and the current flat tree is authoritative; ADR 0040 Q4 quarantines the control plane as experimental. | not-applicable | Correctly not implemented as a move authorization. |

## Findings

- `C1`/`C6`: the decision state and scope are explicit and do not compete with ADR 0001; the page retains value as the record of why the detailed layout map was reduced to Slice 0.
- `C2`: the implementation note is corroborated by the CI job and service-test location; it is not an enforcement claim about R1/R2.
- `C3`: all linked ADRs/design contracts exist. No broken dependencies.
- `C5`/`C7`: the normative Slice 0 and the "no moves" gate are correctly target/constraint statements, not claims that the wider layout exists.
- No misleading current/target conflation found.

## Proposed disposition

- `drift_type`: none.
- `design_disposition`: keep-labeled
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Do not treat the 56-module map or the candidate package layout as authorized by this page.
