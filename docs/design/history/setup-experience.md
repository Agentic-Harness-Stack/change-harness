# 接入体验（Setup Experience）：新仓库、老仓库与口令管理

> Historical/duplicate design snapshot. Current v0.1 setup is in the Local UI / quickstart; not enforcement.


> 状态：历史/重复设计。这里描述的 `ch setup` 向导并未落地；当前 `ch reviewer setup` 是 reviewer plan 命令，Setup 页面在 [Local console](../adoption/local-ui.md) 与 `local_ui/assets/`。
> 关系：补足 [Local console](../adoption/local-ui.md) 只读观察面的缺口。`ch ui` 回答
> “现在是什么状态”；本文回答“用户如何把它配置起来”。
>
> **注意：本文的接入安全边界与凭据矩阵仍有效；线性 12 步和单仓库假设已被
> [Local console](../adoption/local-ui.md) 的四阶段接入取代。**
> 不变量：裁决仍由 `policy`/`verify`/`permit`/ledger 产生；浏览器不持有
> root/App/secret；接入层不是新的 authority。

> **Pre-v1 note:** section 0 and the P0 API/path list are historical proposals;
> the current baseline is the Local UI under `local_ui/`.

## 0. 结论

现在的 `ch ui` 是**后台观察界面**，不是接入向导。用户看完风险后，下一步仍是
读 runbook、手工建 App、手工传 secret、离线跑 root ceremony。这个断点必须
补上，但不能用“把所有东西塞进浏览器”的方式补：

1. **接入主入口是 `ch setup` 终端向导**，不是网页表单。口令、App 私钥、
   root passphrase 只在 operator 终端/离线 ceremony 中出现。
2. **`ch ui` 负责“看懂 + 进度 + 证据”**，并提供“开始接入”的入口、每一步的
   终端 handoff、凭据清单（只显示元数据）和失败恢复。
3. **新仓库默认先 shadow，再 enforce**；老仓库默认先 reconcile（复用已有
   App/secret/root/规则），再 shadow，再 enforce。
4. **口令不是 change-harness 的密码**：身份来自 GitHub；GitHub token 走
   `gh auth login`/OS keychain；App/signing key 上传到 `admission` 环境；
   root 用离线加密私钥 + passphrase 两件套；UI 永远不回显值。
5. **可恢复**：每个阶段有 plan/apply/verify、状态、next；中断后 `ch setup`
   或 `ch onboard --resume` 继续。

## 1. 为什么不能把设置放进浏览器

| 风险 | 浏览器表单 | 终端/离线 |
|---|---|---|
| root 私钥/助记词 | 进程内存、扩展、截图、XSS | 离线 ceremony，不进浏览器 |
| App 私钥 | GitHub manifest 返回的 PEM 会进页面 | 内存中直接上传，立即清零 |
| GitHub token | localStorage/sessionStorage/日志 | `gh auth`/OS keychain，UI 不可见 |
| CSRF/DNS rebinding | 需要额外防护 | 不暴露 HTTP 写接口 |
| 肩窥/录屏 | 表单回显 | TTY 隐藏输入、一次性确认 |
| agent 会话污染 | 浏览器与 agent 同机 | operator 独立会话（ADR 0006） |

结论：**浏览器可以做“选择、预览、复制命令、看状态”，不能做“输入或保存
长期 secret”**。如果未来要做网页内输入，只允许一次性、短生命周期、明确标注
“不推荐用于 root/App key”的 operator 模式，并且必须通过 loopback + 一次性
nonce + 不落盘；默认不提供。

## 2. 用户与入口

| 用户 | 目标 | 入口 |
|---|---|---|
| 评估者 | 不配置，先看价值 | `ch demo` / `ch observe` / `ch ui` |
| 新仓库 owner | 从零接入 | `ch setup`（推荐 shadow） |
| 老仓库 owner | 在现有 CI/分支保护上接入 | `ch setup --adopt` |
| 维护者/root principal | 建 App、传 secret、签 root、canary | `ch setup` 的 operator 阶段 |
| 审计/安全 | 看凭据清单、指纹、轮换状态 | `ch ui` 的“凭据”页 / `ch credentials status` |
| Agent | 不接入；只读/提交 PR | `ch why --json` / PR check |

`ch ui` 的 Setup 页提供两种按钮：

- **只读接入计划**：显示当前仓库属于 new/existing/partial/self-hosted，
  以及下一步命令；不写任何东西。
- **在终端开始接入**：显示 `ch setup`（或 `ch setup --adopt`）命令和一次性
  handoff code；用户在 operator 终端执行。UI 轮询状态，完成后刷新。

## 3. 新仓库：从零到 R0

### 3.1 前置检查（自动）

- 目标是一个 GitHub 仓库（`origin` 可解析），当前用户有 admin 权限。
- Python 3.12、`ch` 已安装、`gh` 可选但推荐。
- 默认分支受保护、有 merge queue 与否会被记录，不假设。
- 没有 `change-harness.yaml` / `root/` / 自托管 marker。

### 3.2 阶段

| 阶段 | 用户看到 | 用户做什么 | 写什么 | 口令/密钥 |
|---|---|---|---|---|
| 0 Discover | 仓库、语言、测试命令、现有 CI、分支保护 | 确认/修正 | 无 | 无 |
| 1 Choose tier | `observe` / `shadow` / `enforce R0` 三张卡 | 选 shadow（默认） | 无 | 无 |
| 2 Profile | 检测到的 static/tests/docs 命令、超时、风险映射 | 编辑/确认 | `profiles/change-harness.json` | 无 |
| 3 Scaffold | 将写入的 config/policy/workflow 清单 | 确认 `--apply` | `change-harness.yaml`、`policies/consumer.policy.json`、`.github/workflows/change-harness-shadow.yml` | 无 |
| 4 Shadow canary | 开一个 docs-only PR；显示风险报告 | 打开 PR、看结果 | 仅 GitHub PR | 无 |
| 5 Enforce opt-in | 说明将新增的 required check/规则 | 确认 | 无 | 无 |
| 6 Apps | 两个 App 的用途、权限、安装按钮 | 浏览器同意两次 | `root/apps.yaml`、App ID | App 私钥由 manifest 返回后直接上传 |
| 7 Environment | `admission` 环境、分支策略、10 个 secret 的名字 | 确认 | GitHub environment/secrets | token 走 `gh auth`；signing key 现场生成 |
| 8 Root |  custody 选择、root kit 下载、离线步骤 | 在离线机器跑 ceremony | `root/` 公开产物 | root 私钥/passphrase 只在离线机 |
| 9 Rules | ruleset/required check/merge queue 的 diff | 确认 apply | GitHub settings | 无 |
| 10 Canary | 正例合并 + 反例拒绝 + ledger 事件 | 看报告/确认 | 两个 PR | 无 |
| 11 Done | 状态、凭据指纹、轮换/退出入口 | 完成 | 无 | 无 |

### 3.3 命令行 UX

```bash
ch setup                         # 新仓库向导；默认 shadow
ch setup --tier shadow           # 只到 shadow
ch setup --tier enforce          # 到 R0
ch setup --adopt                 # 老仓库 reconcile
ch setup --resume                # 从上次中断继续
ch setup --operator              # 显式进入 operator 阶段；必须 TTY
ch setup --json                  # 机器可读计划/报告
```

`ch setup` 是 `ch onboard` 的状态机前端：它不复制裁决逻辑，只负责问问题、
展示 diff、调用 `onboard`/`github_settings`/`bootstrap`/`root_sign` 的现有
能力。`ch onboard` 保留为低层/自动化入口。

### 3.4 新仓库的关键默认值

- **默认 shadow**，不默认 enforce；用户先看到真实 PR 的风险报告。
- **默认 lightweight layout**；full layout 只在用户明确选择时出现。
- **默认检测到的 profile**，但必须让用户 review；不静默采用错误命令。
- **默认不覆盖已有分支保护/规则**；冲突时 fail closed 并给出手工步骤。
- **默认不生成 dev root**；root 必须走 ceremony。未来 disposable sandbox
  另立 `sandbox: true`，不可升级。

## 4. 老仓库：在现有系统上接入

### 4.1 先 reconcile，再 shadow，再 enforce

| 检测到 | 处理 |
|---|---|
| 已有 `change-harness.yaml` | 校验 schema/模式；diff 当前值；不覆盖未知字段 |
| 已有 `root/` | 验证 root 签名/fingerprint；复用；不重新生成 |
| 已有两个 App | `GET /app` + installation 校验；权限一致则复用；不一致 fail closed |
| 已有 `admission` 环境/secret | 只校验名称；不读值、不覆盖；缺失的补齐 |
| 已有 shadow workflow | 复用；检查 pin 是否可更新 |
| 已有 required check `change-harness/verdict` | 校验创建者 App ID；不一致说明冲突 |
| 已有组织级 ruleset/经典保护 | 计划 diff；能合并且不破坏才 apply；否则手工 |
| 已有其他 CI required checks | 保留；只追加自己的 check；不替代 |
| monorepo | 检测子项目 profile；允许 `--profile` 覆盖；路径范围写进 policy |
| 已有 ledger/账本分支 | 只读校验；不重写历史；冲突时拒绝 |
| self-hosted marker | 拒绝 onboard；只读观察 |

### 4.2 老仓库阶段

```text
discover -> reconcile -> shadow -> (optional) enforce -> canary -> report
```

`reconcile` 是新增阶段：它把“已经存在的东西”变成可复用/需修复/需人工处理
三类，输出一张表：

```json
{
  "reuse": ["root/lightweight-policy.json", "app adjudicator"],
  "repair": ["profile missing tests phase", "shadow workflow pin stale"],
  "manual": ["org ruleset requires workflow X", "branch protection bypass list"],
  "will_write": ["policies/consumer.policy.json", ".github/workflows/..."],
  "will_not_touch": ["existing required checks", "existing secrets"]
}
```

### 4.3 迁移的安全规则

- **不覆盖**已有 secret/环境/规则；只补缺失项。
- **不删除**已有 workflow/CI；只新增薄 caller。
- **不绕过**已有分支保护；冲突时让用户修，不静默放宽。
- **不改写**已有 ledger；只追加新事件。
- **不继承**工厂身份/root；老仓库没有 root 就必须 ceremony。
- **可退出**：`ch setup disable` 降回 shadow；`ch setup uninstall --plan`
  列出清理步骤，root/ledger 默认保留。

## 5. 口令与凭据管理

### 5.1 没有“change-harness 账号密码”

身份来自 GitHub。change-harness 不建本地账号、不存用户密码。需要管理的是
**服务凭据**，不是用户登录口令。

### 5.2 凭据矩阵

| 凭据 | 谁输入 | 存在哪 | UI 能看到 | 轮换 | 恢复 |
|---|---|---|---|---|---|
| GitHub token | operator 在终端 `gh auth login`/device flow | `gh`/OS keychain；或短期环境变量 | 只显示“已认证/未认证” | `gh auth refresh` / 重新登录 | 重新登录 |
| App 私钥（adjudicator 与 merger） | GitHub manifest flow 自动返回 | `admission` environment secret | 只显示 App ID/installation/权限 | 重建 App 或更新 secret | 重新创建 App |
| signing key + passphrase | `ch setup` 现场生成 | 私钥/密码上传 environment；加密备份离线可选 | 只显示公钥指纹/是否存在 | 生成新 key、更新 digest、重签 policy | 重新生成（旧 permit 不追溯） |
| root 私钥 + passphrase | 离线 ceremony | 离线加密私钥 + 分离保存的 passphrase | 只显示 fingerprint/custody/上次验证 | 新 ceremony + 新 epoch | 两件套 restore-check |
| admission environment secret | 由上述流程上传 | GitHub encrypted secrets | 只显示名称/缺失 | 对应凭据轮换 | 重新上传 |
| ledger/回执 | 系统生成 | `ledger` 分支/工件 | 只读查看 | 不轮换 | 从账本/回执验证 |

### 5.3 输入方式（按安全级别）

1. **GitHub token**：首选 `gh auth login`（device flow，浏览器授权，token 进
   `gh` 的 keychain）；`ch setup` 只调用 `gh auth status`，不读取 token 值。
   没有 `gh` 时，`ch auth login` 在 TTY 里隐藏输入，写入 OS keychain；绝不
   写仓库/日志。
2. **App 私钥**：`ch setup` 启动 GitHub App manifest flow；conversion 返回的
   PEM 只在同进程内存中，立即 `PUT` 到 `admission` environment secret，然后
   清零；不落盘、不打印、不进 argv。
3. **signing key/passphrase**：`ch setup` 生成随机 passphrase，在 TTY 显示
   一次并要求用户确认已保存；私钥加密后上传；默认上传成功后删除本地临时
   私钥；需要备份时显式 `--keep-keys` 到仓库外。
4. **root 私钥/passphrase**：离线机器上 `ch root ceremony`；passphrase 通过
   `COSIGN_PASSWORD` 环境传入，不进 argv；恢复材料是“加密私钥 + passphrase”
   两件套，UI 只显示 fingerprint 和 `restore-check` 是否通过。
5. **一次性 handoff code**：`ch ui` 显示的 `ch setup` 命令带一次性 nonce；
   终端消费后失效；UI 轮询状态，不传递 secret。

### 5.4 凭据清单（UI 只读页）

`ch ui` 新增“凭据”页（或 Setup 页内的卡片）：

```text
GitHub 身份        [已认证]  gh auth / keychain        [重新登录]
Adjudicator App    [已安装]  id 12345, 权限 checks:write [验证] [重建]
Merger App         [已安装]  id 12346, 权限 contents:write [验证]
Signing keys       [2/2]     evidence sha256:…, permit sha256:… [轮换]
Admission env      [存在]    main-only, admin bypass=false [查看规则]
Root               [已签名]  fingerprint sha256:…, custody offline [restore-check]
Ledger             [可读]    last event seq 42           [打开]
```

- 值永不显示；只显示 ID/指纹/名称/状态。
- 每个动作都是终端 handoff 或只读验证；没有“在浏览器保存”按钮。
- 数据来源：`/api/v1/credentials`（只读元数据）+ `GET /app` 校验（需要
  operator token，由 `ch credentials verify` 在终端执行）。

### 5.5 轮换与恢复

- **signing key**：生成新 key → 上传 → 更新 public digest → root 重签 policy
  → canary。旧 permit 不追溯；报告里写清楚。
- **App key**：重建 App 或更新 environment secret；旧 installation 失效；
  required check 的 App ID 要同步；canary 验证。
- **root**：新 ceremony + 新 epoch；旧回执仍可用旧公钥验证；账本保留。
- **GitHub token**：`gh auth refresh` 或重新登录；UI 只看到状态变化。
- **离任**：org-owned App + root 离线保管；用户级 App 明确标注“离任风险”，
  推荐 org 所有。

## 6. UI 设计

### 6.1 Setup 页状态

| 状态 | 判定 | 主行动 |
|---|---|---|
| `observe` | 无 config/root | “开始接入（默认 shadow）” |
| `new` | 有 git remote、无 config | “生成接入计划” |
| `partial` | 有 config 但缺 profile/root/Apps | “修复/补齐” |
| `existing` | config/root/Apps 部分存在 | “reconcile 并 shadow” |
| `enforce` | 已 enforce | “查看 canary/凭据” |
| `self-hosted` | self-hosted marker | 只读；“这是部署实例” |

### 6.2 布局

```text
┌──────────────────────────────────────────────────────────────┐
│ 接入向导  新仓库 / 老仓库        [只读计划] [在终端开始]      │
├───────────────┬──────────────────────────────┬───────────────┤
│ 步骤           │ 当前步骤                     │ 操作员交接     │
│ 1 发现         │ 检测到 Python 3.12 …         │ 需要终端：     │
│ 2 选择层级     │ [shadow] [enforce]           │ ch setup …    │
│ 3 Profile      │ static: pytest …             │ 一次性 code   │
│ 4 脚手架       │ 将写入 3 个文件 [查看 diff]  │ [复制命令]    │
│ 5 身份         │ 2 个 App，2 次浏览器同意     │ 不在此输入 key│
│ 6 凭据         │ 10 个 secret，只显示名字     │ 终端输入      │
│ 7 Root         │ 离线 kit / restore-check     │ 离线机器      │
│ 8 规则         │ required check diff          │ 终端 apply    │
│ 9 Canary       │ 正例/反例 + ledger            │ 只读进度      │
└───────────────┴──────────────────────────────┴───────────────┘
```

- 左栏是阶段时间线；中栏是当前步骤的表单/预览；右栏永远是“需要终端做什么”。
- 每步只有一个主按钮；破坏性动作需要输入仓库名确认。
- 所有命令可复制；复制内容带一次性 nonce（如适用）。
- 失败时显示错误码、原因、修复命令、文档链接；支持 `resume`。
- 不做“保存并继续”的 secret 表单；没有密码输入框用于 root/App key。

### 6.3 新仓库 vs 老仓库的首页

**新仓库**

```text
未发现 change-harness 配置。
建议顺序：先 shadow（10 分钟，零 secret），再 enforce。
[生成 shadow 计划]  [直接看 enforce 计划]  [只观察]
```

**老仓库**

```text
检测到：
  change-harness.yaml (shadow)
  root/lightweight-policy.json (已签名, fingerprint …)
  adjudicator App id 12345 (已安装)
  admission environment (存在, 10 个 secret)
  required check change-harness/verdict (已存在)
可以复用；需要修复 2 项；1 项需要人工处理。
[reconcile 计划]  [继续 shadow]  [查看冲突]
```

## 7. 架构与接口

### 7.1 进程与边界

```text
ch setup (TTY) ──> onboarding state machine ──> GitHub API / environment
      │                    │
      │                    ├─> root kit / offline ceremony
      │                    └─> canary / ledger
      │
ch ui (127.0.0.1) ──> /api/v1/setup/plan (read-only)
      │              /api/v1/credentials (metadata)
      │              /api/v1/setup/handoffs (nonce, status)
      └─ 浏览器只显示/复制，不接收 secret
```

- `ch setup` 是接入的唯一写入口；`ch ui --setup` 只增加“安全本地动作”
  （写 scaffold、生成 plan、轮询 handoff），不接收 secret。
- `setup` 状态与 `onboard` 共用：`.change-harness/state/onboard.json` 或
  `~/.local/state/change-harness/<repo>/setup.json`；不存 secret。
- 未来 hosted 控制面只复用 `/api/v1/setup/plan` 和 `/api/v1/credentials`
  的只读部分；写入仍由客户环境的 operator 完成。

### 7.2 接口草案

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/v1/setup/plan` | new/existing/partial/self-hosted + 阶段 + 下一步 |
| GET | `/api/v1/credentials` | 元数据：名称、状态、指纹、App ID；无值 |
| POST | `/api/v1/setup/handoff` | 生成一次性 nonce + 命令；不执行 secret |
| GET | `/api/v1/setup/handoff/{id}` | 轮询状态；只返回阶段/结果 |
| POST | `/api/v1/setup/local-apply` | 仅本地 scaffold（config/profile/templates），需 operator token + CSRF |
| POST | `/api/v1/setup/disable` | 降回 shadow；需 operator token |

所有写接口要求：loopback、Host 校验、`Authorization: Bearer`、一次性 nonce、
`Origin` 校验、无 cookie 认证、请求体大小限制；默认关闭，`ch ui --setup`
才启用。

### 7.3 命令草案

```bash
ch setup                     # 新仓库
ch setup --adopt             # 老仓库 reconcile
ch setup --tier shadow       # 到 shadow
ch setup --tier enforce      # 到 R0
ch setup --resume
ch setup --operator          # 需要 TTY，执行敏感阶段
ch setup disable             # 降级
ch setup uninstall --plan    # 清理计划
ch auth login|status|logout  # GitHub 身份
ch credentials status|verify|rotate  # 元数据/验证/轮换
```

## 8. 安全与威胁模型

| 资产 | 威胁 | 缓解 |
|---|---|---|
| root 私钥/passphrase | 浏览器/日志/agent 读取 | 只在离线 TTY；UI 不提供输入；`CI` 拒绝 |
| App 私钥 | 落盘/截图/进程列表 | manifest 内存持有→立即上传→清零；不打印 |
| GitHub token | localStorage/日志/argv | `gh auth`/keychain；不接受 `--token`；redaction |
| 一次性 handoff | 被本地恶意进程复用 | 短 TTL、单次消费、绑定 repo/阶段 |
| 浏览器写接口 | CSRF/DNS rebinding/XSS | loopback、Host、Bearer、Origin、nonce、CSP、no cookie |
| 社会工程 | 伪装“输入 root 口令” | UI 明确写“永远不会在这里问 root passphrase” |
| 误覆盖 | 破坏现有 CI/规则 | reconcile 只补缺；冲突 fail closed；默认 shadow |

## 9. 实施路线

| 阶段 | 交付 | 验收 |
|---|---|---|
| P0 | Setup 页只读：new/existing/partial/self-hosted、阶段、下一步；`/api/v1/setup/plan`；“在终端开始”命令 | 新/老仓库都能看到正确路径；无写操作 |
| P1 | `ch setup` 终端向导（新仓库 + 老仓库 reconcile）；local scaffold apply；shadow canary | 新仓库 10 分钟到 shadow；老仓库不覆盖已有配置 |
| P2 | App manifest flow；environment/secrets；root kit；rules；canary/report | 两次安装 + 一次 root 恢复确认；无复制粘贴 |
| P3 | `ch ui --setup` 安全本地动作；凭据清单；轮换/退出；hosted 只读适配 | 本地写操作有 CSRF/nonce 测试；无 secret 进浏览器 |
| P4 | GitLab/Gerrit onboarding；org 多仓库 | post-v0.1 |

### P0 的具体改动（下一步）

1. `src/change_harness/local_ui/api.py`：
   - `build_setup_plan(context)`：分类 new/existing/partial/self-hosted；
     返回 stages、next、reconcile 摘要、credential metadata（本地可读部分）。
   - `build_credentials(context)`：只读元数据；不调用 GitHub。
2. `local_ui/server.py`：新增 `/api/v1/setup/plan`、`/api/v1/credentials`。
3. `ui/assets/app.js`：Setup 页改成“向导 + 终端 handoff”布局；新增“凭据”卡。
4. `i18n.js`：中文/英文字符串。
5. 测试：新仓库、老仓库、partial、self-hosted、无 token、secret 不出现在
   response、handoff nonce 单次。
6. 文档：本页 + `local-ui.md` 的“下一步”链接。

## 10. 验收标准

- **新仓库**：按 `ch setup` 默认路径，10 分钟内得到真实 PR 的 shadow 报告；
  30 分钟内完成 R0 enforce（2 次 App 安装 + 1 次 root 恢复确认）。
- **老仓库**：已有 config/root/App/secret 不被覆盖；reconcile 明确列出
  reuse/repair/manual；shadow 可先跑；冲突时 fail closed。
- **口令**：浏览器响应/日志/报告中不出现 token、App PEM、root key、
  passphrase；root 输入只出现在离线 TTY。
- **恢复**：任一步中断后 `ch setup --resume` 可继续；状态丢失可从仓库/
  GitHub 重建。
- **退出**：`ch setup disable` 降回 shadow；`uninstall --plan` 列出清理步骤，
  root/ledger 默认保留。
- **文档**：新用户只读一页就能知道“我现在在哪、下一步在终端做什么”。

## 11. 开放问题

1. `ch setup` 是复用 `ch onboard` 的子命令，还是独立顶层命令？建议独立，
   `ch onboard` 保留低层。
2. GitHub token 是否强制 `gh auth`，还是允许 `GITHUB_TOKEN` 环境变量？
   建议两者都支持，UI 只显示状态。
3. root 恢复材料是否做真正的助记词派生？v0.1 不建议；保持加密私钥 +
   passphrase 两件套。
4. org-owned App 需要 org owner；普通用户只能 user-owned，UI 必须提示
   离任风险。
5. 是否提供 disposable sandbox 的 dev root？建议 P4 再议，且不可升级。
6. 老仓库 reconcile 是否需要 dry-run diff 的机器可读格式？建议需要，
   `ch setup --adopt --json`。
