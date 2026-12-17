# Page audit: docs/operations/start/setup.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: current operator/consumer setup page (v0.3 preview)
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/operations/start/setup.md`, `src/change_harness/setup.py`, `src/change_harness/cli/main.py` (setup parser/dispatch), `src/change_harness/review/reviewer_onboarding.py` (`reviewer_setup`), `tests/integration/adoption/test_setup.py`, `docs/releases/v0.3.md`, `README.md`, `docs/design/adoption/adoption-experience.md`, `docs/design/history/setup-experience.md`.
- Commands run (read-only except a temp output directory under `/tmp/kilo`): dry run with the page's example plan; `--write` into `/tmp/kilo/setup-write`; `PYTHONPATH=src python3 -m unittest tests.integration.adoption.test_setup` (8 OK).
- The example plan was accepted; the write run produced exactly the seven listed files and the generated policy overlay shown below.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: candidate generator for R2 consumers (v0.3)." (L3) | status | current | `src/change_harness/setup.py:1-7` describes a secret-free consumer candidate generator; `README.md:20` and `docs/releases/v0.3.md:1-9` describe v0.3.2 as a consumer setup preview. | verified | Status matches the current preview. |
| C02 | "`ch setup` is the single front door for a consumer deployment." (L5) | product/positioning | current | The command exists and is documented, but `docs/design/adoption/adoption-experience.md:75,399-402,469-479` presents `ch onboard` as the state machine/main path, and the CLI still exposes `ch bootstrap`, `ch plan/apply`, and `ch consumer-apply`. `docs/design/history/setup-experience.md:6` says the earlier `ch setup` wizard did not land. No product decision record was found that names `ch setup` the single front door. | not-found | Positioning claim is unreconciled with the adoption docs and other entry points; not a code defect. |
| C03 | "It reads a secret-free plan and writes only **candidate** files; it never creates root or reviewer private keys, installs a GitHub App, signs a registry, or applies a ruleset." (L5-8) | behavior/security | current | `setup.py:3-7,267-337` only validates/writes candidate files; `reviewer_setup` writes `.change-harness/reviewer-plan.json`, not keys (`reviewer_onboarding.py:765-830`); no App/ruleset/signing code is called. | verified | — |
| C04 | Commands: `ch setup --plan setup-plan.json --root /path/to/consumer`; add `--write` to write. (L10-13) | command | current | Parser at `cli/main.py:2623-2641` implements `--plan`, `--root`, `--write`, `--force`, `--json`; dispatch at `:4344-4365`. | verified | — |
| C05 | "The first command is a dry run. `--write` writes (and refuses to overwrite existing files unless `--force` is given)." (L15-16) | behavior | current | `build_setup(..., write=False)` writes nothing; `:301-304` refuses existing targets unless `force`; tests `test_dry_run_writes_nothing`, `test_existing_files_are_not_overwritten_without_force` pass (8 OK). | verified | — |
| C06 | Generated candidate files: `policies/consumer.policy.json`, `profiles/r2.json`, `change-harness.candidate.yaml`, `.change-harness/reviewer-plan.json`, `base-ref-caller.candidate.yml`, `ruleset.candidate.json`, `SETUP.md`. (L18-24) | path | current | `setup.py:292-317` defines exactly these targets; the temp `--write` run produced all seven. | verified | — |
| C07 | "Do not copy a private key, token, password, or App private key into `setup-plan.json`. The command rejects those fields." (L26-27) | security | current | `_check_no_secrets` (`setup.py:26-57`) rejects keys containing private/secret/token/password/credential and values containing `PRIVATE KEY`, `BEGIN `, or `GHP_`; tests `test_secret_and_invalid_sha_are_rejected` pass. | verified | This is a heuristic field/value check, not a general secret scanner; do not rely on it to catch every token shape. |
| C08 | "A complete plan needs the three reviewer seats, a 40-character release commit SHA for the base-ref caller, and the root principal." (L27-29) | schema/behavior | current | `_REQUIRED_PLAN_KEYS` requires schema/repo/root_principal/reviewers/harness_sha; `_reviewer_plan` requires exactly three seats (`setup.py:59-87`); `_caller` requires a 40-char lowercase hex SHA (`:208-222`). | verified | — |
| C09 | Example plan with schema `change-harness/setup-plan/v0.1`, `repo`, `root_principal`, `harness_sha`, `profile`, `base_ref_check`, `required_checks`, `test_command`, and three reviewers. (L31-54) | schema/example | current | The example was accepted by the CLI; dry run returned `ok: true` and the generated reviewer plan. | verified | — |
| C10 | Generated `policies/consumer.policy.json` is R2 with R0/R1 adjustments and C0 workflows/root/policies. (L18) | policy | current | Write run output: `schema` policy-overlay, `extends: universal`, `risk_ceiling: R2`, `default_risk: C0`, `c0: [.github/workflows/**, policies/**, root/**]`, `risk_overrides` README/docs R0, `src/pptforge/**` R2, `tests/**` R1. | verified | The page's "R0/R1 demotions" is a shorthand; the actual `demotions` list is README/docs, while R1 comes from `risk_overrides`. |
| C11 | "`change-harness.candidate.yaml` and `base-ref-caller.candidate.yml` are not live paths; the final names and pins are chosen during the root/App/ruleset handoff." (L56-57) | process | target | The generator writes `.candidate` names only (`setup.py:292-317`); no live wiring is performed. | verified | Correct candidate-only boundary. |
| C12 | "The generated `SETUP.md` lists the five actions that remain human-owned: root key custody, three reviewer public keys, App installation, root signatures, and ruleset application." (L58-60) | behavior | current | `_setup_markdown` writes exactly five "External actions" (`setup.py:224-265`); the write run confirms. | verified | — |
| C13 | `ch setup` never creates reviewer private keys. (L5-8; implied by "candidate files") | behavior/security | current | `reviewer_setup` only persists a secret-free plan and emits handoff commands, including `--generate-key` instructions for the reviewer host (`reviewer_onboarding.py:765-830`). | verified | — |
| C14 | Status v0.3 and generated file set match the current release preview. (L3; implied) | status | current | `README.md:20` calls v0.3.2 a consumer setup preview; `docs/releases/v0.3.md:1-9` lists `ch setup --plan ... --write` candidate generation as the shipped v0.3.2 behavior. | verified | Correctly preview, not a true release. |

## Findings

- `C02` — product-positioning conflict, not a code defect. The page says `ch setup` is "the single front door", while `docs/design/adoption/adoption-experience.md` presents `ch onboard` as the main state machine (`:75,399-402,469-479`) and the CLI exposes `ch bootstrap`, `ch plan/apply`, `ch consumer-apply`, and `ch setup`. `docs/design/history/setup-experience.md:6` explicitly says the earlier full `ch setup` wizard did not land. There is no decision record declaring `ch setup` the single entry point. The product owner should either qualify the sentence ("the candidate-file front door for the setup plan") or update the adoption docs and command routing to match.
- `C07` — the secret check is heuristic. `_SECRET_KEYS` rejects secret-named fields and `_check_no_secrets` catches common PEM/`GHP_` prefixes, but an arbitrary token under an innocuous key may pass. The page says "The command rejects those fields", which is true for the named fields; it should not be read as a complete secret scanner.
- `C10` — wording precision: the page calls the output "R0/R1 demotions"; the generated overlay has `demotions` only for README/docs and puts `tests/**` at R1 through `risk_overrides`. The policy itself is R2/candidate-only as claimed.
- `C03`/`C06`/`C10`/`C12`/`C13` — the core implementation claims are verified: candidate-only writes, exact file list, secret-free plan, three-seat validation, 40-char SHA, and the five human actions. The integration suite (8 tests) passes.
- `C01`/`C14` — v0.3 status is accurate as a preview; the page does not claim a true release.

## Proposed disposition

- `drift_type`: `none` for the implemented generator behavior; `doc-drift`/unreconciled product positioning for `C02`.
- `design_disposition`: `keep-current` for the generator claims; `update-doc` to qualify the "single front door" sentence and to note the secret check is a field/value heuristic.
- `repair_target`: doc (positioning and precision); no implementation change required for the verified behavior.
- `owner_decision`: yes for the product owner: decide whether `ch setup` is the single consumer entry point or one of several (`ch onboard`, `ch bootstrap`, `ch plan/apply`), and reconcile the adoption docs. No owner decision is needed for the candidate-file mechanics.
- Next action: product/doc owner qualifies or reconciles the "single front door" claim and adds a one-line note that secret rejection is heuristic; engineering keeps the current candidate-only implementation and tests. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

Basis: current main `5d98d0fd` in `/tmp/kilo/ch-wave3`; re-read updated
`setup.md`, `setup.py`, `cli/main.py`, `reviewer_onboarding.py`,
`tests/integration/adoption/test_setup.py`, `adoption-experience.md`,
`history/setup-experience.md`, `README.md`, `docs/releases/status.json`; ran
`tests.integration.adoption.test_setup` (15 OK). No source/doc/ledger edits.

### Fixed claims

- New post-audit claims verify: App binding (`setup.md:31-39`,
  `setup.py:20-25,199-230,299-306`; the 15-test suite includes app-id binding,
  warning, and placeholder rejection); `branch` handling in the local
  console/plan (`setup.md:68-76`; `local_ui/api.py:2750-2790,3990-3999`) and
  candidate config/ruleset/caller (`setup.py:247-335`); candidate file list and
  candidate-only behavior remain as base report (7 targets `setup.py:436-443`;
  dry-run/overwrite/secret/40-char tests pass); preview status remains
  (`releases/status.json:3-5`).
- Prior C01/C03-C07/C09-C11/C13-C14 remain verified; C07 heuristic caveat
  remains (field/value check `setup.py:48-78`, not a general scanner).

### Remaining contradictions

- `C02` front-door positioning persists: `setup.md:5` still calls `ch setup`
  "the single front door"; adoption docs/README still present `ch onboard` as
  the state machine/main path (`adoption-experience.md:75-77,401-404,468-481`;
  `README.md:84-85`), the CLI still exposes bootstrap/plan/apply/consumer-apply/
  setup, and `history/setup-experience.md:3-6` says the earlier `ch setup`
  wizard did not land; no product decision record names `ch setup` the single
  front door.
- New dual-seat contradiction: `setup.md:27-29` says a complete plan needs
  "the three reviewer seats" and `:81-82` says `SETUP.md` lists "three reviewer
  public keys", but current code supports `assurance: dual` = 2 seats
  (`reviewer_onboarding.py:39-44,182-214`; `setup.py:81-87`), with
  `DualSeatSetupTests` passing (`test_setup.py:198-240`); the default remains
  triple (3). Also `setup.md:18` "R0/R1 demotions" is still imprecise: the
  generated policy has `demotions` only for README/docs and puts `tests/**` at
  R1 through `risk_overrides` (`setup.py:120-140`).
- `setup.md:68-70` says `branch` defaults to the repo default/detected branch,
  but direct `ch setup` core `_branch` defaults to `main` (`setup.py:167-190`)
  unless the local UI normalizes the plan (`api.py:2750-2790`); qualify CLI vs
  console or make core detect.

### Eligibility and owner decisions

- Move from `blocked-decision` to `design-judged`: **no** — remaining requires
  the product-owner positioning decision (C02) plus doc drift/new dual-seat
  contradiction, not only target/deferred.
- Owner decisions: product owner decides whether `ch setup` is the single
  consumer entry point or one of `ch onboard`/`bootstrap`/`plan/apply` and
  reconciles adoption docs/CLI; doc owner qualifies front-door wording, updates
  the 2-vs-3-seat/assurance and `SETUP.md` action text, notes the secret check
  heuristic and R0/R1 wording, and clarifies the CLI branch default.

### Close verdict

- `blocked-decision` (remains open): product positioning decision plus doc
  drift; not eligible for design-judged close.
