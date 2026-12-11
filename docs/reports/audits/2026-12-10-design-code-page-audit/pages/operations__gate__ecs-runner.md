# Page audit: docs/operations/gate/ecs-runner.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (operational runbook with explicit non-claims and live host settings)
Audit state: code-verified
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: independent (batch3-verify-3)

## Verification basis

- Read: `docs/operations/gate/ecs-runner.md`, `scripts/install_ecs_runner.py`, `deploy/systemd/github-actions-runner.service`, `.github/workflows/evidence.yml`, `.github/workflows/ci.yml`, `.github/workflows/verdict.yml`, `.github/workflows/change-harness-enforce.yml`, `scripts/ci_evidence.py`, `scripts/trusted_evidence.py`, `docs/operations/known-gaps.md`, `docs/operations/r1/r1-readiness.md`, `docs/reports/audits/2026-12-08-overnight-readiness.md`.
- Tests run (read-only): `python3 -m unittest tests.test_install_ecs_runner -v` -> 20 tests OK.
- Live controls read on 2026-12-10: repository runners, repository Actions variable `CI_RUNNER_LABELS`, main-protection and ledger-protection rulesets, `admission` environment, and the registration-token endpoint's `expires_at` contract (no token value recorded).
- The page and the cited source/workflow files are unchanged between base `2420fd8a` and working tree `c632d80`; live controls are point-in-time.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| E1 | "Status: operational. `scripts/install_ecs_runner.py` installs a keyless, non-root, ephemeral GitHub Actions runner on a systemd host" (L3-5); "There is still no ECS controller, task definition, runner image, autoscaling policy, or scheduled heavy workflow in this repository." (L6-7) | status/path | current | `scripts/install_ecs_runner.py` exists (600 lines); defaults are keyless/non-root/ephemeral (`:40-45`, `:252`, `:560`); `deploy/systemd/github-actions-runner.service` exists. No ECS controller/task-definition/runner-image/autoscaling artifacts exist (`find`/grep); the only scheduled workflows are `scorecard.yml` and `upstream-watch.yml`, neither heavy. `tests.test_install_ecs_runner` passes. | verified | Installer works; live deployment does not use the runbook's default labels (see E16/E17). |
| E2 | "This runbook does not change gate semantics, does not create a second trusted path, and is not required for the `verify` or `merge` cadence." (L9-11) "The runner is untrusted compute for tests, docs, benchmarks, and hidden phases only." (L11) | authority | current | `verdict.yml` runs all five jobs on `ubuntu-latest` (`:80,134,328,904,1025`) and only the `verify`/`merge` jobs use `environment: admission` (`:329,905`); the merge-group workflow is separate (`change-harness-merge-group.yml:11`). No ECS label appears in verdict/permit/merge jobs. Caveat: the required `test` check can run on the self-hosted ECS labels via `vars.CI_RUNNER_LABELS` (`ci.yml:32`), but it is not the verify/merge job. | verified | Runbook is not used for the trusted path; see finding on the required `test` check and the caller-controlled enforce runner. |
| E3 | "benchmark, soak, load, fuzz, and long-running compatibility checks; `daily` / `weekly` profile phases that are reported but do not gate a merge; unsigned SBOM, license, and coverage generation; docs builds that are too heavy for the normal hosted runner." (L17-20) | behavior/scope | current | Policy allowance, not a claim that these jobs exist. No scheduled heavy workflow exists; no ECS job publishes a verdict/permit/merge check; `docs/design/verification/verification-profile.md` and the workflow set contain no daily/weekly ECS phase. | verified | Scope rule is internally consistent; nothing to implement in this tree. |
| E4 | "the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`, `gate/github/merge_pr.mjs`, `scripts/trusted_evidence.py`); anything with `environment: admission` or a `CHANGE_HARNESS_*` secret; root key ceremony, key generation, signing, or secret provisioning (`scripts/bootstrap.py`, `scripts/root_*`); any job that publishes a required check or claims admission authority." (L24-29) | permissions/behavior | current | All named files exist. `verdict.yml` runs on `ubuntu-latest` and invokes `trusted_evidence.py` (`:742`), `permit_issue.py` (`:836`), `merge_pr.mjs` (`:1013`) only there. `environment: admission` jobs in `verdict.yml` are `ubuntu-latest`; in reusable `change-harness-enforce.yml` they run on caller `inputs.runner` (default `ubuntu-latest`, `change-harness-verdict.yml:34-37`). No workflow with `CHANGE_HARNESS_*` runs on the live ECS labels. | verified | Rule holds for this repository's gate workflows; the reusable enforce workflow's runner is caller-controlled, so this is a contract, not an enforced workflow property. |
| E5 | "`evidence.yml` also runs on this runner, but the script it invokes is `scripts/ci_evidence.py`, which produces **raw measurement only** and needs no secrets." (L31-33) "`scripts/trusted_evidence.py` is the trusted, secret-bearing verifier and never runs on the ECS runner." (L34-35) | behavior/path | current | `evidence.yml:19-26` is pinned to `runs-on: ubuntu-latest`, with an explicit comment that it is "Pinned to a hosted runner on purpose" and does not belong to the two self-hosted ECS machines. It still runs `scripts/ci_evidence.py` (`:142-152`) and no `trusted_evidence.py`. The raw/trusted distinction is correct: `ci_evidence.py` strips credential-like env names before running PR tests (`:183-195`); `trusted_evidence.py` is invoked only on `ubuntu-latest` admission jobs. `docs/operations/known-gaps.md:59` still records the old "resolved" statement that `evidence.yml` runs on this runner. | contradicted | The first clause is stale after the hosted-runner move; keep the raw/trusted distinction, remove the ECS placement claim, and fix the matching note in `known-gaps.md`. |
| E6 | "it refuses labels that imply a privileged role and refuses a `--token-env` name that looks like `CHANGE_HARNESS_*` or other key material. That check is a guardrail, not the security boundary." (L39-40) | behavior/security | current | `scripts/install_ecs_runner.py:54-75` lists forbidden label parts (`admission`, `verify`, `merge`, `permit`, `evidence`, `root`, signing/key terms); `:133-155` rejects them; `:183-197` rejects `CHANGE_HARNESS_*` and key-like token env names. Tests `test_rejects_privileged_labels`, `test_rejects_privileged_token_env_names`. The "guardrail, not boundary" framing matches the code. | verified | None. |
| E7 | "The ECS runner executes pull-request head code, so it is untrusted compute. It produces raw measurement artifacts only. A result from it is not evidence for admission until a main-controlled trusted runner re-verifies the exact head and tree." (L44-48) | authority/behavior | current | `verdict.yml` checks out `main` (`:89,340,913`), fetches PR base/head, runs `trusted_tests.py` (`:249`) and `trusted_evidence.py` (`:742`) with `--base`/`--head`; the raw artifact is inspected with main OIDC before use. `evidence.yml` runs raw `ci_evidence.py` without secrets (`:133-152`). | verified | Trust-boundary principle holds even though raw evidence now runs on a hosted runner. |
| E8 | "Only one credential is permitted on this host: a short-lived repository-scoped runner registration token, injected at boot. It is not an admission credential." (L54-57) | permissions | current | Installer passes only `RUNNER_TOKEN` in a sanitized env (`:351-360`), writes no token into the unit/script (`:459-475`), and the unit has no `EnvironmentFile` (`deploy/systemd/github-actions-runner.service:9-38`). Tests assert the token is absent from the unit/script and the runuser argv (`test_install_writes_unit_and_script_without_token`). Live host credential state cannot be inspected from the repository. | verified | Code-level and workflow-level scope verified; actual host credential inventory is unverifiable. |
| E9 | "`scripts/install_ecs_runner.py`: dependency-free Python 3 installer with `--dry-run`, `--repo`, `--token-env`, `--runner-version`, and `--labels`." (L63-65) | path/flags | current | `scripts/install_ecs_runner.py:500-566` defines all named flags (`--dry-run` `:561-565`, `--repo` `:508`, `--token-env` `:509-513`, `--runner-version` `:514-518`, `--labels` `:524-528`) plus `--runner-sha256`, `--runner-user`, `--runner-dir`, `--work-dir`, `--runner-name`, `--persistent`, `--unit-template`. Imports are stdlib only (`:23-35`). | verified | `--runner-sha256` is required in code (`:226-231`) but the claim's list omits it; the page's own block includes it. |
| E10 | "The installer is idempotent enough to upgrade in place: it re-registers with `--replace` and rewrites the unit. It never copies keys and never prints the token value." (L69-71) | behavior/security | current | `render_config_script` emits `--replace` (`:296`) and `install` rewrites the unit (`:477-483`); `useradd` is skipped when the account exists (`:422-437`). Dry-run JSON never includes the token (`render_plan:318-348`; `main:582-584`). Tests `test_dry_run_never_leaks_token_value`, `test_install_writes_unit_and_script_without_token`. | verified | None. |
| E11 | "The token is valid for about one hour and is scoped to runner registration for this repository." (L84-86) | timing/permissions | current | The page uses `POST repos/$REPO/actions/runners/registration-token` (`:79-81`), which GitHub scopes to runner registration; a live call on 2026-12-10 returned `expires_at` about one hour after issue (token value not recorded). Repo-scoped vs org-scoped is correctly documented at `:86-88`. | verified | External platform contract, not a repository artifact. |
| E12 | "`--dry-run` needs no root, no token, and no network. It prints the resolved configuration, the ordered steps, the rendered systemd unit, and the generated registration script" (L92-94) | command/behavior | current | `main:579-584` builds config, reads the optional token only for `token_present`, prints `render_plan`, and returns before `install`. `render_plan` includes `steps`, `systemd_unit`, `config_script`, and resolved fields (`:318-348`). Test `test_dry_run_prints_plan_without_token_or_network` mocks `subprocess.run` and `urllib.request.urlopen` and asserts neither is called. | verified | None. |
| E13 | "`--token-env RUNNER_REGISTRATION_TOKEN` ... `--runner-version 2.327.1` ... `--labels self-hosted,linux,x64,doc-harness,heavy` ... `--runner-user gh-runner` ... `--runner-dir /opt/actions-runner` ... `--work-dir /opt/actions-runner/_work` ... `--runner-name doc-harness-ecs-a` ... `--persistent`" (L104-113) | flags | current | Defaults: `DEFAULT_LABELS` `:40`, `DEFAULT_RUNNER_VERSION` `:41`, `DEFAULT_RUNNER_USER` `:42`, `DEFAULT_RUNNER_DIR` `:43`, `DEFAULT_TOKEN_ENV` `:44`; `--work-dir`/`--runner-name` at `:539-548`; `--persistent` at `:554-560` sets `ephemeral=False`; `:252` stores `ephemeral`. Test `test_default_config_is_ephemeral_and_hardened`. | verified | Defaults are installer defaults, not the live runner labels (see E16/E17). |
| E14 | "1. creates the `gh-runner` system user with a `nologin` shell unless it exists; ... 5. runs `config.sh` as `gh-runner` with `--labels self-hosted,linux,x64,doc-harness,heavy --unattended --replace --ephemeral`; 6. renders the unit, runs `systemctl daemon-reload`, and enables and starts `github-actions-runner.service`." (L140-150) | order/paths | current | `install:422-483`: id check + `useradd --system --shell /usr/sbin/nologin`; `install -d` for dirs; download+digest verify+extract+chown; script mode `0700`; `runuser` executes it with `RUNNER_TOKEN`; unit write; `systemctl daemon-reload`; `systemctl enable --now`. `render_config_script:278-301` emits `--unattended --replace --ephemeral` (and `--work`/`--name`). Tests `test_rendered_config_script_keeps_token_out_of_file`, `test_install_writes_unit_and_script_without_token`. | verified | Step 3 says digest is "when supplied"; code makes it mandatory (`:226-231`, `:415-416`). The strict form is stronger, not contradictory. |
| E15 | "The systemd unit runs as `gh-runner` with a read-only system, a writable runner directory, `NoNewPrivileges=true`, an empty capability set, and no secret environment file." (L152-154) | config/security | current | `deploy/systemd/github-actions-runner.service`: `User=@RUNNER_USER@` (`:11`), `ProtectSystem=strict` (`:25`), `ReadWritePaths=@RUNNER_DIR@` (`:27`), `NoNewPrivileges=true` (`:22`), empty `CapabilityBoundingSet=`/`AmbientCapabilities=` (`:35-36`), no `EnvironmentFile`. Tests `test_rendered_unit_uses_template_and_hardening`. | verified | None. |
| E16 | "The runner must show `online`, idle, and exactly the expected labels. It must not show `admission`, `verify`, `merge`, or any key-related label." (L168-169) | verification/permissions | current | Live repo runners on 2026-12-10: `ecs-anolis-1` and `ecs-anolis-2`, both `online`, `busy`, labels `self-hosted`, `Linux`, `X64`, `ecs`; no privileged labels. Installer default expected labels are `self-hosted,linux,x64,doc-harness,heavy` (`:40`); the live machines do not carry `doc-harness`/`heavy`. | verified | The procedure is correct for a runner installed with the defaults; the live deployment's `ecs` labels are not documented here. `busy` is transient and not a state contradiction. |
| E17 | "Select the runner explicitly and never rely on an implicit match: `runs-on: [self-hosted, linux, x64, doc-harness, heavy]`" (L173-177) | config | current | No workflow contains that literal label set. `ci.yml:32` selects the runner from `vars.CI_RUNNER_LABELS` with an `ubuntu-latest` fallback; live `CI_RUNNER_LABELS` is `["self-hosted","linux","x64","ecs"]`, matching the two live `ecs` runners. The page's example would select no live runner. | contradicted | The runbook documents the installer default, while live CI selects `ecs`; align the page with `CI_RUNNER_LABELS`/`ecs` (or change the live variable and runner labels). |
| E18 | "It has no `environment`, no secrets, no `id-token: write`, and no App key. Do not add it to branch protection as an admission check" (L207-210) | permissions | current | The advisory example (`:181-210`) has `permissions: contents: read`, no `environment`/`secrets`/`id-token`; the repository has no scheduled heavy workflow to inspect. The live required `test` job on the ECS runner also has no secrets/environment (`ci.yml:24-71`), but it is a different required check, not the advisory heavy job. | verified | Guidance only; no heavy workflow exists. Keep the admission-check prohibition. |
| E19 | "Prefer one ECS task per job on the EC2 launch type, where systemd is available. Bake the installer and the runner archive into the AMI, fetch a fresh registration token at boot, run the installer, execute one job, upload raw artifacts, and terminate the task and instance." (L214-217) "On Fargate there is no systemd... use the rendered `config_script` from `--dry-run` as the container entrypoint with a pre-extracted runner archive instead." (L223-225) | behavior/order | current | No ECS task definition, controller, capacity provider, or runner image exists in the repository, so there is no implementation to compare. The installer does render a `config_script` and supports `--dry-run` (`render_plan:346-347`). | not-applicable | Advisory lifecycle guidance; nothing to verify beyond the non-claims. |
| E20 | "`git` is configured for the `ghr` user with a longer tolerance... http.retry 3 ... http.lowSpeedTime 300 ... http.lowSpeedLimit 100 ... http.postBuffer 524288000" (L350-358) | config/live | current | No `ghr` user, git config, or these settings appear in the repository. The installer and unit use `gh-runner` (`:42`, `:140`, unit `:11`), not `ghr`. This is a live-host setting and cannot be read here. | not-found | Internal naming inconsistency: `ghr` vs `gh-runner`; verify the live account and make the page consistent. |

## Findings

- `E5` is contradicted by current workflow placement. `evidence.yml` is hard-pinned to `ubuntu-latest` and explicitly excludes the two self-hosted ECS machines (`evidence.yml:19-26`). The page still says `evidence.yml` runs on the ECS runner (`ecs-runner.md:31-33`), and `known-gaps.md:59` keeps a stale "resolved" note saying the same. The raw/trusted script distinction itself is correct: `ci_evidence.py` is the no-secret raw producer (`ci_evidence.py:183-195`; `evidence.yml:133-152`), and `trusted_evidence.py` runs only in `verdict.yml` admission jobs on `ubuntu-latest` (`verdict.yml:329,742`).
- `E17`/`E16` expose an operational label drift. The runbook and installer default to `self-hosted,linux,x64,doc-harness,heavy` (`install_ecs_runner.py:40`), but the live repository runners are `ecs-anolis-1/2` with `self-hosted,Linux,X64,ecs`, and `CI_RUNNER_LABELS` is the `ecs` set. The page's "select explicitly" example would not match the current runner, and the page never documents `ecs`. Either the runbook describes a future dedicated heavy runner (then it should be labeled target, not operational) or it is stale against the deployed labels.
- `E2`/`E4` hold for this repository's gate workflows, with one caveat: the live required `test` check runs on the self-hosted `ecs` labels (`ci.yml:32`; live ruleset requires `test`), and the reusable `change-harness-enforce.yml` admission jobs run on caller-supplied `inputs.runner` rather than a fixed hosted runner (`change-harness-enforce.yml:474-475,1367-1368`; default `ubuntu-latest`). Neither is a verdict/permit/merge job in this repository, but the page's "never run there" rule is not enforced by the reusable workflow itself.
- `E20` is an internal doc inconsistency: the installer creates and runs `gh-runner`, while the host-config section names `ghr`. The live git settings cannot be verified from this tree.
- Target claim that is correctly not implemented: none; the page is current/operational. The explicit non-claims (`:306-314`) remain accurate: no ECS controller/task definition/runner image/autoscaling/scheduled heavy workflow, and no trusted evidence producer on ECS.
- Unverifiable from this tree: actual host credential inventory (E8), the `ghr` git configuration (E20), and whether a dedicated `doc-harness`/`heavy` runner exists outside the repository runner list (org runner list is not readable with the current token).

## Proposed disposition

- `drift_type` (proposed): `sync-drift` for E5 (workflow placement) and E17 (live labels/selection), plus a doc-quality inconsistency for E20; `none` for E1-E4, E6-E16, E18-E19. The E5/known-gaps text is doc drift, not a code defect.
- `design_disposition` (proposed): `update-doc` for the ECS runbook—remove the "`evidence.yml` runs here" clause, state that `evidence.yml` is hosted and keyless, document the live `ecs` labels/`CI_RUNNER_LABELS` (or mark the `doc-harness`/`heavy` runner as target), and rename `ghr` to `gh-runner`. Keep the raw/trusted boundary text.
- `repair_target` (proposed): doc (immediate). If the owner intends the `doc-harness`/`heavy` runner to be the deployed heavy runner, `both` (ops labels/variable plus doc).
- `owner_decision`: yes for E17/label alignment (runner registration or CI variable), no for the E5/E20 wording.
- Next action: doc owner updates `ecs-runner.md` and `known-gaps.md`; ops owner confirms whether the live `ecs` runner or a future `doc-harness`/`heavy` runner is the intended target, then aligns `CI_RUNNER_LABELS` and the page.

## Current-main revalidation 2026-12-10T15:10Z

Revalidated at `origin/main` `91e32e7` in clean worktree `/tmp/kilo/ch-audit-current`
(base `2420fd8`, audit working tree `c632d80`). The page and installer are unchanged
since `5cbe4cb` (2026-12-09); `ci.yml` changed only test-module paths in this range.
Live main moved to `dd7ea5e3` during the revalidation (#812), which does not touch
this page, the installer, `ci.yml`, `evidence.yml`, or the runner labels; the page
file is byte-identical at `91e32e7` and `dd7ea5e3`. No source/page edit was made;
only this addendum was appended.

Evidence at `91e32e7`:

- `scripts/install_ecs_runner.py:40` still defaults to
  `self-hosted,linux,x64,doc-harness,heavy`; `tests/integration/adoption/test_install_ecs_runner.py`
  -> 20 tests OK (the old `tests.test_install_ecs_runner` path no longer exists).
- Live repo runners (read 2026-12-10T15:25Z): `ecs-anolis-1` and `ecs-anolis-2`,
  both `online`, labels `self-hosted`, `Linux`, `X64`, `ecs`; both were `busy`
  transiently. Repository variable `CI_RUNNER_LABELS` is
  `["self-hosted","linux","x64","ecs"]`.
- `.github/workflows/ci.yml:32` still selects the required `test` check from
  `vars.CI_RUNNER_LABELS`; `test-311` (`:78`) and `ledger-integrity` (`:260`) are
  pinned to `ubuntu-latest`. The `test` job still depends on hosted
  `service-authority` and fails explicitly if that dependency did not succeed
  (`ci.yml:24-34`).
- `.github/workflows/evidence.yml:20-26` still pins the evidence job to
  `ubuntu-latest` and calls `scripts/ci_evidence.py`, not
  `scripts/trusted_evidence.py`.
- `docs/operations/known-gaps.md:59-64` still keeps the "Resolved (2026-12-03)"
  claim that `evidence.yml` runs on this runner.
- No workflow contains the literal `doc-harness`/`heavy` label set
  (`grep` over `.github/workflows/`).
- `verdict.yml` still runs all five jobs on `ubuntu-latest`
  (`:80,134,328,904,1025`); the reusable `change-harness-enforce.yml` admission
  jobs still run on caller `fromJSON(inputs.runner)` (`:474,1367`).

| ID | Status at 91e32e7 | Evidence | Remaining gap |
|---|---|---|---|
| E5 | contradicted (remaining) | Page L31-33 still says `evidence.yml` runs on this runner; the workflow is `ubuntu-latest` (`evidence.yml:20-26`). The raw/trusted split remains correct (`ci_evidence.py` vs `trusted_evidence.py`). | Remove the ECS placement clause; fix `known-gaps.md:59-64`. |
| E16 | verified procedure; label drift remains | Live runners are `ecs-anolis-1/2` with the `ecs` label; they are `online` (busy is transient). The page's expected labels are still the installer defaults (`install_ecs_runner.py:40`). | Document the live `ecs` labels or mark `doc-harness`/`heavy` as target. |
| E17 | contradicted (remaining) | Page L173-177 still tells the reader to select `[self-hosted, linux, x64, doc-harness, heavy]`; no workflow contains that set, while `ci.yml:32` selects the live `ecs` labels from `CI_RUNNER_LABELS`. | Align the page with `CI_RUNNER_LABELS`/`ecs`, or change the live variable/runner labels. |
| E2/E4 | verified; caveat unchanged | Verdict/permit/merge jobs remain hosted; the reusable enforce workflow runner remains caller-controlled. The required `test` check still uses `CI_RUNNER_LABELS`, so it is not a verdict/permit/merge job. | No new contradiction; the reusable workflow runner contract remains. |

### Fixed

- None. The page and installer defaults did not change, and the live labels are still `ecs`.

### Remaining

- E5 (doc + `known-gaps.md`), E16/E17 (label alignment), E20 (`ghr` vs `gh-runner`;
  live host config still unreadable).
- E1, E3, E6-E15, E18-E19 were spot-checked and remain as reported; installer tests pass.

### New issues

- Minor: `evidence.yml:23-25` says the two ECS machines stay for the required
  checks `test`, `test-311`, `ledger-integrity`, but at `91e32e7` only `test`
  uses `CI_RUNNER_LABELS`; `test-311` (`ci.yml:78`) and `ledger-integrity`
  (`:260`) run on `ubuntu-latest`. The comment overstates ECS coverage; it does
  not change the page's E5 conclusion.
- Evidence-pointer move: `tests/test_install_ecs_runner.py` is now
  `tests/integration/adoption/test_install_ecs_runner.py`; claim unchanged.

## Repair applied 2026-12-10T16:30Z

doc-only repair applied: labels now self-hosted/linux/x64/ecs; evidence.yml is hosted, not ECS.
