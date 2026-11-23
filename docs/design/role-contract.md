# Role Contract

## Purpose

Change Harness governs **which roles process a change and what evidence they must produce**. It does not use submitter identity or submitter quality as the admission decision. A human, agent, or service may submit a change; failed evidence or review is returned to the author for revision.

## Actors

| Role | Authority | Must not |
|---|---|---|
| Author / submitter | push a branch, respond to feedback | approve or merge their own change |
| Reviewer | produce a head-bound signed attestation | review own change or own fix |
| Fixer | push a fix branch | review own fix |
| Verifier | run trusted tests and recompute evidence | approve or merge |
| Adjudicator | publish the verdict check | merge |
| Merger | merge only a consumed permit + PASS report | create a verdict |
| Root | policy, keys, revocation, freeze, C0 approval | become a per-PR reviewer |

## Risk routing

| Risk | Reviewers | Additional authority |
|---|---|---|
| R0 | 0 | verifier + adjudicator + merger |
| R1 | 1 independent reviewer | verifier + adjudicator + merger |
| R2 | 2 independent reviewers | verifier + adjudicator + merger |
| R3 | 2 independent reviewers | root authority via signed standing grant; per-change root only for C0-critical |
| C0 | 0 | root approval; never auto-merge |

Reviewers must be distinct from the author and fixer, and must differ in vendor, model family, framework, and context. Attestations bind repository, change id, base/head, policy, and expiry. The authority set is hashed into the permit.

## Feedback loop

When evidence or review fails, the gate reports reasons on the PR check/comment for the author. The author or fixer updates the branch; stale evidence is invalidated by head/tree binding. There is no identity-based quality gate for the submitter.

## Current implementation

- Implemented: verifier, adjudicator, separate merger identity, main-run OIDC, keyless trusted tests, default-C0/R0-only policy.
- Primitive only: `ForgePort`, attestation/quorum, reviewer routing (being added).
- Not yet wired: reviewer attestations into the gate, fixer seat, RootApproval, structured/hidden tests, provider-neutral permit fields.
- Blocking P0: repo-scoped Actions secrets must move to a protected environment or external signer before untrusted collaborators/agents can run PR workflows safely.

## Invariants

1. The submitter is not the admission authority.
2. No role may approve and merge the same change.
3. Reviewer independence is a machine-checked tuple, not a label.
4. A permit binds the exact base/head/tree/evidence/policy and is consumed before merge.
5. Missing, stale, or ambiguous evidence fails closed.
6. Core role routing must not depend on GitHub-specific identifiers.
