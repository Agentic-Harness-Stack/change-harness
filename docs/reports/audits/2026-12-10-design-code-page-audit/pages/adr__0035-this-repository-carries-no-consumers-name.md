# Structural audit: docs/adr/0035-this-repository-carries-no-consumers-name.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical (rejected ADR; retained for decision value)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; ADR registry/status cross-check; current tree inspected
for `establishments/`, `root/apps.yaml`, and the named literal sets.

Labeling: **partly stale**. The rejection label is correct, but the status line
also asserts a current fact that no longer holds: `establishments/` is absent
from the base tree, and `root/apps.yaml` does not name LegacyPilot or doc-harness.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: Rejected as written by ADR 0040 (2026-12-09); root/apps.yaml and establishments/ name LegacyPilot/doc-harness." (L3) | status/current | current | `docs/adr/status.json` 0035 = Rejected/none; `docs/adr/README.md:61` repeats the clause. `establishments/` is absent at base (`git ls-tree -r 2420fd8 establishments` is empty); `root/apps.yaml` lists `change-harness-bot` and `change-harness-merger`, not LegacyPilot. | **contradicted (second clause)** | The rejection remains true; the "right now" fact is obsolete. |
| C02 | Date 2026-12-08; amends ADR 0033 §1 and ADR 0034 §"Where the record lives"; baseline `dc46e91...`. | relationship/evidence | historical | ADR 0033/0034 exist and are Deferred/shipped; baseline commit exists. | verified | Historical relationship still accurate. |
| C03 | "Right now it has three of those facts, and they are load-bearing" with `establishments/Agentic-Harness-Stack__LegacyPilot.json` and `.pin.json` (L16-21). | evidence/state | historical snapshot | At the ADR's date these were the facts; the directory is now removed. | stale (historical context) | The context section is a 2026-12-08 snapshot, not current tree state. |
| C04 | Second consumer requires this repository to ship a new version; literal digest sets in `establishment_records.py`, `pin_lines.py`, `check_lightweight_trust.py`; `AUDITED_ESTABLISHMENT_REFS` holds exactly one LegacyPilot entry (L32-48). | problem/cost | historical | The named modules exist (some moved under `src/change_harness/root/`); the current literal sets have been emptied after `establishments/` removal. | stale (historical) | Correctly records the problem the ADR addressed; not current counts. |
| C05 | Decision: no consumer identity in this repository; `establishments/` leaves; literal sets replaced by history reachability; `AUDITED_REUSE_REFS` may stay a literal set (L50-99). | decision/design | rejected-as-written | ADR status says Rejected as written; however `establishments/` removal and test renames appear to have landed. | partially applied | Rejection and partial application coexist; the status note does not say so. |
| C06 | Renames six tracker/round-number test modules and adds `tests/contract/test_test_names_are_readable.py` (L97-99). | implementation/process | historical | `tests/contract/test_test_names_are_readable.py` exists. | verified | The rename mechanism exists; not evidence the whole ADR was accepted. |
| C07 | Scope not decided: where the consumer-side record lives; existing LegacyPilot records move later (L101-126). | scope/limitation | historical | Self-recorded; no current consumer record path is claimed. | historical | Correctly leaves the open design question open. |
| C08 | Migration: this ADR and rename ship together and are revertible; `establishments/` removal ships after a replacement path exists (L124-126). | migration/status | historical | The removal has since happened (directory absent); a replacement path is not assessed here. | stale ordering | The stated ordering is historical; do not read it as current release guidance. |

## Structural findings

- **Status-line fact is stale.** `establishments/` was removed from the reference
  tree before the audit base, and `root/apps.yaml` names only the reference
  repository's bot/merger Apps. The clause "root/apps.yaml and establishments/
  name LegacyPilot/doc-harness" is false as current state.
- **Rejection vs partial application.** The ADR is Rejected as written, yet the
  `establishments/` removal and the test-rename guard exist. The status note
  should distinguish "rejected as written" from "parts later applied" so a
  reader does not infer that the current tree still carries LegacyPilot records.
- The ADR index repeats the same stale clause at `docs/adr/README.md:61`; fix the
  ADR status line and the index together.
- Code line references have drifted: `root_policy.py:165-169` is now
  `src/change_harness/custody/root_policy.py:181` (the `RESERVED_C0` tuple still
  includes `establishments/**`). This is historical line drift, not a current
  behavior claim.
- The page retains decision value: it explains why consumer names and per-record
  literal sets do not belong in the mechanism repository.

## Dependencies

- Markdown links to ADR 0033/0034 resolve; both exist and are Deferred.
- Named modules `establishment_records.py`, `pin_lines.py`, and
  `check_lightweight_trust.py` exist (some at moved paths or via compatibility
  shims).
- Factual dependency broken: the status-note claim that `establishments/` exists
  and names LegacyPilot.

## Disposition

**update-label.** Correct the status note to record the rejection and the later
partial application, e.g. "Rejected as written by ADR 0040; `establishments/`
has since been removed, root/apps.yaml names only the reference repo, and the
test renames landed." Keep the ADR and its context as historical decision value;
do not archive it.

## Repair applied 2026-12-11T02:40Z

status note corrected for removed establishments and reference-only apps.
