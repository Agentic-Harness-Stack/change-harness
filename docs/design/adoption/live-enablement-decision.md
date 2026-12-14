# Live enablement decision

Status: **decision recorded: B**, 2026-12-14. This authorizes planning a single
R1 design-partner deployment; it does not authorize live enforcement, a root
ceremony, or an external claim. Execution follows
[the R1 plan](../../operations/root/r1-design-partner-plan.md).

Related: [design contract](../design-contract.md),
[adoption experience](adoption-experience.md),
[external review packet](../research/external-review-packet.md),
[public profile](../../../spec/public/profile.md),
[assurance plan](../research/design-assurance-plan.md).

## 1. Current state

- Design contract, public v1 draft schemas, R2 fixtures, bounded formal model,
  and external review packet are merged.
- Live ceiling remains R0-preview; R1+ routing, C0Approval v2, persistent
  lease/fencing, test isolation, and root-pinned ledger key are not live.
- No independent external review, external producer/consumer, benchmark, or
  neutral-home decision.

## 2. Options

### A. Stay design-only

- Keep target-only labels; no root/live work.
- Lowest risk; no new operational evidence.

### B. Design-partner R1 (recommended next)

Prerequisites:

1. code: C0Approval v2/root approval schema, persistent lease/fencing,
   test/config isolation, root-pinned ledger key, receipt wiring;
2. root: ceremony, offline root holder, freeze/reissue drill, C0 drill;
3. evidence: one real R1 repo with a protected branch, signed evidence, and
   one registered reviewer seat;
4. review: independent security/distributed review of the target contract;
5. rollback: freeze/disable path and a post-landing reconcile drill.

Scope: R1 only; R2/R3/C0 remain target. Success: one real landing with a
replayable receipt and a blocked adversarial case.

### C. Full R1-R3/C0 live

Adds C0 seat registry, verified independence, R3 review candidate binding,
C0 nonce replay store, and a managed/HSM custody decision. Higher assurance and
higher operational cost; not recommended before B.

### D. External proof first

Commission independent review, an external producer/consumer, and a benchmark
before enabling any live path. Best evidence, slowest; can run in parallel with
B once the reviewer/partner exists.

## 3. Recommendation

**B after the code blockers and an independent review; D in parallel.**
Design is complete enough to implement, but not enough to claim live authority.
R1 is the smallest real deployment that produces evidence without weakening
R2/R3/C0 semantics.

## 4. Decisions required

| Decision | Owner | Evidence |
|---|---|---|
| Live scope (A/B/C/D) | Product/root | recorded decision + date |
| Root holder/ceremony and freeze drill | Root | ceremony transcript/digest, drill result |
| External reviewer/partner | Product | named reviewer/partner or explicit defer |
| Neutral namespace (D6) | Standards/root | venue decision or temporary ID |
| Enable/disable and rollback | Operations | runbook/drill |

Until these are recorded, this page is a brief, not an authorization.
