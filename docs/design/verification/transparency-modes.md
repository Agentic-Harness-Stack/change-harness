# Transparency modes

Change Harness has two evidence-trust modes. The mode is a trust statement, not
a cosmetic flag.

## Offline / no-inclusion mode

- Current evidence, permit, and report verification uses cosign with
  `--insecure-ignore-tlog=true`.
- Trust comes from the pinned public key/trust root and the signed payload.
- This is acceptable only when the deployment explicitly accepts an offline
  trust root and records that choice. It does **not** provide a transparency-log
  inclusion proof or a trusted timestamp.
- `scripts/ops/opa_bundle.py` and the existing workflow evidence path use this mode.
- `tools/verify_sigstore_bundle.py --mode offline` makes the choice explicit.

## Online / transparency mode

- A Sigstore bundle carries a Rekor inclusion proof (and, when configured, an
  RFC3161 timestamp).
- Verification must check the inclusion proof against the configured trust root
  and reject a bundle that only has a signature.
- **Target:** the verification result and mode must be recorded in the
  evidence/permit so a replay cannot silently downgrade to offline. Current
  schemas/verifier carry no transparency field, so this is not yet enforced.
- `tools/verify_sigstore_bundle.py --mode online` is a standalone verifier that
  requires the inclusion proof; it is not wired into admission.
- Online mode is not enabled by default; Rekor/timestamp wiring, result
  recording, anti-downgrade enforcement, and long-term trust-root handling
  remain OSS-033.

## Rules

1. Never describe an offline bundle as transparency-backed.
2. Never accept a mode downgrade without an explicit policy decision and a
   recorded reason.
3. Do not add a second crypto verifier; use cosign/Sigstore bundle semantics.
4. Keep the pinned trust root and timestamp material out of agent-writable
   paths; root/operator owns rotation.

## Reviewed target: offline mode is a recorded coverage decision (ADR 0045)

- Offline mode must be recorded in the receipt/coverage, not inferred from a
  missing bundle. The receipt says "transparency: offline, reason, policy
  digest" and is `incomplete` for any claim that requires inclusion.
- Expired or unavailable evidence verifies as `incomplete`, never PASS.
- A mode downgrade requires an explicit policy decision and a recorded reason;
  a silent fallback is a failure.
