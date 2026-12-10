<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness 标志：带锁的代码括号封闭框" width="112" height="112" />

# Change Harness

### Agent 代码的合并门禁。

**让 Agent 交付变更，但不把钥匙交给 Agent。**

Change Harness 是面向平台、DevEx 和安全团队的控制平面，服务于让 Agent
写代码的团队。执行点是合并门禁：证据在 PR 之外验证，一次性许可绑定将要
落地的精确代码树，可复验的回执说明为什么。策略裁决，独立身份合并，root
留在人手里。

发布时将以 GitHub、GitLab、Gerrit 原生集成和 CLI 交付，支持自托管和托管
部署。

**预发布 · 目标态** · [发布门槛](docs/operations/gate/launch-gates.md) · [项目状态](docs/program-status.md)

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-release" src="https://img.shields.io/badge/status-pre--release-orange.svg"/></a>
</p>

[**English**](README.md) · **简体中文**

[**为什么**](#为什么) · [**如何工作**](#如何工作) · [**快速开始**](#快速开始) · [**你得到什么**](#你得到什么) · [**对比**](#对比) · [**信任模型**](#信任模型) · [**现状**](#现状) · [**文档**](#文档)

</div>

## 为什么

Agent 写代码的速度，已经超过团队的评审速度。旧的控制手段是为人的吞吐设计的：

- **批准是一句结论。** “LGTM”和绿色检查就是授权——而 PR 里的一个 workflow
  往往自己就能造出那个绿色检查。
- **被批准的提交不是落地的树。** 一次 rebase、一次 squash，或者一个合并队列，
  就把批准的 head 变成了别的东西。
- **决定会蒸发。** 几个月后：这次合并是谁批准的、依据什么证据、用的是哪一版
  策略？答案躺在过期的 CI 日志里。

真正要问的不是“这个 PR 看起来对不对”，而是：

> **这个精确的变更是否被允许落地——由谁授权、落在哪棵树上、依据什么证据——
> 而且你之后还能验证吗？**

Change Harness 让这个问题可以被回答。

## 如何工作

**每一次变更，都带着自己的案卷。**

```mermaid
flowchart LR
  accTitle: 变更准入流程
  accDescr: 变更被提出，证据在 PR 之外产生，策略与评审 quorum 裁决，签发一次性许可，由独立 merger 落地，账本记录全过程。
  A["提议"] --> B["证明<br/>在 PR 之外"]
  B --> C{"策略 +<br/>评审 quorum"}
  C -->|阻止| A
  C -->|通过| D["许可<br/>精确代码树"]
  D --> E["合并<br/>独立身份"]
  E --> F[("账本")]
```

受信任的计算用 base 测试跑 head 代码，加上隐藏测试和策略检查，然后签出
PR 无法伪造的证据。许可绑定 base、head、结果树、证据、策略和有效期。
独立身份负责合并；账本记录裁决和最终树。

门禁从受信任的 main 运行，不从变更运行。PR 不能给自己打分。

## 快速开始

**目标态。** 需要 Python 3.12+，CLI 无运行时依赖。60 秒看完整个案卷——
无需凭证、无需 GitHub App：

```bash
pipx install change-harness
ch demo
```

```text
ALLOW   docs/quickstart.md        R0   证据已验证   permit 01J...   已合并
BLOCK   root/trust-policy.json    C0   需要 root 审批
REPLAY  permit 01J...             拒绝：已消费
```

只读检查任何仓库：

```bash
ch doctor                 # 就绪检查
ch observe --repo .       # 重新计算真实 diff 的风险
ch ui                     # 127.0.0.1 上的本地控制台
```

保护一个仓库：

```bash
ch onboard --repo owner/name
ch onboard --repo owner/name --apply
```

在 consumer 仓库的 checkout 中运行。创建两个 GitHub App（adjudicator 与
merger）和离线 root 仪式仍是显式的人工步骤。见
[接入指南](docs/operations/start/pilot.md)与
[GitHub App 配置](docs/operations/start/github-app-setup.md)。

## 你得到什么

| 结果 | Change Harness 如何做到 |
| --- | --- |
| **以 Agent 的速度交付** | 由策略、证据和评审 quorum 决定，而不是逐变更审批队列。 |
| **精确到树的授权** | 许可只认将要落地的那棵树；base、head、tree、策略或证据变了，许可立即失效。 |
| **钥匙不在 Agent 手里** | Agent 不持有 root、证据、许可或合并密钥。adjudicator 不能合并，merger 不能签发 verdict。 |
| **可复验的裁决** | 签名证据 + 哈希链账本；在引用材料保留期内，之后仍可复验。 |
| **人持有 root** | 离线 root、C0 路径、撤销、冻结、预算由部署所有者掌控。 |

### 不是又一个 CI

Change Harness 不是 Agent 框架，不是测试运行器，也不替换你的代码托管平台。
它是两者之间的授权与证据层。

## 对比

| 能力 | 常见原生方案 | Change Harness |
| --- | --- | --- |
| 授权精确的落地树 | 部分 | **是** |
| 证据在 PR 之外产生 | 否 | **是** |
| adjudicator 与 merger 分离 | 否 | **是** |
| 可回放的裁决记录 | 部分 | **是** |
| 人持有的 root / C0 | 否 | **是** |

原生 rulesets、merge queue、merge trains、submit requirements、provenance
和策略引擎是底座，不是竞品。继续用它们；Change Harness 把它们收束成
GitHub、GitLab、Gerrit 上同一次准入决策：

> Rulesets 检查的是“某个 check 过了没有”。Change Harness 证明的是“将要
> 落地的那棵树上，究竟测了什么、谁授权、为什么”。

对比表反映 2026-12 的原生/默认能力；配置和附加组件可能改变结果。

### 什么情况下不要用

- 你不用 Agent 写变更，也没有审计要求。
- 你无法控制代码托管平台的 admin/ruleset 层，或无法持有 root key。
- 你只需要候选树测试；原生 merge queue 就够了。

## 信任模型

| 方面 | 约定 |
| --- | --- |
| **Root** | 策略、密钥、撤销、冻结、预算的离线权威。它不是逐变更 reviewer。 |
| **角色** | Author 提议；Verifier 证明；Adjudicator 签发 verdict；Merger 落地；Root 持有 C0。 |
| **风险** | R0 文档/测试确定性合并；R1–R3 增加评审 quorum；C0 需要 root 审批。 |
| **C0** | `root/**`、`spec/**`、`.github/workflows/**` 和受 pin 约束的输入；永不自动合并。 |
| **边界** | 不防恶意代码托管平台管理员、被攻破的 root key，或被攻陷的特权 runner。 |

在符合规范的部署中，root、adjudicator、merger、证据和许可密钥都在 Agent
环境之外。密钥丢失是部署事故；恢复、轮换、撤销属于 root 仪式。

见 [C0 与 root](docs/design/authority/c0-and-root.md)、
[角色](docs/design/admission/role-contract.md)与
[许可与账本语义](docs/operations/gate/permit-and-ledger.md)。

## 现状

**预发布 · 目标态。** Change Harness 在私有仓库中开发，目标态端到端验证
通过后才开放。我们不请你运行一个我们自己还没跑过的门禁。

**首日：** GitHub、GitLab、Gerrit；自托管和托管；R0–R3 评审 quorum 与 C0
root 审批。*首日指发布范围，不是当前可用性。*

当前发现见[项目状态](docs/program-status.md)；逐条声明的就绪度见
[发布门槛](docs/operations/gate/launch-gates.md)。

> Agent 全速前进。门禁保持确定性。root 留在人手里。

## 文档

- [文档索引](docs/README.md)
- [发布门槛](docs/operations/gate/launch-gates.md)
- [RFC 0001：Change Harness](docs/rfc/0001-change-harness.md)
- [C0 与 root](docs/design/authority/c0-and-root.md)
- [许可与账本语义](docs/operations/gate/permit-and-ledger.md)
- [项目状态](docs/program-status.md)
- [评审发现](docs/reviews/README.md)
- [已知缺口](docs/operations/known-gaps.md)
- [术语表](docs/glossary.md)
- [路线图](docs/roadmap.md)

## 社区

Change Harness 是 [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack)
的一员：用同一套信任模型，管住动作、文档和变更。

公开仓库开放时，会同时启用 GitHub Discussions、带标签的 good first issues、
公开 demo 仓库和设计伙伴计划。在此之前，安全评审和设计伙伴请求通过维护者
沟通。

- [贡献](CONTRIBUTING.md)
- [行为准则](CODE_OF_CONDUCT.md)
- [治理](GOVERNANCE.md)
- [安全策略](SECURITY.md)
- [变更日志](CHANGELOG.md)

最有价值的评估路径是读 RFC 和评审发现，然后挑战威胁模型。好的 issue：
一条具体的门禁绕过或重放路径、一个被错误归级的 C0 路径、一个跨代码托管
平台的语义缺口、一个评审 prompt 注入场景、合并队列里的成本爆炸。

**如果你希望 Agent 快速前进但不持有钥匙，star 这个仓库并关注首个版本。**

## 许可

Apache-2.0，贡献采用 DCO sign-off。
