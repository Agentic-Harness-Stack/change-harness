# R0 Verdict Smoke — 2026-11-22 (Historical)

> Historical pre-split smoke. It predates the live ruleset: `change-harness/verdict` is **not** a required check today; see the target-state notes in `docs/design/verification/trusted-verifier.md`.

Manual `workflow_dispatch` runs of `.github/workflows/verdict.yml`. Required check is not enabled.

## Success path

- Run: `45029887158`
- Head: `cab0d284e449e26f5f01b5f73f4806bea1eb574f`
- Empty diff; risk R2
- Evidence → evidence signature → permit → permit signature → ledger consume → verify
- App-owned check: `137230962266`
- Conclusion: `success`
- App: `change-harness-bot` (`app.id=5871655`)
- `authorizes_merge: false`

## C0/failure path

- Run: `45030086709`
- Head: `fc632722cf4fe4e640051a87d0a0846403b57104`
- Diff contains C0 paths; risk C0
- `ch consume` refused: `C0 change requires root approval`
- App-owned check: `137231579417`
- Conclusion: `failure`
- App: `change-harness-bot`

## What this proves

- The App can create and update one verdict check for a head.
- The gate can publish success only after signatures and ledger consumption.
- C0 changes are denied without root approval.
- The check remains non-required; no merge was executed.

## Remaining for R0

- Add `pull_request` trigger and map base/head from the event.
- Decide required-check scope and root bypass/approval behavior.
- Run the same success/failure drill on a pilot repo or a disposable docs PR.
- A failure branch must not leave a stale success check; the App updates the single check.
