# Page audit: docs/reports/audits/2026-12-08-overnight-readiness.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: historical point-in-time readiness report
Audit state: claims-extracted
Doc reader: batch5-structural-2 (Structural Auditor)
Code verifier: read-only evidence at base; no tests executed

Structural scope: whether the historical banner is explicit, whether 2026-12-08
status statements are presented as current, and whether the linked operational
docs and tools exist.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Historical point-in-time record; not current authority. See ADR 0040/0041-0044." (L3) | status/lifecycle | historical | Banner is explicit; the current authority is ADR 0040 for v0.1 and ADR 0041-0044 for target (`docs/adr/README.md:11-20`). | verified | Correct historical label. |
| C02 | Date 2026-12-08; baseline `7b93270`; scope OSS/CI/OPA/merge_group/R0 preview (L5-9) | timing/scope | historical | `git cat-file -e 7b93270^{commit}` succeeds at base; the report is a dated snapshot. | verified | Historical baseline; not a current HEAD claim. |
| C03 | "R0 candidate after independent-review fixes; not yet promoted. R1+ remains blocked." (L15) | status | historical (2026-12-08) | This is the report's own conclusion; later ADR 0040/0041-0044 changed the authority framing but did not turn R1 live. | verified as historical | Do not read as the current promotion status. |
| C04 | "OSS P0 inventory gaps: 0 ... 15 pins ... workflow findings 0 ... 3439 OK" (L17-31, L174-180) | count/evidence | historical | The report is a point-in-time record; the audit did not re-run the full suite or recount pins. Current `GATE_SCRIPT_FILES` is 187, already different from its snapshot. | not-verified (historical counts) | Counts are snapshot evidence, not current metrics. |
| C05 | "Gate classification still puts `.github/**`, `scripts/**`, `policies/**` in R2 while the design says C0; this invalidates the pinned-gate claim." (L43-50) | classification | historical "still open" | ADR 0040 later fixes C0 as `root/**`, `spec/**`, `.github/workflows/**`; `scripts/**` and `policies/**` are R2 (`docs/adr/0040-v0-1-authority-decisions.md:40-48`). | contradicted as current; correct as historical finding | Superseded by ADR 0040; do not reuse as a current gap. |
| C06 | Blockers: root-signed OPA bundle, live R1 registry, online Sigstore, required `exact-tree`, private attestation/dependency-review, zizmor blocking, Grype (L82-115, L182-190) | status | historical | Several remain open in later docs (R1 blocked; online transparency off; exact-tree required check not configured); some are still P2. The report itself is a 2026-12-08 snapshot. | partial (historical) | A mixture of still-open and later-resolved items; revalidate before citing. |
| C07 | "Status: R0 candidate; not promoted. Root/R1 and CI/remote blockers remain." (L174) | status | historical | The report's own final status; no current-authority claim. | verified as historical | Correctly limited to its snapshot. |
| C08 | Links to root-handoff, pilot, promotion-checklist, merge-group, zizmor-triage, transparency-modes, review archive (L82-190) | dependency | historical | All linked files exist at base; `docs/design/verification/transparency-modes.md`, `docs/operations/root/root-handoff.md`, etc. are present. | verified | No broken markdown link. |

## Findings

- The report is correctly banner-labeled as a historical point-in-time record. Its
  counts and blocker list are evidence from 2026-12-08, not current status.
- `C05` is the main drift: the report says the gate classification still treats
  `.github/**`, `scripts/**`, and `policies/**` as R2 while the design says C0.
  ADR 0040 later resolved the C0 globs; the report's "still open" wording is
  obsolete current guidance. The historical banner mitigates this, but a reader
  should not cite the item as an open issue.
- `C06` mixes items that remain open (R1 live, online transparency, exact-tree
  required check) with items later fixed or reclassified. Revalidate before citing.
- No broken links or missing operational dependencies.

## Proposed disposition

- `drift_type`: `historical-snapshot-superseded-classification`
- `design_disposition`: `keep-labeled` (historical), with a doc note if the report
  is ever cited as current
- `repair_target`: doc (annotation only) or none
- `owner_decision`: no
- Next action: keep the historical banner; if the report is linked as current
  guidance, add a one-line note that ADR 0040 superseded its C0 classification
  finding.
