# Page audit: docs/adr/0031-recovery-when-the-ledger-predates-root-key-id.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical/deferred decision record
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: Deferred/amended labels, whether the LegacyPilot analysis is still
presented as current guidance, links to ADR 0028/0029/0033, and the status of the
rescue chain.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Deferred by ADR 0040 (2026-12-09); amended by ADR 0033; rescue chain not accepted." (L3) | status/relation | historical (deferred) | `docs/adr/status.json:266-272` has `status: Deferred`, `implementation: none`, `amended_by: ["0033"]`; `docs/adr/README.md:57` matches. | verified | Explicit lifecycle and amendment labels. |
| C02 | "LegacyPilot declared a root on 2026-11-26, and that root's private half really existed and really signed." (L13-19) | historical evidence | historical | The page states the policy bundle signed at `daabecbc`; that object is not in this repository (`git cat-file -e daabecbc^{commit}` fails), so the claim is external-deployment evidence and was not independently re-walked here. | not-verified (historical external evidence) | Correct as a historical analysis; not a current repository fact. |
| C03 | "origin/ledger holds 36 events ... root_key_id: absent from every event" (L23-31) | historical data | historical | LegacyPilot's ledger is not in this repository; the audit can only confirm the distinction the page relies on exists in code. | not-verified (external ledger) | Snapshot, not current repo proof. |
| C04 | "`ledger.root_authorization` ... `not-involved` / `unknowable`" (L35-42) | behavior | current mechanism | `src/change_harness/root/root_establishment.py:111-144` defines `unknowable`, refuses to map it to `not-involved`, and exposes the `not-involved` predicate. | verified | The three-state reader is real. |
| C05 | "Nothing in the current design decides this case ... LegacyPilot stays blocked until one of the three is built." (L60-95) | decision/status | historical (amended) | The status line says amended by ADR 0033; ADR 0033/0034 are Deferred/experimental (`docs/adr/README.md:59-61`), and the current root-adoption page is explicitly quarantined (`docs/operations/root/root-adoption.md:1-3`). | partial | The body predates the ADR 0033 amendment; the header and index carry the current relation. "Nothing decides" is no longer literally current. |
| C06 | All three options require "a record outside the pull request being admitted" (L89-91) | principle | historical/target | ADR 0033 adopts the external-record requirement and remains Deferred; ADR 0034 records the pin-line path. | verified | The principle survives; the rescue chain is not accepted. |
| C07 | Links to ADR 0028 and ADR 0029 (L113-114) | dependency | historical | Both files exist; both are Deferred with shipped experimental code (`docs/adr/status.json` 0028/0029 entries). | verified | No broken link; linked ADRs are also non-current authority. |

## Findings

- `C01`: Status, amendment, and "rescue chain not accepted" are consistent across
  the ADR index and body.
- `C02`/`C03`: The LegacyPilot ledger and commit are external evidence. They are not
  reproducible from this repository, but the page presents them as a historical
  analysis, not as current repo state. No broken repository dependency.
- `C05`: The body's "nothing in the current design decides this case" predates the
  ADR 0033 amendment named in the header. A reader who skips the status line can
  read the analysis as current; the status line is explicit, so this is a
  presentation risk rather than a status contradiction.
- The linked 0028/0029 pages are Deferred; none of this is current v0.1 authority.

## Proposed disposition

- `drift_type`: `deferred-amended-history`
- `design_disposition`: `keep-labeled`
- `repair_target`: none
- `owner_decision`: no
- Next action: none. Keep the Deferred/amended header as the authoritative label;
  if the page is revised, add a body sentence pointing to ADR 0033's outcome
  rather than treating the three options as still undecided.
