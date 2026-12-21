# Root Limitations in v0.1

Status: current v0.1 limitation; owner-only recovery.

- The reference repository has no active root key.
- Lost-root recovery, genesis, and establishment are deferred/withdrawn in v0.1.
- There is no managed root custody and no automatic recovery path.
- A lost root requires re-onboarding under a new deployment root; do not treat an
  establishment record as authority in v0.1.
- No establishment or pin-line record is audited in v0.1. The former LegacyPilot
  records were removed and the audited sets are empty; the rescue code remains
  shipped but is quarantined, not an accepted authority path.

Owner selected path B: the old root is retired and a new 2-of-3 deployment root
is pending; see [new-deployment-root.md](new-deployment-root.md).
Run `PYTHONPATH=src python3 tests/contract/authority/root_state_audit.py` for
the current public-artifact audit. See ADR 0037, ADR 0040, ADR 0042, and the canonical
[root continuity design](../../design/authority/root-continuity.md): a lost root
is a new deployment root, not a silent recovery.
