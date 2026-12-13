# Authority Design

Status: current v0.1 authority boundary.

- [C0 definition](c0-definition.md) — **normative target**: C0-Critical,
  C0-Scoped, R2, R3, pin/authority split, and current migration status.
- [C0-Critical manifest and lock split](c0-critical-manifest.md) — target P2
  schema, verification order, migration and acceptance.
- [C0, embedded root, and trusted gate](c0-and-root.md) — current C0 gate and
  root boundary; live ruleset gaps are explicit.
- [Root lifecycle](root-manifest-lifecycle.md) — **target**: RootManifest, thresholds,
  rotation, revocation, freeze, checkpoint, successor/recovery (ADR 0046).
- [Root continuity](root-continuity.md) — **accepted design**: loss is not
  recovery; external establishment and consumer re-adoption; 1-of-1 is pilot-only.

The current authority decision is [ADR 0040](../../adr/0040-v0-1-authority-decisions.md).
ADR 0046 is a reviewed target for root lifecycle; it is not live.
