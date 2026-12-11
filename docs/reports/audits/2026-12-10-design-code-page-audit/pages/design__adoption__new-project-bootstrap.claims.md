# Page audit: docs/design/adoption/new-project-bootstrap.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: claims-extracted
Doc reader: kilo (batch3-doc-3)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "`consumer_init.py` is the default scaffold owner; project-specific code and data stay in the repository." L4 | path/authority | current | candidate: `scripts/consumer_init.py` | pending | - |
| C2 | "- `.github/workflows/change-harness-pr.yml` with a preflight job and a verify job" L9 | path/schema | current | candidate: `scripts/consumer_init.py`, workflow templates | pending | - |
| C3 | "- `.github/workflows/change-harness-verdict.yml`" L10 | path | current | candidate: `scripts/consumer_init.py`, workflow templates | pending | - |
| C4 | "- `.github/CODEOWNERS` when absent" L11 | behavior/path | current | candidate: `scripts/consumer_init.py` | pending | - |
| C5 | "- `.github/dependabot.yml` when a supported package manager is detected" L12 | behavior/path | current | candidate: `scripts/consumer_init.py` | pending | - |
| C6 | "- `.github/PULL_REQUEST_TEMPLATE.md`" L13 | path | current | candidate: `scripts/consumer_init.py` | pending | - |
| C7 | "- `.github/ISSUE_TEMPLATE/bug.yml`, `feature.yml`, and `config.yml`" L14 | path/count | current | candidate: `scripts/consumer_init.py` | pending | - |
| C8 | "- `change-harness.yaml`" L15 | path | current | candidate: `scripts/consumer_init.py`, `src/change_harness/consumer_config.py` | pending | - |
| C9 | "- the verification profile" L16 | path | current | candidate: `scripts/consumer_init.py`, `src/change_harness/consumer_config.py` | pending | path not named on the page; default/candidate profile name differs from the copied `profiles/doc-harness.json` flow |
| C10 | "- `change-harness.ownership.yaml`" L17 | path | current | candidate: `scripts/consumer_init.py` | pending | - |
| C11 | "Generated files are skipped when present; `--force` is the explicit overwrite path." L19 | behavior/timing | current | candidate: `scripts/consumer_init.py` | pending | - |
| C12 | "The scaffold never writes reviewer authority, merge logic, root keys, or secrets." L20 | permissions/authority | current | candidate: `scripts/consumer_init.py` | pending | - |
| C13 | "The reusable verify workflow executes all planned profile phases, including `tests` when a JUnit report is declared" L24-25 | behavior | current | candidate: reusable verify workflow, `src/change_harness/verification` | pending | - |
| C14 | "it uploads `change-harness-verification`" L25-26 | schema/path | current | candidate: reusable verify workflow template | pending | artifact name is presented without a path |
| C15 | "R0/docs bootstrap is usable." L26 | status | current | candidate: `scripts/consumer_init.py`, `profiles/` | pending | - |
| C16 | "R1 still requires the trusted admission-test path and root artifacts; the generic trusted-test evidence remains unittest-specific." L26-28 | status/gap | current | candidate: R1 artifacts under `root/`, trusted-test runner, `scripts/admission_test_runner.py` | pending | - |
| C17 | "Change Harness owns the generic capability mechanics: PR hygiene, schema drift, tests, coverage, build/package smoke, benchmark execution, rule fixtures, ownership, evidence, verdict, permit, merge, and receipt." L32-34 | authority/capability | current | candidate: `src/change_harness/`, `gate/` | pending | - |
| C18 | "The adopting repository owns only:" (profile commands and thresholds; rule/schema/benchmark data; package and CLI semantics; truth-path ownership data; license/private-path exceptions) L36-42 | authority | current | candidate: consumer config/profile schemas | pending | - |
| C19 | "Domain CI is not a reason to keep a repository-authored admission workflow." L44 | policy/authority | current | candidate: `docs/design/adoption/` guidance, `scripts/consumer_init.py` | pending | - |
| C20 | "If a phase needs a project-specific command, it belongs in the profile." L44-45 | behavior | current | candidate: `profiles/`, verification profile runner | pending | - |

## Scope notes

- Whole page is current-state adoption design: generated-file set, skip/overwrite semantics, current verify scope, and ownership boundary.
- C16 is a current gap statement (R1 not usable), not a target design.
- C9 does not name a filename; the quickstart copies `profiles/doc-harness.json`, while bootstrap `--profile auto` names `profiles/change-harness.json` elsewhere.
- No code verification performed; evidence column lists candidate surfaces only.
