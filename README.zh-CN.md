<div align="center">
  <img src="docs/assets/change-harness.png" alt="Change Harness" width="112" />

# Change Harness

### Agent 时代的变更控制平面。

**让 Agent 自己合并变更，但不把仓库的钥匙交给它。**

Change Harness 站在 AI Agent 与代码托管平台之间：证明测试了什么，裁决什么可以落地，记录为什么——让自主性规模化，而不交出控制权。

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: preview" src="https://img.shields.io/badge/status-preview-orange.svg"/></a>
</p>

[**English**](README.md) · **简体中文**

[**为什么**](#瓶颈已经转移) · [**如何工作**](#如何工作) · [**你得到什么**](#你得到什么) · [**快速开始**](#快速开始) · [**现状**](#现状) · [**文档**](#文档)

</div>

## 瓶颈已经转移

**瓶颈已经不是写代码，而是信任。**

Agent 的产出速度已经超过任何团队的评审速度，而旧的控制手段是为人的吞吐设计的：

- **批准是一句结论。** “LGTM”和绿色检查就是授权——而 PR 里的一个 workflow
  往往自己就能造出那个绿色检查。
- **被批准的提交不是落地的树。** 一次 rebase、一次 squash，或者一个合并队列，
  就把批准的 head 变成了别的东西。
- **决定会蒸发。** 几个月后：这次合并是谁放的行、依据什么证据、用的是哪一版
  策略？答案躺在过期的 CI 日志里。

真正要问的不是“这个 PR 看起来对不对”，而是：

> **这个精确的变更是否被允许落地——由谁授权、落在哪棵树上、依据什么证据——
> 而且你之后还能验证吗？**

## 最终态

**每一次变更，都带着自己的案卷。**

人或者 Agent 提议。证据在变更之外采集。风险由真实策略和真实 diff 计算。
一张短时效许可授权一棵精确的树。另一个独立身份负责落地。追加式账本证明
发生过什么。

你不再是人肉合并队列。你成为宪法。

- **任何 Agent 都能提议。** 作者、厂商、模型、框架、来源都不是信任输入。
- **证据在 PR 之外产生。** 变更不能给自己打分。
- **许可只认一棵树。** 批准之后改动任何东西，许可立即失效。
- **merger 是独立身份。** Agent 永远拿不到合并凭据。
- **账本记得住。** 任何历史裁决都能重建、复验。
- **root 留在人手里。** 策略、密钥、撤销、冻结、预算。

最终态是一块控制平面，横跨 GitHub、GitLab 和 Gerrit——自托管或托管——
在哪儿都使用同一套策略、证据、许可和账本语义。

## 如何工作

```mermaid
flowchart LR
  A["人或 Agent 提议"] --> B["在 PR 之外采集证据"]
  B --> C{"策略 + 法定人数"}
  C -->|阻止| A
  C -->|通过| D["一次性许可<br/>绑定精确代码树"]
  D --> E["独立 merger"]
  E --> F[("追加式账本")]
```

1. **提议。** 任何 Agent、框架或人都可以发起变更。身份不是信任输入。
2. **证明。** 受信任的计算重新检查精确的 base、head 和 tree；用 base 测试跑
   head 代码，加上隐藏测试和策略检查；产出 PR 无法伪造的签名证据。
3. **许可。** 闸门签发一张一次性、短时效的许可，绑定将要落地的那棵树。
   base、head、tree、策略或证据任何一项变了，许可立即失效。
4. **留痕。** 独立 merger 只落地许可授权的内容。账本记录证据、策略、许可和
   最终树，之后仍可复验。

## 你得到什么

| 你得到的 | Change Harness 如何做到 |
| --- | --- |
| **以 Agent 的速度交付** | 默认不做逐变更人工审批；策略、证据和评审席法定人数决定。 |
| **钥匙不外借** | 两个身份：一个裁决，一个合并；Agent 两个都拿不到。 |
| **批准的是树，不是提交** | 许可绑定 base、head、tree、证据、策略和有效期。 |
| **任何决定都可重建** | 签名证据 + 哈希链账本；几个月后仍可复验。 |
| **人掌握关键控制权** | 离线 root、C0 路径、撤销、冻结、预算。 |
| **不被锁定** | 组合你已有的 Agent、CI 和签名工具；设计上对托管平台中立。 |

### 不是又一个 CI

Change Harness 不是 Agent 框架，不是测试运行器，也不替换你的代码托管平台。
它是两者之间的**授权与证据层**。

### 你握着的控制权

策略、风险等级、撤销、预算、冻结和离线 root 都在人手里。root、schema 和
gate workflow 属于 C0——只有 root 能授权。gate 代码、策略材料和构建输入都是
pin 的：改其中一个会移动 `root/gates.lock`，而它是 C0，所以整次变更是组合
意义上的 C0。Agent 无法修改裁决它的规则。

> **本参考仓库说明。** 本仓库目前没有可用的 root 私钥。它自己的 C0 变更由
> owner 按 ADR 0037 合并，不经过 root 审批路径；带 root 的 consumer 部署仍然
> 经过。`main` 保护缺口见 #672。

## 快速开始

需要 Python 3.12+，CLI 无运行时依赖。

**现在就能试，无需任何配置。** 以下命令在任何克隆上都能运行，不需要凭证、
App 或密钥：

```bash
pip install .
ch doctor                 # 就绪检查；PASS/WARN/FAIL，从不合并
ch observe --repo .       # 重新计算真实代码树的风险；只读
ch ui --no-open           # 127.0.0.1 上的本地仓库控制台
```

`ch observe` 从第一性原理重新计算策略风险并解释结果。在本仓库上，改动
`root/**`、`spec/**` 或 gate workflow 是 C0；改动被 pin 的 gate 代码、策略
材料或构建输入，会通过 `root/gates.lock` 成为组合意义上的 C0。这正是设计在
起作用——红色答案也是一个答案，绝不是静默放行。`authorizes_merge` 永远为
`false`。

`ch ui` 打开一个本地单列控制台，一次查看一个仓库：概览、接入和证据。它先
回答两个问题：**这个仓库被保护了吗，下一步该做什么？** 它从不读取 GitHub
token，从不创建 App、secret 或 root key。仓库视图只读；唯一的写入是本地
workspace registry（Add repo）和经过显式预览的本地 scaffold。敏感设置会以
终端命令形式给出。无头机器使用 `--no-open`；API 版本为 `/api/v1/*`。

生成控制台读取的保护快照：

```bash
ch protection refresh      # 观察本地/远端检查并写入快照
ch protection status       # 读取快照；不需要 token
```

**需要真正的准入控制时，接入你的仓库：**

```bash
ch onboard --repo owner/name         # 为你的仓库规划接入
ch onboard --repo owner/name --apply
```

接入过程会引导你创建两个 GitHub App（裁决与 merger）、完成授权，并写下 root
恢复短语。之后没有任何需要你逐变更批准的事。见
[接入指南](docs/operations/pilot.md)与
[GitHub App 配置](docs/operations/github-app-setup.md)。

需要跑完整测试套件的开发者请安装 test extras：
`python -m pip install -e ".[test]"`。见
[docs/operations/install.md](docs/operations/install.md)。

随时查看决定（只读，且从不授权合并）：

```bash
ch why <decision>            # 解释一次裁决
ch observe --repo .          # 展示仓库的裁决轨迹
```

## 现状

当前版本是 **v0.1 预览版**，仅支持 GitHub.com。R0 自动合并路径已验证；C0
root 审批路径已实现，但本参考仓库未走该路径（ADR 0037/0042）。R1–R3 需要
评审席法定人数，尚未启用。请只在你能从零重建的仓库上使用，并妥善保管 root
恢复短语——密钥丢失可能无法恢复。

| | 今天（v0.1 预览） | 最终态 |
| --- | --- | --- |
| **托管平台** | GitHub.com | GitHub、GitLab、Gerrit |
| **自主等级** | R0 自动合并已验证；C0 root 审批已实现 | R0–R3，含评审席法定人数 |
| **部署** | 自托管参考实现 | 托管或自托管 |
| **界面** | CLI、本地控制台 | CLI、API、远程控制台 |
| **控制** | 每部署一个 root；C0 宪法 | 同样，再加组织策略与预算 |

> **最终态很简单：** Agent 全速前进，闸门保持确定性，root 留在人手里，
> 每一次变更都能自证。

## 所属组织

Change Harness 是 [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack)
的一员：用同一套信任模型，管住 Agent 需要被管住的三个表面。Agent 提议，
确定性闸门裁决，人持有 root，回执证明发生过什么。

| 项目 | 管什么 |
| --- | --- |
| [Zeren](https://github.com/Agentic-Harness-Stack/Zeren) | **动作**——为每个 Agent 动作授权，在一个出口执行 |
| [doc-harness](https://github.com/Agentic-Harness-Stack/doc-harness) | **文档**——AI 起草的文档在发出前先审计 |
| **change-harness** | **变更**——裁决 Agent 的变更能否落库 |

## 文档

- [RFC 0001：Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0、内嵌 root 与可信闸门](docs/design/c0-and-root.md)
- [与作者无关的准入（ADR 0009）](docs/adr/0009-author-agnostic-admission.md)
- [许可与账本语义](docs/operations/permit-and-ledger.md)
- [业界对标与标准采纳](docs/design/prior-art.md)
- [项目状态](docs/program-status.md)
- [术语表](docs/glossary.md)
- [路线图](docs/roadmap.md)

## 评估与贡献

最有价值的评估路径是读 RFC 和评审发现，然后挑战威胁模型。好的 issue：
一条具体的闸门绕过或许可重放路径、一个被错误归级的 C0 路径、一个跨托管平台
的语义缺口、一个评审 prompt 注入场景、合并队列里的成本爆炸。

项目文件：[贡献](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md) · [治理](GOVERNANCE.md) · [变更日志](CHANGELOG.md)。

安全问题：请勿开公开 issue，见 [SECURITY.md](SECURITY.md)。

## 许可

Apache-2.0，贡献采用 DCO sign-off。
