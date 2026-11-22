# Project Status

## Current goal

**HOLD: final audit failed (trust boundary)**

R0 is complete: the App-owned verdict is required, docs-only success passed, C0 failure was verified, and the root user has break-glass bypass. The final multi-role audit found P0 trust-boundary failures. Auto-merge and the PR-triggered privileged verdict are disabled; required verdict was removed. Production evidence/permit and App keys were rotated and the root trust policy was re-signed. Trusted verifier smoke passed; required verdict is re-enabled; final auto-merge verification is in progress.

Evidence/permit keys and the App secret are provisioned in Actions. The root-signed trust policy is committed and verified. The App-owned verdict workflow and CI evidence generator are implemented. Manual success and C0-failure drills pass; required-check scope/PR trigger remains.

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

- Rebuild the verifier as a trusted base-code job, then re-enable required verdict
- M0: separate merger identity
- REL: v0.1 release

## Blockers

- P0: PR-head code with keys; head policy/trust; unsigned report; temp ledger. See docs/reviews/2026-11-22-final-audit.md.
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
