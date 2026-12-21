# Page audit: docs/design/history/root-establishment.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical design snapshot (deferred root path)
Audit state: design-judged (structural label audit; implementation parity not required)
Doc reader: batch5-structural-3 (Structural Auditor)
Code verifier: n/a

## Verification basis

- Read the page at the audit base.
- Checked the status banner against ADR 0037/0040/0042 and the ADR index.
- Checked the status-line code path and the page's references at base.
- Did not verify the establishment classifier or admission behavior.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "Historical/design snapshot. Not the current root path; see ADR 0037/0040/0042." (L3) | lifecycle/status | historical | Header is explicit; ADR 0040 Q2 says v0.1 is a no-root preview and ADR 0028/0029/0031/0033/0034 are deferred/quarantined. | verified | Strong non-enforcement banner. |
| C2 | "implementation exists in `root/root_establishment.py`, but ADR 0040 defers/quarantines the v0.1 authority path." (L6) | path/status | historical | There is no `root/root_establishment.py`. The canonical module is `src/change_harness/root/root_establishment.py`; `src/change_harness/root_establishment.py` is a compatibility shim to it. | not-found | Broken code-path citation; the implementation exists under `src/`. |
| C3 | "that state has four forms the current design conflates (ADR 0033 adds the fourth; the table's 'credentials' column is now four values, not three)" (L16-L18) | count/label | historical | The table immediately below has five rows: genesis, recovery, retirement without a key, never held, lost after use. The parenthetical at L27-L30 groups the last two as one "fourth credential", but the five states are not labeled as four forms. | contradicted | Count wording is inconsistent with the table; the design distinction remains intelligible. |
| C4 | "LegacyPilot is in recovery. The next adopter will be in genesis." (L32-L33) | history/state | historical | This is a dated claim about external deployments; it is not a current repository status claim and is not verifiable from this tree. | not-applicable | Historical context only. |
| C5 | "the anchor is the signed policy, whichever file that is, because both layouts have one and both put `root_fingerprint` in it" (L87-L94) | design/authority | historical target | The page's layout table matches the repository's full/lightweight policy examples; ADR 0040 defers the root authority path. | not-applicable | Retains design value; not current enforcement. |
| C6 | "ADR 0028 should be revised rather than superseded: the direction was right, the anchor file was wrong, and one state was missing." (L356-L357) | decision recommendation | historical | ADR 0028 is `Deferred/Experimental`; ADR 0033/0034 are also deferred by ADR 0040. The recommendation was not adopted as a current v0.1 authority. | verified | Correct historical recommendation; not current root guidance. |
| C7 | References: ADR 0007, ADR 0013, ADR 0028, C0/root design, root ceremony, consumer-root (L384-L389) | dependency | historical | All linked paths exist at base. ADR 0029 and ADR 0033 are named in the body as well; both files exist (0029 is titled genesis). | verified | No broken Markdown link. |

## Findings

- `C2` is the material broken dependency: the status line points to `root/root_establishment.py`, which does not exist. The canonical implementation is `src/change_harness/root/root_establishment.py`, with a shim at `src/change_harness/root_establishment.py`. A reader following the status line will not find the code.
- `C3`: the page says "four forms" but presents five state rows. The text tries to group "never held" and "lost after use" as one fourth credential, but the table's own credential column has five labels. This is a label/count inconsistency in a historical state machine, not an implementation claim.
- `C1`/`C6`: the page is correctly labeled historical and deferred; the genesis/recovery/tampering analysis retains decision value. It must not be read as the current root path (ADR 0037/0040/0042 control that).
- `C7`: all linked pages/ADRs exist. No broken Markdown links were found beyond the code-path citation in C2.

## Proposed disposition

- `drift_type`: stale path + internal label/count drift.
- `design_disposition`: update-label
- `repair_target`: doc
- `owner_decision`: no
- Next action: correct the status line to `src/change_harness/root/root_establishment.py` (or state that the module is quarantined under `src/`), and either say "five states grouped into four credentials" or split the table/label consistently. Keep the historical banner and deferred classification.

## Repair applied 2026-12-11T02:26Z

historical body frozen, path/status labels corrected.
