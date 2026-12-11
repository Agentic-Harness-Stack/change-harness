# Change Harness UI 设计章程与信息架构

> 状态：design charter（2026-12-10）。本文定义 Local Console 与实验性 Remote UI 的
> UI 章程、原则、信息架构（IA）、跨页旅程和支持边界，不构成产品发布、生产支持或
> Remote UI 上线声明。实现以代码和测试为准；若本文与代码冲突，以
> `src/change_harness/local_ui/`、`services/control-plane/src/control_plane/remote_ui/`
> 和对应测试为准。
>
> 当前基线：[Local UI 实现基线](../adoption/local-ui.md)。
> Remote UI 部署边界：[Control-plane Remote UI](../../operations/control-plane-remote-ui.md)。
> 发布与声明边界：[Release channels](../../operations/release-channels.md)。
> 设计审计：[Design Audit 2026-12-10](../../reports/audits/2026-12-10-design-page-audit.md)。
> 页面细节：[页面清单](page-inventory.md)。
> 产品系统重设计：[UI v2 product system](product-system-v2/README.md)。

## 0. 文档地图

- [页面清单](page-inventory.md) — 页面 ID、路由、primary action、API。
- [本机控制台规格](local-console.md) — 六个 local surfaces 的布局/状态/文案。
- [本机文案矩阵](content-local.md) — local 状态、错误、handoff 文案。
- [Remote UI 规格](remote-ui.md) — 实验性 Remote UI 的页面/认证/错误规范。
- [Remote 文案矩阵](content-remote.md) — Remote 状态、错误、只读提示文案。
- [内容契约](content.md) — 两端共享的状态词表、语言与 handoff 规则。
- [设计系统](design-system.md) — token、组件、响应式、视觉语义。
- [无障碍](accessibility.md) — WCAG 2.2 AA 目标与当前差距。
- [测试计划](testing.md) — Playwright/axe/视觉回归/可用性测试。

## 1. 目的与范围

Change Harness UI 只回答两个问题：

1. **这个仓库现在是否受到保护？**
2. **如果还没有，当前唯一应该做的下一步是什么？**

Local Console（`ch ui`）是当前的本地只读控制台，面向仓库负责人和接入者，中文优先。
Remote UI 是 control-plane 的可选、实验性、只读页面层，面向已登录的单一 tenant
operator，用于查看 status、configuration、evidence 和 audit。

UI **不是**裁决引擎。裁决仍由 `policy`、`verify`、`permit`、ledger 和 GitHub
required check 产生。UI 不签名、不铸造 permit、不创建 App/secret/root、不执行合并。

本文覆盖：

- UI charter 与设计原则；
- Local Console 与 Remote UI 的页面清单和导航；
- 跨页面用户旅程；
- 支持边界、non-claims 和状态语义；
- 已知未验证区域与待回答问题。

本文不覆盖 implementation code、workflow、ADR/RFC、release 文件和 history 页面。

## 2. UI charter

### 2.1 产品定位

| 维度 | Local Console | Remote UI |
|---|---|---|
| 状态 | 当前 v1，单列产品界面，已实现 | 实验性，单 tenant/single node，可部署但非生产支持 |
| 用户 | 仓库负责人、接入者 | 已登录的 tenant operator |
| 模式 | `127.0.0.1` 本地、只读、单用户单 token | HTTPS、GitHub OAuth、只读 publisher/UX surface |
| 主要问题 | 这个 repo 是否受保护；下一步做什么 | 这个 tenant/repo 的 status、config、evidence、audit 是什么 |
| 语言 | 中文优先，技术标识符保留英文 | 英文页面；不得与 Local Console 的语义静默分叉 |
| 权威 | 不产生裁决；只读 protection snapshot | 不产生裁决；只读 store/view |

### 2.2 设计原则

1. **Evidence-first**：状态 → 原因 → 一个下一步 → 证据摘要 → 详情。先解释“为什么”，
   再给入口。
2. **一个主行动**：每个页面只有一个 primary action；secondary action 必须视觉更弱。
3. **Configured ≠ verified ≠ protected**：本地配置存在、App/root 已写入、快照出现，
   都不等于已验证，更不等于已受保护。
4. **没有新鲜证据，不显示绿色**：`已受保护` 必须来自新鲜 protection snapshot；
   snapshot 缺失、过期、失败或漂移时降级为 `待处理`。
5. **Handoff 优于 hidden execution**：App 创建、secret、root、ruleset、merge 等敏感
   动作交给 terminal/docs；UI 只提供复制命令、打开步骤和“我已执行，重新检查”。
6. **Local safe write 必须预览**：唯一仓库写入是本地 scaffold；必须“预览并写入”，
   明确显示将写/不会写。
7. **单列、克制、无 metrics wall**：默认单列，max 880px；不采用常驻三栏，不把
   metrics、完整表格或凭据放在首屏。
8. **Remote 与 Local 共享语义，不共享授权**：Remote 复用 status/evidence 语言，但
   不因为页面可见就获得本地写权限或裁决权限。
9. **Security by omission**：页面永不渲染 token、secret、私钥、passphrase、绝对路径；
   Remote UI 还必须隐藏 OAuth code/state、session token、store path。
10. **Accessible by default**：以 WCAG 2.2 AA 为目标：键盘顺序、可见 focus、skip link、
    live region、reduced motion、可读 contrast。

### 2.3 状态语言

Local Console 的显示状态：

| 显示状态 | 判定 | 主按钮 |
|---|---|---|
| 未接入 | 无 `change-harness.yaml` | 开始接入 |
| 接入中 | 有配置，但 protection snapshot 缺失/不完整 | 继续接入 |
| 待验证 | 本地配置/App/root 已存在，但没有有效 snapshot | 运行保护检查 |
| 已受保护 | snapshot 新鲜且 required checks 全部通过 | 查看保护详情 |
| 需处理 | snapshot 有失败项、过期或漂移 | 修复问题 |
| 部署实例 | 本仓库/self-hosted 树；只读，不提供消费者接入 | 无 |

Remote UI 的 status badge 来自 provider 的字符串（例如 `approved`、`granted`、
`verified`），只做 good/bad/neutral 归一化，**不是授权判断**。UI 不得把 badge
当作 root、permit 或 merge 的证据。

### 2.4 支持边界

| Surface | 当前可声明 | 不可声明 |
|---|---|---|
| Local Console | 当前 v1 本地只读控制台；`127.0.0.1`；单用户单 token；唯一写入是预览后的本地 scaffold | hosted 产品、多用户/多租户、远程安装发现、生产支持 |
| Remote UI | 实验性、单 tenant/single node、GitHub OAuth 的只读页面层；可本地部署验证 | 生产 Remote UI 流量、托管多租户、HA/共享 session store、GitLab/Gerrit UI 登录 |
| 裁决与合并 | 由 policy/verify/permit/ledger/GitHub required check 产生 | UI 生成裁决、签名、permit、merge |
| Release | `v0.1.0.dev0` 是 experimental preview；当前处于 release freeze | 新 tag、新 Release、PyPI 发布或任何 production claim |

补充边界：

- 当前 live ruleset 尚未强制 `change-harness/verdict`。因此 Local Console 不得把
  “required check 存在”当成“保护已生效”的证据；详情见
  [local-ui.md](../adoption/local-ui.md) 与
  [control-plane service §9](../control-plane/final-control-plane-service.md)。
- Remote UI 的 `Dashboard/Configuration/Evidence/Publication/Audit` 全部只读；`POST /ui/logout`
  只清除 session，不改变 control-plane 状态。
- UI 页面中的 `target`、`experimental`、`not live` 必须按原词保留，不得翻译成
  “已上线”或“已支持”。

## 3. 信息架构（IA）

### 3.1 Local Console

Hash 路由，服务端只提供静态 shell 与 `/api/v1/*`。token 只从 URL fragment 进入
`sessionStorage`。

| 页面 | Route | 进入方式 | 说明 |
|---|---|---|---|
| 概览 Overview | `#/r/<repo_id>` | 默认落地、repo switcher、页面内链接 | 状态、解释、唯一主行动、接下来三条、保护依据 |
| 接入 Setup | `#/r/<repo_id>/setup` | 概览主按钮、区域导航 | 四阶段清单；敏感动作 handoff |
| 证据 Evidence | `#/r/<repo_id>/evidence` | 概览“查看证据”、区域导航 | 裁决/就绪/信任三条摘要；详情进 drawer |
| 全部仓库 All repositories | `#/repos` | 顶栏“全部仓库”、无 repo 时 | 二级页；空态、添加、移除、清理失效检出 |
| 帮助 Help | `#/help` | 顶栏“帮助” | 版本、API、安全边界、术语、docs |
| 添加仓库 Add repository | dialog overlay | 顶栏“添加仓库”、全部仓库 | 只写 workspace registry；不创建 App/key/root |
| 详情 Detail | drawer overlay | 保护依据“查看”、证据摘要“查看”、scaffold 预览 | 右侧抽屉；不常驻 |
| 致命态 Fatal | shell `#fatal` | 缺少 token、workspace/API 失败 | 固定错误；不泄露路径或 secret |

导航规则：

- 顶栏：brand、repo switcher、添加仓库、全部仓库、帮助、主题切换、刷新。
- 区域导航（概览/接入/证据）只在 repo 上下文显示；`#/repos` 与 `#/help` 隐藏。
- 所有详情使用 drawer；drawer 不改变 URL，不深链；hashchange 会关闭 drawer。
- 旧 hash（`home`、`status`、`admissions`、`readiness`、`trust`、`config`）在客户端
  映射到 overview 或 evidence，避免旧链接失效。
- 没有仓库时，默认进入 `#/repos` 空态，而不是伪造一个 repo 页面。

### 3.2 Remote UI

服务端路由，页面在 session/tenant/CSRF 校验后渲染。认证页与错误页使用极简 shell。

| 页面/动作 | Route | 进入方式 | 说明 |
|---|---|---|---|
| Login | `GET /ui/login` | 直接访问、session 失效 | 最小页面；“Continue with GitHub” |
| OAuth start | `GET /ui/login/start` | Login 按钮 | 生成 single-use state，302 到 GitHub |
| OAuth callback | `GET /ui/callback` | GitHub 回调 | 成功 302 到 `/ui/`；失败渲染固定 error page |
| Dashboard | `GET /ui/` | 登录成功、导航 | tenant/repo/operator、reviewer/grant/verification、evidence |
| Configuration | `GET /ui/config` | 导航 | 只读 config rows；secret key 不渲染 |
| Evidence | `GET /ui/evidence` | 导航 | verification badges + evidence links/empty + publication digest |
| Publication | `GET /ui/publication`、`GET /ui/api/publication` | 导航、Dashboard/Evidence | 只读 request/outcome/digest/recent decisions；JSON 固定 `authorizes_merge: false` |
| Audit | `GET /ui/audit` | 导航、“View audit log” | tenant-scoped audit events |
| Logout | `POST /ui/logout` | 导航中的 Sign out | 需要 CSRF；清除 session |
| Error / forbidden / expired | 同路径返回 400/401/403/500/502/503 | 认证或 store 失败 | 固定 message + reference code + 返回登录 |

导航规则：

- 认证页不显示 Dashboard/Config/Evidence/Publication 导航；错误页不显示主导航。
- 认证后的每个页面都显示 tenant、repository、operator，tenant context 始终可见。
- `Audit` 不在主 nav 中作为一级链接，但每个认证页有 “View audit log”；Audit 页
  自身也使用同一认证 nav。
- Remote UI 没有常驻三栏，没有 metrics wall；内容顺序固定为 context → status →
  evidence/config/audit。
- Remote UI 不使用本地 hash 路由；页面之间是普通 HTTP 导航。

### 3.3 页面地图

辅助页面地图（Eraser，非规范；链接失效时以本页与
[page-inventory.md](page-inventory.md) 为准）：
[Change Harness UI page map](https://app.eraser.io/workspace/FP3CokxkT4WezDqBB2iK?diagram=S9EZBDHW9lmVCTFEJFa1&layout=canvas)。

```mermaid
flowchart LR
  subgraph Local["Local Console (current v1, zh-CN)"]
    L0["#/repos 全部仓库 / 空态"]
    L1["#/r/:id 概览"]
    L2["#/r/:id/setup 接入"]
    L3["#/r/:id/evidence 证据"]
    LH["#/help 帮助"]
    LD["Add repository dialog"]
    DR["Detail drawer"]
    L0 --> L1
    LD --> L1
    L1 --> L2
    L1 --> L3
    L2 --> DR
    L3 --> DR
    L0 --> LH
  end
  subgraph Remote["Remote UI (experimental, read-only)"]
    R0["/ui/login"]
    R1["/ui/login/start"]
    R2["/ui/callback"]
    R3["/ui/ Dashboard"]
    R4["/ui/config"]
    R5["/ui/evidence"]
    RP["/ui/publication"]
    R6["/ui/audit"]
    RE["401/403/400/500/502/503 error"]
    R0 --> R1 --> R2 --> R3
    R3 --> R4
    R3 --> R5
    R3 --> RP
    R3 --> R6
    R0 --> RE
    R3 --> RE
  end
```

## 4. 跨页面用户旅程

页面编号见 [page-inventory.md](page-inventory.md)。

### J1 新仓库首次接入

1. 运行 `ch ui`，打开终端打印的 tokenized URL；若没有 repo，进入 `L4` 空态。
2. `L4` → 添加仓库 dialog `L6`，输入本地 checkout 绝对路径；成功后进入 `L1`。
3. `L1` 显示 `未接入` 和唯一主行动“开始接入”。
4. `L2` 阶段 1：预览并写入本地 scaffold；drawer `L7` 显示将写/不会写。
5. 阶段 2–4：App、environment、secret、root、required check、canary 通过 terminal/docs
   handoff 完成；每步点击“我已执行，重新检查”。
6. 在 terminal 运行 `ch protection refresh`，再回 `L1`/`L3`；只有 snapshot 新鲜且
   checks 全通过时才显示 `已受保护`。
7. 若仍缺项，`L1` 显示 `接入中/待验证/需处理`，主行动回到 `L2` 或证据 drawer。

### J2 老仓库复用与修复

1. `L6` 添加已有 checkout；`L2` 先显示“已有配置”的 `复用/需修复/需人工`。
2. 四阶段只展开当前阶段；不覆盖已有 App、secret、root 或 ruleset。
3. 配置存在但 snapshot 缺失时，`L1` 显示 `待验证`，主行动是“运行保护检查”，
   而不是重复安装。
4. 修复后 `L1` 重新派生状态；`L3` 用于确认裁决/就绪/信任是否同步。

### J3 处理保护异常

1. `L1` 显示 `需处理`，并给出失败原因摘要。
2. 点击“保护依据”中的“查看”，`L7` 打开对应 check 的 status/source/time/snapshot。
3. 需要更大上下文时进入 `L3`，再打开 readiness/trust/admissions drawer。
4. 复制 terminal 修复命令，执行后点“我已执行，重新检查”或顶栏“刷新”。
5. 未验证账本始终显示“未验证”警告，不因页面可见而升级为已确认。

### J4 本地证据审计

1. `L1` → “查看证据”进入 `L3`。
2. `L3` 先看三条摘要：裁决、就绪、信任。
3. 裁决 → admissions drawer → 事件详情 drawer（permit、result tree、merge commit、
   digest）；页面明确标注“未验证哈希链/签名”。
4. 就绪 → readiness drawer；信任 → 凭据 metadata drawer，不显示 secret 值。

### J5 多仓库切换

1. 顶栏 repo switcher 切换 active repo；同时写 workspace active id。
2. 路由进入 `#/r/<id>`，不改变授权；切换仓库不是登录/授权动作。
3. `L4` 查看全部仓库、告警数、最近检查；可移除 registry 条目（不删除文件）。

### J6 Remote Operator 只读巡检

1. 打开 HTTPS `/ui/login` `R1`；未登录时只有 GitHub 登录入口。
2. OAuth start/callback `R2/R3`；成功进入 Dashboard `R4`。
3. `R4` 查看 tenant/repo/operator、reviewer/grant/verification、evidence 摘要。
4. 进入 `R5` Configuration、`R6` Evidence 或 `R7` Publication；`R8` Audit 查看
   tenant-scoped audit chain。
5. Sign out `R10` 清除 session；刷新后应回到 `R1`。

### J7 Remote 认证/授权失败

1. 未登录访问 `R4/R5/R6/R7/R8` → 401 固定错误页；点击返回登录。
2. tenant/operator/repo 不匹配 → 403 `tenant_denied`；不显示目标 tenant 数据。
3. OAuth state 过期/重放/不匹配/callback 无效 → 400 固定错误页；重新登录。
4. code exchange/identity 失败 → 502；store 不可用 → 503；内部错误 → 500。
5. 错误页只给固定 message + reference code + 登录链接；不提供自动重试或诊断详情。

## 5. 布局与内容规则

### 5.1 Local Console

- 顶部栏 sticky；brand + repo switcher + global actions；区域导航独立一行。
- 主内容单列，max 880px；顶栏内层 max 1180px；drawer 按需右侧，不常驻。
- 首屏顺序：页面 kicker/title → repo head → 状态/解释 → 一个主按钮 → 接下来三条 →
  保护依据摘要。metrics、完整表格、账本、凭据明细不进首屏。
- 页面标题与状态文案使用中文；`root`、`App`、`ch`、路径、`R0/C0`、check 名称保留英文。
- 空态必须给出一个明确动作；错误态必须可恢复（重新运行 `ch ui`、刷新或回仓库列表）。

### 5.2 Remote UI

- 页面 shell：header `Change Harness Remote UI` + 认证 nav；main max 60rem。
- 认证页/错误页最小化，不显示 tenant 数据，不显示主导航。
- 认证后页面顺序：tenant/repo/operator facts → 页面内容（status/config/evidence/audit）。
- 只读提示使用固定文案；不提供 config 编辑、approval 按钮、merge 按钮。
- 不使用表格作为首屏；config/audit 表格只在对应页面出现。

### 5.3 响应式

| Breakpoint | Local Console | Remote UI |
|---|---|---|
| Desktop > 880px | 单列 max 880px；drawer 右侧 | main max 60rem；facts/badges 多列 auto-fit |
| Tablet 560–880px | 顶栏换行，repo switcher 独占一行；area nav 横向滚动；plan grid 单列 | header wrap；facts auto-fit 到较窄列 |
| Mobile ≤ 560px | brand 文字隐藏；drawer 全宽；摘要行两列；按钮换行 | CSS 无专门 mobile 规则；依赖 wrap/auto-fit；表格可能横向拥挤 |

已观察：Local Console 在 1440×900 与 390×844 下无横向 overflow，也无 console error；
Remote UI 未在真实实例上观察。

## 6. 可访问性与内容

目标：WCAG 2.2 AA。当前实现中可见的基础：

- Local：`lang="zh-CN"`、skip link、可见 focus、`prefers-reduced-motion`、
  `aria-modal` drawer/dialog、Escape 关闭、`role="alert"`/`role="status"`、主题切换
  按钮 label。
- Remote：语义化 header/nav/main、form logout、系统字体、`prefers-color-scheme`；
  但未声明 skip link、focus-visible 样式或 reduced-motion。

已知 content/a11y 风险（详见 §8）：

- Drawer/dialog 的 focus trap 与关闭后 focus 返回未在自动化中确认；代码中 Add
  repository 会返回 focus，detail drawer 未显式返回。
- Remote UI 没有 Local Console 的 skip link / focus-visible 规则；视觉 token 也未
  统一（local 绿色 accent，remote 蓝色 accent）。
- 未做 screen reader、200% zoom、keyboard-only 全流程或 axe 自动化审计。
- 中文硬编码在 `app.js`/`index.html`，英文硬编码在 Remote assets；没有 i18n 框架，
  “ready for i18n”只能视为结构意图，不是已验证能力。

## 7. 支持边界与 non-claims

- **Local Console**：current v1；不是 hosted 产品；不提供远程 repo 发现；不读
  GitHub token；不创建 App/secret/root；不执行 merge；不替代 CLI。
- **Remote UI**：experimental；single tenant/single node；GitHub OAuth only；无
  multi-tenant authorization、无 cross-tenant admin、无 GitLab/Gerrit UI login、无
  HA/共享 session store、无生产流量。
- **Release**：`v0.1.0.dev0` 是 experimental preview；release freeze 仍在；tag 不
  等于 production support。
- **Authority**：UI badge、snapshot、page 可见性都不是签名授权。真正保护来自
  GitHub required check、root 验证和 ledger；UI 只是观测与交接界面。
- **Eraser page map**：辅助沟通材料，不是规范、不是测试证据、不是支持声明。

## 8. 已知未验证区域

| 区域 | 当前证据 | 为什么未验证 | 解决所需的精确问题 |
|---|---|---|---|
| Remote UI 视觉与交互 | 只读源码与 tests，无真实实例截图 | 本次没有运行中的 Remote UI/OAuth 实例，且不得伪造 remote screenshot | 是否有一个已配置 GitHub OAuth、HTTPS 和 SQLite store 的真实单 tenant 实例可用于 Playwright 截图与键盘测试？ |
| Local Console 四状态 | 仅观察 `接入中` fixture；`未接入/待验证/已受保护/需处理/部署实例` 未逐一截图 | 本次 fixture 只有最小 config/profile，没有有效 protection snapshot 或 canary | 是否提供只读、脱敏的四状态 fixture 或允许在隔离环境生成 snapshot？ |
| Dark theme | 源码支持 theme toggle 与 `prefers-color-scheme`；本次截图是 light | headless 默认 light，未切换 dark | 是否需要在 dark token 下重跑对比度与截图基线？ |
| Tablet/zoom/screen reader | 仅 1440 与 390 宽；无 200% zoom、无 SR | 本次只做桌面/移动 Playwright smoke | 是否把 768、1024、200% zoom、键盘-only、NVDA/VoiceOver 纳入验收？ |
| Drawer/dialog focus | 源码显示 drawer 打开后 focus close，关闭未显式返回；Add repo 会返回 | 未做自动化 focus 断言 | 是否要求 drawer 关闭后回到触发按钮，并在 dialog/drawer 内 trap focus？ |
| Remote 与 Local 视觉一致性 | Remote CSS 独立 token（蓝 accent、system-ui、60rem）；Local 绿 accent、880px | 两端样式表未共享 token；未做 visual diff | 是否建立共享 token/组件层，还是明确接受两端视觉差异？ |
| Remote 错误恢复 | error page 只有固定 message + code + 登录链接 | 未观察 401/403/400/500/502/503 的真实浏览器行为 | store 503 是否应提供 operator 可执行的恢复提示，还是保持最小错误页？ |
| `已受保护` 的 live 依据 | 设计文档列出 snapshot/check 条件；audit 记录 live ruleset 未强制 `change-harness/verdict` | UI 不读 token，不能自行证明 GitHub 侧已强制 | 在 live ruleset 强制 verdict 之前，UI 是否应把 `已受保护` 降级为 `待验证` 或加更醒目的 caveat？ |
| i18n | 中文/英文均硬编码 | 无 i18n 资源层或 locale 切换 | 是否要求 v1 就抽出 message catalog，还是只保留结构预留？ |

## 9. 文档关系与维护

- 实现基线：[adoption/local-ui.md](../adoption/local-ui.md)。不要在新页面规格中重复
  它的 API 表；只链接并补充 UX 决策。
- Remote 运行边界：[operations/control-plane-remote-ui.md](../../operations/control-plane-remote-ui.md)。
- Service target：[control-plane/final-control-plane-service.md](../control-plane/final-control-plane-service.md)
  §9 是 implementation status，不是 UX spec。
- 发布声明：[operations/release-channels.md](../../operations/release-channels.md)。
- 审计状态：[audit-2026-12-10.md](../../reports/audits/2026-12-10-design-page-audit.md)。
- 页面清单：[page-inventory.md](page-inventory.md)。

维护规则：

1. 新增/删除页面时先更新 `page-inventory.md`，再更新本文 IA 和旅程。
2. 任何 `current`/`target`/`experimental` 状态变化必须同时引用代码、测试或 release
   文档；不得只改文案。
3. 不把未观察的视觉效果写成“已验证”；未验证项保留在 §8 或页面清单的 open
   questions 中。
4. 不新增 UI-only 状态或业务逻辑；状态必须来自现有 API/派生逻辑。
