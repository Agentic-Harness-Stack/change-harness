# Page audit: docs/design/permits/ledger.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current v0.1 preview + ADR 0045 target)
Audit state: claims-extracted
Doc reader: batch1-doc-5 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is explicitly split into current v0.1 behavior (lines 1-57) and a "Reviewed target" (lines 59-83). Claims below are marked accordingly; "target/unverified" at line 36 is recorded as target with a current status qualifier.
- IDs are page-local (`L` prefix).
- Ambiguities: line 38 says events carry "result tree" while line 48 clarifies `result_tree_sha` semantics; line 55 uses "now written", which is relative to an unspecified doc revision; line 56's "head/result tree match" does not say what the result tree is compared against. Line 7's table row is split into separate claims for path/mechanism, scope, and single-use behavior.
- No code agreement was assessed; Evidence entries list candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| L1 | "Two different ledgers exist in v0.1. Know which one you are relying on." (L3) | count/architecture | current | candidate: `gate/github/merge_pr.mjs`, `src/change_harness/verification/ledger.py` | not-checked | Verify exactly two ledger implementations exist and are distinguishable |
| L2 | "**Merge gate** (`gate/github/merge_pr.mjs`) \| Append to `ledger/events.jsonl` on a `ledger` branch via the Contents API, with `sha` compare-and-swap and a 5-attempt retry" (L7) | path/mechanism/timing | current | candidate: `gate/github/merge_pr.mjs` | not-checked | Check branch name, path, Contents API use, sha CAS, retry cap = 5 |
| L3 | "GitHub branch — **shared by every runner** \| **Yes** — a `CONSUMED` event for a `permit_id` causes `refuse("permit was already consumed")`" (L7) | behavior/authority | current | candidate: `gate/github/merge_pr.mjs` | not-checked | Check cross-runner sharing and exact refusal on duplicate permit |
| L4 | "**Manual CLI** (`src/change_harness/verification/ledger.py` → `LocalLedger`) \| Local files under a `root` directory you choose \| Local filesystem — **one host only** \| **No** — another host or temp directory has no visibility" (L8) | path/behavior | current | candidate: `src/change_harness/verification/ledger.py` (`LocalLedger`, root-dir layout) | not-checked | Check local-only scope and absence of cross-host single-use |
| L5 | "If you admit changes through the merge gate, the permit replay defence holds. If you admit changes by running the CLI on your own machine — or across several machines — it does not." (L10-13) | behavior | current | candidate: gate path and `LocalLedger` consume paths | not-checked | Conditional replay protection differs by admission path |
| L6 | "`LocalLedger.consume()` takes `request_id` from the **caller**, not from the App at issuance time. On the CLI path any caller can present a fresh `request_id`. The gate path does not depend on `request_id` for replay protection; it keys on `permit_id` and the ledger branch contents." (L15-18) | behavior/authority | current | candidate: `LocalLedger.consume`, gate ledger keying | not-checked | Inspect consume signature/source of request_id and gate replay key |
| L7 | "**Until a ruleset is applied, `ledger/events.jsonl` can be written by anything holding `contents: write`**" (L23-24) | permission/security | current | candidate: repository ruleset/branch protection config | not-checked | Check whether a ledger ruleset exists; otherwise any contents:write token can write |
| L8 | "a forged `MERGED` event can make a permit look consumed when it was not; deleting a `CONSUMED` event re-opens a permit for replay" (L26-27) | behavior/security | current | candidate: gate ledger state logic | not-checked | Check trust in MERGED/CONSUMED records and deletion handling |
| L9 | "the `prev` hash chain is **evidence of tampering after the fact**, not a prevention mechanism — it cannot stop a write, only reveal one to a reader who checks the chain" (L28-30) | behavior/security | current | candidate: ledger event chain verification | not-checked | Confirm chain is detection-only and readers check it |
| L10 | "The intended ledger is a protected `ledger` branch with `ledger/events.jsonl`; write protection is **target/unverified** until the ruleset is applied." (L36) | permission/schema | target | candidate: branch/ruleset configuration | not-checked | Target requirement; verify not yet enforced |
| L11 | "The merger App creates the branch from `main` if absent." (L37) | behavior | current | candidate: `gate/github/merge_pr.mjs` branch creation | not-checked | Check branch creation base = `main` and only when absent |
| L12 | "It writes `CONSUMED` before the merge, then `MERGED` or `FAILED` after the merge attempt; events carry `seq`, `prev` hash, state, PR, permit, head/base, result tree, report/evidence digests, and timestamp." (L38) | timing/schema | current | candidate: `gate/github/merge_pr.mjs` event write order and fields | not-checked | Verify write ordering and required event fields |
| L13 | "Contents API `sha` provides compare-and-swap; conflicts retry up to 5 times." (L39) | behavior/timing | current | candidate: `gate/github/merge_pr.mjs` | not-checked | Check CAS implementation and retry count |
| L14 | "The file is append-only by convention; branch protection is required before stable v0.1." (L40) | behavior/permission | current (convention) + target (requirement) | candidate: ledger writer and branch protection | not-checked | Convention only today; protection is a stable-v0.1 requirement |
| L15 | "`{"schema":"change-harness/ledger-event/v0.1","seq":2,"prev":"sha256:...","type":"MERGED","state":"MERGED","consumed_seq":1,"root_key_id":"...","repo":"...","pr":1,"permit_id":"...","base_sha":"...","head_sha":"...","result_tree_sha":"...","merge_commit_sha":"...","report_digest":"sha256:...","evidence_bundle_digest":"sha256:...","at":"..."}`" (L45) | schema | current | candidate: ledger event writer/schema | not-checked | Verify schema string and field set in emitted events |
| L16 | "`result_tree_sha` in this current schema is the candidate/result tree per ADR 0045, not the PR head." (L48) | schema/semantics | current | candidate: ledger event writer | not-checked | Check what tree is hashed into result_tree_sha |
| L17 | "The target schema adds `candidate_tree`, `landed_tree`, slot/attempt, signature, and checkpoint fields." (L49-50) | schema | target | candidate: target ledger schema | not-checked | Target-only; verify absence/presence |
| L18 | "Apply a ruleset to `ledger`: no deletion, no force-push, merger App bypass only." (L54) | permission | target | candidate: repository ruleset config | not-checked | Target requirement; check whether ruleset exists |
| L19 | "The pre-merge `CONSUMED` event is now written; the remaining risk is ledger write protection and receipt chaining." (L55) | behavior/status | current | candidate: `gate/github/merge_pr.mjs` | not-checked | Check pre-merge CONSUMED and whether receipt chaining exists |
| L20 | "`merge_pr.mjs` now requires PR base == current main head and head/result tree match before merge." (L56) | behavior/timing | current | candidate: `gate/github/merge_pr.mjs` | not-checked | Verify equality checks and what "result tree" is compared to |
| L21 | "Move from a growing JSONL file to Tessera/Postgres when volume grows." (L57) | architecture/roadmap | target | candidate: ledger storage | not-checked | Roadmap; JSONL should still be current |
| L22 | "The current branch/local ledgers are a v0.1 preview. The reviewed target is one authoritative ledger on the gate/merge path; a local ledger is observation-only." (L61-62) | architecture/authority | target | candidate: ledger architecture | not-checked | Target authority model; check current local-ledger authority |
| L23 | "Event envelope: schema, `seq`, `prev` over exact prior bytes, type, repo, change ref, `permit_id`, `consumption_slot`, `attempt`, base/head/head_tree/candidate_tree/landed_tree/merge_commit, policy/evidence/report digests, authority set, `root_key_id`, actor role, timestamp." (L64-67) | schema | target | candidate: target ledger envelope | not-checked | Target field list |
| L24 | "Ed25519 signature over canonical event bytes; key pinned in the root registry; verify on read and in CI. A shape-checked signature is not enough." (L68-69) | authority/crypto | target | candidate: ledger signing/verification | not-checked | Target signature algorithm, pinning, read/CI verification |
| L25 | "Events: `CONSUMED`, `LANDED`, `VERIFIED_LANDING`, `FAILED`, `ABANDONED`, `REVERTED`, `CHECKPOINT`. `CONSUMED` is a lease `(permit_id, slot, attempt)`, not a one-shot irreversible write." (L70-72) | schema/semantics | target | candidate: target event types | not-checked | Target event set and lease semantics |
| L26 | "Signed checkpoints every N events and at day boundaries, pinned externally (Git tag, release asset, transparency log) for truncation/reorder detection." (L73-74) | timing/authority | target | candidate: checkpoint mechanism | not-checked | Target checkpoint cadence and external pinning |
| L27 | "Pointer-based evidence: events carry `{uri, digest, media_type, retention_class}`; raw evidence lives in CAS/object store, never inline. Expired evidence verifies as `incomplete`, never `PASS`." (L75-77) | schema/behavior | target | candidate: evidence pointers | not-checked | Target evidence representation and expiry semantics |
| L28 | "The ledger proves inclusion and order, not completeness. Every receipt must say so." (L78-79) | authority/behavior | target | candidate: receipt text | not-checked | Target receipt disclaimer requirement |
| L29 | "The current `MERGED`-only schema above remains a preview until signed pre-merge events, slot/attempt leases, checkpoints, and the landed-tree verification exist." (L81-83) | status/schema | target | candidate: ledger implementation | not-checked | Confirms the current schema is not the target; check each missing element |

## Findings

- `L10`, `L14`: the page itself marks ledger write protection as target/unverified; this is the main current-vs-target gap on this page.
- `L16`, `L20`: "result tree" is used both for a recorded digest and for a pre-merge equality check; quote is retained, but the compared object is ambiguous.
- `L19`: "now written" has no dated baseline; treated as current based on the "v0.1 preview baseline" section.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: `L17`, `L18`, `L22`-`L28` are explicitly target; `L29` states they are not yet present.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes
- Next action: Code Verifier to check `gate/github/merge_pr.mjs`, `LocalLedger` in `src/change_harness/verification/ledger.py`, and ruleset/branch-protection state against L2-L20.
