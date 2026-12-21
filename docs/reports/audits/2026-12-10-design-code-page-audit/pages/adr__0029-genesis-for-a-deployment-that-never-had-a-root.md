# Structural audit: docs/adr/0029-genesis-for-a-deployment-that-never-had-a-root.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: research (Deferred/Experimental ADR; code shipped but not v0.1 authority)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; ADR registry/status cross-check; code presence checked
read-only; no LegacyPilot external system queried.

Labeling: **correct and explicit**. L3 says "Deferred/Experimental by ADR 0040
(2026-12-09); code is not a v0.1 authority claim; quarantine/delete pending."
The page retains the rejected/corrected reasoning (G3 false premise) and does
not present `ROOT_NEVER_HELD` as an accepted v0.1 path.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Status: Deferred/Experimental by ADR 0040 (2026-12-09); code is not a v0.1 authority claim; quarantine/delete pending." (L3) | status/authority | current | `docs/adr/status.json` 0029 = Deferred/shipped; `docs/adr/README.md:55`; ADR 0040 amends 0029. | verified | Correct quarantine label; the code/status split is explicit. |
| C02 | "Amends: ADR 0028 ..., not supersedes it." (L5) | relationship | historical | `docs/adr/0028-root-recovery.md:3` Deferred/shipped; ADR 0029 is listed as amending it in the ADR registry. | verified | No supersession claim. |
| C03 | LegacyPilot pins `11:c9:af:83:...:ac:8d`; no host key exports it; three paths exist and each refuses (L11-53). | case evidence | historical | Page's recorded LegacyPilot facts; this repository does not contain LegacyPilot's deployment history, so the external facts are not reproducible here. | self-asserted (case record) | Treated as the ADR's evidence record, not a current repo status. |
| C04 | Introduce `ROOT_NEVER_HELD`; narrower than genesis and keyless recovery; G1-G4 decide it; admission requires owner authority plus permanent surrender (L74-83, L238-265). | design/decision | deferred proposal | Code contains `ROOT_NEVER_HELD`, `classify_for_actor`, G1-G4 walk and surrender handling (`src/change_harness/root/root_establishment.py`); ADR 0040 quarantines it. | implemented-but-deferred | Shipped code is not an accepted authority claim; label is correct. |
| C05 | Measured correction: LegacyPilot's bundle carries `publicKey.hint` = the pinned key and verifies; G3 refuses; LegacyPilot is "key used and then lost"; see ADR 0031 (L179-188). | correction/evidence | historical | ADR 0031 exists and is Deferred by ADR 0040; the correction is retained in the page. | verified (internal record) | The correction is the decision-value core of this ADR. |
| C06 | Admission item 6: `root/recovery.sig` must be refused for `kind: root-never-held`; the existing `_stray_recovery_signature` exemption is a required new check (L253-264, L327-337). | security/requirement | deferred | The page records the required narrowing; its status says quarantine/delete pending. | historical requirement | Do not read as a live admission rule. |
| C07 | Trust boundary: root authority is GitHub admin for this path; `root-surrenders.json` is unsigned; `root/gates.lock` proves consistency, not authorship (L490-535). | risk/limitation | historical | Design caveats in the page; no current authority claim. | verified as caveats | Strong non-claims; they limit the deferred design. |
| C08 | Implementation shape and line references (L409-477); references to ADR 0007/0013/0028 and design pages (L563-572). | dependency/reference | historical | Referenced ADR/design pages exist; `src/change_harness/root_establishment.py` is a compatibility shim over `src/change_harness/root/root_establishment.py`. | verified | Line numbers are implementation-time snapshots, not current pointers. |

## Structural findings

- The page is correctly quarantined. It contains working code and a detailed
  "implemented" section, but the top status says the code is not a v0.1
  authority claim and quarantine/delete is pending; that is the operative label.
- The LegacyPilot-specific facts (fingerprint, host scan, 36 events) are external case
  evidence. They cannot be re-derived from this repository; the page is a
  decision record, not a live deployment report.
- At the audit base the cited test path `tests/test_root_establishment.py`
  still exists; at the working tree HEAD it has moved to
  `tests/integration/root/test_root_establishment.py`. The flat
  `src/change_harness/root_establishment.py` still works only because it is a
  compatibility shim; new code uses the `root` domain package.
- The ADR retains decision value: it records the failed premise, the G1-G4
  standard, the surrender limitation, and the trust-boundary caveats that any
  later revival must answer.

## Dependencies

- Markdown links resolve: ADR 0007, 0013, 0028 and the design pages exist.
- ADR 0031 is referenced in the measured correction and exists (Deferred by
  ADR 0040). No broken Markdown link.
- Stale historical test path only; no broken current runtime dependency.

## Disposition

**keep-labeled.** The Deferred/Experimental/quarantine status is accurate and the
page preserves the correction history. An owner must separately decide whether
to quarantine or delete the shipped experimental code; that decision is already
recorded as pending in the label.
