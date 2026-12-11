# Page audit: docs/design/architecture/runtime-contract.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (current runtime command + listed target gaps)
Audit state: claims-extracted
Doc reader: batch1-doc-5 (Doc Reader)
Code verifier: unassigned

## Scope notes

- Lines 3-22 describe current purpose, CLI, output, and adopter requirements; lines 24-31 list not-yet-implemented items while also asserting some are implemented; lines 33-45 describe current observe/decision-receipt non-authority.
- IDs are page-local (`R` prefix).
- Ambiguities: lines 30-31 sit under "Not yet implemented" but assert "GitLab/Gerrit host adapters, `ch doctor`, and hidden-test expected-ID checks are implemented"; the text is clear but structurally contradictory to the heading, so it is recorded as a current-status claim with an ambiguity flag. Line 41's "A decision receipt ... is also not authority" does not state whether ACA/receipts are current or target; treated as current behavior. Line 42 says "a separate permit ... and a consumed ledger slot" without linking to the ledger page's current-vs-target distinction.
- No code agreement was assessed; Evidence entries list candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| R1 | "A change is not admissible merely because its unit tests pass. Adopters declare a runtime command; the harness executes it in a scrubbed, keyless environment and records structured evidence." (L5) | behavior/authority | current | candidate: runtime command path | not-checked | Check admissibility gate and keyless scrubbed execution |
| R2 | "python -m change_harness.cli runtime --command \"docker compose up --wait && curl -fsS localhost:8080/health\" --cwd . --timeout 600 --head \"$PR_HEAD\" --junit reports/junit.xml --out runtime.json" (L7-12) | command/flags | current | candidate: `change_harness.cli` runtime subcommand | not-checked | Verify subcommand, flags, and example semantics |
| R3 | "`runtime.json` binds `head_sha`, command, exit code, timeout, stdout/stderr digests, optional JUnit counts, and `authorizes_merge: false`." (L14) | schema | current | candidate: `runtime.json` producer | not-checked | Check every listed field is emitted, including `authorizes_merge: false` |
| R4 | "A failed command, timeout, missing JUnit, zero tests, or JUnit failures/errors fail closed." (L14) | behavior | current | candidate: runtime result evaluation | not-checked | Check all five fail-closed conditions |
| R5 | "The command must be self-contained and runnable from a clean checkout." (L18) | requirement | current (adopter requirement) | candidate: runtime runner environment | not-checked | Requirement; check runner does not inject undeclared deps |
| R6 | "The runtime job must be keyless; the runner strips environment names containing key/token/secret/password/credential." (L19) | permission/behavior | current | candidate: environment scrubber | not-checked | Check keyless execution and exact name-stripping rule |
| R7 | "The test result must include expected test IDs or JUnit fields; the current collector records digests and counts, not a hidden oracle." (L20) | behavior/schema | current | candidate: JUnit collector | not-checked | Check digests/counts only and required JUnit fields |
| R8 | "The command must not depend on GitHub-specific variables; provider values are passed by the adapter." (L21) | requirement/behavior | current | candidate: host adapter | not-checked | Check no GitHub-specific vars are required |
| R9 | "Evidence must be generated from the PR head tree by a main-controlled runner, never trusted from the PR job." (L22) | authority | current | candidate: runner provenance | not-checked | Check evidence provenance is main-controlled |
| R10 | "YAML contract loading and an `ch init` command (`ch bootstrap` is the current consumer scaffold entrypoint; `ch doctor` already exists)." (L26-27) | command/status | target (gap) + current | candidate: CLI commands | not-checked | YAML loading and `ch init` should be absent; `ch bootstrap`/`ch doctor` present |
| R11 | "`ch bootstrap` is the current consumer scaffold entrypoint; `ch doctor` already exists" (L27) | command | current | candidate: CLI entrypoints | not-checked | Check both commands exist and roles |
| R12 | "Container/image digest binding." (L28) | behavior/status | target (gap) | candidate: runtime container binding | not-checked | Target-only; verify absent |
| R13 | "Runtime evidence integration into the signed evidence bundle and permit." (L29) | behavior/status | target (gap) | candidate: evidence bundle/permit integration | not-checked | Target-only; verify absent |
| R14 | "The GitLab/Gerrit host adapters, `ch doctor`, and hidden-test expected-ID checks are implemented; they are not remaining gaps." (L30-31) | status | current | candidate: host adapters, `ch doctor`, expected-ID checks | not-checked | Confirm all three implemented despite section heading |
| R15 | "Local observe-mode trace and receipts (ADR 0045) are developer feedback. They are unsigned, not generated by a main-controlled runner, and cannot satisfy this contract or authorize a merge." (L35-37) | authority/behavior | current | candidate: observe-mode trace/receipt path | not-checked | Check unsigned/local-only nature and non-authority |
| R16 | "A receipt from `ch trace --local` or `ch onboard --tier shadow` keeps `authorizes_merge: false`; only the enforce path with signed evidence, exact-tree binding, and a consumed permit can change that." (L37-39) | command/authority | current | candidate: `ch trace --local`, `ch onboard --tier shadow`, enforce path | not-checked | Check receipt flag and enforce-path prerequisites |
| R17 | "A decision receipt with a detached signature bundle is also not authority: the merger requires a separate permit bound to the landing object and a consumed ledger slot." (L41-43) | authority | current | candidate: merger admission checks | not-checked | Check permit + consumed ledger slot are required independently of receipt |
| R18 | "The receipt and ACA state their coverage (`executed/observed/unobserved`, `verified/claimed/unverified`) and what they do not prove." (L43-45) | schema/behavior | current | candidate: receipt/ACA coverage fields | not-checked | Check both enum sets and non-proof disclosure |

## Findings

- `R10`-`R14`: the "Not yet implemented" section mixes target gaps with current assertions that `ch doctor` exists and host adapters/expected-ID checks are implemented. `R14` is explicitly flagged as structurally ambiguous.
- `R16` ties `authorizes_merge: false` to observe-mode receipts and to two specific CLI entrypoints; this is testable at the receipt level.
- `R17` depends on the ledger's "consumed" concept, whose current semantics differ between gate and local ledger (see `docs/design/permits/ledger.md` claims L3-L6); the runtime page does not disambiguate which ledger is required.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: `R10`, `R12`, `R13` are listed as not yet implemented by the page itself.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: yes
- Next action: Code Verifier to check the `runtime` CLI and output fields, environment scrubbing, fail-closed paths, `ch init`/`ch bootstrap`/`ch doctor` commands, observe-mode receipts, and merger permit/ledger requirements against R1-R18.
