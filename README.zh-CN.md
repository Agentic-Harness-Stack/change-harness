<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness 标志：带锁的代码括号封闭框" width="112" height="112" />

# Change Harness

### Agent 代码的合并门禁。

**预发布 · 目标态。** 本 README 描述发布时的目标状态。

**让 Agent 写出的变更落地，但不把钥匙交给 Agent。**

Change Harness 是面向平台、DevEx 和安全团队的控制平面，服务于让 Agent
写代码的团队。执行点是合并门禁：证据在变更之外验证，一次性许可绑定将要
落地的精确代码树，可复验的回执说明为什么。策略裁决，独立身份合并，root
留在人手里。

发布时将以 GitHub、GitLab、Gerrit 原生集成和 CLI 交付，支持自托管和托管
部署。

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-release" src="https://img.shields.io/badge/status-pre--release-orange.svg"/></a>
</p>

[**English**](README.md) · **简体中文**

[**为什么**](#瓶颈已经转移) · [**如何工作**](#如何工作) · [**快速开始**](#快速开始) · [**你得到什么**](#你得到什么) · [**对比**](#对比) · [**信任模型**](#信任模型) · [**发布门槛**](docs/operations/gate/launch-gates.md) · [**现状**](#现状) · [**文档**](#文档)

</div>

<div align="center">
  <img src="docs/assets/agentic-harness-stack-hero.jpg" alt="智能体在带锁、受策略约束的封闭空间内工作" width="720" />
</div>

## 瓶颈已经转移

**瓶颈已经不是写代码，而是信任。**

Agent 的产出速度已经超过任何团队的评审速度，而旧的控制手段是为人的吞吐设计的：

- **批准是一句结论。** “LGTM”和绿色检查就是授权——而 PR 里的一个 workflow
  往往自己就能造出那个绿色检查。
- **被批准的提交不是落地的树。** 一次 rebase、一次 squash，或者一个合并队列，
  就把批准的 head 变成了别的东西。
- **决定会蒸发。** 几个月后：这次合并是谁批准的、依据什么证据、用的是哪一版
  策略？答案躺在过期的 CI 日志里。

真正要问的不是“这个 PR 看起来对不对”，而是：

> **这个精确的变更是否被允许落地——由谁授权、落在哪棵树上、依据什么证据——
> 而且你之后还能验证吗？**

## 如何工作

**每一次变更，都带着自己的案卷。**

```mermaid
flowchart LR
  accTitle: 变更准入流程
  accDescr: 变更被提出，证据在 PR 之外产生，策略与评审 quorum 裁决，签发一次性许可，由独立 merger 落地，账本记录全过程。
  A["人或 Agent 提议"] --> B["在 PR 之外采集证据"]
  B --> C{"策略 + 评审 quorum"}
  C -->|阻止| A
  C -->|通过| D["一次性许可<br/>绑定精确代码树"]
  D --> E["独立 merger"]
  E --> F[("签名哈希链账本")]
```

1. **提议。** 任何 Agent、框架或人都可以发起变更。作者、厂商、模型、框架和
   来源都不是信任输入。
2. **证明。** 受信任的计算重新检查精确的 base、head 和 tree；用 base 测试跑
   head 代码，加上隐藏测试和策略检查；产出 PR 代码无法签名的证据。
3. **许可。** 门禁（gate）签发一张一次性、短时效的许可，绑定 base、head、结果树、
   证据摘要、策略摘要和有效期。任何一项不匹配，许可在合并前失效。
4. **留痕。** 独立 merger 在合并前验证许可、由 App 签发的 verdict 和代码树。
   签名账本记录裁决和最终树，之后可以回放。

这里的 quorum 指独立评审席的签名票数，不是会议出席人数。

## 快速开始

**目标态。** 需要 Python 3.12+，CLI 无运行时依赖。GitHub.com 是参考部署；
GitLab 和 Gerrit 首日支持。这是发布路径；当前实现状态见
[项目状态](docs/program-status.md)。

**60 秒看它工作——无需凭证、无需 GitHub App：**

```bash
pipx install change-harness
ch demo
```

`ch demo` 会创建一个临时仓库，展示完整的案卷（示意输出；CLI 实际输出为英文）：

```text
ALLOW   docs/quickstart.md        R0   证据已验证   permit 01J...   已合并
BLOCK   root/trust-policy.json    C0   需要 root 审批
REPLAY  permit 01J...             拒绝：已消费
```

**只读检查一个仓库：**

```bash
ch doctor                 # 就绪检查；PASS/WARN/FAIL，从不合并
ch observe --repo .       # 重新计算真实 diff 的风险；只读
ch ui                     # 127.0.0.1 上的本地仓库控制台
```

干净树上没有 diff 时，`ch observe` 没有可授权的变更，会拒绝签发许可。这是
预期行为；首次体验请用 `ch demo`。

`ch ui` 是一个本地单列控制台，一次查看一个仓库：概览、接入和证据。它从不
读取 GitHub token，从不创建 App、secret 或 root key。仓库视图只读；唯一的
写入是本地 workspace registry（Add repo）和经过显式预览的本地 scaffold。
无头机器使用 `--no-open`；API 位于 `/api/v1/*`。

**保护一个仓库：**

```bash
ch onboard --repo owner/name         # 规划接入
ch onboard --repo owner/name --apply
```

在 consumer 仓库的 checkout 中运行。门禁自己的仓库是部署实例，会拒绝接入。
接入流程会生成 `root/` 脚手架、审计占位符并跑就绪检查；创建两个 GitHub App
（adjudicator 与 merger）和离线 root 仪式仍是显式的人工步骤。见
[接入指南](docs/operations/start/pilot.md)与
[GitHub App 配置](docs/operations/start/github-app-setup.md)。

GitLab 和 Gerrit 通过各自的平台适配器走同一流程；许可、账本和 root 模型完全
一致。

**解释一次策略裁决：**

```bash
ch why <change> --policy policies/change-harness.policy.json
```

`ch why` 只读，永远不授权合并。

## 你得到什么

| 你得到的 | Change Harness 如何做到 |
| --- | --- |
| **以 Agent 的速度交付** | 由策略、证据和评审 quorum 决定，而不是逐变更审批队列。 |
| **钥匙不外借** | Agent 不持有 root、证据、许可或合并密钥；adjudicator 不能合并，merger 不能签发 verdict。 |
| **批准的是树，不是提交** | 许可绑定 base、head、结果树、证据、策略和有效期。 |
| **可重建已记录的裁决** | 签名证据 + 签名哈希链账本；在引用材料保留期内，几个月后仍可复验。 |
| **人掌握关键控制权** | 离线 root、C0 路径、撤销、冻结、预算由部署所有者掌控。 |
| **不被锁定** | 组合你已有的 Agent、CI 和签名工具；跨代码托管平台使用同一套准入模型。 |

### 不是又一个 CI

Change Harness 不是 Agent 框架，不是测试运行器，也不替换你的代码托管平台。
它是两者之间的**授权与证据层**。

## 对比

| 能力 | GitHub rulesets + merge queue | SLSA / Sigstore | OPA / Conftest | AI review / merge bots | Change Harness |
| --- | --- | --- | --- | --- | --- |
| 授权精确的落地树 | 部分 | 否 | 否 | 否 | **是** |
| 证据在 PR 之外产生 | 否 | 部分 | 否 | 否 | **是** |
| adjudicator 与 merger 身份分离 | 否 | 否 | 否 | 否 | **是** |
| 可回放的裁决记录 | 否 | 部分 | 部分 | 否 | **是** |
| 与作者无关的准入 | 是 | 是 | 是 | 部分 | **是** |
| 人持有的 root / C0 | 否 | 否 | 否 | 否 | **是** |

对比表反映 2026-12 的原生/默认能力；配置和附加组件可能改变结果。

这些是底座，不是竞品。继续用你的 rulesets、merge queue、merge trains、
submit requirements、provenance 和策略引擎；Change Harness 把它们收束成
GitHub、GitLab、Gerrit 上同一次准入决策：

> Rulesets 检查的是“某个 check 过了没有”。Change Harness 证明的是“将要落地
> 的那棵树上，究竟测了什么、谁授权、为什么”。两者一起用。

### 什么情况下不要用

- 你不用 Agent 写变更，也没有审计要求。
- 你无法控制代码托管平台的 admin/ruleset 层，或无法持有 root key。
- 你只需要候选树测试；原生 merge queue 就够了。

## 信任模型

### 角色

| 角色 | 权限 | 不能 |
| --- | --- | --- |
| **Author** | 提议变更 | 批准或合并 |
| **Reviewer** | 为某个风险等级签署 attestation | 合并 |
| **Verifier** | 跑可信测试、产出证据 | 签发 verdict |
| **Adjudicator** | 发布由 App 签发的 verdict check | 合并 |
| **Merger** | 合并已消费的许可 | 签发 verdict |
| **Root** | 设定策略、密钥、撤销、冻结、预算 | 逐变更评审 |

### 风险等级与 C0

| 等级 | 典型范围 | 准入 |
| --- | --- | --- |
| **R0** | 文档、测试、带 provenance 的依赖更新 | 确定性自动合并 |
| **R1** | 小的非保护代码 | 1 个注册 reviewer + 验证证据 |
| **R2** | 普通代码、契约、schema、部署配置 | 2 个独立 reviewer |
| **R3** | 安全、认证、发布、基础设施 | 2 个独立 reviewer + root 签名的常设授权（standing grant） |
| **C0** | `root/**`、`spec/**`、`.github/workflows/**`、受 pin 约束的输入 | root 审批；永不自动合并 |

风险等级由门禁根据真实 diff 和策略计算，变更不能自己选。C0 是宪法级集合，
不是风险等级；放在这里是因为它走同一套准入路径。

### root 与 C0

root 是部署的离线权威：策略、密钥、撤销、冻结、预算。它不是逐变更 reviewer。
root、`spec/**`、`.github/workflows/**` 和受 pin 约束的门禁输入属于 C0——只有
root 能授权。门禁代码、策略材料和构建输入都是 pin 的：改其中一个会改动
`root/gates.lock` 中锁定的摘要，而它是 C0，所以整次变更因组合而成为 C0。

在符合规范的部署中，root、adjudicator、merger、证据和许可密钥都在 Agent 环境之外。
密钥丢失是部署事故；恢复、轮换、撤销属于 root 仪式。

### 威胁边界

Change Harness 设计用于阻止 Agent 自审批、PR 自造证据、检查名称（check name）伪造、
批准 head 与落地树漂移、许可重放。它不防恶意的代码托管平台管理员、被攻破的
root key，或被攻陷的特权 runner。这些是明确的信任边界，不是沉默假设。见
[RFC](docs/rfc/0001-change-harness.md)、
[C0 与 root](docs/design/authority/c0-and-root.md)与
[许可与账本语义](docs/operations/gate/permit-and-ledger.md)。

## 现状

**预发布 · 目标态。** Change Harness 在私有仓库中开发，目标态端到端验证通过
后才开放。这是刻意的：我们不请你运行一个我们自己还没跑过的门禁。

当前实现状态和开放发现见[项目状态](docs/program-status.md)；发布门槛见
[发布门槛](docs/operations/gate/launch-gates.md)。本 README 的每条实质性
声明都对应其中一个 gate，状态明确标为 `verified`、`partial`、`open` 或
`blocked`。

| 维度 | 目标态 |
| --- | --- |
| **Forge** | GitHub、GitLab、Gerrit——首日 |
| **自主等级** | R0–R3，含评审 quorum；C0 root 审批 |
| **部署** | 自托管与托管——首日 |
| **接口** | CLI、API、远程控制台 |
| **控制** | 每部署一个 root；C0 宪法；签名证据与账本 |

“首日”指发布范围，不是当前可用性；当前 gate 状态见
[发布门槛](docs/operations/gate/launch-gates.md)。

### 平台支持

| 平台 | 原生接入 |
| --- | --- |
| GitHub | App-owned required check + merger App |
| GitLab | project integration + external status check（视版本可用） |
| Gerrit | Checks API / submit requirement（能力探测） |

> **最终态很简单：** Agent 全速前进，门禁保持确定性，root 留在人手里，
> 每一次变更都能解释清楚。

## 文档

- [文档索引](docs/README.md)
- [项目状态](docs/program-status.md)
- [发布门槛](docs/operations/gate/launch-gates.md)
- [RFC 0001：Change Harness](docs/rfc/0001-change-harness.md)
- [C0、内嵌 root 与可信门禁](docs/design/authority/c0-and-root.md)
- [角色与职责分离](docs/design/admission/role-contract.md)
- [许可与账本语义](docs/operations/gate/permit-and-ledger.md)
- [既有实践与标准采纳](docs/design/research/prior-art.md)
- [评审发现](docs/reviews/README.md)
- [已知缺口](docs/operations/known-gaps.md)
- [术语表](docs/glossary.md)
- [路线图](docs/roadmap.md)

## 技术栈

Change Harness 是 [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack)
的一员：用同一套信任模型，管住 Agent 需要被管住的三类对象。Agent 提议，
确定性门禁裁决，人持有 root，回执证明发生过什么。

| 项目 | 管什么 |
| --- | --- |
| [Zeren](https://github.com/Agentic-Harness-Stack/Zeren) | **动作**——为每个 Agent 动作授权，在一个出口执行 |
| [doc-harness](https://github.com/Agentic-Harness-Stack/doc-harness) | **文档**——AI 起草的文档在发出前先审计 |
| **change-harness** | **变更**——裁决 Agent 的变更能否落地 |

## 社区

开放时，仓库会同时启用 GitHub Discussions、带标签的 good first issues、公开
demo 仓库和设计伙伴计划。在此之前，安全评审和设计伙伴请求通过维护者沟通。

- [贡献](CONTRIBUTING.md)
- [行为准则](CODE_OF_CONDUCT.md)
- [治理](GOVERNANCE.md)
- [变更日志](CHANGELOG.md)
- [安全策略](SECURITY.md)

最有价值的评估路径是读 RFC 和评审发现，然后挑战威胁模型。好的 issue：
一条具体的门禁绕过或重放路径、一个被错误归级的 C0 路径、一个跨代码托管平台的
语义缺口、一个评审 prompt 注入场景、合并队列里的成本爆炸。

安全问题：请勿开公开 issue，见 [SECURITY.md](SECURITY.md)。

**如果你希望 Agent 快速前进但不持有钥匙，star 这个仓库并关注首个版本。**

## 许可

Apache-2.0，贡献采用 DCO sign-off。
