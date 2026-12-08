<div align="center">
  <img src="brand/change-harness.png" alt="Change Harness" width="128" />

# Change Harness

**让 Agent 自己合并变更，但不把仓库的钥匙交给它们。**

Change Harness 是架在你的 AI Agent 与代码托管平台之间的一道准许闸门。
代码由 Agent 写，这个精确的变更能不能落库由 Change Harness 裁决——并留下依据。

<p>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"/></a>
  <a href="pyproject.toml"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue.svg"/></a>
  <a href="docs/program-status.md"><img alt="Status: preview" src="https://img.shields.io/badge/status-preview-orange.svg"/></a>
</p>

[English](README.md) · **简体中文**

[**快速开始**](#快速开始) · [**它做什么**](#它做什么) · [**你得到什么**](#你得到什么) · [**现状**](#现状) · [**文档**](#文档)

</div>

## 问题

Agent 写代码的速度已经超过你能评审的速度。瓶颈因此移动了：每个 Agent 写的 PR
仍在等一个人说“同意”，而当人一整天都在点“同意”时，他已经不再读了。

现有的控制手段是按人的吞吐设计的：

- **批准是一句结论。** “LGTM”和绿色检查就是授权——而 PR 里的一个 workflow
  往往自己就能造出那个绿色检查。
- **被批准的提交不是落库的那棵树。** 一次 rebase 或合并队列就把批准的 head
  变成了别的东西。
- **没人能还原那次决定。** 几个月后：这次合并是谁放的行、依据什么证据、
  用的是哪一版策略？答案躺在过期的 CI 日志里。

Change Harness 回答的是另一个问题：

> **这个精确的变更是否被允许落库——由谁授权、落在哪棵树上、依据什么证据——
> 而且你之后还能验证吗？**

## 它做什么

Change Harness 不写代码、不跑测试、不替换你的 CI。它组合你已经在用的
Agent、CI 和签名工具，补上它们缺的那一层：**授权与证据**。

配置完成后，一个 Agent 写的变更会自己走向合并。人的界面是策略和一把离线
root 密钥，而不是一排等着批准的 PR。

- **Agent 提议。** Agent 照常开 PR。
- **闸门裁决。** 证据在 PR 之外被采集并复核，风险由你的策略和真实 diff 算出，
  闸门签发一张**一次性、短时效、绑定到将要落库的那棵精确代码树**的许可。
- **另一个独立身份合并。** merger 持有 `contents: write`，只合并许可授权的
  内容。Agent 永远拿不到钥匙。
- **每个决定都留回执。** 追加式、哈希成链的账本记录谁提议、验证了什么、
  依据哪一版策略、最终落了哪个提交——任何一次过去的裁决都能事后复核。

## 你得到什么

**你不再逐个评审 PR，但你握着宪法。** 策略、风险分级、吊销、预算、冻结和
离线 root 都在人手里。root、schema 和 gate workflow 属于 C0——只有 root 才能
授权。闸门代码、策略材料和构建输入都是 pin 的：改其中一个会移动
`root/gates.lock`，而它是 C0，所以整次变更是组合意义上的 C0。Agent 无法修改
裁决它的规则。

> **Reference repository 说明。** 本仓库目前没有可用的 root 私钥。它自己的 C0
> 变更由 owner 按 ADR 0037 合并，不经过 root approval 路径；带 root 的 consumer
> 部署仍然经过。`main` 保护缺口见 #672。

| 原生控制手段 | Change Harness |
| --- | --- |
| 强制一个检查**名字** | 验证**证据是谁产生的、覆盖的是哪棵树** |
| “LGTM”即授权 | 只有证据和策略允许时才签发许可 |
| 决定躺在 CI 日志里 | 防篡改回执，几个月后仍可重新验证 |
| 人在合并回路里 | 人持有 root，Agent 在策略内合并 |

## 快速开始

需要 Python 3.12+，CLI 无运行时依赖。

**现在就试，无需任何配置。** 两条只读命令在任何克隆上都能运行，
不需要凭证、App 或密钥：

```bash
pip install .
cd change-harness        # 或任何你想查看的仓库
ch doctor                 # 就绪检查；PASS/WARN/FAIL，从不合并
ch observe --repo .       # 重新计算真实代码树的风险；只读
```

`ch observe` 从第一性原理重新计算策略风险并解释结果。在本仓库上它会给出
`BLOCKED` 和 `risk C0`：本仓库把自己的执行核心定为 C0，改动它需要走
root 准许路径。这正是设计在起作用——红色答案也是一个答案，绝不是静默放行。
`authorizes_merge` 永远为 `false`。

**需要真正的准许控制时，再接入你的仓库：**

```bash
ch onboard --repo owner/name    # 为你的仓库规划接入
ch onboard --repo owner/name --apply
```

接入过程会引导你创建两个 GitHub App（裁决与 merger）、完成授权、并写下 root
恢复短语。之后没有任何需要你逐 PR 批准的事。见
[接入指南](docs/operations/pilot.md)与
[GitHub App 配置](docs/operations/github-app-setup.md)。

随时查看决定（只读——这些命令从不授权合并）：

```bash
ch why <decision>            # 解释一次裁决
ch observe --repo .          # 导出仓库的裁决轨迹
```

## 现状

v0.1 仅支持 GitHub.com。R0 自动合并与 C0 root 准许路径已在真实仓库上验证。
R1–R3 自动合并需要评审席法定人数，尚未启用。请只在你能从零重建的仓库上使用，
并妥善保管 root 恢复短语——密钥丢失可能无法恢复。

## 所属组织

Change Harness 是 [Agentic Harness Stack](https://github.com/Agentic-Harness-Stack) 的一员。
同一个标识，每个项目一处形状变化：**一个环与一条缰绳——驾驭强大的力量。**
栈里每个项目共享同一个理念：Agent 提议，确定性闸门裁决，人持有 root，
回执证明发生过什么。

| 项目 | 管什么 | 标识 |
| --- | --- | --- |
| [Zeren](https://github.com/Agentic-Harness-Stack/Zeren) | **动作**——为每个 Agent 动作授权，在一个出口执行 | <img src="brand/zeren.png" width="40" alt="Zeren" /> 许可结点 |
| [doc-harness](https://github.com/Agentic-Harness-Stack/doc-harness) | **文档**——AI 起草的文档在发出前先审计 | <img src="brand/doc-harness.png" width="40" alt="doc-harness" /> 页面折角 |
| **change-harness** | **变更**——裁决 Agent 的变更能否落库 | <img src="brand/change-harness.png" width="40" alt="change-harness" /> 合并汇合点 |

## 文档

- [RFC 0001：Change Harness v0.1](docs/rfc/0001-change-harness.md)
- [C0、内嵌 root 与可信闸门](docs/design/c0-and-root.md)
- [与作者无关的准许（ADR 0009）](docs/adr/0009-author-agnostic-admission.md)
- [许可与账本语义](docs/operations/permit-and-ledger.md)
- [业界对标与标准采纳](docs/design/prior-art.md)
- [项目状态](docs/program-status.md)
- [路线图](docs/roadmap.md)

## 评估与贡献

有价值的评估路径是读 RFC 和评审发现，然后挑战威胁模型。好的 issue：
一个具体的闸门绕过或许可重放路径、一个被错误归级的 C0 路径、一个跨托管平台的
语义缺口、一个评审 prompt 注入场景、合并队列里的成本爆炸。

项目文件：[贡献](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md) · [治理](GOVERNANCE.md) · [变更日志](CHANGELOG.md)。

安全问题：请勿开公开 issue，见 [SECURITY.md](SECURITY.md)。

## 许可

Apache-2.0，贡献采用 DCO sign-off。
