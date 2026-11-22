# Change Harness

**Authorization provenance for agent-authored changes.**

Change Harness is the change-governance layer of the Agentic Harness Stack. It turns an agent-authored change into a signed, policy-checked, reversible merge transaction across GitHub, GitLab, Gerrit, Gitee, and private Git forges.

It is not another coding agent, LLM reviewer, CI runner, or merge queue. It composes existing agents, CI, policy engines, signing infrastructure, and native forge queues, and adds the missing authorization and evidence layer.

## What it does

```text
ChangeSet -> EvidenceBundle -> PolicyDecision -> MergePermit -> Merge -> Receipt
```

- **ChangeSet**: an exact change, identified by base/head trees and patch digest.
- **EvidenceBundle**: signed evidence bound to the exact tree and policy version.
- **PolicyDecision**: deterministic decision from OPA/Rego, never prose or labels.
- **MergePermit**: single-use, short-lived authorization bound to the tree that will land.
- **Receipt**: proof of what actually landed, recorded in an append-only ledger.

## Default operating model

- **L5 autonomy**: no human per-PR approval.
- **R0-R3 product changes** may auto-merge under policy.
- **C0 constitutional changes** (gate, policy, root, agent permissions, signing keys) require the root principal.
- **Fail closed**: missing or invalid evidence blocks merge; it never silently falls back to a human review.
- **Solo root**: one human trustee, offline key, embedded `root/` directory.
- **Experimental red mode** in v0.1: L5 all-risk is enabled without a blocking launch gate; it is not claimed production-safe.

## Repository layout

```text
root/        constitutional trust anchors, policy bundles, gate pins (C0)
core/        domain model, policy, permit, evidence, ledger
adapters/    GitHub, GitLab, Gerrit, agent executors, evidence providers
cli/         ch init / ch verify / ch why / ch freeze
spec/        versioned JSON schemas
conformance/ contract tests and recorded fixtures
docs/        RFCs, architecture, governance, roadmap
upstream/    pinned upstream versions and compatibility matrix
```

## Status

Design phase. v0.1 targets GitHub.com only. GitLab and Gerrit are design-only adapters in v0.1.

> **RED MODE — NOT PRODUCTION SAFE.**
> v0.1 is configured for L5 all-risk auto-merge with no human per-PR approval and no blocking launch gate.
> The root is a solo 1-of-1 offline key. C0 protection, freeze, and the ledger are best-effort in this release.
> Use only on repositories you can restore from scratch, and watch every merge.

See [RFC 0001](docs/rfc/0001-change-harness.md), [review fixes](docs/review/0001-findings.md), and [Roadmap](docs/roadmap.md).
