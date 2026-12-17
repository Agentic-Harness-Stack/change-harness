# Page audit: docs/operations/pilots/pptforge-true-release.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main; ledger base `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`)
Lifecycle: target (true-release evidence checklist; explicitly not live)
Audit state: code-verified
Doc reader: Page Auditor (wave 2-1)
Code verifier: Page Auditor (wave 2-1)

This page is new since the ledger base. No ledger, source, or existing doc was edited.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **not live / evidence checklist only**. `v0.3.2` is a pre-release." (L3) | status | current | GitHub release `v0.3.2` has `isPrerelease: true`, `isDraft: false`; `docs/releases/status.json` has `true_release: false` | verified | none |
| C02 | "This page turns the matching issue into an executable owner checklist; it does not create a release, tag, deployment, or true-release claim." (L3-L5) | scope | current | page is checklist; no execution evidence; release/tag predate it | verified | none |
| C03 | True release requires installation in PPTForge, per-deployment trust anchor, three reviewer seats and separate Apps live, ruleset applied with root/C0 approval, R0/R1/R2 canary plus rollback evidence (L9-L12) | design/definition | target | mirrors `docs/releases/v0.3.md:23-36` and `docs/operations/pilots/pptforge-pilot.md:5-22` | verified | Target definition; not a current claim. |
| C04 | "Until every row below is linked to evidence, the release workflow must keep publishing preview tags as pre-releases and `true_release` must remain false." (L14-L15) | behavior | current | `.github/workflows/release.yml:561-580` reads `docs/releases/status.json`; v0.3.2 published as prerelease | verified | none |
| C05 | Row 1 install: `uv tool install change-harness==0.3.2` (or published wheel) and `ch version` = `0.3.2` (L21) | command | current | PyPI JSON for `change-harness/0.3.2` returns HTTP 404; release assets include `change_harness-0.3.2-py3-none-any.whl`; release build job installed that wheel and ran `ch version` successfully; `publish-pypi`/`verify-pypi` were skipped because `vars.PYPI_PUBLISH != 'true'` | contradicted | The literal PyPI command fails; use the GitHub release wheel or enable PyPI publication. |
| C06 | Row 2 candidate generation: `ch setup` / Local Console setup form produces a reviewed candidate diff (L22) | behavior | current | `src/change_harness/setup.py:1-6,285-310`; UI setup form; `tests.integration.adoption.test_setup` + `test_consumer_setup_extras` (13 tests OK); setup UI tests (34 OK); changelog #977 | verified | Capability exists; not executed against PPTForge. |
| C07 | Rows 3-5: PPTForge root exists and is the only anchor; three reviewer keys/runners with 2-of-3 attestations; separate adjudicator/merger Apps (L23-L25) | prerequisite | target | root audit: no active signer, solo 1-of-1; no PPTForge root/reviewer registry; `root/apps.yaml` defines two Apps but no PPTForge installation | not-found | All three rows remain blocked. |
| C08 | Row 6: base-ref caller pinned to an audited 40-character harness SHA (L26) | prerequisite | target | `docs/operations/pilots/pptforge-pilot.md:78,234`; caller remains a template (`pptforge-pilot.md:447`) | not-found | Not pinned. |
| C09 | Row 7: exact observed check names; ruleset applied with root/C0 approval; required verdict/root checks (L27) | prerequisite | target | live main ruleset requires only `test`, `test-311`, `ledger-integrity`; `change-harness/verdict` absent; only bypass actor is a User with `always` | not-found | This is the main live-control blocker. |
| C10 | Row 8: protection snapshot reports `已受保护`, not merely no failure; freshness explicit (L28) | prerequisite | target | no PPTForge protection evidence; pilot status not live | not-found | No snapshot/evidence. |
| C11 | Rows 9-10: positive R0/R1/R2 canaries merge through the gate; C0 rejection, forged/replayed decision, wrong tree, tenant isolation refused (L29-L30) | prerequisite | target | no live canaries; negative formal/unit tests exist but no PPTForge run | not-found | Not executed. |
| C12 | Row 11: merge/ledger rollback and restore drill recorded; no stale permit remains (L31) | prerequisite | target | no rollback drill or transcript; formal model only | not-found | Not executed. |
| C13 | Row 12: link all evidence; set `true_release: true` only in a reviewed follow-up (L32) | process | target | `docs/releases/status.json` still false; gate table has no evidence links | not-found | Gate is open. |
| C14 | Commands/references links (install, root ceremony, C0 runbook, reviewer runner, pilot, ruleset audit, canary, release channels) (L36-L43) | dependency | current | all referenced paths exist | verified | none |
| C15 | Non-claims: checklist existence is not live evidence; green unit/acceptance suite is not true-release proof; pre-release/draft/simulation is not a true release; do not flip `true_release` without evidence (L47-L50) | boundary | current | consistent with page status and `docs/releases/status.json` | verified | none |

## Findings

- All status/definition claims are accurate. `v0.3.2` is a GitHub pre-release, `true_release` is false, and the release workflow enforces the preview/stable split from `status.json`.
- `C05` is the one actionable contradiction: the checklist's first command uses PyPI, but `change-harness==0.3.2` is not on PyPI (HTTP 404) and the release run's `publish-pypi` job was skipped because `PYPI_PUBLISH` was not true. The GitHub release wheel exists and the build job installed it successfully. Either change the command to the release wheel or enable PyPI publication.
- `C09`: the live main ruleset still requires only `test`, `test-311`, and `ledger-integrity`; `change-harness/verdict` is not required, and the only bypass actor is a User with `always`. The true-release gate is correctly marked blocked.
- Rows 3-11 are target prerequisites and are correctly not represented as current. The page does not overclaim live status.

## Proposed disposition

- `drift_type`: sync-drift (row 1 install command) plus valid-unimplemented prerequisites.
- `design_disposition`: update-doc; keep the checklist and gate definition.
- `repair_target`: doc (install command) and implementation (PyPI publication, ruleset/root/App/canary prerequisites).
- `owner_decision`: yes — choose PyPI vs release-wheel installation; authorize the root ceremony, App installation, ruleset application, and canary/rollback evidence.
- Next action: replace the PyPI-only command with the published wheel path or turn on PyPI publication; keep `true_release: false` until the five blocked rows have linked evidence.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read the page,
`docs/releases/status.json`, `.github/workflows/release.yml`, `docs/status.md`,
`root/trustees.yaml`, `root/apps.yaml`, and `docs/operations/r1/current-todo.md`;
queried `https://pypi.org/pypi/change-harness/json` -> HTTP 404; tags `v0.3.2`
-> `b00b2641`, `v0.3.1` -> `4d7600ac`. No source/doc/ledger edits.

### Fixed claims

- No base contradiction is fixed; the page is unchanged since the audit base.
  C01/C02/C03/C04/C14/C15 remain verified: `true_release: false`
  (`docs/releases/status.json:1-9`), release workflow reads it
  (`release.yml:561-570`), `v0.3.2` is a GitHub pre-release, and links resolve.
- C06 candidate capability still exists (`setup.py`; 15 setup tests pass) but is
  not executed against PPTForge. C07/C09-C13 target gates remain blocked: root
  audit shows no active signer; no PPTForge repo/root/registry; `root/apps.yaml`
  has separate harness Apps but no PPTForge installation; `docs/status.md:46`
  says the live main ruleset lacks `change-harness/verdict` and keeps the User
  `always` bypass; no canary/rollback/protection evidence exists.

### Remaining contradictions

- C05 row 1 (`pptforge-true-release.md:21`) still instructs
  `uv tool install change-harness==0.3.2`; PyPI returns HTTP 404 for
  `change-harness`, and `publish-pypi`/`verify-pypi` remain skipped unless
  `vars.PYPI_PUBLISH == 'true'` (`release.yml:586-615`). Only the GitHub release
  wheel asset exists; the literal command fails.
- Row 7 ruleset (`:27`) remains blocked: `docs/status.md:46` and
  `current-todo.md:87-88` say the live ruleset lacks verdict/root-approval and
  retains the `always` bypass. Row 12 (`:32`) remains false
  (`status.json:5`). Rows 3-11 remain target and correctly not represented as
  current.

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining includes
  doc sync-drift (install command) plus owner authorization for
  root/App/ruleset/canary/rollback and the install path, not only
  target/deferred.
- Owner decisions: choose PyPI publication vs the GitHub release wheel for row 1
  and word the page consistently; authorize the root ceremony, App installation,
  ruleset application, positive/negative canaries, and rollback evidence; only
  then a reviewed `true_release: true` change.

### Close verdict

- `blocked-decision` (remains open): fix the install row and complete
  owner-gated release evidence; not eligible for design-judged close.
