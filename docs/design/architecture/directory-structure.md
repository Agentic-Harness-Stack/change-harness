# Directory structure and migration plan (historical)

> **Historical migration plan, 2026-12-09.** It is not a current layout contract
> and does not authorize further moves. The current tree and
> [repository-layout.md](repository-layout.md) are authoritative. ADR 0039 is
> accepted for the **current experimental domain layout** (owner-ratified
> 2026-12-11); completed domain/test/service moves are ratified, while further
> moves need a new ADR.

## Current state

- `src/change_harness` has domain packages for policy, evidence, root,
  verification, custody, hosts, review, and cli; flat module paths are
  compatibility shims.
- `tests/` has unit, contract, e2e, workflows, package, and integration tiers;
  service tests live under `services/control-plane/tests`.
- `services/control-plane` is a separate experimental service target, with
  signer/publisher/merger boundaries and a Remote UI target.
- `scripts/` and `tools/` are split by authority: operator/authority tools live
  in `scripts/ops`, while `tools/` is the read-only dev/evidence surface.
- `establishments/` has been removed from the reference tree.
- Intentional exceptions remain: `root/*.example.*` stay in `root/` for v0.1,
  `examples/root` is deferred, and `report.py`, `admission_cli.py`, and
  `resources.py` stay top-level because they are part of the pinned trusted
  closure or shared runtime resolver.

The module-level candidate map and its rationale are in
[source-layout.md](source-layout.md). The current top-level contract is in
[repository-layout.md](repository-layout.md).

## Historical intent

This page previously described a no-move v0.1 tree and a later migration. The
owner-authorized slices landed after that snapshot. Keep this page as the
historical rationale only; do not use its old counts, phase ordering, or
“no directory moves” statements as current instructions.
