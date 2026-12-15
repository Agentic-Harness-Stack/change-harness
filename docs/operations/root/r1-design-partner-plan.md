# R1 design-partner enablement plan

Status: **selected path B**, 2026-12-14. Not executed. This plan does not hold
keys, enable enforcement, or authorize a live merge.

Decision: deploy one R1 design-partner repository. R2/R3/C0 remain target. A C0
drill is included, so the root must be **Standard 2-of-3**, not the legacy solo
1-of-1. See [new deployment root](new-deployment-root.md) and [C0 approval
runbook](c0-approval-runbook.md).

## 1. Scope and roles

In scope:

- one protected repository, R1 **tests-only + docs/non-runtime** changes;
  R1 does not prove author/operator independence, so same-operator/self-review
  remains a recorded residual risk; R2+ stays blocked;
- signed evidence/permit/ledger and one registered reviewer seat;
- 2-of-3 root trustees, root checkpoint/freeze, two C0-scoped seats;
- observe → shadow → enforce rollout, with a freeze/rollback drill.

Out of scope: R2/R3 production routing, public C0 production claims, managed
custody, external conformance.

Roles:

| Role | Owner | Must provide |
|---|---|---|
| Root trustees (3, threshold 2) | Product/root | three separate custody holders, public keys, fingerprints |
| C0-scoped seats (2) | Admission/root | distinct principal/key; independent/security seat must be verified as a different operator/trust domain from author, root, and the other seat; root-signed seat registry |
| R1 reviewer seat | Design partner | registered seat/key, review scope |
| Implementation owner | Engineering | C0Approval v2, lease/fencing, test isolation, ledger key, receipts |
| Operator | Platform | observe/shadow/enforce, rollback, freeze drill |

Root/C0 private keys never enter the repository, CI, or agent context. Delegated
ledger/merger/evidence keys may live in CI/HSM under a documented custody
matrix; they are not root and must be rotatable.

## 2. Phase 0: code readiness

Do not start the ceremony until these are implementation-tested:

- [ ] C0Approval v2: root threshold + two C0-scoped seats, no `c0_delegation`;
- [ ] root-approval schema replaced/versioned; nonce replay store;
- [ ] persistent lease/fencing, takeover deadline, post-forge reconciliation;
- [ ] isolated test result channel + base-controlled test/config inputs;
- [ ] root-pinned ledger key and signed merge-event default;
- [ ] DecisionReceipt/LandingReceipt DSSE wiring;
- [ ] R1 routing + one reviewer seat; candidate-tree permit path;
- [ ] freeze/unfreeze and disable/rollback path (code-level tests with test
  keys; the runtime drill happens after Phase 1).
- [ ] root-signed seat registry for R1 reviewer + C0 seats.

Until these pass, B is a plan, not a live deployment. The implementation
acceptance detail is in
[Phase 0 implementation spec](../../design/verification/phase0-implementation-spec.md).

## 3. Phase 1: Standard 2-of-3 root ceremony

Follow [new deployment root](new-deployment-root.md):

1. name three trustees and separate custody/backups;
2. generate three offline keys on separate machines; never in the repo/agent;
3. collect only public keys/fingerprints; validate distinctness;
4. establish the first 2-of-3 root as a **new deployment root** via the
   ADR 0037 owner-bootstrap/out-of-band establishment path; the old/retired root
   cannot approve it, and this step is not a root-signed C0 approval;
5. after the new root is trusted, replace `root/trustees.yaml`/trust policy and
   all later root changes only through C0Approval v2;
6. publish RootManifest/checkpoint, freeze token, revocation/rotation procedure;
7. record external fingerprint pin, old-root retirement, consumer re-adoption,
   ceremony transcript, digests, custody, restore test.

Exit: three public keys, threshold 2, public root checkpoint, freeze drill ready.

## 4. Phase 2: C0 drill

Use a staging/isolated C0 PR (not the production trust base):

- [ ] C0 without root + two seats is denied;
- [ ] C0 with root threshold + two distinct seats, one verified independent/security trust domain, is allowed and produces permit/ledger/receipt;
- [ ] one-seat/root-only/singleton is denied;
- [ ] freeze stops issuance/consumption; unfreeze + reissue invalidates old permits;
- [ ] wrong tree/evidence, unverified/same-domain seat, stale epoch, replay, and
  C0-C kernel invariant violation are denied and leave incident;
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
- freeze/disable/rollback is one audited sequence, not a hidden flag;
- ruleset evidence: required check, no always/admin bypass, strict/up-to-date,
  merge-queue candidate binding;
- independent security/distributed review is a hard gate before enforce, or a
  root-recorded explicit defer with risk acceptance;
- monitor false allow, false deny, INCOMPLETE, latency, receipt/replay.

Exit: one real R1 landing with a replayable receipt and the full R1 fail-closed
matrix (wrong tree, replay, forged signer, missing registry/signature/content
signer, expiry, quorum shortfall, stale permit, hidden-test deletion). R2/R3
remain target until a separate decision.

## 7. Rollback

- disable the required check and return to evidence-only observe: evidence is
  still collected, but permit issuance/consumption/merge authority is frozen;
- freeze issuance/consumption; preserve ledger/receipts;
- do not delete evidence or rewrite ledger history;
- root-signed unfreeze/reissue only after incident review;
- record the rollback event and its evidence.

## 8. Inputs still required

- R1 repository and protected branch;
- three root trustees and custody/backup confirmation;
- two C0-scoped seat holders plus one R1 reviewer;
- implementation owner for Phase 0;
- independent reviewer (required before enforce; explicit root defer only).

Until these are named, this is a plan, not an execution.
