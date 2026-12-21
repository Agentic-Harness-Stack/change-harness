# Page audit: docs/design/history/retirement-without-key.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/design snapshot (retirement-without-key mechanism exists in code, not admitted in v0.1)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: historical banner, the accuracy of the LegacyPilot premise, the
code-path/line references, and whether the page is presented as current
guidance. Implementation parity is not required; the mechanism is deferred.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Historical/design snapshot. Not current enforcement; see ADR 0037/0040." (L3) and "Status: historical design; classification code exists ... but v0.1 does not grant this recovery path (ADR 0040)." (L6) | status/lifecycle | historical | ADR 0040 lists 0028/0029/0031/0033/0034 as deferred/withdrawn and their code as not an accepted v0.1 authority (`docs/adr/0040-v0-1-authority-decisions.md:60-63`); ADR 0031/0033/0034 are Deferred in `docs/adr/status.json`. | verified | Banner and status correctly disclaim current enforcement. |
| C02 | "classification code exists in `root/root_establishment.py`" (L6) | path | historical/current code | `root/root_establishment.py` does not exist; the canonical module is `src/change_harness/root/root_establishment.py`, which defines `RETIREMENT_WITHOUT_KEY` at L170 and handles it in `classify_for_actor` at L566-605. | contradicted (stale path) | Fix the path; the code claim is otherwise true. |
| C03 | "LegacyPilot ... that private key was never generated (#299 ...)" (L21-23) | historical fact | historical | ADR 0031, a later decision record, says LegacyPilot's root private half "really existed and really signed" and the policy bundle verifies under the pinned key at `daabecbc` (`docs/adr/0031-recovery-when-the-ledger-predates-root-key-id.md:13-19`). | contradicted | Material factual conflict; the page's LegacyPilot premise is superseded by ADR 0031. |
| C04 | "`verify.py:635-639` ... A root establishment is the one C0 class whose approval cannot be a root signature" (L27-32) | authority/quote | historical | The quote now lives at `src/change_harness/verification/verify.py:1439-1443`; the text is present, but the file/line reference is stale (`verify.py` is not at repository root). | partial (quote exists, path/line stale) | Update path/line; no semantic drift. |
| C05 | The missing fourth shape, `retirement-without-key`, with conditions `kind == lost-key`, base/head different, no recovery signature (L63-80) | design | historical/target | `src/change_harness/root/root_establishment.py:170,1482` defines the kind and returns it for the keyless `lost-key` shape; tests cover it. | verified (code exists, not admitted) | The design is implemented as an experimental classification, not a v0.1 authority path. |
| C06 | Security argument: owner authority plus non-repudiable ledger trace; equivalent to genesis (L56-72, L82-108) | security rationale | historical | ADR 0029/0031/0033 debate the same owner/evidence tradeoff; ADR 0040 defers the rescue chain and quarantines the code. | verified as historical rationale; not current policy | Decision value is historical; do not treat as an approved current path. |
| C07 | "实现并合入后，LegacyPilot 走的是 ... gate 放行 ..." (L200-212) | status/outcome | historical/target | ADR 0031 says LegacyPilot is `unknowable`, not `retirement-without-key`, and stays blocked; root-adoption says lost-root establishment is quarantined and the former LegacyPilot records were removed (`docs/operations/root/root-adoption.md:1-3`). | contradicted | The projected LegacyPilot outcome did not happen; the page should not read as a live procedure. |
| C08 | Implementation locations and conditions (L115-140) | plan | historical/target | The classification code exists at the canonical package path; the page's `root/root_establishment.py` and `classify_for_actor():279-280` references are stale. | partial | Path/line update needed; the design itself is deferred. |

## Findings

- The historical banner is explicit, but the page's LegacyPilot premise is materially
  contradicted by the later ADR 0031: the key existed and signed, so LegacyPilot is not
  a `retirement-without-key` case. The projected "LegacyPilot goes through" outcome is
  therefore false as current guidance.
- The code-path references are stale: the classifier is at
  `src/change_harness/root/root_establishment.py`, not `root/root_establishment.py`,
  and the quoted `verify.py:635-639` text moved to
  `src/change_harness/verification/verify.py:1439-1443`.
- The mechanism itself exists (`RETIREMENT_WITHOUT_KEY` plus owner and
  `evidence_proves_unused` checks), but ADR 0040 defers it and the root-adoption
  page quarantines lost-root establishment. The page should retain the historical
  design rationale without implying a usable v0.1 path.
- No broken markdown links; the broken references are inline code paths.

## Proposed disposition

- `drift_type`: `historical-design-with-contradicted-case`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no (the deferral is already an owner decision; the repair is a
  historical correction)
- Next action: add a note that ADR 0031 supersedes the LegacyPilot premise and that the
  path is deferred/quarantined; correct the code path and line reference. Keep the
  page as history rather than treating the projected LegacyPilot flow as current.

## Repair applied 2026-12-11T02:26Z

historical body frozen, path/status labels corrected.
