# Structural audit: docs/program-status.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: report (canonical current program status)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: base page read with `git show 2420fd8:...`; working-tree HEAD
`bd0bf45` compared; ruleset/review/ADR claims cross-checked against repo docs.

Labeling: **mostly correct; one base-time release-status gap**. The banner is
explicit that the current implementation is the v0.1 R0-only preview and that
percentages are not a live-enforcement claim. At base the page does not record
the already-published `v0.1.0.dev0` tag that the release-channel note describes;
#784 adds that exception at HEAD.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Final-state target: ADR 0041-0044. Current implementation remains the v0.1 R0-only preview; percentages are not a live-enforcement claim." (L3-5) | status/authority | current | ADR 0040 Accepted/current; 0041-0044 target; `root/authority.yaml:19-20` current_mode R0-only-preview. | verified | No L5/production claim. |
| C02 | Declared policy target `R3-unrestricted`/`risk_ceiling: R3`; effective deployment R0-only; R1-R3 not enabled; #672 closed without the control; ruleset requires only `test`, `test-311`, `ledger-integrity` with an `always` bypass (L6-10). | live-control/status | current | `docs/operations/r1/r1-readiness.md:42`; `docs/operations/gate/required-check-audit.md:62`; `docs/adr/0022-do-not-gate-the-ruler.md:3,48`. | verified | Matches the required-check audit. |
| C03 | "Last updated 2026-12-10 against origin/main 2d54dc3; test counts are reported by CI, not frozen here." (L12) | freshness/evidence | current snapshot | `2d54dc3` is an ancestor of the working HEAD `bd0bf45`; the page names its base rather than claiming live HEAD. | verified as snapshot | Two commits behind HEAD; explicit base prevents a false live claim. |
| C04 | 2026-12-10 deployment/release snapshot: current authority 0040; implemented target preview; still not implemented/claimed; v0.1 distribution gap (L14-31). | status/scope | current | `docs/operations/release-channels.md:22-44`; target statuses match. | verified | Correct target/preview distinction. |
| C05 | At base, the release snapshot omits the `v0.1.0.dev0` prerelease/tag and links to a release note that says no tag is authorized. (Base L14-31; HEAD adds "Release exception" at L18-21.) | release status | current | Tag exists; base release-channels has no recorded exception; HEAD #784 adds it to both pages. | **gap at base; fixed at HEAD** | This is the only material status gap found. |
| C06 | Completion view: weighted target completion ~58%, R0-only preview ~92%, L5 not achieved; branch state/merge queue target, not current (L37-56). | status/metrics | current estimate | Page's own target-weighted estimates; banner says percentages are not enforcement. | self-asserted / bounded | No independent calculation needed; not a live-control claim. |
| C07 | Active review accounting: `docs/reviews/README.md` is the only active registry; nine findings D-02, D-06, D-07, D-08, D-12, D-13, D-15, D-19, D-20; closed list (L58-66). | governance/status | current (dated 2026-11-24) | `docs/reviews/README.md` is the only active registry and lists exactly those nine, but its header carries a snapshot warning and says "revalidate before relying on any open finding." | verified count / stale source date | The page dates the accounting 2026-11-24, so it does not claim revalidation. |
| C08 | "What already works" list, remaining order, closed-by-decision records (#317, #321, #659, #665, #324/#1), evidence main `2d54dc3`, no L5, prior-art status (L68-121). | capability/plan/status | current | Cross-checked against current design/operations pages, the review registry, and ADR statuses; no implementation parity required by this batch. | consistent | Capability-level claims; no R1-R3 enablement claimed. |

## Structural findings

- The banner and current/target split are strong. The page does not claim L5,
  R1-R3 enforcement, a hosted product, or production readiness.
- **Base-time release gap:** at `2420fd8`, the 2026-12-10 snapshot omits the
  `v0.1.0.dev0` tag while telling readers to see the release-channel note, whose
  base version says no tag is authorized. The tag exists. HEAD #784 adds the
  "Release exception" bullet to this page and the exception paragraph to
  release-channels. At HEAD the record is consistent.
- The "Main: 2d54dc3" evidence line is two commits behind the working HEAD
  `bd0bf45`. Because the page explicitly says "Last updated ... against
  origin/main 2d54dc3", this is a snapshot statement, not a false HEAD claim;
  refresh before sign-off if exact HEAD state matters.
- The active review accounting is dated 2026-11-24 and the registry itself
  warns it predates ADR 0040-0044 and the current ruleset. The page does not
  claim revalidation, but readers should not treat the nine findings as freshly
  reproduced by this batch.
- No broken Markdown links; the release-channel link resolves.

## Dependencies

- `root/authority.yaml`, `docs/operations/r1/r1-readiness.md`,
  `docs/operations/gate/required-check-audit.md`, `docs/reviews/README.md`, and
  `docs/operations/release-channels.md` exist and corroborate the status claims.
- The `v0.1.0.dev0` tag exists; base pages do not record it. No broken links.

## Disposition

**update-label at base; keep-labeled at HEAD.** Add the `v0.1.0.dev0` release
exception to the base snapshot; #784 already did so. If the audit is rebased to
HEAD, keep the page as labeled and only refresh the dated main/review-accounting
snapshots when a new status snapshot is issued.

## Current-main revalidation 2026-12-10T16:00Z

- Revalidated at `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14` (`HEAD` =
  `origin/main`); audit base remains `2420fd8`. The page's last change is
  `7f5a73f` (#807), which added the product/consumer banner and shifted later
  lines; the line references below are current-HEAD lines. No source page was
  edited.
- Live/code checks: `gh issue view 672`; live `main protection` ruleset
  `27826412`; `gh release view v0.1.0.dev0`; PyPI JSON (404);
  `docs/adr/status.json`; `docs/reviews/README.md`;
  `python3 scripts/check_trust_policy.py ...`; `python3
  tools/check_docs_integrity.py`; relative-link scan.

| Claim | Disposition at `dd7ea5e3` | Current evidence |
|---|---|---|
| C01 banner: ADR 0041-0044 target, v0.1 R0-only preview, percentages not enforcement (L3-5) | **verified** | `docs/adr/status.json`: 0040 `Accepted`/`current`/`partial`; 0041-0044 `Accepted`/`target`/`none`; `root/authority.yaml:19-25` `current_mode: R0-only-preview`, `current_risk_ceiling: R0`. |
| C02 policy target/ruleset: R3 target, R0 effective, #672 closed without control, only `test`/`test-311`/`ledger-integrity`, `always` bypass, no verdict/root (L6-10) | **verified** | `gh issue view 672`: `CLOSED`/`COMPLETED`, closed 2026-12-09T03:23:06Z. Live ruleset requires exactly `test` (app 15368), `test-311`, `ledger-integrity`; bypass actor User 206904126 `bypass_mode: always`; no verdict/root/merge-queue rule. `policies/*.policy.json` declare `risk_ceiling: R3`. |
| C03 freshness: last updated 2026-12-10 against `2d54dc3`; counts reported by CI (L17) | **verified as a dated snapshot; stale for current main** | `2d54dc3` is an ancestor of HEAD, but HEAD is 55 commits ahead. The page itself was last changed at `7f5a73f`, after `2d54dc3`; the "last updated" base and `evidence` main line no longer describe current main. |
| C04 2026-12-10 snapshot: authority 0040; product R3 vs consumer R2; release exception; implemented/not-implemented lists (L12-39) | **substantively verified; one citation defect** | Live release is `v0.1.0.dev0`, prerelease, published 2026-12-10T10:05:51Z; release body says no PyPI and ADR 0041-0044 not live; PyPI names 404. `services/control-plane` has SQLite (`persistence/store.py`) and OAuth/Remote UI (`oauth.py`, `remote_ui/web.py`); `deploy/control-plane` has Dockerfile/compose/Helm; `deploy/signer`, `deploy/native`, and release/native/container/platform workflows exist. "Still not implemented" list is consistent except the `ADR 0043 §6.3` citation (N1). |
| C05 release gap: base snapshot omitted `v0.1.0.dev0`; HEAD adds the exception | **verified at HEAD** | The live prerelease and the "Release exception" bullet agree on 2026-12-10T10:05:51Z, experimental-only, no PyPI, freeze unchanged. |
| C06 completion view: weighted ~58%, R0 preview ~92%, L5 not achieved, merge queue target (L45-64) | **stale/internally inconsistent for the 58% figure; `92%` self-asserted; L5/merge-queue clauses verified** | The table's weights sum to 105%, and the listed completion values imply 63.19% normalized (66.35 points unnormalized), not 58%. `L5` is not achieved and the live ruleset has no merge queue. The 92% has no stated method. |
| C07 active review accounting: only `docs/reviews/README.md`; nine findings; closed list (L66-74) | **verified snapshot; stale date** | Registry header states "Active finding count at HEAD: 9" and lists exactly D-02, D-06, D-07, D-08, D-12, D-13, D-15, D-19, D-20; the registry still carries its 2026-11-24 snapshot warning and predates the current ruleset/ADR 0040-0044. |
| C08 what already works / remaining order / closed by decision / evidence (L76-129) | **mixed: most code claims spot-checked; adoption item 7 stale** | Key files exist and match the text: `scripts/check_admission_inputs.py` (DSSE PAE/key_id), `scripts/merge_tree_check.py` + `gate/github/merge_pr.mjs`, `scripts/run_admission_tests.py`, permit fields, `ch why`/`ch observe`, `scripts/pilot_preflight.py` (self-hosted refusal), upstream-watch CI. Six core emitted-artifact schemas exist (13 schema files total in `spec/admission/schemas`). Gate self-check ran `ok: true`; Python floor is 3.12; CI installs the package, checks the ledger chain, and rehearses the R1 ceremony with cosign 3.1.6. The `Main: 2d54dc3` line is stale. Issues #317/#321/#659/#665/#324/#1 are all `CLOSED`. **Item 7 ("Adopt profiles in zeren/doc-harness ... run a real R0 merge") is stale for LegacyPilot**: live `Agentic-Harness-Stack/LegacyPilot` runs `mode: enforce`, `autonomy: R0`, its main ruleset requires `change-harness/verdict`, and PR #307 merged 2026-12-09T13:21:26Z with that check `SUCCESS`; `doc-harness` is an active R1 shadow. See N2. |

### New findings

- **N1 — wrong gate reference.** `ADR 0043 §6.3 gates G1-G11` (L36) is
  misattributed: ADR 0043 has no §6.3 (headings at `docs/adr/0043-hosted-service-contract-and-security.md:14,25,90,101,117`).
  The acceptance gates are in `docs/design/control-plane/final-control-plane-service.md:663-681`,
  where G1-G11 are production gates and G12 is the first-live-PPTForge gate.
  The page should cite the service specification and distinguish G1-G11 from G12.
- **N2 — adoption status is stale/needs owner decision.** "zeren/doc-harness not
  yet adopted" (L56) and remaining-order item 7 (L98) no longer match live
  external state. LegacyPilot is configured enforce/R0 with a required
  `change-harness/verdict` and no ruleset bypass; its PR #307 merged with the
  verdict check green. `doc-harness` is configured shadow/R1, not historical.
  The ruleset was updated 2026-12-10T12:15:38Z; PR #308 merged
  2026-12-10T12:15:36Z with a failing verdict, and no post-update merge was
  observed. If "adopted" means "supported pilot" or "post-update merge", the
  owner must define that; otherwise the claim is stale.
- **N3 — distribution wording.** `ch demo` is absent from the CLI, PyPI names
  return 404, and the `uvx` channel has not been exercised. The claim is true
  end-to-end, but `release.yml` already contains gated `publish-pypi` /
  `verify-pypi` OIDC jobs (`vars.PYPI_PUBLISH == 'true'`); "PyPI trusted
  publishing unfinished" should be read as "not run/published", not "not
  implemented".
- **Links.** No broken Markdown links on this page (the single
  `operations/release-channels.md` link resolves). The repo-wide docs-layout
  test currently fails on a different page, `examples/community/workbuddy/README.md`;
  see `../sync/2026-12-10T1600.md`.

**Disposition:** `update-doc` (freshness/metrics/citation/adoption labels), no
label downgrade. Owner decisions: adoption classification, whether 58%/92% are
intended estimates or should be recalculated, and whether to refresh the
2026-11-24 review snapshot. No source page or live setting was modified.

## Repair applied 2026-12-11T02:28Z

gate/status/adopter/metrics and item 7 corrected.
