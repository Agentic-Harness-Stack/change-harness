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
