# Architecture Decision Records

- [ADR 0001: Target layout and C0 migration](0001-layout.md)
- [ADR 0002: Agent-native authority for R0-R3](0002-agent-native-authority.md)
- [ADR 0003: Reuse proven primitives and standards](0003-reuse-proven-primitives.md)
- [ADR 0004: C0 minimization to gate, root, and security boundaries](0004-c0-minimization.md)

ADR status is authoritative only when the implementation and truth documents agree with it.

- [ADR 0005: Human-minimal operating policy](0005-human-minimal-operating-policy.md) (Proposed)

- [ADR 0006: Local agent trust boundary](0006-local-agent-trust-boundary.md)

- [ADR 0007: The root of trust belongs to each deployment](0007-root-is-per-deployment.md)

- [ADR 0008: gh-aw agent execution adoption](0008-gh-aw-agent-execution-adoption.md)

- [ADR 0009: Author-agnostic admission and reviewer-only independence](0009-author-agnostic-admission.md) (Proposed)

- [ADR 0010: Managed root custody and reviewer connectors](0010-managed-root-and-reviewer-connectors.md) (Proposed)

- [ADR 0011: Third-party integrations are adapters and a registry](0011-third-party-integrations.md)

- [ADR 0012: The CLI is C0 only where it carries gate authority](0012-cli-c0-boundary.md) (Proposed)

- [ADR 0013: The C0 approval path](0013-c0-change-approval-path.md) (Proposed)

- [ADR 0014: The consumer owns its risk policy](0014-consumer-risk-policy-ownership.md) (Proposed)

- [ADR 0016: Structural skips are classified out of the zero-skip rule](0016-structural-skips-are-not-failures.md) (Proposed)

- [ADR 0023: Live-root placeholder scope](0023-live-root-placeholder-scope.md) (Accepted)

- [ADR 0024: A phase the gate cannot run must be declared externally satisfied](0024-verdict-phase-supply-is-explicit.md) (Accepted — implemented by #556/#557/#558)
- [ADR 0024-rev-1: `static`/`docs` supply, the D8.6 R0 exception, and why `ci / test` is the right delegate](0024-rev-1-static-supply.md) (Accepted as an amendment — partially implemented; D8.2/D8.3/D8.4/D8.6 did not ship; see the ADR's "Verification against 413b09e")
- [ADR 0027: The evidence tree takes the head's pinned files and the head's lock](0027-evidence-tree-follows-pins.md) (Proposed)

- [ADR 0028: A deployment whose root key is unavailable can recover its root](0028-root-recovery.md) (Proposed)

- [ADR 0029: Installing the first usable root on a deployment that never held one](0029-genesis-for-a-deployment-that-never-had-a-root.md) (Proposed)

- [ADR 0030: `reuse.ref` is a floor, not a pin](0030-reuse-ref-is-a-floor.md) (Proposed)
- [ADR 0031: Recovery when the ledger predates `root_key_id`](0031-recovery-when-the-ledger-predates-root-key-id.md) (Proposed)
- [ADR 0032: The root layout is an explicit input, not a derived fact](0032-layout-authority.md) (Proposed)
- [ADR 0033: An establishment is admitted only from a record outside the pull request](0033-establishment-only-from-an-external-establishment-record.md) (Proposed)
- [ADR 0034: The pin move is a principal action, recorded against a reviewed pin line](0034-the-pin-that-reaches-the-establishment-path.md) (Proposed)
- [ADR 0035: This repository carries no consumer's name](0035-this-repository-carries-no-consumers-name.md) (Proposed)
- [ADR 0036: The minimal C0 trust base and pin-coupled changes](0036-minimal-c0-trust-base.md) (Accepted)
- [ADR 0037: No-root bootstrap for the reference repository](0037-no-root-reference-bootstrap.md) (Accepted)
- [ADR 0038: The control plane is an optional service boundary, not a gate dependency](0038-control-plane-boundary.md) (Proposed)
- [ADR 0039: Source and test package layout](0039-source-and-test-layout.md) (Proposed)
