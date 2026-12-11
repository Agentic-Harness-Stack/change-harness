# Page audit: docs/operations/start/doctor.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (active readiness check)
Audit state: code-verified
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: Kilo (batch3-verify-7, independent)

## Verification basis

- Read: `docs/operations/start/doctor.md`, `pages/operations__start__doctor.claims.md`, `scripts/doctor.py`, `src/change_harness/cli/main.py` (`_run_doctor`), `src/change_harness/cli/onboard.py` (shared `--repo` resolution), `tests/integration/cli/test_doctor.py`, and the profile/ADR references.
- Working tree is at `c632d80` (base plus three commits). `scripts/doctor.py` is unchanged from base `2420fd8a`; the page is unchanged.
- No live GitHub call was made. The remote-layer claims are checked against the transport/check code and its tests, not against the live `admission` environment.
- Read-only probe: loaded `scripts/doctor.py` and called `check_profile('profiles/doc-harness.json')` to confirm the reason format (all declared phases are listed).

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Doctor is a readiness check, not a security boundary. It does not prove the local agent cannot read keys." (L1) | authority/limitation | current | `scripts/doctor.py:1-5` describes a read-only readiness check that never requests secret values; `:191-201` limits the checks to readiness. The page warning matches the code's scope. | verified | Matches. |
| C02 | "Status: active (2026-11-24). Scope: one-command, read-only readiness check for the privileged `admission` environment and the local R1 verification profile." (L5-L6) | status/scope | current | `scripts/doctor.py:1-18` defines the two layers; `:801-829` exposes the one-command CLI; `:532-619`, `:713-748` read environment/secret metadata, and `:231-270` reads the profile. | verified | Scope matches. |
| C03 | "`scripts/doctor.py` reads the GitHub environment/deployment-policy/secret metadata and the verification profile. It issues only HTTP `GET` requests and never writes to the repository, the environment, or any secret store." (L8-L10) | path/behavior | current | `scripts/doctor.py:99-143` is the only transport and always calls `transport("GET", ...)`; `:435-529`, `:532-619`, `:713-748` use `_fetch`; there is no PUT/POST/DELETE call in the module. | verified | GET-only and no-write are exact. |
| C04 | "`local` \| `profile`, `root-instance`, `template-identity`, `live-root-identity`, `repository` \| no" (L20) | count/check-set | current | `scripts/doctor.py:193-204` defines the remote set; `:638-659` adds exactly `profile`, `root-instance`, `template-identity`, `live-root-identity`, and `repository` locally. | verified | Five local checks, no token needed. |
| C05 | "`remote` \| `token`, `remote-unaddressed`, `environment`, `environment-admin-bypass`, `transport`, `branch-policy`, `environment-secrets`, `repository-secrets` \| yes" (L21) | count/check-set | current | `scripts/doctor.py:193-204` is exactly that eight-name set; `:691-751` emits them only when a token is present. | verified | Eight remote checks. |
| C06 | "When the token variable is unset or empty, the remote layer is **not applicable**: it emits no checks at all and its status is `SKIP`... `SKIP` is not `PASS`... it is not `FAIL` either" / "without one it returns before the first request. With a token, it always runs" (L23-L31) | behavior/status | current | `scripts/doctor.py:691-694` returns `finish()` before constructing a transport when `not token`; `:661-689` sets `remote_status = SKIP` for an empty remote layer and `remote_ok = remote_status in {PASS, WARN}`; `:754-773` renders the SKIP note. `:710-751` runs the remote path when a token exists. | verified | Matches. |
| C07 | `python scripts/doctor.py`, `--repo owner/repo`, `--environment admission`, `--profile profiles/change-harness.json`, `--token-env GITHUB_TOKEN`; `--json` variant; defaults at L69-L71 (L38-L54) | command/flags | current | `scripts/doctor.py:801-829` defines `--repo`, `--environment` (default `admission`), `--profile`, `--root-dir`, `--token-env` (default `GITHUB_TOKEN`), and `--json`; `:43-45` defines the default profile path. | verified | Flags and defaults match (the page omits `--root-dir`, an additional flag). |
| C08 | "A directory is that tree and only that tree -- it is never searched upward into an enclosing checkout -- and the repository name is then resolved separately (the tree's `change-harness.yaml`, then its git remotes, then a loud `local/<dirname>` placeholder warning)." (L65-L68) | behavior/path | current | `src/change_harness/cli/main.py:289-380` classifies an explicit directory as the root and never walks up for it; `:1078-1110` uses that shared resolver for `ch doctor`; `:423-455` resolves the repository name from config/git and falls back to `local/<dirname>` with a warning. | verified | Matches. |
| C09 | "The token must be able to read the environment, its deployment branch policies, its secret names, and repository-level Actions secret names. Secret **values** are never requested; the GitHub API returns names and metadata only." (L73-L75) | permission/field | current | `scripts/doctor.py:713-748` GETs the environment, `:435-529` the deployment policies, `:532-574` environment secret names, `:577-619` repository Actions secret names; no secret-value endpoint is used. `:156-183` consumes names only. | verified | Name/metadata-only access is exact. |
| C10 | "Profile loads and defines the `static` and `tests` phases (a `docs` phase is optional and must not be required), the `verify` and `merge` cadences, and `R0`/`R1` risks. `R1` must require `tests`, and no risk class may name a phase that is not declared." (L81) | schema/behavior | current | `scripts/doctor.py:59-66` sets `REQUIRED_PHASES=("static","tests")`, `REQUIRED_CADENCES=("verify","merge")`, `REQUIRED_RISKS=("R0","R1")`; `:244-265` checks the phases/cadences/risks, `R1` contains `tests`, and every referenced phase is declared. | verified | Matches; `docs` is not required. |
| C11 | "Every `root/*.example.*` file is free of factory App ids, trustee ids, and fingerprints." / "A template carries `5871655`, `5875157`, `ralf003`, a `c6:6f:23` fingerprint prefix, or an `Agentic-Harness-Stack` name." (L83) | permission/field/count | current | `scripts/doctor.py:68-69` defines the template glob and exactly those five identity tokens; `:298-322` scans every matching template and returns FAIL for any token. | verified | Token set matches. |
| C12 | "`can_admins_bypass` is `false`." / "Deployment uses a custom policy whose list is exactly one entry: `main` with type `branch`." (L89-L91) | field/permission | current | `scripts/doctor.py:737-743` fails unless `environment_body.get("can_admins_bypass") is False`; `:435-529` requires `custom_branch_policies=True`, rejects `protected_branches`, validates `total_count`, and passes only `len == 1`, name `main`, type `branch`. | verified | Exact. |
| C13 | Doctor does not verify root keys/custody/signatures/gates contents, actual secret values/validity/rotation/key match, privileged-workflow wiring, rulesets/required checks/hidden tests/reports/permits/merge queue (L193-L207) | limitation | current (negative) | `scripts/doctor.py` has no such checks: the local set is `profile`/`root-instance`/`template-identity`/`live-root-identity`/`repository` (`:638-659`), and the remote set is the eight metadata checks (`:193-204`, `:713-751`). The only identity content check is the factory-token scan (`:298-322`), not cryptographic or custody verification. | verified | Negative scope matches. |
| C14 | "All required `CHANGE_HARNESS_*` secret **names** exist in the environment." / "No repository-level secret has a required environment secret name." (L92-L93) | permission/field | current | `scripts/doctor.py:532-574` compares the ten names against environment secret names; `:577-619` compares them against repository-level Actions secret names. | verified | Matches. |
| C15 | Same-name repository copies are a blocking failure; names are compared case-insensitively; "A malformed `secrets` payload or a `total_count` that does not equal the returned list length is a `FAIL`" (L98-L103) | behavior/field | current | `scripts/doctor.py:156-183` lower-cases names, requires `total_count` to be a non-bool integer equal to the list length, and returns a problem for malformed entries; `:593-612` turns any problem or overlap into FAIL. | verified | Exact. |
| C16 | "The three root checks are local and run before any API call, so they work without a token. They enforce ADR 0007" (L107-L111) | order/authority | current | `scripts/doctor.py:638-647` runs `check_profile`, `root-instance`, `template-identity`, `live-root-identity`, and `repository` before the token branch at `:691`; `:273-338` are the root checks. | verified | Order and token-free behavior match. |
| C17 | "`template-identity` warns rather than fails when no `root/*.example.*` templates exist, because a consumer tree legitimately has none. That warning does not fail the run: the layer and exit code stay `0`." (L113-L115) | behavior/exit-code | current | `scripts/doctor.py:298-315`: no templates and no live root files returns PASS; no templates with live root files returns WARN with the documented reason. A WARN does not become a failure (`:661-689`, `:791-798`), so the exit stays 0 unless another check fails. | verified | Wording is imprecise (empty `root/` is PASS, not WARN), but the claim's point -- no failure/exit 0 -- is correct. |
| C18 | Ten required names: `CHANGE_HARNESS_APP_ID` ... `CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY` (L120-L129); doctor compares names only (L134) | count/field | current | `scripts/doctor.py:47-58` is the exact ten-name tuple; `:156-183` reads names only; `:532-619` compares names. | verified | Exact. |
| C19 | "`0`: no `FAIL` check in any layer that ran. A clean local layer with no token exits `0` even though `remote_status` is `SKIP`." / "`1`: at least one `FAIL` check." / "Exit `0` does not mean the remote layer passed." (L140-L146) | exit-code/behavior | current | `scripts/doctor.py:678-689` computes `ok = not failed`; `:791-798` returns 0 when `ok`, 1 otherwise; `:691-694` skips the remote layer without a token. The `ch doctor` wrapper also returns 2 for a path/name resolution error before the checks (`src/change_harness/cli/main.py:1078-1110`), which the page's table covers in the `repository` row. | verified | The 0/1 check semantics are exact; the CLI's pre-check exit 2 is separate and documented in the table. |
| C20 | "`remote_ok`: the remote layer ran and has no `FAIL`. `false` for `SKIP`... `ok`: no check failed. Equal to `local_ok` when the remote layer is skipped." (L183-L185) | schema/field | current | `scripts/doctor.py:672-689`: `remote_ok = remote_status in {PASS, WARN}`, `local_ok = local_status != FAIL`, `ok = not failed`. With no token, no remote checks are added, `remote_status` is `SKIP`, `remote_ok` is false, and `ok == local_ok`. | verified | Exact. |

## Findings

- No contradiction was found in C01-C20. The doctor's local/remote split, check names, GET-only transport, name-only secret checks, template-local checks, rule-set checks, exit semantics, and JSON fields all match the page.
- `C17` has a precision nuance: `template-identity` returns PASS, not WARN, when `root/` contains neither templates nor live root files (`scripts/doctor.py:301-315`). The WARN path applies when live root files exist without templates. In both cases the warning/PASS does not by itself fail the run, so the page's conclusion is correct.
- `C19` omits the CLI's pre-check exit 2 for a non-existent `--repo` path or an unnameable repository (`src/change_harness/cli/main.py:1078-1110`); the page's `repository` table row already documents that exit 2, so this is not an internal contradiction.
- The live `admission` environment and token scopes were not queried; the remote checks are verified at the code/test level, not by a live API run.
- Design/implementation conflict: none.
- Target claim that is correctly not implemented: none; the page is current and explicitly bounds what the doctor does not verify.
- Unverifiable from this tree: live environment existence/configuration, live ruleset required checks, actual secret names, and token permissions. These are exactly the limits the page states.

## Proposed disposition

- `drift_type`: `none` (proposed). The C17 wording nuance is a `doc-precision` candidate, not a behavior drift.
- `design_disposition`: `keep-current` (proposed).
- `repair_target`: none (proposed); optional doc precision for C17 (PASS vs WARN when `root/` is empty).
- `owner_decision`: no (proposed).
- Next action: none; keep the page and `scripts/doctor.py` aligned. If the page is edited, clarify C17's PASS/WARN split and leave the exit-code contract unchanged.

## Current-main revalidation 2026-12-10T15:30Z

Revalidated at `91e32e7` (origin/main). Live `main` is `dd7ea5e`; among the reviewed paths it changes only `root/gates.lock`. `scripts/doctor.py` is unchanged from base. The probe was offline; no live token or GitHub call was used.

### Fixed

- None.

### Remaining

- `C17`: still a wording nuance, not drift. `scripts/doctor.py:301-315` returns PASS when `root/` has neither templates nor live root files and WARN only when live root files exist without templates; the page's "warns" wording is imprecise, and the exit remains 0 either way.
- `C19`: the CLI pre-check exit 2 for an unreadable `--repo` path or unnameable repository is still outside the page's 0/1 table (`src/change_harness/cli/main.py:1078-1110`); the `repository` row already documents it.

### Verified

- Offline probe 2026-12-10T15:30Z: `env -u GITHUB_TOKEN ... scripts/doctor.py --repo example/repo --root-dir . --json` exited 0 with `local_status: PASS`, `remote_status: SKIP`, `remote_ok: false`, `ok: true`; five local checks (`profile`, `root-instance`, `template-identity`, `live-root-identity`, `repository`) and no remote checks without a token. This matches C04-C06 and C20.
- `tests.integration.cli.test_doctor`: 68 tests OK.
- No new drift found in C01-C16, C18-C20. The remaining gap is the live `admission` environment and token scope, which the page already excludes.

Remaining gaps: C17 precision and C19's omitted CLI exit 2; the live remote layer was not queried.

## Repair applied 2026-12-10T18:00Z

doc-only repair applied: template-identity PASS/WARN split and CLI exit 2.
