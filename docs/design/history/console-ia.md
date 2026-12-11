# 控制台信息架构（Console IA）：从单仓库查看器到多仓库准入台

> Historical/design snapshot. Not current enforcement; see the Local UI page for v0.1.


> 状态：历史 IA 研究；v1 产品界面已收敛为“顶部栏 + 单列 + 抽屉”，以实现基线
> [Local console](../adoption/local-ui.md) 为准。本文保留信息清单、scope 和参考分析。
> 关系：本文是信息架构研究记录，曾用于 v0.1 多栏原型；v1 产品界面已收敛为
> [Local console](../adoption/local-ui.md) 的顶部栏 + 单列 + 抽屉，不再按本文的页面组织
> 推进。
> 不变量：裁决仍由 `policy`/`verify`/`permit`/ledger 产生；控制台不是
> authority；浏览器不持有 root/App/长期 secret。

> **Pre-v1 snapshot note (2026-12-05):** section 0 and the 54-item coverage
> table describe the early multi-column prototype, not the current Local UI or
> hosted Remote UI target. Hosted UI scope is ADR 0041/0043 target.

## 0.0 早期 v0.1 多栏原型（历史）

- 本地 workspace registry（`src/change_harness/local_ui/workspace.py`）：多 repo/checkout、去重、原子写、路径脱敏。
- 左/中/右三栏 shell：repo switcher、Portfolio、Repo Home、Admissions、Readiness、Trust、Setup、Help。
- 只读 API：`/api/v1/workspace`、`/api/v1/repos/{id}/home|status|setup|readiness|trust|admissions|config`。
- Add repo：只写 workspace registry；`POST /api/v1/workspace/repos` 有 token/Origin/JSON/大小校验。
- Admissions：本地 `ledger/events.jsonl` 或 `ledger` 分支只读；事件详情与证据元数据。
- Trust：`root/apps.yaml`、root policy、公钥文件摘要、revocations 的元数据；不显示值。
- 早期原型：中文优先 + 英文切换；30→37 项 UI 测试。
- v1 已改为中文 only、单列、四状态和保护快照；详见 [Local console](../adoption/local-ui.md)。

## 0. 结论

当前 `ch ui` 不是“界面设计”，而是把 5 个 API builder 直接做成了 5 个 tab：

| 当前 tab | 实际内容 | 问题 |
|---|---|---|
| Overview | `build_status` | 用本地 checkout 的 `observe.status` 当仓库级结论 |
| Readiness | `build_doctor` | remote 永远是 `SKIP`，本地全绿容易被读成“健康” |
| Risk | `build_observe` | 把策略、checkout diff、决定三种 scope 混在一个页面 |
| Setup | `build_onboard` | 只到本地 scaffold plan，接入是死路 |
| About | `build_meta` | 静态参考占用 20% 主航，Admissions/Trust 却没有入口 |

5 个角色（IA、平台、安全、产品、设计系统）独立分析后的共同结论：

1. **先定义对象和 scope，再谈页面。** 需要区分 `Global / Owner / Repo /
   Checkout / PR-Decision` 五个 scope；仓库（repo）和本地 checkout 不是一回事。
2. **多仓库是一等需求。** 需要一个本地 workspace registry、repo switcher、
   add repo、portfolio、search、alerts；切换仓库是视图操作，不是授权操作。
3. **Admissions 和 Trust 必须成为一级栏目。** 当前控制台回答不了“这个 PR
   为什么被拒绝/允许”和“这个仓库现在真的受保护吗”。
4. **Risk 不再是一级 tab。** 策略风险归 Trust，决定风险归 Admissions，本地
   diff 归 Repo Home 的“checkout preview”，并明确标注 preview。
5. **Setup 是依赖图，不是 12 步线性向导。** 只有一个 canonical next；敏感
   动作通过终端 handoff；凭据的持续状态归 Trust，不归 Setup。
6. **凭据只显示元数据。** 六态：absent / present / verified / stale /
   invalid / revoked；`present` 不等于 `valid`；浏览器不接收 Secret/Root。
7. **视觉方向是“签章台”，不是通用 dashboard。** 中性纸墨色 + 少量 emerald
   仪表灯；先规则线后卡片；一个结论带；拒绝 card soup、渐变、发光和巨型状态字。

覆盖度事实：在 54 项用户可能需要的信息中，当前实现约 **6 项完整、20 项部分、
28 项缺失**；最完整的恰好是最容易被误读的“本地 checkout 预览”。

## 1. 方法：多角色协同

| 角色 | 关注点 | 主要结论 |
|---|---|---|
| IA / UX Research | 信息清单、分类、导航、多仓库 | 7 个信息类；G/O/R/C/P scope；repo switcher + portfolio；Risk tab 删除 |
| 多仓库平台架构 | 实体、添加仓库、切换、扩展 | Workspace/Repo/RepoLink 分离；add ≠ onboard；1/10/100 仓库策略；本地优先 |
| 安全与信任架构 | 敏感级、浏览器边界、凭据生命周期 | P/I/S/R 分级；浏览器只拿 P/I；凭据六态；root 永远离线 |
| 产品 / 交互设计 | 角色、任务、屏幕、流程 | 当前 tab = API builder；v0.1 做 truth/routing/handoff；v0.2 做安全动作 |
| 设计系统 / 中文内容 | 视觉、组件、术语、可访问性 | “签章台”方向；emerald ≤5%；verdict band；中文术语表 |

本文是这 5 份分析的合成，不是任何单一视角的延续。

## 2. Scope 与对象模型

### 2.1 五个 scope

| Scope | 含义 | 典型信息 | 不允许 |
|---|---|---|---|
| **G — Global / Workspace** | 当前操作者的本地工作区 | repo 清单、最近、固定、搜索、告警、偏好、机器就绪 | 把某个 repo 的结果说成全局 |
| **O — Owner / Org** | GitHub 用户或组织 | 组织策略、App 所有权、跨 repo posture、离任风险 | 把 org admin 当 root |
| **R — Repo** | `owner/name` + 不可变 repo ID | 模式、策略、App/安装、规则、决定历史 | 用本地路径当 repo 身份 |
| **C — Checkout** | 本地 clone/worktree | 分支、HEAD、dirty、changed paths、本地 preview | 把 checkout 预览当 PR 决定 |
| **P — PR / Decision** | 一个 change 的裁决证据 | verdict、risk、evidence、permit、ledger、merge | 跨 repo 聚合成“全局允许” |

### 2.2 核心实体

```mermaid
erDiagram
  USER ||--o{ WORKSPACE : owns
  WORKSPACE ||--o{ REPO_LINK : contains
  REPO ||--o{ REPO_LINK : "checked out as"
  ACCOUNT ||--o{ REPO : owns
  ACCOUNT ||--o{ APP : owns
  APP ||--o{ INSTALLATION : has
  INSTALLATION }o--o{ REPO : grants
  REPO ||--o{ ADMISSION_CONFIG : "versioned by commit"
  REPO ||--o{ SETUP_RUN : "has"
  REPO ||--o{ DECISION : produces
  DECISION ||--o| PERMIT : "may yield"
  PERMIT ||--o{ LEDGER_EVENT : "recorded as"
  REPO ||--o{ ALERT : raises
```

| 实体 | 关键身份 | Source of truth | 说明 |
|---|---|---|---|
| User | 本地 `user_id`；provider subject | GitHub/OS/OIDC | 没有 change-harness 密码 |
| Account | `account_id`；provider numeric ID | GitHub | `login` 可变，不能做主键 |
| Workspace | `workspace_id` | 本地 `workspace.json` | 操作者的 repo 集合/偏好；不是安全边界 |
| Repo | `repo_id`；`provider_repo_id` | GitHub 远端 + committed config | `owner/name` 只是显示；rename/transfer 保留 ID 与 aliases |
| RepoLink | `link_id` = repo + 本地路径 + worktree | 文件系统/Git | 同一 repo 可有多个 checkout；本地路径不进 API |
| App | `(provider, app_id)` | GitHub App API | adjudicator 与 merger 分离；Private key 不属于实体 |
| Installation | `(provider, installation_id)` | GitHub | 一个 App 可有多个安装；按安装 ID 区分 |
| AdmissionConfig | `(repo_id, commit_sha)` / digest | committed `change-harness.yaml` | “当前配置”必须说明 commit |
| SetupRun | `(repo_id, workspace_id)` | 本地 state + 实时观测 | 只是 advisory；satisfied 必须重新观测 |
| CredentialMetadata | `(scope, kind, name, repo_id?)` + fingerprint | secret store 的值 + 元数据 registry | 只显示名字/ID/指纹/状态 |
| Decision | `(repo_id, change, head, policy_digest)` | evidence + policy 重算 | 可重算；不是 merge authority |
| Permit | `permit_id`；exact tree | 签名 permit + ledger | 短 TTL、单次消费；UI 只读元数据 |
| LedgerEvent | `(repo_id, seq)` + hash chain | ledger 分支 | 按 repo/部署，不允许“全局账本” |
| Alert | `dedupe_key` | 本地派生（v0.2） | 告警是观察，不是授权 |

### 2.3 身份规则

1. 不用 `login`、`owner/name`、文件路径做主键；用本地 `repo_id` +
   `provider_repo_id`。
2. `Repo` 与 `RepoLink` 分离：决定属于 repo/PR；本地 preview 属于 checkout。
3. 一个 repo 的多个 checkout 在 switcher 中分组显示，不能按 slug 去重。
4. rename/transfer 保留 `repo_id` 与旧 `full_name` aliases；archived 只读；
   deleted 保留 tombstone 和历史证据。
5. 凭据按 `(repo_id, installation_id, credential_id)` 绑定；不能只按 App ID
   或 slug。

## 3. 信息分类：7 类

| # | 类别 | 回答的问题 | 关键内容 | 主要 scope | 敏感级 | 新鲜度 |
|---|---|---|---|---|---|---|
| 1 | **Workspace & Access** | 我在哪些仓库里？这台机器/身份能做什么？ | console 身份、repo 清单、switcher、add repo、search、alerts、偏好、`gh auth`/cosign 就绪 | G/O | Public/Internal | 静态/实时 |
| 2 | **Repository & Configuration** | 这是什么仓库？如何配置？实际是什么模式？ | repo 身份/所有权、declared config、effective posture、policy/risk model、forge merge settings、checkout state | R/C | Internal/Sensitive | 版本化/实时 |
| 3 | **Setup & Lifecycle** | 如何从“没有”到“已验证”？ | 分类（new/existing/partial/self-hosted）、依赖图、canonical next、plan diff、reconcile、handoff、canary、disable/uninstall | R | Internal/Sensitive | 实时/按次 |
| 4 | **Readiness & Health** | 现在真的能工作吗？ | overall readiness、逐项 check、remote coverage、drift、runtime/tool、ledger health、freshness | R/C/O | Internal | 实时/带时间戳 |
| 5 | **Admissions & Evidence** | 这个 change 为什么被允许/拒绝？能证明吗？ | decision list/detail、risk、reasons、evidence、permit、ledger/merge trail、refusal、replay、local preview | P/C | Internal/Sensitive | 不可变 |
| 6 | **Trust & Governance** | 谁/什么被授权？授权健康吗？ | trust policy/root、credential inventory、App verification、custody/recovery、seats/grants、freeze/revocation、org posture、audit export | R/O | Sensitive/Secret metadata | 按验证/实时 |
| 7 | **Reference & Help** | 这是什么意思？怎么修？ | security model/coverage、docs、glossary、error catalog、support bundle | G | Public | 静态 |

### 3.1 全局规则

1. **每个事实只有一个 canonical home。** 可以链接，不能复制。例如 policy
   digest 属于 Trust；Overview 只显示 badge 并链接。
2. **每个事实带 scope。** 卡片/行/徽章必须能说明 G/O/R/C/P。
3. **每个可过期事实带 provenance。** `source`、`observed_at`、
   `verified_by`、`stale_after`、`coverage`。
4. **Secret/Root 永不进浏览器。** 只显示 name/ID/fingerprint/status。
5. **green aggregate 必须说明 coverage。** 未检查 remote 不能显示“健康”，
   只能显示“本地无阻塞；远程未验证”。
6. **动作有安全等级。** 只读、复制命令、终端 handoff、破坏性 operator 动作；
   UI 不能把它们画成同一种按钮。

### 3.2 覆盖度

| 类别 | 项数 | 完整 | 部分 | 缺失 | 最大缺口 |
|---|---:|---:|---:|---:|---|
| Workspace & Access | 8 | 1 | 3 | 4 | 无 workspace、repo 清单、search、alerts、auth/tool 状态 |
| Repository & Configuration | 7 | 1 | 5 | 1 | 无所有权、effective ceiling、forge settings |
| Setup & Lifecycle | 12 | 0 | 4 | 8 | 不是 setup 状态机；无 reconcile/handoff/canary |
| Readiness & Health | 7 | 2 | 3 | 2 | remote 永远 SKIP；无 drift/ledger health |
| Admissions & Evidence | 8 | 1 | 2 | 5 | 无 PR/decision/evidence/permit/ledger |
| Trust & Governance | 8 | 0 | 1 | 7 | 无凭据清单/App/root 验证/seats/freeze/org |
| Reference & Help | 4 | 1 | 2 | 1 | 无 glossary；错误只是消息 |
| **总计** | **54** | **6** | **20** | **28** | **52% 缺失** |

## 4. 多仓库模型

### 4.1 Workspace registry

本地一个 JSON 文件（建议 `~/.config/change-harness/workspace.json`）保存：

- `repo_links`：repo_id、路径、worktree、最近使用、固定、别名；
- `active_repo_id`、`pinned_repo_ids`、`recent_repo_ids`；
- UI 偏好（语言、主题、密度、默认落地页）；
- 不含 secret、token、App PEM、root 材料。

它是“Add repo”唯一允许写入的本地状态；不写 repo、不写 GitHub。丢失 registry
只丢 pins/recents，不丢证据。

### 4.2 添加仓库：Add ≠ Onboard

| 路径 | v0.1 | 说明 |
|---|---|---|
| 本地目录 | 支持 | 选择已有 checkout；校验 `.git`/`change-harness.yaml` |
| 手动 `owner/name` | 仅显示/链接 | 没有本地 checkout 时只能作为链接，不能 observe |
| App installation 发现 | v0.2 | 通过 GitHub App 列出已安装仓库；需要 operator token |
| Org scan | v0.2 | 扫描 org 仓库；需要 org 权限；只读发现 |
| CLI link | 支持 | `ch workspace add <path>` / `ch ui --repo <path>` 的持久化版本 |

Add repo 流程：

1. 选择本地目录；
2. 校验并推断 slug（`change-harness.yaml` 优先，其次 git origin）；
3. 预览“将读取什么、不会写什么”；
4. 写入 workspace registry；
5. 打开该 repo 的 Home；
6. 同路径 = 聚焦已有；同 slug 不同路径 = 第二个 checkout；
7. “Forget” 只移除视图；uninstall 是 operator 终端动作。

**Add repo 永远不创建 App、secret、root、ruleset。** 那是 Setup。

### 4.3 Repo switcher

全局栏中的一个控件，位于 Find 左侧：

- 行内容：`owner/name`、checkout basename、branch、tier、health dot、
  alert count、last decision age。
- 分组：按 `owner/name` 分组，多个 checkout 展开显示；不要按 slug 去重。
- 排序：pinned → recent → alphabetical；内联搜索。
- 缺失 checkout：保留条目并显示“checkout not found”，不能静默删除。
- 切换：更新 URL（`#/r/<repoKey>/...`），保留滚动位置；不重新要 token。
- 切换是视图操作，不是授权操作；不能复用上一个 repo 的 decision/permit。

### 4.4 Portfolio 与规模

| repo 数 | 行为 |
|---:|---|
| 1 | 直接进入该 repo Home；仍保留 switcher/add |
| 10 | Portfolio 作为落地页；pinned/recent；按 owner 分组；有界预取 |
| 100 | Search-first；分页/虚拟列表；缓存摘要；detail 才 live observe；不每次全量 scan |

Portfolio 展示：repo、owner、tier、health、last decision、alert count、
last synced。聚合只给计数/覆盖/unknown，不给“全局允许”。

### 4.5 搜索与告警

- **Find**：⌘K/Ctrl-K 命令面板；默认当前 repo，可切 All repos；过滤器
  `repo:`、`type:decision|credential|check`、`status:blocked`；显示覆盖范围
  “searched N of M”。
- **Alerts**：叫 Alerts，不叫 Notifications；本地派生，不承诺投递；分
  blocking/attention/info；按 rule+scope+object 去重；没有 remote 检查时
  不能显示“all clear”。

### 4.6 本地 vs 托管

| 能力 | 本地 v0.1/v0.2 | 托管 v1（只读） |
|---|---|---|
| 观察 worktree、解析 config、setup plan、凭据元数据 | 是 | 可复用 |
| root/App/secret 操作 | 本地/离线 | **永不** |
| 多 repo 清单、搜索、告警、drift | 本地 registry/CLI 同步 | 持续 inventory/webhook |
| 多用户/RBAC/SSO | 否 | 是 |
| 决定/permit/ledger | 本地/ledger 分支 | 只读索引，不签不发 |

托管服务只做 read-only index/audit/org posture；不能持有 root、App 私钥、
signing key，也不能成为 merge authority。

## 5. 导航模型

### 5.1 目标 shell

```text
Global bar:  [Workspace] [Repo switcher] [+ Add repo] [Find ⌘K] [Alerts] [Help] [Preferences]
Workspace portfolio (G/O): repo cards/table grouped by owner; add repo empty state
Repo header (R/C): owner/name · checkout · branch · tier · health · last updated · refresh
Repo nav (R): Overview | Admissions | Readiness | Trust | Setup
Governance (O): org policy/rulesets · App ownership · cross-repo posture · offboarding
Help (G): version/API · security model · docs · glossary · error catalog · support
```

### 5.2 Sitemap

```text
Workspace
├── Portfolio (G/O)
│   ├── repo card → Repo
│   └── Governance (O)
├── Repo (R)
│   ├── Overview
│   ├── Admissions
│   │   ├── decision list
│   │   └── decision detail → evidence / permit / ledger
│   ├── Readiness
│   │   └── check detail
│   ├── Trust
│   │   ├── credentials
│   │   ├── Apps
│   │   ├── root & custody
│   │   ├── policy & risk
│   │   └── seats/grants (R1+)
│   └── Setup
│       ├── plan & dependency DAG
│       ├── reconcile
│       ├── handoff
│       └── canary/report
└── Utilities: Find, Alerts, Help, Preferences, Add repo
```

### 5.3 路由

| 路由 | 含义 |
|---|---|
| `#/w` | workspace portfolio |
| `#/r/<repoKey>` | repo home |
| `#/r/<repoKey>/admissions` | decision list |
| `#/r/<repoKey>/admissions/<decisionId>` | decision detail |
| `#/r/<repoKey>/readiness` | readiness |
| `#/r/<repoKey>/trust` | trust overview |
| `#/r/<repoKey>/trust/credentials` | credential inventory |
| `#/r/<repoKey>/setup` | setup plan |
| `#/o/<owner>` | governance |

`repoKey` 是稳定 registry ID，不是 slug。token 仍在 fragment，进入路由解析前
先剥离；不能把 token 和 tab 混在一个 hash 里。

### 5.4 默认落地

- 1 个 repo：该 repo Home。
- 2+ repo：Portfolio。
- 可在 Preferences 改为“总是 Portfolio / 上次 repo”。
- 首次使用无 repo：Add repo 空状态 + “先看 demo/observe”的入口。

### 5.5 当前 5 tab 的映射

| 当前 | 目标 | 处理 |
|---|---|---|
| Overview | Repo Home | checkout preview 必须标“本地 checkout”，不能当 repo 结论 |
| Readiness | Readiness | 保留表格；补 coverage/drift/remediation/last remote check |
| Risk | 删除一级 tab | Policy → Trust；decision risk → Admissions；local diff → Home/Admissions preview |
| Setup | Setup | 保留 plan；补 DAG/reconcile/handoff/canary；凭据移到 Trust |
| About | Help | 降为全局 utility |
| — | Admissions | 新增：决定、证据、permit、ledger、refusal、replay |
| — | Trust | 新增：凭据、App、root、policy、seats、freeze |
| — | Portfolio/Governance | 新增：多 repo/org |

## 6. 屏幕与任务

### 6.1 v0.1（只读 truth/routing/handoff）

| 屏幕 | 目的 | 主行动 | 关键信息 | 状态 |
|---|---|---|---|---|
| Portfolio | 我管哪些 repo，哪个需要我 | 打开 repo / Add repo | owner、tier、health、alert、last decision、freshness | empty/loading/partial/error |
| Repo switcher | 我在哪个 repo/checkout | 切换 | slug、checkout、branch、tier、health、alerts | 缺失 checkout |
| Add repo | 把本地 checkout 加进来 | 校验并添加 | 将读取/不会写、slug 推断、重复检测 | invalid/duplicate/missing |
| Repo Home | 这个 repo 现在什么状态 | 看 canonical next | repo identity、tier、readiness、trust coverage、recent decisions、checkout preview（明确标注） | no config/partial/enforce |
| Admissions | 这个 change 为什么被允许/拒绝 | 打开 decision | verdict、risk、reasons、evidence、permit、ledger、refusal | empty/unknown/redacted |
| Readiness | 现在能不能工作 | 看 check / copy fix | local/remote coverage、checks、drift、last verified | pass/warn/fail/skip/stale |
| Trust | 授权健康吗 | 看 credential/App/root | credential metadata、App/installation、root fingerprint/custody、policy | present/verified/stale/invalid |
| Setup | 怎么从当前到已验证 | copy next / open terminal | classification、DAG、plan diff、reconcile、handoff、canary | new/existing/partial/self-hosted |
| Help | 这是什么/怎么修 | 查术语/错误 | version/API、security model、docs、glossary、error catalog | static |

### 6.2 v0.2（安全本地动作）

- Add repo 的 installation discovery / org scan；
- Setup 的 reconcile、handoff polling、local scaffold apply（仅本地文件）；
- credential rotation tracking（动作仍在终端）；
- Alerts 的持久化/静音；
- signed freeze/unfreeze handoff；
- cross-repo search/portfolio 聚合。

### 6.3 关键流程

**Add / switch repo**

```mermaid
flowchart LR
  A["Add or switch repo"] --> B{"presence vector"}
  B -- "no config" --> C["New: discover -> plan -> handoff -> shadow"]
  B -- "config, missing parts" --> D["Existing: reconcile -> repair/reuse -> shadow"]
  B -- "enforce" --> E["Repo Home / Admissions"]
```

**新仓库到 shadow**

```text
Add repo -> Discover -> Profile review -> Scaffold plan -> (terminal apply)
        -> Shadow canary PR -> Repo Home shows real PR classification
```

**老仓库到 enforce**

```text
Add repo -> Reconcile (reuse/repair/manual/will-write/will-not-touch)
        -> Shadow -> optional enforce -> Apps/env/keys/root/rules
        -> positive/negative canary -> Trust verified -> Repo Home enforce
```

**凭据轮换 / 事件冻结**

```text
Trust -> credential row -> copy terminal command -> terminal verify/rotate
      -> UI polls metadata -> last_verified_at updates

Incident -> copy freeze/revoke command -> terminal signed action
        -> UI shows frozen/revoked; no browser action
```

### 6.4 交互原则

1. 一屏一个问题；高级 JSON/diff 放抽屉。
2. Setup 用四个 phase（Plan / Apply / Verify / Report），不要把 12 个 stage
   做成线性 stepper。
3. 破坏性动作：输入 repo 名确认、列出影响、列出“不会改什么”、执行仍在终端。
4. Command handoff 必须包含：repo scope、cwd、是否写、预期退出码、nonce/TTL、
   waiting/consumed/expired 状态；当前 UI 只打印裸命令，不够。
5. 状态词分层：生命周期（new/partial/enforce/disabled）、决定
   （allow/refuse/attention/unknown）、证据（pass/fail/skip/stale）、新鲜度
   （fresh/stale/unknown）。不要混用颜色。
6. 默认中文（按产品要求），Preferences 可切 English；API 返回 message key，
   前端翻译；技术原因保留英文原文并标注。
7. 可访问性：44px 目标、焦点管理、`aria-busy`、不要把时间戳放进
   `aria-live`；移动端用 bottom nav，不是换行 pills。

## 7. 接入流程：依赖图，不是线性向导

### 7.1 依赖图

```mermaid
flowchart TD
  D[discover] --> S[scaffold/profile]
  S --> SH[shadow]
  SH --> E[environment]
  E --> A[apps]
  A --> K[signing-keys]
  K --> R[root]
  E --> RU[rules]
  R --> RU
  RU --> C[canary]
  SH -. optional first .-> C
  C --> P[report/verified]
```

- `environment/apps/signing-keys/root/rules` 中有些可以并行；UI 显示
  “ready now / blocked by / can run in parallel”，而不是假装 12 步顺序。
- 只有一个 canonical next（由 planner 生成）；其他页面链接到它。
- 每个 stage 必须展示“观测到什么才算完成”（evidence），不能只显示 done。
- 新仓库默认 shadow；enforce 是 opt-in。
- 老仓库先 reconcile；不覆盖已有 App/secret/root/rules。
- Setup 只负责“从未验证到 verified”；verified 之后的持续状态归 Trust/
  Readiness。

### 7.2 新仓库首屏

```text
未发现 change-harness 配置。
建议：先 shadow（约 10 分钟，零 secret），再 enforce。
[生成 shadow 计划]  [查看 enforce 计划]  [只观察]
```

### 7.3 老仓库首屏

```text
检测到：
  change-harness.yaml (shadow)
  root/lightweight-policy.json (已签名, fingerprint …)
  adjudicator App id 12345 (已安装)
  admission environment (存在)
  required check change-harness/verdict (已存在)
可复用 4 项；需修复 2 项；需人工 1 项。
[查看 reconcile 计划]  [继续 shadow]  [查看冲突]
```

## 8. 凭据与信任

### 8.1 敏感级

| 级别 | 定义 | 浏览器 |
|---|---|---|
| P — Public | 版本、公开 schema、公钥、公开 repo 身份 | 可显示（仍需认证 API） |
| I — Internal | repo/org 运行数据、路径、风险、setup 进度、凭据元数据、audit 摘要 | 授权后脱敏显示 |
| S — Secret | token、App PEM、signing key/passphrase、env secret 值、handoff nonce、webhook URL | **永不** |
| R — Root | root 私钥/passphrase/recovery shares/epoch/revocation 控制 | **永不；离线 ceremony** |

私有 repo 的身份从 P 提升为 I；raw evidence 默认 S 直到扫描/脱敏。

### 8.2 凭据矩阵

| 凭据 | 谁输入 | 存哪 | UI 可见 | 轮换/恢复 |
|---|---|---|---|---|
| GitHub token | `gh auth login` / device flow | `gh`/OS keychain | 已认证/未认证 | `gh auth refresh` / 重新登录 |
| App 私钥（两个） | manifest flow 内存 | `admission` environment secret | App ID/installation/权限 | 重建 App/更新 secret |
| signing key + passphrase | `ch setup` 生成 | 私钥/密码进 environment；备份离线可选 | 公钥指纹/状态 | 新 key、更新 digest、root 重签、canary |
| root key + passphrase | 离线 ceremony | 离线加密私钥 + 分离 passphrase | fingerprint/custody/restore-check | 新 ceremony/epoch |
| environment secrets | 由上述流程上传 | GitHub encrypted secrets | 名称/存在/缺失 | 对应凭据轮换 |
| handoff nonce | UI/终端生成 | 哈希 + TTL | 命令/状态 | 单次消费、短 TTL |

### 8.3 六态验证

| 状态 | 含义 | UI |
|---|---|---|
| absent | 没有 | 灰，“未配置” |
| present | 名字/文件存在，未验证 | 琥珀，“存在但未验证” |
| verified | 在 `last_verified_at` 由 `verified_by` 验证 | 绿 + 时间/验证者 |
| stale | 过期/rename/App 重装/key 轮换 | 琥珀，“已过期” |
| invalid | 401/403/404、digest 不匹配、canary 失败 | 红，阻塞绿色状态 |
| revoked | 主动移除 | 灰，“已撤销” |

`present` 不等于 `valid`；没有 `last_verified_at` 不能显示绿色。

### 8.4 授权角色

| 能力 | Viewer | Operator | Auditor | Root | Org admin | Agent |
|---|---|---|---|---|---|---|
| 看 repo 状态/风险/证据元数据 | 是 | 是 | 是 | 是（离线） | 是（org） | 只读 API/PR |
| 看凭据元数据 | 默认否 | 是 | 是 | 是 | 是 | 否 |
| 生成 setup plan/handoff | 否 | 是 | 否 | 终端/离线 | 是（admin） | 否 |
| 建 App/传 secret/签 root | 否 | 终端 | 否 | 离线 | 同意 | 否 |
| Merge | 否 | 否 | 否 | 否 | 否 | 否 |

不变量：

1. GitHub org owner ≠ root；repo admin ≠ root。
2. hosted UI 永不持有 root/secret 值。
3. viewer token ≠ operator token；凭据元数据要单独短期授权。
4. 每个请求按一个 repo 授权；不信任客户端传的 repo ID。
5. 没有 UI 角色能 merge；merge 只属于 merger App。
6. 跨 repo 不共享 root/App key；org-wide App 要明确 blast radius。

## 9. 视觉与内容方向

### 9.1 “签章台 / The Signing Desk”

> 左/中/右的布局、列表-详情、检查器、项目切换的成熟参考与逐项借/不借，
> 见 [Design references](../research/design-references.md)。本节只给结论。

- 中性纸墨底色；emerald 只做“仪表灯”（≤5% 像素）；没有渐变、发光、卡片阴影。
- 先规则线，后容器；一个结论带（verdict band）比巨型状态字更专业。
- 三个参考原型：flight deck（一屏一结论）、signing desk（证据先于意见）、
  editorial field manual（陈述式标题、留白、无装饰）。
- 品牌 mark 从“圆圈斜线”（像禁止）改为 gate/seal（闸门/印章）。

### 9.2 Tokens（摘要）

| Token | Dark | Light |
|---|---|---|
| canvas / panel | `#0B0E0D` / `#111513` | `#FAFAF8` / `#FFFFFF` |
| text / secondary | `#E8ECE9` / `#A3ADA8` | `#171A17` / `#5A625C` |
| accent | `#3ECF8E` | `#0B7A52` |
| ok / warn / danger | `#57C79A` / `#D9A441` / `#EE7A6E` | `#1C6B4F` / `#8A5A00` / `#B3261E` |

- 字体：中文 14/23，英文 14/21，verdict 26/34；字重 400/500/600；
  PingFang/HarmonyOS/MiSans/YaHei + system sans；命令/路径/digest 用 mono。
- 间距 4px 基准；radius 3/6/8/12/999；阴影只用于 overlay；动效 90/140/200ms。
- 当前 light theme 对比度需修：accent 3.77:1、faint 3.54:1、control border
  1.56:1。

### 9.3 Shell

```text
rail 64/216 (仓库/账本/设置)
command bar 52 (workspace/repo switcher/find)
repo header 64 (owner/name · checkout · branch · tier · health · refresh)
verdict band 96-120 (已阻止 · C0 / 原因 / 更新时间 / 一个主行动)
tabs 40 (概览/裁决/就绪/接入/凭据)
content max 1080 (reading 720)
handoff sheet 400 (命令/影响/nonce/TTL/状态)
```

避免 card soup：一屏一个 accent fill；不嵌套卡片；表格先于 tiles；只给对象
加边框。

### 9.4 中文术语

| 英文/内部 | 中文 | 备注 |
|---|---|---|
| repo | 仓库 | 不用“项目” |
| checkout | 本地检出 | 与仓库区分 |
| admission | 准入/裁决 | 决定用“裁决” |
| verdict | 裁决 | |
| permit | 合并许可 | 不是“许可证” |
| ledger | 账本 | |
| receipt | 回执 | |
| credential | 凭据 | |
| root | Root（根密钥） | 首次出现括注 |
| shadow | 影子 | |
| enforce | 强制 | |
| SKIP | 未运行 | 不用“跳过” |
| PLAN_OK | 计划无阻塞 | |
| FAIL / BLOCKED / REFUSED | 失败 / 已阻止 / 已拒绝 | 三者不同 |

文案：动词开头、≤2 行、不用“强大/智能/无缝”、不道歉；错误 = 发生了什么 +
范围 + 下一步。Handoff 按钮写“复制命令”，绝不写“执行”；标注
`只读` / `将写入 N 个文件`；明确“Root 口令与 App 私钥不会在此页面输入”。

## 10. 数据与 API 契约

### 10.1 端点（建议，增量）

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/v1/workspace` | workspace、repo links、preferences；无 secret |
| GET | `/api/v1/repos` | 已注册 repo 摘要；支持 `?query=&owner=&tier=` |
| POST | `/api/v1/workspace/repos` | v0.2 本地添加 checkout；只写 registry |
| GET | `/api/v1/repos/{repoId}/status` | 当前 repo 聚合（替代单 context status） |
| GET | `/api/v1/repos/{repoId}/admissions` | decision list（ledger/artifacts） |
| GET | `/api/v1/repos/{repoId}/admissions/{id}` | decision detail + evidence/permit/ledger |
| GET | `/api/v1/repos/{repoId}/trust/credentials` | 元数据；无值 |
| GET | `/api/v1/repos/{repoId}/setup/plan` | classification/DAG/next |
| POST | `/api/v1/repos/{repoId}/setup/handoff` | v0.2 一次性 nonce；不接收 secret |
| GET | `/api/v1/workspace/alerts` | 本地派生告警 |

v0.1 写操作仍 405（除 workspace registry，如果决定允许本地 JSON 写）；
所有响应带 `schema`、`scope`、`source`、`observed_at`、`stale_after`、
`coverage`。没有 `repoId` 的全局 endpoint 不能返回跨 repo 的 secret/凭据。

### 10.2 缓存/新鲜度

- 列表用缓存摘要，detail 才 live `onboard`/`doctor`/`observe`。
- 缓存 key 含 tenant/repo/authorization；禁止跨 repo 复用。
- `SKIP/UNKNOWN/STALE` 与 `PASS` 分开；green aggregate 必须带 coverage。

## 11. 落地切片

### v0.1（只读）

1. Workspace registry + repo switcher + add repo（本地路径）。
2. Portfolio（1 个 repo 时直接 Home）。
3. Repo nav：Overview / Admissions / Readiness / Trust / Setup；About 移到 Help。
4. Admissions 只读（ledger/artifacts）；Trust 凭据元数据（本地可读部分）。
5. Setup 只读 plan + DAG + canonical next + handoff 命令；不写 repo。
6. 删除 Risk tab；local preview 明确标 checkout。
7. 六态/coverage/freshness；action safety classes。
8. 中文优先 + Preferences；URL 路由；Help/glossary/error catalog。
9. 保留现有 23 项安全测试，新增 multi-repo/IDOR/redaction 测试。

### v0.2（本地安全动作）

- Add repo 的 installation discovery/org scan；
- `ch setup` 终端向导 + handoff polling + local scaffold apply；
- reconcile UI（reuse/repair/manual/will-write/will-not-touch）；
- credential rotation tracking、alerts、freeze/unfreeze handoff；
- 多 repo 搜索/portfolio 聚合。

### v1（可选托管只读）

- OIDC/RBAC、webhook drift、org 持续 inventory、共享 view；
- 永不持有 root/App/signing key；永不 merge。

### 验收

- 新用户能在 30 秒内回答：我在哪个 repo？它受保护吗？下一步是什么？
- 任意 decision 能回答：允许/拒绝、为什么、证据、permit、ledger、是否可重放。
- Trust 能回答：App 是否安装、凭据是否 verified/stale、root 是否可恢复。
- 任何绿色 aggregate 都说明 coverage；`SKIP` 不会显示为 `PASS`。
- 浏览器响应/日志不含 Secret/Root；跨 repo 响应不串数据。
- 老仓库 reconcile 不覆盖已有配置；冲突 fail closed。

## 12. 开放问题

1. 默认落地页：Portfolio 还是上次 repo？建议 1 个 repo 直接 Home，2+ Portfolio。
2. Add repo 是否允许远程 clone？v0.1 只本地；远程需要网络/凭据。
3. Org 是否一等对象？建议先做 owner grouping/projection，不做 org authority。
4. 没有 GitHub token 时 Admissions 的数据源？ledger 分支/artifacts/operator
   snapshot；不要为了 UI 引入 token。
5. canonical planner 是 `ch status` 还是 `ch onboard`？建议一个 planner，其他
   命令消费它。
6. v0.1 是否允许任何 repo 写？建议否；workspace registry 是唯一本地写。
7. `SKIP/UNKNOWN/STALE/N/A` 的最终中文词？建议 未运行/未知/已过期/不适用。
8. 多 checkout 的 decision 归属？decision 属于 repo/PR，preview 属于 checkout。
9. 绿色 repo badge 的定义？所有 required section fresh+PASS 才绿；否则
   “本地无阻塞，远程未验证”。
10. Setup/Onboarding 的最终命名？未完成时“接入”，已强制后由 Trust/Readiness
    接管。

## 附录 A：54 项信息清单（摘要）

| ID | 信息 | Scope | 敏感 | 当前 |
|---|---|---|---|---|
| W1 | console 身份/版本/API | G | P | 完整 |
| W2 | 安全边界/coverage | G | P | 部分 |
| W3 | workspace repo 清单/最近 | G/O | I | 缺失 |
| W4 | repo switcher 身份 | G/R/C | I | 部分 |
| W5 | search/command palette | G/O/R/P | I | 缺失 |
| W6 | alerts | G/O/R | I | 缺失 |
| W7 | preferences | G | P | 部分 |
| W8 | 机器/auth/tool 就绪 | G | S | 缺失 |
| R1 | repo 分类/生命周期 | R | I | 部分 |
| R2 | 身份/所有权 | R/O | I | 部分 |
| R3 | declared config/validity | R | I | 部分 |
| R4 | effective posture | R | I | 部分 |
| R5 | policy/risk model | R | S | 部分 |
| R6 | forge merge settings | R/O | I | 缺失 |
| R7 | checkout state | C | S | 完整 |
| S1 | setup 分类/进度 | R | I | 部分 |
| S2 | canonical next | R | I | 部分 |
| S3 | plan diff | R | S | 部分 |
| S4 | reconcile | R | S | 缺失 |
| S5 | prerequisites/operator boundary | G/R | I | 部分 |
| S6 | handoff state | G/R | S | 缺失 |
| S7 | App setup | R/O | S | 缺失 |
| S8 | environment/secrets/keys | R | S | 缺失 |
| S9 | root setup | R/offline | S | 缺失 |
| S10 | ruleset diff | R/O | I | 缺失 |
| S11 | canary/report | R/P | I | 缺失 |
| S12 | lifecycle actions | R/O | S | 缺失 |
| H1 | overall readiness | R | I | 完整 |
| H2 | per-check detail | R | I | 完整 |
| H3 | remote coverage | R | I | 部分 |
| H4 | drift | R/O | I | 缺失 |
| H5 | runtime/tool prerequisites | R/CI | I | 部分 |
| H6 | ledger health | R | I | 缺失 |
| H7 | freshness/provenance | All | I | 部分 |
| A1 | decision list/queue | R/P | I | 缺失 |
| A2 | decision detail | P | I | 部分 |
| A3 | evidence bundle | P | S | 缺失 |
| A4 | permit | P | S | 缺失 |
| A5 | ledger/merge trail | P | I | 缺失 |
| A6 | refusals/negative | P | I | 部分 |
| A7 | local change preview | C | S | 完整 |
| A8 | replay/re-verify/why | P | S | 缺失 |
| T1 | trust policy/root authority | R | S | 部分 |
| T2 | credential inventory | R/O | S | 缺失 |
| T3 | App verification | R/O | S | 缺失 |
| T4 | root custody/recovery | R/offline | S | 缺失 |
| T5 | seats/grants/quorum | R/O | S | 缺失 |
| T6 | revocations/freeze | R/O | S | 缺失 |
| T7 | org policy/cross-repo posture | O/G | I | 缺失 |
| T8 | audit export/offboarding | O/R/P | S | 缺失 |
| X2 | security model/coverage | G | P | 部分 |
| X3 | docs/runbooks | G | P | 完整 |
| X4 | glossary/concepts | G | P | 缺失 |
| X5 | error catalog/support bundle | G/R | S | 部分 |

## 附录 B：与现有文档的关系

- [Local console](../adoption/local-ui.md)：v0 只读原型；其 5-tab 组织被本文取代，安全
  实现（loopback/token/CSP/read-only）保留。
- [Setup experience](setup-experience.md)：接入安全边界和凭据矩阵保留；其
  单仓库/线性向导/凭据页归属被本文修正。
- [Adoption experience](../adoption/adoption-experience.md)：Tier 0-3 与验收保留；本文
  补上控制台的信息架构。
- [Provisioning and onboarding](../adoption/provisioning-and-onboarding.md)：产品/信任
   rationale 保留；本文是界面/信息层。
- [Design references](../research/design-references.md)：Linear/Sentry/GitHub/Vercel/
  Backstage/Argo CD/Stripe/PagerDuty/VS Code 与三栏模式的逐项借鉴。
