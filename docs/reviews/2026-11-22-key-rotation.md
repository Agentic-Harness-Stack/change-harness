# Key Rotation — 2026-11-22

One-time incident-driven reset after the final audit found that the old verdict workflow exposed privileged keys to PR-head code.

## Rotated

- `change-harness-bot` App private key
- `change-harness-merger` App private key
- evidence signing key
- permit signing key

New App installation tokens verified:

- adjudicator: `201`, checks write / contents read
- merger: `201`, contents write / pull_requests write / checks read

## New public digests

```text
evidence: sha256:21e348ffb96b2b76611d25e975e49812690cc245a8f1a3a8ff85ca7bd9576583
permit:   sha256:1d690c748027852af9d977d4d258596b1b09ce46a0ed95c4f11690e963d56779
```

## Root policy

`root/trust-policy.json` was updated with the new public-key digests and re-signed with the offline root key. The new `root/trust-policy.bundle` verifies with `root/trustees.public.pem`.

## Old keys

Old App keys were deleted after the new installation tokens were verified. Old evidence/permit keys are no longer used by Actions secrets. Local private-key files were removed.

## Gate state

- required `change-harness/verdict`: active after trusted verifier smoke
- auto-merge: active on successful signed report
- `test`: required
- v0.1: trusted-verifier preview

## Next rotation

- evidence/permit: ~90 days or incident
- App keys: ~180 days or incident
- root key: 12–24 months, trustee change, or incident
