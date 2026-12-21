# 部署与试用体验：从 60 秒演示到 R0 强制执行

> Current-state correction (2026-12-10): release workflows now exist, `ch ui` has previewed scaffold/workspace writes, and the CLI has additional commands (`ui`, `protection`, `reviewer setup`, `server`, `adopt`, `r3`, `pin`). Section 1 is a 2026-12-07 historical friction snapshot; the Tier 2/3/4 plan remains target.


> 状态：设计提案（部分实现；Tier 0/1 仍未闭环），2026-12-07。
> 更新 2026-12-10：v0.1 仍不实现 hosted control plane（ADR 0040）；final-state
> target 改为同仓库 service package/runtime（ADR 0041/0043），本页早先的
> “生产服务必须独立 repo”已删除。
> 范围：GitHub.com 首个路径。
> 关系：本文把 [Provisioning and onboarding](provisioning-and-onboarding.md) 的北向目标
> 落成可执行的命令、状态机、安全边界、发布工程和验收标准；它不改变 admission
> 信任模型，也不让 onboarding 层成为新的授权路径。

## 0. 结论

今天，一个用户要看见 Change Harness 的价值，最短路径并不是 60 秒：

- 先克隆仓库，创建 Python 3.12 虚拟环境，`pip install .`；包不在 PyPI，
  根 `Dockerfile` 的未构建 proposal 已移除；唯一产品镜像是
  [deploy/control-plane/Dockerfile](../../../deploy/control-plane/Dockerfile)。
- `ch observe` 能在任意仓库上只读地重算风险，但它输出的是风险摘要，不是
  “许可 → 消费 → 合并 → 回执”的完整故事（`src/change_harness/cli/audit.py`）。
- 想看见回执与拒绝，要读 `examples/offline-receipt/`，装 cosign，再手工拼
  digest 参数（[README](../../../examples/offline-receipt/README.md) 第 8–13 行）。
- 真正的接入被生产身份挡住：2 个 GitHub App 手工创建（10–15 分钟）、10 个
  secret、离线 root ceremony、ruleset；`ch onboard` 只做 scaffold/audit，
  明确不联网、不创建 App、不碰 key（`src/change_harness/cli/onboard.py:1-33`）。

本文设计一条 **四级信任阶梯**，每一级独立可用、独立可验证，且绝不把低一级
误称为高一级。Tier 0–2 的 first-value 流程、指标和升级边界见
[first-value.md](first-value.md)。

R0 在这里表示 **current v0.1 preview（Tier 3）**，不是 Design Contract 的目标风险类；
目标风险是 R1–R3，C0 是 authority class。Tier 3 的“R0 可自动合并”不得被读成
一般 R0 authority。

| 层级 | 一句话 | 时间 | 凭证 | 命令 |
|---|---|---|---|---|
| **Tier 0 Demo** | 在临时目录里看见允许、拒绝、回执、篡改与重放 | 60 秒 | 无 | `ch demo` |
| **Tier 1 Observe** | 在你自己的仓库上只读体检，得到下一步 | 2 分钟 | 无 | `ch observe` / `ch doctor` |
| **Tier 2 Shadow** | 在真实 PR 上得到风险报告，不改设置、不装 App | 10 分钟 | GitHub 仓库 | `ch onboard --tier shadow` |
| **Tier 3 Enforce R0** | 自己的 root、两个 App、可自动合并的闸门 | 约 30 分钟 | 2 次 App 安装点击 + 1 次 root 恢复确认 | `ch onboard` |
| **Tier 4 R1+** | 明确不开放 | — | — | `ch onboard` 会说 “blocked” |

### Tier necessity matrix

这张表回答“这一层到底为什么存在、最低需要什么、绝不能要求什么、还缺什么”。
它不是实现状态；Current/Target 以页面状态头为准。

| Tier | 用户得到什么 | 最低设计/产品构件 | 绝不能要求 | 当前缺口 / 延后 |
|---|---|---|---|---|
| **Tier 0 Demo** | 60 秒看见 allow/deny/回执/篡改/replay | 复用生产 policy/verify/permit/ledger 的合成 demo；明确标注真实/合成；无状态 | 账号、App、root、GitHub、Docker、Python | `ch demo` 仍是 target；Tier 0 尚未闭环 |
| **Tier 1 Observe** | 2 分钟在本地仓库得到风险摘要和下一步 | `ch observe` / `ch doctor`；只读；本地 policy/verify 输出 | GitHub 写权限、App、root、secrets | Tier 1 体验/指标仍是 target；不得把摘要冒充完整裁决 |
| **Tier 2 Shadow** | 10 分钟在真实 PR 得到风险报告，不改设置 | 单 workflow shadow；公开上游零 secret；私有上游只读 checkout 凭证 | App、root、签名 key、enforce、required check | Shadow 不得发布 `change-harness/verdict` success；私有上游需明说 token |
| **Tier 3 Enforce R0** | 自己的 root/App/ruleset，exact-tree gate | 两个 App、environment/secrets、root ceremony、ruleset、canary | hosted control plane、R1+、手工逐 PR 审批 | R0 可自动合并；R1+ 仍 blocked；root/规则集是部署 gate |
| **Tier 4 R1+** | 明确不开放 | reviewer seat registry、evidence/quorum、root 生命周期 | 任何“已开放”暗示 | 保持 blocked；需要 P1 设计与部署证据 |

从“今天要做什么”到“设计后要做什么”：

| 今天（约 12–20 个手工步骤） | 设计后（4 条命令 + 3 次确认） |
|---|---|
| 克隆、venv、pip install、读 install.md | `uvx change-harness demo` |
| 读 offline-receipt、装 cosign、拼 digest | `ch demo` 自动完成 |
| 读 operations/README、bootstrap、doctor | `ch observe --repo .` |
| 创建 2 个 App、复制 6 个值、建 environment、传 10 个 secret | `ch onboard --tier shadow`（不碰这些）或 `ch onboard`（自动创建/上传） |
| 离线 PowerShell ceremony、填 9 个占位、签名 | `ch onboard` 的 root kit/result 两段式 |
| 手工 ruleset、开两个 canary、读 ledger | `ch onboard` 的 rules/canary/report 阶段 |

支撑这张表的是四个设计决定：

1. **Demo 先行，而不是安装先行。** `ch demo` 必须复用生产裁决模块
   （policy / verification / permit / ledger / verify），只把 forge、时钟、
   密钥合成化，并在输出里逐项标注“真实/合成”。
2. **一条状态机，而不是一份清单。** `ch onboard` 是
   `discover → scaffold → environment → apps → signing-keys → root → rules →
   canary → report` 的 plan/apply/verify 状态机，可恢复、幂等、每步有观测。
3. **消除复制粘贴，而不是消除平台同意。** GitHub App manifest flow 负责创建
   App、回调安装、校验权限；environment/secrets 自动上传；root ceremony 跨平台
   并支持离线 kit/result 两段式。平台强制的那两次安装点击仍然保留，并如实说明。
4. **发布是产品的一部分。** PyPI trusted publishing、签名的 wheel/sdist、GHCR
   镜像、devcontainer/Codespaces；CI 必须真的构建 Dockerfile 并跑 `ch demo`。
   仓库自己的规则是“没有观测的声明不是声明”，这条规则也必须适用于分发。

## 1. 现状：摩擦清单（代码事实）

### 1.1 安装与分发

| 摩擦 | 证据 | 用户感受 |
|---|---|---|
| 包不在 PyPI，必须先有源码 checkout | [README](../../../README.md) 第 81–91 行；[pyproject.toml](../../../pyproject.toml) 第 7 行版本仍是 `0.1.0.dev0` | 想试之前先做环境工程 |
| 要求 Python 3.12+ | [install.md](../../operations/start/install.md) 第 7–9 行；`pyproject.toml` 第 10 行 | 老系统/常见发行版直接卡住 |
| root Dockerfile 曾是未构建 proposal | 已移除；唯一**已发布**产品镜像来自 [deploy/control-plane/Dockerfile](../../../deploy/control-plane/Dockerfile)；仓库另有 signer/control-plane 预览 Dockerfile | 不能把容器当作可信安装路径，除非 CI 真实构建 |
| 没有 release/deploy/rollback 自动化 | [operations/README.md](../../operations/README.md) 第 57–64 行 | 没有可复现的试用版本 |
| 没有 `uvx`/`pipx`/devcontainer/Codespaces 路径 | 仓库内无 `.devcontainer/`；无 publish workflow | 每个用户自己发明安装方式 |

### 1.2 试用

| 摩擦 | 证据 | 用户感受 |
|---|---|---|
| 没有 `ch demo` | `cli.py` 的子命令表：`verify/why/observe/self-review/runtime/profile/verify-profile/consume/consumer-apply/bootstrap/plan/apply/doctor/onboard/version/root`（`src/change_harness/cli/main.py`） | 没有“先看见再决定”的入口 |
| `ch observe` 只给风险摘要 | `src/change_harness/cli/audit.py`；在本仓库输出 `BLOCKED` + `risk C0` | 不知道 permits/ledger 长什么样 |
| 离线回执需要 checkout + cosign + 手拼 digest | `examples/offline-receipt/README.md` 第 8–13、20–30 行 | 试用门槛高于理解收益 |
| shadow check 已改为 `change-harness/shadow` / `neutral`（2026-12-14） | `.github/workflows/change-harness-verdict.yml` 的 shadow 步骤 | 不再冒充 verdict；App 绑定的 `change-harness/verdict` 仍只由 adjudicator 发布 |
| shadow 只跑 preflight，不展示风险 | `.github/workflows/change-harness-pr.yml` 的 shadow 分支 | 看不到真正有价值的分类结果 |

### 1.3 接入

| 摩擦 | 证据 | 用户感受 |
|---|---|---|
| 2 个 App 手工创建，10–15 分钟，复制 6 个值 | [github-app-setup.md](../../operations/start/github-app-setup.md) 第 8、31–99 行 | 容易错、不可恢复 |
| 没有自动校验 App 是否存在/安装/权限正确 | 同上第 101–123 行 | 第一个症状是 verdict check 不出现 |
| GitHub 没有安装 App 的 API | 同上第 125–137 行；两次点击是平台边界 | 文档如实，但体验仍重 |
| root ceremony 只有 PowerShell + cosign | [consumer-root.md](../../operations/start/consumer-root.md) 第 98–114 行 | Linux/macOS 用户被排除 |
| 10 个 secret 由独立 operator 脚本上传 | [bootstrap.md](../../operations/start/bootstrap.md) 第 46–57、66–99 行 | 需要 token、PyNaCl、secret 目录 |
| `ch onboard` 不创建 App、不联网、不碰 key | `src/change_harness/cli/onboard.py:1-33`；写入阶段只有 `root-scaffold`、`profile` | 用户停在“脚手架已生成” |
| 规则/环境有 `consumer-apply`，但没串进 onboard | `src/change_harness/hosts/github_settings.py` 已实现 plan/apply | 用户要自己知道先跑哪个 |

### 1.4 恢复与反馈

| 摩擦 | 证据 | 用户感受 |
|---|---|---|
| doctor 只读，没有 `--fix`/`status`/`next` | [doctor.md](../../operations/start/doctor.md) | PASS 之后不知道下一步；FAIL 之后回文档找命令 |
| 没有统一错误码/错误目录/support bundle | 各脚本各自打印 | 失败不可诊断、不可上报 |
| 没有“我在哪一级”的状态 | `ch onboard` 每次重新探测、不持久化 | 中断后重来 |

### 1.5 文档

| 摩擦 | 证据 | 用户感受 |
|---|---|---|
| 7 个入口：README → install → bootstrap → github-app-setup → consumer-root → doctor → pilot | [operations/README.md](../../operations/README.md) 第 20–34 行 | 不知道该读哪一篇 |
| required check 名字不一致：代码是 `change-harness/verdict`，部分文档写 `<adjudicator-slug>/verdict` | `gate/github/check_run.mjs:7`、`src/change_harness/hosts/github_settings.py` 的 `REQUIRED_CHECK` 对比 [consumer-root.md](../../operations/start/consumer-root.md) 第 319–327 行 | 配置了错误的 required check |
| 北向目标没有对应命令 | [provisioning-and-onboarding.md](provisioning-and-onboarding.md) 第 173–184 行 | 设计读起来对，做起来无路 |
| 声明与观测有差距 | root Dockerfile 已移除；deploy image 仍需真实构建证据；release 未自动化；[known-gaps.md](../../operations/known-gaps.md) | 项目自己的可信度被削弱 |

### 1.6 四个断点

1. **价值不可见**：没有 demo，用户先看到的是安装说明。
2. **试用被生产身份挡住**：shadow 本不需要 App/secret/root，却没有独立路径。
3. **手工步骤不可恢复**：App、secret、root、ruleset 都是“一次做完”，没有状态机。
4. **分发不可复现**：没有 release、镜像、devcontainer，试用版本无法被证明。

## 2. 目标、非目标与不变量

### 2.1 目标

- **G1**：60 秒内看见“允许 + 拒绝 + 回执 + 篡改失败”，0 凭证、0 网络。
- **G2**：10 分钟内在真实 PR 上看见风险报告，0 secret、0 设置写入。
- **G3**：约 30 分钟完成 R0 enforce，只保留 2 次 App 安装点击 + 1 次 root
  恢复确认；没有 ID/密钥的复制粘贴。
- **G4**：任何阶段失败可恢复；任何“完成”都有观测；任何“未完成”都有 next。
- **G5**：分发可复现：PyPI/wheel/镜像/devcontainer 都能运行同一个 demo。
- **G6**：不改变裁决语义；onboarding 层不是新的 authority。

### 2.2 非目标

- 不启用 R1–R3；`ch onboard` 必须明确拒绝并解释原因。
- v0.1 不实现 hosted control plane、多租户服务、仪表盘；final-state target 见 ADR 0041/0042/0043，当前仍不实现；target service 与 core 同仓库、同 build（ADR 0043），但尚未 cutover。
- 不承诺零点击安装 GitHub App；平台没有这个 API。
- 不让 root 私钥进入仓库、CI、日志或 agent context。
- 不替代 GitHub ruleset/environment/checks 的语义。
- 不在 v0.1 做 GitLab/Gerrit 的 onboarding（核心是 provider-neutral，但首个
  onboarding adapter 只做 GitHub）。

### 2.3 不变量

| # | 不变量 | 落地方式 |
|---|---|---|
| I1 | 决定仍由 `policy`/`verify`/`permit`/ledger 产生 | onboarding 只编排，不实现第二套裁决；demo 复用生产模块 |
| I2 | root per deployment | 拒绝 `root/self-hosted.json`；不继承工厂 App/trustee/fingerprint；生成物扫描工厂标识 |
| I3 | root 私钥离线 | ceremony 在离线机器；仓库只写公钥/摘要；`ch root sign` 需要 TTY + 明确确认 |
| I4 | 网络写操作 plan → apply；secret 不回显、不落盘、不进 argv | 每个阶段有 plan/apply/verify；secret 只在内存；日志用名字不用值 |
| I5 | 平台强制的 consent 如实说明 | 两次安装点击写进 UI 和文档，不假装成 API |
| I6 | “可用”必须有观测 | 每个发布声明对应 CI job；没有观测的标注 proposal |

## 3. 四级信任阶梯

```mermaid
flowchart LR
  T0["Tier 0<br/>ch demo<br/>0 凭证"] --> T1["Tier 1<br/>observe / doctor<br/>只读"]
  T1 --> T2["Tier 2<br/>shadow<br/>1 个 workflow"]
  T2 --> T3["Tier 3<br/>enforce R0<br/>自己的 root + 2 App"]
  T3 -. "明确 blocked" .-> T4["Tier 4<br/>R1+"]
```

| 维度 | Tier 0 Demo | Tier 1 Observe | Tier 2 Shadow | Tier 3 Enforce R0 |
|---|---|---|---|---|
| 用户动作 | 运行一条命令 | 运行一条命令 | 提交一个 workflow | 跑向导 + 两次浏览器安装 |
| 工具动作 | 本地裁决链演练 | 重算风险/就绪 | 在 PR 上出风险报告 | 创建身份、上传 secret、配置规则、跑 canary |
| 证明了什么 | 裁决链的形状、拒绝、回执、防篡改 | 你的树会被如何分类 | 真实 PR 的分类结果 | 精确树上的许可、合并、账本 |
| 没证明什么 | 真实 forge/身份/签名（无 cosign 时） | 证据、许可、合并 | 证据、许可、合并、required check | R1+、生产级托管 |
| 网络 | 无 | 默认无 | GitHub Actions | GitHub API |
| 凭证 | 无 | 无 | 无 secret（公开上游时） | token + 2 次安装 + root 恢复确认 |
| 退出标准 | 2 allowed / 2 refused / tamper / replay | 恰好一条 next 命令 | 报告 artifact + job summary | 正 canary 合并、负 canary 拒绝、账本事件 |
| 命令 | `ch demo` | `ch observe` / `ch doctor` | `ch onboard --tier shadow` | `ch onboard` |

**为什么是这个顺序。** 每一级都独立有价值，且不存在“必须完成上一级才能获得
本级价值”的死锁：Tier 0 不需要仓库，Tier 1 不需要 GitHub，Tier 2 不需要
App/secret/root。信任只向上增加；低一级的任何输出都带 `authorizes_merge:
false` 或 `mode: shadow`，不允许被误读为高一级。

## 4. Tier 0：`ch demo`

### 4.1 目标

在临时目录里，用一条命令展示四件事：

1. **允许**：docs-only 变更 → R0 → 验证计划/结果 → evidence bundle →
   permit（短 TTL）→ consume 一次 → 本地模拟合并 → 回执验证 PASS。
2. **拒绝**：改动裁决核心（C0 路径）→ 无 permit，`C0 change requires root
   approval`。
3. **篡改**：改一个字节的 evidence / permit / ledger → digest 或签名失败。
4. **重放**：同一个 permit 第二次 consume → `REPLAY: permit was already
   consumed`。

输出最后必须落在：

```
Tier 0 只演示裁决链，不产生任何真实授权。
下一步：
  ch observe --repo <你的仓库>       # 2 分钟，只读
  ch onboard --tier shadow           # 10 分钟，真实 PR 上的风险报告
```

### 4.2 必须复用生产模块

`ch demo` 不允许自己实现一套“演示版规则”。它必须调用：

| 环节 | 复用模块 |
|---|---|
| 风险分类 | `change_harness.policy.classify` / `evaluate_git` |
| 验证计划 | `change_harness.verification.load_profile` / `plan` |
| 验证报告 | `change_harness.verification_report` |
| 证据/工件 | `change_harness.artifact` |
| permit | `change_harness.permit.build_permit` |
| 本地账本 | `change_harness.ledger.LocalLedger` |
| 回执验证 | `change_harness.verify.verify_documents` |
| 签名（可选） | `change_harness.signature.CosignVerifier` |

只有 forge、时钟、密钥、测试计数是合成的；输出逐项标注。合成项至少包括：
`ci_oidc`（没有真实 token 交换）、测试计数、GitHub App/installation id、
`root_fingerprint`。这与 [offline-receipt](../../../examples/offline-receipt/README.md)
的“真实/合成”表保持一致。

### 4.3 场景脚本

1. 在临时目录 `git init`，写一个最小 Python 项目、一个 R0 docs 文件、一个
   C0 路径（例如 `src/change_harness/verification/permit.py` 的同名占位文件）、一个
   verification profile、一个 policy overlay。
2. 提交 base。
3. 场景 A：修改 docs 文件；运行 profile；生成 evidence；issue permit；
   `LocalLedger.consume`；更新本地 `main` ref（模拟合并）；验证回执。
4. 场景 B：修改 C0 文件；分类为 C0；`consume`/`verify` 拒绝；不更新 ref。
5. 场景 C：复制场景 A 的产物，改一字节；验证失败。
6. 场景 D：对场景 A 的 permit 再 consume 一次；拒绝。
7. 汇总为一张表，并以 `--json` 输出。

### 4.4 输出示例

```
Change Harness demo (local, no network)
────────────────────────────────────────────────────────────────────
[1/4] docs/guide.md              R0   verify PASS   permit issued
                                       consumed once   merge (local)   receipt PASS
[2/4] src/change_harness/verification/permit.py C0 REFUSED: root approval required
[3/4] tampered evidence bundle        FAIL: digest mismatch + signature failure
[4/4] permit replay                  REFUSED: already consumed
────────────────────────────────────────────────────────────────────
2 allowed, 2 refused. Every decision was recorded in a local hash-chained ledger.
This is a rehearsal: no GitHub, no real identity, no merge authority.
Next: ch observe --repo .    then    ch onboard --tier shadow
```

### 4.5 参数、退出码、测试

| 参数 | 含义 |
|---|---|
| `--json` | 输出 `change-harness/demo/v0.1` 报告 |
| `--keep` | 保留临时目录并打印路径 |
| `--seed` | 固定随机种子，保证输出可复现 |
| `--cosign PATH` | 使用指定 cosign；没有 cosign 时进入 `--no-sign` 结构模式 |
| `--no-sign` | 明确跳过签名，报告 `signatures_verified: false` |
| `--now` | 仅供测试注入固定时钟 |

退出码：

- `0`：演练完成（“拒绝”是预期结果，不是失败）。
- `1`：演练基础设施失败（临时目录、git、模块加载）。
- `2`：用法错误。

测试（`tests/test_demo.py`）：

- 在临时 `HOME` 中运行；socket 被禁用，断言零网络。
- 断言四个场景的结果与 `--json` schema。
- 断言临时目录默认删除、`--keep` 保留、无密钥残留。
- 有/无 cosign 两种模式各跑一遍。
- Linux/macOS/Windows CI 各跑一遍。
- 输出中不出现任何 secret、token、绝对私钥路径。

### 4.6 分发方式

Tier 0 是发布工程的“英雄命令”，必须同时支持：

```bash
# 包发布后
uvx change-harness demo
pipx run change-harness demo

# 包发布前（公开仓库）
uvx --from git+https://github.com/Agentic-Harness-Stack/change-harness ch demo

# 容器（发布后）
docker run --rm ghcr.io/agentic-harness-stack/change-harness:0.1.0 ch demo
```

devcontainer/Codespaces 的 `postCreateCommand` 也应先跑 `ch demo`，让用户在
打开编辑器后第一分钟就看见结果。

## 5. Tier 1：`ch observe` / `ch doctor`

这一级已经基本存在，设计只做“把下一步说清楚”的增量，不重写：

- `ch observe`：
  - 默认只读、无网络；输出人类摘要 + `--json`。
  - 明确区分 `ATTENTION`（没有 policy/profile）、`BLOCKED`（C0/超 ceiling）、
    `PASS`（按当前策略会允许）。每个状态给一条 `next`。
  - 没有 policy/profile 时，不要只报 warning；给出“用 `ch onboard --tier
    shadow` 生成一个”或“传 `--policy`”的具体命令。
- `ch doctor`：
  - 本地层继续无 token 运行；远程层只在有 token/`--github` 时运行。
  - 新增 `--explain`（把每个 FAIL/WARN 转成可执行修复命令）和
    `--json` 稳定契约。
  - 新增 `ch doctor --fix-local`：只修本地可修项（scaffold/profile），
    不碰 GitHub、不碰 key。
- `ch status`（新增，Tier 1/3 共用）：
  - 读取 onboarding 状态、doctor 本地层、observe 摘要；
  - 输出“当前 tier / 已完成 / 阻塞 / 恰好一条 next”；
  - 默认无网络；`--github` 才做远程只读检查。
- `ch ui`（已实现，只读 v0）：把同一组状态渲染成本地 Web 控制台；只监听
  `127.0.0.1`，不读 token、不写仓库、没有 action endpoint。详见
  [Local console](local-ui.md)。

验收：一个没有任何配置的仓库运行 `ch observe`，退出码为 0（ATTENTION），
并且最后一行恰好是 `next: ...`；不写任何文件。

## 6. Tier 2：Shadow

### 6.1 目标

在真实 PR 上得到**有用的风险报告**，但不安装任何 authority：

- 不创建 App、不上传 secret、不创建 environment、不写 ruleset、不设
  required check。
- 一个 workflow 文件；只读权限；fork PR 也能跑。
- 输出风险、命中路径、C0 标记、会需要哪些 phase、在哪个 autonomy 会被
  拒绝；明确 `authorizes_merge: false`。

### 6.2 一个 workflow，零 secret

新增 reusable `.github/workflows/change-harness-shadow.yml`（`workflow_call`）：

- 双 checkout：消费者树 + `.change-harness-runtime/`（`job.workflow_sha`）。
- `permissions: contents: read, pull-requests: read`；默认不写 check-run。
- 运行新的只读脚本 `scripts/shadow_report.py`，复用
  `policy.evaluate_git` 与 `verification.plan`。
- 上传 `shadow-report.json` artifact；写 `$GITHUB_STEP_SUMMARY`。
- 可选 `comment: true` 才加 `pull-requests: write`，用来在 PR 上留一条
  可折叠的摘要；默认关闭，避免噪音。
- 不发布 `change-harness/verdict`。如果将来需要 check，名字必须是
  `change-harness/shadow`，结论是 `neutral` 或 `action_required`，且在
  summary 里写 “not a merge decision”。

当前 `.github/workflows/change-harness-pr.yml` 的 shadow 分支只跑 preflight。
`.github/workflows/change-harness-verdict.yml` 的 shadow 模式已改为发布
`change-harness/shadow` / `neutral`（2026-12-14），summary 明确写
“Not a merge decision”。**shadow 永远不能占用 verdict 这个名字，也不能给出
success；`change-harness/verdict` 只由配置的 adjudicator App 发布，并由 merger
按 App identity、external_id 和签名 permit/report 验证。**

### 6.3 输出契约

```json
{
  "schema": "change-harness/shadow-report/v0.1",
  "mode": "shadow",
  "repo": "acme/app",
  "pr": 42,
  "base_sha": "…",
  "head_sha": "…",
  "risk": "R0",
  "c0": false,
  "decision": "ALLOW",
  "matched_paths": ["docs/guide.md"],
  "required_phases": ["docs"],
  "authorizes_merge": false,
  "guarantees": ["policy classification", "changed-path list"],
  "not_proven": ["evidence", "permit", "ledger", "merge authority"]
}
```

### 6.4 `ch onboard --tier shadow`

```bash
ch onboard --tier shadow --repo . --apply
```

写入（全部本地，不联网）：

| 文件 | 作用 |
|---|---|
| `change-harness.yaml` | `mode: shadow`、`autonomy: R0`、`tier: shadow` |
| `profiles/change-harness.json` | 从仓库检测出的 profile 骨架 |
| `policies/consumer.policy.json` | `extends: universal` + 消费者路径覆盖 |
| `.github/workflows/change-harness-shadow.yml` | 唯一 caller，pin 到审计 SHA |

复用 `scripts/consumer_init.py` 的检测/生成逻辑，不复制第二套。`--ref`
默认取包内嵌的 `__release_sha__`；源码 checkout 只有在 HEAD 与发布元数据
一致时才使用 HEAD，否则要求显式 `--ref`。这样不再需要手工替换
`REPLACE_WITH_PINNED_COMMIT_SHA`。

### 6.5 私有上游与 fork 边界

- 上游公开：Tier 2 真正零 secret；`github.token` 足以只读 checkout。
- 上游私有：需要 `MECHANISM_TOKEN` 或 App 读权限；此时 Tier 2 不再是
  “零 secret”，文档必须直说，并建议走 Tier 3 的 App 身份。
- fork PR：`pull_request` + 只读 token 可以跑；不要在 Tier 2 里请求
  `checks: write` 或 `contents: write`。
- 如果组织策略禁止第三方 reusable workflow，提供“vendor 一个自包含
  shadow workflow”的选项；这需要把只读脚本和最小 policy 一起放进消费者
  树，仍然不产生 authority。这是一个显式的降级选项，不是默认。

### 6.6 验收

- 在一个 fork 上开 docs-only PR：workflow 成功，artifact 有
  `shadow-report.json`，job summary 有风险表；没有 `change-harness/verdict`
  check；没有 settings 变更。
- `ch onboard --tier shadow --apply` 重跑幂等；删除一个文件即可退出 Tier 2。
- workflow 的所有 `uses:` 是 40 位 SHA；actionlint/zizmor 通过。

## 7. Tier 3：Enforce R0

### 7.1 状态机

```mermaid
flowchart LR
  D[discover] --> S[scaffold]
  S --> E[environment]
  E --> A[apps]
  A --> K[signing-keys]
  K --> R[root]
  R --> G[rules]
  G --> C[canary]
  C --> P[report]
```

| 阶段 | 信任边界 | 写什么 | 前置 | 观测（satisfied 的必要条件） |
|---|---|---|---|---|
| `discover` | agent-safe | 无 | 无 | 能读出 repo/分支/语言/测试命令/现有 workflow/root/配置 |
| `scaffold` | agent-safe | 本地文件 | discover | 配置/profile/policy/ownership/callers 可解析；无工厂标识；pin 是 SHA |
| `environment` | operator | GitHub | scaffold | `admission` 存在；custom branch policy 只有 `main`；admin bypass=false |
| `apps` | operator | GitHub | environment | 两个 App 的 ID/slug/installation 正确；`GET /app` 权限与 manifest 一致 |
| `signing-keys` | operator | GitHub + 本地公钥 | apps | 4 个 signing secret 名称存在；公钥 digest 写入 policy 骨架 |
| `root` | operator/offline | 本地 root 文件 | apps + signing-keys | root 签名验证通过；fingerprint/digest/App ID/reuse ref 全部一致 |
| `rules` | operator | GitHub | root | ruleset/environment/required check 与 `doctor` 远程层 PASS |
| `canary` | operator | GitHub | rules | 正例合并 + 负例拒绝 + ledger `CONSUMED`/`MERGED` 观测 |
| `report` | agent-safe | 本地报告 | canary | 报告包含 run/check/ledger/tree 的实测值；无 secret |

### 7.2 命令 UX

```bash
ch onboard                          # 状态/计划：每个阶段 + 恰好一条 next
ch onboard plan --json              # 机器可读计划
ch onboard apply --stage scaffold   # 本地安全阶段
ch onboard apply --stage environment --operator
ch onboard apply --stage apps --operator
ch onboard apply --stage signing-keys --operator
ch onboard apply --stage root --kit /media/usb/root-kit.json
ch onboard apply --stage rules --operator
ch onboard apply --stage canary --operator
ch onboard report --out onboard-report.json
ch onboard resume                   # 执行第一个 ready 阶段
ch status                           # 当前 tier + 下一步
ch ui [--no-open] [--port N]         # 本机只读控制台（127.0.0.1）
```

交互式运行时，`ch onboard` 可以在每个阶段完成后询问“继续吗？”，所以用户
感知到的仍是“一条命令 + 3 次确认”；`apply --stage` 是给自动化、恢复和
排障用的显式形式。向后兼容：`ch onboard --apply` 保留为
`apply --stage scaffold` 的别名，语义与今天一致（只写本地脚手架），不突然
变成网络向导。

每个阶段的输出都带：

- `status`：`pending|ready|running|satisfied|failed|blocked|skipped`
- `evidence`：观测到的值（ID、digest、run id、check 结论、ledger seq）
- `next`：一条可复制执行的命令

### 7.3 状态、恢复、幂等

状态文件：`.change-harness/state/onboard.json`（已在 `.gitignore` 的
`.change-harness/state/` 下），schema
`change-harness/onboarding-state/v0.1`：

```json
{
  "schema": "change-harness/onboarding-state/v0.1",
  "repo": "acme/app",
  "tier": "enforce",
  "started_at": "2026-12-07T00:00:00Z",
  "updated_at": "2026-12-07T00:10:00Z",
  "tool": {"version": "0.1.0", "commit": "…"},
  "stages": {
    "discover": {"status": "satisfied", "evidence": {"languages": ["python"]}},
    "apps": {"status": "satisfied", "evidence": {"adjudicator_app_id": 123}},
    "root": {"status": "pending", "next": "ch onboard apply --stage root --kit …"}
  }
}
```

规则：

- **原子写**：临时文件 + `os.replace`；失败不留下半个 JSON。
- **不存 secret**：App ID/installation ID/公钥 digest 可以存；私钥、token、
  passphrase 绝不存。
- **锁**：同一个 state 文件同时只允许一个 `ch onboard` 进程。
- **丢失可重建**：`discover` 从 `change-harness.yaml`、`root/apps.yaml`、
  环境 API、`doctor` 重新推导；状态文件只是加速与审计，不是 authority。
- **satisfied 必须有观测**：不能因为“命令执行了”就标 satisfied；必须重新
  读取并验证。例如 `apps` 必须 `GET /app` + installation 校验；`root` 必须
  `ch root verify`；`rules` 必须远程 `doctor` PASS。

### 7.4 GitHub App manifest flow

这是“消除复制粘贴”的核心。两个 App 仍然分开（adjudicator 不写内容，
merger 不写 verdict），这是信任不变量。

```mermaid
sequenceDiagram
  participant U as Operator
  participant CLI as ch onboard
  participant B as Browser
  participant GH as GitHub
  participant API as GitHub API

  CLI->>CLI: 启动 127.0.0.1 随机端口 + state
  CLI->>B: 打开 manifest 页面
  B->>GH: POST manifest（创建 App）
  GH-->>B: 302 /callback?code&state
  B->>CLI: GET /callback?code&state
  CLI->>API: POST /app-manifests/{code}/conversions
  API-->>CLI: id, slug, pem, client_id…
  CLI->>API: PUT environment secret（App 私钥）
  CLI->>API: GET /app（JWT）校验权限
  CLI->>B: 打开 /apps/{slug}/installations/new
  B->>GH: 选择仓库并安装
  GH-->>CLI: /setup?installation_id（本地回调）
  CLI->>API: 校验 installation 与 App ID
  CLI-->>U: adjudicator ready；然后 merger
```

Manifest 关键字段：

```json
{
  "name": "acme-app-ch-adjudicator",
  "url": "https://github.com/acme/app",
  "redirect_url": "http://127.0.0.1:PORT/callback",
  "setup_url": "http://127.0.0.1:PORT/setup",
  "public": false,
  "default_permissions": {
    "checks": "write",
    "contents": "read",
    "pull_requests": "read",
    "metadata": "read"
  },
  "default_events": []
}
```

merger 的 `default_permissions`：

```json
{
  "checks": "read",
  "contents": "write",
  "pull_requests": "write",
  "actions": "read",
  "metadata": "read"
}
```

流程细节：

1. **所有权**：仓库属于组织时，默认在组织下创建 App（需要 org owner）；
   否则回退到用户账户并明确警告（用户离职会带走 App）。`--owner` 可显式指定。
2. **命名**：GitHub App 名称全局唯一且有长度限制；默认
   `<repo>-ch-adjudicator-<4hex>`，超长时截断仓库名并保留 hash。冲突时让用户
   改，不自动重试到不可预测的名字。
3. **state/CSRF**：`secrets.token_urlsafe(32)`；回调用
   `hmac.compare_digest`；本地服务器只绑 `127.0.0.1`，一次性，超时关闭。
4. **私钥生命周期**：conversion 返回的 `pem` 只在内存；立即上传到
   `admission` 环境；成功后清零；上传失败在同一进程内重试，仍失败则提示
   删除 App 并重来；绝不写盘、绝不打印、绝不进 argv。
5. **权限校验**：用 App JWT 调 `GET /app`，与 manifest 的
   `default_permissions` 逐项比较；多/少都 fail closed，提示删除重建。
   JWT 可用 `cryptography`（`onboard` extra）或 `openssl` 生成。
6. **安装校验**：安装回调带 `installation_id`；同时用
   `GET /repos/{owner}/{repo}/installation` 兜底轮询；App ID 不一致即拒绝。
7. **幂等**：如果 `root/apps.yaml` 已有 ID 且校验通过，阶段直接
   `satisfied`；如果 App 存在但 installation 丢了，只重开安装 URL，不重建 App。
8. **失败**：留下孤儿 App 时，打印精确的删除 URL 和“先删除再重试”的说明；
   不要静默重试创建（会堆出多个 App）。
9. **无浏览器/远程机器**：`--print-url` 只打印 manifest/install URL 和一次性
   state；用户在另一台机器打开后，把回调地址粘贴回终端（或通过 SSH 本地
   端口转发）。本机服务器仍只监听 127.0.0.1，不用“把端口暴露到公网”来换
   便利。

### 7.5 Environment 与 secrets

`environment` 阶段：

- 创建 `admission`（若不存在），`deployment_branch_policy` 只允许 `main`，
  `can_admins_bypass: false`。
- 已存在但不符合时 fail closed，绝不覆盖保护规则；给出精确的手工修复说明。
- 复用 `src/change_harness/hosts/github_settings.py` 的 plan/apply，不复制 API 逻辑。

`signing-keys` 阶段：

- 缺 cosign 时先 `ch tools install cosign`：固定版本 + checksum/签名校验，
  校验失败即拒绝，绝不 `curl | sh`。
- 生成 evidence/permit 两对 cosign 密钥；密码随机生成，只在 TTY 回显一次并
  要求确认；私钥临时写到仓库外的目录（默认 `~/.change-harness/keys/`），
  仓库只写 `.pub` 和 digest。
- 上传 4 个 secret：
  `CHANGE_HARNESS_EVIDENCE_KEY/PASSWORD`、
  `CHANGE_HARNESS_PERMIT_KEY/PASSWORD`。
- 上传后只校验名称，不读值；校验 repository-scoped 没有同名副本。
- 默认在上传并校验成功后删除本地 signing 私钥；轮换只需要生成新密钥并更新
  policy，不需要保留旧私钥。提供显式 `--keep-keys` 给有离线安全存储的
  operator，并说明本地保留的私钥不是信任边界。root 私钥是例外：它必须离线
  保留，用于未来的 policy 签名。

`apps` 阶段上传 6 个 App secret：
`CHANGE_HARNESS_APP_ID`、`..._INSTALLATION_ID`、`..._APP_PRIVATE_KEY`，
以及 `CHANGE_HARNESS_MERGER_*` 三个。

Secret 处理规则：

- 绝不接受 `--token`/`--secret` 命令行参数（进程列表可见）。
- token 只从 `gh auth token`（不打印）或环境变量读取。
- 所有错误信息、日志、报告、support bundle 都过一遍 redaction；测试用
  canary token 断言输出中不出现。
- PyNaCl 作为 `onboard` optional extra；缺失时在开始网络写之前失败，并给
  安装命令。

### 7.6 Root ceremony：跨平台 + 离线 kit/result

root 必须离线，但离线不等于“只能用 Windows PowerShell”。设计为两段式：

1. **在线机器生成 kit**：
   ```bash
   ch onboard apply --stage root --kit /media/usb/root-kit.json
   ```
   kit 只含公开信息：repo、policy 模板、App ID、verifier 公钥 digest、
   `reuse.ref`、epoch、有效期、期望的 root fingerprint 占位；**不含任何私钥**。
2. **离线机器执行 ceremony**：
   ```bash
   ch root ceremony --kit /media/usb/root-kit.json --out /secure/root
   ```
   生成 root 密钥（cosign；密码通过 `COSIGN_PASSWORD` 环境传入，不进 argv），
   填写 policy 占位，签名，验证，写出 `root-result.json`（公开产物 + 签名）。
   私钥留在 `/secure/root`，绝不进仓库。
3. **在线机器导入**：
   ```bash
   ch onboard apply --stage root --import /media/usb/root-result.json
   ```
   校验签名、fingerprint、digest、App ID、reuse ref 后，把公开产物写入
   `root/`；不读私钥。

如果用户选择单机完成，`ch root ceremony --repo .` 可以直接在仓库旁完成，
但 UI 必须标明“未使用离线边界”，并把该部署标为 `custody: local`。默认不
提供 “dev root”；如果未来提供 disposable sandbox，必须是显式的
`sandbox: true` + 醒目风险标签，且不能升级为生产而不重做 ceremony。

恢复材料是 **加密私钥 + passphrase 两件套**，不是单独一句助记词。UX 必须
如实：`ch root restore-check` 用恢复材料签一个测试 blob 并验证，证明两件套
都能用；不要把“短语”说成能单独恢复密钥。

### 7.7 Rules 与 required check

- 复用 `consumer-apply` 的 plan/apply；`rules` 阶段只调用它并验证。
- **统一 required check 名字为 `change-harness/verdict`**。代码事实是
  `gate/github/check_run.mjs:7` 和 `github_settings.REQUIRED_CHECK`；文档里
  的 `<adjudicator-slug>/verdict` 是历史写法，必须统一，否则用户会配置一个
  永远不会出现的 check。
- 处理组织级 ruleset、经典分支保护、merge queue：能合并且不破坏用户设置的
  才合并；冲突时 fail closed，给出手工步骤，不静默覆盖。
- `doctor` 远程层作为“satisfied”的观测：environment、branch policy、
  admin bypass、secret names、no repo-scoped copies、required check。

### 7.8 Canary：正例 + 反例

只做 docs-only 正例不够：一个只会说 yes 的闸门也可能是坏的。`canary` 阶段
必须做两件事：

1. **正例**：docs-only PR → evidence/verdict → permit → merger 合并 →
   ledger `CONSUMED` 然后 `MERGED`。
2. **反例**：一个 C0 路径的 PR（例如 `root/**` 或 `gate/**`）→ verdict
   failure/action_required → 没有 permit 消费 → 没有合并。

观测并写入报告：

- workflow run id、conclusion；
- check run id、name、conclusion、app；
- permit id、TTL、`CONSUMED`/`MERGED` 的 ledger seq；
- PR head tree、合并后 tree、`merge_tree_check` 的预测；
- 反例的拒绝原因（必须是具体的 C0/root 原因，不是泛化错误）。

超时/失败：轮询有上限；超时不是“通过”，报告 `unknown` 并把原始 URL 给
用户。反例 PR 由向导关闭并删除分支，不绕过闸门。

### 7.9 验收报告

`ch onboard report` 输出 `change-harness/onboarding-report/v0.1`：

```json
{
  "schema": "change-harness/onboarding-report/v0.1",
  "repo": "acme/app",
  "tier": "enforce-R0",
  "tool": {"version": "0.1.0", "commit": "…"},
  "stages": {"discover": "satisfied", "apps": "satisfied", "root": "satisfied",
             "rules": "satisfied", "canary": "satisfied"},
  "observations": {
    "positive_pr": {"number": 12, "run_id": 123, "check_id": 456,
                    "conclusion": "success", "ledger": ["CONSUMED", "MERGED"]},
    "negative_pr": {"number": 13, "conclusion": "failure",
                    "reason": "C0 change requires root approval"}
  },
  "proven": ["R0 docs auto-merge", "C0 refusal", "landing-object permit", "ledger trail"],
  "not_proven": ["R1+", "production custody", "merge_group", "signed ledger events"],
  "redacted": true
}
```

报告不是授权，也不是发布批准；它只是观测。默认写到仓库外（或用户指定
路径），不要自动提交。

### 7.10 失败、回滚、清理

- 每个失败有稳定错误码（附录 B）、原因、修复命令、文档链接。
- 网络写是幂等的：重跑同一阶段先读后写；不会重复创建 App/环境/secret。
- 不提供“自动删除 App/环境/secret”的破坏性回滚；提供
  `ch onboard cleanup --plan` 列出孤儿资源和精确的删除步骤，实际删除需要
  `--operator --yes` 且逐项确认。
- 根密钥/签名密钥的轮换是独立流程（未来工作）；v0.1 只要求“重新生成 +
  重新签名 + 更新 digest”，并在报告中标注。

### 7.11 Operator / agent 信任边界

| 阶段 | 谁可以跑 | 守卫 |
|---|---|---|
| discover / scaffold / report / status | agent-safe | 无 secret、无网络写 |
| environment / apps / signing-keys / rules / canary | operator | `--operator` + TTY + 非 `CI` + 明确确认 |
| root ceremony | operator（离线） | `ch root sign` 需要 TTY + 确认；拒绝 `CI`；私钥不进仓库 |

为什么必须分开：ADR 0006 规定本地 agent 不能运行 secret 上传或读取 secret
明文。manifest flow 不可避免地在进程内存里短暂持有 App 私钥；它必须在
独立 operator 会话里运行，立即上传并清零，不能和 agent 共用会话。`ch onboard`
要在开头打印这条边界，并在缺少 `--operator` 时拒绝进入 operator 阶段，而
不是“提醒一下继续”。

### 7.12 退出与降级

试用必须能退出，否则用户不敢开第二个 PR：

```bash
ch onboard disable                # 把 mode 降回 shadow；保留 App/secret/root/ledger
ch onboard disable --remove-check # 同时移除 change-harness/verdict required check
ch onboard uninstall --plan       # 列出 App/environment/secret/ruleset 的删除步骤
ch onboard uninstall --operator --yes  # 逐项确认后删除；root/ledger 默认不动
```

规则：

- `disable` 是安全、可逆、Operator 可执行的；它不删除身份，只关闭强制。
- `uninstall` 是破坏性的，默认 `--plan`；删除 App/environment/secret/ruleset
  需要逐项确认，root/ledger 默认保留（账本是证据，不应被向导删除）。
- 降级不是“通过”：`disable` 后的 verdict 是 shadow，报告必须写
  `mode: shadow`、`authorizes_merge: false`。
- 文档给出一条“完全回到接入前”的路径：删除生成的 workflow/config/profile/
  root 公开文件，删除 App，删除 environment/secrets，恢复 ruleset。手工回退
  路径仍然有效。

## 8. 架构

### 8.1 新增模块

```text
src/change_harness/
  demo.py                 # Tier 0
  status.py               # ch status
  tools.py                # 受 pin 的工具获取（cosign）
  onboarding/
    __init__.py
    state.py              # 状态机、原子写、锁
    stages.py             # discover/scaffold/environment/apps/...
    plan.py               # 计划与 next
    github_app.py         # manifest flow + JWT + 权限/安装校验
    github_env.py         # environment/secrets（包一层 github_settings/bootstrap）
    root_kit.py           # kit/result、跨平台 ceremony、cosign 获取
    canary.py             # 正/负 canary + ledger 观测
    report.py             # 报告 schema + redaction
    errors.py             # 错误码目录
```

### 8.2 端口与适配器

```python
class OnboardingPort(Protocol):
    def detect(self, root: Path) -> dict: ...
    def create_app(self, manifest: dict) -> AppCredentials: ...
    def verify_app(self, app_id: int, expected: dict) -> dict: ...
    def install_url(self, slug: str) -> str: ...
    def verify_installation(self, app_id: int, repo: str) -> int | None: ...
    def ensure_environment(self, repo: str, env: str) -> dict: ...
    def put_secret(self, repo: str, env: str, name: str, value: bytes) -> None: ...
    def plan_settings(self, config: dict) -> dict: ...
    def apply_settings(self, plan: dict) -> list[str]: ...
    def open_pr(self, repo: str, branch: str, files: dict) -> int: ...
    def get_run(self, repo: str, run_id: int) -> dict: ...
    def get_check(self, repo: str, ref: str) -> dict: ...
    def read_ledger(self, repo: str, ref: str) -> str: ...
```

GitHub adapter 实现它；测试用 fake HTTP server；离线用 `NullOnboarding`
（Tier 0/1）。这保持 provider-neutral 的核心不被 GitHub 细节污染。

### 8.3 复用映射（不要复制）

| 现有能力 | 在向导中的用途 |
|---|---|
| `scripts/consumer_init.py` | scaffold 的配置/profile/ownership/callers |
| `scripts/init_consumer_root.py` | root 模板复制 |
| `src/change_harness/cli/onboard.py` | 现有 5 个阶段探测；扩展为新状态机 |
| `src/change_harness/hosts/github_settings.py` | environment/ruleset 的 plan/apply |
| `scripts/bootstrap.py` | secret 上传的封印/校验逻辑；包一层 |
| `scripts/pilot_preflight.py` | 本地验收检查 |
| `scripts/doctor.py` | 本地/远程就绪检查 |
| `src/change_harness/root/root_sign.py` | root 签名/验证 |
| `examples/offline-receipt/make_demo.py` | Tier 0 的生成器，移入 `demo.py` |
| `src/change_harness/verification/verify.py` / `permit.py` / `ledger.py` | Tier 0 的真实裁决链 |

### 8.4 退出码与错误

沿用仓库现有约定（`ch onboard` 的 deferred 仍是 0，`root verify` 的不可用是
3），不发明“一个码两个含义”：

| 退出码 | 含义 |
|---|---|
| 0 | 没有失败：satisfied，或 plan 里仍有 deferred 阶段；具体状态看 JSON 的 `status` |
| 1 | 阶段执行失败 |
| 2 | 用法错误 / 不可 onboard 的树（`root/self-hosted.json`） |
| 3 | 不可用/前置缺失（无 TTY、无 token、App 未安装、cosign 不可用） |
| 4 | 冲突，需要人工修复（已有 ruleset/environment/secret 不符合预期） |

离线 kit、浏览器 consent 属于 `deferred` 状态，不是错误；`ch onboard` 会打印
一条可执行的 next，并在 `apply` 时以 0 返回计划，或以 3 返回“前置未满足”。

每个错误有 `code`（如 `onboard.apps.permission_mismatch`）、`message`、
`fix`（一条命令）、`docs`（链接）。错误目录由 `errors.py` 单一维护，测试
断言每个 code 都有文档锚点。

### 8.5 安全威胁模型（onboarding 层）

| 资产 | 威胁 | 缓解 | 测试 |
|---|---|---|---|
| GitHub token | argv/日志/错误泄漏 | 不接受 `--token`；`gh auth token`；全局 redaction | canary token 不出现在 stdout/stderr/report |
| App 私钥 | 写盘/交换/进程列表 | 内存持有、立即上传、清零；不进 argv；operator 独立会话 | 失败路径不落盘；临时目录扫描 |
| root 私钥 | 仓库/CI/agent 读取 | 离线 ceremony；kit/result 分离；拒绝 `CI`；TTY 确认 | `ch root sign` 在非 TTY/CI 下拒绝 |
| 环境 secret | 仓库级副本绕过保护 | 只写 environment；校验同名 repo secret 不存在 | doctor remote FAIL 用例 |
| 本地回调 | CSRF/端口劫持 | 127.0.0.1 + 随机 state + 一次性 + 超时 | state 错误被拒绝 |
| App 权限漂移 | 创建后被手工加权限 | `GET /app` 逐项对比；fail closed | 多/少权限 fake server 用例 |
| 状态文件 | 被篡改后跳过阶段 | state 不是 authority；satisfied 必须重新观测 | 删除/篡改 state 后仍能恢复 |
| 供应链 | cosign/工具下载被替换 | 固定版本 + checksum + 签名验证；失败即拒绝 | 校验失败用例 |
| 误导性 shadow | 被当成 verdict | 名字/结论/文案三重区分 | shadow 不产生 `change-harness/verdict` |

### 8.6 与 C0/权限模型的关系

- 新增的 `demo.py`/`status.py`/`onboarding/*` 是 provisioning/orchestration，
  不在 universal C0 的裁决集合里（`root/**`、`gate/**`、`spec/**`、
  `permit/admission/verify/signature/receipt/attestation/policy/registry/
  merge_queue`）。
- 但本仓库的 self-policy（`policies/change-harness.policy.json`）`default_risk`
  是 `C0`，新文件不会被自动归入 `r2`。**每个新模块必须在 self-policy 的 `r2`
  列表里显式登记**，否则它按 C0 处理。登记 `policies/**` 本身是 R2；也就是
  说，新增模块的 PR 应该同时包含策略登记，才能按 R2 而不是 C0 落地。这一步
  不能省，否则向导代码会变成 root-only 变更，拖慢整个路线图。
- 本设计文档本身在 self-policy 的 `docs/design/**` 下，属于 C0；落地本文
  需要走 root 路径。P0 的 `demo.py`/发布/文档改动应拆分提交，避免把 C0 和
  R2 混在一个 PR。
- onboarding 层不得修改 `verify.py`/`permit.py` 等裁决模块。若为了 demo 需要
  新的辅助函数，放在 `demo.py`，不要改裁决语义。
- 生成器写出的 workflow 必须是薄 caller + 全 SHA；不得在消费者树里复制
  gate 逻辑。

## 9. 分发与发布工程

### 9.1 PyPI 与包

- 版本：预览用 `0.1.0`（而不是 `0.1.0.dev0`），后续按 SemVer。
- `requires-python`：建议把声明降到 `>=3.11`（代码实际只需 3.11 的
  `datetime.UTC`；见 [known-gaps.md](../../operations/known-gaps.md) 第 4 节），
  并在 CI 矩阵跑 3.11/3.12。如果不降，就把 3.12 作为硬门槛写进所有入口和
  预检，避免“安装拒绝但运行时能用”的双重说法。
- extras：
  - `onboard = ["PyNaCl>=1.5", "cryptography>=42"]`（sealed secret + App JWT）
  - `bootstrap = ["PyNaCl>=1.5"]`（保留）
  - `test = [...]`（保留）
- 包内嵌 `__release_sha__` / `__version__`，供 `--ref` 默认值和
  `ch version --json` 使用。
- 数据文件继续 ship policies/profiles/spec/root 模板；考虑同时 ship
  reusable workflow 模板，供私有/离线消费者 vendor。

### 9.2 Release workflow

tag `v*` 触发：

1. 构建 sdist + wheel；`twine check`。
2. 在干净 3.11/3.12 venv 安装；运行 `ch --help`、`ch version`、`ch demo`。
3. 生成 SBOM（Syft/CycloneDX）、`SHA256SUMS`、cosign `sign-blob`、
   GitHub `attest-build-provenance`。
4. 用 PyPI Trusted Publishing（OIDC）发布，不用长期 token。
5. 构建多架构镜像（`linux/amd64`, `linux/arm64`），推 GHCR，记录 digest；
   镜像非 root、无密钥、`docker run ... ch demo` 作为 smoke。
6. 创建 GitHub Release，附 wheel/sdist/SBOM/checksums/签名和验证命令。

### 9.3 容器、devcontainer、Codespaces

- `deploy/control-plane/Dockerfile` 必须在 CI 真正构建；删除/更新 “NOT BUILT” 注释，改成
  CI 链接和 digest。
- OCI labels：`source`、`revision`、`version`、`licenses`。
- `.devcontainer/devcontainer.json`：Python 3.12、cosign、gh、`ch`，
  `postCreateCommand` 跑 `ch demo`；README 加 Codespaces badge。
- `deploy/` 里只放 demo/local compose，不放 control-plane 服务；明确
  “v0.1 没有 control plane”。

### 9.4 声明 → 观测

| 声明 | CI job | 观测 |
|---|---|---|
| `pip install change-harness` 可用 | `release-install` | 干净 venv 中 `ch demo` 退出 0 |
| `uvx` 可用 | `release-uvx` | 同上 |
| Docker 镜像可运行 | `release-docker` | `docker run --rm … ch demo` |
| devcontainer 可用 | `devcontainer` | 构建 + `ch demo` |
| 文档命令存在 | `docs-commands` | 解析 `START.md`/tier 页，跑 `ch <cmd> --help` |
| shadow 不产生 verdict | `shadow-contract` | fake run 的 check 名字/结论断言 |
| 发布物签名可验证 | `release-verify` | `cosign verify-blob` |

没有这一列观测的声明，不在 README 写成“可用”。

## 10. 文档与支持

### 10.1 单一入口

新增 `START.md`（或 README 的 “Start here”），只做一件事：让用户选层级。

```text
你想做什么？
  1. 60 秒看看它怎么裁决           → ch demo
  2. 看看我的仓库会被怎么分类       → ch observe --repo .
  3. 在真实 PR 上试用，不改设置     → ch onboard --tier shadow
  4. 真正启用 R0 自动合并           → ch onboard
```

每一级页面固定结构：给谁 / 证明什么 / 不证明什么 / 命令 / 预期输出 /
清理 / 下一步。`docs/operations/README.md` 降级为“参考手册/手工回退”，
顶部加一句“新采用者从 START.md 开始”。

### 10.2 文档可执行测试

- 解析 `START.md` 和各 tier 页中的 `ch ...` 命令，逐个跑 `--help`。
- 在临时仓库跑 `ch demo` 和 `ch onboard --tier shadow --apply` 的 dry-run。
- 对网络命令只做 `--plan`/fake server，不在 CI 打真实 GitHub。
- 每个错误码在错误目录里有锚点；链接检查不放过死链。

### 10.3 支持包

`ch support-bundle --out support.zip`：

- `ch version --json`、OS/Python、cosign 是否存在、`gh` 是否存在；
- `ch doctor --json`（redacted）、`ch onboard plan --json`（redacted）；
- 最近错误码与命令（不含 token/secret/私钥/绝对用户路径可选）；
- 一个 `redaction.txt` 说明哪些字段被移除。

默认不自动上传；用户自己附到 issue。v0.1 不做遥测。

## 11. 测试与验收

### 11.1 测试金字塔

| 层 | 内容 |
|---|---|
| 单元 | 状态机转移、错误码、redaction、manifest 构造、kit/result schema |
| 集成 | fake GitHub server：environment/secrets/ruleset/App 权限/安装/PR/run/ledger |
| 端到端 | `ch demo`；`ch onboard --tier shadow`；在 disposable repo 上跑 Tier 3（手动/ nightly） |
| 发布 | wheel/sdist/Docker/devcontainer 安装 + demo |
| 安全 | 零网络 demo、canary token 不泄漏、CSRF、权限漂移、工厂标识扫描 |

### 11.2 Fake GitHub server

扩展现有 `tests/test_cli_onboarding.py` 的 fake transport，使其支持：

- `POST /app-manifests/{code}/conversions`（返回一次性 pem）；
- `GET /app`（权限对比）；
- `GET /repos/{owner}/{repo}/installation`；
- environment/secrets（含 sealed value 的长度/格式检查）；
- PR 创建、workflow run、check-runs、ledger contents；
- 故障注入：401/403/404/409/429、部分写入、权限漂移、App 多装。

### 11.3 验收标准（按层级）

**Tier 0**

- `uvx`/wheel/container 三种方式在干净机器上 60 秒内退出 0。
- 有 cosign：签名验证真实；无 cosign：明确 `signatures_verified: false`。
- 2 allowed + 2 refused；tamper/replay 被捕获；零网络；无密钥残留。

**Tier 1**

- 无配置仓库：`ch observe` 退出 0、状态 ATTENTION、最后一行是 next。
- 有配置仓库：状态与原因稳定；`--json` schema 稳定。
- `ch doctor` 本地层无 token 可跑；远程层缺失显示 SKIP 而非 PASS。

**Tier 2**

- fork PR 上 shadow 成功；artifact + job summary 有风险；没有
  `change-harness/verdict`；没有 settings 写入。
- workflow 全 SHA；actionlint/zizmor 通过。
- 删除一个文件即可退出。

**Tier 3**

- 新仓库一次向导 + 2 次安装点击 + 1 次 root 恢复确认完成。
- 没有复制 App ID/密钥/digest；`ch onboard` 重跑幂等。
- `doctor` 远程 PASS；ruleset/environment 正确；required check 是
  `change-harness/verdict`。
- 正 canary 自动合并；负 canary 拒绝；ledger 观测到 `CONSUMED`/`MERGED`；
  报告含 run/check/ledger/tree 的实测值。
- 任何阶段中断后可 `resume`；state 丢失可重建。
- 仓库/报告/日志中没有 secret；`root/self-hosted.json` 不存在；工厂标识
  扫描为空。

### 11.4 试点

在三个不同技术栈的 disposable 仓库（Python、Node、Go）各跑一次 Tier 2 +
Tier 3；记录实际耗时、失败阶段、手工动作数。验收不是“作者说可以”，而是
“新用户按 START.md 一次通过”。这与
[fresh-user report](../../reports/audits/2026-11-28-fresh-user-run.md) 的方法一致。

## 12. 实施路线图

粗略估算（单人、熟悉仓库）：P0 约 1 周；P1 约 1–2 周；P2 约 1–2 周；P3
按需。P0 可以独立发布，不依赖后面的向导。**不要按 P1→P2→P3 的顺序串行
阻塞 P0**；Tier 0/1/2 先上线，用户先获得价值。

| 阶段 | 交付物 | 主要文件 | 风险/依赖 | 验收 |
|---|---|---|---|---|
| **P0.1** | `ch demo` | `src/change_harness/demo.py`、`cli.py`、`tests/test_demo.py`、README、`policies/change-harness.policy.json` 的 r2 登记 | 需要把 `examples/offline-receipt/make_demo.py` 的生产逻辑移入包；cosign 可选；新模块默认 C0，必须登记 | 三种分发方式 60 秒通过 |
| **P0.2** | 发布工程 | `.github/workflows/release.yml`、`deploy/control-plane/Dockerfile`、`.devcontainer/`、GHCR | 需要 PyPI 名称/凭据；必须先公开仓库 | wheel/镜像/devcontainer 均跑 demo；deploy Dockerfile 真构建 |
| **P0.3** | `START.md` + 文档命令测试 | `START.md`、README、`tests/test_docs_commands.py` | README/`docs/design/**` 在 self-policy 是 C0；`START.md` 与新测试按路径可能落在 R0/R2，拆分提交 | 所有命令有 `--help` 观测 |
| **P0.4** | `ch status` + doctor explain | `src/change_harness/status.py`、`scripts/doctor.py` | 只读，低风险 | 任意仓库输出恰好一条 next |
| **P0.5** | Tier 2 shadow | `.github/workflows/change-harness-shadow.yml`、`scripts/shadow_report.py`、`onboard.py` | 公开上游或 read token | fork PR 报告；无 verdict |
| **P1.1** | 状态机骨架 | `onboarding/state.py`、`stages.py`、`plan.py`、`cli.py`、self-policy 的 r2 登记 | 与现有 `ch onboard` 兼容；新模块默认 C0 | plan/apply/status/resume 的单元测试 |
| **P1.2** | environment/secrets | `onboarding/github_env.py`、`github_settings.py`、`bootstrap.py` 包装 | PyNaCl；token 权限；secret 不落盘 | fake server 全流程；redaction 测试 |
| **P1.3** | App manifest flow | `onboarding/github_app.py` | 浏览器/回调/权限 API；App 名称全局唯一 | fake conversion + 权限漂移/安装失败用例 |
| **P2.1** | root kit/ceremony | `onboarding/root_kit.py`、`root_sign.py`、`scripts/ceremony/root_ceremony` 兼容 | cosign 获取；离线边界；恢复材料语义 | 离线两段式 + restore-check |
| **P2.2** | rules + doctor 集成 | `onboarding/stages.py`、`github_settings.py` | 组织 ruleset/经典保护冲突 | 远程 doctor PASS；冲突 fail closed |
| **P2.3** | canary + report | `onboarding/canary.py`、`report.py` | 需要真实仓库；网络轮询 | 正/负 canary + 报告 |
| **P3.1** | sandbox dev root（可选） | `onboarding/root_kit.py` | 安全风险；必须显式 `sandbox: true` | 只能用于 disposable repo，不能升级 |
| **P3.2** | hosted demo/Codespaces | `.devcontainer/`、demo repo | 公开仓库/资源 | 一键打开并跑 demo |
| **P3.3** | GitLab onboarding | 新 adapter | post-v0.1 | 不在 v0.1 承诺 |

### 12.1 最小可试用版本（1 周）

一个不依赖 App manifest flow、不依赖 root 自动化的可发布切片：

- [ ] `ch demo` 可从 wheel/`uvx`/镜像运行，60 秒、零网络、四个场景。
- [ ] release workflow 产出签名 wheel/sdist、SBOM、GHCR 镜像；deploy Dockerfile 在 CI
      真实构建并跑 demo。
- [ ] `START.md` 四级矩阵；Tier 0/1 的命令在干净环境可执行。
- [ ] `ch status` + `ch doctor --explain`；每个失败有一条 next。
- [ ] 零 secret shadow：一个 workflow、一个 artifact、一份 job summary，
      不产生 `change-harness/verdict`（公开上游；私有上游需要 read token，
      此时明确不是“零 secret”）。
- [ ] 一组 docs-command 测试；README 中每个“可用”命令都有 CI 观测。

这一版完成后，用户已经可以“试用 + 评估 + 在真实 PR 上看风险”，即使 Tier 3
的向导还在开发。这是最重要的节奏：**先让价值可见，再让接入自动化。**

**先做这五件事**（不需要改裁决核心，收益最大）：

1. `ch demo` + 测试 + README hero。
2. Release workflow + PyPI + GHCR；让 deploy Dockerfile 真的被构建。
3. `START.md` + 四级矩阵；把 operations 降为参考手册。
4. `ch status` + `ch doctor --explain`；让每个失败都有 next。
5. 零 secret shadow + 正确的名字/结论；让真实 PR 先产生价值。

再进入 P1/P2 的向导。这样即使 App manifest flow 延期，用户已经能试用和
评估；不会出现“整条链路没做完，所以什么都不能用”。

## 13. 度量

不引入遥测；用本地报告和试点观测：

- **TTFV**：从 `ch demo` 到看见第一条决策的时间（目标 <60s）。
- **TTShadow**：从决定试用到真实 PR 报告的时间（目标 <10min）。
- **TTEnforce**：从决定接入到正/负 canary 完成的时间（目标 <30min）。
- **手工动作数**：目标 ≤3（2 次安装点击 + 1 次 root 恢复确认），不含
  `ch` 命令本身。
- **阶段失败率/重试率**：按 `onboard` 错误码聚合；每个 P0 错误码必须有修复
  文档。
- **文档命令通过率**：CI 中 `START.md` 命令全部可执行。
- **canary 证据完整率**：报告含 run/check/ledger/tree 的比例。

## 14. 开放问题

1. **公开时间与包名**：PyPI 名称、`ch` 命令是否与其他工具冲突、是否同时
   提供 `change-harness` 长命令。
2. **Python floor**：3.11 还是 3.12；如果保持 3.12，是否在所有入口做硬
   预检。
3. **root 恢复语义**：加密私钥 + passphrase 两件套是否足够；是否值得做
   真正的助记词派生（会牵涉签名格式，不建议 v0.1）。
4. **sandbox dev root**：是否提供；如果提供，守卫和“不可升级”的证明是什么。
5. **私有上游**：Tier 2 是否需要公共镜像/可 vendor 的 shadow workflow；
   还是首版只对公开仓库开放。
6. **token 获取**：`gh auth token`、device flow、还是要求用户自己设
   `GITHUB_TOKEN`；三者的权限错误如何统一。
7. **组织 vs 用户 App**：org owner 不可用时，用户 App 的离职风险如何提示。
8. **向导的默认值**：是否默认 `lightweight` 布局、默认 `shadow`、默认
   `github-hosted` runner；哪些问题可以不问。
9. **手工回退**：`consumer-root.md`/`pilot.md`/`bootstrap.py` 保留为手工
   路径，还是标记 deprecated；建议保留，但不再作为新用户主路径。
10. **GitHub Enterprise Server**：API base、manifest flow、环境 API 的差异；
    v0.1 是否明确不支持。

## 附录 A：命令契约摘要

```text
ch demo [--json] [--keep] [--seed N] [--cosign PATH] [--no-sign]
ch observe --repo PATH [--policy PATH] [--profile PATH] [--json]
ch doctor [--repo PATH] [--json] [--explain] [--fix-local] [--github]
ch status [--json] [--github]
ch ui [--repo PATH] [--root PATH] [--port N] [--no-open]
ch onboard [--tier shadow|enforce] [--repo PATH] [--json]
ch onboard plan [--json]
ch onboard apply --stage discover|scaffold|environment|apps|signing-keys|root|rules|canary [--operator] [--yes] [--dry-run]
ch onboard apply --stage root --kit PATH | --import PATH
ch onboard resume [--operator]
ch onboard report --out PATH
ch onboard disable [--remove-check]
ch onboard uninstall [--plan] [--operator --yes]
ch support-bundle --out PATH
ch tools install cosign [--version V] [--sha256 HEX]
```

退出码与错误码见 8.4 与附录 B（实现时由 `onboarding/errors.py` 单一维护）。

## 附录 B：错误码草案

| code | 含义 | 修复 |
|---|---|---|
| `onboard.repo.self_hosted` | 目标是 self-hosted 实例 | 换一个 consumer 仓库；不要 onboard 本仓库 |
| `onboard.scaffold.placeholder` | 仍有 REPLACE_WITH | 填完或删除对应文件 |
| `onboard.env.exists_mismatch` | environment 已存在但保护规则不同 | 手工修复，不覆盖 |
| `onboard.apps.name_taken` | App 名称全局冲突 | 换名字重试 |
| `onboard.apps.permission_mismatch` | App 权限与 manifest 不一致 | 删除 App 重建 |
| `onboard.apps.not_installed` | App 未安装到目标仓库 | 打开安装 URL 重试 |
| `onboard.secret.seal_unavailable` | 缺 PyNaCl | `pip install "change-harness[onboard]"` |
| `onboard.secret.upload_failed` | 上传/名称校验失败 | 重试；不删除旧 secret |
| `onboard.root.kit_stale` | kit 与当前 App/digest 不匹配 | 重新生成 kit |
| `onboard.root.verify_failed` | root 签名/fingerprint/digest 不一致 | 按报告修 policy 后重签 |
| `onboard.rules.conflict` | 组织 ruleset/经典保护冲突 | 按提示手工处理 |
| `onboard.canary.timeout` | run/check 未在窗口内出现 | 打开 run URL；不要当作通过 |
| `onboard.canary.negative_passed` | 负例没有被拒绝 | 立即停；检查 mode/autonomy/ruleset |

## 附录 C：Manifest 与状态 schema

- manifest 见 7.4。
- state 见 7.3。
- report 见 7.9。
- 所有新 schema 应放在 `spec/admission/schemas/` 并在 `spec/` 索引中注册；本设计不预先
  声称它们已存在。

## 附录 D：与现有文档的关系

- [provisioning-and-onboarding.md](provisioning-and-onboarding.md)：北向目标、
  根托管模式、平台边界；本文是它的可执行化。
- [lightweight-enforce.md](../history/lightweight-enforce.md)：reusable enforce 的信任链；
  本文不改变它，只把它的前置身份/配置生成自动化。
- [consumer-root.md](../../operations/start/consumer-root.md)：手工 root 路径；保留为
  回退与参考。
- [pilot.md](../../operations/start/pilot.md)：单仓库试点；本文的 canary/report 是它的
  自动化版本。
- [github-app-setup.md](../../operations/start/github-app-setup.md)：手工 App 路径；
  本文的 manifest flow 是其替代，手工页保留为回退。
- [bootstrap.md](../../operations/start/bootstrap.md)：特权 secret 上传；本文包装它，
  不改变 ADR 0006 的 operator 边界。

## 15. Consumer `.change-harness/` directory contract

`.change-harness/` in a consumer repository is a **machine-generated,
secret-free consumer metadata directory**, not the change-harness tooling
checkout. User-owned inputs are the deployment setup/reviewer plan and the
consumer configuration (`change-harness.yaml`, `policies/consumer.policy.json`,
`profiles/*.json`, workflows); `ch setup --plan ... --write` and
`ch reviewer setup --plan ...` generate the derived files. Users do not hand-edit
`.change-harness/`.

- **Tracked allowlist:** `.change-harness/reviewer-plan.json`
  (`change-harness/reviewer-plan/v0.1`), generated from the secret-free setup
  plan; it is reviewable/committable and grants no authority.
- **Ignored local state:** `.change-harness/state/`, `.change-harness/cache/`,
  `.change-harness/ledger.local/` are local-only and gitignored; local reviewer
  test state is not admission evidence or registry input.
- **No executable gate tooling:** consumer repositories do not commit
  `.change-harness/{src,scripts,gate,policies,spec,root}`. Reusable workflows
  check out the pinned harness source into the ephemeral
  `.change-harness-runtime/` directory (`job.workflow_sha`,
  `persist-credentials: false`) and run `PYTHONPATH=.change-harness-runtime/src`.
  `.change-harness-runtime/` is gitignored and never committed.
- **Update rule:** change the plan input and regenerate; upgrade the pinned
  workflow ref to move the runtime checkout path while keeping the consumer plan
  path stable.
