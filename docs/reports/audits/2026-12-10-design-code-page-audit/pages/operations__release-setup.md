# Page audit: docs/operations/release-setup.md

Base: `74b3f62`
Lifecycle: current operations (v0.1/Phase B runbook; deferred)
Audit state: code-verified
Doc reader: Kilo (coverage-2)
Code verifier: Kilo (coverage-2)
Evidence: full page read; live GitHub environments/variables/rulesets/release,
PyPI JSON, tags, `pyproject.toml`, and `.github/workflows/release.yml` queried
read-only on 2026-12-13.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | Status: owner-side operational runbook deferred to Phase B; the current release is frozen; the page does not authorize a tag, GitHub Release, or PyPI publish. (L3-5) | governance/status | current | `docs/operations/release-channels.md:8-20` says no new tag/Release/PyPI/production claim until the v0.2 gates pass and calls the release-setup runbook deferred. | verified | Correct deferral/freeze claim. |
| C02 | `v0.1.0.dev0` was published 2026-12-10 as an experimental GitHub artifact preview; PyPI was not published; the tag is immutable and must not be moved/reused. (L7-10) | release/status | current | Live GitHub release `v0.1.0.dev0` is a prerelease published 2026-12-10T10:05:51Z with the expected assets; `https://pypi.org/pypi/change-harness/json` returns 404; the page's incident note and tag history require immutability. | verified | Policy statement: no tag ruleset exists yet (C05), so "must not be moved" is not technically enforced. |
| C03 | "The next PyPI attempt must use a new version, for example `0.1.0.dev1`, and a new tag." (L9-10) | release/version | current | `pyproject.toml:6` is already `0.2.0`; the v0.2 release scope is `docs/releases/v0.2.md`. The runbook's preflight derives the version from `pyproject.toml` and checks tag equality, so it would use `v0.2.0`, not the example. | verified | Stale example only: replace `0.1.0.dev1` with a derived-version note (for example `0.2.0`) on the next edit. Not a blocker. |
| C04 | Target service artifacts are included in `v0.1.0.dev0` as experimental; the runbook does not promote ADR 0041-0044 to live. (L12-15) | release/scope | current | Live release assets include control-plane, signer, publisher and merger wheels, the control-plane Helm chart, image digest, and native packages; `release-channels.md` calls them experimental/target previews. | verified | No production promotion. |
| C05 | Current blockers: no `pypi` environment (only `admission`), no `PYPI_PUBLISH=true` repository variable, no `v*` tag ruleset, and the failed `v0.1.0-preview.6` tag exists on `bf80301`. (L21-27) | live-control | current | `gh api repos/.../environments` returns only `admission`; `actions/variables` is empty; `rulesets` has only branch rulesets (`main protection`, `ledger protection`), no tag ruleset; `git ls-remote` shows `v0.1.0-preview.6` -> `bf80301`; the incident record confirms the failed tag. | verified | All four blockers are live. |
| C06 | The five PyPI names returned 404 on 2026-12-10 and are available: `change-harness`, `change-harness-control-plane`, `change-harness-signer`, `change-harness-publisher`, `change-harness-merger`. (L31-41) | external registry | current | Live `curl` on 2026-12-13 returned HTTP 404 for all five `https://pypi.org/pypi/<name>/json` endpoints. | verified | Still available. |
| C07 | For each name, create a pending trusted publisher with owner `Agentic-Harness-Stack`, repo `change-harness`, workflow `release.yml`, environment `pypi`; enable 2FA; do not create an API token. (L43-47) | process | target | Administrative instruction; no `pypi` environment exists yet. | not-applicable | Target setup step. |
| C08 | Create the `pypi` environment restricted to `v*` with no required reviewers; add `PYPI_PUBLISH=true`; create a tag ruleset for `v*` that blocks updates/deletions, disallows force-push/tag moves, and keeps `v0.1.0-preview.6`/`v0.1.0.dev0` untouched. (L49-63) | process/live-control | target | No `pypi` environment, no variable, and no tag ruleset exist; this is future configuration. | not-found | Correctly target setup; do not describe as current. |
| C09 | Preflight derives version/tag from `pyproject.toml`, checks clean status, calls `tools/live_pins.py --json`, checks tag equality/remote absence, checks the five PyPI names, and runs a manual `release.yml` dry run expected to skip image/native-evidence/publish jobs. (L65-102) | command/process | current | `pyproject.toml:6`; `release.yml` has `build`, `image`, `native-windows`, `native-linux`, `native-evidence`, `publish-release`, `publish-pypi`, `verify-pypi`; the publish jobs are guarded by `github.event_name == 'push'` and the PyPI jobs also by `vars.PYPI_PUBLISH == 'true'` (`release.yml:64-65,418-419,496-497,560-562,586-588`). | verified | Preflight and dry-run behavior match the workflow. |
| C10 | On a tag, expected job order is build/image/native-windows/native-linux, then native-evidence, publish-release, publish-pypi, verify-pypi. (L104-126) | workflow/timing | current | `release.yml` uses `needs` exactly in that order: image needs build; native-evidence needs native-windows/native-linux; publish-release needs build+image+native-evidence; publish-pypi needs publish-release; verify-pypi needs publish-pypi. | verified | Matches the dependency graph. |
| C11 | Failure handling: before any PyPI upload, fix and use a new dev version; partial upload/consumed version: never retag; image/native evidence failure: no GitHub Release or PyPI; gitleaks high/critical: fail closed; tag moved/deleted/force-updated: release incident; preview.6 is not a release and must not be reused. (L128-135) | process | current | Operational policy; the incident record confirms preview.6 produced no release/image/native/PyPI artifact and the workflow fails closed on tag/version mismatch. | verified | Sound and consistent with the workflow. |
| C12 | Post-release evidence minimum: three checksum files, cosign image/native verification, SBOM/OSV/gitleaks reports, PyPI JSON/attestations, all-five-package clean install, `uvx`, image `/healthz`/`/readyz`, Helm render with release values. (L137-144) | evidence/process | current | `release.yml` produces SHA256 sums, image/native SBOM/OSV/gitleaks artifacts, cosign signatures, and a Helm chart/values file; PyPI verification exists but the PyPI jobs are gated. | verified | This is a checklist, not a claim that all steps have passed. |
| C13 | "Last checked 2026-12-10; revalidate before the next release." (L19-20) | status/revalidation | current | Honest timestamp; the live blocker checks above were re-run on 2026-12-13. | verified | Good revalidation discipline. |
| C14 | "No pending PyPI trusted publishers for the five projects." (L24) | external registry | current | The five names are unregistered (404), but the PyPI JSON API does not expose pending trusted publishers; this specific negative cannot be verified with the available API. | not-found | Not contradicted; requires owner/PyPI UI confirmation. |

## Findings

- `C01`-`C06`/`C09`-`C13`: the live-operational claims are verified. The
  release exists as a prerelease, PyPI is unpublished, the tag history is
  accurate, and every described blocker is present live (no `pypi` environment,
  no `PYPI_PUBLISH`, no tag ruleset; only `admission`).
- `C03` carries a stale example (`0.1.0.dev1`), but the page's own preflight
  derives the version from `pyproject.toml` (now `0.2.0`). This is a minor
  refresh, not a false procedure.
- `C07`/`C08` are correctly future setup steps; the page does not claim the
  `pypi` environment or tag ruleset exists.
- `C14` is the only unverifiable statement: the names are 404, but pending
  trusted publishers are not exposed by the PyPI JSON endpoint.
- No contradiction in the current freeze/tag/PyPI claims. No broken links.

## Dependencies

- `release-channels.md`, the preview.6 incident record, `pyproject.toml`,
  `release.yml`, `tools/live_pins.py`, and the five package names are the live
  dependencies; all exist or were queried.
- The runbook remains deferred; using it requires the owner's release decision
  and the v0.2 gates.

## Proposed disposition

- `drift_type`: none
- `design_disposition`: keep-current
- `repair_target`: none
- `owner_decision`: no
- Next action: on the next edit, replace the `0.1.0.dev1` example with the
  derived-version wording (currently `0.2.0`) and add a pointer to the v0.2
  release gates. Do not create a tag or PyPI release from this audit.
