# Root continuity, loss, rotation, and re-adoption

Status: **accepted target design**, 2026-12-13. This is the canonical design for
root lifecycle and re-adoption. It consolidates the root model from
[ADR 0046](../../adr/0046-root-lifecycle.md), the external-establishment concept
from ADR 0033, and the no-root bootstrap limitation in ADR 0037.

It is not a live-root claim. Deployment root custody and bootstrap status are
tracked operationally; this page defines the continuity, rotation, revocation,
and re-adoption requirements, including the ADR 0053 `single-owner` profile and
the optional `multi-custodian` threshold profile.

## 1. First principle

A root is not a user and not a repository secret. It is the deployment's
**sovereignty anchor**. Losing it does not create a recovery shortcut; it
creates a continuity question:

> Can the new root prove it is the successor of the old trust domain?

If the old root threshold cannot sign, the answer is **no**. A new root is then a
**new deployment root**, not a recovered old root. Repository review cannot turn
that "no" into a cryptographic "yes".

## 2. States

| State | Meaning | Allowed transition |
|---|---|---|
| `never-held` | The deployment never had a usable root | Genesis as a **new deployment** (ADR 0029); no recovery claim |
| `active` | A pinned RootManifest/checkpoint has a live threshold | Normal rotation with old+new thresholds |
| `rotation-pending` | N+1 manifest is pre-published | Activate at `activation_epoch`, drain old permits, revoke removed keys |
| `lost` | The old private threshold is unavailable | External establishment as a **new deployment root**; old identity retired |
| `compromised` | The old threshold may be captured | Freeze/revoke, incident; rotate to clean keys with external record; invalidate old approvals |
| `retired` | The deployment root is intentionally closed | No new permits; archive evidence; new deployment needs new root |

No transition may silently reuse the old deployment fingerprint after the old
threshold is unavailable or compromised.

## 3. Decision matrix

| Situation | Required path | Continuity? | Consumer action |
|---|---|---|---|
| Planned key change; old threshold available | Two-sided rotation: old threshold signs N+1, new threshold signs N+1 | Yes | Pin N+1 fingerprint out-of-band; no re-onboarding |
| Successor committed before loss | Activate successor with old threshold + external establishment digest | Yes, only with external anchor | Pin successor; re-adopt only if root identity changes |
| Key lost, known last use, no old signature | External establishment record + new deployment root | **No**; old deployment retired | Explicit re-adoption + new fingerprint pin |
| Key lost, ledger cannot prove non-use | New deployment root + external record + incident review | **No**; residual risk stated | Explicit re-adoption |
| Never held a root | Genesis/new deployment | **No** prior identity | First adoption |
| Root compromised | Freeze, revoke, incident, new clean root with external record | **No** guarantee old approvals were not forged | Re-adopt; re-verify in-flight work |
| 1-of-1 root lost | New deployment root; 1-of-1 cannot recover `multi-custodian` C0 | **No** | Re-adopt; upgrade to Standard for `multi-custodian` C0 |

## 4. Invariants

1. **Root identity is deployment + root fingerprint.** A fingerprint change is
   a new trust identity unless old-threshold continuity or an external
   establishment record proves succession.
2. **A new root cannot self-authorize.** A root change requires the old root
   threshold, a pre-committed successor, or an external establishment record.
   A repository owner merging a new `root/` file is not a cryptographic proof.
3. **C0 requires at least Standard.** Basic 1-of-1 is pilot-only and may not
   process C0-critical. Standard is 2-of-3 root; Regulated is 3-of-5 root with
   separated custody.
4. **Rotation is two-sided.** Old and new thresholds are checked separately over
   the same N+1 payload; a signature from one side never substitutes for the
   other.
5. **Root fingerprint is pinned out-of-band.** Release metadata, consumer
   config, signed bundles or a transparency anchor pin the expected fingerprint.
   A repository-contained `root/trust-policy.json` is not an external anchor.
6. **Consumers fail closed on root change.** A fingerprint change requires an
   explicit `adopt-root`/re-onboarding operation; no automatic trust rollover.
7. **C0 approval is profile-selected (ADR 0053).** `single-owner` uses
   per-change owner-signed root approval verified by the verdict and claims no
   independent multi-party approval; `multi-custodian` uses per-change root +
   two C0-scoped seats (one verified independent/security) and requires real
   independent custody. There is no C0 standing grant. Root lifecycle changes
   are C0-C.
8. **External establishment is outside the admitted change.** The record cannot
   be written by the PR it authorizes; the reviewer verifies the old known use,
   the new fingerprint, the one-installation boundary and the residual risk.
9. **Compromise is not loss.** If the old threshold may be captured, do not
   "recover" by patching it with a key signed only by the compromised threshold;
   freeze, rotate to clean keys and record an incident.
10. **Transparency and revocation.** Root changes publish a transcript,
    fingerprint, incident/rotation record and revocation state; old approvals
    are invalid after epoch bump.
11. **1-of-1 is never "verified separation."** It may be used for R0/pilot, and
    for the explicit `single-owner` C0 profile under ADR 0053 with a recorded
    risk acceptance; it must never back a `multi-custodian` or Regulated claim.
12. **No silent new root.** A new root must be a new deployment or a proven
    successor; there is no "just generate a new key and continue" path.

## 5. External establishment record

For a lost-key path, the design accepts an external record with:

- deployment id, outgoing and incoming fingerprints;
- the outgoing key's `known_use` and evidence that no later C0 use exists;
- the one-installation-commit boundary (if applicable);
- the new root proof-of-possession and acceptance;
- the operators/administrators and their roles;
- the incident/reason and residual-risk statement;
- a verifier output plus the reviewer's out-of-band fingerprint confirmation.

The record is reviewed by the **same set as a root change**. The record's
presence does not prove the reason is true; it makes the residual risk explicit.
A record that cannot name the old known use is a genesis/new-deployment claim.

## 6. Consumer re-adoption

Consumers must:

1. pin the expected root fingerprint in their own config/release metadata;
2. verify the presented root manifest against that pin;
3. fail closed on any fingerprint/epoch/checkpoint mismatch;
4. require an explicit re-adoption command or config change to accept a new
   deployment root;
5. re-verify in-flight permits/approvals after a rotation/establishment epoch;
6. never accept a new root from the same change being admitted.

## 7. Current state (2026-12-13)

**Owner decision:** path B — the old 1-of-1 root is retired; a new deployment
root (Standard 2-of-3) will replace it. No continuity of the old fingerprint is
claimed; consumers must re-adopt. The new root has not been provisioned.


The read-only audit reports the current facts without reading private keys:

```bash
PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py
```

Current output: `state=historical-root-no-active-signer`, fingerprint
`c6:6f:...:a3:75`, profile solo/1-of-1, authority `R0-only-preview`/`R0`,
`c0.lock=false`, external anchor false, signer unavailable. This is the
bootstrap state, not a live root.


- Live root custody, owner approval artifacts, protection evidence, and any
  bootstrap exception are tracked in `docs/program-status.md` and the C0
  approval runbook, not inferred from this target design.
- The reference deployment does not claim independent `multi-custodian`
  threshold root custody merely because code supports rotation/approval paths;
  ADR 0053 profile selection and operational evidence govern live claims.

## 8. Migration plan

1. Decide the target profile: Basic pilot, `single-owner` C0 (explicit
   risk-accepted owner approval, no separation claim), or `multi-custodian`
   Standard/Regulated. `multi-custodian` C0 production requires at least
   Standard.
2. Recover the old private threshold or declare a new deployment root. Do not
   reuse the old fingerprint after loss.
3. Publish an out-of-band fingerprint anchor and consumer re-adoption path.
4. Accept ADR 0046 and this continuity design; ADR 0037 bootstrap remains until
   root approval is exercised.
5. Implement RootManifest/RootCheckpoint, two-sided rotation, successor,
   establishment, revocation/freeze and epoch drain.
6. Add the external establishment record and consumer fail-closed tests.
7. Run root ceremony, rotation drill, lost-key drill and compromise drill.
8. Only then claim live C0 root continuity.

## 9. Acceptance

- A same-deployment rotation without old+new thresholds fails.
- A lost-key path without an external establishment record fails.
- A new root cannot be accepted by the repository alone; consumer fingerprint
  mismatch fails closed.
- 1-of-1 cannot process `multi-custodian` C0; that profile requires Standard or
  Regulated. The `single-owner` C0 profile is explicit risk-accepted owner
  approval and makes no separation claim.
- Compromise freezes, revokes and invalidates old approvals; it does not
  "recover" by signing with a compromised threshold.
- Root fingerprint is pinned outside the repository and re-adoption is explicit.
- All root changes are C0-C; approval follows the selected profile
  (`single-owner` owner-signed root approval, or `multi-custodian` root + two
  C0-scoped seats with one verified independent/security seat).
- Drills produce transcripts and negative-test evidence.

## 10. Relationship to existing ADRs

- ADR 0046 is the RootManifest/lifecycle technical design; this page is the
  continuity/security decision layer.
- ADR 0033 is the external establishment record concept; its code is deferred
  and quarantined, not an accepted v0.1 authority path.
- ADR 0028/0029 are historical recovery/genesis designs; they remain deferred
  and must not be used as a silent re-root path.
- ADR 0037 is a time-boxed bootstrap exception, not a recovery design.
