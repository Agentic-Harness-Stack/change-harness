# Test Completion Audit — v0.1 Core Implemented Paths

Status: historical evidence; not a current-state claim or release approval.

- Date: 2026-12-11
- Base: `22cf9ef` (main after test changes)
- Release: `v0.1.0.dev0` prerelease (immutable tag)
- Scope: implemented v0.1 core only. Audit target/implementation gaps remain
  not-testable-yet and are recorded in `tests/README.md`.

## Architecture

- flat `tests/test_*.py`: **0**
- tiers: unit, contract, integration, e2e, workflows, package
- service-local tests: `services/control-plane/tests`
- hidden admission oracle: `gate/admission-tests`
- Node gate tests: `gate/github/tests`
- stale workflow/profile test-path guard: active
- property tests: Hypothesis coverage for path normalization, policy
  classification, and workspace entry round-trip

## Verification matrix

| Suite | Result |
|---|---|
| root | **5245 tests OK (skipped=4)** |
| service-local | **373 tests OK (skipped=1)** |
| Node gate | **53/53** |
| hidden admission oracle | **9/9** |

Expected skips:

- root: 3 missing real root/cosign materials; 1 no establishments/;
- service: 1 FastAPI-installed inapplicability.

Coverage ratchet baseline (last measured; subprocess-only paths excluded):
root **80.61%**, service **77.70%**. The ratchet fails on total or per-file
regressions.

## Added confidence

- service/control-plane error paths and rejection behavior;
- local_ui API/server error paths;
- admission fail-closed refusal shapes;
- ledger/root-approval fail-closed and atomicity boundaries;
- selected workspace mutants killed:
  - UTC timestamp mutation;
  - prune-existing-checkout mutation;
  - summary preferences mutation.
  Manual mutant audit is bounded, not a whole-module mutation score.

## Known limits

- mutmut whole-module audit is **not trusted yet**: the workspace run reported
  all-survived despite selected tests, and mutant generation is slow. No
  mutation score is claimed.
- CI/ruleset policy is outside this test audit; live required checks/bypass and
  live root/merge-queue work remain external.
- live GitHub App, root/HSM, HA/managed service, provider-neutral permits, live
  C0 grants, unsigned-ledger replacement and online transparency remain
  audit-target/implementation gaps, not green tests.
- subprocess-only scripts are covered by behavior tests, not by the percentage
  ratchet.

A green matrix here means no known regressions on the tested implemented paths;
it does not mean the system has no defects or that target features are complete.
