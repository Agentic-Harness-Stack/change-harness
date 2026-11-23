# A1 Evidence Signing

## Decision

Use Sigstore/cosign with a CI evidence key. The root key certifies the evidence public key; the root key does not sign every PR.

## Pinned tool

- cosign `v3.1.4`
- Windows binary checksum: `cbe953787074611f1334cbf37dc1cf953995bb8c45398eb4fc7bb781d29c1f2a`
- The local test binary lives outside the repository.
- CI must install a pinned cosign release and verify its checksum.

## Roles

| Key | Purpose |
|---|---|
| root key | signs trust policy, permits, revocation, C0 approvals |
| evidence key | signs each CI EvidenceBundle |
| GitHub App key | writes check-runs; never signs evidence |

## Evidence signature

The EvidenceBundle JSON is signed as a blob:

```text
cosign sign-blob --key evidence.key --bundle evidence.bundle --signing-config signing-config.json bundle.json
cosign verify-blob --key evidence.pub --bundle evidence.bundle --insecure-ignore-tlog=true bundle.json
```

v0.1 uses a signing config without Fulcio/Rekor and `--insecure-ignore-tlog=true`. This is a key-based signature without transparency-log audit. The limitation is explicit; A2 keyless can be added later.

## OIDC provenance (live)

The evidence workflow requests a GitHub Actions OIDC token with audience `change-harness` and records it in the raw bundle. The unprivileged `inspect` job verifies the token against GitHub's JWKS and replaces the token with the verified claims before verifier keys are materialized.

Checks enforced before sanitized evidence is passed to the trusted verifier:

- RS256 signature and GitHub issuer;
- audience `change-harness`;
- `repository` equals the workflow repository;
- `event_name` is `pull_request` and `ref` equals `refs/pull/<N>/merge`;
- PR head/base still match the trusted `verify` step and `trusted_evidence.py`.

`pull_request` tokens name the PR merge commit in `sha`, not the PR head. Binding on `refs/pull/<N>/merge` is intentional: the head remains bound by the trusted verifier's PR event lookup, while OIDC proves the job ran in that PR workflow. PR #87 auto-merged with ledger seq 11 `CONSUMED` and seq 12 `MERGED`, landed tree `00af2ddedc66717f0b83d5e7f424f1afa11da84f`.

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
