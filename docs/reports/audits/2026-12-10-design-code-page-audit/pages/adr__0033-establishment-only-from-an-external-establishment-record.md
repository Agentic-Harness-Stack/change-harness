# Page audit: docs/adr/0033-establishment-only-from-an-external-establishment-record.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: Deferred/Experimental target; implementation shipped (#640) but quarantined
Audit state: design-judged
Doc reader: Kilo (batch4-target-2)
Code verifier: Kilo (same pass, read-only repo/live inspection)

Labeling: **mixed and materially conflicted**. L3 says "Deferred/Experimental
by ADR 0040 (2026-12-09); shipped #640 is not an accepted v0.1 authority claim;
conflicts with ADR 0035." The status index says Deferred with implementation
`shipped` (`docs/adr/status.json:286-297`), and the adoption page says "Deferred
and quarantined in v0.1: lost-root establishment is not an admitted authority
path. No record is audited" (`docs/operations/root/root-adoption.md:1-3`). But
the body ends with "Until all six hold, this ADR stays **Proposed** and LegacyPilot
stays blocked" (L310). Three different lifecycle labels (Deferred, Proposed,
shipped) appear in one page; the reader cannot tell which is authoritative.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Deferred/Experimental by ADR 0040 ...; shipped #640 is not an accepted v0.1 authority claim; conflicts with ADR 0035." (L3) | status | target/deferred | `docs/adr/0033-establishment-only-from-an-external-establishment-record.md:3-5`; `docs/adr/status.json:286-297`; `docs/operations/root/root-adoption.md:1-3`; `docs/adr/0040-v0-1-authority-decisions.md:60,94`. | verified | Deferred/quarantined is the operative authority status; "shipped" is implementation. The module still ships in the core wheel and is pinned (see the partial-quarantine finding). |
| C02 | LegacyPilot declared a root on 2026-11-26; the key half signed once, the private half is gone; its ledger has 36 events and no `root_key_id`, so the ledger says `unknowable`. (L10, L26-40) | historical context | historical | No LegacyPilot checkout or ledger exists in this repository; the state is described in ADR 0028/0031 and is the motivating case. The code and tests model the shape. | not-found | External-deployment fact; not a live repository claim and not verifiable here. Correctly used as context, not authority. |
| C03 | Introduce `ESTABLISHMENT_RECORD` and admit exactly one new classification, `ROOT_ESTABLISHMENT_ATTESTED`; the pull request carries only a pointer; the record is in a different repository. (L48-50) | authority | target | `src/change_harness/root/root_establishment.py:211-215` (`ROOT_ESTABLISHMENT_ATTESTED`); `src/change_harness/root/establishment_records.py:1-36`; `src/change_harness/verification/verify.py:2252-2345` (`_attested_admission`). | verified | The credential and classification exist in code. The path is disabled by an empty audited set, not absent. |
| C04 | The record is a file in the executing mechanism's commit, `establishments/<owner>__<repo>.json`, and must also be present on this repository's `main`; `AUDITED_ESTABLISHMENT_REFS` is a compiled literal whose members are recomputed from `git ls-tree`. (L54-77) | authority/process | target | `src/change_harness/root/establishment_records.py:77-93` (`RECORD_ROOT`, empty `AUDITED_ESTABLISHMENT_REFS`); `src/change_harness/root/pin_lines.py:42-91`; `scripts/check_lightweight_trust.py:54-72`; `tests/unit/admission/test_establishment_record_parity.py:61-110`. | verified | The two-sided gate is implemented. The audited set is deliberately empty under ADR 0040 quarantine. |
| C05 | The record names deployment/repository, outgoing/incoming fingerprints, `known_use`, ledger `facts_digest`, `state: believed-unused-since-last-signature`, and `attested_by` copied from the adoption PR. (L81-125) | data contract | target | `src/change_harness/root/establishment_records.py:51-87` (schema/root/state constants); `:300-520` (`record_errors`, `known_use_errors`, ledger facts); `docs/operations/root/root-adoption.md:72-80`. | verified | Record shape and refusal rules are implemented and tested; no audited instance exists. |
| C06 | Admit only if R1-R7 hold: tree conditions, both anchors, record parse and matching, record in executing commit AND digest in `AUDITED_ESTABLISHMENT_REFS`, ledger falsifier, no stray recovery signature, owner from the token. (L129-170) | authority/verification | target | `src/change_harness/verification/verify.py:2252-2475`; `src/change_harness/root/establishment_records.py:450-500`; `tests/test_root_establishment_attested.py:435-1051`. | verified | R1-R7 are implemented in the verifier and exercised by refusal tests. |
| C07 | R1 requires exactly one installation commit between base and head; zero is `tampering`, more than one is `not-declared`. (L172-174) | verification | target | `src/change_harness/verification/verify.py:2280-2315`; tests `test_zero_installations_refuses`, `test_a_second_installation_refuses`. | verified | The bound and rejection order are implemented. |
| C08 | The ledger is used as a falsifier, not a proof: post-adoption C0 merges with an absent or outgoing `root_key_id` refuse; the record covers only the enumerated prefix. (L176-186) | verification | target | `src/change_harness/verification/verify.py` (`_ledger_after_adoption`); tests `test_a3_a_post_adoption_unnamed_merge_refuses`, `test_a3_a_post_adoption_authorized_merge_refuses`, `test_a4_a_ledger_that_changes_its_enumeration_refuses`. | verified | The forward-only falsifier is implemented. The residual "rewritten ledger that reproduces hashes" limit is stated in §6. |
| C09 | Abuse paths A1-A11 are refused; A9 (`known_use` falsehood) is the review's job; A10 (rewritten ledger) is not distinguishable if every hash is reproduced. (L198-240) | security/abuse | target | `tests/test_root_establishment_attested.py:759-1051` covers A1-A10; A9 admissions rely on adoption review, not code; A10's limit is stated in §6/L240. | verified | Tests cover the named refusals. A9 is correctly labelled residual review risk, not a code guarantee. |
| C10 | Implementation checklist: `root_establishment.py` kind/installations/known-use/stray-signature; `verify.py` route and R1-R7; `scripts/check_lightweight_trust.py` literal; new `scripts/check_establishment_record.py`; docs tables; tests. (L256-279) | implementation | target/shipped | Files exist: `src/change_harness/root/root_establishment.py`, `src/change_harness/verification/verify.py`, `scripts/check_lightweight_trust.py`, `scripts/check_establishment_record.py`; tests `tests/test_root_establishment_attested.py`, `tests/unit/admission/test_establishment_record_parity.py`. | verified | The checklist is shipped, but the feature is unowned/quarantined by ADR 0040. |
| C11 | Adoption procedure: deployment PR adds record + evidence; reviewer uses the root-adoption template; merges as C0 under this repository's root; same PR adds the digest to the literal; deployment advances `reuse.ref`; ADR 0034 pin line covers deployments that cannot advance it. (L281-297) | process | target | `docs/operations/root/root-adoption.md:1-80`; `src/change_harness/root/pin_lines.py`; `scripts/check_establishment_record.py`. | verified | Procedure and pin-line fallback are documented and implemented. The procedure has not been run end to end with a real root. |
| C12 | Acceptance requires all six: guard-removal tests, a LegacyPilot-shaped e2e on this box, parity, ADR 0028/0029 references, a second reader, and written owner acceptance of A9/§6. (L299-310) | acceptance | target | Tests and parity exist; the code is shipped; no second-reader record or written owner acceptance was found. `establishments/` is empty and `AUDITED_ESTABLISHMENT_REFS` is empty. | not-found | Acceptance conditions are not evidenced as complete. The shipped code is explicitly not an accepted authority claim. |
| C13 | "Until all six hold, this ADR stays **Proposed** and LegacyPilot stays blocked." (L310) | status | target/deferred | `docs/adr/status.json:286-297` says Deferred; ADR 0040 says Deferred/withdrawn; L3 says Deferred/Experimental. | contradicted | Body lifecycle statement is stale/conflicting. It should say Deferred (or whatever the owner chooses), not Proposed. |
| C14 | Consequences: LegacyPilot gains a path, change-harness gains a reviewed record history, the credential table needs a fourth column, and the residual lost-vs-stolen risk remains. (L312-318) | design consequence | target | `docs/design/history/root-establishment.md:328`; `docs/design/history/root-lifecycle.md:322-341`; `docs/operations/root/root-adoption.md`. | verified | Docs were updated. The path is not live; the record history is empty by design. |

## Findings

- The design is advanced and substantively implemented. The code contains the
  credential, record validation, R1-R7 verifier, abuse-case tests, adoption
  checker, pin-line fallback, and parity test. This is a shipped deferred
  feature, not a paper proposal.
- It is authority-quarantined but not fully code-quarantined.
  `AUDITED_ESTABLISHMENT_REFS` is the empty frozenset with an explicit "no
  record is audited" comment (`establishment_records.py:87`), `establishments/`
  is empty, `root-adoption.md` says "deferred and quarantined", and status.json
  says Deferred/shipped. No LegacyPilot record can be admitted today. But the module
  still ships in the core wheel (`pyproject.toml:74-76` includes
  `change_harness*`) and is pinned in `scripts/check_trust_policy.py:50-62`.
  ADR 0040's "no release, no root claim" condition is therefore only partly
  met: the authority path is closed, the code is not removed. That is an owner
  quarantine/delete decision, not a reason to claim the feature is live.
- The labeling conflict is the main documentation problem. L3 says
  Deferred/Experimental, L310 says it "stays Proposed", and status.json says
  Deferred/shipped. The body's "Proposed → Accepted" section reads as if owner
  acceptance is still the gate, while ADR 0040 has already deferred the whole
  rescue chain. The page cannot be cited as one lifecycle state until this is
  reconciled.
- Acceptance is not proven. The second-reader condition, written owner
  acceptance of A9/§6, and a real LegacyPilot-shaped adoption run are not evidenced.
  The test suite models the refusals and an honest admission, but the external
  record set is empty, so the positive path is only a fixture.
- The design's authority story is sound: the record must live outside the PR,
  the PR can only point at it, the digest must be a compiled reviewed member,
  and the root for this repository is a different secret from the deployment's
  root. The verifier also duplicates the protected-path barrier, so a broken
  grant module cannot delegate C0-critical paths.
- Residual risks are stated rather than hidden: A9 is review responsibility;
  A10 is indistinguishable if a rewritten ledger reproduces every hash; a
  stolen-after-last-signature key is indistinguishable from a lost one. That is
  honest design.
- Conflict with ADR 0035 is unresolved. ADR 0035 was rejected because
  `root/apps.yaml`/`establishments/` named consumers; the quarantine removed
  the records, but the ADR's status note still says it conflicts. This needs a
  single owner statement, not a code change.
- Target claims correctly not implemented: any audited establishment record, a
  live LegacyPilot adoption, the second-reader review, and the owner acceptance.
  Missing audit records are not stale documentation.

## Dependencies and blockers

- ADR 0040 defers 0033/0034 and requires the rescue code to be quarantined or
  deleted (`docs/adr/0040-v0-1-authority-decisions.md:60,128`). The authority
  path is closed by the empty audited set, but the code still ships in the core
  wheel and is pinned; the owner has not chosen deletion.
- ADR 0034 pin-line path is also Deferred/shipped; it is required when the
  deployment cannot advance `reuse.ref` as a PR (`docs/adr/status.json:300-308`).
- Root approval and the #672 required check; a real root key and ceremony are
  absent. The adoption PR must merge under this repository's root.
- ADR 0030 `reuse.ref` floor and ADR 0028/0029/0031 schemas/references.
- A real deployment that needs the lost-key state (LegacyPilot) and a reviewed record
  under `establishments/`; none exists.
- ADR 0035 conflict and the owner's choice between quarantine, deletion, or
  reactivation.
- Second reader and owner written acceptance, per L299-310.

## Scorecard

| Dimension | Rating | Notes |
|---|---|---|
| Problem validity | strong | The LegacyPilot state is real: a lost key, unknowable ledger, and no existing establishment path. The design addresses exactly that gap. |
| Authority/security fit | adequate | External record, compiled digest set, two-sided root, and non-delegable C0 are strong. The path is deferred, has no live record, and depends on a root this repository does not have. |
| Advancedness | strong | The record-as-pointer, ledger-as-falsifier, and A1-A11 abuse analysis are unusually rigorous. |
| Dependency readiness | weak | No audited record, no root ceremony, no #672, no second reader, and an unresolved ADR 0035 conflict. |
| Operability | weak | Quarantined. The path cannot admit anything until an owner-approved record and root exist. |
| Alternatives | strong | The page rejects the PR-resident declaration, base-tree record, main-only record, self-attested actor, `unused` state, claimant-chosen date, and caller-named record with reasons. |
| Cost/benefit | moderate | The benefit is narrow (lost-key deployments) and the authority cost is high; code is already shipped, so the remaining decision is ownership, not build cost. |

## Proposed disposition

- `recommendation`: **defer** (keep the v0.1 quarantine; do not present the
  path as Proposed or activate it without an owner decision).
- `drift_type`: `valid-unimplemented`/deferred; the only doc contradiction is
  the Proposed-vs-Deferred lifecycle label.
- `repair_target`: doc and process; implementation is shipped and quarantined.
- `owner_decision`: yes for reactivation vs deletion, ADR 0035 reconciliation,
  and any C0 adoption record.
- Prerequisites: (a) owner chooses quarantine vs deletion vs reactivation,
  including whether the module may remain in the core wheel; (b) resolve ADR 0035;
  (c) create a reviewed `establishments/<slug>.json` under this repository's
  root and add its digest to the literal; (d) complete the root ceremony and
  #672; (e) satisfy the second-reader and written-acceptance conditions; (f)
  replace "stays Proposed" with the chosen lifecycle.
- Next action: Architecture Review Group packet below. No source, design,
  workflow, root, ledger, or other page was modified.

## Proposed Architecture Review packet (not a final decision)

- **Packet**: AR-B4-T2-02.
- **Pages/claims**: `adr/0033` C01, C03-C09, C12-C13; related `adr/0028`,
  `0029`, `0030`, `0031`, `0034`, `0040`; `operations/root/root-adoption`.
- **Decision requested**: Keep the establishment path quarantined (or delete the
  shipped code), or reactivate it under an owner-approved record and root?
- **Options**:
  - A. Keep the code quarantined and the audited set empty; fix the lifecycle
    label to Deferred; revisit only when a real lost-key deployment needs it.
  - B. Delete the shipped rescue code and docs, per the ADR 0040 red-team
    preference; keep the design record as historical.
  - C. Reactivate: complete the root ceremony, audit one record, add the digest
    to `AUDITED_ESTABLISHMENT_REFS`, and run the LegacyPilot-shaped adoption with a
    second reader and written owner acceptance.
- **Evidence**: shipped module/verifier/tests/checker; empty audited set; code
  still in the core wheel and pinned; Deferred status; no active root; #672
  missing; ADR 0035 conflict; LegacyPilot is not in this repository.
- **Recommendation (proposed)**: A in v0.1, with the lifecycle label corrected;
  reactivation only after an owner decision and a real deployment need. Do not
  ship a public authority claim for this path.
- **Decision owner**: owner + architecture/security review; owner sign-off for
  any record audit or reactivation.
