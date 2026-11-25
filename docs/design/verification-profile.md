# Verification Profiles

A profile is the adopter-owned verification contract. It names phases, cadences, risk requirements, and the autonomy ceiling.

- `verify`: fast PR feedback.
- `merge`: candidate-tree / merge-queue verification.
- `daily`: drift, matrix, and trend checks.
- `weekly`: soak, non-functional, supply-chain, and recovery checks.

`ch profile --file <profile.json> --cadence verify --risk R1` plans the phase set and blocks when a required phase is missing from the cadence. `evaluate()` consumes phase results and reports missing/failed phases; it never authorizes merge itself.

Profiles are JSON in this MVP because the repository is dependency-free. YAML loading and `ch init/ch doctor` are follow-up work. The `profiles/*.example.json` files are starter mappings for zeren and doc-harness; they do not yet run inside those repositories.

## Execution

`python -m change_harness.cli verify-profile --file <profile.json> --cadence verify --risk R1 --workdir . --head <sha> --out verification.json` runs the selected phases, writes per-phase runtime evidence, and emits a unified report with `passed`, `missing`, `failed`, and `authorizes_merge: false`. Artifact digest binding and merge-queue wiring remain follow-up work.

## Artifacts

`verify-profile --artifact <path>` records a deterministic artifact manifest and `artifact_digest` in the verification report. The digest is over name/kind/path/digest/size and head binding; missing or duplicate artifacts fail closed.

## R1 tests-only boundary

For the self-hosted Change Harness profile, `R1` is tests-only: the `tests`
phase is the only merge authority. `evaluate()` fails a report only on the
phases named in `risks.R1`; other phases in the cadence are recorded as
`optional_failed` or `optional_not_run` and never make an R1 report fail.
`R0` keeps its docs phase, while `R2` and `R3` require the stronger
`static`/`docs`/`tests` set and remain ceiling-blocked.

Static analysis and docs are separate CI/R0 checks for an R1 change. They are
intentionally not part of the R1 merge authority, so a missing or advisory
static/docs phase cannot block an otherwise passing tests-only R1 report. A
profile that wants those checks to be binding must list them in the risk it
admits (for example `R2`/`R3`), not rely on the cadence alone.
