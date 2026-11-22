# Project Status

## Current goal

**G2b: Permit issuance and signing**

Issue a permit from verified evidence, sign it with the evidence signer, and require single-use consumption before any `success`. No required check yet.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier with deep negative tests
- L0: local single-use ledger with atomic publication
- C0: verify report to non-passing check-run mapping
- L1: read-only ledger lookup; `consumed` only when record bindings match
- T0: solo 1-of-1 root key ceremony; public key and gates lock committed
- S0: policy shadow baseline and live open-PR report for both pilot repos
- G0: non-required policy shadow check (`change-harness/shadow`)
- G1: App-owned `change-harness/verdict` policy check
- G2: cosign key-based evidence verification; signed + consumed local success path; tamper/wrong-key rejection

## Next

- G2b: permit issuance and signing
- R0: required check (only after G2b)
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- Production evidence key and root-signed policy are not created yet. Use the disposable test key only for local tests.
- Do not set `change-harness/verdict` required or fake `signatures_verified`.

## Decisions

- L5 all-risk auto-merge in red mode, no blocking launch gate.
- One repository; embedded `root/`; solo 1-of-1 root.
- Repository is private until the M3/M4 baseline is ready.
- A1: cosign key-based evidence signatures; root certifies the evidence public key.
- C0 changes require the root principal; agents never auto-merge gate/policy changes.

## How to update

1. Change `docs/plan.json` for node status/dependencies/evidence.
2. Run `python scripts/check_plan.py`.
3. Update this page when the current goal changes.
4. Every PR states `Plan: <node-id>`.
