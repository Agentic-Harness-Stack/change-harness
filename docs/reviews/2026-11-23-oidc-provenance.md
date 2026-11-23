# OIDC provenance review (2026-11-23)

## Scope

Independent adversarial review of PRs #84-#88 on `main` at `c12093f`, followed by a fail-closed fix in PR #89 and a live smoke in PR #90.

## Resolved

- **P0 fail-open:** `inspect` used to accept a raw bundle with no token and a self-asserted `ci_oidc.verified` flag. It now requires a token, verifies it with `verify_oidc.mjs`, and replaces the claims with canonical sanitized values. `trusted_evidence.py` requires verified provenance, the PR change id, and a recomputed head tree. `verify.py` no longer accepts unverified OIDC. `merge_pr.mjs` binds the permit change id to the PR.
- **Run binding:** the token must match the triggering `workflow_run.id`, the evidence workflow ref, the repository, `pull_request`, and `refs/pull/<N>/merge`; expired/not-yet-valid tokens are rejected.
- **Live evidence:** PR #90 auto-merged with ledger `CONSUMED`/`MERGED` and a verified OIDC claims set; no token is present in sanitized evidence.

## Open

- **P1 content binding:** OIDC proves which run produced the artifact, not that the test counts or verdict came from that run. `trusted_evidence.py` still copies `tests` and `execution` from raw evidence; JUnit/log digests and a hidden-test oracle are required.
- **P1 same-job token:** untrusted PR code runs in the `id-token: write` evidence job and can mint or overwrite tokens. Move token minting to a separate minimal job and unset token-request env for the test subprocess.
- **P1 C0 denylist/default R2:** unclassified paths (`deploy/**`, `Dockerfile`, `package.json`, `tools/**`) can auto-merge. Invert the default for auto-merge or enumerate safe paths.
- **P1 quoted paths:** `git diff --name-only` without `-z` can be evaded with quoted non-ASCII/control paths; use NUL-delimited output in `ci_evidence.py` and `verdict.yml`.
- **P2:** schema/claims are now mapped but not validated with `jsonschema`; the raw token is still uploaded before inspection; report signing uses the evidence key; gate pins do not cover `inspect_artifact.py`, `verify_oidc.mjs`, `trusted_evidence.py`, or workflows; the ledger remains per-run.

## Evidence

- PR #89: fail-closed fix; C0 bypass; tests 51 passed.
- PR #90: live `pull_request` run; inspect/verify/merge all succeeded; ledger seq 15/16; landed tree `b3110b34cfea4f439befea00824a525d1ca5dff3`; merge commit `474aa229304a75e84e0ce2f117ffee0b425dacf2`
- The previous OIDC ref-only smoke (#87) and docs auto-merge (#88) established that `refs/pull/<N>/merge` works while `sha == head` does not.
