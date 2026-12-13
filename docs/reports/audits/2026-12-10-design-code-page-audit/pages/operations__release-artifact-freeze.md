# Page audit: docs/operations/release-artifact-freeze.md

Base: `74b3f6244283726798a613248e4259de9bccce66` (current main)
Lifecycle: current (non-publishing v0.2 automation)
Audit state: code-verified
Doc reader: page-first audit (this pass)
Code verifier: page-first audit (same pass; tests/static checks executed)

Verification basis: read the page, `tools/artifact_freeze.py`, `.github/workflows/artifact-freeze.yml`,
`Makefile`, `tests/workflows/test_artifact_freeze_workflow.py`, and
`tests/package/test_artifact_freeze.py`; queried the live artifact-retention
setting. No workflow run or publish was performed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: current, **non-publishing** automation (2026-12-11). This page does not authorize a tag, GitHub Release, registry push, Helm repository upload, or PyPI publish. The release freeze ... remains in force." (L3-6) | status/authority | current | Page L3-6; `docs/operations/release-channels.md:7-15` keeps the freeze; `tools/artifact_freeze.py:2-16` states the non-publishing contract. | verified | — |
| C02 | The freeze answers which v0.2 artifacts exist, their SHA-256 digests, and which expected artifacts are missing/blocked; it never turns missing material or an unavailable tool into success. (L8-11) | behavior | current | `tools/artifact_freeze.py:417,440-459,647-690,723-785` records `blocked`/`missing`/`skipped`; `:777` `complete = statuses == {"present"}`; `--fail-on-incomplete` wiring `:1049,1171,1180`. | verified | — |
| C03 | Entry points: `tools/artifact_freeze.py`, manual workflow `artifact-freeze.yml`, and the v0.2 release scope page. (L13-19) | path | current | All three paths exist; workflow lines 1-18; page link L19. | verified | — |
| C04 | Expected artifacts: five Python wheels and five sdists (`change-harness`, `control-plane`, `signer`, `publisher`, `merger`), Windows portable ZIP + `.sha256`, Linux `.deb`/`.rpm`, `control-plane-image.tar`, packaged Helm chart + freeze values, and CycloneDX SBOMs when `syft` is available. (L21-33) | catalog | current | `tools/artifact_freeze.py:58-65` PACKAGES (five); expected entries `:283-363` for wheel/sdist, ZIP, deb/rpm, image tar, chart/values, image/native SBOM; `:624-690` syft handling. | verified | — |
| C05 | A complete freeze contains `SHA256SUMS`, `freeze-manifest.json`, `freeze-manifest.json.sha256`, and `freeze-report.md`. (L35-42) | artifact/schema | current | `tools/artifact_freeze.py:50-54` names the four files; `:246-250` writes SHA256SUMS; manifest/report generation below. | verified | — |
| C06 | `freeze-manifest.json` records `publishing.authorized`, `tag_created`, `registry_pushed`, `pypi_published`, and `github_release_created` as `false`. (L44-46) | fields | current | `tools/artifact_freeze.py:799-805` sets the publishing block with all five flags false. | verified | — |
| C07 | Status semantics: `present` = exactly one matching file and digest in SHA256SUMS; `missing` = not found; `blocked` = required tool/input unavailable or build failed; `skipped` = explicitly disabled; `ambiguous` = more than one match. `summary.complete` is true only when every required artifact is present; skipped groups are visible but not required for that run. (L48-61) | behavior | current | `tools/artifact_freeze.py:723-785` (skipped/missing/ambiguous/blocked/present), `:777-786` summary; page L58-61 matches. | verified | — |
| C08 | The workflow is manual only, has `contents: read`, never receives a write token, creates no tag, and uploads only a workflow artifact. (L63-66) | permission/security | current | `.github/workflows/artifact-freeze.yml:6-21` (`workflow_dispatch`, `permissions: contents: read`); no `contents: write`/`packages: write`/`id-token: write`; tests `test_is_manual_and_has_no_push_or_tag_trigger`, `test_permissions_are_read_only`, `test_does_not_reference_secrets_or_tokens` pass. | verified | — |
| C09 | Optional `commit` input freezes a specific full or short SHA; omit it to freeze the dispatched ref; every job checks out that same commit; the final collect job rejects a checkout that does not match the requested commit. (L75-77) | behavior | current | Workflow all checkouts use `ref: ${{ inputs.commit || github.sha }}` (`:32-35,55-58,88-91,140-143,178-181,224-227`); preflight asserts `git rev-parse HEAD` (`:37-41`); `artifact_freeze.py:142-144` rejects a requested/checkout mismatch; collect passes `--commit` (`workflow:262-270`). | verified | The explicit assert is in preflight; the final job relies on the tool's `--commit` check. |
| C10 | "The workflow has five bounded jobs: `python-dist`, `native-linux`, `native-windows`, `container-helm`, `freeze`." (L79-87) | count | current | The workflow has six jobs: `preflight` (`:28-48`) plus the five listed. The test only asserts at least six `timeout-minutes` entries (`tests/workflows/test_artifact_freeze_workflow.py:91-96`). | contradicted | Minor count drift; the five listed are the build/collect jobs, but `preflight` is also a bounded job. |
| C11 | If Docker, Helm, or syft is absent, the corresponding manifest entry is `blocked` with the reason; if a native runner fails, that artifact is `missing` from the collected bundle instead of being invented. (L89-91) | behavior | current | `artifact_freeze.py:417,440-459,529-548,624-690` (blocked/skip/missing paths); native collection `:723-765`. | verified | — |
| C12 | Local commands: `build`, `collect --fail-on-incomplete`, `verify --require-complete`; `make artifact-freeze` is the same local build; options `--skip-*`, `--commit`, `--allow-dirty`, `--force`, `--timeout`, `--syft`. (L93-119) | command | current | Parser options `tools/artifact_freeze.py:1042-1049,1161-1191`; `Makefile:65-66`; all named commands/flags exist. | verified | — |
| C13 | Non-publishing guarantees: no tag, GitHub Release, PyPI/trusted publishing, registry login/push, Helm push, or image/chart/checksum signing for publication; image is local `docker save`; signing/registry digests remain tag-time steps. (L121-135) | security/absence | current | `artifact_freeze.py:2-16`; workflow tests `test_has_no_publishing_command_or_action` forbids `git tag`, `git push`, `docker push/login`, `helm push`, `twine`, PyPI action, `gh release`, `cosign sign`; workflow has no such steps. | verified | — |
| C14 | Limitations: image tar is not a registry digest; native packages need native runners; syft is inventory not a vulnerability verdict; SBOM content varies by syft version; builds are not bit-for-bit reproducible; macOS is covered elsewhere; **"GitHub keeps the workflow artifact for 14 days"**; a green freeze does not lift the freeze or authorize a tag. (L137-155) | limitation | current | Most limitations are design/behavioral and match the tool/workflow. The retention claim is **contradicted**: live `GET /repos/Agentic-Harness-Stack/change-harness/actions/permissions/artifact-and-log-retention` returns `{"days":90,"maximum_allowed_days":90}` on 2026-12-13. | contradicted | Correct the retention window or make it conditional on repository settings. |
| C15 | A green freeze is a prerequisite for release evidence, not authorization to publish; it does not prove the v0.2 gates or lift the release freeze. (L154-155) | authority | current | `docs/operations/release-channels.md:7-15,53-60`; page L3-6. | verified | — |

## Findings

- `C12`/`C13` are the core verified behavior: the tool and workflow are
  non-publishing, fail closed on incomplete artifacts, and match the page's
  commands/options. The static workflow guards pass.
- `C14` contains the material current-state error: the page says GitHub keeps the
  workflow artifact for 14 days, but the repository's live artifact/log retention
  is 90 days (`days: 90`, `maximum_allowed_days: 90`). Fix the number or phrase
  it as "repository retention setting" so it does not rot.
- `C10` is a minor count drift: there are six bounded jobs (`preflight` plus the
  five listed). The page's five build/collect descriptions are otherwise exact.
- `C09` nuance: the explicit "checkout is the requested commit" assertion is in
  `preflight`; the final `freeze` job relies on the tool's `--commit` check
  during `collect`. The intended guarantee holds.
- No design/implementation conflict was found in the non-publishing contract.
  The page correctly says a green freeze does not lift the release freeze.

## Proposed disposition

- `drift_type`: `sync-drift` for C10 (job count) and C14 (artifact retention);
  `none` for the rest.
- `design_disposition`: `update-doc` — say "six bounded jobs including
  preflight" and replace the fixed 14-day claim with the repository retention
  setting (currently 90 days) or a revalidate-before-reliance note.
- `repair_target`: doc.
- `owner_decision`: no.
- Next action: correct the two statements; keep the non-publishing/fail-closed
  contract unchanged.

## Repair applied 2026-12-13T03:15Z

Doc-only repair applied: C10 now says six bounded jobs including `preflight`, and
C14 reads the repository artifact/log retention setting (currently 90 days)
instead of a fixed 14-day window. No source, design, or ledger change.
