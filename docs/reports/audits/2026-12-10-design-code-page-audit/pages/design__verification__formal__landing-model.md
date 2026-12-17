# Page audit: docs/design/verification/formal/landing-model.md

Base: `08a96e850389804d8dd4afb45f1ba06c0f1d1912` (current main)
Audit bundle base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`; this page entered after that base (ledger triage base `3de7b8bb`)
Lifecycle: target/assurance artifact (executable bounded model)
Audit state: code-verified
Doc reader: Kilo (wave2-2)
Code verifier: Kilo (wave2-2, same session; commands re-run read-only)

## Verification basis

- Read: `docs/design/verification/formal/landing-model.md`, `tests/formal/landing_model.py`, `tests/formal/test_landing_model.py`, `docs/design/admission/landing-authority.md`, `docs/design/design-contract.md`, `docs/design/verification/formal/README.md`, `docs/design/inventory.md`.
- Command run (read-only): `PYTHONPATH=src:services/control-plane python3 -m unittest tests.formal.test_landing_model -q` (10 OK).
- Read-only probes against `tests.formal.landing_model` for consume-by-foreign-owner and takeover-after-landing (results below); no source edits.
- The page's command uses `python3.12`; the worktree Python 3.11 run of the same module/tests also passes. This is an environment note, not a claim defect.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: **executable bounded model**, 2026-12-13. This is a design-assurance artifact, not production code, a TLA+ proof, or a conformance certificate." (L3-5) | status | current | `tests/formal/landing_model.py:1-13` says bounded executable model, not production code; `docs/design/verification/formal/README.md:1-3` calls it target/assurance. | verified | Label is accurate. |
| C02 | Purpose is to translate authority/state rules into an executable transition system; the model is deliberately small. (L15-18) | purpose | target | `landing_model.py:1-13` and `explore()` at `:354-430` implement a small state space. | verified | — |
| C03 | Subject is `repo/base/head/candidate/policy`; `object_id` is the digest of only these fields. (L22-23) | schema | current | `landing_model.py:44-59` defines `Subject.object_id()` over exactly those five fields. | verified | — |
| C04 | Envelope fields (root/ledger checkpoint, freeze, proofs, nonce, expiry, attempt/slot) are not part of `object_id`. (L31-33) | schema | current | `Subject.object_id()` excludes all envelope fields (`landing_model.py:44-59`); `Permit` separately carries freeze/expiry/attempt/fence (`:65-80`). | verified | — |
| C05 | Permit state: id, object_id, active/superseded/consumed/invalidated, freeze_seq, expiry, attempt, fence. Lease: object_id, permit_id, owner, attempt, fence, deadline. (L24-26) | schema | current | `landing_model.py:61-80` matches the listed fields and statuses. | verified | — |
| C06 | Actions `issue`, `acquire`, `takeover`, `land`, `consume` with the stated preconditions. (L37-47) | behavior | current | `landing_model.py:100-223` implements issue/acquire/takeover/land/consume; tests exercise them at `test_landing_model.py:20-84`. | verified | Action 5's "new consume on a consumed permit is replay" is contradicted for a foreign owner; see C12/F1. |
| C07 | `freeze()` bumps `freeze_seq`, invalidates older permits, clears leases, and blocks new work; `unfreeze()` bumps `freeze_seq`, not epoch, and old permits stay invalid. (L48-50) | behavior | current | `landing_model.py:225-241`; `test_landing_model.py:53-65` asserts freeze/unfreeze behavior. | verified | — |
| C08 | `reissue()` only for unexpired, unchanged subject, unlanded; old permit SUPERSEDED; new permit id. (L51-52) | behavior | current | `landing_model.py:243-262`; `test_landing_model.py:67-80` asserts unchanged subject, supersession, new id, and PERMIT_EXPIRED. | verified | — |
| C09 | Checkpoint/anchor/rotate actions: checkpoint seq monotonic; rollback refused; anchor at/before ledger checkpoint with matching digest; root rotation bumps epoch, invalidates active permits, clears leases. (L53-58) | behavior | current | `landing_model.py:264-301`; `test_landing_model.py:86-120` covers rollback, anchor mismatch/ahead, truncate-below-anchor, and rotation. | verified | — |
| C10 | Invariants FM1-FM12 map to design-contract/landing-authority sections. (L60-75) | invariant mapping | current | The mapping table matches the implemented checks in `landing_model.py:304-351` and the tests; the design references are plausible. | verified | FM4's "second same-owner consume is idempotent" is narrower than the code's behavior; see F1. |
| C11 | Negative traces: consume before landing, wrong tree, takeover before deadline, freeze, expired reissue, checkpoint rollback, anchor mismatch/ahead, truncate below anchor, root rotation, same-owner/attempt/fence consume idempotent. (L79-90) | behavior | current | Most traces are asserted in `test_landing_model.py:20-120`; the same-owner idempotent case is at `:30`. | verified | The list does not claim foreign-owner consume replay; the action text does. |
| C12 | `consume(permit, owner)` — only after landing; landed tree mismatch is an incident; "second consume is idempotent; new consume on a consumed permit is replay." (L45-47) | behavior | current | `landing_model.py:201-223` returns `IDEMPOTENT` whenever `permit_id in self.consumed`, before checking owner/attempt/fence. A read-only probe with `owner-a` then `owner-b` returned `IDEMPOTENT` for the foreign owner. `landing-authority.md:176-180` says a new landing attempt on an already consumed permit is completed-permit replay. | contradicted | Foreign-owner/second-attempt replay is not modeled; the model treats every repeat consume as idempotent. |
| C13 | Execution command: `PYTHONPATH=src:services/control-plane python3.12 -m unittest tests.formal.test_landing_model -q`. (L94-96) | command | current | File/test exist; the Python 3.11 invocation `PYTHONPATH=src:services/control-plane python3 -m unittest tests.formal.test_landing_model -q` ran 10 tests OK. | verified | Command is correct; `python3.12` is environment-specific. |
| C14 | The test explores reachable states to depth 5 and asserts all invariants; it is bounded, not a full proof. (L98-99) | test | current | `explore(max_depth=5)` is the default (`landing_model.py:354`); `test_landing_model.py:12-17` asserts `invariant_errors() == []` for explored states. | verified | Bounded model, as stated; the `explore` dedup key omits epoch/ledger/anchor, so "reachable" is a bounded approximation. |
| C15 | Limits: no real crypto/network/forge; no full root rotation/revocation or multi-writer ledger; no batch/partial landing or multi-tenant; TLA+/Alloy and independent review remain gates. (L102-108) | limits | current | The model has no crypto/network code and uses in-memory state; `docs/design/verification/phase0-implementation-spec.md` and `landing-authority.md` treat TLA+/Alloy and external review as future. | verified | Limits are honestly stated. |

## Findings

- `F1` (`C06`/`C12`/`C10`) — model/design contradiction for a foreign owner on a consumed permit. `landing_model.py:201-223` returns `IDEMPOTENT` before checking owner, attempt, or fence. `landing-authority.md:176-180` says a new landing attempt on an already consumed permit is completed-permit replay, and the page's action 5 says a new consume on a consumed permit is replay. A read-only probe:
  `state.consume(permit-1, "owner-a")` -> `CONSUMED`; `state.consume(permit-1, "owner-b")` -> `IDEMPOTENT`.
  The test suite only covers the same owner (`test_landing_model.py:30`), so the gap is untested. The model should distinguish same-owner/same-attempt/same-fence idempotence from foreign-owner or changed-attempt/fence replay, and add a negative test. This is an assurance-model implementation gap, not just wording.
- `F2` — related takeover-after-landing gap. `landing_model.py:158-181` does not reject takeover when `permit.object_id` is already in `self.landed`; a probe showed takeover by `owner-b` after `owner-a` landed succeeded, and `owner-b` could then consume. The design says a permit authorizes at most one eventual landing and treats completed-permit attempts as replay (`landing-authority.md:173-180`). The model should guard takeover/reissue/consume against landed objects consistently (or explicitly document why post-landing takeover is allowed). This is a model-fidelity issue, not a claim in the page's negative-trace list.
- `C14` — the exploration's dedup key (`landing_model.py:363-384`) omits `epoch`, `ledger_checkpoint_seq/digest`, and `root_anchor_seq/digest`, so states that differ only in those fields can be merged. The explicit tests cover the anchor/rotation actions, but "explores reachable states" should be read as the small bounded model the page already says it is. No page edit is required unless the claim is read as exhaustive.
- `C13` — the page says `python3.12`; the worktree's `python3` (3.11) runs the same tests. This is an environment portability note, not a false claim.
- No contradiction was found in the object-id/envelope split, freeze/unfreeze semantics, reissue rules, checkpoint/anchor rules, root rotation, or the stated limits.

## Proposed disposition

- `drift_type`: `sync-drift` (model behavior vs design for consumed-permit replay), with `implementation-gap` for the model tests and the takeover-after-landing guard.
- `design_disposition`: `fix-implementation` (model/test) and `update-doc` only if the page intends to keep the broad "new consume on a consumed permit is replay" wording while the model remains idempotent for foreign owners.
- `repair_target`: implementation (model + tests), doc clarification.
- `owner_decision`: no for the replay rule itself (the design is explicit); yes if the design owner wants to confirm that post-landing takeover is intentionally out of scope.
- Next action: model owner adds a foreign-owner/different-attempt consume test, fixes `consume` to check owner/attempt/fence before returning idempotent, and decides whether `takeover` must refuse landed objects; doc owner narrows the page's consume bullet to the same-owner/attempt/fence case until the model is fixed. No source or ledger edits from this report.

## Post-merge revalidation 2026-12-17

Target: `5d98d0fd4f0d5b743b99ffab51c8068ec54f6f98`. Page, `tests/formal/landing_model.py`, and `tests/formal/test_landing_model.py` are unchanged since base `08a96e85`.

### Fixed claims
- None: no previously contradicted claim is fixed at current main.

### Remaining contradictions
- `F1`/`C12` remains: `landing_model.py:205-206` returns `IDEMPOTENT` when `permit_id in self.consumed` before any owner/attempt/fence check. Re-probe at HEAD: `owner-a` consume -> `CONSUMED`; then `owner-b` consume -> `IDEMPOTENT`. The page (`:45-47`) says a new consume on a consumed permit is replay; `landing-authority.md` treats completed-permit attempts as replay; the test only covers same owner (`test_landing_model.py:30`).
- `F2` remains: `landing_model.py:158-181` still allows takeover after landing. Re-probe: `owner-a` lands, clock reaches lease deadline, `owner-b` takeover succeeds with attempt 2/fence 2 and then consumes (`CONSUMED`). Design says a permit authorizes at most one eventual landing.
- `C14` remains (minor): `explore` dedup key (`landing_model.py:363-386`) omits `epoch`, ledger checkpoint and root anchor, so states differing only there merge; bounded-model approximation as page says.
- `C13` environment note unchanged: `python3.12` command works; the same tests run under worktree `python3` 3.11.

### Eligibility (`blocked-decision` -> `design-judged`)
- Not eligible: active model/design contradictions F1/F2 remain; this is neither target/deferred nor owner approval. No owner approval is needed to enforce the documented replay/one-landing rule.

### Owner decisions
- Replay rule is explicit in the design (no owner decision needed). Report's conditional remains: confirm whether post-landing takeover is intentionally out of scope; current `landing-authority.md` evidence says it is not, so F2 is a model-fidelity fix owned by the model owner/test suite.

### Evidence
- `PYTHONPATH=src:services/control-plane python3 -m unittest tests.formal.test_landing_model -q` -> 10 tests OK.
- Read-only probe: `owner-a` consume `CONSUMED`, `owner-b` consume `IDEMPOTENT`; takeover after landing succeeds and foreign owner consumes.
