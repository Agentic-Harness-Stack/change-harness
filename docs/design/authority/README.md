# Authority Design

Status: current v0.1 authority boundary.

- [C0 definition](c0-definition.md) — **normative model for the optional threshold
  profile**: C0-Critical, C0-Scoped, R2, R3, pin/authority split, and current
  migration status. **ADR 0053 (Accepted 2026-12-20)** makes the minimal
  single-owner C0 profile the current default: protected branch, required
  trusted verdict, human approval outside agent scope, no bypass.
- [C0-Critical manifest and lock split](c0-critical-manifest.md) — target P2
  schema, verification order, migration and acceptance.
- [C0, embedded root, and trusted gate](c0-and-root.md) — current C0 gate and
  root boundary; live ruleset gaps are explicit.
- [Root lifecycle](root-manifest-lifecycle.md) — **target**: RootManifest, thresholds,
  rotation, revocation, freeze, checkpoint, successor/recovery (ADR 0046).
- [Root continuity](root-continuity.md) — **accepted design**: loss is not
  recovery; external establishment and consumer re-adoption; 1-of-1 is pilot-only.

The current authority decisions are [ADR 0040](../../adr/0040-v0-1-authority-decisions.md)
(no-root preview) and [ADR 0053](../../adr/0053-c0-governance-proportionality.md)
(minimal single-owner C0 default; 2-of-3 threshold profile optional only with
real independent custody). ADR 0046 is a reviewed target for root lifecycle; it
is not live.
