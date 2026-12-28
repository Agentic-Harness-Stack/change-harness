# Phase 0 implementation specification (R1 design partner)

Status: **implementation-ready design spec**, 2026-12-14. This page specifies
the code gates for path B. It does not implement them, hold keys, or authorize
live enforcement.

Related: [R1 plan](../../operations/root/r1-design-partner-plan.md),
[R1 checklist](../../operations/root/r1-execution-checklist.md),
[design contract](../design-contract.md),
[landing authority](../admission/landing-authority.md),
[ledger](../permits/ledger.md),
[formal model](formal/landing-model.md),
[public profile](../../../spec/public/profile.md).

## 1. Exit criteria

Phase 0 is complete only when all workstreams below have passing positive and
negative tests, and the test output is attached to the R1 checklist. No root
ceremony or enforce starts before that.

Implementation owner: `<to be named>`. Reviewer: root/C0 reviewer.

## 2. P0-1 C0Approval v2

> Historical Phase 0 target note: this section describes the `multi-custodian`
> C0Approval target. ADR 0053 (Accepted 2026-12-20) makes `single-owner` the
> current default profile: owner-signed root approval verified by the verdict,
> with no claim of independent multi-party approval. Keep the threshold target
> for `multi-custodian`; do not treat it as the only profile.

Required behavior:

- replace the root-only approval path with a `C0Approval` bundle:
  - root threshold proof;
  - two C0-scoped seat proofs, distinct principal/key, at least one
    independent/security `verified`;
  - candidate tree, policy digest, epoch, C0-path digest, evidence collection/
    summary/provenance digests, nonce, issued/expiry;
- root-only, singleton, one-seat, wrong evidence, wrong tree, stale epoch, and
  replay are denied;
- permit/ledger/receipt bind the same decision/approval digests.

Current code area to verify before editing: `root/c0_approval.py`,
`verification/root_approval.py`, `verification/verify.py`, `policy/roles.py`,
`spec/admission/schemas/root-approval.schema.json`, seat-registry loaders, and
`tests/unit/admission/test_verify_documents_characterization.py`. Bind the seat
registry digest/version/epoch into C0Approval/permit/receipt.

Acceptance tests:

- root threshold + two verified seats → allow;
- root-only, singleton, one-seat, `c0_delegation`, wrong tree, wrong evidence,
  reused nonce → deny;
- C0Approval payload digest recomputation and signature coverage;
- no policy path can lower C0 to a single root key.

## 3. P0-2 remove `c0_delegation`

Required behavior:

- no policy profile, role map, or verifier branch may delegate C0 to a standing
  grant or a single signer;
- R3 grants remain scoped to R3 only; C0 always takes P0-1.

Acceptance tests:

- a policy with `c0_delegation` is rejected at load;
- a C0 PR remains denied even with an R3 grant;
- R3 grant still works for R3 within scope/epoch.

## 4. P0-3 lease/fencing and post-forge reconciliation

Required behavior:

- `LEASE_ACQUIRED` is the pre-merge authorization gate; it checks permit,
  candidate, root/ledger checkpoint, freeze, evidence/expiry, seat registry;
- `CONSUMED` is written only after forge confirmation or reconciliation;
- takeover only after `lease_deadline`, with `attempt+1` and a higher fence;
- same owner/attempt/fence is idempotent; stale/foreign fence and completed
  permit replay are denied;
- post-merge tree mismatch is `INCIDENT`/`REVERT_PENDING`, not `FAILED`.

Acceptance tests:

- model traces from `tests/formal/test_landing_model.py` mirrored in runtime;
- crash before lease, after lease, after landing, after consumption;
- takeover before/after deadline; stale fence; double consume;
- host/forge fencing failure records weaker coverage, not exact-tree success.

## 5. P0-4 isolated test result/profile

Required behavior:

- verifier test result channel is outside candidate-controlled code;
- required test inputs/config are base-controlled/hidden or digest-pinned;
- candidate changes to `conftest.py`, `sitecustomize.py`, `.pth`, pytest config,
  or startup hooks invalidate the required test or escalate C0-C;
- R1 pilot scope is tests-only + docs/non-runtime; ordinary test/fixture edits
  remain R1 but invalidate the required hidden/base oracle; startup hooks/config
  that can alter the result are C0-C.

Acceptance tests:

- candidate `sitecustomize.py`/`conftest.py` cannot turn a failing test green;
- candidate cannot rewrite the result file/exit status;
- hidden/base test corpus remains authoritative;
- `claimed` test evidence never satisfies a required type.

## 6. P0-5 root-pinned ledger key and default event signing

Required behavior:

- ledger event signatures verify against a root-pinned public key, not only a
  shape check;
- merged events are signed by default once the key is configured; partial key
  configuration refuses;
- unsigned legacy events are readable but non-authoritative when trusted keys
  are configured;
- ledger checkpoint seq+digest and root anchor are verified.

Acceptance tests:

- signed event passes; tampered/unsigned event fails with trusted keys;
- key rotation/revocation invalidates old event signatures according to policy;
- checkpoint anchor/truncation tests; no same-seq fork.

## 7. P0-6 receipt wiring

Required behavior:

- DecisionReceipt is issued after adjudication and before permit; permit binds
  `decision_receipt_digest`;
- LandingReceipt is post-landing and binds decision/permit/landed tree/members/
  consumption/ledger checkpoint;
- both are DSSE envelopes in the target profile; v0.1 detached is legacy;
- missing receipt is not success; `RECEIPT_PENDING` is visible.

Acceptance tests:

- decision/landing fixture validation against `spec/public/schemas/`;
- missing decision receipt → no permit;
- missing landing receipt → `RECEIPT_PENDING`;
- replay/tamper of either receipt fails.

## 8. P0-7 R1 routing and candidate tree

Required behavior:

- R1 pilot selects one registered reviewer seat and tests-only/docs scope;
  same-operator/self-review residual risk is recorded;
- R2+ remains blocked until author/operator exclusion and role quorum exist;
- v0.2 candidate tree is used for R1; v0.1 head-tree result is not accepted for
  new R1 permits;
- permit TTL covers freshness + queue; reissue is atomic and unchanged-subject.

Acceptance tests:

- R1 positive landing with candidate tree;
- R1 missing seat/evidence denied;
- head-tree result/forged candidate denied;
- expired/freshness reissue and SUPERSEDED path;
- R2+ still denied by policy in this phase.

## 9. Phase 0 verification commands

Minimum:

```
PYTHONPATH=src:services/control-plane python3.12 -m unittest \
  tests.unit.admission.test_ledger \
  tests.unit.admission.test_permit \
  tests.integration.cli.test_ledger_cli \
  tests.contract.schemas.test_schemas \
  tests.contract.schemas.test_public_schemas \
  tests.contract.schemas.test_public_bundle_fixtures \
  tests.contract.schemas.test_public_negative_fixtures \
  tests.formal.test_landing_model -q
```

Plus the implementation owner's new negative tests for P0-1..P0-7.

## 10. Non-goals

- R2/R3 production routing;
- public C0 production claims;
- managed custody/HSM operations;
- external conformance/benchmark;
- root key generation or live enforce.

## 11. Handoff

Attach to the R1 checklist:

- commit SHA and test transcript;
- each P0 item's positive/negative evidence;
- known residual risks;
- rollback/freeze drill result.

Until then, path B remains a plan.
