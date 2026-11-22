# Project Status

## Current goal

**R0: Required verdict check (blocked on production secrets)**

The evidence/permit keys and App secret are provisioned in Actions. R0 still needs the root-signed trust policy; the root private key passphrase is owner-only.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier
- L0: local single-use ledger
- C0: verify report to check-run mapping
- L1: read-only ledger lookup
- T0: solo 1-of-1 root key ceremony
- S0: policy shadow baseline and live report
- G0: non-required policy shadow check
- G1: App-owned policy verdict check
- G2: cosign evidence verification; signed + consumed success path
- G2b: separate evidence/permit keys; permit issue/sign/verify; trusted key digests; consume verifies before ledger; forged permit refused

## Next

- R0: provision production secrets, then required check
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- R0 requires the root-signed trust policy (`root/trust-policy.bundle`). See [production secrets](design/production-secrets.md) and run `scripts/root_sign_policy.ps1` once with the root passphrase.
- Do not set `change-harness/verdict` required or fake `signatures_verified`.

## Decisions

- L5 all-risk auto-merge in red mode, no blocking launch gate.
- One repository; embedded `root/`; solo 1-of-1 root.
- Repository is private until the M3/M4 baseline is ready.
- A1: cosign key-based evidence signatures; root certifies evidence/permit public keys.
- C0 changes require the root principal; agents never auto-merge gate/policy changes.

## How to update

1. Change `docs/plan.json` for node status/dependencies/evidence.
2. Run `python scripts/check_plan.py`.
3. Update this page when the current goal changes.
4. Every PR states `Plan: <node-id>`.
