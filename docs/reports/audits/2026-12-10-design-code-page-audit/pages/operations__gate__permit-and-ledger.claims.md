# Page audit: docs/operations/gate/permit-and-ledger.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: current (v0.1 preview behavior)
Audit state: claims-extracted
Doc reader: Doc Reader (batch 1, group 1)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "Status: describes the v0.1 preview behavior. The code is authoritative; this page records what each audit field means so a reader does not have to infer it." (L3-L4) | authority/precedence | current | candidate: code vs doc precedence | pending | Doc defers authority to code. |
| C02 | "\| `app_id`, `installation_id` \| workflow secrets for R1+; `0` for R0 \| which adjudicator identity issued the decision \|" (L10) | schema/field/authority | current | candidate: permit issuance; app/installation identity | pending | R1+ source vs R0 zero value. |
| C03 | "\| `epoch` \| `root/gates.lock` \| gate epoch the permit was issued under \|" (L11) | schema/field | current | candidate: permit issuance; root/gates.lock | pending | None. |
| C04 | "\| `gate_digest` \| sha256 of `root/gates.lock` bytes \| exact gate state \|" (L12) | schema/field | current | candidate: permit issuance; gates.lock hashing | pending | Canonical byte definition matters. |
| C05 | "\| `revocation_digest` \| canonical digest of `root/revocations.json` \| revocation list the issuer saw \|" (L13) | schema/field | current | candidate: permit issuance; revocations digest | pending | "Canonical" algorithm is not specified here. |
| C06 | "\| `authority_set_hash` \| gate quorum decision \| which accepted seats authorized the change \|" (L14) | schema/field/authority | current | candidate: quorum decision; permit issuance | pending | None. |
| C07 | "\| `verification_digest` \| verification report \| report the decision rested on \|" (L15) | schema/field | current | candidate: verification report; permit issuance | pending | None. |
| C08 | "\| `artifact_digest` \| verification artifact \| evidence of the checks that ran \|" (L16) | schema/field | current | candidate: verification artifact; permit issuance | pending | None. |
| C09 | "\| `check_run_id` \| optional \| when non-zero, the verdict check-run that must match at merge \|" (L17) | schema/field/timing | current | candidate: merge-time check-run matching | pending | Non-zero match condition is testable. |
| C10 | "\| `ledger_seq` \| optional, advisory \| the sequence the issuer *expected*; see below \|" (L18) | schema/field | current | candidate: permit issuance; ledger sequence | pending | Advisory status restated at L26-L38. |
| C11 | "\| `result_tree_sha` \| gate \| the tree the permit authorizes to land \|" (L19) | schema/field/authority | current | candidate: permit issuance; tree binding | pending | "gate" source is ambiguous; see Scope notes. |
| C12 | "A non-R0 permit that lacks `app_id`, `installation_id`, `gate_digest`, `epoch`, or a validated revocation list is refused at issue time." (L21-L22) | behavior/validation | current | candidate: permit issue-time validation | pending | Mandatory field set is testable. |
| C13 | "`ledger_seq` on a permit is advisory. The ledger's own sequence is assigned when the merger consumes the permit:" (L26-L27) | behavior/order | current | candidate: merger ledger consumption | pending | None. |
| C14 | "1. `CONSUMED` records `seq` (the next ledger position), `permit_id`, and the verdict `check_run_id`." (L29-L30) | schema/behavior | current | candidate: ledger CONSUMED event | pending | Field set. |
| C15 | "2. `MERGED` records its own `seq`, `consumed_seq`, the merge commit, and the landed tree." (L31-L32) | schema/behavior | current | candidate: ledger MERGED event | pending | Field set. |
| C16 | "3. `FAILED` records `consumed_seq` and a reason." (L33) | schema/behavior | current | candidate: ledger FAILED event | pending | Field set. |
| C17 | "No component treats a permit's `ledger_seq` as truth." (L35) | behavior | current | candidate: all permit/ledger consumers | pending | Universal negative claim. |
| C18 | "`ch why` shows the permit's value and the ledger events side by side, which makes a mismatch visible." (L37-L38) | command/behavior | current | candidate: `ch why` CLI output | pending | Command behavior. |
| C19 | "`scripts/check_ledger.py --events ledger/events.jsonl` verifies three things from the file alone:" (L42-L43) | command/behavior | current | candidate: scripts/check_ledger.py | pending | Three checks enumerated in C20-C22. |
| C20 | "- each event's `prev` equals the sha256 of the text before that line, so any edit or reordering breaks the chain;" (L45-L46) | behavior/integrity | current | candidate: scripts/check_ledger.py chain check | pending | Hash input is "text before that line". |
| C21 | "- `seq` starts at 1 and increases by one per line;" (L47) | behavior/integrity | current | candidate: scripts/check_ledger.py sequence check | pending | Start value and increment. |
| C22 | "- every `MERGED` or `FAILED` references a `CONSUMED` at `consumed_seq` for the same `permit_id`, and no permit is merged twice." (L48-L49) | behavior/integrity | current | candidate: scripts/check_ledger.py reference check | pending | Two rules in one bullet. |
| C23 | "Exit 0 means consistent, 1 lists the problems, 2 means the file is unreadable." (L51) | exit-code contract | current | candidate: scripts/check_ledger.py exit codes | pending | Exact code mapping. |
| C24 | "The CI job `ledger-integrity` runs it against the `ledger` branch on every PR and main push." (L52-L53) | workflow/trigger | current | candidate: CI ledger-integrity job | pending | Triggers and ref. |
| C25 | "Events from before the `CONSUMED` protocol began are grandfathered: a `MERGED` with no `consumed_seq` is counted as legacy while it precedes the first `CONSUMED`, and is an error after it." (L53-L55) | behavior/timing | current | candidate: scripts/check_ledger.py legacy rule | pending | Order-sensitive grandfathering. |
| C26 | "Signatures on those events are not verified yet (D-07)." (L57) | implementation-state | current | candidate: ledger event signature verification | pending | Explicit gap with ID. |
| C27 | "The ledger records merges the gate authorized. Merges made with a bypass (an operator unblocking the factory, or history from before the gate) leave no event." (L61-L62) | behavior/coverage | current | candidate: ledger event production; bypass merge path | pending | Coverage limitation. |
| C28 | "`scripts/reconcile_ledger.py` compares first-parent squash merges on the branch with the ledger's `MERGED` events and reports the ratio:" (L63-L64) | script/behavior | current | candidate: scripts/reconcile_ledger.py | pending | First-parent squash merge scope. |
| C29 | "python3 scripts/reconcile_ledger.py --repo . --branch origin/main --events ledger/events.jsonl" (L67) | command | current | candidate: scripts/reconcile_ledger.py args | pending | Exact invocation. |
| C30 | "It prints `squash_merges`, `recorded`, `gate_authorized`, `bypass_recorded`, `unrecorded`, `gate_authorized_ratio`, and `bypass_ratio`, and lists up to twenty unrecorded commits." (L70-L72) | output/count | current | candidate: scripts/reconcile_ledger.py output | pending | Seven output keys; twenty-commit cap. |
| C31 | "A `MERGED` event whose permit id starts with `root-bypass-` counts as a labelled bypass, never as gate authority; `gate_authorized_ratio` therefore measures only decisions the gate made." (L72-L74) | behavior/classification | current | candidate: scripts/reconcile_ledger.py ratio logic | pending | Prefix convention. |
| C32 | "The CI ledger job prints the report in its step summary." (L74-L75) | workflow/behavior | current | candidate: ledger CI step summary | pending | None. |
| C33 | "This is a measurement, not a gate: `--fail-on-unrecorded` exists for a consumer that wants it enforced." (L75-L76) | behavior/control | current | candidate: scripts/reconcile_ledger.py flag | pending | Optional enforcement only. |
| C34 | "A merge made with a root bypass leaves no event, so the ledger understates what happened. After such a merge, record it:" (L80-L81) | behavior/procedure | current | candidate: ledger backfill procedure | pending | Restates C27. |
| C35 | "python3 scripts/ledger_record.py --events ledger/events.jsonl --repo owner/repo --pr 42 --merge-commit <sha> --result-tree <tree> --reason \"operator unblocked a base-tree defect\" --at 2026-11-25T00:00:00Z --head-sha <pr-head-sha> --merge-style squash" (L84-L90) | command | current | candidate: scripts/ledger_record.py args | pending | Block quote flattened; see Scope notes. |
| C36 | "It appends one `CONSUMED` and one `MERGED` with a `root-bypass-<pr>-<sha12>` permit id and the reason, but only after validating the existing chain; it refuses a broken chain, a malformed object id, or a merge it already records." (L92-L94) | behavior/validation | current | candidate: scripts/ledger_record.py | pending | Two events; three refusal conditions. |
| C37 | "`--head-sha` is the PR head the forge recorded and `--merge-style` is how the forge merged. Both go on the `MERGED` event: `scripts/check_ledger.py --repo` ties every `MERGED` event to its commit through `head_sha`, and a single-parent commit can only be tied by naming the style." (L95-L98) | behavior/validation | current | candidate: scripts/ledger_record.py; scripts/check_ledger.py `--repo` | pending | Anchoring rule. |
| C38 | "An event written without them passes the file-only chain check and fails the anchored one (the first write of LegacyPilot's nine recorded bypasses, seq 17–34, was exactly that)." (L98-L100) | behavior/historical | current + historical instance | candidate: scripts/check_ledger.py file-only vs anchored checks; ledger history | pending | Concrete sequence range and count. |
| C39 | "The coverage report then counts that merge as recorded while the permit id keeps it distinguishable from a gate decision." (L100-L102) | behavior | current | candidate: reconcile_ledger classification | pending | None. |
| C40 | "The allowed tree is compared twice: before the merge, `scripts/merge_tree_check.py` predicts it from current main and the authorized head and refuses a mismatch; after the merge, the landed tree is compared to the permit again." (L106-L108) | behavior/timing | current | candidate: scripts/merge_tree_check.py; post-merge check | pending | Two comparison points. |
| C41 | "A post-merge mismatch records `FAILED` and stops; there is no automatic revert (see D-06)." (L108-L109) | behavior/order | current | candidate: post-merge failure path | pending | No automatic revert. |

## Scope notes

- All claims on this page are presented as current v0.1 preview behavior; the page itself says "The code is authoritative." There is no target section.
- The permit-field rows at L10-L19 are quoted verbatim including the source table's pipe separators (escaped in this table). "gate" in the `result_tree_sha` row (C11) is not further specified, so the producing component is ambiguous.
- The `ledger_record.py` command at L84-L90 is a backslash-continued shell block; the quote flattens it onto one line while preserving argument order and values.
- Ambiguity: C17 ("No component treats a permit's `ledger_seq` as truth") is a universal negative that cannot be fully proven by inspection; verifier should test permit/ledger consumers named on this page.
- Ambiguity: C38 says "nine recorded bypasses, seq 17–34"; nine bypasses recorded as one CONSUMED plus one MERGED each would occupy eighteen positions, so the stated range is internally consistent but should be checked against the actual ledger.
- C23 exit-code mapping and C30 output-key list are exact contracts suitable for direct code comparison.
- No code-agreement judgment is made in this file; Status and Evidence are left pending for the Code Verifier.
