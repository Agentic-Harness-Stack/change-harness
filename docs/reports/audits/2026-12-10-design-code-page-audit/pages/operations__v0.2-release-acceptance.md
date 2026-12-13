# Page audit: docs/operations/v0.2-release-acceptance.md

Base: `74b3f6244283726798a613248e4259de9bccce66` (current main)
Lifecycle: current (local preflight; not release authorization)
Audit state: code-verified
Doc reader: page-first audit (this pass)
Code verifier: page-first audit (same pass; tests executed)

Verification basis: read the page, `tools/v02_release_acceptance.py`,
`tests/integration/release/test_v02_release_acceptance.py`,
`tests/run_release_matrix.py`, and `scripts/check_trust_policy.py`. Ran the tool
(`--json` → exit 0; `--require-release-ready` → exit 1 with live blockers) and
the 14-page contract test → 14 tests OK. No network, tag, release, or PyPI
write was performed by the tool.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: local preflight only (2026-12-11). ... It is **not a release authorization**, **not a live canary**, and **not a merge authority**. The v0.2.0 release gate is active; this tool creates no tag, GitHub Release, or PyPI publish." (L3-9) | status/authority | current | Page L3-9; tool docstring `tools/v02_release_acceptance.py:1-32`; report fields `network: false`, `secrets: false`, `live_writes: false`, `private_keys: false` (`:2267-2274`); release channels still frozen (`docs/operations/release-channels.md:7-15`). | verified | — |
| C02 | The tool runs one deterministic, offline matrix and prints JSON; every check has id/status/required/reasons/evidence/digest; missing external material is never a pass; live checks are blocked, optional unavailable local checks are skipped with reason, and a supplied missing/malformed artifact manifest fails. (L11-16) | behavior | current | Tool `_check`/`_blocked`/`_skipped`/`_fail` construction (`tools/v02_release_acceptance.py:219-244`); report shape `:2267-2300`; run output: 5 pass, 2 skipped, 5 blocked, 0 fail; tests `test_missing_supplied_manifest_fails_closed`, `test_malformed_or_empty_manifest_fails_closed`, `test_local_matrix_passes_and_live_gates_are_blocked`. | verified | — |
| C03 | Commands: `python3 tools/v02_release_acceptance.py --json --require-pass`; variants add `--artifact-manifest`, `--skip-upgrade-drill`, `--require-upgrade-drill`. (L18-36) | command | current | Parser defines all four flags and rejects skip/require together (`tools/v02_release_acceptance.py:2338-2400`); default run exits 0. | verified | — |
| C04 | Exit codes: `0` local matrix passed; `1` `--require-pass` with a failed/required-skipped check, and `--require-release-ready` while any live check is blocked; `2` harness could not run. (L38-46) | behavior | current | Tool `main()` return paths (`:2338-2400`); `--require-release-ready` run returned 1 with 5 blocked; test `test_cli_json_require_pass_contract`. | verified | — |
| C05 | Checks table: `policy_overlay_r2`, `reviewer_plan_quorum`, `c0_grant_positive_negative`, `publication_merger_fail_closed`, `upgrade_drill_local`, `docs_pins_trust`, `artifact_manifest`, and five always-blocked live checks. (L48-59) | check catalog | current | Run output contains exactly these 12 ids/statuses; tool builds them at `:2225-2236`; live blocker list `_EXTERNAL_BLOCKERS`; tests `test_local_matrix_passes_and_live_gates_are_blocked`, `test_reviewer_negative_fixtures_are_exercised`, `test_grant_positive_and_negative_cases`, `test_publication_and_merger_fail_closed`. | verified | `upgrade_drill_local` was skipped in this environment; that is the documented optional behavior. |
| C06 | `ok` means every required local check passed and no check failed; it is not release readiness; `release_ready` is false while any live check is blocked. (L64-67) | semantics | current | `ok = not failed and not skipped_required`; `release_blockers = [blocked or skipped]`; `release_ready = ok and not release_blockers` (`tools/v02_release_acceptance.py:2238-2251`); run output `ok: true`, `release_ready: false`. | verified | — |
| C07 | Hosted Remote UI/OAuth is out of v0.2 scope; the control-plane image/Helm is experimental and not represented as a live gate. (L61-62) | scope | current | `docs/releases/v0.2.md:22-23,71-79`; release channels non-claims; the live check list has no hosted Remote UI check. | verified | — |
| C08 | Artifact manifest: optional; when supplied, missing/invalid is a failure, not a skip; accepted JSON object has `artifacts` or `files` list; entries are name strings or objects with `name`/`path` plus optional `sha256`/`digest`; duplicate names fail; the tool records digest/count but does not verify artifact bytes/signatures/SBOM/provenance. (L69-90) | schema/behavior | current | `_artifact_entries` and `_check_artifact_manifest` (`tools/v02_release_acceptance.py:2043-2155`); tests `test_artifact_manifest_is_checks_only_when_supplied`, `test_missing_supplied_manifest_fails_closed`, `test_malformed_or_empty_manifest_fails_closed`. | verified | — |
| C09 | Output shape: `schema`, `provider`, `mode`, `network: false`, `secrets: false`, `live_writes: false`, `private_keys: false`, `inputs`, `checks`, `summary`, `ok`, `release_ready`, `release_blockers`, `result`, `reasons`, `digests`, `note`; each check has id/required/ok/status/reasons/digests/evidence/digest. (L92-110) | schema | current | Actual JSON keys match exactly (`tools/v02_release_acceptance.py:2267-2300`; observed run). | verified | The page omits `note` from the example check object but includes it in the report list; the check object shown matches. |
| C10 | `status` is one of `pass`, `fail`, `skipped`, `blocked`; only `pass` sets `ok: true`, `fail` sets `ok: false`, skipped/blocked set `ok: null` and carry a reason. (L112-115) | behavior | current | `_check` validation (`tools/v02_release_acceptance.py:219-244`); run output matches. | verified | — |
| C11 | The combined result digest is over the report body, so two runs over the same tree and inputs produce byte-identical JSON. (L114-115) | determinism | current | Test `test_report_is_deterministic`; tool digest `_sha256_hex` over checks/report body (`:2291-2305`); local run repeated with same inputs. | verified | The tool's `generated_at`/clock is fixed (`NOW_TEXT`/`NOW` at `:73-74`), supporting determinism. |
| C12 | What this does not prove: no network; not a live GitHub run; not a live root operation; not hosted Remote UI; not a real publisher/merger drill; upgrade drill is reduced no-Docker local mode and a skip is not a pass; artifact manifest is presence/shape only. (L117-135) | limitation | current | Tool code has no network calls; tests `test_in_process_matrix_makes_no_network_calls`, `test_report_has_no_secret_or_absolute_path`; the upgrade drill subprocess is local and optional (`:1760-1810`); publication/merger use fake hosts (`:1340-1630`). | verified | — |
| C13 | Testing command: `PYTHONPATH=src python3 -m unittest tests.integration.release.test_v02_release_acceptance -v`. (L137-141) | command | current | Test module exists; command ran 14 tests OK. | verified | — |
| C14 | The tool lives under `tools/`, is read-only, listed in `GATE_UNPINNED_DEV`, and never edits a policy, pin, workflow, ruleset, ledger, permit, or release artifact. (L143-145) | path/security | current | `scripts/check_trust_policy.py:315-356` includes `tools/v02_release_acceptance.py` at `:355`; tool code only reads and prints, with subprocesses for read-only checks; no write calls to those artifacts. | verified | — |
| C15 | The v0.2.0 release gate is active and the historical `v0.1.0.dev0` exception remains recorded separately; live gates remain in the v0.2 release scope. (L6-9) | status | current | `docs/operations/release-channels.md:7-19`; `docs/releases/v0.2.md:7-15`; no v0.2 tag exists (`git tag`). | verified | — |

## Findings

- The page matches the tool and tests. The tool exists, runs deterministically,
  prints the documented shape, exits 0 for the local matrix and 1 for
  `--require-release-ready` while live gates are blocked, and its 14-test
  contract suite passes.
- The live checks are correctly `blocked`, not passed. The local matrix passed
  5 required local checks; `upgrade_drill_local` and `artifact_manifest` were
  skipped (optional/not supplied); the five live checks were blocked. `ok` is
  true while `release_ready` is false, exactly as the page says.
- The artifact-manifest check is presence/shape only; the page correctly says it
  does not verify bytes, signatures, checksums, SBOMs, or provenance.
- Cross-page inconsistency (not a contradiction in this page):
  `docs/releases/v0.2.md:122` says the `tools/v02_release_acceptance.py`
  reference "is not present at this HEAD"; the tool is present, tracked,
  documented here, and tested. The release-scope page is stale, not this page.
- No design/implementation conflict was found.

## Proposed disposition

- `drift_type`: `none` for this page; the cross-page stale tool reference in
  `docs/releases/v0.2.md` is recorded there.
- `design_disposition`: `keep-current`.
- `repair_target`: none.
- `owner_decision`: no.
- Next action: none for this page; keep the live gates blocked until the
  external evidence exists. Correct the release-scope cross-reference separately.
