# Project Status

## Current goal

**L1: Ledger-backed verify report**

`ch verify` must read the local ledger in read-only mode and only set `consumed: true` when the permit's record matches repo, head, tree, permit digest, and request id. No merge, no required check.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier with deep negative tests
- L0: local single-use ledger with atomic publication
- C0: verify report to non-passing check-run mapping

## Next

- L1: read-only ledger lookup and verify report integration
- T0: root key/trustee ceremony (requires owner)
- S0: shadow on zeren and doc-harness
- R0: required check (only after shadow)
- M0: separate merger identity

## Blockers

- T0 requires the owner's offline key ceremony.
- Live check-run smoke should happen in a disposable test repo/head, not on a product PR.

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
