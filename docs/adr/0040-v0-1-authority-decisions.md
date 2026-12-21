# ADR 0040: v0.1 authority decisions — minimal C0, no-root preview, current layout, experimental control plane

> **Canonical C0 definition (2026-12-11):**
> [c0-definition.md](../design/authority/c0-definition.md) is normative. Q1's
> three-pattern self-policy remains the current implementation; the canonical
> target is the C0-Critical/C0-Scoped split with root-signed manifests and
> quorum-bounded policy/schema updates.


- Status: Accepted (owner direction), 2026-12-09; **Current** v0.1 authority.
  Amended by ADR 0041 and ADR 0042 for the final-state target. The no-root
  preview and control-plane quarantine remain current until cutover. **Amended
  2026-12-11:** the owner-ratified current experimental domain layout replaces
  the 2026-12-09 flat-tree/no-move snapshot; see the amendment below.
- Related: ADR 0001, 0002, 0004, 0005, 0007, 0010, 0013, 0016, 0018, 0019,
  0020, 0022, 0024, 0027, 0028, 0029, 0030, 0031, 0032, 0033, 0034, 0035,
  0036, 0037; Phase 0 index PR #693; ADR 0038/0039 accepted via #689/#692.
- Implementation note (2026-12-10, owner direction): the v0.1.0.dev0 release may
  publish the target service artifacts as **experimental**. This does not
  promote ADR 0041-0044 to current, does not make the service production-ready,
  and does not satisfy the ADR 0043 §6.3 gates. The no-root preview and
  control-plane quarantine remain current until an explicit cutover.

## Context

Five expert roles reviewed the ADR corpus and then voted on the v0.1 authority,
root, layout, and control-plane questions. The evidence is decisive:

- The reference repository has **no active root private key**; `main` does not
  require the verdict/root-approval check (#672); ADR 0037 records the owner
  bootstrap.
- ADR 0036's three-pattern C0 is correct in classification, but `default_risk:
  C0` and ~165 pins make the effective approval surface larger than three
  globs; pinned files are integrity inputs, and a pin move is C0 only through
  `root/gates.lock`.
- The root corpus contains 0007 (“live root”), 0010 (managed custody), 0028/
  0029/0031/0033/0034 (recovery/genesis/establishment/pin), and 0035 (“no
  consumer name”), which conflict with each other and with the rootless
  reference.
- At the 2026-12-09 snapshot, the tree had 56 flat `src` modules and 238 tests;
  ADR 0001 is a target sketch; ADR 0039 is a candidate framework, not a move
  authorization. The real SCC was `{ledger, policy, root_approval, verify}`.
  These are snapshot facts, not current counts.
- `services/control-plane` has 18 files including auth, tenants, credentials,
  audit, webhooks, and App clients; it has no accepted ADR and is not a gate
  dependency. ADR 0038 is Proposed in PR #689.

## Implementation status (2026-12-11)

- Domain/test/service moves landed as owner-authorized work and are ratified as
  the current experimental domain layout. The 2026-12-09 flat-tree "no moves"
  snapshot is historical; ADR 0001 remains the long-term target sketch and ADR
  0039 is the accepted framework for the experimental layout.
- The control plane was a 53-file experimental package at the v0.1.0.dev0
  checkpoint (58 tracked files at the 2026-12-11 checkpoint), not an 18-file
  unshipped skeleton.
- `services/**` and `deploy/**` are explicit R3; `templates/**` and `examples/**`
  are explicit R2; services/templates are no longer in the pin set (2026-12-11).
- `0024` is amended by `0026` (formerly `0024-rev-1`); the alias/renumber is
  applied. D8.3/D8.4 remain open.

## Amendment 2026-12-11 — current experimental domain layout

Owner direction: ratify the already-landed, owner-authorized domain/test/service
moves as the **current experimental domain layout**. This amendment supersedes
Q3's `current flat tree` and `no directory moves` snapshot only; Q3's other
points remain: ADR 0001 is not a repository-layout authority, ADR 0032 is a
consumer-root layout decision, and the flat-tree snapshot is historical.

- ADR 0001 remains the long-term target sketch.
- ADR 0039 is Accepted as the framework for the current experimental layout;
  its 56-module/238-test map remains non-normative.
- No further directory moves are authorized without a new ADR and the required
  C0/pin/install evidence.

## Decision

### Q1 — C0 model (A)

In the current self-policy, C0 classification is exactly `root/**`, `spec/**`,
and `.github/workflows/**`; the canonical target is the C0-C/C0-S split in
[c0-definition.md](../design/authority/c0-definition.md). `default_risk: C0` remains the fail-closed backstop for
unknown paths. Known non-C0 top-level paths (`services/`, `adapters/`,
`deploy/`, `establishments/`, `examples/`, and similar) must be explicitly
classified R2/R3 rather than relying on the backstop. Pinned files are R2;
a pin move is C0 **only because** it moves `root/gates.lock`. Root approval for
C0 must become a required check (#672). No injectable approval result or
permissive `LedgerPort`; approval and ledger checks stay in pinned verification.

### Q2 — Root lifecycle (A, with the red-team delete option)

v0.1 is an explicit **no-root preview**:

- ADR 0037 is a time-boxed owner exception with a review date; it does not claim
  the root-approval path was exercised.
- ADR 0013 is Accepted but **unexercised** in this repository.
- ADR 0007 is qualified: the reference repo has no active root; consumer
  deployments ship their own root.
- ADR 0010, 0028, 0029, 0031, 0033, 0034 are **deferred/withdrawn**; their
  shipped code and tests are **not** an accepted v0.1 authority claim. The code
  must be quarantined (no release, no root claim) or deleted; the red team
  prefers deletion.
- ADR 0035 is **rejected as written**: `root/apps.yaml` and `establishments/`
  name LegacyPilot/doc-harness; the no-consumer-name claim is false today.
- One “v0.1 root limitations” record: lost root is unrecoverable; no managed
  custody; no recovery/genesis/establishment in v0.1.

### Q3 — Repository layout (A)

> **Superseded 2026-12-11 for the tree snapshot only.** The owner-ratified
> current experimental domain layout replaces this flat-tree/no-move statement;
> see the amendment above. The rest of Q3 remains: ADR 0001 is not a
> repository-layout authority, and ADR 0032 is consumer-root only.

The 2026-12-09 decision was that the flat tree was authoritative for v0.1 and
that no directory moves were authorized at that time. ADR 0001 is amended to
“target sketch; no move authorization”; at that time ADR 0039 was limited to
**Slice 0** (canonical extraction, SCC/import test, test/package prerequisites)
plus a candidate framework. The 56-module/238-test map is non-normative. ADR 0032
is a consumer-root layout decision, not a repository-layout authority.

### Q4 — Control plane (A, with the red-team delete option)

`services/control-plane` is **quarantined experimental**: not a gate dependency, not in
the gate/admission import closure, no package/Docker release, no multi-tenant or
remote-UI claim. ADR 0038 must be corrected to the actual 18-file/auth/tenant
scope. Add an import/CI test proving the gate does not import the service. The
red team's position is to **delete** the service and dependent templates for
v0.1; that remains an owner choice.

### Q5 — Status sweep

- 0012 Superseded; 0005/0013/0002/0007 Accepted with the qualifications above.
- 0016 **Rejected** (premise false; ADR 0018 adopted the partition invariant).
- 0019 **Superseded** by ADR 0036/0040.
- 0020/0027/0030 **Accepted** (shipped).
- 0022 **Accepted — not applied (#672)**.
- 0010 **Withdrawn**; 0028/0029/0031/0033/0034 **Deferred**; 0035 **Rejected**;
  0032 **Deferred** (consumer-root only); 0018 **Deferred**.
- 0024 remains Accepted; 0024-rev-1 is its amendment and was renumbered to 0026
  on 2026-12-11; no duplicate 0024 in the effective index. D8.3/D8.4 remain open.
- 0038 Experimental; 0039 Slice 0 only; 0036/0037 Accepted with the amendments
  above.

## Dissent and owner-only items

- The red team voted C for Q2 and Q4: **delete** the rescue/establishment code
  and control plane rather than defer/quarantine; otherwise “deferred” code is
  an unowned feature.
- #672 is the hard precondition: without a required verdict/root-approval check,
  every C0/no-root/quarantine claim is advisory.
- Owner-only: accept/withdraw/reject the affected ADRs, provision a root key or
  set the 0037 expiry, fix the ruleset/#672, and decide whether to delete the
  control plane and rescue code.

## Consequences

- v0.1 is honestly described as an offline gate/R0 preview, not a root-backed
  or control-plane product.
- The current experimental domain layout and tests remain the implementation;
  Slice 0 remains normative, and no further layout move is authorized without a
  new ADR.
- The ADR corpus gets one effective authority decision, while historical ADRs
  remain as context with explicit qualifiers.
- The status index (status.json/README) records decision state separately from
  implementation evidence.

## Follow-ups

1. #672: require the verdict/root-approval check; stop treating C0 as advisory.
2. Slice 0: canonical extraction and SCC/import test. The later owner-authorized
   domain/test/service moves are ratified as the current experimental layout;
   no further moves without a new ADR.
3. Control plane: quarantine or delete; correct ADR 0038 to actual scope.
4. Rescue code: quarantine/delete ADR 0028/0029/0031/0033/0034 code; add the
   v0.1 root-limitations record.
5. Status sweep: apply the Q5 statuses to the ADR bodies/index; resolve 0024.
