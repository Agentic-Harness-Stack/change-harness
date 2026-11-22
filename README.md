# Change Harness

**Merge agent-authored changes without handing agents the keys.**

**给 Agent 写的代码补上授权链：谁批准的、凭什么批、合进去的是不是被审过的那一版。**

English | [简体中文](#中文)

> **Status: design-stage, experimental red mode. Not production-safe.**
>
> v0.1 targets **GitHub.com only**. The repository currently contains the design, JSON schemas, a CLI skeleton, and schema tests. The gate, GitHub adapter, permit ledger, and auto-merge path are **not implemented yet**.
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
| `ch verify` structural checks (head/tree/digest/tests) | working |
| `ch why`, `ch observe`, cryptographic signature verification | not implemented |
| Schema and verifier tests, CI | working |
| GitHub App, required check, gate, adapter | not implemented |
| Permit ledger, append-only receipts | not implemented |
| zeren / doc-harness pilot, auto-merge | not started |

**v0.1 target:** GitHub.com, L5 all-risk auto-merge (R0-R3), C0 root-only, no deploy/release automation, experimental red mode, no blocking launch gate.

**Not in v0.1:** GitLab/Gerrit implementation, auto-deploy/release, dashboard, multi-tenant SaaS, custom crypto/signing, custom merge queue.

## Repository layout

```text
root/        constitutional trust anchors, authority, policy, gate pins (C0)
spec/v0.1/   JSON schemas
docs/        RFC, C0/root design, review findings, roadmap
upstream/    upstream pins and compatibility notes
src/         CLI skeleton
tests/       schema tests
.github/     CI and CODEOWNERS
```

## Documentation

- [RFC 0001: Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0, embedded root, and trusted gate](docs/design/c0-and-root.md)
- [Review findings and design fixes](docs/review/0001-findings.md)
- [Roadmap](docs/roadmap.md)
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

## 中文

### 一句话

**Change Harness 是面向智能体提交变更的准入控制器。**

它在合并前验证签名证据、执行确定性策略，并签发一枚绑定到实际落地代码树的单次许可证；合并后记录真实结果。它不写代码、不做代码审查、不替代 CI 或合并队列。

### 为什么需要它

Agent 已经能写完一个 PR，卡住的只剩“合并”这一步。可选的路只有两条，都不好走：人继续逐 PR 点 approve，成为瓶颈；或者把合并权限直接交给 Agent 和 CI。

现有工具能跑测试、能写评论、能排队合并，却没有一个能回答三个问题：

> 这次合并是谁授权的？依据哪份证据？落地的是不是被审过的那棵树？

标签、评论、机器人点赞、PR 描述里的“已自查”，都不算证据。

### 它给你什么（目标能力）

- **授权绑死代码树**：换一个 commit、改一版策略，许可立刻失效。
- **一次性许可**：短时过期，用掉即作废，并发只有一个能成功。
- **证据自己算**：门禁重算摘要和结论，不信 Agent 的“我通过了”。
- **落地留痕**：只追加账本记录真正合入的树，可回放、可审计。
- **人退到根上**：日常不再逐 PR 审批，但密钥、策略、撤销、预算熔断、紧急停止仍由人掌握。

### 它是什么 / 不是什么

**是**：源码变更的准入控制层。它不写代码、不评审、不跑测试、不排队，只做三件事——验证据、判策略、发许可，然后交给原生合并队列去合。

**不是**：不是 coding agent，不是 LLM reviewer，不是 CI runner，不是 merge queue，不是策略语言，不是签名库，也不是仪表盘产品。v0.1 只支持 GitHub.com；GitLab、Gerrit 只有设计稿；Gitee 不支持。

### 当前状态：实验性 red mode

v0.1 目前是**设计阶段**：有 RFC、schema、CLI skeleton、CI；**还没有可工作的 gate、GitHub App、permit ledger 和自动合并**。

red mode 的含义是：L5 自治、无逐 PR 人工审批、无阻塞式上线门禁、solo 1-of-1 离线根密钥。请只在随时能从零重建的仓库上使用；密钥丢失可能不可恢复；App 可能持有 `contents: write` 并能 push；LLM reviewer 仍可能被 prompt injection；只有机器检查能承载最终 verdict。

### 如何参与

- 先读 [RFC 0001](docs/rfc/0001-change-harness.md) 和 [review findings](docs/review/0001-findings.md)。
- 报具体问题：门禁绕过、C0 误分类、跨 forge 语义缺口、prompt injection、merge queue 成本放大。
- 想接 GitLab/Gerrit 或替换席位适配器（Hermes / Codex / Claude Code / 内部 Agent），先开 issue 对齐 `AgentPort` 接口。
- 安全问题不要开公开 issue。
- 目前维护者只有一人（solo root），响应可能慢。

## License

Apache-2.0. Contributions use DCO sign-off.
