# Project Status

## Current goal

**G0: Minimal non-required PR policy gate**

Publish a non-required `change-harness/verdict` check from the PR diff and the policy classifier. It must be `action_required` for policy-only decisions and must never merge, mutate rulesets, or become required.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier with deep negative tests
- L0: local single-use ledger with atomic publication
- C0: verify report to non-passing check-run mapping
- L1: read-only ledger lookup; `consumed` only when record bindings match
- T0: solo 1-of-1 root key ceremony; public key and gates lock committed
- S0: policy shadow baseline and live open-PR report for both pilot repos

## Next

- G0: non-required PR policy gate
- R0: required check (only after G0)
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- None for G0.
- Live check-run smoke should use a disposable test head, not a product PR.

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
