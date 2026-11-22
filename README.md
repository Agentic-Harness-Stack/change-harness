# Change Harness

**Merge agent-authored changes without handing agents the keys.**

English | [简体中文](README.zh-CN.md)

> **Status: design-stage, experimental red mode. Not production-safe.**
>
> v0.1 targets **GitHub.com only**. The repository currently contains the design, JSON schemas, a structural verifier, a CLI skeleton, and schema tests. The gate, GitHub adapter, permit ledger, and auto-merge path are **not implemented yet**.
>
> Red mode means: L5 autonomy, no per-PR human approval, no blocking launch gate, and a solo 1-of-1 offline root. Use it only on repositories you can restore from scratch. Key loss may be unrecoverable. The App may hold `contents: write` and can push; protection depends on rulesets and audit. LLM reviewers remain prompt-injectable; machine checks must carry the verdict.

## The problem

Agent throughput has outrun controls designed for human throughput.

- **Approval is prose.** "LGTM", labels, PR descriptions, and check names become authority. A workflow inside the PR can often produce the check itself.
- **The approved commit is not the landed tree.** A required check passes on the PR head; a rebase or merge queue produces a different tree. The approval no longer describes what merged.
- **Agents certify their own work.** Author, reviewer, and fixer share a vendor, model, or context. Tests are edited to pass; the evidence is a boolean the agent asserted.
- **Nobody can reconstruct the decision.** Months later, audit asks who allowed a merge, on what evidence, under which policy version. The answer lives in Slack and expired CI logs.

Existing tools answer "did CI pass?" They do not answer:

> **Was this exact change allowed to land, by which authority, on which tree, with what evidence, and can we verify it later?**

## What Change Harness does

Change Harness is an **admission controller** for source changes. It sits between your agents and your forge.

Target v0.1 pipeline (**not implemented yet**):

```text
ChangeSet -> EvidenceBundle -> PolicyDecision -> MergePermit -> Merge -> Receipt
```

- **ChangeSet**: the exact change, identified by base/head trees and patch digest.
- **EvidenceBundle**: signed evidence bound to the exact tree and policy version.
- **PolicyDecision**: deterministic output from OPA/Rego, never prose or labels.
- **MergePermit**: single-use, short-lived authorization bound to the tree that will land.
- **Receipt**: tamper-evident record of what actually landed.

It does **not** write code, review code, run tests, or schedule merges. It composes the agents, CI, policy engine, signing tools, and native merge queue you already use, and adds the authorization and evidence layer they lack.

## What it is — and what it is not

**It is** an admission controller that verifies independently produced evidence, computes risk from the base-tree policy and the real diff, decides with OPA/Rego, issues an exact-tree permit, and records a signed receipt.

**It is not** a coding agent, LLM reviewer, CI runner, merge queue, policy language, signing library, transparency log, identity provider, deploy tool, dashboard, or multi-tenant SaaS. It does not make agents correct or trustworthy. It makes their changes admissible, attributable, and auditable within policy.

v0.1 is **GitHub.com only**. GitLab and Gerrit are design notes, not implementations. Gitee is not supported.

## Why it is different

1. **Two-phase, exact-tree binding.** Admission binds the PR head and evidence; consumption binds the merge-queue candidate tree. A head-only approval is never permission to merge a different tree.
2. **Verdicts are computed, not asserted.** The gate recomputes digests and verdicts, derives risk from the base-tree policy plus the real diff, rejects test edits as evidence for behavior changes, and treats missing evidence as INCOMPLETE (deny). Agent self-reports are inputs, never authority.
3. **A constitutional root, not a super-admin.** Humans leave per-PR review but retain offline keys, policy, revocation, budget, and freeze. C0 changes (gate, policy, root, agent permissions, signing keys) require a signed `RootApproval`; agents never auto-merge the rules that govern agents.
4. **Composition over replacement.** Native merge queues, existing agents, CI, Sigstore, and OPA stay. Seats are roles; adapters are vendors; the gate is one lightweight check, not a platform migration.
5. **Tamper-evident receipts, not "proof".** Single-use permits use compare-and-swap on a protected git ref. The ledger records `issued -> consumed -> merged`. With `contents: write`, it is tamper-evident, not tamper-proof.

## Why not just rulesets + CODEOWNERS + required checks?

Use them — but they are not enough:

- They enforce a check **name**, not who produced it or which tree it covered.
- They do not produce a portable evidence bundle or a single-use permit.
- They cannot separate the daily operational loop from the constitutional root.
- They do not carry across GitHub, GitLab, and Gerrit.

Change Harness uses those native mechanisms as the enforcement substrate and adds the missing authorization provenance.

## Status and scope

| Area | Status |
|---|---|
| RFC, threat model, C0/root design, review findings | written |
| JSON schemas for contract, evidence, permit, decision, receipt, root approval | written |
| `ch verify` structural report (head/tree/digest/tests) | working |
| `ch why`, `ch observe`, cryptographic signature verification | not implemented |
| Schema, verifier, report, and ledger tests, CI | working |
| GitHub App installation and check-run write | verified with the adjudicator app |
| Solo 1-of-1 root key and public fingerprint | complete |
| Verify report to check-run mapping | dry-run only; live publish not enabled |
| Shadow on zeren/doc-harness | policy baseline and live open-PR report done |
| Non-required PR policy shadow gate | working (GitHub Actions attribution) |
| App-owned verdict gate | working for policy-only `action_required`; no success path |
| Signed evidence verification (cosign, A1) | working locally |
| Permit issuance and signing | working locally |
| Required verdict check | v0.1 trusted verifier preview; signed report + required verdict + auto-merge |
| Gate, required check, adapter | not implemented |
| Local single-use ledger (experimental, single-host) | working |
| Ledger-backed verify report (read-only lookup) | working |
| GitHub-ref permit ledger, append-only receipts | not implemented |
| zeren / doc-harness pilot, auto-merge | not started |

**v0.1 target:** GitHub.com, L5 all-risk auto-merge (R0-R3), C0 root-only, no deploy/release automation, experimental red mode, no blocking launch gate.

**Not in v0.1:** GitLab/Gerrit implementation, auto-deploy/release, dashboard, multi-tenant SaaS, custom crypto/signing, custom merge queue.

## Repository layout

```text
root/        constitutional trust anchors, authority, policy, gate pins (C0)
spec/v0.1/   JSON schemas
docs/        RFC, C0/root design, review findings, roadmap
upstream/    upstream pins and compatibility notes
src/         CLI skeleton and structural verifier
tests/       schema and verifier tests
.github/     CI and CODEOWNERS
```

## Documentation

- [RFC 0001: Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0, embedded root, and trusted gate](docs/design/c0-and-root.md)
- [Root key ceremony](docs/design/root-ceremony.md)
- [Trusted verifier](docs/design/trusted-verifier.md)
- [Trusted verifier P0 hardening](docs/reviews/2026-11-22-trusted-verifier-p0.md)
- [Signature stack decision](docs/design/signature-choice.md)
- [A1 evidence signing](docs/design/a1-evidence.md)
- [Permit signing](docs/design/permit-signing.md)
- [Production secrets](docs/design/production-secrets.md)
- [Review findings and design fixes](docs/review/0001-findings.md)
- [Roadmap](docs/roadmap.md)
- [Machine-checked plan DAG](docs/plan.json)
- [v0.1 release notes](docs/releases/v0.1.md)
- [Project status](docs/status.md)
- [Shadow baseline 2026-11-22](docs/shadow/2026-11-22-baseline.md)
- [Live shadow 2026-11-22](docs/shadow/2026-11-22-live.md)
- [v0.1 roadmap issue](https://github.com/Agentic-Harness-Stack/change-harness/issues/1)

## Evaluate and contribute

This is design-stage. There is no install path yet. The useful evaluation path is to read the RFC and review findings, then challenge the threat model.

Good issues:

- a concrete gate bypass or replay path;
- a misclassified C0 path;
- a cross-forge semantic gap;
- a reviewer prompt-injection scenario;
- a cost blowup path in merge queues.

Security issues: do not open a public issue. See [SECURITY.md](SECURITY.md). The project currently has one maintainer (solo root); responses may be slow. That is a known trade-off, not a disappearance.

## License

Apache-2.0. Contributions use DCO sign-off.
