# Root Operations

Status: current offline/root-holder procedures. The reference repository has no
active root.

> **ADR 0053 (Accepted 2026-12-20):** the 2-of-3 root/seat/ceremony profile is
> optional and valid only with real independent custodians, an independent
> security seat, out-of-band fingerprints, and an unbypassable merge path. The
> current default minimal profile uses protected branch, required trusted
> verdict, human approval outside agent scope, and no bypass. Do not run a
> production ceremony with shared/local/dev custody.

- [R1 design-partner plan](r1-design-partner-plan.md) — selected path B; 2-of-3 root + C0 drill + R1 enforce; not executed.
- [R1 repo onboarding](r1-repo-onboarding.md) — GitHub App/protection/secrets/observe-shadow-enforce runbook; target, no secret values.
- [R1 execution checklist](r1-execution-checklist.md) — fill-in trustees/repo/seats/Phase 0/C0 drill/enforce checklist; not an authorization.
- [Root key ceremony](root-ceremony.md)
- [Root policy](root-policy.md)
- [Root handoff](root-handoff.md)
- [Root adoption after key loss](root-adoption.md)
- [New deployment root after key loss](new-deployment-root.md) — selected path B; 2-of-3 runbook, not executed.
- [Root continuity and re-adoption](../../design/authority/root-continuity.md) — canonical security decision layer.
- [Root seat registry candidate](root-registry.md)
- [C0 root-approval runbook](c0-approval-runbook.md)
- [Root lifecycle runbook (P1)](root-lifecycle-runbook.md) — target: profiles, ceremony, rotation, revocation, freeze, recovery, drills; P0c is design-only.
- [Root limitations in v0.1](root-limitations.md)
