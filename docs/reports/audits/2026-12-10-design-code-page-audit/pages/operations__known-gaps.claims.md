# Page audit: docs/operations/known-gaps.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (open gaps, dated resolved/partially resolved entries, live measurements)
Audit state: claims-extracted
Doc reader: batch3-doc-1 (Doc Reader)
Code verifier: pending

## Scope notes

- The page says status is open, with resolved entries retained and dated; each gap was observed while reviewing a real pull request.
- Several entries are explicitly resolved (gap 2) or partially resolved (gaps 3 and 4); the published observations are historical, not current-state guarantees.
- Claim IDs are page-local (`K` prefix). No code agreement was assessed.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| K1 | "Status: open, with resolved entries retained and dated. These are gaps between what the design says and what the deployment does." (L3-4) | status/method | current | candidate: this page; deployment config | pending | Page also keeps resolved history for otherwise confusing observations (L209-212). |
| K2 | "All workflows take their runner from one repository variable" (L12) "`CI_RUNNER_LABELS = ["self-hosted","linux","x64","ecs"]`, which resolves to exactly two machines, `ecs-anolis-1` and `ecs-anolis-2`." (L18-19) | config/count | current (at time of writing) | candidate: repository variable `CI_RUNNER_LABELS`; runner inventory | pending | Two-runner capacity. |
| K3 | "`ci.yml` alone defines six jobs, and `evidence.yml` and `policy-shadow.yml` add one each. A single pull request therefore queues eight jobs against two runners." (L21-24) | count | current | candidate: `.github/workflows/ci.yml`, `evidence.yml`, `policy-shadow.yml` | pending | Eight jobs per PR. |
| K4 | "a job that hangs blocks the whole queue, because there is no third machine to fall back to." (L26-27) | behavior | current | candidate: runner capacity; queue behavior | pending | No fallback runner. |
| K5 | "`actions/checkout` on `ecs-anolis-2` stayed `in_progress` for over six minutes on one attempt, and on an earlier attempt failed with an object storage `401 InvalidAuthenticationInfo`." (L29-32) | observation | historical | candidate: workflow run logs; object storage auth | pending | Same job took 22 seconds two minutes earlier (L32). |
| K6 | "`docs/operations/gate/ecs-runner.md` lists what must never run on the ECS runner, and `scripts/trusted_evidence.py` is on that list" (L36-37) "What it actually invokes is `scripts/ci_evidence.py`, not `scripts/trusted_evidence.py`." (L46-47) | path/behavior | historical | candidate: `docs/operations/gate/ecs-runner.md`; `.github/workflows/evidence.yml`; `scripts/ci_evidence.py` | pending | Gap 2 statement; resolved per K7. |
| K7 | "**Resolved (2026-12-03):** `docs/operations/gate/ecs-runner.md` now states the distinction explicitly" (L59-65) | status | resolved (historical) | candidate: `docs/operations/gate/ecs-runner.md`; `evidence.yml` | pending | Note inside `evidence.yml` left open (L63-65). |
| K8 | "`change-harness/verdict` appears as a check-run with `app = change-harness-bot`, a non-zero `external_id`, `started_at == completed_at`, and a `details_url` pointing at the repository home page." (L69-71) | live observation | historical | candidate: check-run metadata; `change-harness-bot` | pending | Observed shape of verdict check-run. |
| K9 | "It is not produced by any workflow in this repository. On the same head, the only runs were `ci`, `evidence`, and `policy-shadow`." (L73-74) | observation | historical (superseded) | candidate: workflow runs; verdict check-run | pending | K12 says this is out of date at HEAD 2026-12-09. |
| K10 | "`verification report signature verification failed: cosign is not available`" (L78-80) | observation | historical | candidate: verdict check output; cosign availability | pending | Exact error text. |
| K11 | "the process that is trusted to publish the verdict does not have the binary its own verification path calls. Where that process runs, how it is deployed, and what it depends on are not documented anywhere in this repository." (L82-84) | status/authority | historical/partial | candidate: verdict publisher deployment; `zeren-adjudicator` | pending | Same shape seen on LegacyPilot consumer (L86-88). |
| K12 | "**Partially resolved at HEAD (2026-12-09):** this repository's `verdict.yml` installs pinned cosign and publishes the check through `gate/github/check_run.mjs`" (L94-96) "What remains open is the external `zeren-adjudicator` deployment named above" (L97-99) | status | current (partial) | candidate: `.github/workflows/verdict.yml`; `gate/github/check_run.mjs`; external LegacyPilot deployment | pending | Repo-local publisher now has cosign; external deployment still undocumented. |
| K13 | "`pyproject.toml` declares `requires-python = ">=3.12"`, which governs installation. It does not govern anything that runs `change_harness` from source with `PYTHONPATH=src`" (L104-106) "`datetime.UTC` is new in 3.11." (L116) and the count `50` (L113) | config/count | current | candidate: `pyproject.toml`; `from datetime import UTC` imports | pending | 50 source imports of `datetime.UTC`. |
| K14 | "Measured on 2026-12-03 at `origin/main` = `34a405d`" (L125) "3.10.22 \| 24 \| **17** \| 41" (L130) "3.12.10 \| 41 \| 0 \| 41" (L131) | counts | historical | candidate: module-import matrix; Python 3.10/3.12 | pending | 17 of 41 modules fail on 3.10; all pass on 3.12. |
| K15 | "admission attestation audit cli grants keyless ledger merge_queue permit policy registry report reviewers root_approval root_approval_upload verification_report verify" (L135-141) | count/list | historical | candidate: module list; import errors | pending | The seventeen modules that fail on 3.10. |
| K16 | "`cli` is on the list, so on 3.10 the `ch` command does not start at all; `admission`, `policy` and `verify` are on it too, so nothing that decides anything runs." (L147-150) | behavior | historical | candidate: `ch` CLI; admission/policy/verify modules | pending | All fail with the same `ImportError`. |
| K17 | "the self-hosted runners ship a `python3` newer than 3.11; `ubuntu-latest` points at 24.04, whose system Python is 3.12." (L154-157) | environment | current | candidate: runner images; `ubuntu-latest` | pending | Why the floor has not failed yet. |
| K18 | "`evidence.yml` and `policy-shadow.yml` had no `setup-python` step at all until #542 added one to each. `ci.yml`'s `ledger-integrity` still has none and relies on whatever the runner provides." (L159-161) | config | historical | candidate: `.github/workflows/evidence.yml`, `policy-shadow.yml`, `ci.yml` | pending | #542 added setup-python to two workflows. |
| K19 | "**Partially resolved (2026-12-08), PR #651:** `ci.yml`'s `ledger-integrity` was the last job running the package from source with no provisioned interpreter. It now gets the hosted-only `setup-python` step its siblings already carry, plus an explicit assertion that the interpreter is 3.11 or newer" (L178-182) "`README.md` says `Requires Python 3.12+`" (L184-185) | status | current (partial) | candidate: `ci.yml`; `README.md`; PR #651 | pending | 3.10 support remains open (the 50 imports), not this page. |
| K20 | "`UV_PYTHON_PREFERENCE=only-managed` matters: a stale registry entry for a removed interpreter makes `uv python find 3.10` fail before it considers downloading one." (L203-205) | behavior/command | current | candidate: `uv python` behavior; reproduction commands (L194-201) | pending | Reproduction note for the 3.10 measurement. |

## Findings

- Gap status is mixed: K7 resolved, K12 and K19 partially resolved, K13-K18 historical measurement/explanation, K2-K4 current capacity gaps.
- K9 and K10 were already superseded at least in part by K12 for this repository; the external `zeren-adjudicator` deployment remains the open item.
- K14's counts are unreproduced historical measurements at `34a405d`; the verifier should re-measure at the audit base if the claim is used.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: none; the page documents gaps rather than target features.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to re-check runner variables/counts, verdict publisher and cosign availability, `pyproject.toml`/`datetime.UTC` imports, and setup-python wiring against K1-K20.
