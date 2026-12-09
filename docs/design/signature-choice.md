# Signature Stack Decision (G2)

> Historical design decision. The required-verdict claim below is target, not live; see the caveat in the body and ADR 0040.


G2 cannot produce a truthful `success` conclusion until evidence signatures are verified. The current environment has no `cosign`, `openssl`, or Python `cryptography` available, and the signature stack changes the root/gate trust model.

## Options

### A. Sigstore/cosign with a root-held key (recommended)

- Evidence and permits are DSSE/in-toto bundles signed with cosign.
- Verification uses `cosign verify-blob` / bundle verification with a pinned public key.
- No keyless OIDC dependency; works offline once cosign and the public key are present.
- Requires installing cosign (pinned) and defining the signed predicate.

### B. Sigstore keyless

- Uses OIDC identity and Rekor transparency.
- Strong provenance, but requires network/OIDC and more moving parts.
- Not ideal for the first offline-friendly v0.1 path.

### C. Local RSA/Ed25519 verifier

- Uses Python `cryptography` or Node crypto.
- No external tool, but invents a new evidence envelope and key-custody path.
- Not recommended: duplicates signing/verification instead of standing on Sigstore/in-toto.

## Recommendation

Adopt **A**: Sigstore/cosign with the root public key, in-toto Statement + DSSE envelope, and a pinned cosign version. Keep the predicate `https://changeharness.dev/attestation/evidence/v1` and a separate permit predicate.

## What is needed to unblock G2

1. Approve A as the v0.1 signature stack (C0 decision).
2. Install/provide a pinned cosign binary in the gate environment.
3. Define the evidence/permit predicate and signature input bytes.
4. Add a test fixture signed with a disposable key; verify negative cases (tampered digest, wrong key, expired certificate).
5. Keep `signatures_verified: false` and `action_required` until the live verifier is wired.

## What must not be done

- Do not set `signatures_verified: true` without cryptographic verification.
- Do not map policy-only or structural-only reports to `success`.
- G2 is implemented; required verdict is **target**. The live ruleset does not require `change-harness/verdict`/root approval; #672 was closed without applying the control.
