# Project Status

## Current goal

**S0: Shadow on zeren and doc-harness**

Run the verifier and check-run path in observe-only mode against both pilot repositories. No required check, no merge, no auto-merge. Compare decisions and record differences.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier with deep negative tests
- L0: local single-use ledger with atomic publication
- C0: verify report to non-passing check-run mapping
- L1: read-only ledger lookup; `consumed` only when record bindings match
- T0: solo 1-of-1 root key ceremony; public key and gates lock committed
- S0a: policy-only shadow baseline on the last 12 commits of both pilot repos; 2 expected zeren C0 tightenings documented

## Next

- S0: shadow on zeren and doc-harness
- R0: required check (only after shadow)
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- None for shadow setup.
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
