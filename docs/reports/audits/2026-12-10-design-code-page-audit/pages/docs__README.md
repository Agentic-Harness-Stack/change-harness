# Structural audit: docs/README.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: index (navigation; no enforcement claim)
Audit state: structural-judged (no implementation parity required)
Doc reader: Kilo (batch5-structural-1)
Evidence: full page read; relative-link scan; directory/status cross-checks at base.

Labeling: **correct**. The page names `program-status.md` as canonical current
status (L3) and labels `status.md` as H1 history that "must not override current
enforcement" (L3). The boundary statement (L45) matches the current authority
declaration and the ruleset description in `program-status.md`.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Note |
|---|---|---|---|---|---|---|
| C01 | "Canonical current status: `program-status.md`. `status.md` is H1 history and must not override current enforcement." (L3) | status/authority | current | `docs/program-status.md:1-12`; `docs/status.md:1-3` states the same precedence. | verified | Correct precedence; no invented status. |
| C02 | Links for status, glossary, roadmap, plan, ADRs, design, product, security, service, RFCs, reviews, operations, reports, releases, shadow reports, assets (L5-20). | navigation/path | current | All relative link targets exist; no broken Markdown links. | verified | `plan.json`, `releases/`, and `reports/shadow/` are real paths. |
| C03 | Design domains (`authority`, `architecture`, `admission`, `verification`, `permits`, `hosts`, `control-plane`, `adoption`, `research`, `history`) each have a README; product/security/service indexes link targets but are not live evidence (L22-29). | navigation/status | current | All ten domain directories and READMEs exist; product/security/service READMEs exist. | verified | Target/product pages are described as target indexes, not enforcement. |
| C04 | `operations/` reader-task layout, `reviews/README.md` as the only active registry, `reports/` dated observations, `assets/` presentation-only, flat `adr/`/`rfc/` (L30-39). | navigation/status | current | `docs/operations/*`, `docs/reviews/README.md`, `docs/reports/{audits,smoke,shadow}`, `docs/assets/`, `docs/adr/`, `docs/rfc/` all exist. | verified | The domain README convention is present in every listed design domain. |
| C05 | Root is reserved for the index, glossary, roadmap/plan, and the two status documents; do not invent parallel `ops/` or `review/` directories (L41-43). | path/authority | current | `docs/` root holds only `README.md`, `glossary.md`, `roadmap.md`, `plan.json`, `program-status.md`, `status.md`; no `docs/ops` or `docs/review`. | verified | Integrity baseline permits both status files (`tools/check_docs_integrity.py:47-53`). |
| C06 | "Current boundary: R0-only preview (`root/authority.yaml`), while the policy declares R3 as the target ceiling. R1-R3 are not enabled..." (L45). | authority/status | current | `root/authority.yaml:19-20` `current_mode: R0-only-preview`; `docs/program-status.md:3-10`; `docs/operations/r1/r1-readiness.md:42` same ruleset gap. | verified | `root/authority.yaml` itself says some fields are declaration-only; the page correctly defers enforcement meaning to `program-status.md`. |
| C07 | "#672 is closed without the ruleset verdict/root-approval control." (L45) | live-control/status | current | `docs/program-status.md:7-10`; `docs/operations/r1/r1-readiness.md:42`; `docs/adr/0022-do-not-gate-the-ruler.md:3,48`. | verified | Consistent with the required-check audit and ADR 0022 note. |

## Structural findings

- The index is a pure navigator: it does not claim any target capability is
  live, and it explicitly makes `program-status.md` the authority for current
  status.
- No broken relative links and no missing linked directory.
- The "Current boundary" line is the only enforcement-adjacent claim, and it is
  the same boundary recorded in `program-status.md` and `r1-readiness.md`. No
  status invention was found.

## Dependencies

- All linked pages and directories exist.
- No ADR or external dependency is claimed by this page.

## Disposition

**keep-labeled.** The index labels and links are accurate. Enforcement status is
correctly delegated to `program-status.md`; no label or content change is
required for this batch.

## Current-main revalidation 2026-12-10T16:00Z

Structural revalidation at `dd7ea5e3d7a1f0a8fa4ae17d8db1d29ce3d45c14`
(`HEAD` = `origin/main`); the page is unchanged since `7f5a73f` (#807).

- All 17 relative Markdown links resolve; no broken links.
- `docs/` root holds exactly the six files named by the integrity baseline
  (`README.md`, `glossary.md`, `plan.json`, `program-status.md`, `roadmap.md`,
  `status.md`); all ten declared design domains have `README.md`; the
  `operations/`, `reviews/`, `reports/{audits,smoke,shadow}`, `assets/`, `adr/`,
  and `rfc/` paths exist; there are no parallel `docs/ops/` or `docs/review/`
  directories.
- The L45 boundary is verified: `root/authority.yaml` is
  `current_mode: R0-only-preview`/`target_risk_ceiling: R3`; the three
  `policies/*.policy.json` files declare `risk_ceiling: R3`; #672 is
  `CLOSED`/`COMPLETED` and the live ruleset still lacks the verdict/root check;
  the PPTForge Phase B R2 path exists in `examples/pptforge/phase-b` and ADR
  0042; the release freeze is recorded in `docs/operations/release-channels.md`.
- The only docs-integrity failure found in this pass is outside this page:
  `examples/community/workbuddy/README.md` has two broken relative links after
  the #812 move. Details: `../sync/2026-12-10T1600.md`.

**Disposition:** **keep-labeled**. No content or link change is required for
`docs/README.md`; no source page was modified.
