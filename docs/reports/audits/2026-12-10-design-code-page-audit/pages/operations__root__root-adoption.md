# Page audit: docs/operations/root/root-adoption.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/deferred procedure (lost-root establishment quarantined in v0.1)
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: the quarantine banner, whether the ADR 0033 procedure is
presented as an admitted current path, the empty audited-record set, and the
referenced code/tests.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Deferred and quarantined in v0.1: lost-root establishment is not an admitted authority path. No record is audited; the former LegacyPilot records were removed." (L1-3) | status/authority | historical/deferred | `src/change_harness/root/establishment_records.py:87-89` sets `AUDITED_ESTABLISHMENT_REFS = frozenset()` with a v0.1 quarantine comment; ADR 0033 is Deferred/shipped but not accepted v0.1 authority (`docs/adr/status.json` 0033 entry). | verified | Correctly disclaims current admission. |
| C02 | "This is the template and the procedure that ADR 0033 §The adoption procedure names as part of the deliverable, at item 2." (L7-17) | relation/status | historical | ADR 0033 has `### The adoption procedure (not code, and part of the deliverable)` at L281; ADR 0033 is Deferred. | verified | Consistent relation; linked ADR is not current authority. |
| C03 | "Use it only when ... the deployment once held a root key and signed at least once ... exactly one installation commit ..." (L24-40) | eligibility | historical/target | ADR 0033/0029/0028 define the same scope split; ADR 0029 is Deferred, ADR 0028 is Deferred. | verified as design | Eligibility is a target procedure, not a live admitted path. |
| C04 | PR adds `establishments/<slug>.json` and `.evidence.md`; record schema `change-harness/root-establishment/v0.1` (L68-85) | path/schema | historical/target | `establishments/` does not exist at base; the schema constant is in `establishment_records.py`; the page says former records were removed. | partial | The missing directory is consistent with the quarantine, not evidence the procedure is live. |
| C05 | "The parity test `tests/test_establishment_record_parity.py` requires ..." (L124) | test/dependency | historical/current | The test exists at `tests/unit/admission/test_establishment_record_parity.py`; `tests/test_establishment_record_parity.py` does not. | contradicted (stale path) | Fix the test path after the test-layout split. |
| C06 | "The deployment advances `reuse.ref` ... then opens its own `root/` PR ... Amended by ADR 0034" (L127-148) | plan/relation | historical/target | ADR 0034 exists and is Deferred/shipped; the pin-line amendment is present in the page. | verified | Linked ADR is target/deferred. |
| C07 | "A run that omits an input is not evidence ... compares nothing and still prints `RESULT: pass` with exit 0." (L88-110) | behavior | historical/current tool behavior | `scripts/check_establishment_record.py:281-319` makes `--record` required but leaves `--deployment-checkout`, `--known-use-policy`, and `--ledger` optional; missing-input notes are emitted rather than refusals. | verified (read-only code inspection; not executed) | The warning is accurate and material if the procedure is ever re-enabled. |
| C08 | R1-R7 rung table and "R7 ... is review, not code" (L150-156) | control/authority | historical/target | The checker covers R1-R6 and says R7 is not checked (`scripts/check_establishment_record.py:1-22`); ADR 0033 remains Deferred. | verified | No current admission claim. |

## Findings

- The quarantine banner is explicit and the implementation matches it: the audited
  record set is empty and `establishments/` is absent. The page is a deferred
  procedure, not current guidance.
- `C05` is a stale test path after the test-layout split. The parity test exists
  under `tests/unit/admission/`.
- `C07` is a real caution about the checker: missing inputs produce notes and may
  still report pass. It does not make the deferred procedure admissible; it is a
  limitation to preserve if the ADR is re-opened.
- The ADR 0033/0034 links exist and are labeled Deferred; no invented live status.

## Proposed disposition

- `drift_type`: `deferred-procedure-with-stale-test-path`
- `design_disposition`: `update-label`
- `repair_target`: doc
- `owner_decision`: no (quarantine is already owner-decided; only the path repair
  is needed)
- Next action: correct `tests/test_establishment_record_parity.py` to
  `tests/unit/admission/test_establishment_record_parity.py`; keep the
  deferred/quarantined banner and the checker's missing-input warning.

## Repair applied 2026-12-10T22:00Z

doc-only repair applied: parity test path moved to tests/unit/admission.
