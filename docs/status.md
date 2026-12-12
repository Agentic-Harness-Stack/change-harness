> Historical H1 status: `docs/program-status.md` is the current status source. This
> file predates ADR 0040-0044 and must not be read as a live-enforcement claim;
> the final-state target is a separate hosted service with its own security gates.

# Project Status

## Current goal

**H1: Stable v0.1 hardening**

The first multi-role audit found P0 trust-boundary failures. The verifier is now split: PR tests run without secrets; the privileged verifier runs from main, loads policy/gates from main, rejects C0/test changes, signs evidence/permit, publishes the App verdict, and merges in a separate merger-key job. Required verdict and auto-merge were re-enabled and verified on docs-only PRs. Evidence/permit/App keys were rotated and the root trust policy was re-signed.

Evidence/permit keys and the App secret are provisioned in Actions. The root-signed trust policy is committed and verified. The App-owned verdict workflow and CI evidence generator are implemented. P0 hardening is complete: file pagination, rename classification, PR head/base/fork checks, isolated tests, signed report, and external_id-bound merge are enabled.

## P0 hardening

- C0 rename bypass closed; rename drill verdict failure.
- PR file pagination + previous_filename classification.
- PR head/base/fork checks; stale head refuses.
- Isolated unittest and C0 import hooks.
- Signed verdict report verified before merge.

## Recently completed

- D0: RFC, schemas, review findings
- A0: adjudicator app installed; check-run write verified
- V0: structural verifier
- L0: local single-use ledger
- C0: verify report to check-run mapping
- L1: read-only ledger lookup
- T0: solo 1-of-1 root key ceremony
- S0: policy shadow baseline and live report
- G0: non-required policy shadow report artifact
- G1: App-owned policy verdict check
- G2: cosign evidence verification; signed + consumed success path
- G2b: separate evidence/permit keys; permit issue/sign/verify; trusted key digests; consume verifies before ledger; forged permit refused

## Next

- Post-v0.1: persistent ledger, merge_group, RootApproval, pilot rollout
- zeren/doc-harness pilot integration

## Blockers

- P1 limits: merge-group revalidation, RootApproval automation, independent hidden tests, and agent quorum are not implemented. Trusted tests now rerun in the no-key phase; the merge-event ledger is persistent, permit consumption remains per-run.
- **H1-era statement only; not current enforcement.** The live main ruleset requires `test`, `test-311`, and `ledger-integrity`; `change-harness/verdict` is not required, auto-merge is disabled, and the User bypass remains. The report is signed; remaining limits are per-run ledger, no merge_group, no RootApproval automation, and raw test evidence.

## Decisions

- Preview: R0-only auto-merge; R1-R3 rejected pending agent quorum and independent attestation; no blocking launch gate.
- One repository; embedded `root/`; solo 1-of-1 root.
- Repository is private until the M3/M4 baseline is ready.
- A1: cosign key-based evidence signatures; root certifies evidence/permit public keys.
- C0 changes require the root principal; agents never auto-merge gate/policy changes.

## Historical note

This page is a frozen H1 record; do not update it as current status. Use
`docs/program-status.md` and `docs/roadmap.md`. `docs/plan.json` remains the H1
plan record; the old update steps below are historical:

1. Change `docs/plan.json` for node status/dependencies/evidence.
2. Run `python scripts/check_plan.py`.
3. Update this page when the current goal changes.
4. Every PR states `Plan: <node-id>`.

P0 hardening smoke: full file pagination, rename classification, PR head/base/fork checks, and isolated unittest are enabled.

Signed-report upload smoke: report.bundle is now uploaded and verified by the merge job.

Final P0 smoke: file-count fail-closed, root policy verification, signed report before verdict, and merge report checks are active.

Final trust-anchor smoke: root policy digests, gates.lock, 3000-file cap, signed report, and required verdict are all verified before merge.

Exact-diff smoke: file paths are derived from fetched base/head commits; all trust pins are enforced.

H1 resume check: verifying GitHub Actions billing availability before continuing stable hardening.

H1: required `test` pinned to GitHub Actions app 15368; verdict concurrency enabled.

Exact-diff bootstrap incident documented; PR #63 C0 drill failed closed. Preview.2 supersedes preview.1.

Persistent ledger: merger App appends MERGED receipts to ledger/events.jsonl on the ledger branch; branch protection remains.

Persistent ledger smoke: verify merger appends a MERGED receipt to ledger/events.jsonl.

Ledger branch protection smoke: merger app bypass must still append after protection.

Result-tree guard: merge requires PR base == main head and result_tree_sha == head tree.

Result-tree/ledger smoke: base==main and head tree match before merge.

C0 standing-grant/agent-quorum design added; root signs grants, not every C0 PR.

Standing-grant parser/tests and root signing script added; activation waits for agent-quorum enforcement and a signed grant.

P0-04 fix: merge failure exits nonzero, actual landed tree is verified and recorded; matcher/schema drift fixed.

Trust-pin CI smoke: schema/verifier pins and root trust checks are enforced before verdict.

P0-01 fix: unprivileged inspect job safe-parses the artifact before verifier keys are materialized.

Artifact-isolation smoke: inspect job sanitizes evidence before verifier keys.

MergePermit is now a first-class merge input; merge verifies permit signatures, TTL, persistent CONSUMED before merge.

Permit-merge smoke: merge verifies permit signatures/TTL and writes CONSUMED before MERGED.

P0-02 partial: evidence tests run from base-tree tests against head src, not PR-defined tests.

Base-tree test smoke: base tests run against head src; permit consume/merge remains active.





P0-02 OIDC complete: evidence requests GitHub OIDC, inspect verifies JWKS/aud/repo/pull-merge ref and strips the token, trusted verifier binds head from the PR event, and a docs-only PR auto-merged (PR #87; ledger seq 11/12; tree 00af2dde).

P0 OIDC hardening: evidence without a verified GitHub OIDC token now fails closed; token is run-bound, expired tokens are rejected, PR change_id/tree are rechecked, and merge binds permit change_id.

OIDC fail-closed smoke: no unverified evidence may reach verdict; expected auto-merge.

Policy hardening: change-harness defaults to C0; only R0 auto-merges; NUL-delimited paths prevent quoted-name classifier bypass.

Default-C0 smoke: only R0 docs auto-merge; expected success.

Trusted test evidence: verify job reruns base tests against head src before signing; raw evidence test counts are replaced.

Trusted-test smoke: verdict reruns tests and replaces raw counts; expected auto-merge.

OIDC job separation: tests run without id-token; attest job on main injects the run-bound token.

Attest-job smoke: evidence tests run without id-token; main attest job injects token; expected auto-merge.

Truth-doc protection: README/SECURITY/status/plan/roadmap/reviews are R3 after the R0-only change; review and status text now matches enforced behavior.

Key isolation fix: trusted tests moved to a keyless job; verify consumes trusted-test JSON and no longer executes PR head code with keys present.

OIDC main binding: evidence is tokenless; main-run verdict inspect mints and verifies the main workflow token before sanitization.

Role contract recorded in docs/design/admission/role-contract.md: processor routing, not submitter quality; reviewer/merger separation; R0-R3 routing and current gaps.

Runtime guard: CI and keyless tests execute CLI boot + unsigned verify/consume smoke, asserting no merge authority on unsigned paths.

Runtime contract: adopter-defined commands produce keyless runtime evidence with timeout/JUnit/digest checks; HTML schema and adapter integration remain open.

Verification profile model added: verify/merge/daily/weekly cadences, risk-required phases, fail-closed missing phases; zeren/doc-harness starter profiles recorded.

Profile execution: verify-profile runs selected phases, records per-phase runtime evidence, and blocks on missing/failed phases.

Artifact-first: verify-profile now records a deterministic artifact manifest/digest and fails on missing or duplicate artifacts.

Verification binding: optional verification report digest and artifact digest are carried into evidence and permit, with mismatch rejection.

Review follow-up: trusted seat registry binding, stricter runtime env scrub/JUnit-skipped handling, and ledger replay binding added; quorum/gate wiring remains open.

Authority target: ADR 0002 chooses R0-R3 agent-native admission; R3 may use a root-signed standing grant. C0-C/C0-S require per-change root + two C0-scoped seats; C0 standing grants are rejected. R0-only remains current containment.

Trusted provenance: signed evidence now rebuilds producer/verifier/execution/subject from main-controlled allowlisted values and recomputes the patch digest.

Admission shadow binding: when evidence carries an admission shadow, the signed permit carries its canonical digest and ok flag; verify requires a matching digest and a passing admission. Admission remains non-authorizing and never permits a merge.
Expected test IDs wired into trusted tests; admission authority bound into permit; R1 profile defined but ceiling remains R0.
