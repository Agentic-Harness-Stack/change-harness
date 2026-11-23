# OIDC provenance review (2026-11-23)

## Scope

Independent adversarial review of PRs #84-#88 on `main` at `c12093f`, followed by a fail-closed fix in PR #89 and a live smoke in PR #90.

## Resolved

- **P0 fail-open:** `inspect` used to accept a raw bundle with no token and a self-asserted `ci_oidc.verified` flag. It now requires a token, verifies it with `verify_oidc.mjs`, and replaces the claims with canonical sanitized values. `trusted_evidence.py` requires verified provenance, the PR change id, and a recomputed head tree. `verify.py` no longer accepts unverified OIDC. `merge_pr.mjs` binds the permit change id to the PR.
- **Run binding:** the token must match the triggering `workflow_run.id`, the evidence workflow ref, the repository, `pull_request`, and `refs/pull/<N>/merge`; expired/not-yet-valid tokens are rejected.
- **Live evidence:** PR #90 auto-merged with ledger `CONSUMED`/`MERGED` and a verified OIDC claims set; no token is present in sanitized evidence.

## Open

- **P1 content binding / key isolation:** trusted tests now run in a separate keyless `test` job; `trusted_evidence.py` consumes the resulting JSON and never executes PR head code after keys are materialized. The result is still stdout-count based; JUnit/expected-test IDs/hidden-test oracle remain open.
- **Resolved (P1 same-job token / main binding):** `evidence.yml` has no `id-token` and no PR-code token holder. The main-run `verdict` inspect job mints the OIDC token, injects it into the downloaded raw artifact, and verifies `verdict.yml@refs/heads/main` with the current run id. PR code never runs in the token-bearing job.
- **Resolved (P1 C0 default):** `policies/change-harness.policy.json` now defaults to `C0`; unclassified paths and `Dockerfile` cannot auto-merge. `trusted_evidence.py` rejects every risk class other than `R0`, so R1/R2/R3 require review. Docs/review artifacts remain R0 only where the R0 pattern matches.
- **Resolved (P1 quoted paths):** `ci_evidence.py`, `policy.evaluate_git`, and `verdict.yml` use NUL-delimited `git diff -z --no-renames`; `scripts/diff_paths.py` rejects non-UTF-8 paths. Tests cover non-ASCII/newline paths and invalid bytes.
- **P2:** schema/claims are now mapped but not validated with `jsonschema`; the raw token is still uploaded before inspection; report signing uses the evidence key; gate pins do not cover `inspect_artifact.py`, `verify_oidc.mjs`, `trusted_evidence.py`, or workflows; the ledger remains per-run.

## Evidence

- PR #89: fail-closed fix; C0 bypass; tests 51 passed.
- PR #90: live `pull_request` run; inspect/verify/merge all succeeded; ledger seq 15/16; landed tree `b3110b34cfea4f439befea00824a525d1ca5dff3`; merge commit `474aa229304a75e84e0ce2f117ffee0b425dacf2`
- The previous OIDC ref-only smoke (#87) and docs auto-merge (#88) established that `refs/pull/<N>/merge` works while `sha == head` does not.
- PR #95: trusted verifier reran 56 tests against PR head `src` inside the no-key phase; ledger seq 21/22; landed tree `57858f56899e82fb3204c6d73eab633ca8e0aa61`; merge commit `0f71985894b9bf2098c7d01aec308267d8c94613`.
- PR #98: test job without `id-token`, main-only `attest` job injects token; all jobs succeeded; ledger seq 25/26; landed tree `fb8843138e8732bbe94c0a6c785f494d5c13b3f0`; merge commit `1cbd9c728b8a3f75ad4fd862504d79d9319bd19e`.
