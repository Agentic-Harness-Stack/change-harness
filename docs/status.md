# Project Status

## Current goal

**G1: App-owned verdict gate**

Make `change-harness-bot` publish the non-required `change-harness/verdict` check from a verify report and the policy decision. No merge, no required check, no auto-merge.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier with deep negative tests
- L0: local single-use ledger with atomic publication
- C0: verify report to non-passing check-run mapping
- L1: read-only ledger lookup; `consumed` only when record bindings match
- T0: solo 1-of-1 root key ceremony; public key and gates lock committed
- S0: policy shadow baseline and live open-PR report for both pilot repos
- G0: non-required policy shadow check (`change-harness/shadow`) runs on PRs and publishes `action_required`

## Next

- G1: App-owned verdict gate
- R0: required check (only after G1)
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- G1 needs the adjudicator App private key available to the gate runtime. It must not enter agent context or the repository.

## Decisions

- L5 all-risk auto-merge in red mode, no blocking launch gate.
- One repository; embedded `root/`; solo 1-of-1 root.
- Repository is private until the M3/M4 baseline is ready.
- C0 changes require the root principal; agents never auto-merge gate/policy changes.

## How to update

1. Change `docs/plan.json` for node status/dependencies/evidence.
2. Run `python scripts/check_plan.py`.
3. Update this page when the current goal changes.
4. Every PR states `Plan: <node-id>`.
