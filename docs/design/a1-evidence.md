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

## Remaining

- Generate the production evidence key and store it in a CI secret/HSM.
- Certify the evidence public key with a root-signed policy.
- Implement signed permit issuance.
- Add cosign to CI with a pinned installer.
