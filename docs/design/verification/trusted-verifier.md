# Trusted Verifier — 2026-11-22

> Current implementation notes for the v0.1 trusted-verifier path. The live
> ruleset does not require `change-harness/verdict`/root approval; required-check
> enforcement is target. Ledger hash-chaining exists; see Gate and Remaining
> limits for the unsigned-event and receipt gaps.

## Architecture

```text
evidence.yml (pull_request, no secrets, no id-token)
  -> checkout PR head
  -> generate raw evidence
  -> upload evidence-raw artifact

verdict.yml (workflow_run, runs from main)
  -> inspect: download artifact, mint and verify main-run OIDC
  -> test: run base tests against head src in a keyless job
  -> verify: checkout main only
  -> trusted_evidence.py consumes trusted test evidence:
       - validate raw repo/base/head
       - load policy/C0/gates from main
       - reject C0 and test-file changes
       - rebuild evidence with main policy
  -> sign evidence + permit with verifier keys
  -> consume ledger + ch verify
  -> publish App-owned verdict
  -> upload verdict report

merge job (separate)
  -> checkout main
  -> download verdict report
  -> materialize only merger key
  -> merge only if report conclusion is success
```

## Historical P0 remediation (pre-#672)

> These auto-merge results predate the current ruleset. The live ruleset does
> not require `change-harness/verdict`; see Gate below. They are historical
> evidence, not a current enforcement claim.

- PR code no longer runs in a job with secrets.
- Verifier runs from `main`, not PR head.
- Policy/C0 and `gates.lock` are loaded from `main`.
- Merger key is in a separate job and only reads the report.
- C0 changes fail closed; verified by a workflow-change PR.
- Required verdict and auto-merge were re-tested:
  - docs PR #38 auto-merged.
  - required-check docs PR #41 auto-merged.
  - C0 PR #39 verdict failure, not merged.

## Admission verifier gate

`verify_documents` treats admission as evidence, not as merge authority:

- R1/R2/R3 require a bundle `admission` object.
- The admission must be `ok: true` and `verification_passed: true`.
- When the admission records authority (`ok` or accepted principals/quorum), it
  must carry a non-empty `authority_set_hash`; the legacy placeholder hash is
  rejected as authority.
- The permit must bind the admission digest, `admission_ok`, and (when present)
  the admission `authority_set_hash`.
- R0 keeps the shadow/legacy behavior: admission is optional and an empty
  authority hash is not treated as real authority.

This closes the verifier gap where an R1 bundle with no admission still passed;
it does not open R1, which remains blocked by the admission/quorum and evidence
gate work tracked separately.

## Remaining limits (post-v0.1)

- A hidden-test oracle now exists (`scripts/run_admission_tests.py`, invoked by
  `verdict.yml`), but it runs head code in the same interpreter as the reporter
  (residual D-15).
- The verify report is signed; the gate/merge path appends hash-chained
  `CONSUMED`/`MERGED` events to the shared `ledger` branch and
  `ledger-integrity` checks them. Merge events have an optional Ed25519 signing
  path and `check_ledger.py --ledger-trusted-key` verifies it; the merger only
  signs when its ledger key is configured, and that key is not yet root-pinned
  (G-07/D-07). A receipt producer now exists (`scripts/receipt_issue.py`) and
  binds the permit, PR, trees, consumed sequence, and checkpoint records digest;
  it is not yet called by the live merger workflow (D-19).
- An exact-tree `change-harness-merge-group.yml` check exists but is not a
  required check and does not re-run the verdict.
- RootApproval verification and upload are wired (`admission_cli.py`,
  `verdict.yml`); root signing remains offline/manual and live enforcement still
  has no root-approval required check.
- The live ruleset requires only `test`, `test-311`, and `ledger-integrity`,
  with an `always` bypass (#672 closed without applying the verdict check).

## Gate

- target: `test` + `change-harness/verdict` required; live ruleset currently lacks the verdict/root-approval check and keeps an always bypass (#672 closed without applying)
- adjudicator creates verdict
- merger performs merge
- C0 requires root bypass
- v0.1 is an experimental trusted-verifier preview, not production-safe

## Reviewed target: landing and coverage (ADR 0045)

- Re-gate on the candidate/landing tree, not only the PR head. A `merge_group`
  event must recompute the candidate tree and bind it to the permit; a base
  advance invalidates the permit and requires re-verification.
- The verifier emits coverage (`executed/observed/unobserved`,
  `raw/claimed/verified`) and `incomplete_reasons`. Missing required
  evidence is `incomplete`, never PASS.
- Models may produce review attestations or risk suggestions; they are signed
  inputs. Deterministic code counts quorum, evaluates policy, builds the
  permit, and derives the receipt.
- A decision receipt (DSSE envelope in the target profile; v0.1 detached is legacy) is not merge authority;
  the merger verifies a separate permit and ledger consumption.

The current limits above remain: `merge_group` re-gating is not required, the
decision-receipt producer is not live, and the hidden-test oracle still shares
the interpreter (D-15). Do not claim exact-tree/queue binding until the
LandingPort and re-gating are required.
