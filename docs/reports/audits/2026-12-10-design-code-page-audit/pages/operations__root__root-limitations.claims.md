# Page audit: docs/operations/root/root-limitations.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Status: current v0.1 limitation; owner-only recovery." L3 | status/authority | current | candidate: `root/`, `docs/adr/0037`, `docs/adr/0040` | pending | - |
| C2 | "The reference repository has no active root key." L5 | status | current | candidate: `root/` trust artifacts | pending | - |
| C3 | "Lost-root recovery, genesis, and establishment are deferred/withdrawn in v0.1." L6 | behavior/status | current | candidate: root establishment/recovery code paths | pending | - |
| C4 | "There is no managed root custody and no automatic recovery path." L7 | capability/status | current | candidate: `src/change_harness/root_custody.py`, root recovery paths | pending | - |
| C5 | "A lost root requires re-onboarding under a new deployment root; do not treat an establishment record as authority in v0.1." L8-9 | behavior/authority | current | candidate: establishment records, onboarding/root policy code | pending | - |
| C6 | "No establishment or pin-line record is audited in v0.1. The former LegacyPilot records were removed and the audited sets are empty" L10-11 | status/schema | current | candidate: establishment/pin-line audit sets, `src/change_harness/establishment_records.py`, `src/change_harness/pin_lines.py` | pending | - |
| C7 | "the rescue code remains shipped but is quarantined, not an accepted authority path." L11-12 | status/authority | current | candidate: root rescue/rescue code path | pending | - |
| C8 | "See ADR 0037, ADR 0040, and ADR 0042." L14 | path | current | candidate: `docs/adr/0037*`, `docs/adr/0040*`, `docs/adr/0042*` | pending | - |

## Scope notes

- Whole page is a current v0.1 limitation statement, not a design target.
- C3/C5/C7 distinguish shipped-but-quarantined rescue code from accepted authority.
- No code verification performed; evidence column lists candidate surfaces only.
