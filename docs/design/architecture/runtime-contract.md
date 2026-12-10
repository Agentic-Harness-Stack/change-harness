# Runtime Contract

## Purpose

A change is not admissible merely because its unit tests pass. Adopters declare a runtime command; the harness executes it in a scrubbed, keyless environment and records structured evidence.

```bash
python -m change_harness.cli runtime \
  --command "docker compose up --wait && curl -fsS localhost:8080/health" \
  --cwd . --timeout 600 --head "$PR_HEAD" \
  --junit reports/junit.xml --out runtime.json
```

`runtime.json` binds `head_sha`, command, exit code, timeout, stdout/stderr digests, optional JUnit counts, and `authorizes_merge: false`. A failed command, timeout, missing JUnit, zero tests, or JUnit failures/errors fail closed.

## Adopter requirements

1. The command must be self-contained and runnable from a clean checkout.
2. The runtime job must be keyless; the runner strips environment names containing key/token/secret/password/credential.
3. The test result must include expected test IDs or JUnit fields; the current collector records digests and counts, not a hidden oracle.
4. The command must not depend on GitHub-specific variables; provider values are passed by the adapter.
5. Evidence must be generated from the PR head tree by a main-controlled runner, never trusted from the PR job.

## Not yet implemented

- YAML contract loading and an `ch init` command (`ch bootstrap` is the current
  consumer scaffold entrypoint; `ch doctor` already exists).
- Container/image digest binding.
- Runtime evidence integration into the signed evidence bundle and permit.
- The GitLab/Gerrit host adapters, `ch doctor`, and hidden-test expected-ID
  checks are implemented; they are not remaining gaps.
