# R1 design-partner enablement plan

Status: **selected path B**, 2026-12-14. Not executed. This plan does not hold
keys, enable enforcement, or authorize a live merge.

Decision: deploy one R1 design-partner repository. R2/R3/C0 remain target. A C0
drill is included, so the root must be **Standard 2-of-3**, not the legacy solo
1-of-1. See [new deployment root](new-deployment-root.md) and [C0 approval
runbook](c0-approval-runbook.md).

## 1. Scope and roles

In scope:

- one protected repository, R1 changes only;
- signed evidence/permit/ledger and one registered reviewer seat;
- 2-of-3 root trustees, root checkpoint/freeze, two C0-scoped seats;
- observe → shadow → enforce rollout, with a freeze/rollback drill.

Out of scope: R2/R3 production routing, public C0 production claims, managed
custody, external conformance.

Roles:

| Role | Owner | Must provide |
|---|---|---|
| Root trustees (3, threshold 2) | Product/root | three separate custody holders, public keys, fingerprints |
| C0-scoped seats (2) | Admission/root | distinct principal/key, one verified independent/security |
| R1 reviewer seat | Design partner | registered seat/key, review scope |
| Implementation owner | Engineering | C0Approval v2, lease/fencing, test isolation, ledger key, receipts |
| Operator | Platform | observe/shadow/enforce, rollback, freeze drill |

No private key enters the repository, CI, or agent context.

## 2. Phase 0: code readiness

Do not start the ceremony until these are implementation-tested:

- [ ] C0Approval v2: root threshold + two C0-scoped seats, no `c0_delegation`;
- [ ] root-approval schema replaced/versioned; nonce replay store;
- [ ] persistent lease/fencing, takeover deadline, post-forge reconciliation;
- [ ] isolated test result channel + base-controlled test/config inputs;
- [ ] root-pinned ledger key and signed merge-event default;
- [ ] DecisionReceipt/LandingReceipt DSSE wiring;
- [ ] R1 routing + one reviewer seat; candidate-tree permit path;
- [ ] freeze/unfreeze and disable/rollback path.

Until these pass, B is a plan, not a live deployment. The implementation
acceptance detail is in
[Phase 0 implementation spec](../../design/verification/phase0-implementation-spec.md).

## 3. Phase 1: Standard 2-of-3 root ceremony

Follow [new deployment root](new-deployment-root.md):

1. name three trustees and separate custody/backups;
2. generate three offline keys on separate machines; never in the repo/agent;
3. collect only public keys/fingerprints; validate distinctness;
4. replace `root/trustees.yaml` in one C0 change after independent verification;
5. publish RootManifest/checkpoint, freeze token, revocation/rotation procedure;
6. record ceremony transcript, digests, custody, restore test.

Exit: three public keys, threshold 2, public root checkpoint, freeze drill ready.

## 4. Phase 2: C0 drill

Use a staging/isolated C0 PR (not the production trust base):

- [ ] C0 without root + two seats is denied;
- [ ] C0 with root threshold + two distinct seats is allowed and produces permit/ledger/receipt;
- [ ] one-seat/root-only/singleton is denied;
- [ ] freeze stops issuance/consumption; unfreeze + reissue invalidates old permits;
- [ ] wrong tree/replay/stale epoch is denied and leaves incident;
- [ ] receipt is generated and replayable; rollback path works.

Exit: signed drill transcript and a written P0/P1 result. No C0 production claim.

## 5. Phase 3: R1 observe/shadow

- install the check as non-required; never publish success as authority;
- run evidence/permit/ledger in shadow for a fixed window;
- record false allow/deny candidates, INCOMPLETE reasons, latency;
- verify reviewer seat and evidence producers are real;
- run a freeze/disable drill with no merge impact.

Exit: shadow report and go/no-go.

## 6. Phase 4: R1 enforce

- require `change-harness/verdict` on the protected branch;
- R1 permit + candidate tree + signed evidence + one registered seat;
- merge without a valid permit is blocked;
- freeze/disable/rollback is one action and audited;
- monitor false deny, INCOMPLETE, latency, receipt/replay.

Exit: one real R1 landing with a replayable receipt and one blocked adversarial
case. R2/R3 remain target until a separate decision.

## 7. Rollback

- disable the required check and return to observe/shadow;
- freeze issuance/consumption; preserve ledger/receipts;
- do not delete evidence or rewrite ledger history;
- root-signed unfreeze/reissue only after incident review;
- record the rollback event and its evidence.

## 8. Inputs still required

- R1 repository and protected branch;
- three root trustees and custody/backup confirmation;
- two C0-scoped seat holders plus one R1 reviewer;
- implementation owner for Phase 0;
- optional external reviewer (can run in parallel).

Until these are named, this is a plan, not an execution.
