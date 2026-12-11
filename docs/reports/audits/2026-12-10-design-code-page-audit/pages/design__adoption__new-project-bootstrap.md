# Page audit: docs/design/adoption/new-project-bootstrap.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current
Audit state: code-verified
Doc reader: kilo (batch3-doc-3)
Code verifier: batch3-verify-1 (independent Code Verifier)

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "`consumer_init.py` is the default scaffold owner; project-specific code and data stay in the repository." (L4) | path/authority | current | `scripts/consumer_init.py:1-6,2158-2250`; `ch bootstrap` delegates to it at `src/change_harness/cli/main.py:284-285` (`_load_script("consumer_init").main(...)`). | verified | Script is the scaffold owner and is the documented `ch bootstrap` implementation. |
| C2 | "`.github/workflows/change-harness-pr.yml` with a preflight job and a verify job" (L9) | path/schema | current | `scripts/consumer_init.py:77,1404-1453` generates the caller; reusable `.github/workflows/change-harness-pr.yml:82-83` defines `preflight`, and `:1446-1453` calls `change-harness-verify`. | verified | Caller + reusable preflight/verify jobs match. |
| C3 | "`.github/workflows/change-harness-verdict.yml`" (L10) | path | current | `scripts/consumer_init.py:78,1505-1595`; reusable `.github/workflows/change-harness-verdict.yml:1-208`. | verified | Generated and shipped. |
| C4 | "`.github/CODEOWNERS` when absent" (L11) | behavior/path | current | `scripts/consumer_init.py:79,687-690,2221-2222` writes `CODEOWNERS_CANDIDATE` only when detection has no existing CODEOWNERS. | verified | Conditional generation matches. |
| C5 | "`.github/dependabot.yml` when a supported package manager is detected" (L12) | behavior/path | current | `scripts/consumer_init.py:80,1256-1290` supports uv/pip/npm/pnpm/yarn/go and returns `None` when none are detected; wired at `:2223-2226`. | verified | Conditional generation matches. |
| C6 | "`.github/PULL_REQUEST_TEMPLATE.md`" (L13) | path | current | `scripts/consumer_init.py:81,2227` (`contents[PR_TEMPLATE_FILE] = render_pr_template()`). | verified | Generated unconditionally. |
| C7 | "`.github/ISSUE_TEMPLATE/bug.yml`, `feature.yml`, and `config.yml`" (L14) | path/count | current | `scripts/consumer_init.py:82,2228-2234` generates all three (`render_issue_template("Bug","bug")`, `("Feature","enhancement")`, `render_issue_config()`). | verified | Three templates match. |
| C8 | "`change-harness.yaml`" (L15) | path | current | `scripts/consumer_init.py:75,2207`; `render_config` at `:1171-1214` writes schema `change-harness/config/v0.1` via the generated file. | verified | Generated config exists. |
| C9 | "the verification profile" (L16) | path | current | `scripts/consumer_init.py:66` `DEFAULT_PROFILE = "profiles/change-harness.json"`; `:2219-2220`; profile schema `spec/admission/schemas/verification-profile.schema.json`. | verified | Page does not name the file; the implementation uses `profiles/change-harness.json`. |
| C10 | "`change-harness.ownership.yaml`" (L17) | path | current | `scripts/consumer_init.py:76,2212`; `render_ownership` at `:1217-1235` with schema `change-harness/ownership-candidates/v0.1`. | verified | Generated ownership candidates file exists. |
| C11 | "Generated files are skipped when present; `--force` is the explicit overwrite path." (L19) | behavior/timing | current | `scripts/consumer_init.py:1768-1783` `_plan_file`: identical file -> `unchanged`, existing different -> `skip` unless `force` -> `update`; applied at `:2250-2260`. | verified | Skip/force semantics match; unchanged files are not "skipped" but are not overwritten. |
| C12 | "The scaffold never writes reviewer authority, merge logic, root keys, or secrets." (L20) | permissions/authority | current | `scripts/consumer_init.py:1-6` (never copies gate logic; never reads/writes secrets); `:1206-1208` config comments ("no secrets, no GitHub settings, no network"); generated workflows are thin `uses:` callers (`:1404-1453,1505-1595`); no key material is rendered. Reviewer names are recorded as intent, not authority. | verified | Negative boundary holds. |
| C13 | "The reusable verify workflow executes all planned profile phases, including `tests` when a JUnit report is declared" (L24-L25) | behavior | current | `.github/workflows/change-harness-verify.yml:122-143` runs `scripts/run_profile.py`; `scripts/run_profile.py:337-393` plans selected phases, requires a JUnit path for `tests` (`:374-382`), and executes every required phase. | verified | Phase execution and JUnit condition match. |
| C14 | "it uploads `change-harness-verification`" (L25-L26) | schema/path | current | `.github/workflows/change-harness-verify.yml:144-151` uploads artifact `change-harness-verification`, path `change-harness-verification.json`. | verified | Artifact name/path match. |
| C15 | "R0/docs bootstrap is usable." (L26) | status | current | `scripts/consumer_init.py --repo acme/demo --mode shadow --dry-run` on 2026-12-10 exited 0, printed a complete plan, and wrote nothing; `tests/test_consumer_init.py` runs 89 tests (84 passed here; 5 failures are the host's git 2.27 lacking `git init -b` / push upstream, not bootstrap logic). | verified | Usable; local test-suite failures are environment-version artifacts. |
| C16 | "R1 still requires the trusted admission-test path and root artifacts; the generic trusted-test evidence remains unittest-specific." (L26-L28) | status/gap | current | `scripts/trusted_tests.py:118-119` rejects commands that are not unittest; `scripts/admission_test_runner.py:1-30`; `scripts/consumer_init.py:1843-1900` R1 reviewers/config and R1 trusted-test wiring. | verified | R1 remains gated on the unittest-specific trusted-test path and root artifacts. |
| C17 | "Change Harness owns the generic capability mechanics: PR hygiene, schema drift, tests, coverage, build/package smoke, benchmark execution, rule fixtures, ownership, evidence, verdict, permit, merge, and receipt." (L32-L34) | authority/capability | current | Implemented generic surfaces found: tests/build/docs phases (`scripts/consumer_init.py:994-1024`), ownership (`:1217-1235`), evidence/verdict/permit/merge/receipt (`src/change_harness/verification/{receipt,permit}.py`, `cli/`, gate workflows), fixtures under `spec/admission/conformance/fixtures/`. No generic PR-hygiene, schema-drift, coverage, benchmark-execution, or rule-fixture mechanism was found in `src/`, `scripts/`, or `profiles/`. | not-found | Boundary intent is clear, but five named mechanics are not implemented as named generic capabilities; the current bootstrap detects only static/build/tests/docs. |
| C18 | "The adopting repository owns only: profile commands and thresholds; rule/schema/benchmark data; package and CLI semantics; truth-path ownership data; license/private-path exceptions." (L36-L42) | authority | current | Profile commands/timeouts: `profiles/README.md:1-12`, `spec/admission/schemas/verification-profile.schema.json`; rule/policy ownership: `scripts/consumer_init.py:1305-1320`, `policy-profile.schema.json`; truth paths: `change-harness.ownership.yaml` (`:1217-1235`); package/CLI semantics via profile commands. No explicit license/private-path-exception field was found in the consumer config/profile/ownership schemas. | verified | Boundary allocation holds for commands/thresholds/data/ownership; "license/private-path exceptions" has no dedicated schema surface (policy path overrides can approximate it). |
| C19 | "Domain CI is not a reason to keep a repository-authored admission workflow." (L44) | policy/authority | current | Generated workflows are thin callers to reusable workflows (`scripts/consumer_init.py:1404-1453,1505-1595`); generated config/profile carry commands but no gate logic. | not-applicable | Normative design guidance, not a testable code behavior. The thin-caller implementation is consistent with it. |
| C20 | "If a phase needs a project-specific command, it belongs in the profile." (L44-L45) | behavior | current | Profile schema (`spec/admission/schemas/verification-profile.schema.json`) stores phases/commands/timeouts; `scripts/consumer_init.py:978-1024` builds commands into the profile; `scripts/run_profile.py` executes profile commands. | verified | Project-specific commands live in the profile. |

## Findings

- C1-C16 and C20 verified. `ch bootstrap` delegates to `scripts/consumer_init.py`, the generated file set matches, skip/force semantics are explicit, and the reusable verify workflow runs planned phases and uploads `change-harness-verification`.
- C15: the full `tests.test_consumer_init` module is not green on this host (5 of 89 fail) because git 2.27 lacks `git init -b` and the fresh-tree push assumes an upstream. The bootstrap dry run itself succeeded and wrote nothing; this is an environment limitation, not a bootstrap regression.
- C17: the page's capability list is broader than the implementation. Current bootstrap/profile mechanics cover static, build, tests, docs, ownership, evidence, verdict, permit, merge, and receipt, but no generic PR-hygiene, schema-drift, coverage, benchmark-execution, or rule-fixture mechanism was found. Treat those five as target or narrow the sentence.
- C18: no dedicated "license/private-path exceptions" schema field exists. Policy path classification/demotions and profile commands can express exceptions, but the adopting-repo ownership list currently overstates a named contract.
- C19 is a normative principle; the implementation is consistent (thin callers, no repository-authored gate logic) but the sentence is not itself a code claim.
- Design/implementation conflict (if any): C17/C18 wording overstates implemented generic mechanics; no conflict in the generated-file, skip/force, verify-phase, or artifact claims.
- Target claim that is correctly not implemented: none of C1-C20 is a target claim; C16 is an explicit current gap and is accurate.

## Proposed disposition

- `drift_type`: proposed — `sync-drift` (doc overstatement in C17/C18 only); C1-C16 and C20 are current and match.
- `design_disposition`: proposed — keep the bootstrap design and generated-file contract; narrow the capability list to implemented mechanics or mark the five missing mechanics as target; either add explicit license/private-path exception fields or demote that item from the ownership list. Do not change the bootstrap implementation from this page.
- `repair_target`: doc (C17, C18); none for C1-C16, C19, C20.
- `owner_decision`: no.
- Next action: correct the C17/C18 wording; optionally add a schema field or documented policy-path mechanism for private/license exceptions.

## Repair applied 2026-12-10T21:30Z

doc-only repair applied; verifier GO.
