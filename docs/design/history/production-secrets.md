# Production Secrets for R0 (Historical)

> Historical pre-R0 checklist. R0 is **not** a live required check today; the live ruleset requires only `test`, `test-311`, and `ledger-integrity`. This page records the pre-R0 credential checklist, not current enforcement.

R0 was planned as the first required check. It must not be enabled until the gate can use production credentials without exposing them to agents.

## Required repository secrets

For `change-harness-bot`:

- `CHANGE_HARNESS_APP_ID` — `5871655`
- `CHANGE_HARNESS_INSTALLATION_ID` — `184585264`
- `CHANGE_HARNESS_APP_PRIVATE_KEY` — the App PEM
- `CHANGE_HARNESS_EVIDENCE_KEY` — the CI evidence private key
- `CHANGE_HARNESS_EVIDENCE_PASSWORD` — the evidence key passphrase
- `CHANGE_HARNESS_PERMIT_KEY` — the permit signing private key
- `CHANGE_HARNESS_PERMIT_PASSWORD` — the permit key passphrase

The private keys and passphrases must never be printed, committed, or passed to an agent seat.

## Required public artifacts

- `root/trusted-evidence.pub` and its digest
- `root/trusted-permit.pub` and its digest
- root-signed policy that certifies both keys and their validity window
- `root/gates.lock` updated with both public-key digests

## Required workflow

- `pull_request` (merge_group is post-v0.1)
- `permissions: contents: read`, `pull-requests: read`, `checks: write`
- cosign installed at a pinned version, checksum verified
- one App-owned `change-harness/verdict` check
- signed report verification before merge; no ruleset mutation
- dry-run/observe mode first

## Original blocker (resolved)

R0 changes the merge gate. Enabling it without production key custody and App secret provisioning would either keep publishing `action_required` and block every PR, or tempt a fake `success` path. Neither is acceptable.
