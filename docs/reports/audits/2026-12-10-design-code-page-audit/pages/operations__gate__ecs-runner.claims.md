# Page audit: docs/operations/gate/ecs-runner.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (operational runbook with explicit non-claims and live host settings)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- The page states the installer is operational and lists what the repository still does not provide (no ECS controller, task definition, runner image, autoscaling policy, or scheduled heavy workflow).
- The trust-boundary and never-run lists are current operational requirements, not target design.
- Claim IDs are page-local (`E` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| E1 | "Status: operational. `scripts/install_ecs_runner.py` installs a keyless, non-root, ephemeral GitHub Actions runner on a systemd host" (L3-5) "There is still no ECS controller, task definition, runner image, autoscaling policy, or scheduled heavy workflow in this repository." (L6-7) | status/path | current | candidate: `scripts/install_ecs_runner.py`; `deploy/systemd/github-actions-runner.service`; ECS assets | pending | Verify installer exists and ECS assets remain absent. |
| E2 | "This runbook does not change gate semantics, does not create a second trusted path, and is not required for the `verify` or `merge` cadence." (L9-11) "The runner is untrusted compute for tests, docs, benchmarks, and hidden phases only." (L11) | authority | current | candidate: workflow boundaries; gate path | pending | Verify no ECS job participates in verdict/permit/merge. |
| E3 | "benchmark, soak, load, fuzz, and long-running compatibility checks; `daily` / `weekly` profile phases that are reported but do not gate a merge; unsigned SBOM, license, and coverage generation; docs builds that are too heavy for the normal hosted runner." (L17-20) | behavior/scope | current | candidate: scheduled advisory workflows; heavy tests | pending | Allowed heavy-work list. |
| E4 | "the verdict, permit, or merge jobs (`verdict.yml`, `scripts/permit_issue.py`, `gate/github/merge_pr.mjs`, `scripts/trusted_evidence.py`); anything with `environment: admission` or a `CHANGE_HARNESS_*` secret; root key ceremony, key generation, signing, or secret provisioning (`scripts/bootstrap.py`, `scripts/root_*`); any job that publishes a required check or claims admission authority." (L24-29) | permissions/behavior | current | candidate: named workflows and scripts | pending | Never-run list on this runner. |
| E5 | "`evidence.yml` also runs on this runner, but the script it invokes is `scripts/ci_evidence.py`, which produces **raw measurement only** and needs no secrets." (L31-33) "`scripts/trusted_evidence.py` is the trusted, secret-bearing verifier and never runs on the ECS runner." (L34-35) | behavior/path | current | candidate: `scripts/ci_evidence.py`; `scripts/trusted_evidence.py`; `.github/workflows/evidence.yml` | pending | The two scripts are not interchangeable. |
| E6 | "it refuses labels that imply a privileged role and refuses a `--token-env` name that looks like `CHANGE_HARNESS_*` or other key material. That check is a guardrail, not the security boundary." (L39-40) | behavior/security | current | candidate: `scripts/install_ecs_runner.py` label/token checks | pending | Guardrail only. |
| E7 | "The ECS runner executes pull-request head code, so it is untrusted compute. It produces raw measurement artifacts only. A result from it is not evidence for admission until a main-controlled trusted runner re-verifies the exact head and tree." (L44-48) | authority/behavior | current | candidate: trusted verifier path; evidence re-verification | pending | Raw output must not feed admission directly. |
| E8 | "Only one credential is permitted on this host: a short-lived repository-scoped runner registration token, injected at boot. It is not an admission credential." (L54-57) | permissions | current | candidate: systemd unit environment; installer token handling | pending | No `CHANGE_HARNESS_*`, root, seat, or agent keys on the host. |
| E9 | "`scripts/install_ecs_runner.py`: dependency-free Python 3 installer with `--dry-run`, `--repo`, `--token-env`, `--runner-version`, and `--labels`." (L63-65) | path/flags | current | candidate: `scripts/install_ecs_runner.py` argument parser | pending | Verify named flags. |
| E10 | "The installer is idempotent enough to upgrade in place: it re-registers with `--replace` and rewrites the unit. It never copies keys and never prints the token value." (L69-71) | behavior/security | current | candidate: installer upgrade path; `config.sh --replace` | pending | Idempotent upgrade claim. |
| E11 | "The token is valid for about one hour and is scoped to runner registration for this repository." (L84-86) | timing/permissions | current | candidate: `gh api POST repos/$REPO/actions/runners/registration-token` | pending | Registration token TTL and scope. |
| E12 | "`--dry-run` needs no root, no token, and no network. It prints the resolved configuration, the ordered steps, the rendered systemd unit, and the generated registration script" (L92-94) | command/behavior | current | candidate: `scripts/install_ecs_runner.py --dry-run` | pending | Dry run must make no network calls. |
| E13 | "`--token-env RUNNER_REGISTRATION_TOKEN` ... `--runner-version 2.327.1` ... `--labels self-hosted,linux,x64,doc-harness,heavy` ... `--runner-user gh-runner` ... `--runner-dir /opt/actions-runner` ... `--work-dir /opt/actions-runner/_work` ... `--runner-name doc-harness-ecs-a` ... `--persistent`" (L104-113) | flags | current | candidate: installer argument parser; `--persistent` disables `--ephemeral` | pending | Defaults in this block. |
| E14 | "1. creates the `gh-runner` system user with a `nologin` shell unless it exists; ... 5. runs `config.sh` as `gh-runner` with `--labels self-hosted,linux,x64,doc-harness,heavy --unattended --replace --ephemeral`; 6. renders the unit, runs `systemctl daemon-reload`, and enables and starts `github-actions-runner.service`." (L140-150) | order/paths | current | candidate: installer six-step flow; `github-actions-runner.service` | pending | Verify ordered install steps. |
| E15 | "The systemd unit runs as `gh-runner` with a read-only system, a writable runner directory, `NoNewPrivileges=true`, an empty capability set, and no secret environment file." (L152-154) | config/security | current | candidate: `deploy/systemd/github-actions-runner.service` | pending | Unit hardening claims. |
| E16 | "The runner must show `online`, idle, and exactly the expected labels. It must not show `admission`, `verify`, `merge`, or any key-related label." (L168-169) | verification/permissions | current | candidate: `gh api repos/$REPO/actions/runners`; runner labels | pending | Expected labels are `self-hosted,linux,x64,doc-harness,heavy`. |
| E17 | "Select the runner explicitly and never rely on an implicit match: `runs-on: [self-hosted, linux, x64, doc-harness, heavy]`" (L173-177) | config | current | candidate: workflow `runs-on` | pending | No implicit label matching. |
| E18 | "It has no `environment`, no secrets, no `id-token: write`, and no App key. Do not add it to branch protection as an admission check" (L207-210) | permissions | current | candidate: advisory heavy workflow | pending | Advisory job properties. |
| E19 | "Prefer one ECS task per job on the EC2 launch type, where systemd is available. Bake the installer and the runner archive into the AMI, fetch a fresh registration token at boot, run the installer, execute one job, upload raw artifacts, and terminate the task and instance." (L214-217) "On Fargate there is no systemd... use the rendered `config_script` from `--dry-run` as the container entrypoint with a pre-extracted runner archive instead." (L223-225) | behavior/order | current | candidate: ECS task lifecycle; Fargate entrypoint | pending | Termination is the cleanup boundary; do not reuse instances. |
| E20 | "`git` is configured for the `ghr` user with a longer tolerance... http.retry 3 ... http.lowSpeedTime 300 ... http.lowSpeedLimit 100 ... http.postBuffer 524288000" (L350-358) | config/live | current | candidate: host git config; `ghr` vs `gh-runner` user naming | pending | Note user name `ghr` differs from `gh-runner` used elsewhere; verifier should confirm which account is real. |

## Findings

- E4 and E5 are the core trust-boundary claims; E5 distinguishes `ci_evidence.py` (raw, on ECS) from `trusted_evidence.py` (secret-bearing, never on ECS).
- E20 uses `ghr` while E13-E16 use `gh-runner`; this is an internal naming inconsistency for the verifier to resolve against the actual host/user configuration.
- The page contains explicit non-claims at L306-314 (no ECS capacity provider, task definition, autoscaling, runner image, scheduled heavy workflow, or trusted evidence producer on ECS).
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page is operational with explicit non-claims.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to check `scripts/install_ecs_runner.py`, the systemd unit, runner labels, workflow `runs-on` usage, and host git settings against E1-E20.
