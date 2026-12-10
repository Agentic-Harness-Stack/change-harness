# A1 Evidence Signing

> Historical evidence-model snapshot. Current v0.1 authority is ADR 0040; ADR 0042/0044 are the final-state target.


## Decision

Use Sigstore/cosign with a CI evidence key. The root key certifies the evidence public key; the root key does not sign every PR.

## Pinned tool

- cosign `v3.1.6`
- Windows binary checksum: `0a5abb35f16b18266d6f3991cb69f8933c4449c1eafb475ae57bde554b273ddf`
- The local test binary lives outside the repository.
- CI must install a pinned cosign release and verify its checksum.

## Roles

| Key | Purpose |
|---|---|
| root key | signs trust policy, revocation, C0 approvals; permits use the permit key |
| evidence key | signs each CI EvidenceBundle |
| permit key | signs permit records; never replaces root approval |
| GitHub App key | writes check-runs; never signs evidence |

## Evidence signature

The EvidenceBundle JSON is signed as a blob:

```text
cosign sign-blob --key evidence.key --bundle evidence.bundle --signing-config signing-config.json bundle.json
cosign verify-blob --key evidence.pub --bundle evidence.bundle --insecure-ignore-tlog=true bundle.json
```

v0.1 uses a signing config without Fulcio/Rekor and `--insecure-ignore-tlog=true`. This is a key-based signature without transparency-log audit. The limitation is explicit; A2 keyless can be added later.

## OIDC provenance (live)

The evidence workflow is tokenless. The main-run `verdict` inspect job requests a GitHub Actions OIDC token with audience `change-harness`, injects it into the downloaded raw artifact, verifies it against GitHub's JWKS, and replaces it with verified claims before verifier keys are materialized.

Checks enforced before sanitized evidence is passed to the trusted verifier:

- RS256 signature and GitHub issuer;
- audience `change-harness`;
- `repository` equals the workflow repository;
- `event_name` is `workflow_run`, `ref` is `refs/heads/main`, and `workflow_ref` is `verdict.yml@refs/heads/main`;
- the token `run_id` equals the current verdict run; PR head/base still match the trusted verify step and `trusted_evidence.py`.

OIDC now proves the gate ran from the protected main workflow, not from PR-controlled workflow code. The PR head/base remain bound by the trusted verifier's API lookup and tree recomputation. PR #109 auto-merged with ledger seq 31/32 after the main-run binding.

## Local end-to-end evidence

A disposable key was generated outside the repository.

Success path:

```text
permit consumed in LocalLedger
+ cosign signature verified
+ structural evidence checks
= verdict PASS / conclusion success / exit 0
```

Negative paths:

- tampered bundle -> cosign invalid signature, exit 1;
- wrong public key -> cosign invalid signature, exit 1;
- expired permit -> failure;
- replay/different request id -> replay rejection.

The disposable test key is not committed. Production evidence/permit keys were generated, rotated, and stored in Actions secrets.

## Gate integration

`ch verify` accepts:

```text
--signature-bundle PATH
--public-key PATH
--cosign PATH
--ledger-dir DIR
--request-id ID
```

Only when all structural checks pass, the signature verifies, and the ledger lookup returns `CONSUMED` does the report map to `success`.

## Status

Production evidence/permit keys are generated, rotated, and stored in Actions secrets; the evidence public key is certified by the root-signed trust policy; signed permit issuance and pinned cosign are live in the `verify`/`merge` jobs. OIDC provenance is live as of PR #87.

## Remaining

- Independent signature over the verify report (currently the report is signed by the same evidence key that signs the bundle).
- JUnit/log digests and hidden-test oracle.
- Candidate-tree revalidation in a merge queue.
