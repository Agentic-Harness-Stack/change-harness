# Review response (2026-11-23)

Reviewed against main `e2e4659` with 153 passing tests. Historical date-stamped reviews remain snapshots; active status is `docs/reviews/README.md`.

## Confirmed still open

- D-01: R3 root vs L5/no-human vs R0-only remains an unresolved product decision.
- D-02: quorum independence is still self-asserted unless a seat registry is supplied; the gate does not require it yet.
- D-03: attestations do not bind policy/evidence/grant; seat uniqueness is not enforced.
- D-04: attestation/quorum, role routing, runtime/profile, and ForgePort are still not wired into the admission gate.
- D-05: runtime env/JUnit handling improved, but process-tree kill and actual HEAD verification remain open.
- D-06: no merge queue/`merge_group`; actual-tree check is post-merge, not pre-merge.
- D-07: permit epoch/revocation/authority/check-run fields and ledger signatures remain placeholders.
- D-08: repo-scoped Actions secrets remain blocking; C0/root/revocation/freeze are incomplete.
- I-01: rename count can still false-reject; no test.
- I-05/I-06: negative tests and full gate-script pinning remain incomplete.

## Addressed in this pass

- I-02: `LocalLedger._existing` now compares permit digest and bindings; modified permit on replay returns `BINDING_MISMATCH`.
- I-03 (partial): runtime env scrub drops `GITHUB_*`, `ACTIONS_*`, `RUNNER_*`, and `CI`; process-tree kill remains open.
- I-04 (partial): JUnit with any skipped tests now fails; actual HEAD verification remains open.
- D-02 (partial): added `SeatRegistry`/`SeatBinding`; `verify_quorum` can require registry bindings for vendor/model/framework/context.

## Not closed by the partial fixes

A partial primitive is not an admission capability. The gate still treats these as future work until they are mandatory, tested on the main-controlled path, and bound into evidence/permit.

## Next order

1. Resolve D-01 in an ADR and align role-contract, c0-standing-grants, README, SECURITY, status.
2. Make the seat registry mandatory in quorum and bind policy/evidence/grant in D-03.
3. Wire verification/quorum into the gate and make the remaining secret boundary P0 a blocker for untrusted collaborators.
