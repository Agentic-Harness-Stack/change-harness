# Change Harness UI 页面清单

> 状态：page inventory（2026-12-10）。覆盖 Local Console（current v1）与 Remote UI
> （experimental）。本文是页面级 UX 清单，不是支持声明；代码和测试优先。
> 章程与信息架构见 [README.md](README.md)。
>
> 观察边界：Local Console 由已提交的 Playwright 套件
> `tests/ui/production/local-console.spec.ts` 与 `local-empty.spec.ts` 在
> Chromium 1440/1280 宽下覆盖主要路由（含 Trust/Operations）；原型 specs 在
> 1440 宽下运行。仓库内没有已提交的 390×844 运行，Remote UI 也未在真实实例上
> 截图。所有未观察项在每页 `Open questions` 与文末 §7 中保留。

## 1. 阅读方式

- 页面 ID：`L*` = Local Console；`R*` = Remote UI；`X*` = 跨端共享状态/交接。
- `Status` 只使用：`current`、`experimental`、`target`、`unverified`。
- `Primary action` 每页最多一个；`Secondary` 必须更弱。
- Data contract 只列 UI 消费字段，不复制完整 API schema；不列出 secret 值。
- “已观察”只指已提交的 Playwright 套件或本文明确注明的特定运行，不代表其他
  viewport/状态已验证。

## 2. Local Console 页面总览

| ID | 页面 | Route / Surface | Status | Primary action | 主要 API |
|---|---|---|---|---|---|
| L1 | 概览 Overview | `#/r/<repo_id>` | current | 继续接入 / 查看保护详情 / 修复问题 / 开始接入 | `GET /api/v1/repos/{id}/overview` |
| L2 | 接入 Setup | `#/r/<repo_id>/setup` | current | 当前阶段任务动作 | `GET /api/v1/repos/{id}/setup`、`/r3`、`/adoption` |
| L3 | 证据 Evidence | `#/r/<repo_id>/evidence` | current | 查看某一摘要 | `GET /api/v1/repos/{id}/evidence` |
| L4 | 全部仓库 All repositories | `#/repos` | current | 添加仓库 | `GET /api/v1/workspace` |
| L5 | 帮助 Help | `#/help` | current | 打开文档 | `GET /api/v1/meta` |
| L6 | 添加仓库 dialog | overlay | current | 添加 | `POST /api/v1/workspace/repos` |
| L7 | 详情 drawer | overlay | current | 无（只读详情） | 多来源：protection、readiness、trust、admissions、scaffold preview |
| L8 | Fatal / blocked shell | `#fatal` | current | 重新运行 `ch ui` / 刷新 | 无（客户端错误） |
| L9 | 空仓库态 | `#/repos` empty | current | 添加仓库 | `GET /api/v1/workspace` |
| L10 | 信任与权限 Trust & Permissions | `#/r/<repo_id>/trust` | current | 查看交接命令 | `GET /api/v1/repos/{id}/trust`、可选 `GET /api/v1/repos/{id}/setup` |
| L11 | 实例运维 Instance Operations | `#/r/<repo_id>/operations` | current | 无（只读） | `GET /api/v1/meta`、可选 `GET /api/v1/repos/{id}/r3` |
| L12 | 检测 Detection | `#/r/<repo_id>/detection` | current | 开始接入 | `GET /api/v1/repos/{id}/detection` |

Local Console 的 route 是 Hash route；直接打开 `#/r/<id>/...` 仍需要初始 URL 中的
`#token=...` 已写入 `sessionStorage`。`#/repos` 与 `#/help` 隐藏区域导航。

## 3. Local Console 页面规格

### L1 概览 Overview

**Purpose**：回答“这个 repo 现在是否受保护；如果不是，唯一下一步是什么”。

**Entry/exit**：默认落地 `#/r/<repo_id>`；repo switcher、L4 选择、L2/L3/L10/L11
区域导航可进入；主行动去 L2、L3 或 L5；保护依据“查看”打开 L7。

**Layout zones**：sticky top bar → area nav → 单列 main（max 880px）→ page head →
repo head → hero（状态/解释/主次按钮）→ “接下来”三条 → “保护依据”摘要。没有首屏
metrics、完整表、账本或凭据明细。

**Content priority（above the fold）**：

1. repo name + 本地 checkout；
2. 状态 label + 最近检查时间；
3. 一句状态解释；
4. 唯一主按钮（secondary “查看证据”）；
5. “接下来”三条。

**Primary action**：由 `primary_action.label/target` 决定，映射到 setup、evidence 或
help；不提供“创建 App/secret/root”按钮。

**States**：

- `未接入`：无 `change-harness.yaml`；CTA“开始接入”。
- `接入中`：配置存在但 snapshot 缺失/不完整；CTA“继续接入”。
- `待验证`：配置/App/root 存在但无有效 snapshot；CTA“运行保护检查”。
- `已受保护`：snapshot 新鲜且 required checks 通过；CTA“查看保护详情”。
- `需处理`：失败/过期/漂移；CTA“修复问题”。
- `部署实例`：self-hosted 树，只读；无消费者接入 CTA。
- API 失败：`#fatal` 固定错误，不显示 green。

**Copy matrix**：标题“仓库状态”；状态 label 使用 §2.3 表；解释来自 `state_line`；
CTA 使用 `primary_action.label`；三条 next steps 使用服务端 `steps`；错误恢复 =
刷新 / 重新运行 `ch ui` / 回 `#/repos`。

**Data contract**：`repo.repo_id/full_name/display_name`；`state`、
`display_state`、`state_line`、`last_checked`；`primary_action.label/target`；
`steps[].title/detail`；`basis[].id/label/detail/status`；`protection.checks`、
`protection.snapshot.checked_at/expires_at/digest`。

**Handoff**：概览不执行敏感动作；主行动只导航。`保护依据` drawer 只读。

**Responsive**：桌面单列 max 880px；≤880px 内容不变；≤560px hero 标题缩小，
摘要行改两列，按钮换行。

**Accessibility**：`h1/h2` 层级、badge 文本、drawer 打开后 focus 到 close；未验证
drawer 关闭后的 focus 返回。

**Acceptance**：`tests/integration/ui/test_ui_server.py` 覆盖四状态/overview；
`tests/unit/admission/test_protection.py` 覆盖状态派生；
`tests/ui/production/local-console.spec.ts` 覆盖真实 overview（`in_progress`）与 axe。

**Open questions**：`已受保护` 与 `需处理` 的真实 fixture 未观察；live ruleset 未
强制 verdict 时，概览是否应把 `已受保护` 降级或加 caveat？

### L2 接入 Setup

**Purpose**：按四阶段完成接入；Step 2 “身份与凭据”用 host-neutral 身份适配器按顺序创建
两个独立身份，再交接 admission 环境与 reviewer 公钥；其他阶段把敏感动作交给 terminal/docs，
UI 只做安全本地写入。

**Entry/exit**：`#/r/<id>/setup`（可选 `?step=identity` 用于回调返回）；
来自 L1 主行动或 area nav。阶段任务可打开 L7（scaffold / CI preview）；
终态回 L1，证据去 L3。

**Layout zones**：page head → repo head + state badge/classification → 安全边界 notice
→（可选）已有配置 reconcile → 准备阶段唯一“保护分支（base branch）”输入 →
只读“验证配置（自动）”、“CI 验证”与“CI 绑定与观测”卡片 → 四阶段 accordion → Step 2 单列身份向导
（最大 880px：两个身份卡片 → admission 环境卡片 → Reviewer 公钥与席位卡片〔每席 Provider/适配器与密钥归属选择 + 本机 runner “生成本机 reviewer 密钥” / 远端邀请加入 + 折叠高级元数据〕）→ 末尾
secondary“重新检查保护状态” → 其他阶段 task list → Reviewer 公钥与席位 card → R3 就绪 card
→ 采纳计划 card。已完成阶段折叠，当前阶段默认展开；验证卡片不在表单内，不新增
branch 输入或 profile/check 确认控件。

Step 2 身份向导不显示手填 App ID / Installation ID / 权限表 / 私钥字段；GitHub 初始只有
两个 `btn-primary`：“创建准入身份”（adjudicator）与“创建合并身份”（merger）。每个身份
卡片有且只有一个主行动；environment/reviewer 卡片属于交接，与身份创建分组并降级为
secondary。模板占位显示“模板占位，未安装/未验证”，不算已安装 App。

**Content priority**：

1. 当前阶段与状态；
2. 当前任务/身份主行动及 `why`；
3. 安全动作“预览并写入”、身份创建/安装回调或 terminal handoff；
4. 已有配置复用/修复；
5. admission 环境、Reviewer/R3/Adoption 只读状态。

**Primary action**：非身份阶段取当前 task 动作（`local/scaffold` → “预览并写入”；
`terminal` → 复制命令；`docs` → 打开文档；“done” → 已完成）。Step 2 GitHub 仅两个
主行动：`创建准入身份` / `创建合并身份`；`created` 后主行动改为 `打开 GitHub 完成安装`
（人类点击 Install）；`重新检查保护状态` 永远是末尾 secondary，不是安装动作。

**States**：

- 四阶段 `done/doing/todo/blocked/pending_verification`；
- task `done/doing/needs_operator/todo/blocked`；
- identity host：`github`（Manifest Flow）/ `gitlab`（adapter 指南，无伪造 App 按钮）/
  `gerrit`（unsupported 指南）/ `unknown`（配置 remote blocker）；
- identity app：`missing` / `template` / `registered` / `consent_pending` / `created` /
  `installed` / `verified` / `error`；占位不算已安装；无 inspector 时最多 `installed`
  （“已安装，未验证权限”），不显示“已验证”；`identity.protected` 恒为 false；
- identity 回调失败/state 无效/重放：安全 400 或 error blocker，不泄露 state/code/secret；
- CI 绑定卡片：候选检查与已观测检查分离；认证/传输状态与精确 repo/branch/head SHA；
  无 auth 显示等待 GitHub 认证且不声称已观测；不支持 host/无候选/错误显示中文具体阻塞；
  仅在支持绑定且存在候选时显示预览绑定，确认使用预览令牌，不新增 branch/token/secret 输入；
- admission 环境同步：本地可用/缺失/已同步 secret 名称、本机 GitHub CLI 认证（预览时检查/
  可用/不可用）、缺少必需 App 密钥时禁用确认；无 secret 值，不声称 protected/verified/R2；
- `pending_verification`：本地配置存在但身份未完成时提示先完成 Step 2，不把
  `ch protection refresh` 当作安装/登记；已完成身份元数据后提示完成 environment/reviewer
  交接再重查；
- scaffold preview：drawer 显示将写/不会写；preview token 过期后拒绝写入；
- R3/adoption API 失败：对应 card 显示固定错误，不影响主阶段；
- 老仓库 reconcile：`reuse/repair/manual` 三类列表。

**Copy matrix**：标题“接入这个仓库”；安全边界“App 安装、密钥、root 和 canary 需要
操作员在终端或浏览器完成；浏览器不接收密钥”；身份步骤“本页不接收私钥、令牌或密码，
也不会声称保护已生效”；身份主行动“创建准入身份 / 创建合并身份”；GitHub 状态
“模板占位，未安装/未验证 / 已创建，等待安装点击 / 已安装，未验证权限”；安装
“打开 GitHub 完成安装”；environment 只读 checklist（main / no admin bypass / 10 secrets）；
Reviewer “默认 triple（3 个独立评审席）；可选择 dual（2 个自动评审席，R2 最低 2 席 / 2-of-2）；C0 在 dual 模式下受阻” / “生成本机 reviewer 密钥” / “公钥已生成（私钥由本机 SecretStore 保管，不显示）” / “确认替换/轮换该席位已有公钥与本机密钥（replace）”；scaffold 确认
“不会创建 App、不会上传密钥、不会生成 root 密钥、不会修改 GitHub 设置”；错误恢复 =
重新预览 / 复制命令 / 刷新。

**Data contract**：`phases[].id/title/status/tasks[]`；`current_phase`；
`classification`；`reconcile.reuse/repair/manual`；`reviewers`；`identity`
（`setup-identity/v0.1`：host、capabilities、apps[]、apps_status、environment、reviewers、
order、refresh_command、protected:false）；`identity.apps[]` 含 status/local_status/
provisioner_status/permissions/host_permissions/next_action/blockers/guidance/secret_refs/
secret_handoff（只有引用）；`identity.environment` 含 admission checklist、secret names 与只读不透明 `sync`
状态（`change-harness/environment-sync-status/v0.1`，无 secret 值，不声称受保护/已验证）；
本地 UI 的 admission 环境卡片嵌入同步面板，显示 10 个 secret 名称的可用/缺失/已同步状态、
本机 GitHub CLI 认证状态与阻塞项，先预览再确认调用 `POST .../identity/environment/sync`
（`preview_token` 绑定，幂等重跑，无 secret 值）；`GET .../identity/environment` 只读状态；
`identity.reviewers` 含 required_seats（triple 3 / dual 2）、dual_supported=true、limitation、seats[] 公钥状态
与反馈；`POST .../actions/reviewer-keygen` body 仅 `{seat, replace?}`，响应仅
`public_key/key_id/status`（私钥只进本机 SecretStore，不写仓库/浏览器/日志；已有公钥/本机密钥需
显式 replace；重复密钥材料、无效/缺少 OpenSSL 失败关闭中文错误）；`r3.ready/blockers`；`adoption.coverage...`；准备阶段额外只读复用 detection 的
`verification.*` 与可选 `runner.*`。不接收 secret 值。`POST .../identity/begin` 只接受
role（可选 owner_kind/owner）并拒绝 secret 字段；`GET /identity/callback` 为 loopback
一次性 state 回调；`POST .../actions/apps` 是兼容的非 secret 登记预览/写入动作（token
绑定预览字段，不覆盖其他字段，不接受私钥/token）。不接收 secret 值。

**Handoff**：阶段 1 是 local safe write；阶段 2 身份由 GitHub Manifest Flow + loopback
callback + 本地 SecretStore 引用完成，仍需人类点击 Install；GitLab/Gerrit 只展示真实
指南/合同；environment/reviewer 其余动作与 root 仍是 terminal/docs；Provider/适配器为可选列表
（本地/自托管 Agent 框架、供应商托管 Agent API、可选低保障 Raw-model API、自定义 + 可选模板）；
本地/自托管 runner 的 reviewer 密钥由每席按钮触发后端 OpenSSL 生成，私钥只进本机 SecretStore
（0600，仓库外），浏览器只拿公钥/key_id/status；远端 runner/供应商通过非 secret 邀请/加入流程
仅返回 `.pub` 公钥；已有公钥须显式替换/轮换；vendor/model_family/framework/context/signing 由
Provider 预设派生并默认折叠，不强制用户填写；root/App 及 reviewer 私钥/口令/secret 永远没有
浏览器输入框。回调成功后自动记录非 secret 元数据并回到 `setup?step=identity`；
`重新检查状态` 触发 workspace/route 刷新。

**Responsive**：身份向导单列 max-width 880px；≤880px reviewer/seat/命令块单列换行；
≤860px plan grid 单列，top bar 换行；≤560px 阶段 body 去缩进；drawer 全宽。

**Accessibility**：accordion 使用 button；identity 卡片是 `<ol>/<li>` + 编号 + `h3`；
状态徽章有文本；命令块有复制按钮；表单无凭据输入；scaffold drawer 使用 dialog 语义；
identity 使用 scoped axe（serious/critical）验证。

**Acceptance**：`test_ui_server.py` 覆盖 setup 四阶段/scaffold 预览/IDOR；
`test_ui_preview.py`、`test_ui_r3.py`；`tests/integration/ui/test_ui_identity_provisioning.py`
覆盖 identity 数据/占位/回调 state/CSRF/无 secret 泄露/两角色/GitLab/Gerrit/非 secret
apps 预览写入；`tests/ui/production/identity-wizard.spec.ts` 覆盖真实向导顺序、两个主行动、
无输入框、模板/缺失/已登记/已创建/已安装状态、回调后无泄露、GitLab/Gerrit 指南与无
protected claim；`local-console.spec.ts` 覆盖 setup stepper 与无凭据输入。

**Open questions**：真实 GitHub 在线 live verification/自动权限验证（需 signer inspector）
未实现；本地 SecretStore 未接 OS keychain/vault（文档已标注）；四阶段真实完成态、
reviewer ready、R3 ready 未观察；是否需要为长命令提供“复制并打开 terminal”而不只是复制？

### L3 证据 Evidence

**Purpose**：回答“能不能信”：先看裁决、就绪、信任三条摘要，再下钻。

**Entry/exit**：`#/r/<id>/evidence`；来自 L1“查看证据”、area nav。摘要“查看”打开
L7；drawer 内事件可继续打开详情 drawer。

**Layout zones**：page head → repo head + state badge → 三条 summary list。没有首屏
完整表或账本。

**Content priority**：

1. 裁决：最近事件、条数、是否已验证；
2. 就绪：本地/远程状态、最后验证；
3. 信任：凭据/App/root 的 verified/missing/expired；
4. 每条摘要的“查看”。

**Primary action**：选择一条摘要下钻；无全局 primary CTA。

**States**：

- summary `pass/attention/fail/skip`；
- admissions 空：“还没有账本事件”；
- readiness `PASS/WARN/FAIL/SKIP`；
- trust `present/verified/missing`；
- 账本固定“未验证”警告：UI 未验证 hash chain 或签名；
- API 失败：toast 或 fatal。

**Copy matrix**：标题“能不能信”；副标题“先看三条摘要，再决定查看哪一块”；账本
“账本事件来自本地工作树或 ledger 分支；控制台尚未验证哈希链或签名”。

**Data contract**：`summary[].label/detail/status/target`；`repo`、`protection`；
admissions `events[].seq/type/pr/at`；event detail `permit_id/result_tree_sha/
merge_commit_sha/report_digest/evidence_bundle_digest`；readiness
`local_status/remote_status/checks[]`；trust `items[].name/status/kind/source`。

**Handoff**：只读；不提供“验证账本”或“重放”按钮。需要终端验证时，命令由 L2/L1
提供。

**Responsive**：≤560px summary 行两列，按钮换到第二列；drawer 全宽。

**Accessibility**：summary 是 `ul/li`；drawer 内 table 有表头；未验证 notice 使用
`role="status"`。

**Acceptance**：`test_ui_server.py` 覆盖 evidence 三条摘要；
`tests/ui/production/local-console.spec.ts` 覆盖真实 evidence 列表与 drawer
打开/关闭及 axe。

**Open questions**：有真实 ledger event 的详情未观察；是否需要在 UI 内验证 hash
chain，还是永久保持“未验证 + terminal handoff”？

### L4 全部仓库 All repositories

**Purpose**：管理 workspace registry；查看多 repo 状态并切换。

**Entry/exit**：`#/repos`；顶栏“全部仓库”、无 repo 默认态、L6 成功后回 L1。
选择 repo → L1；添加 → L6；移除/清理留在本页。

**Layout zones**：page head → 操作行（清理失效检出 / 添加仓库）→ repo table 或
empty state。

**Content priority**：repo name、本地 checkout、状态、最近检查、告警数、操作。

**Primary action**：添加仓库。Secondary：清理失效检出、移除。

**States**：空列表、正常列表、单行 `error/warnings`、prune 成功/失败、forget 成功/
失败。移除只删 registry，不删文件；清理只移除路径不存在的条目。

**Copy matrix**：标题“全部仓库”；副标题“选择一个仓库；切换仓库不会改变授权”；
空态“还没有仓库”；确认文案说明不删除文件。

**Data contract**：`workspace.active_repo_id`；`repos[].repo.repo_id/full_name/
display_name`；`protection_display/state`；`last_checked`；`warnings`；`error`。

**Handoff**：无；prune/forget 是 workspace registry 写，不是 repo 写。

**Responsive**：表格在窄屏可能拥挤；未观察横向滚动/列折叠。

**Accessibility**：表格有 `th`；repo name 是 button；确认使用 `window.confirm`。

**Acceptance**：`test_ui_server.py` 覆盖 workspace/多 repo/IDOR；
`tests/ui/production/local-empty.spec.ts` 覆盖空仓库的 overview 与各区域 axe；
`#/repos` 空态仍通过代码路径确认。

**Open questions**：窄屏表格是否需要卡片化？prune/forget 是否应改成非原生 confirm
dialog？

### L5 帮助 Help

**Purpose**：给出 CLI 版本、API base、绑定、token、安全边界、术语和 docs 入口。

**Entry/exit**：`#/help`；顶栏“帮助”；文档链接外开。

**Layout zones**：page head → 安全/版本 facts → 术语 → docs chip row。

**Content priority**：版本、API base、绑定、token 行为、仓库写入、网络、保护快照
含义、docs。

**Primary action**：打开文档（多个 docs 平级，视觉为 chip/secondary）。

**States**：meta 成功；meta 失败显示“帮助不可用”notice。

**Copy matrix**：标题“帮助与术语”；token 文案“通过 URL 片段传入并保存在浏览器
sessionStorage”；快照文案“本地观测缓存，不是签名授权”。

**Data contract**：`tool.version`；`api.base`；`security.bind`；
`security.token_required`；`docs`。

**Handoff**：打开 README/install/consumer root/GitHub App 文档；不在 UI 内执行。

**Responsive**：chips wrap；未观察窄屏溢出。

**Accessibility**：`kv` 为定义列表；外链 `target="_blank" rel="noreferrer"`。

**Acceptance**：`test_ui_server.py` 覆盖概览主行动到 help；本文没有已提交的 help
浏览器验收。

**Open questions**：是否需要按接入阶段过滤 docs，避免一次给过多链接？

### L6 添加仓库 dialog

**Purpose**：把本地 checkout 注册到 workspace；不创建 App/key/root。

**Entry/exit**：顶栏“添加仓库”、L4；取消/关闭回原页；提交成功后关闭并进入 L1。

**Layout zones**：modal backdrop → dialog（title、说明、路径、可选 owner/name、
错误、取消/添加）。

**Content priority**：本地路径（必填）→ owner/name（可选）→ 边界说明。

**Primary action**：添加。Secondary：取消。

**States**：空路径错误、提交中 disabled、API 错误 inline、成功 toast + navigate。

**Copy matrix**：标题“添加仓库”；说明“只写本地工作区注册表，不创建 App、密钥或
root”；v1 说明“需要本地检出；远程安装发现尚未实现”。

**Data contract**：`path`（必填）、`full_name`（可选）；返回 `repo.repo_id`。

**Handoff**：无；不联网。

**Responsive**：dialog max 560px；≤560px 近似全宽；窄屏未单独测量。

**Accessibility**：`aria-modal`、labelledby/describedby；打开 focus 到 path；关闭
返回触发按钮；未验证 focus trap。

**Acceptance**：`test_ui_server.py` 覆盖 add repo/IDOR/path 规则；
`tests/ui/production/local-console.spec.ts` 覆盖真实 dialog 打开、Escape 关闭与
焦点返回。

**Open questions**：是否需要路径选择器或 repo 发现？v1 文档明确“远程安装发现尚未
实现”，不应在 UI 暗示已支持。

### L7 详情 drawer

**Purpose**：承载保护 check、readiness、trust、admissions、event detail、scaffold
preview，避免常驻三栏。

**Entry/exit**：L1 保护依据、L3 摘要、L2 scaffold；Escape/backdrop/close 关闭；
hashchange 关闭。

**Layout zones**：右侧 drawer（title + close + body sections）；≤560px 全宽。

**Content priority**：标题/状态 → 来源/时间 → 说明 → 快照/证据 → 动作（仅 scaffold）。

**Primary action**：scaffold preview 内“确认写入”；其他 drawer 无 primary action。

**States**：只读详情、空数据、API 失败 toast、preview token 过期、写入失败。

**Copy matrix**：check detail 显示结果/来源/时间/说明/快照；readiness 显示本地/远程/
检查项；trust 显示“只显示元数据，不显示密钥值”；admissions 显示“未验证”。

**Data contract**：protection check/snapshot；readiness checks；trust metadata；
admission event/digests；scaffold `would_write/written/preview_expires_at/
preview_token`（token 只在内存，不回显到文档）。

**Handoff**：scaffold 是唯一写动作，必须 preview → confirm；其他只读。

**Responsive**：桌面右侧 drawer；≤560px 全宽；未观察长内容滚动/嵌套 drawer。

**Accessibility**：`role="dialog" aria-modal`；focus 到 close；Escape 关闭；未验证
focus trap 与关闭后 focus 返回。

**Acceptance**：`test_ui_server.py` 覆盖 scaffold preview/confirm、路径脱敏；
production spec 覆盖 evidence drawer 的打开/Escape；其他 drawer 类型未全部由
浏览器套件打开。

**Open questions**：嵌套 drawer（admissions → event detail）是否应改为同一 drawer
内 push/pop，避免焦点栈混乱？

### L8 Fatal / blocked shell

**Purpose**：在缺 token、workspace/API 失败、repo 不存在时给出可恢复错误。

**Entry/exit**：`#fatal`；初始化或 route 失败；恢复后刷新/重新运行 `ch ui`。

**Layout zones**：main 顶部 alert；无页面内容。

**Primary action**：无按钮；恢复靠刷新/重新运行。

**States**：缺少 token、无法读取 repo、API 401/网络错误、repo id 不在 registry
（重定向到 `#/repos`）。

**Copy matrix**：标题“缺少会话令牌”/“无法读取仓库”；说明“请重新运行 ch ui，并打开
终端打印的 URL。令牌只在 URL 片段中”。

**Data contract**：错误 message 已经过服务端脱敏；不显示绝对路径/secret。

**Handoff**：terminal 重新运行 `ch ui`。

**Responsive**：普通单列。

**Accessibility**：`role="alert"`；无 focus 管理。

**Acceptance**：`test_ui_server.py` 覆盖无 token/401/路径脱敏；浏览器套件未故意
触发所有 fatal 分支。

**Open questions**：是否需要在 fatal 中提供“复制 ch ui 命令”按钮？

### L9 空仓库态

**Purpose**：没有 workspace repo 时给出唯一入口。

**Entry/exit**：`#/repos` 空列表；添加仓库 → L6 → L1。

**Layout zones**：page head → 空态卡片（标题、说明、CTA）。

**Primary action**：添加仓库。

**States**：workspace 读取成功但 `repos=[]`；workspace 读取失败走 L8。

**Copy matrix**：标题“还没有仓库”；说明“添加一个本地检出开始。只写本地工作区
注册表，不创建 App、密钥或 root”。

**Data contract**：`repos=[]`。

**Handoff**：无。

**Acceptance**：代码路径确认；production fixture 的 empty scenario 覆盖未配置
仓库，而不是 `#/repos` 空列表，后者仍待截图。

**Open questions**：空态是否应直接展示“v1 需要本地检出”以降低误解？

### L10 信任与权限 Trust & Permissions

**Purpose**：查看评审席位、Root 与信任锚、仓库级信任元数据和凭据边界；敏感变更通过终端或浏览器交接完成，不在页面内写入。

**Entry/exit**：`#/r/<id>/trust`；来自 area nav 或概览的 trust 主行动；通过“查看实例运维”进入 L11；各席位和根元数据的交接命令打开 L7 drawer。

**Layout zones**：page head → repo head + state badge → trust grid（评审席位、Root 与信任锚、实例级策略、凭据与轮换）→ context rail。

**Content priority**：席位就绪度 → Root/策略元数据与吊销状态 → 凭据存在状态 → 交接入口。

**Primary action**：查看交接命令（打开只读命令 drawer）。没有创建 App、secret、root key 或导入私钥的写动作。

**States**：席位 ready/不足；root 策略缺失或仍有 `REPLACE_WITH`；吊销状态读取失败；凭据 present/absent/placeholder；远程 App 与环境校验未启用。

**Copy matrix**：标题“信任与权限”；副标题“仓库信任配置”；面板标题“评审席位（Reviewer）”“Root 与信任锚”“实例级策略”“凭据与轮换”；边界说明“只展示公开元数据；签名验证与 root 变更通过终端交接完成。”与“只展示引用、存在状态与轮换时间，不显示 secret 或私钥。”

**Data contract**：`schema`、`repo`、`items[].name/kind/status/source/fingerprint`、`policy.name/root_fingerprint/epoch/valid_from/valid_until/evidence_digest/permit_digest/placeholders`、`revocations.epoch/revoked_count/source/error`、`coverage.remote_github/note`；评审席位来自 setup 的 `reviewers.seats[]/overall_state`。

**Handoff**：所有敏感动作都是 terminal/browser handoff；页面只读，不接收私钥、passphrase 或 secret 值。

**Responsive**：桌面两列 trust grid；≤1040px 单列。

**Accessibility**：面板使用 section + 标题层级；交接 drawer 使用 dialog 语义；production spec 运行 axe serious/critical 门禁。

**Acceptance**：`tests/ui/production/local-console.spec.ts` 覆盖真实 trust 面板、交接 drawer 和“无密码输入”；`tests/integration/ui/test_ui_server.py` 覆盖 trust 元数据且不泄露 secret。

**Open questions**：席位不足时的扩展流程是否需要在页面内提供更完整的只读清单？

### L11 实例运维 Instance Operations

**Purpose**：查看 Change Harness 实例自身的 R3 激活状态、canary、策略与配置、版本和安全边界；不描述用户应用的 CI/CD 或部署状态。

**Entry/exit**：`#/r/<id>/operations`；来自 area nav 或 L10“查看实例运维”；页面只读，诊断命令通过 `ch doctor` 在终端执行。

**Layout zones**：page head → 实例级信息 notice → ops grid（R3 激活状态、实例信息、Canary、策略与配置）→ context rail。

**Content priority**：R3 就绪与 live 声明 → 本地绑定/只读/网络边界 → canary → 策略与分发来源。

**Primary action**：无（只读）。

**States**：R3 ready/not ready/不可用；离线预检或 live 声明；检查项 pass/skip/fail；meta 读取失败；canary 或策略检查缺失。

**Copy matrix**：标题“实例运维”；副标题“Change Harness 实例”；notice“实例级信息”“本页仅适用于 Change Harness 实例本身；仓库级保护状态请查看概览与证据。”；边界“本页只读；控制台不读取 token，也不触发发布或回滚。”

**Data contract**：`meta.tool.version`、`meta.api.version/base/read_only/network`、`meta.security.bind/secrets_in_browser/writes_repository`、`meta.capabilities.actions`；`r3.ready/live/checks[].id/status/detail/fix`。

**Handoff**：只读；诊断和修复通过终端 `ch doctor`，不在 UI 内触发发布、回滚或修复。

**Responsive**：桌面两列 ops grid；≤1040px 单列。

**Accessibility**：页头与面板使用标题层级；production spec 运行 axe serious/critical 门禁并断言无横向溢出。

**Acceptance**：`tests/ui/production/local-console.spec.ts` 覆盖真实 `/api/v1/meta` 与 R3 只读状态；`tests/integration/ui/test_ui_r3.py` 覆盖 R3 响应，`tests/integration/ui/test_local_ui_error_paths.py` 覆盖 meta 错误路径。

**Open questions**：实例运维是否需要显示最近一次发布/回滚记录，还是继续保持只读就绪视图？

### L12 检测 Detection

**Purpose**：在接入前回答“这个仓库检出与验证要求是什么”；只读，不执行测试。

**Entry/exit**：`#/r/<id>/detection`；添加仓库后自动进入；区域导航“检测”可进入；
主行动“开始接入”去 L2。

**Layout zones**：page head → repo head + 来源徽章 → 仓库检测面板 → 只读
“验证配置（自动）”卡片（运行时/版本、依赖管理/锁文件、test/build/static、
CI 矩阵/检查、要求状态、执行环境）→ 默认折叠的高级详情（来源与 digest）→
只读“CI 验证”摘要（已有 CI 检查/待绑定/已有候选，或未发现 CI/外部 CI/Gerrit
不支持）→ 开始接入。

**Content priority**：仓库身份与来源；验证配置状态（自动检测/配置未完成/不兼容/
本地未托管）；“配置检查”具体阻塞项（占位命令、模板占位、未绑定 runner）；
执行环境“尚未绑定 runner”；开始接入。

**Primary action**：`开始接入`（去 L2）；卡片无输入、无执行、无第二 branch 控件。

**States**：缺 verification → `配置未完成` + “配置检查”列出未读取到验证要求；
占位命令/模板占位/未绑定 runner → `配置未完成` + 具体中文检查项；无 test →
“可先 R0/shadow，R2 不启用”；runner incompatible → `不兼容` + reason；
repo source local → 额外 `本地未托管`；检测接口失败 → 检测暂不可用 + 重试。

**Copy matrix**：标题“验证配置（自动）”；只读说明“只读取检测结果；本页不会在
本机运行测试或执行验证命令”；“配置检查”列出具体阻塞项并提供“使用检测到的 CI
命令”“应用检测到的 CI 命令 / 修复验证命令”“配置 CI 绑定”“重新检查”；修复流程
预览精确前/后命令与剩余人工阻塞项（如 root/apps 占位），确认使用预览令牌且只写
验证档案的 command 字段，无已验证建议时禁用并说明原因；模板 Root/App 行显示
“模板占位，未验证/未安装”；有占位时预览按钮标注“预览并生成接入配置（仍有占位）”；
不出现“需补充”、“保护已生效”或“测试已运行”。

**Data contract**：`verification.runtime{language,versions,source}`、
`dependency_manager`、`lockfiles[{path,digest}]`、`commands{test,build,static}`、
`matrix[{python}]`、`ci_checks[]`、`ready`、`reason`；新增
`missing[{code,field,message}]`、`suggestions{static,test,build,source}`；可选
`runner{status,selector,reason}` 与 `change_harness.template_issues[{field,message}]`。
字段缺失时不得推测 Python/pytest，占位值不得当作有效命令、root 或已安装 App。
**Content priority**：仓库身份与来源；验证配置状态（自动检测/需补充/不兼容/
本地未托管）；CI 验证状态（已有/未发现/不支持）；执行环境“尚未绑定 runner”；
开始接入。

**Primary action**：`开始接入`（去 L2）；卡片无输入、无执行、无第二 branch 控件。

**States**：缺 verification → `需补充` + “验证要求待补充”；无 test →
“可先 R0/shadow，R2 不启用”，且不提供会假装验证的工作流；runner incompatible
→ `不兼容` + reason；repo source local → 额外 `本地未托管`；CI guidance 缺失
（404/字段缺失）→ `CI 验证指引暂不可用`，不写文件；检测接口失败 → 检测暂不可用
+ 重试。

**Copy matrix**：标题“验证配置（自动）”；只读说明“只读取检测结果；本页不会在
本机运行测试或执行验证命令”；“CI 验证”摘要：已有 CI → 列出检测检查 +
“待绑定/已有候选”，未发现 CI → “未发现 CI”+“生成推荐验证工作流 / 使用外部
CI / 稍后配置”，unsupported（Gerrit）→ 外部 CI 指引且无生成按钮；候选预览抽屉
标题“预览推荐验证工作流”，展示路径、完整 YAML、前置条件、要求与“预览不会写入
任何文件”，仅在 `write_supported` 为 true 且后端提供写入动作时显示写入按钮；不
出现“保护已生效”“已通过”或“测试已运行”，不添加 root/reviewer/密钥/第二
branch 输入。

**Data contract**：`verification.runtime{language,versions,source}`、
`dependency_manager`、`lockfiles[{path,digest}]`、`commands{test,build,static}`、
`matrix[{python}]`、`ci_checks[]`、`ready`、`reason`；可选
`runner{status,selector,reason}`。字段缺失时不得推测 Python/pytest。 另只读请求 `GET /api/v1/repos/{id}/ci-guidance` →
`{schema,platform,status:existing|missing|unsupported,existing_checks[],candidate:null|{id,path,content,prerequisites[],requires[],write_supported},actions[{id,label,enabled}],reason}`；可选端点/字段缺失时安全降级，不生成或写入。

**Handoff**：无写操作；开始接入只导航。测试执行与 runner 绑定不在本页发生。

**Responsive / Accessibility**：单列；来源徽章与值可换行；`<details>` 原生折叠，
summary 可键盘操作；无横向溢出、无 serious/critical axe。

**Acceptance**：`test_local_ui_detection_card.py` 守卫只读契约；
`test_local_ui_ci_guidance.py` 与 `tests/ui/fixtures/ci-guidance.ts` 守卫 CI
指引文案、写入门控与 fixture；`local-detection.spec.ts` 覆盖 populated/missing/
ready:false/missing-test/unbound/incompatible/local-unhosted；
`local-ci-guidance.spec.ts` 覆盖 existing、missing+candidate、missing 无 tests、
GitLab prerequisites、Gerrit unsupported、preview-no-write、无保护声明与写入门控；
`local-console.spec.ts` 覆盖 Prepare 复用同一卡片且只有一个 branch 输入。

## 4. Remote UI 页面总览

| ID | 页面/动作 | Route | Status | Primary action | 数据来源 |
|---|---|---|---|---|---|
| R1 | Login | `GET /ui/login` | experimental | Continue with GitHub | 无（静态 shell） |
| R2 | OAuth start | `GET /ui/login/start` | experimental | 无（302） | OAuth state |
| R3 | OAuth callback | `GET /ui/callback` | experimental | 无（302 或 error page） | GitHub code/state、tenant binding |
| R4 | Dashboard | `GET /ui/` | experimental | 无（导航） | `StoreViewProvider`/provider snapshot |
| R5 | Configuration | `GET /ui/config` | experimental | 无（导航） | config rows |
| R6 | Evidence | `GET /ui/evidence` | experimental | 无（导航） | evidence items |
| R7 | Publication | `GET /ui/publication` / `GET /ui/api/publication` | experimental | View audit log | injected publication/provider data |
| R8 | Audit | `GET /ui/audit` | experimental | 无（导航） | tenant-scoped audit events |
| R9 | Error / forbidden / expired | 同路径 400/401/403/500/502/503 | experimental | Return to sign in | 固定 message/code |
| R10 | Logout | `POST /ui/logout` | experimental | Sign out | session/CSRF |

Remote UI 路由只在 `CHANGE_HARNESS_REMOTE_UI` 为 true 且配置完整时注册；否则 UI
路由不存在，服务端只保留其已启用的非 UI 端点（例如 `/healthz`、`/readyz`、
`/metrics` 与 webhook，按部署配置）。所有认证页面都需要有效 session；tenant
mismatch 为 403，session 缺失/过期/revoked 为 401。

## 5. Remote UI 页面规格

### R1 Login

**Purpose**：让单一 tenant 的 operator 通过 GitHub 登录。

**Entry/exit**：`GET /ui/login`；未登录访问认证页会回到这里。有效 session 会 302 到
`/ui/`；点击 “Continue with GitHub” → R2。

**Layout zones**：极简 shell（header 品牌，无 nav）→ main `h1 Sign in` + subtitle
“Single-tenant control plane” → panel 说明 + 登录按钮。

**Content priority**：登录说明 → GitHub 按钮。没有 tenant 数据、没有 config/evidence。

**Primary action**：Continue with GitHub。

**States**：未登录；有效 session（redirect）；session/Store 校验失败（继续显示登录）。

**Copy matrix**：标题“Sign in”；副标题“Single-tenant control plane”；说明“Sign in
with GitHub to view this deployment's control-plane status, configuration, and
evidence.”

**Data contract**：无业务数据；只读 session cookie 以决定 redirect。

**Handoff**：OAuth 由 GitHub 完成；UI 不接收密码。

**Responsive**：main max 60rem；panel 自动宽度；未做移动截图。

**Accessibility**：语义化 header/main、`a.button`；无 skip link/focus-visible 规则
（见 §7）。

**Acceptance**：`test_control_plane_web.py` 覆盖 login HTML/redirect；未做真实
OAuth 浏览器观察。

**Open questions**：Login 是否需要显示部署的 tenant/repo 名称，帮助 operator 确认
目标？当前只在登录后显示。

### R2 OAuth start

**Purpose**：生成 single-use state，跳转 GitHub authorize URL。

**Entry/exit**：Login 按钮 → `GET /ui/login/start`；成功 302 到 GitHub；origin
不允许 → R9 `origin_rejected`；异常 → R9 `login_unavailable`。

**Layout zones**：无页面（redirect）。

**Primary action**：无。

**States**：正常 redirect、origin rejected、state/authorize URL 失败。

**Data contract**：state cookie（`__Host-`、Secure、HttpOnly、SameSite=Lax、
Path=/）；authorize URL。

**Handoff**：浏览器跳转 GitHub；UI 不交换 code。

**Acceptance**：`test_control_plane_web.py` 覆盖 state cookie/redirect。

**Open questions**：多 forge 未实现；GitLab/Gerrit 不应出现登录入口。

### R3 OAuth callback

**Purpose**：验证 state/cookie、交换 GitHub identity、绑定 tenant、设置 session。

**Entry/exit**：GitHub 回调 → `/ui/callback`；成功 302 `/ui/`；失败 R9（400/403/
500/502）。

**Layout zones**：成功无页面；失败为极简 error page。

**Primary action**：无；失败可返回登录。

**States**：`oauth_denied`、`state_expired`、`state_replayed`、`state_mismatch`、
`callback_invalid`、`exchange_failed`、`identity_invalid`、`tenant_denied`、
`session_unavailable`、`audit_unavailable`、`internal_error`、`origin_rejected`。

**Copy matrix**：固定 message，例如“OAuth state expired. Start sign-in again.”；
reference code；登录链接。不显示 token/code/state/path。

**Data contract**：code、state、state cookie、previous session；exchange 结果 identity；
tenant binding；session token（只进 cookie，不渲染）。

**Handoff**：无。

**Responsive**：同 error page。

**Accessibility**：error page 语义化；无动态 live region；未观察。

**Acceptance**：`test_control_plane_web.py` 覆盖 state replay/expiry/mismatch、
exchange/identity/tenant 失败、session replacement。

**Open questions**：`tenant_denied` 是否应显示绑定的 repo/tenant 供 operator 确认，
同时不泄露其他 tenant？

### R4 Dashboard

**Purpose**：回答“这个 tenant/repo 的 reviewer/grant/verification/evidence 状态是什么”。

**Entry/exit**：登录成功 302；nav 从 R5/R6/R7/R8 回；发布链接到 R7；审计链接到 R8；退出登录 R10。

**Layout zones**：header 品牌 + nav（概览/配置/证据/审计/发布 + 退出登录）→
main `h1 仓库保护概览` → 租户/仓库/操作员 facts → 状态判定 → 发布摘要 →
证据摘要。

**Content priority**：

1. tenant/repo/operator；
2. reviewer/grant/verification badges；
3. evidence 列表或 empty state；
4. audit 入口。

**Primary action**：无写动作；导航是 secondary。

**States**：正常、evidence empty、store empty（仍渲染空态）、session 401、tenant
403、store 503、内部 500。

**Copy matrix**：标题“仓库保护概览”；facts “租户/仓库/操作员”；Status
“评审/授权/验证”；Evidence empty “暂无证据记录。”；只读说明“只读模式：远程控制台
只展示状态、配置与证据，不提供写入、审批或合并操作。”

**Data contract**：`snapshot.tenant_id/repo/reviewer_status/grant_status/
verification_status`；`session.operator_id`；`view.evidence[]`。

**Handoff**：只读；不提供 approve/merge/config 修改。

**Responsive**：facts/badges `repeat(auto-fit,minmax(12rem,1fr))`；header wrap；
未观察窄屏。

**Accessibility**：nav links、logout form、badge 文本；无 skip link/focus-visible。

**Acceptance**：`test_control_plane_web.py` 覆盖 dashboard/tenant binding/empty/
store error。

**Open questions**：Dashboard 是否应显示“read-only/experimental”横幅，避免被当成
生产控制台？

### R5 Configuration

**Purpose**：只读查看该 tenant/repo 的配置行。

**Entry/exit**：nav 从 R4/R6/R7/R8；发布链接 R7；审计链接 R8；退出登录 R10。

**Layout zones**：header/nav → 租户/仓库/操作员 facts → 审计链接 → 只读说明 →
`h2 仓库配置` / “配置值” panel → config table。

**Content priority**：context → read-only 说明 → config rows。

**Primary action**：无。

**States**：正常、空配置（“暂无配置值。”）、secret key
被过滤、401/403/503/500。

**Copy matrix**：只读说明“只读视图：本页面不会更改配置、审批或证据。”；空态
“暂无配置值。”

**Data contract**：`view.config` rows；`snapshot` context；不渲染 secret 值/路径。

**Handoff**：配置变更走 control-plane/CLI（不在 UI）。

**Responsive**：`table.config` 100% 宽、`overflow-wrap:anywhere`；窄屏未观察。

**Accessibility**：`th scope="row"`；无 skip link/focus-visible。

**Acceptance**：`test_control_plane_web.py` 覆盖 config 空态/secret 过滤/store error。

**Open questions**：是否需要按 config section 分组，而不是单表？

### R6 Evidence

**Purpose**：只读查看 verification badges 和 evidence 条目。

**Entry/exit**：nav；发布链接 R7；审计链接 R8；退出登录 R10。

**Layout zones**：context → 审计链接 → 三类 summary card（裁决/就绪/信任）→
“证据记录” panel → “发布与证据摘要” panel。

**Content priority**：context → 裁决/就绪/信任 → evidence title/status/digest/link。

**Primary action**：无。

**States**：正常、空 evidence、失效 link（只接受 http(s) 或 `/ui/`）、401/403/503/500。

**Copy matrix**：标题“证据与验证”；空态“暂无证据记录。”

**Data contract**：`view.evidence[].title/href/status/digest`；`snapshot` badges。

**Handoff**：evidence link 只跳转安全 URL；不在 UI 内验证 digest。

**Responsive**：`ul.evidence`；digest `overflow-wrap:anywhere`；未观察窄屏。

**Accessibility**：外链 `rel=noreferrer noopener`；无 skip link/focus-visible。

**Acceptance**：`test_control_plane_web.py` 覆盖 evidence 空/链接安全/租户隔离。

**Open questions**：是否需要显示“digest 已由 UI 验证/未验证”的明确状态？当前没有。

### R7 Publication

**Purpose**：回答“publication request 当前状态、publisher/check 结果、evidence/permit
digest 和最近 decision 是什么”。只读，不是发布/合并控制台。

**Entry/exit**：nav “发布”；Dashboard/Evidence 的“查看发布详情”；
正文“查看审计事件” → R8；退出登录 R10。

**Layout zones**：top bar + nav → context facts → 只读说明 → “发布请求” panel →
“发布方结果” panel → “证据与许可” table → “最近裁决” panel → 审计链接。单列
max 60rem，无写按钮。

**Content priority**：binding 上下文 → 最新 request state → publisher/check outcome →
evidence/permit digest → recent decisions。

**Primary action**：查看审计日志（R8）。没有 retry/cancel/publish/sign/merge 动作。

**States**：populated、empty、request-only、pending、published、failed/blocking、
invalid digest（省略）、secret/path（`[redacted]`）、provider mismatch（500
`internal_error`）、provider store failure（503 `store_unavailable`）、401/403、
UI disabled（404）。所有视觉状态 **unverified**。

**Copy matrix**：标题“发布与证据”；只读说明“只读发布与证据视图：状态来自控制面
注入的数据。本页面无法签名、签发许可、授权合并或更改主机状态。”；
requests/outcome/digests/decisions 空态见 [content-remote.md](content-remote.md) §4.7。

**Data contract**：`UIPublicationRequest`（delivery/state/change/SHA/digest）、
`UIPublisherOutcome`（published/status/check/reasons/digest）、`UIDecision`
（verdict/risk/check/target/reasons）；JSON 固定 `read_only: true`、
`authorizes_merge: false`、`merge: not_performed`。详见
[remote-ui.md](remote-ui.md) §9。

**Handoff**：publication 由 control-plane/publisher 执行；permit/merge 归 gate/merger；
UI 不写入、不重试、不签名。

**Responsive/accessibility**：长 digest 换行；badge 有文字 label；reasons 使用
`ul/li`；无键盘陷阱；视觉 **unverified**。

**Acceptance**：`PublicationViewTests`（page/API/empty/readers/failure/redaction/async）。

**Open questions**：真实 publisher 数据链路的 fixture 是否存在？是否需要 multiple
request 分页而不是最多 10 条？

### R8 Audit

**Purpose**：查看 tenant-scoped audit chain。

**Entry/exit**：nav 或“查看审计事件”；退出登录 R10。

**Layout zones**：context → `h2 审计事件` → 每个 event 一个 panel + config table
（序号/时间/操作员/操作/对象/结果/摘要）。

**Content priority**：context → event sequence/time/actor/action/result/digest。

**Primary action**：无。

**States**：正常、空（“暂无审计事件。”）、store error/401/403/503。

**Copy matrix**：标题“租户审计”；空态“暂无审计事件。”

**Data contract**：`events[].seq/timestamp/actor/action/target/result/digest`；
`tenant.tenant_id/target`。

**Handoff**：只读；不提供 export/verify 按钮。

**Responsive**：每 event 一个 panel；窄屏表格可能拥挤。

**Accessibility**：`table.config` 语义；无 skip link/focus-visible。

**Acceptance**：`test_control_plane_web.py` 覆盖 audit HTML/租户隔离/store error。

**Open questions**：audit chain 是否需要在 UI 内验证并标记 verified/unverified？

### R9 Error / forbidden / expired

**Purpose**：用固定、无 secret 的页面表达 400/401/403/500/502/503。

**Entry/exit**：任意认证页面或 callback/start；返回登录 R1；不显示主导航。

**Layout zones**：极简 shell → main `h1` + panel message + optional reference code +
“Return to sign in”。

**Primary action**：Return to sign in。

**States**：`unauthenticated`、`tenant_denied`、`oauth_denied`、`state_expired`、
`state_replayed`、`state_mismatch`、`callback_invalid`、`exchange_failed`、
`identity_invalid`、`session_unavailable`、`audit_unavailable`、`store_unavailable`、
`internal_error`、`origin_rejected`、`login_unavailable`。

**Copy matrix**：固定 message；reference code；不渲染 token/secret/path/exception。

**Data contract**：status code + fixed code；无业务数据。

**Handoff**：operator 需要查服务端日志/`/readyz`/`/metrics`；UI 不暴露诊断信息。

**Responsive**：同 login。

**Accessibility**：语义化；无 live region；未观察。

**Acceptance**：`test_control_plane_web.py` 覆盖 401/403/store 503/固定错误；
未做真实浏览器观察。

**Open questions**：是否应在 503 页面提示 operator 检查 store/readyz，而不是只给
登录链接？

### R10 Logout

**Purpose**：清除 session；`/ui/logout/all` 撤销 tenant/operator 全部 session。

**Entry/exit**：nav Sign out → POST `/ui/logout` → redirect `/ui/login`。

**Layout zones**：无页面（form POST）。

**Primary action**：Sign out。

**States**：成功、CSRF 缺失/错误、origin rejected、session 已失效。

**Data contract**：session cookie、CSRF token；不渲染 token。

**Handoff**：无。

**Acceptance**：`test_control_plane_web.py` 覆盖 CSRF/origin/session revocation。

**Open questions**：`logout/all` 是否需要独立入口？当前是 API 能力，页面只提供
单 session logout。

## 6. 跨端状态与交接矩阵

### 6.1 状态映射

| 语义 | Local Console | Remote UI | 说明 |
|---|---|---|---|
| 未接入 | `未接入` | 无 | Remote 不展示未登录 repo |
| 配置存在未验证 | `接入中` / `待验证` | `Configuration` rows | 配置可见 ≠ verified |
| 已验证 | `protections checks pass` | `Verification` badge | badge 是 provider 值，不是 UI 验证 |
| 已受保护 | `已受保护`（需新鲜 snapshot） | 无等价页 | Remote 不宣称 protected |
| 需处理 | `需处理` | `Reviewer/Grant/Verification` bad | Remote 只读展示 |
| 部署实例 | `部署实例` | tenant/repo context | self-hosted 只读 |
| 认证失败 | 无（本地 token） | 401/403/error | Remote 固定错误页 |
| store 不可用 | 无（本地文件） | 503 `store_unavailable` | Remote 不显示路径 |

### 6.2 动作交接

| 动作 | Local UI | Remote UI | 允许方式 |
|---|---|---|---|
| 添加本地 checkout | L6 | 不支持 | 只写 workspace registry |
| 写本地 scaffold | L2 preview → confirm | 不支持 | UI 安全写，必须 preview token |
| 创建 App / 安装 | 无按钮 | 无按钮 | terminal/docs handoff |
| 创建 environment/secret | 无按钮 | 无按钮 | terminal/docs handoff |
| root ceremony / key import | 无按钮 | 无按钮 | terminal/离线 handoff |
| 修改 ruleset / required check | 无按钮 | 无按钮 | terminal handoff |
| 运行 protection refresh | 无按钮 | 无按钮 | operator terminal |
| merge | 无按钮 | 无按钮 | merger/外部流程 |
| 查看 evidence | L3 + drawer | R6 | 只读 |
| 查看 audit | L3 admissions（未验证） | R8 | 只读 |

## 7. 未验证与验收证据

### 7.1 已提交的浏览器观察

- Local Console：`tests/ui/production/local-console.spec.ts` 与
  `local-empty.spec.ts` 启动真实 `ch ui`，在 Chromium 1440/1280 宽下覆盖
  overview、setup、evidence、trust、operations、空仓库、键盘路径、无横向溢出
  与 axe serious/critical；`local-console.spec.ts` 的 fixture 定义了
  console/pageerror 捕获。
- 原型：`tests/ui/specs/` 在 1440 宽下覆盖页面交互、console 健康与 axe；它是
  静态原型，不是真实 Local Console 的替代。
- 仓库内没有已提交的 390×844 Playwright 运行；Remote UI 仍只在 loopback
  fixture 上渲染，未在真实 HTTPS/OAuth 实例截图。
- 截图只保存在测试输出目录，未提交到仓库；本文不把截图当成产品资产。

### 7.2 测试证据

Local：

- `tests/ui/production/local-console.spec.ts`、`local-empty.spec.ts`：真实
  `ch ui` 的 overview/setup/evidence/trust/operations、空仓库、键盘、布局与 axe。
- `tests/ui/specs/`：原型页面、console 与 axe。
- `tests/integration/ui/test_ui_server.py`：HTML/JS、路由、四状态、setup、evidence、
  scaffold、多 repo/IDOR、无 secret/绝对路径。
- `tests/integration/ui/test_ui_preview.py`、`test_ui_r3.py`。
- `tests/unit/admission/test_protection.py`：状态派生、snapshot 读写、过期、无 secret。

Remote：

- `tests/ui/production/remote-console.spec.ts`：真实 Remote UI 渲染的
  dashboard/config/evidence/audit/publication、只读上下文、布局与 axe。
- `services/control-plane/tests/test_control_plane_web.py`：login/callback、session、
  tenant、CSRF、origin、dashboard/config/evidence/audit、store error。
- `services/control-plane/tests/test_control_plane_api_surface.py`：UI route surface。

### 7.3 未验证清单（精确问题）

| 页面/区域 | 未验证内容 | 精确问题 |
|---|---|---|
| L1/L2 | `已受保护`、`需处理`、`部署实例` 真实渲染 | 是否能提供脱敏的四状态 fixture，或在隔离环境生成 snapshot/canary？ |
| L2 | 四阶段全部完成、reviewer ready、R3 ready | 是否有真实 reviewer plan/root 产物的只读 fixture？ |
| L3 | 有 ledger event 的 admission detail | 是否能提供不含敏感数据的 ledger event fixture？ |
| L4 | 窄屏表格、空态截图 | 是否要求 table 在 ≤560px 卡片化？ |
| L6/L7 | focus trap、关闭后 focus 返回、嵌套 drawer | 是否把 keyboard focus 断言列为验收门？ |
| L5/L8 | fatal 分支、复制命令 CTA | 是否需要统一的 recovery 组件？ |
| R1–R10 | 真实 Remote UI 视觉、OAuth、错误页、移动端 | 是否有已配置 HTTPS/OAuth/SQLite 的单 tenant 实例可供 Playwright？ |
| R4–R8 | 真实 store 数据、长 evidence/audit 列表 | 是否需要分页/截断规则？当前为单页列表。 |
| R9 | 503 的 operator 恢复路径 | 是否应提示 `/readyz`/`/metrics`，还是保持最小错误页？ |
| 全局 | dark theme、200% zoom、screen reader、contrast | 是否纳入 WCAG 2.2 AA 验收？ |
| 全局 | Local/Remote 视觉一致性 | 是否建立共享 token/组件层，还是接受 Remote 独立样式？ |

## 8. 页面维护规则

1. 新页面先在本文加 ID、route、status、primary action、data contract，再更新
   [README.md](README.md) 的 IA 与旅程。
2. 删除页面前确认没有 route/link/test 引用；不要静默删除 ADR/RFC/history。
3. 页面状态只能是 `current` / `experimental` / `target` / `unverified`；不得用
   “已上线”“生产可用”描述 experimental target。
4. 所有 copy 必须保留技术标识符；不得把 `configured` 写成 `verified`，不得把
   `verified` 写成 `protected`。
5. 新增数据字段时，先确认服务端已脱敏；UI 文档不得记录 secret、token、绝对路径。
