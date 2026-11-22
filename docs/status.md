# Project Status

## Current goal

**G2: Evidence and permit success path**

Implement a real success path: signed evidence verification, permit issuance, and `PASS + consumed` as the only route to a `success` conclusion. Until G2 is done, `change-harness/verdict` remains non-required and publishes `action_required`.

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
- G1: App-owned `change-harness/verdict` policy check published by `change-harness-bot`; non-required, `action_required`

## Next

- G2: evidence + permit success path
- R0: required check (only after G2)
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- G2 is blocked on the C0 signature-stack decision. Recommended: Sigstore/cosign with a root-held key, in-toto Statement + DSSE, pinned cosign binary, and a disposable test key. See [signature choice](design/signature-choice.md).
- Do not fake `signatures_verified`; keep `action_required` until the live verifier is wired.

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
