# Change Harness

**给 Agent 写的代码补上授权链：谁批准的、凭什么批、合进去的是不是被审过的那一版。**

[English](README.md) | 简体中文

> **状态：设计阶段，实验性 red mode，不适用于生产。**
>
> v0.1 只支持 **GitHub.com**。v0.1 已实现 split trusted verifier、App-owned required verdict、cosign 签名的 evidence/permit/report，以及独立 merger 自动合并。Ledger 仍是 per-run；GitLab/Gerrit 和 merge_group 属于 post-v0.1。
>
> red mode 的含义是：自治运行（当前 v0.1 仅 R0 自动合并）、无逐 PR 人工审批、无阻塞式上线门禁、solo 1-of-1 离线根密钥。请只在随时能从零重建的仓库上使用。密钥丢失可能不可恢复。App 可能持有 `contents: write` 并能 push；防护依赖 ruleset 和审计。LLM reviewer 仍可能被 prompt injection；最终 verdict 必须由机器检查承载。

## 为什么需要它

Agent 已经能写完一个 PR，卡住的只剩“合并”这一步。可选的路只有两条，都不好走：人继续逐 PR 点 approve，成为瓶颈；或者把合并权限直接交给 Agent 和 CI。

现有工具能跑测试、能写评论、能排队合并，却没有一个能回答三个问题：

> 这次合并是谁授权的？依据哪份证据？落地的是不是被审过的那棵树？

标签、评论、机器人点赞、PR 描述里的“已自查”，都不算证据。

具体来说：

- **审批是 prose**：LGTM、label、PR 描述、check 名字都可能被当成授权；PR 里的 workflow 还可能自己产生同名 check。
- **审的 commit 不是落地的树**：required check 在 PR head 上通过，rebase 或 merge queue 之后落地的是另一棵树。
- **Agent 自证**：作者、评审、fixer 共享 vendor/model/context；测试被改成通过；证据只是 agent 自己写的布尔值。
- **事后无法重建决策**：几个月后审计要问谁批准、依据哪份策略、哪棵树；答案只剩 Slack 和过期日志。

## 它做什么

Change Harness 是源码变更的**准入控制器**，站在 agent 和 forge 之间。

v0.1 目标流水线（GitHub preview 已实现）：

```text
ChangeSet -> EvidenceBundle -> PolicyDecision -> MergePermit -> Merge -> Receipt
```

- **ChangeSet**：这次变更的 base/head 树和 patch digest。
- **EvidenceBundle**：绑定到 exact tree 和 policy version 的签名证据。
- **PolicyDecision**：OPA/Rego 的确定性结论，不读评论、不看标签。
- **MergePermit**：一次性、短时、绑定实际落地树的合并许可。
- **Receipt**：真正落地结果的 tamper-evident 记录。

它不写代码、不做代码审查、不跑测试、不排队。它复用现有的 agent、CI、policy engine、签名工具和原生 merge queue，补的是它们缺少的授权与证据层。

## 它是什么 / 不是什么

**是**：源码变更的准入控制层。它验证独立产生的证据，根据 base-tree policy 和真实 diff 计算风险，用 OPA/Rego 做确定性决策，签发 exact-tree permit，并记录签名 receipt。

**不是**：不是 coding agent，不是 LLM reviewer，不是 CI runner，不是 merge queue，不是策略语言，不是签名库，不是透明日志，不是 IdP，不是 deploy 工具，不是 dashboard，也不是多租户 SaaS。它不会让 agent 变正确；它让 agent 的变更在策略下可准入、可归因、可审计。

v0.1 只支持 **GitHub.com**。GitLab、Gerrit 只有设计稿，没有实现；Gitee 不支持。

## 为什么不一样

1. **两阶段 exact-tree 绑定**：admission 绑定 PR head 和证据；consumption 绑定 merge queue 候选树。只绑定 head 的审批，永远不能授权另一棵树。
2. **Verdict 是算出来的，不是声明的**：gate 重算 digest 和结论，从 base-tree policy + 真实 diff 推导风险，行为变更 PR 修改测试则测试不能作为证据，缺证据按 INCOMPLETE 拒绝。Agent 自报只是输入，不是授权。
3. **Root 是宪法，不是超级管理员**：人类退出逐 PR 评审，但保留离线密钥、策略、撤销、预算和冻结权。C0 变更（gate、policy、root、agent 权限、签名密钥）必须带签名的 `RootApproval`；agent 不能自动合并约束自己的规则。
4. **组合，不替代**：原生 merge queue、现有 agent、CI、Sigstore、OPA 都保留。Seat 是角色，adapter 是厂商；gate 是一条轻量 check，不是平台迁移。
5. **Tamper-evident receipt，不叫 proof**：一次性 permit 通过受保护 git ref 上的 compare-and-swap 消费；ledger 记录 `issued -> consumed -> merged`。在 `contents: write` 下，它是 tamper-evident，不是 tamper-proof。

## 为什么不是只靠 rulesets + CODEOWNERS + required checks

这些要用，但不够：

- 它们只校验 check **名字**，不校验是谁产生的、覆盖了哪棵树；
- 它们不产生可移植的 evidence bundle 或一次性 permit；
- 它们无法把日常操作层和宪法 root 分开；
- 它们不能跨 GitHub、GitLab、Gerrit。

Change Harness 用这些原生机制作为执行底座，补上缺失的授权来源证明。

## 当前状态与范围

| 区域 | 状态 |
|---|---|
| RFC、威胁模型、C0/root 设计、review findings | 已写 |
| contract/evidence/permit/decision/receipt/root-approval JSON Schema | 已写 |
| `ch verify` 结构报告（head/tree/digest/tests） | 可用 |
| `ch why`、`ch observe` | 可用：只读决策审计；`why` 解释单次决策，`observe` 导出仓库决策轨迹；二者都不授权合并 |
| cosign evidence/permit/report 验证 | 可用 |
| Schema/verifier/report/ledger 测试、CI | 可用 |
| GitHub App 安装与 check-run 写入 | 已用 adjudicator app 验证 |
| Solo 1-of-1 root key 与公钥 fingerprint | 完成 |
| verify report → App-owned check-run | 可用 |
| zeren/doc-harness shadow | 策略基线和 live open-PR 报告完成 |
| 非 required 的 PR policy shadow report | 仅 advisory artifact |
| App-owned verdict gate | 成功/失败路径可用 |
| 签名证据验证（cosign，A1） | 本地可用 |
| Permit 签发与签名 | 本地可用 |
| Required verdict check | 已启用；signed report + auto-merge |
| Trusted verifier + required verdict | 可用 |
| GitLab/Gerrit adapter | 未实现 |
| 本地单次消费 ledger（实验性、单机） | 可用 |
| Ledger-backed verify report（只读查询） | 可用 |
| GitHub ref permit ledger、append-only receipts | 未实现；当前 per-run local ledger |
| zeren / doc-harness 试点、自动合并 | 未开始 |

**v0.1 范围**：GitHub.com，仅 R0 自动合并收敛；C0 仅 root；R1-R3 需评审 quorum 与独立证明后才启用；无自动 deploy/release；实验性 red mode；无阻塞式上线门禁。

**v0.1 不做**：GitLab/Gerrit 实现、自动 deploy/release、dashboard、多租户 SaaS、自定义 crypto/signing、自定义 merge queue。

## 仓库结构

```text
root/        宪法/信任锚、authority、policy、gate pins（C0）
gate/        主控 admission tests 与生产 Node merge gate（C0）
spec/v0.1/   JSON Schema
docs/        RFC、C0/root 设计、review findings、roadmap
upstream/    上游 pins 与兼容性记录
src/         包、CLI 与结构校验器
tests/       PR 可编辑测试；不承载 hidden oracle
scripts/     待抽取到 src 的 pinned gate/CI 入口
integrations/ 第三方项目注册表与扩展边界
tools/       开发者与采用方工具（不是 gate 的家）
policies/    规范 policy
profiles/    验证 profile
.github/     CI 与 CODEOWNERS
```

## 文档

- [RFC 0001: Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0、嵌入式 root、trusted gate](docs/design/c0-and-root.md)
- [Root key ceremony](docs/design/root-ceremony.md)
- [Trusted verifier](docs/design/trusted-verifier.md)
- [历史报告与快照索引](docs/reports/README.md)
- [Signature stack decision](docs/design/signature-choice.md)
- [A1 evidence signing](docs/design/a1-evidence.md)
- [Permit signing](docs/design/permit-signing.md)
- [Production secrets](docs/design/production-secrets.md)
- [Review findings 与设计修正](docs/reviews/0001-findings.md)
- [Roadmap](docs/roadmap.md)
- [可机检的 plan DAG](docs/plan.json)
- [v0.1 release notes](docs/releases/v0.1.md)
- [项目状态](docs/status.md)
- [Shadow baseline 2026-11-22](docs/shadow/2026-11-22-baseline.md)
- [Live shadow 2026-11-22](docs/shadow/2026-11-22-live.md)
- [v0.1 roadmap issue](https://github.com/Agentic-Harness-Stack/change-harness/issues/1)

## 参与方式

这是设计阶段，但已有安装路径：`python3.12 -m venv .venv` → `python -m pip install -e .` → `ch --help`（详见 [install.md](docs/operations/install.md)）。执行门禁仍是预览态（仅 R0 自动合并）。最有价值的参与方式是读 RFC 和 review findings，然后挑战威胁模型。

欢迎报这些 issue：

- 具体的 gate 绕过或 replay 路径；
- 被误分类的 C0 路径；
- 跨 forge 语义缺口；
- reviewer prompt injection 场景；
- merge queue 成本放大路径。

安全问题不要开公开 issue，见 [SECURITY.md](SECURITY.md)。目前维护者只有一人（solo root），响应可能慢；这是已知取舍，不是失联。

## License

Apache-2.0。贡献使用 DCO sign-off。
