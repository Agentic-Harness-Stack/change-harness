# Root Limitations in v0.1

Status: current v0.1 limitation; owner-only recovery.

- The reference repository has no active root key.
- Lost-root recovery, genesis, and establishment are deferred/withdrawn in v0.1.
- There is no managed root custody and no automatic recovery path.
- A lost root requires re-onboarding under a new deployment root; do not treat an
  establishment record as authority in v0.1.

See ADR 0037, ADR 0040, and ADR 0042.
