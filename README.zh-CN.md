<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness 标志：带锁的代码括号封闭框" width="112" height="112" />

# Change Harness

### 面向智能体变更的合并闸门

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: pre-alpha" src="https://img.shields.io/badge/status-pre--alpha-orange.svg"/></a>
</p>

**[English](README.md)** · **简体中文**

[为什么需要](#为什么需要) · [如何工作](#如何工作) · [快速开始](#快速开始) · [能力](#核心能力) · [与其他方案的关系](#与其他方案的关系) · [信任模型](#信任模型) · [文档](#文档)

</div>

具体而言，Change Harness 是面向代码变更的**合并闸门与授权/证据层**——不是 merge queue，也不是 test runner；它决定一棵候选树是否允许进入合并，以及为什么。当智能体大规模参与软件开发，它在代码合并这一环节回答一个问题：将要落地的这棵精确代码树，是否经过独立验证、由谁授权、依据什么证据，以及事后能否复验。

变更能否落地，不取决于智能体的身份或它给出的状态检查，而取决于在变更之外独立采集的证据、与实际代码严格绑定的一次性授权，以及人类保留的最高权限。每一次裁决都被签名记录。

<div align="center">
  <img src="docs/assets/agentic-harness-stack-hero.jpg" alt="智能体在带锁、受策略约束的封闭空间内工作" width="720" />
</div>

## 为什么需要

智能体把代码产出的速度提高了一个数量级，也让原本为人类开发者设计的代码准入机制暴露在新的风险中：

- **人工评审成为瓶颈。** 智能体可以在短时间内提交大量合并请求，评审队列的增长速度超过处理速度。
- **状态检查不再天然可信。** 合并请求可以携带自己的工作流，而工作流能够影响甚至直接产生用于放行的检查结果；运行在待审代码上的 CI，本身处在被审查对象的控制范围内。
- **批准的内容与落地的内容可能不一致。** 一次变基、压缩或合并队列操作，会让已批准的版本指向另一棵代码树。
- **裁决难以追溯。** 一段时间之后，“谁批准了这次变更、依据什么证据、适用哪版策略”，往往只能从过期的日志里拼凑。

因此，需要回答的问题不是“这个请求看起来对不对”，而是“将要落地的这棵精确代码树，是否被授权、由谁授权、依据什么证据，以及事后能否验证”。

## 如何工作

```mermaid
flowchart LR
  accTitle: 变更准入流程
  accDescr: 受信任环境在变更之外取证，策略结合评审给出裁决，签发绑定精确代码树的一次性许可，由独立身份合并并写入签名账本。
  A["变更提议"] --> B["在变更之外独立取证"]
  B --> C["策略裁决与评审"]
  C --> D["一次性许可<br/>绑定精确代码树"]
  D --> E["独立身份合并"]
  E --> F[("签名哈希链账本")]
```

整个准入分为四步：

1. **取证。** 由受信任的环境而非待审代码，基于基线和目标版本重新计算实际差异，运行基线测试、隐藏测试和策略检查，产出待审代码无法自行生成或签名的证据。
2. **裁决。** 策略根据变更触及的路径确定风险等级，结合评审意见给出裁决。智能体的来源、模型和厂商都不是授权依据。
3. **授权。** 门禁签发一次性、短时效的许可（permit），绑定基线、目标版本、结果代码树、证据摘要、策略摘要和有效期；任何一项不匹配，许可在合并前失效。
4. **落地与留痕。** 独立的合并身份在确认许可、裁决和代码树一致后执行合并；签名的哈希链账本（ledger）记录裁决与最终代码树，可供回放。

职责分离是这套机制的关键：签发裁决（verdict）的身份不能执行合并，执行合并的身份不能签发裁决；智能体不持有根权限（root）、证据、许可或合并密钥。门禁从受信任的主干运行，不从待审变更运行，待审代码无法给自己放行。

## 快速开始

项目当前处于预发布阶段，Python 包尚未发布到 PyPI，因此需从源码运行。公共容器镜像已统一发布为 `ghcr.io/agentic-harness-stack/change-harness`（按 digest 固定），其中包含 CLI、消费者 workflow bundle、角色服务和可选 control plane；部署 profile 见 [deploy/README.md](deploy/README.md)。核心 CLI 仅依赖 Python 3.12 标准库，没有第三方运行时依赖。

```bash
git clone https://github.com/Agentic-Harness-Stack/change-harness.git
cd change-harness
pip install -e .
```

只读检查，不会修改内容，也不会执行合并：

```bash
ch doctor              # 检查当前仓库的接入就绪情况
ch observe --repo .    # 基于实际差异重新计算风险，只读
ch ui                  # 启动本地只读控制台（127.0.0.1）
```

接入一个仓库，默认只规划、不写入：

```bash
ch onboard --repo owner/name
ch onboard --repo owner/name --apply
```

解释一次裁决，只读且不授权：

```bash
ch why <变更路径> --policy policies/change-harness.policy.json
```

接入会生成根权限脚手架并运行就绪检查。创建 GitHub 应用（裁决与合并两个独立身份）以及离线根权限仪式，仍需人工显式完成，见[接入指南](docs/operations/start/pilot.md)与[GitHub 应用配置](docs/operations/start/github-app-setup.md)。GitLab 和私有 Gerrit 是目标/部分实现适配器：它们遵循同一套与宿主无关的许可、账本和根权限契约，但不使用 GitHub 应用身份。边界、预检与剩余缺口见[私有 GitLab](docs/operations/providers/gitlab-self-hosted.md)与[私有 Gerrit](docs/operations/providers/gerrit-private.md)。

## 核心能力

| 能力 | 如何实现 |
| --- | --- |
| 跟得上智能体的产出速度 | 由策略、证据和评审决定准入，而不是堆积逐变更的人工审批队列。 |
| 授权精确到代码树 | 许可只认将要落地的那棵树；基线、目标、树、策略或证据变化，许可立即失效。 |
| 智能体不掌握密钥 | 智能体不持有根权限、证据、许可或合并密钥；裁决与合并身份彼此隔离。 |
| 裁决可复验 | 签名证据加哈希链账本，在材料保留期内可随时回放、重新验证。 |
| 人类保留最终控制权 | 离线根权限、最高风险路径、撤销、冻结和预算，均由部署所有者掌握。 |
| 不形成厂商锁定 | 与现有 CI、规则和签名工具组合使用；同一套准入模型可跨 GitHub、GitLab、Gerrit。 |

### 不是又一个 CI

面向平台、DevEx 和安全团队，Change Harness 不是智能体框架，不是测试运行器，也不替代代码托管平台。它位于这些工具之间，专门处理“授权”和“证据”：测试仍由现有 CI 执行，准入规则仍由平台承载，而 Change Harness 证明将要落地的那棵树经过了什么验证、由谁授权。

## 与其他方案的关系

| 能力 | 规则集 / 合并队列等原生方案 | Change Harness |
| --- | --- | --- |
| 授权精确的落地代码树 | 部分 | **是** |
| 证据在变更之外产生 | 否 | **是** |
| 裁决身份与合并身份分离 | 否 | **是** |
| 裁决记录可回放 | 部分 | **是** |
| 人类掌握的根权限与最高风险路径 | 否 | **是** |

规则集、合并队列、合并列车、提交要求、来源证明（provenance）和策略引擎都继续使用，Change Harness 将它们收束为同一次准入决策。规则集回答“某个检查是否通过”，Change Harness 回答“将要落地的那棵树上究竟验证了什么、由谁授权、为什么”。

与绑定特定可信硬件的重型智能体安全平台不同，Change Harness 不依赖专用 CPU、DPU 或可信硬件，以命令行优先、厂商中立的方式交付，在任意代码托管平台上即可落地，并可与硬件信任根方案组合使用。

对比反映 2026 年 12 月的原生/默认能力，配置与附加组件可能改变结果。以下情形不建议使用：不使用智能体编写变更且无审计要求；无法控制代码托管平台的管理层；只需要候选树测试，原生合并队列已足够。

## 信任模型

**角色与职责：**

| 角色 | 职责 | 不能做 |
| --- | --- | --- |
| 提议者（Author） | 发起变更 | 批准或合并 |
| 评审者（Reviewer） | 为对应风险等级签署意见 | 合并 |
| 验证者（Verifier） | 运行可信测试、产出证据 | 签发裁决 |
| 裁决者（Adjudicator） | 发布裁决检查 | 合并 |
| 合并者（Merger） | 验证并合并已授权的许可 | 签发裁决 |
| 根权限（Root） | 制定策略、密钥、撤销、冻结、预算 | 不参与逐变更评审 |

**风险分级：**

| 等级 | 典型范围 | 准入方式 |
| --- | --- | --- |
| R0-preview | 文档、测试、带来源证明的依赖更新 | 确定性自动合并，仅作为预览路径 |
| R1 | 非保护代码的小幅变更 | 一名注册评审者加验证证据 |
| R2 | 普通代码、契约、模式、部署配置 | 两个不同 seat；独立性为 claimed，只有 registry 证据才 verified |
| R3 | 安全、认证、发布、基础设施 | owner + independent/security seat，需验证 trust-domain 独立性，并加 root 签署的 R3 grant |
| C0 | 根权限、规范、`.github/workflows/**` | 逐变更 root 审批加两个 C0 席位，拒绝常设授权，永不自动合并 |

兼容策略/API 仍使用 R0–R3 标签。目标态风险等级是 R1–R3；R0 是当前 v0.1 预览，不是通用授权类。C0 是权威类，不是数字风险等级：`root/**`、`spec/**` 和 `.github/workflows/**`。被 pin 的 gate 输入属于 R2，pin 移动时会因组合而成为 C0。参考部署仍是 R0-preview（见「现状」）。风险由门禁根据真实 diff 和策略计算，变更不能自行选择。

**威胁边界：** Change Harness 在 R2+ 用于阻止智能体自审批、变更自造证据、检查名称伪造、批准版本与落地树漂移以及许可重放；R1 是条件性风险接受，明确接受同 operator 自审的残余风险。它不防御恶意的代码托管平台管理员、被攻破的根权限密钥或被攻陷的特权运行器，这些是明确划定的信任边界，而非隐含假设。详见 [RFC 0001](docs/rfc/0001-change-harness.md)、[C0 与根权限](docs/design/authority/c0-and-root.md)与[许可与账本语义](docs/operations/gate/permit-and-ledger.md)。

## 文档

- [用户手册](docs/user-guide.md)
- [文档索引](docs/README.md)
- [项目状态](docs/program-status.md)
- [发布门槛](docs/operations/gate/launch-gates.md)
- [RFC 0001：Change Harness](docs/rfc/0001-change-harness.md)
- [C0 与根权限](docs/design/authority/c0-and-root.md)
- [角色与职责分离](docs/design/admission/role-contract.md)
- [许可与账本语义](docs/operations/gate/permit-and-ledger.md)
- [术语表](docs/glossary.md)
- [路线图](docs/roadmap.md)
- [评审发现](docs/reviews/README.md)

## 社区与贡献

Change Harness 是 [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack) 的一员，同一套信任模型分别覆盖智能体的动作、文档与代码变更。

仓库开放时将启用 GitHub Discussions、good first issue、公开演示仓库和设计伙伴计划。在此之前，安全反馈与设计伙伴沟通通过维护者进行。

- [贡献指南](CONTRIBUTING.md)
- [行为准则](CODE_OF_CONDUCT.md)
- [治理](GOVERNANCE.md)
- [安全策略](SECURITY.md)
- [变更日志](CHANGELOG.md)

安全问题请勿提交公开 issue，按 [SECURITY.md](SECURITY.md) 处理。

## 许可

Apache-2.0，贡献采用 DCO 签署。
