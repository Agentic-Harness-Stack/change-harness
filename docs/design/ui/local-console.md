# 本机控制台（`ch ui`）UI 设计基线

> 状态：设计基线（spec），对应实现 `src/change_harness/local_ui/`，2026-12-10 核对。
> 适用面：单用户、单机、loopback-only 的 v1 本机控制台。**不是** production 支持声明，
> 也**不是**远程/托管控制台规范；hosted 形态必须重新设计 per-repo 授权。
> 配套：文案与术语见 [content-local.md](content-local.md)；产品结构见
> [本机控制台设计](../adoption/local-ui.md)；历史 IA 见
> [Console information architecture](../history/console-ia.md)。

## 0. 阅读方式与证据

本文覆盖六个表面：

1. Overview（概览）
2. Setup（接入）
3. Evidence（证据）
4. Protection（保护）
5. Workspace / repo switcher（工作区与仓库切换）
6. Empty / no-repo states（空态与无仓库）

Detection（检测）作为 Setup 前的只读入口，验证配置卡片与 Prepare 共用同一契约；
其页面级清单见 [page-inventory.md](page-inventory.md) L12。

每个表面都按同一骨架描述：目的、进入/离开、布局分区、首屏优先级、唯一主行动、
全部状态、文案矩阵、数据契约、handoff、responsive、accessibility、acceptance。

**视觉核对**：本地控制台可启动，已用 Playwright（Chromium headless）在
desktop 1440×900 与 mobile 390×844 两个宽度实拍 Overview / Setup / Evidence /
Workspace / Add-repo / Empty / No-token；控制台 console error 为 0。核对使用临时
fixture 仓库与临时 workspace registry，只用于观察布局与真实文案，不构成状态矩阵证明。
截图仅作核对材料，不进入仓库。

**核对中观察到的实现缺陷**（不改变本文设计意图；按任务边界不在本次修改）：

- Setup 的 Reviewer 卡片曾出现 `[object Object]` 文本（`app.js:674-678` 把
  `{text: ...}` 对象当作 child 追加）。
- Setup 安全边界 notice 下方出现孤立 `null` 文本（同区段的 child 渲染问题）。
- 以上属于实现缺陷，验收时应作为阻断项修复；本文只描述正确设计。

**非目标**：不设计 metrics 仪表盘、常驻三栏、远程 GitHub 状态、App/secret/root
的直接值输入或编辑，也不设计移动端专属导航。控制台只在后端执行只读保护观察
（`POST .../actions/protection/refresh`）并把结果写入本地快照；不向浏览器返回 token，
不执行 App 创建、规则集写入、合并等敏感动作。

---

## 1. 共同外壳（Shell）

所有表面共享同一外壳；页面规范只描述 `#view` 内的差异。

### 1.1 分区

| 分区 | DOM | 内容 | 备注 |
|---|---|---|---|
| Brand | `.brand` | 符号 + `Change Harness` | ≤560px 隐藏文字，仅留符号 |
| Repo switcher | `#repo-switcher` + `#add-repo` | 当前仓库选择器 + 添加仓库 | ≤860px 整行下移 |
| Top actions | `.top-actions` | 全部仓库、帮助、主题、刷新 | 保持一行 |
| Area nav | `#area-nav` | 概览 / 接入 / 证据 | 仅仓库上下文显示；≤860px 横向滚动 |
| Main | `#main` | `#fatal` + `#view` | 单列，`max-width: 880px` |
| Drawer | `#drawer` + backdrop | 详情、检查、账本、信任 | 按需出现，不常驻；≤560px 全宽 |
| Dialog | `#add-repo-dialog` | 添加仓库 | 模态，焦点陷阱，Esc 关闭 |
| Toast | `#toast` | 复制/写入/移除反馈 | `aria-live="polite"`，约 1.8s |

### 1.2 导航规则

- 打开 `ch ui` 默认进入 **active repo 的 Overview**；无 repo 时进入 Workspace 空态。
- `#/r/{repo_id}` = Overview；`/setup`、`/evidence` 为同级区域。
- Legacy hash（`home`、`status`、`admissions`、`readiness`、`trust`、`config`）重定向到
  Overview 或 Evidence，保证旧链接不白屏（`app.js:347-365`）。
- 未知 `repo_id` 不进入仓库页，回退 Workspace（`app.js:1396-1400`），服务端同时返回
  404 `ui.repo.not_found`。

### 1.3 全局状态语义

| 语义 | 取值 | 视觉 | 文案来源 |
|---|---|---|---|
| 保护状态 | `unconfigured` / `in_progress` / `protected` / `attention` / `pending_verification` / `self-hosted` | skip / warn / ok / fail / warn / info | `STATE_LABELS` |
| 检查结果 | `pass` / `fail` / `skip` | ok / fail / skip | `checkBadge` |
| 任务状态 | `done` / `doing` / `todo` / `needs_operator` / `blocked` / `pending_verification` | ok / warn / skip / warn / fail / warn | `taskBadge` |
| 阶段状态 | 由任务聚合：`done` / `doing` / `todo` / `blocked` / `pending_verification` | 同上 | `phaseBadge` |

**不变量**：徽章只是本地观测的表达；“已受保护”必须由新鲜 protection snapshot
支撑，不能从配置、App 存在或 UI 状态推断。快照是本地观测缓存，不是签名授权。

### 1.4 首屏与密度

- 首屏只回答一个问题：**这个仓库现在能不能信，下一步做什么**。
- 不在首屏放指标卡、完整检查表、账本明细、凭据清单。
- 正文宽度 880px；行长用 `max-width: 64ch` 控制；表格在窄屏横向滚动而非压缩。

### 1.5 交互与反馈基线

- 每个页面只有一个 `btn-primary`；其余为 `btn-ghost` / `link` / `btn-icon`。
- 复制命令使用 `commandBlock` + `复制`，成功后按钮短暂显示“已复制”并 toast。
- 所有写操作（scaffold、prune、forget、add repo）都必须有确认或预览；失败用内联
  `notice-danger` 或 toast，不用 alert 弹窗。
- Esc 关闭 dialog / drawer；关闭后焦点回到触发元素。

### 1.6 全局 responsive

| 断点 | 行为 |
|---|---|
| `max-width: 1180px` | topbar 内容最大宽度，两侧 `clamp(14px, 4vw, 28px)` |
| `max-width: 880px` | main 最大宽度；reviewer grid 单列 |
| `max-width: 860px` | topbar 换行；repo switcher 占满第二行；area nav 横向滚动；plan grid 单列 |
| `max-width: 560px` | 隐藏 brand 文字；hero 标题 26px；basis/evidence 摘要两列；drawer 100vw |

### 1.7 全局 accessibility

- 首个可聚焦元素是 skip link `跳到主要内容`，指向 `#main`（`tabindex="-1"`）。
- 页面有 `sr-only` 的 `<h1>`；`#view` 用 h2/h3 组织层级。
- `#fatal` 为 `role="alert"`；notice 默认 `role="status"`，`danger` 为 `role="alert"`。
- Drawer 为 `role="dialog" aria-modal="true"`；dialog 有 `aria-labelledby` /
  `aria-describedby`；图标按钮有 `aria-label`。
- 全站 `:focus-visible` 2px accent outline；`prefers-reduced-motion` 关闭动画。
- 颜色不能单独承载状态：徽章同时有文字标签。

### 1.8 全局 acceptance

- 所有 API 请求带 `Authorization: Bearer`；401 时清除 sessionStorage token 并显示
  重开 `ch ui` 的提示。
- 任何响应不得包含绝对路径、`PRIVATE KEY`、bearer token、App/secret/root 值。
- 无仓库、无 token、repo 404、API 失败、超时都必须有可见中文兜底，不白屏。
- desktop 1440×900 与 mobile 390×844 无横向溢出（表格容器除外）、无 console error。

---

## 2. Overview（概览）

### 2.1 目的

用一屏回答“这个仓库现在是哪种保护状态、为什么、下一步唯一要做什么”。Overview 是
状态与行动入口，不是明细页。

### 2.2 进入 / 离开

- **进入**：`#/r/{repo_id}`；默认落地；从 Workspace 选择仓库；从 repo switcher 切换。
- **离开**：主行动跳 Setup 或 Evidence；`查看证据` 跳 Evidence；`查看` 打开保护依据
  drawer；切换 repo 留在 Overview；`全部仓库` 回 Workspace。
- **刷新**：topbar `刷新` 重新拉取 workspace 与当前 hash。

### 2.3 布局分区（自上而下）

1. Page head：kicker `概览`、标题 `仓库状态`、副标题（最近检查时间或“尚未生成保护快照”）。
2. Repo head：`owner/name` + `本地检出：{display_name}`。
3. Hero：大号状态词 + 一句解释 + 状态相关主按钮 + ghost 次按钮。
4. `接下来`：三条有序步骤（编号 + 标题 + 一句说明）。
5. `保护依据`：三行摘要（最近 canary、required check、Root / 信任），每行含状态徽章
   与 `查看`。

### 2.4 首屏优先级（above the fold）

1. 仓库名。
2. 状态词（未接入 / 接入中 / 待验证 / 已受保护 / 需处理 / 部署实例）。
3. 一句状态解释。
4. 唯一主行动。
5. 最近检查时间。

“接下来”与“保护依据”可在首屏下半部；在 844px 高的 mobile 上，至少保证 1–4 完整可见。

### 2.5 唯一主行动

主行动由后端 `primary_action` 决定，前端只渲染一个 primary：

| display_state | label | target | 说明 |
|---|---|---|---|
| `unconfigured` | 开始接入 | setup | 进入影子模式不动合并 |
| `in_progress` | 继续接入 | setup | 回到当前阶段 |
| `pending_verification` | 运行保护检查 | setup | 实际命令在 Setup/终端交接 |
| `protected` | 查看保护详情 | evidence | 保护已成立，转向证据 |
| `attention` | 修复问题 | setup | 失败/过期/漂移 |
| `self-hosted` | 查看帮助 | help | 不提供接入 |

`查看证据` 永远是 `btn-ghost`，不得与主行动竞争。

### 2.6 全部状态

| 状态 | 触发 | Hero 文案要点 | 主行动 | 依据行表现 |
|---|---|---|---|---|
| loading | 首次读取/刷新 | 保持外壳，`#view` 未渲染或旧内容 | 无 | 无 |
| unconfigured | 无 `change-harness.yaml` | 还没接入；先影子模式 | 开始接入 | 全部 `skip`/未验证 |
| in_progress | 有配置，快照缺失/不完整 | 接入未完成，完成后才显示已受保护 | 继续接入 | `skip` 或 `fail` 视检查 |
| pending_verification | 本地 setup 已具备、快照缺失 | 配置和身份已存在；先跑保护检查 | 运行保护检查 | 未验证 |
| protected | 快照新鲜且 required checks 全 pass | 合并由 Change Harness 准入；快照仍有效 | 查看保护详情 | 三项 pass |
| attention | 快照过期/失败/漂移 | 当前保护未通过：{reason} | 修复问题 | 失败项 fail |
| self-hosted | 存在 `root/self-hosted.json` | 这是部署实例，不执行消费者接入 | 查看帮助 | 不强调检查 |
| partial error | 某 API 失败 | 保留可读部分；错误内联 | 依可用数据 | 缺失项显示未验证 |
| fatal | workspace/仓库读取失败 | `无法读取仓库` + 原因 | 重试（刷新） | 无 |

### 2.7 文案矩阵

| 位置 | 文案（zh + English terms） | 语气 |
|---|---|---|
| kicker | `概览` | 定位 |
| 标题 | `仓库状态` | 中性 |
| 副标题 | `最近检查：{time}` / `尚未生成保护快照` | 事实 |
| 未接入解释 | `这个仓库还没有接入 Change Harness。先进入影子模式，不会阻止合并。` | 降低风险 |
| 接入中解释 | `接入还没有完成；完成下面的步骤后才会显示“已受保护”。` | 事实 |
| 待验证解释 | `本地配置和身份已存在；运行保护检查后才会显示“已受保护”。` | 下一步 |
| 已受保护解释 | `合并由 Change Harness 准入；保护快照仍然有效。` | 克制，不夸大 |
| 需处理解释 | `当前保护未通过：{reason}。` | 指向修复 |
| 部署实例解释 | `这是 Change Harness 的部署实例，不执行消费者接入；请只读查看或使用维护者命令。` | 边界 |
| 接下来标题 | `接下来` / `只做当前这一步，其他步骤完成后会折叠。` | 聚焦 |
| 依据标题 | `保护依据` / `只有快照全部通过且未过期，才算已受保护。` | 约束 |
| 依据行 | `最近 canary` / `required check` / `Root / 信任`；`查看` | 术语保留英文 |

完整词表见 [content-local.md](content-local.md)。

### 2.8 数据契约

`GET /api/v1/repos/{repo_id}/overview` → `change-harness/overview/v0.1`：

| 字段 | 类型 | 用途/约束 |
|---|---|---|
| `repo` | object | `repo_id`、`full_name`、`display_name`；`path` 已脱敏为 basename |
| `state` | enum | `unconfigured/in_progress/protected/attention/self-hosted` |
| `display_state` | enum | 额外 `pending_verification`；驱动 UI |
| `state_line` | string | 唯一状态解释，服务端已本地化 |
| `primary_action` | `{label,target,kind}` | target ∈ `setup/evidence/help`；前端只渲染一个主按钮 |
| `steps` | array[3] | `{title,detail}` |
| `basis` | array[3] | 顺序固定 `canary`、`required_check`、`root`；`{id,label,status,detail,observed_at}` |
| `last_checked` | string\|null | ISO-8601 |
| `protection` | object | `protection/v0.1`，供 drawer 使用 |
| `status` | `{tier,mode,observe_status}` | 摘要 |
| `read_only` | bool | 固定 true |
| `generated_at` | string | ISO-8601 |

约束：所有路径字符串脱敏；不含 secret/token/密钥；`protected` 只能来自新鲜快照。

### 2.9 Handoff

- 主行动 → Setup：交接当前 phase/task；不自动执行敏感动作。
- 主行动 → Evidence：交接保护摘要；账本仍标注“未验证”。
- `查看` → Protection drawer：按 `basis.id` 展示对应 check、来源、时间、digest。
- 不在 Overview 内直接跑 `ch protection refresh`；只提示命令。

### 2.10 Responsive

- ≤860px：hero 与按钮换行；`接下来` 保持单列。
- ≤560px：状态标题 26px；`保护依据` 行改成两列（文本 + 徽章），按钮落到第二列，
  `查看` 不压缩文本；行与行之间 1px 分隔。
- 375–390px：`owner/name` 允许换行，`本地检出` 单独一行；不得横向滚动。

### 2.11 Accessibility

- Hero 状态用 h2；`接下来` 用 ol，`保护依据` 用 ul。
- 三个 `查看` 按钮必须有可区分名称（建议 `查看最近 canary`，而非通用“查看”）。
- 状态徽章文字必须可读，不能只靠颜色；`fail` 不用仅红色表达。
- 键盘顺序：skip link → switcher → 添加 → 全部仓库 → 帮助 → 主题 → 刷新 → 区域 nav
  → 主行动 → 次行动 → 三条依据。
- `aria-live` 只用于 toast；状态变化由刷新/导航触发，不自动播报。

### 2.12 Acceptance

- 六种 display_state 下，主按钮 label/target 与表 2.5 一致，且页面只有一个 primary。
- `basis` 顺序固定；任意状态下 `查看` 都能打开 drawer 并显示“尚未验证”兜底。
- 无快照时绝不出现“已受保护”；过期快照显示 `attention`。
- 页面标题为 `{owner/name} · Change Harness`。
- API 响应不含绝对路径、`PRIVATE KEY`、token。
- Playwright：1440×900 与 390×844 无横向溢出、无 console error；切换 repo 后内容更新。

---

## 3. Setup（接入）

### 3.1 目的

把“从零到受保护”拆成四个阶段，只暴露当前一步；安全地写本地脚手架，其余敏感动作
交给终端/文档，并明确“预览后再写入”。准备阶段同时显示只读的“验证配置（自动）”
与“CI 验证”卡片：验证要求来自检测结果，不要求用户重新确认 profile、命令或
checks；CI 验证只读取 `GET /api/v1/repos/{id}/ci-guidance`，不写仓库或修改保护。
“CI 绑定与观测”卡片只读 `GET /api/v1/repos/{id}/ci-binding`，绑定使用
`POST /api/v1/repos/{id}/actions/ci-binding` 的预览令牌流程；只写仓库外本地非 secret
绑定状态，不修改仓库、不启用保护或 required checks、不声称检查成功。

### 3.2 进入 / 离开

- **进入**：`#/r/{repo_id}/setup`；Overview 主行动；证据中的“修复”链接。
- **离开**：完成/折叠阶段后在页内推进；`重新检查状态`（secondary）刷新当前页；`打开文档`
  新标签页；主行动仍停留在 Setup 直到当前阶段完成。Step 2 回调成功后回到
  `#/r/{repo_id}/setup?step=identity`。
- Setup 使用四步 stepper 展示当前阶段；切换 repo 时重置选中步骤，并默认落到 `current_phase`。

### 3.3 布局分区

1. Page head：`接入` / `接入这个仓库` / `一次只展开当前阶段；敏感操作只在终端执行。`
2. Repo head + 状态徽章 + classification 徽章。
2b. `接入进度` 面板（`[data-testid="setup-progress"]`）：标题、`done / total` 进度条、
   分项计数（已完成 / 已配置，待保护检查 / 还需要你操作 / 受阻 / 待开始），以及
   唯一“下一步”摘要。面板由 `setup.progress` 驱动，必须放在 stepper 之前；
   `已配置，待确认` 不能被描述为已验证或已受保护。
3. 安全边界 notice（info）：明确 UI 可写/不可写。
4. `已有配置`（可选）：复用 / 需修复 / 需人工。
5. `保护分支`（准备阶段可写时）：唯一“保护分支（base branch）”输入；预填配置/检测/default；可选候选区只显示同一个值。
6. `验证配置（自动）`：只读自动摘要；显示运行时/版本、依赖管理与锁文件、test/build/static 命令、CI 矩阵/检查、要求状态与“执行环境：尚未绑定 runner”；行内标注已知来源（pyproject / CI / config / 默认），来源与 digest 收进默认折叠的“高级详情”。卡片内始终展示“配置检查”区：逐条列出 `verification.missing`、占位命令、`change_harness.template_issues` 与未绑定 runner，并提供“使用检测到的 CI 命令”（预览/复制建议并说明应用位置，不写仓库）、“应用检测到的 CI 命令 / 修复验证命令”（读取 `GET /api/v1/repos/{id}/repair-plan`，预览抽屉展示精确前/后命令与剩余人工阻塞项；确认只用预览令牌替换验证档案的精确 phase 命令字段，不修改 root/、App 或密钥，成功后刷新检测/接入，仍受剩余阻塞项与 CI 绑定门控；无已验证建议时禁用并说明原因）、“配置 CI 绑定”（聚焦到同页 CI 绑定卡片）、“重新检查”。
6. `验证配置（自动）`：只读自动摘要；显示运行时/版本、依赖管理与锁文件、test/build/static 命令、CI 矩阵/检查、要求状态与“执行环境：尚未绑定 runner”；行内标注已知来源（pyproject / CI / config / 默认），来源与 digest 收进默认折叠的“高级详情”。
6b. `CI 验证`：只读摘要；已有 CI 列出检查并标记“待绑定/已有候选”，未发现 CI 显示“未发现 CI”与“生成推荐验证工作流 / 使用外部 CI / 稍后配置”，unsupported（Gerrit）只引导外部 CI 且无生成按钮；候选预览抽屉展示路径、完整 YAML、前置条件、要求与“预览不会写入任何文件”；仅 `write_supported` true 且后端提供写入动作时显示写入按钮；不新增 root/reviewer/密钥或第二 branch 输入。
6c. `CI 绑定与观测`：检测与准备阶段复用卡片；显示精确 repo/保护分支/本地 HEAD/观测 head SHA、候选检查（本地检测，非观测证据）、绑定目标/期望检查名、已观测检查与缺失检查、认证/传输状态（未验证/等待/拒绝/已调用/错误）及平台支持；动作“检查状态”“预览绑定→确认绑定”“观测检查运行/重试观测”；无支持传输、无候选或状态无效时隐藏绑定并给出中文阻塞；Errors 中文，不显示原始 reason code；无 auth 时停留在等待 GitHub 认证，绝不声称已观测/通过/保护；观测成功也仅代表该 head SHA 的 check-run。
7. `四阶段`：四个可折叠 section；每个 phase 头部有编号、标题、状态；body 内是 task。
8. `Reviewer 公钥与席位` 卡片：assurance 选择（默认 triple 3 席；dual 2 个自动席位，Provider/适配器可选）、每席 Provider/适配器选择（本地/自托管 Agent 框架、供应商托管 Agent API、可选低保障 Raw-model API、自定义及可选模板如 OpenClaw/Hermes/Kilo CLI/Kilo Cloud/WorkBuddy Managed Agent）与密钥/runner 归属选择；本机 runner 有“生成本机 reviewer 密钥”（自动填入公钥并显示 `公钥已生成（私钥由本机 SecretStore 保管，不显示）`；已有公钥须显式替换/轮换），远端 runner/供应商显示非 secret 邀请/加入信息并仅接受远端返回的 `.pub` 公钥；vendor/model_family/framework/context/signing 由 Provider 预设派生并折叠在高级设置；预览/确认写入；dual 下 C0 明确受阻；不接收私钥/口令/CLI 指令。
9. `R3 就绪` 卡片：离线预检 blockers + fix。
10. `采纳计划` 卡片：required check 的 adopt/keep/advisory 冲突。

### 3.4 首屏优先级

1. 仓库名与当前状态。
2. “安全边界”一句话（能写什么、不能写什么）。
3. 当前阶段与当前任务。
4. 当前任务的唯一动作。
5. 其余阶段折叠。

### 3.5 唯一主行动

Setup 的非身份阶段主行动是**当前 phase 的当前 task 动作**，同一时刻只能有一个
`btn-primary`：

| 当前任务 | 动作 | 类型 |
|---|---|---|
| 写入本地脚手架 / 确认验证命令 | 预览并写入 | UI 写（scaffold） |
| 已配置、等待保护检查确认（apps / environment / root / snapshot） | 运行保护检查 | UI 观察（`POST .../actions/protection/refresh`） |
| reviewer 测试 | 复制 reviewer 验证命令 + “我已执行，重新检查” | handoff |
| rules / canary 等尚未一键化的步骤 | 打开文档 或 复制命令 | handoff |
| 已完成任务 | `已完成` 徽章（无按钮） | 只读 |

其余 task 动作降级为 `btn-ghost`；同一 phase 不得出现两个 primary。实现中若
`profile` 与 `scaffold` 同时可写，应先只亮 `scaffold`，`profile` 显示“已完成/待确认”。

保护分支不是第二个主行动：它是准备阶段的一个共享输入。脚手架预览和可选候选预览
都必须提交同一个值；页面不得出现两个 branch 输入。

### 3.5.1 Step 2 身份与凭据向导

Step 2 不再渲染扁平 task list，而是渲染 `identity` 数据驱动的顺序卡片。GitHub 初始
状态只有两个身份主行动：`创建准入身份`（adjudicator）与 `创建合并身份`（merger），
各一张 `btn-primary`；environment 与 reviewer 卡片动作降级为 secondary。

1. **Adjudicator App**：一句话说明“只写 `change-harness/verdict`，不能改内容或合并”；
   显示 `模板占位，未安装/未验证` / `未创建，未安装/未验证` / `已登记，未验证` /
   `等待 GitHub 授权` / `已创建，等待安装点击` / `已安装，未验证权限` / `已验证` /
   `身份创建失败`。主行动调用 host-neutral `begin`，跳转 GitHub Manifest create URL；
   不展示 App ID / Installation ID / 权限 / 私钥输入。
2. **Merger App**：独立身份，固定权限 `contents: write`、`pull_requests: write`、
   `checks: read`（无 `checks:write`），独立 secret 引用。
3. **admission 环境**：与身份创建分组；打开 GitHub environment settings/docs，只读
   checklist：Deployment branch 只允许 `main`、无 admin bypass、10 个
   `CHANGE_HARNESS_*` environment secrets；同步面板显示每个 secret 名称的可用/缺失/已同步、
   本机 GitHub CLI 认证（预览时检查/可用/不可用）与阻塞项；先“预览环境同步”再在抽屉
   “确认同步 admission 环境与密钥”，令牌只保存在本次交互中、不显示 secret 值、不新增
   branch 输入；确认后幂等重跑并显示 no-protection 提示；本地保护状态仍只按保护快照
   显示已验证/未验证/检查失败，不因同步成功改称已保护。
4. **Reviewer 公钥与席位**：提供 assurance/席位数选择（默认 triple 3 席；dual 2 个自动
   评审席，Provider/适配器可选；single 未支持，若未来支持也仅限 R1/pilot 不用于 R2）；
   每席提供 Provider/适配器选择（用户可选列表 + 可选预设/模板，不是固定供应商要求）：
   - **本地/自托管 Agent 框架**（OpenClaw/Hermes/Kilo CLI 等模板）：用户选择/检测 agent
     command；模型与 API key 在该 Agent 内配置，Change Harness 不询问模型端点或密钥；
   - **供应商托管 Agent API**（Kilo Cloud/WorkBuddy Managed Agent 等模板）：用户授权/选择
     provider，提供 agent/workspace/enterprise 标识与凭据（只经本机安全输入/keyring）；
     模型由供应商管理，不作为必填用户字段；
   - **可选 Raw-model API**：base URL + model + key；无状态模型评审、非 Agent 框架，
     明确标注低保障/可选且不作为默认；
   - 自定义适配器。
   每席同时选择密钥与 runner 归属：`local`（本机/自托管 runner）或 `remote`（远端 runner/
   供应商，邀请/加入）。每席显示公钥状态（`公钥已导入` / `公钥未导入` / `公钥已生成`）、
   状态、错误、缺失/测试反馈。`local` 席位提供按钮 `生成本机 reviewer 密钥`：点击调用
   `POST /api/v1/repos/{id}/actions/reviewer-keygen`，后端用内部 OpenSSL 助手生成 ECDSA P-256
   密钥对，私钥只存本机 SecretStore（0600，仓库外），响应只含 `public_key`/`key_id`/`status`；
   成功后自动填入该席公钥字段并显示 `公钥已生成（私钥由本机 SecretStore 保管，不显示）`，
   更新席状态，原有预览/确认写入流程保持不变。`remote` 席位隐藏本机 keygen，显示非 secret
   邀请/加入信息（`reviewer-join: ...`），由远端生成密钥并仅返回 `.pub` 公钥（粘贴/读取
   公钥 fallback）。已有公钥或本机密钥时按钮不静默复用/覆盖：必须先勾选
   `确认替换/轮换该席位已有公钥与本机密钥（replace）` 才会发送 `replace:true`；API 同时拒绝
   重复/未确认覆盖与非唯一密钥材料。缺少 OpenSSL 或生成失败时失败关闭并显示清晰中文错误，
   不写 secret/元数据/仓库。高级元数据（owner/agent/principal/vendor/model_family/framework/
   context/execution/signing）默认折叠；vendor/model_family/framework/context/signing 由
   Provider 预设自动派生，不强制用户填写（owner/agent/principal 仍必填）。公钥输入与文件
   fallback 只接受 `.pub`/公钥文本（不接收私钥、口令或 CLI 指令）。预览只读，确认后写入评审
   计划与 roster/公钥；dual 不自动创建 human/import 席位，且明确显示 C0 受阻（C0 仍需要
   3 席 + root）。数据契约见 `reviewers.assurance/reviewer_count/required_seats/
   dual_supported/single_supported/c0_blocked/limitation`。
   剩余设计假设：供应商 agent/workspace/enterprise 标识与 API 凭据的本机安全输入/keyring
   流程、raw-model base URL/model/key 字段尚未进入 reviewer plan schema；Provider/runner_location
   目前是 UI 预设元数据（重载时按 plan 元数据匹配推断，不写额外字段）；本切片提供 Provider
   选择与密钥归属边界，凭据不进入仓库/浏览器回显。

GitHub 路径限制与事实：

- 回调 `GET /identity/callback` 是无 bearer token 的 loopback 路由，但绑定一次性
  `state` + 本地 S256 verifier；缺失、重复、错误或已使用的 state 返回 400。
  在途 manifest/install 事务与 S256 verifier 持久化在本地状态目录的 `consents/`
  子目录（目录 `0700`、文件 `0600`、原子写入），控制台在 TTL 内重启后仍可完成
  回调；过期记录会清理，损坏记录按失败关闭处理并返回安全错误。
- Manifest conversion 失败/用户拒绝时只保存安全 error blocker；不写入租户仓库 secret。
- 私钥/client secret/webhook secret 只写入本地 `SecretStore`（`LocalSecretStore`，位于
  用户状态目录之外、文件 0600、按 hash 引用名保存）；页面、响应、`root/apps.yaml` 与
  状态文件只出现 `secret_refs` 引用。非 secret slug/App ID/Installation ID 在回调成功
  后自动原子写入 `root/apps.yaml`；创建完成但未安装时 `installation_id: 0` 仍是占位，
  不计入已登记/已安装。
- `created` 状态的主行动是 `打开 GitHub 完成安装`；GitHub 没有安装 API，必须由人类点击
  Install。没有注入 signer/installation-token inspector 时，安装回调停在 `installed`
  并显示“已安装，未验证权限”，不显示“已验证”。
- GitLab 卡片显示独立 bot/service account、access token、webhook、protected variable
  指南；Gerrit 显示 unsupported + service account/HTTP credentials/Verified vs Submit
  合同；未知 remote 显示配置 git remote 的 blocker。非 GitHub 平台不出现 GitHub App
  URL 或“创建/安装”按钮。
- 页面/向导文案明确“不接收私钥、令牌或密码，也不会声称保护已生效”；`identity.protected`
  固定为 false。模板占位 `REPLACE_WITH_*` 显示为“模板占位，未安装/未验证”，永远不
  算已安装 App 或已验证 root。
- 向导单列，最大宽度 880px。`重新检查保护状态` 位于所有卡片之后，按钮为
  `btn-ghost`，说明 `ch protection refresh` 只重新检查快照，不会安装 App 或登记身份；
  它永远不是安装主行动。

### 3.6 全部状态

| 维度 | 状态 | 表现 |
|---|---|---|
| classification | `new` / `partial` / `shadow` / `enforce` / `self-hosted` | repo head 徽章；self-hosted 不提供接入 |
| phase | `done` 折叠；`doing` 展开；`todo` 折叠；`blocked` 展开且标红；`pending_verification` 展开并转“验证”阶段 |
| task | `done` / `doing` / `todo` / `needs_operator` / `blocked` / `pending_verification` | 胶囊标签 + 动作 |
| 验证配置 | `自动检测` / `配置未完成` / `不兼容` / `本地未托管` | 自动检测为命令已识别；配置未完成表示“配置检查”存在具体阻塞项（占位命令、模板占位或未绑定 runner）；不兼容表示 runner 不匹配；本地未托管表示无 remote；均不声称保护 |
| 验证配置 | `自动检测` / `需补充` / `不兼容` / `本地未托管` | 自动检测为正常，需补充表示缺 test/build/runner 信息，不兼容表示 runner 不匹配，本地未托管表示无 remote；均不声称保护 |
| CI 验证 | `已有 CI`+`待绑定`/`已有候选` / `未发现 CI` / `不支持自动生成` / `暂不可用` | 只列检测结果，不声称通过或保护；无测试命令时提示“可先 R0/shadow，R2 不启用”且不提供验证工作流；Gerrit 无生成按钮；预览不写入，写入门控见候选 `write_supported` 与后端动作 |
| CI 绑定与观测 | `未绑定` / `已绑定，待观测` / `等待 GitHub 认证` / `已观测到检查成功` / `观测不匹配` / `观测失败` / `暂不可用` | 候选与观测分离；认证/传输与精确 head SHA；无支持 host/无候选隐藏绑定并显示中文阻塞；无 auth 不声称观测/通过；观测成功不代表保护或 R2 |
| admission 环境同步 | `本地可用，待同步` / `已同步` / `部分同步` / `缺少必需 App 密钥` / `同步受阻` / `不可同步` | 只显示 secret 名称与状态；本机 gh 认证预览时检查；缺失必需 App 密钥禁用确认；始终不声称 protected/verified/R2 |
| scaffold | 预览成功 / 预览失败 / 确认成功 / token 过期 / 无 token / 写失败 | 预览列表 + 二次确认；错误内联 |
| identity app | `missing` / `template` / `registered` / `consent_pending` / `created` / `installed` / `verified` / `error` | 带 host 来源的卡片；`template` 必须显示 `模板占位，未安装/未验证`；placeholder 不计入 registered；只有 `verified` 可标已验证 |
| identity host | `github` / `gitlab` / `gerrit` / `unknown` | GitHub 两主行动；GitLab 指南；Gerrit unsupported；unknown 只给 blocker |
| reviewer | `identity_pending` / `test_pending` / `test_failed` / `registry_pending` / `canary_pending` / `canary_failed` / `blocked` / `ready` | 2/3 席卡片 + 交接命令；支持 triple/dual、provider 选择与本地 keygen，不接收私钥 |
| R3 | ready / blocked / error | 阻塞列表；不声称上线 |
| adoption | plan ready / conflict / error | 只读计划，不应用 |
| 页面错误 | setup API 失败 | 保留外壳，`无法读取仓库` 或内联 notice |

### 3.7 文案矩阵

| 位置 | 文案 | 说明 |
|---|---|---|
| 标题 | `接入这个仓库` | kicker `接入` |
| 副标题 | `一次只展开当前阶段；敏感操作只在终端执行。` | 边界 |
| 安全边界 | `本页可以预览并写入本地脚手架；App 安装、密钥、root 和 canary 需要操作员在终端或浏览器完成；浏览器不接收密钥。`；身份步骤为 `本页不接收私钥、令牌或密码，也不会声称保护已生效。` | 必须常驻 |
| 待验证 notice | `本地配置已存在，但身份尚未完成` / `请先在步骤 2 用“创建准入身份 / 创建合并身份”完成两个独立身份…重新检查保护状态只重新读取快照，不会安装或登记身份。`；身份已登记后改为完成 environment/reviewer 交接提示。 | 防重复，且不把 refresh 当安装 |
| 已有配置 | `老仓库先复用能复用的，不覆盖已有 App、密钥、root 或规则。` | 复用 |
| 阶段标题 | `准备` / `身份与凭据` / `Root 与密钥` / `验证` | 四阶段 |
| 准备任务 | `检测仓库` / `确认验证命令` / `写入本地脚手架` | — |
| 保护分支 | `保护分支（base branch）` / `默认来自仓库检测或 change-harness.yaml；当前版本只保护一个分支。` | 唯一输入；候选区只读显示同值 |
| 保护分支错误 | `保护分支无效：只能包含字母、数字、点、下划线、连字符和斜杠；不能以 -、/、. 开头或以 /、. 结尾，不能包含空格、.. 或 //。` | 失败关闭，不预览/不写入 |
| 保护分支冲突 | `保护分支冲突：现有 change-harness.yaml 已声明 {declared}，与本次选择的 {selected} 不一致；预览不会静默改写保护分支。` | 失败关闭 |
| 验证配置标题 | `验证配置（自动）`；只读说明 `只读取检测结果；本页不会在本机运行测试或执行验证命令。` | 自动摘要，不是表单 |
| 验证配置状态 | `自动检测` / `配置未完成` / `不兼容` / `本地未托管` | 文本徽章；不再使用含糊的“需补充” |
| 验证配置行 | `运行时` / `依赖管理` / `锁文件` / `测试` / `构建` / `静态检查` / `CI 矩阵` / `CI 检查` / `要求状态` / `执行环境` | 已知来源徽章：`pyproject` / `CI` / `config` / `默认` |
| 执行环境 | `执行环境：尚未绑定 runner`；未来 `runner 兼容` / `runner 不兼容` + reason | 不暗示测试已在本机运行 |
| 配置检查 | `配置检查` / `需要处理 {n} 项` / `未发现阻塞项` | 逐条列出具体阻塞项；不用含糊徽章代替说明 |
| 配置检查项 | `测试命令仍为模板占位（REPLACE_WITH_...），未验证` / `静态检查命令仍为模板占位（...），未验证` / `root/apps.yaml 中的 App 条目仍是模板占位，未验证/未安装` / `执行环境尚未绑定 runner` | 中文；占位值不得作为有效命令展示 |
| 配置检查建议 | `检测到的建议命令` / 来源路径 / `使用检测到的 CI 命令` | 预览/复制建议命令，并说明写入 `profiles/change-harness.json` 的哪个 phase；不直接写仓库 |
| 修复验证命令 | `修复验证命令` / `应用检测到的 CI 命令` / `预览修复验证命令` / `确认修复验证命令` / `剩余人工阻塞项（不会自动修改）` / `未检测到已校验的 CI 建议命令；不会自动编造命令` | 预览只读，确认使用预览令牌；仅替换精确 phase 命令字段，不修改 root/apps/secret；成功刷新后仍受剩余阻塞项与 CI 绑定门控，不声称保护已生效 |
| 模板占位 | `模板占位，未验证/未安装` | Root / App / Change Harness 行；不得当作有效 root、已安装 App 或保护 |
| 预览占位 | `预览并生成接入配置（仍有占位）` / `模板占位未解决，仍可预览将生成的配置` | 预览可查看将生成内容；生成不会替换占位，R2/真实保护前必须解决 |
| 验证缺失 | `配置检查` 中列出 `未读取到验证要求（缺少运行时、依赖和命令）；不会推测语言、依赖或测试命令`；`未检测到测试命令。可先 R0/shadow，R2 不启用。` | 不推测 Python/pytest |
| 验证缺失 | `验证要求待补充`；`未检测到测试命令。可先 R0/shadow，R2 不启用。` | 不推测 Python/pytest；CI 验证同步显示 R0/shadow 提示且不提供工作流 |
| CI 验证文案 | `CI 验证` / `已有 CI` / `未发现 CI` / `待绑定/已有候选` / `生成推荐验证工作流` / `使用外部 CI` / `稍后配置` / `不支持自动生成` | Gerrit 只引导外部绑定，无伪造生成按钮 |
| 候选预览 | `预览推荐验证工作流` / `路径` / `前置条件` / `要求` / `完整 YAML 内容` / `复制 YAML` / `预览不会写入任何文件` | 预览与复制不产生写请求；写入按钮仅在 `write_supported` true 且后端动作启用时出现 |
| 高级详情 | `高级详情：来源与 digest` | 默认折叠；仅只读来源/命令/矩阵/检查/digest |
| 身份向导主行动 | `创建准入身份` / `创建合并身份` | 仅 GitHub Manifest Flow；初始仅两个 primary |
| GitHub 身份状态 | `模板占位，未安装/未验证` / `未创建，未安装/未验证` / `已登记，未验证` / `等待 GitHub 授权` / `已创建，等待安装点击` / `已安装，未验证权限` / `已验证` / `身份创建失败` | 徽章 + 阻塞原因；未验证不显示已验证 |
| GitHub 安装行动 | `打开 GitHub 完成安装` | `created` 后的唯一主行动；人类点击 Install |
| 身份回调错误 | `身份回调状态无效、已过期或已使用；请重新创建身份。` | 不泄露 state/code |
| 身份秘密交接 | `私钥只在 GitHub 创建/回调时写入本地 SecretStore 引用，绝不进入浏览器、页面响应或 root/apps.yaml。` / `浏览器不会要求你粘贴私钥。` / `需要写入 admission 环境 secret 名称：…` | 只显示引用与名称 |
| 固定权限 | `固定角色权限（只读）：发布裁决：写 · 读内容：只读 · …` | 无权限表输入 |
| 非 GitHub 身份 | `GitLab 使用独立 bot / service account 与受保护变量` / `Gerrit 尚不支持自动创建身份` / `未检测到受支持的托管平台` | 无伪造 GitHub App/安装按钮 |
| admission 环境 | `admission 环境` / `Deployment branch 只允许 main` / `管理员不能绕过（no admin bypass）` / `写入 10 个 CHANGE_HARNESS_* environment secrets` / `预览环境同步` / `确认同步 admission 环境与密钥` | checklist + 同步面板；不属于身份创建；不显示 secret 值，不声称保护/R2 |
| CI 绑定文案 | `CI 绑定与观测` / `候选检查（本地检测，非观测证据）` / `已观测检查` / `检查状态` / `预览绑定` / `确认绑定` / `观测检查运行` / `配置 CI 绑定` | 不推断检查名；错误中文；代表性 caveat“不代表分支保护、R2 或合并授权” |
| Reviewer 身份 | `Reviewer 公钥与席位` / `默认 triple（3 个独立评审席）；可选择 dual（2 个自动评审席，R2 最低 2 席 / 2-of-2）。C0 在 dual 模式下受阻。` / `公钥已导入` / `公钥未导入` / `公钥已生成` / `待公钥` / `待测试` / `生成本机 reviewer 密钥` / `公钥已生成（私钥由本机 SecretStore 保管，不显示）` / `确认替换/轮换该席位已有公钥与本机密钥（replace）` | 明确席位/dual/C0 限制，不声称保护生效；私钥不显示/不进仓库/浏览器 |
| Root 任务 | `完成 root 签名与验证` | 离线 ceremony |
| 验证任务 | `启用 required check` / `正 canary 合并` / `反 canary 拒绝` / `生成保护快照` | — |
| 写按钮 | `预览并写入` | 唯一 |
| 复制 | `复制` / `已复制` / `复制失败，请手动选择命令` | 反馈 |
| 重查 | `重新检查保护状态` 标题 + `重新检查状态` 按钮（`btn-ghost`） | 位于向导末尾/secondary；`ch protection refresh` 只重查 |
| Reviewer | `Reviewer 公钥与席位` / `尚未写入 Reviewer 评审计划` / 页面预览+确认写入（无 CLI onboarding） / 每席本机密钥生成 | 公钥写入与本地密钥生成在步骤 2；私钥只进本机 SecretStore |
| R3 | `R3 就绪` / `只读离线预检；签名只检查是否存在，不验证，也不代表 R3 已上线。` | 防误读 |
| 采纳 | `采纳计划` / `只读计划；应用 required check 需要另行确认。` | 只读 |

完整逐条文案见 [content-local.md](content-local.md)。

### 3.8 数据契约

`GET /api/v1/repos/{repo_id}/setup` → `change-harness/setup/v0.1`：

| 字段 | 类型 | 约束 |
|---|---|---|
| `repo` | object | 脱敏 repo 文档 |
| `classification` | enum | `new/partial/shadow/enforce/self-hosted` |
| `phases` | array[4] | 固定顺序 `prepare/identity/root/verify`；每个含 `{id,title,status,tasks,current_task}` |
| `current_phase` | string\|null | 当前展开 |
| `current_task` | string\|null | 唯一主行动依据 |
| `reconcile` | `{reuse[],repair[],manual[]}` | 老仓库复用/修复/人工 |
| `would_write` | string[] | 相对路径；不得绝对路径 |
| `reviewers` | object | `ui-reviewers/v0.1`；`assurance`、`reviewer_count`、`required_seats`、`dual_supported`、`single_supported:false`、`c0_blocked`、`limitation`、`overall_state`、`plan_present`；`seats[]` 含 public-key 状态与测试状态 |
| `identity` | object | `setup-identity/v0.1`：`host`, `host_capabilities`, `apps[]`, `apps_status`, `environment`, `reviewers`, `order`, `refresh_command`, `protected:false`；由 setup 数据驱动向导，JS 不解析文件 |
| `identity.apps[]` | array[2] | `role`, `status`, `local_status`, `provisioner_status`, `slug`, `app_id`, `installation_id`, `permissions`, `host_permissions`, `next_action`, `blockers`, `guidance`, `secret_refs`, `secret_handoff`；无 secret 值 |
| `identity.environment` | object | `id/name=admission`, `status`, `deployment_branch=main`, `admin_bypass=must_be_disabled`, `secret_names[10]`, `checklist[]`, `next_action`, `sync`（不透明 `change-harness/environment-sync-status/v0.1`：本地映射/缺失/最近审计状态；无 secret 值，且始终 `verified/protected=false`） |
| `progress` | object | `{counts:{total,done,pending_verification,needs_operator,blocked,todo,doing},configured,remaining,label,summary,current_phase,next_step}`；`next_step` 取最早未完成 phase 内的优先任务（blocked → doing → needs_operator → pending_verification → todo） |
| `phases[].task_progress` | object | 每个 phase 的 `total/done/pending_verification/needs_operator/blocked/todo/doing` 计数；stepper 用其显示 `done/total 已完成` |
| `POST .../actions/protection/refresh` | object | 同源 Origin + JSON object body；后端只读观察本机与 GitHub 状态并写本地保护快照，返回 `{schema:"change-harness/ui-protection-refresh/v0.1",ok,protection,snapshot,generated_at}`；不返回 token/secret，不修改仓库、App 或规则集 |
| `identity.reviewers` | object | `assurance`, `reviewer_count`, `required_seats`（triple 3 / dual 2）, `dual_supported:true`, `single_supported:false`, `c0_blocked`, `c0_requires_triple:true`, `limitation`, `seats[]`（public_key_state、valid、状态/测试反馈）, `next_action` |
| `protection` | object | `protection/v0.1` |
| `refresh_command` | string | `ch protection refresh` |
| `safe_actions` | string[] | `scaffold`/`setup`/`apps`；均在消费侧预览后写入；`apps` 仅更新非 secret App 登记字段 |
| `plan_defaults.branch` | string | 配置显式 `branch` → 检测默认分支 → `main`；候选表单与脚手架共用 |
| `POST .../actions/reviewer-keygen` | object | body 仅 `{seat, replace?}`（拒绝 private/secret/token 字段）；响应仅 `{public_key, key_id, status}`；`status=generated/replaced`；私钥只写本机 `SecretStore`（0600，仓库外），重复/未确认覆盖/重复密钥材料/缺少或无效 OpenSSL 返回 400 + 安全中文错误，不写仓库 |
| `detection.verification` | object? | 准备阶段只读复用的自动检测摘要；新增 `missing[{code,field,message}]` 与 `suggestions{static,test,build,source}`；字段缺失时逐条列出“配置检查”项，不推测语言或测试命令 |
| `detection.change_harness.template_issues` | array? | 新增 `[{field,message}]`；模板根/Apps/验证配置占位不得显示为有效 root、已安装 App 或保护 |
| `detection.runner` | object? | 可选执行目标状态 `unbound/compatible/incompatible/unknown`；不暗示本机执行 |
| `read_only` | bool | true |

准备阶段渲染“验证配置（自动）”时，前端额外只读请求
`GET /api/v1/repos/{id}/detection`，复用 `verification` 与可选 `runner`；该请求
失败或字段缺失不阻断 Setup 主流程，卡片显示“配置检查”和具体缺失项，不推测语言或测试命令。仍有模板占位时保留“下一步：预览并生成接入配置”，但按钮标注“（仍有占位）”，预览内说明生成不会替换占位、R2/真实保护前必须先解决。
失败或字段缺失不阻断 Setup 主流程，卡片显示“需补充”，不推测语言或测试命令。
准备阶段和检测页还只读请求 `GET /api/v1/repos/{id}/ci-guidance`（字段见页面清单
L12）；端点缺失或字段不全时显示“CI 验证指引暂不可用”或安全降级，不生成、不写入、
不阻断主流程，也不新增受保护分支输入。

Task 形状：`{id,title,why,status,action:{kind,label,command?,docs?,action?},detail}`；
`kind` ∈ `none/docs/terminal/local/refresh`；`pending_verification` 任务携带 `refresh` 动作，前端显示“运行保护检查”/“重新检查”而非终端命令。

`GET /repos/{id}/r3` → R3 预检；`GET /repos/{id}/adoption` → 采纳计划。二者都是可选
端点，失败时降级为卡片内 notice，不阻断 Setup 主体。

`POST /repos/{id}/actions/scaffold`：
- `{"preview": true}` → `{preview:true, would_write[], preview_token, preview_expires_at}`
- `{"preview": false, "preview_token": "..."}` → 写入结果
- 需要同源 Origin、`application/json`、≤64 KiB；token 绑定 repo 与写入集，TTL 600s。

`POST /api/v1/repos/{id}/identity/begin`：
- body `{"role":"adjudicator"|"merger"}`（可选 `owner_kind`/`owner`）；拒绝 private/secret/token 等字段；
- 返回 `change-harness/ui-identity-begin/v0.1`，含 `consent_url`、`callback_url`、非 secret `result`；
- GitHub 返回预填 Manifest create URL；GitLab/Gerrit 返回指南/unsupported blocker，不伪造 App。

`GET /identity/callback`（loopback，无 bearer token，需 Host 校验与一次性 `state` + 本地 S256 verifier）：
- manifest callback：`code` + `state`；`complete` 交换后返回 install URL；拒绝 `code_verifier` 查询、重复参数、未知 state、重放；
- install callback：`installation_id` + `setup_action` + `state`；无 inspector 时停在 `installed`；
- 成功/失败只保存安全结果并 302 回 `/#/r/<repo_id>/setup?step=identity`；错误返回安全 400 JSON。
- 回调可自动把非 secret slug/App ID/Installation ID 原子写入 `root/apps.yaml`；未知/占位值绝不当作已安装。

`POST /api/v1/repos/{id}/actions/apps`（兼容的本地非 secret 登记动作，不是 UI 主路径）：
- body 仅 `{preview, role, slug, app_id, installation_id, preview_token?}`；拒绝 `private_key`/secret/token 字段与 secret-like 值；
- preview 校验占位/空 ID/非法 slug/角色重复并返回 token；write 必须有未过期 token 且 token 绑定预览字段；
- 写入保留其他字段与 notes，仅更新目标角色的 slug/App ID/Installation ID 并清理该块占位；保留其余角色模板占位。

### 3.9 Handoff

- UI 写：预览 → 展示 `would_write` → 二次确认 → 写入 → 刷新。
- 身份：Step 2 两个主行动调用 `identity/begin` → 浏览器打开 GitHub Manifest create URL →
  loopback 回调 → 创建/安装后自动记录非 secret 元数据；私钥只进本地 SecretStore 引用。
- 终端：复制命令 → 操作员执行 → `重新检查状态` 重新拉取。
- 文档：新标签打开 `github-app-setup` / `bootstrap` / `consumer-root` / `pilot`。
- Reviewer：步骤 2 页面选择 assurance、填写席位；可点击每席 `生成本机 reviewer 密钥` 由后端生成 ECDSA P-256 密钥并自动填入公钥（私钥只进本机 SecretStore，不显示/不返回/不写仓库），也可粘贴/读取已有 `.pub` 公钥，随后预览并确认写入评审计划与 roster；已有公钥须显式替换/轮换；不接收私钥/口令，不使用 CLI onboarding；测试与 root 签名仍为后续步骤。
- 不在 UI 内导入私钥、secret、root 材料；GitHub App 只通过 Manifest Flow 创建且保留显式
  Install 点击；GitLab/Gerrit 只展示真实合同/指南，不伪造 App/安装按钮。

### 3.10 Responsive

- 身份向导：单列，最大宽度 880px；≤880px 时 reviewer/seat/命令块单列换行。
- ≤880px：reviewer grid 单列；phase body 左缩进减少。
- ≤860px：plan grid 单列；四阶段仍单列。
- ≤560px：phase body `padding-left: 0`；命令块允许横向滚动；按钮全宽可选但不强制。
- 长路径/命令必须 `overflow-wrap`/滚动，不得撑破 390px。

### 3.11 Accessibility

- 每个 phase 头部是 `<button>`，可键盘展开/折叠；展开状态需 `aria-expanded`（现状缺失，
  列为改进项）。
- 任务状态徽章与 phase 状态徽章都要有文字。
- 命令块 `code` 可选中；复制按钮有可访问名称 `复制 {command}`。
- 预览写入是模态确认；确认前焦点在 preview 内容，Esc 取消并回到触发按钮。
- Reviewer/ R3 卡片的错误用 `role="alert"`。

### 3.12 Acceptance

- `tests/integration/ui/test_ui_identity_provisioning.py` 覆盖 setup identity 数据、模板/缺失/
  已登记状态、两角色 Manifest 权限/secret 分离、回调 state/CSRF/重放拒绝、secret 不泄露、
  GitLab/Gerrit/unknown 指南、非 secret `apps` 预览写入校验与不覆盖；
- `tests/ui/production/identity-wizard.spec.ts` 覆盖顺序卡片、两个主行动、无输入框、
  模板/缺失/已登记/已创建/已安装状态、回调后状态/无泄露、environment/reviewer 指南、
  GitLab/Gerrit 指南、secondary recheck、无“已受保护”声明与 880px 单列/a11y。
- `tests/integration/ui/test_ui_reviewer_keygen.py` 与
  `tests/ui/production/reviewer-onboarding.spec.ts`：本机 reviewer 密钥生成 API/Service 测试
  （按席唯一、仅返回 public_key/key_id/status、无响应/日志/元数据/仓库私钥泄露、重复与显式
  replace、无效/缺少 OpenSSL 失败关闭、私有字段拒绝、预览只读、SecretStore 0600/0700）及
  浏览器契约（生成按钮自动填公钥、状态文案、显式轮换、高级元数据折叠、无私钥输入/泄露）。

- 四个 phase 顺序固定，`current_phase` 默认展开，其余折叠。
- 同一时刻只有一个 primary 动作；所有敏感动作没有“执行”按钮，只有文档/复制命令。
- 预览不写盘；确认后才写；token 缺失/过期/跨 repo 必须 400 并给出可读错误。
- `would_write` 只含相对路径；响应无绝对路径、无 secret。
- classification、phase/task 状态、reviewer 2/3 席、R3、采纳计划都有空态/错误兜底。
- `[object Object]` 与孤立 `null` 不得出现在页面（当前实现缺陷，见 §0）。

---

## 4. Evidence（证据）

### 4.1 目的

回答“凭什么信”：先给三条可信度摘要（裁决、就绪、信任），再按需下钻，不把账本、
检查表、凭据全部堆在首屏。

### 4.2 进入 / 离开

- **进入**：`#/r/{repo_id}/evidence`；Overview `查看证据` / 已受保护主行动。
- **离开**：三条摘要的 `查看` 打开 drawer；关闭 drawer 回到 Evidence。
- 不改变仓库；不上传、不写账本。

### 4.3 布局分区

1. Page head：`证据` / `能不能信` / `先看三条摘要，再决定查看哪一块。`
2. Repo head + 保护状态徽章。
3. 三条摘要列表：`裁决`、`就绪`、`信任`，每行 = 标题 + 一句 detail + 状态徽章 + `查看`。
4. Drawer：`裁决与账本` / `就绪检查` / `信任与凭据` / 单条裁决详情。

### 4.4 首屏优先级

1. 仓库名与保护状态。
2. `裁决`：多少条、是否已验证。
3. `就绪`：本地/远程状态。
4. `信任`：存在/缺失/过期。
5. 下钻入口。

### 4.5 唯一主行动

Evidence 没有写操作。唯一主行动是**查看当前最需要关注的一项**：

- 若存在非 `pass` 摘要，主行动指向第一条非 pass（通常 `信任` 或 `就绪`）。
- 全部 `pass` 时，主行动为 `查看裁决`。
- 其余两行 `查看` 降级为 ghost。

实现现状三行都是 ghost；验收应落实“一行 primary”，避免三个同级按钮。

### 4.6 全部状态

| 维度 | 状态 | 表现 |
|---|---|---|
| 摘要 | `pass` / `skip` / `attention` | 徽章；`attention` 用 warn/fail 区分 |
| 裁决 | 0 条 / N 条 / 读取失败 | "还没有账本事件。" / 列表 / notice-danger |
| 裁决验证 | `verified=false` | 明确“未验证”：本地账本，未验哈希链/签名 |
| 就绪 | `PASS/WARN/FAIL/SKIP`，remote 固定 `SKIP` | 本地/远程并列；remote 不得显示 PASS |
| 信任 | `present/verified/invalid/absent` | 元数据；不显示值 |
| drawer | 打开 / 加载中 / 错误 / 关闭 | 关闭后焦点返回 |
| 页面 | API 失败 / 超时 | 保留外壳；inline error 或 fatal |

### 4.7 文案矩阵

| 位置 | 文案 |
|---|---|
| 标题 | `能不能信`；副标题 `先看三条摘要，再决定查看哪一块。` |
| 裁决 | `裁决`；`{n} 条账本事件；尚未在界面内验证` |
| 就绪 | `就绪`；`本地：{通过/警告/失败/未运行} / 远程：{...}` |
| 信任 | `信任`；`{present}/{total} 项凭据元数据存在` |
| 裁决 drawer | `裁决与账本`；notice `未验证` / `账本事件来自本地工作树或 ledger 分支；控制台尚未验证哈希链或签名。` |
| 空账本 | `还没有账本事件。` |
| 就绪 drawer | `就绪检查`；`本地` / `远程` |
| 信任 drawer | `信任与凭据`；`只显示元数据，不显示密钥值。` |
| 单条裁决 | `裁决 #{seq}`；`事件` / `证据` / `未验证` |
| 空字段 | `—`；路径/摘要用 `<code>` |

### 4.8 数据契约

`GET /api/v1/repos/{repo_id}/evidence` → `change-harness/evidence/v0.1`：

| 字段 | 类型 | 约束 |
|---|---|---|
| `summary` | array[3] | 顺序 `admissions`、`readiness`、`trust`；`{id,label,status,detail,observed_at,target}` |
| `protection` | object | `protection/v0.1` |
| `admissions` | object | `{events[],total,verified,...}`；`events` 倒序展示，最多 50 |
| `readiness` | object | `ui-status doctor` 文档；`local_status`/`remote_status` |
| `trust` | object | `trust/v0.1`；`items[]` 只含元数据 |
| `read_only` | bool | true |
| `generated_at` | string | ISO-8601 |

下钻端点：`/admissions`、`/admissions/{seq}`、`/readiness`、`/trust`。
所有事件字段可能缺失，前端用 `—` 兜底；不得展示 secret/token/私钥。

### 4.9 Handoff

- 裁决 → drawer → 单条事件：`permit_id`、结果树、合并提交、报告摘要、证据摘要。
- 就绪 → drawer：本地/远程状态与检查原因；远程固定“未运行”，并提示控制台不读 token。
- 信任 → drawer：App/root 元数据与来源；不提供导入/轮换按钮。
- 账本验证留给 CLI/后续能力；UI 只标注“未验证”。

### 4.10 Responsive

- ≤560px：摘要行变两列，`查看` 落到第二列；detail 允许换行。
- Drawer ≤560px 全宽；表格横向滚动，序号列保持可见。
- 长 digest/sha 用 `<code>` + 换行/滚动，不得截断到不可复制。

### 4.11 Accessibility

- 摘要列表用 `<ul>`；每行标题用 h3。
- `查看` 按钮名称需包含对象（`查看裁决` / `查看就绪` / `查看信任`）。
- Drawer 打开时焦点进入标题或关闭按钮；Esc 关闭；关闭后焦点回到触发按钮。
- 表格有 `<th scope="col">`；序号链接是 `<button>`，可键盘触发。
- “未验证”不能只用颜色，必须有文字。

### 4.12 Acceptance

- 三条摘要顺序与 target 固定；`remote_status` 永远是 SKIP，不显示 PASS。
- 账本为空、损坏、超 50 条时都有稳定表现；详情可按 seq 查到最后一条之外的事件。
- 所有 drawer 只显示元数据；响应与 DOM 不含 secret/token/绝对路径/`PRIVATE KEY`。
- 至少一个摘要行使用 primary，其余 ghost（设计验收项）。
- 断网/超时有中文错误与重试路径。

---

## 5. Protection（保护）

### 5.1 目的

解释“保护快照是什么、现在是否新鲜、哪些 required check 通过/失败、下一次验证怎么做”。
Protection 是**只读观测面**，不是授权面。

> 实现现状：v1 没有独立 `#/protection` 路由；保护详情通过 Overview 的“保护依据”行
> 与 Evidence 的 `protection` 字段以 drawer 呈现，接口为
> `GET /api/v1/repos/{id}/protection`。本节定义该表面的完整产品契约；若未来提升为
> 独立页面，沿用同一数据契约与文案。

### 5.2 进入 / 离开

- **进入**：Overview `保护依据` 任一 `查看`；Evidence 的保护状态/摘要；未来 `#/r/{id}/protection`。
- **离开**：关闭 drawer 回到来源；`查看证据` 跳 Evidence；`修复问题` 跳 Setup。
- 不提供“刷新快照”按钮；刷新只在终端执行。

### 5.3 布局分区

1. 标题：`保护` / check 名称（`最近 canary`、`required check`、`Root / 信任`）。
2. 状态区：结果徽章、来源、观察时间。
3. 说明区：一句 detail；未验证时明确“尚未验证”。
4. 快照区：检查时间、过期时间、`digest`（`<code>`）。
5. 行动区：`复制 ch protection refresh`；若已 protected，提供 `查看证据`。

### 5.4 首屏优先级

1. 当前结论（pass / fail / skip / 未验证）。
2. 为什么（detail）。
3. 观察时间与是否新鲜。
4. 下一步命令或证据入口。

### 5.5 唯一主行动

| 状态 | 主行动 |
|---|---|
| `attention` / 快照过期 / 缺失 / 不完整 | `复制保护检查命令`（`ch protection refresh`） |
| `protected` 且 fresh | `查看证据` |
| `self-hosted` | `查看帮助` |
| 数据读取失败 | `重试` |

### 5.6 全部状态

| 状态 | 触发 | 表现 |
|---|---|---|
| unconfigured | 无 config | 未接入；主行动去 Setup |
| in_progress | 无快照/不完整 | “尚未生成保护快照”；命令交接 |
| pending_verification | 本地 setup 就绪、无快照 | “本地配置已存在”；先 refresh |
| protected | 新鲜且七项 required checks 全 pass | 三项 pass；digest 可见 |
| attention | 过期 / root/canary 失败 / 漂移 | fail 明细；修复入口 |
| self-hosted | `root/self-hosted.json` | 部署实例；不执行消费者接入 |
| missing snapshot | `snapshot=null` | 空态 + refresh 命令 |
| expired | `fresh=false` | 过期时间标红；不得显示已受保护 |
| stale/incomplete | 缺 check | 列出缺失项 |
| read error | API 失败 | notice-danger + 重试 |

### 5.7 文案矩阵

| 位置 | 文案 |
|---|---|
| 标题 | `保护` / `{check label}` |
| 结果 | `通过` / `失败` / `未验证` / `跳过` |
| 来源/时间 | `来源` / `时间`；时间用 `zh-CN` 本地化 |
| 未验证 | `尚未验证` |
| 快照 | `检查时间` / `过期时间` / `digest` |
| 过期 | `保护快照已过期` |
| 缺失 | `尚未生成保护快照` |
| 命令 | `ch protection refresh`；按钮 `复制` |
| 已保护说明 | `所有必需检查通过` |
| 部署实例 | `这是 Change Harness 的部署实例，不执行消费者接入。` |

### 5.8 数据契约

`GET /api/v1/repos/{repo_id}/protection` → `change-harness/protection/v0.1`：

| 字段 | 类型 | 约束 |
|---|---|---|
| `state` | enum | 原始状态 |
| `display_state` | enum | 含 `pending_verification`/`self-hosted` |
| `reason` | string | 已脱敏；`all required checks passed` 等 |
| `fresh` | bool | 快照未过期 |
| `snapshot` | object\|null | `{checked_at,expires_at,digest,checks[]}` |
| `checks` | map | `config/apps/environment/root/rules/canary_positive/canary_negative`；`{status,detail,source,observed_at}` |
| `read_only` | bool | true |
| `refresh_command` | string | `ch protection refresh` |

快照真实来源：`$XDG_STATE_HOME/change-harness/repos/<repo_id>/protection.json`，默认 24h
过期，原子写、0600；快照是本地观测缓存，不是签名授权。真正的保护来自 GitHub
required check、root 验证与 ledger。

### 5.9 Handoff

- 复制 `ch protection refresh` → 终端执行 → 回控制台刷新。
- 失败项 → 对应 Setup task 或文档（root/canary/rules）。
- protected → Evidence 查看裁决/信任。
- 不提供“伪造/编辑快照”的入口；不读 token。

### 5.10 Responsive

- Drawer 宽度桌面约 520px，≤560px 全宽。
- digest/时间用两列 `dl`；窄屏改为单列堆叠。
- 长 reason 换行，不截断。

### 5.11 Accessibility

- Drawer `role="dialog" aria-modal="true"`，标题关联。
- 结果徽章 + 文字；不以颜色单独表达。
- `digest` 可选中复制；复制命令按钮有名称。
- 过期/失败使用 `role="alert"` 的 notice。

### 5.12 Acceptance

- 只有 `fresh && 七项 checks 全 pass` 才显示 protected；缺失/过期/失败都降级。
- 快照缺失/过期/损坏/超大/符号链接不崩溃，返回可读空态或错误。
- 响应不含 secret/绝对路径；`digest` 可展示。
- 主行动随状态切换且只有一个。
- 若提升为独立页，`#/r/{id}/protection` 可直达、可刷新、可键盘关闭。

---

## 6. Workspace / repo switcher（工作区与仓库切换）

### 6.1 目的

管理“本机看过哪些 checkout”，让用户低成本切换仓库；明确切换仓库**不改变授权**，
只改变当前查看对象。

### 6.2 进入 / 离开

- **进入**：topbar `全部仓库` → `#/repos`；无 repo 时自动进入。
- **离开**：点击仓库名 → Overview；switcher 选择 → 该 repo Overview；`添加仓库` 打开
  dialog，成功后进入新 repo Overview。
- `移除` 只删 registry 条目，不删文件；`清理失效检出` 只删路径不存在的条目。

### 6.3 布局分区

#### Repo switcher（常驻 topbar）

- `<select>`：每项 `owner/name · display_name · 状态`；空时 disabled，显示 `还没有仓库`。
- `添加仓库`：primary，打开 dialog。
- 选择变化：先 `POST /workspace/active`，再 `#/r/{id}`；失败不阻断本地导航（best effort）。

#### Workspace 页

1. Page head：`工作区` / `全部仓库` / `选择一个仓库；切换仓库不会改变授权。`
2. 操作行：`清理失效检出`（ghost）、`添加仓库`（primary）。
3. 表格：仓库、本地检出、状态、最近检查、告警、操作。
4. 空态卡片：`还没有仓库` + 说明 + `添加仓库`。

#### Add-repo dialog

- 标题 `添加仓库`；说明只写 registry；`本地路径` required；`owner/name（可选）`。
- `取消` ghost、`添加` primary；内联错误；Esc/遮罩关闭。

### 6.4 首屏优先级

1. 当前仓库（switcher）。
2. 添加仓库。
3. 仓库列表与状态。
4. 失效清理（次级）。

### 6.5 唯一主行动

- Workspace 页：`添加仓库`（primary）。
- Switcher：`添加仓库`；切换是控件行为，不是 primary。
- 空态：`添加仓库`。
- 每个仓库行：`移除` 为 ghost，且需确认。

### 6.6 全部状态

| 状态 | 表现 |
|---|---|
| 0 repo | switcher disabled + `还没有仓库`；页面空态卡片；唯一 primary 添加 |
| 1 repo | switcher 单项；表格一行；active 默认该 repo |
| N repo | 按 registry 顺序；active 高亮/选中 |
| active 失效 | `active()` 回退第一个；无则 null |
| checkout 缺失 | 表格状态 `attention` + 原因 `本地检出缺失或不可读`；告警 +1 |
| 注册表损坏 | 自动隔离为 `*.corrupt-<ts>`；空 registry + warning；不崩溃 |
| 添加校验失败 | 内联 `请输入本地路径` / 服务端 message；不泄露绝对路径 |
| 添加成功 | toast `仓库已添加`；进入新 repo |
| 重复添加 | 聚焦已有条目，不重复 |
| 清理失效 | confirm；toast `已清理 N 个失效检出` |
| 移除 | confirm `从工作区移除 {name}？不会删除本地文件。`；toast `已从工作区移除` |
| 未知 repo hash | 服务端 404；前端回 Workspace |
| 加载失败 | fatal `无法读取仓库` |

### 6.7 文案矩阵

| 位置 | 文案 |
|---|---|
| switcher 空 | `还没有仓库` |
| 全部仓库 | `全部仓库` |
| 页面标题 | `工作区` / `全部仓库` |
| 副标题 | `选择一个仓库；切换仓库不会改变授权。` |
| 清理 | `清理失效检出`；confirm `只移除路径已不存在的工作区条目；不会删除任何文件。继续？` |
| 表头 | `仓库` / `本地检出` / `状态` / `最近检查` / `告警` / `操作` |
| 空态 | `还没有仓库` / `添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。` |
| 添加按钮 | `添加仓库` |
| dialog 说明 | `输入本地检出的绝对路径。只写本地工作区注册表，不创建 App、密钥或 root。` |
| dialog 补充 | `v1 需要本地检出：控制台只读取本地配置、验证配置和账本，不使用 GitHub token；远程安装发现尚未实现。` |
| 字段 | `本地路径` / `owner/name（可选）` |
| 校验 | `请输入本地路径` |
| 添加成功 | `仓库已添加` |
| 移除 | `移除`；confirm `从工作区移除 {name}？不会删除本地文件。` |
| 移除成功 | `已从工作区移除` |

### 6.8 数据契约

`GET /api/v1/workspace` → `change-harness/workspace-view/v0.1`：

| 字段 | 类型 | 约束 |
|---|---|---|
| `workspace` | object | `workspace-summary/v0.1`：`workspace_id`、`active_repo_id`、`preferences`、`repos[]`、`warnings[]` |
| `repos` | array | `repo-summary/v0.1`：`repo`、`tier`、`mode`、`setup_state`、`protection_state`、`protection_display`、`protection_reason`、`last_checked`、`warnings[]`、可选 `error` |
| `repository_read_only` | bool | true |
| `workspace_registry_writable` | bool | true |
| `network` | bool | false |
| `generated_at` | string | ISO-8601 |

写端点（均需 bearer + 同源 + JSON）：
- `POST /api/v1/workspace/repos` `{path, full_name?}` → 201 `workspace-repo/v0.1`
- `POST /api/v1/workspace/active` `{repo_id}` → 200 `workspace-active/v0.1`
- `POST /api/v1/workspace/prune` `{missing:true}` → 200 `workspace-prune/v0.1`
- `POST /api/v1/workspace/forget` `{repo_id}` → 200 `workspace-forget/v0.1`

Registry 只存 repo 链接与偏好，不存 token/App key/signing key/root；位于 checkout 之外，
原子写、0600；`CHANGE_HARNESS_WORKSPACE` 可覆盖。

### 6.9 Handoff

- 添加 → registry → 立即导航到 Overview。
- 切换 → 更新 active → 进入 Overview；不复制任何授权。
- 移除/清理 → 只改本地 registry，不删 checkout；提示写清楚。
- 未知/失效 repo → 回 Workspace，不卡死。

### 6.10 Responsive

- ≤860px：switcher 独占一行，`select` 自动伸展，`添加仓库` 同行右侧。
- 表格在窄屏横向滚动；首列仓库名固定可点。
- ≤560px：top actions 压缩为图标/短标签；`导出`/`刷新` 不换行溢出。
- dialog 宽度 `min(520px, calc(100vw - 32px))`；按钮右对齐。

### 6.11 Accessibility

- `select` 有 `aria-label="切换仓库"`；空时 disabled 但仍可读。
- `添加仓库` 打开 dialog 后焦点到路径输入；Esc 关闭并回到触发按钮。
- dialog 有 `aria-labelledby`/`aria-describedby`；错误 `role="alert"`。
- 表格用 `<th scope="col">`；仓库名是按钮而非仅链接色。
- 移除/清理是破坏性但非删除文件，仍需 confirm 文案明确“不会删除本地文件”。

### 6.12 Acceptance

- 0 / 1 / N repo、active 回退、缺失 checkout、损坏 registry 都有稳定 UI。
- 添加路径必须是已存在目录且为 git checkout 或有 `change-harness.yaml`；错误不泄露绝对路径。
- 切换仓库不会改变授权；页面明确此点。
- 所有写端点无 token → 401；跨源 → 403；非 JSON → 415；非法 repo → 404。
- desktop/mobile 下 switcher 与表格不溢出；无 console error。

---

## 7. Empty / no-repo states（空态与无仓库）

### 7.1 目的

让“没有可看的东西”也是一个可理解的界面：说明原因、边界、唯一下一步，而不是白屏或
技术堆栈。

### 7.2 进入 / 离开

- 无 token：直接打开 `http://127.0.0.1:{port}/`（无 `#token=`）。
- 无 repo：Workspace 为空、首次运行、registry 被清空/隔离。
- repo 不存在：旧 hash / 被移除的 repo。
- 读取失败：服务未启动、超时、401、5xx。
- 离开：添加仓库 / 重新运行 `ch ui` / 重试 / 回到 Workspace。

### 7.3 布局分区

- 全局 fatal：`#fatal` 在 `#view` 之前，`role="alert"`，标题 + 一句原因。
- Workspace 空态：虚线/描边卡片，标题、说明、唯一 primary。
- Dialog 内错误：`#add-repo-error` 内联。
- 页面级部分失败：保留外壳与已取到的区块，失败区块用 notice。

### 7.4 首屏优先级

1. 发生了什么（无 token / 无 repo / 读取失败）。
2. 为什么（一句）。
3. 唯一动作（重新运行 `ch ui` / 添加仓库 / 重试）。
4. 安全边界（不创建 App/密钥/root）。

### 7.5 唯一主行动

| 空态 | 主行动 |
|---|---|
| 缺少会话令牌 | 无按钮；文案指引重新运行 `ch ui` 并打开终端 URL |
| 无 repo | `添加仓库` |
| repo 404 | `返回全部仓库`（或自动回退） |
| 读取失败 | `刷新` / 重试 |
| 添加失败 | `添加`（修正后重试） |

### 7.6 全部状态

| 状态 | 触发 | 表现 |
|---|---|---|
| no token | URL 无 `#token` 且 sessionStorage 无 token | fatal `缺少会话令牌` + 指引 |
| token rejected | 401 | 清除 token；`会话令牌被拒绝，请重新运行 ch ui 并打开终端打印的 URL` |
| no repo | workspace 为空 | 空态卡片 |
| repo not found | hash 指向不存在 ID | 服务端 404；前端回 Workspace |
| checkout missing | 目录被删 | Workspace 行 `attention`；仓库页读取失败 |
| corrupt registry | JSON 损坏/schema 不符 | 隔离备份 + warning；空态；不崩溃 |
| service down | fetch 失败 | `无法读取仓库` + 原因 |
| timeout | 15s | `本地服务没有及时响应` |
| partial section | 某 section 5xx | 保留页面，inline notice |
| self-hosted | `root/self-hosted.json` | 不显示接入；导向 Help |
| loading | 首次/刷新 | 外壳可见；不显示旧仓库数据（或明确 stale） |

### 7.7 文案矩阵

| 位置 | 文案 |
|---|---|
| no token 标题 | `缺少会话令牌` |
| no token 说明 | `请重新运行 ch ui，并打开终端打印的 URL。令牌只在 URL 片段中。` |
| token 拒绝 | `会话令牌被拒绝，请重新运行 ch ui 并打开终端打印的 URL` |
| 无 repo 标题 | `还没有仓库` |
| 无 repo 说明 | `添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。` |
| 无 repo 按钮 | `添加仓库` |
| 读取失败 | `无法读取仓库` + 具体原因 |
| 超时 | `本地服务没有及时响应` |
| 错误信封 | `change-harness/ui-error/v0.1`；`error.code`/`error.message` |
| 兜底 | `—`（空字段）；`尚未验证`（无观测） |

### 7.8 数据契约

- 无 token 不发起 API；只显示本地致命态。
- API 错误统一 `{"schema":"change-harness/ui-error/v0.1","error":{"code","message"}}`。
- 401 额外 `WWW-Authenticate: Bearer`。
- 404：`ui.repo.not_found` / `ui.admission.not_found` / `ui.route.not_found`。
- 403：`ui.host.rejected` / `ui.origin.rejected`。
- 415/411/413/400：内容类型、长度、体积、JSON 校验。
- workspace 空：`workspace-view/v0.1` 的 `repos=[]`、`active_repo_id=null`。
- 缺失 checkout：`repo-summary/v0.1` 的 `checkout_missing=true`、
  `protection_state="attention"`、`warnings=["本地检出缺失或不可读"]`。

### 7.9 Handoff

- no token → 终端重新 `ch ui`，打开打印的带 fragment URL。
- no repo → Add-repo dialog → Overview。
- 404 → Workspace。
- 读取失败 → 刷新；仍失败则回终端看 `ch ui` 日志。

### 7.10 Responsive

- fatal 与空态卡片在 390px 下左右 14px 内边距，文字不截断。
- 空态按钮全宽或自适应，保持 ≥44px 高（现状约 34px，列为改进项）。
- dialog 错误文本换行，不撑破。

### 7.11 Accessibility

- `#fatal` `role="alert"`；加载失败可被读屏播报。
- 空态标题 h2，说明 p，按钮可键盘聚焦。
- 错误文本与字段用 `aria-describedby` 关联。
- 不自动刷新/跳转导致焦点丢失；404 回退后焦点回到 switcher 或主区域。

### 7.12 Acceptance

- 无 token、无 repo、repo 404、服务不可用、超时、部分失败都有中文可见兜底。
- 任何错误都不出现 traceback、绝对路径、token、secret。
- 空态只有一个 primary；文案明确“不创建 App/密钥/root”。
- corrupt registry 会隔离并继续工作，不丢其他条目。
- 390px 与 1440px 下空态不溢出；无 console error。

---

## 8. 跨页验收与核对记录

### 8.1 全局验收清单

- [ ] 六个表面均有 purpose / entry-exit / zones / above-the-fold / one primary / states /
      copy / data / handoff / responsive / a11y / acceptance。
- [ ] 每页只有一个 `btn-primary`；敏感动作没有“执行”按钮。
- [ ] 任何路径都不显示绝对 checkout 路径；响应与 DOM 无 `PRIVATE KEY`、bearer token、
      App/secret/root 值。
- [ ] 无快照/过期/不完整时绝不显示“已受保护”。
- [ ] desktop 1440×900、mobile 390×844：无横向溢出（表格滚动除外）、无 console error。
- [ ] 键盘可完成：切换 repo、打开/关闭 drawer、打开/关闭 add-repo、取消确认、复制命令。
- [ ] `prefers-reduced-motion` 下无动画。
- [ ] 文案为中文；`root`、`App`、`required check`、`canary`、`ledger`、`permit`、`R0/C0`
      等技术标识保留英文。

### 8.2 对应测试

| 范围 | 测试 |
|---|---|
| 静态外壳、token、host、CSP、404 | `tests/integration/ui/test_ui_server.py` |
| Overview 状态与唯一行动 | `test_overview_is_state_based_and_has_one_action` |
| Setup 四阶段/classification/handoff | `test_setup_plan_has_classification_phases_and_handoff` |
| Evidence 三摘要 | `test_evidence_summary_has_three_sections` |
| scaffold 预览→写入 | `test_scaffold_action_previews_then_writes` |
| workspace 增删/切换/隔离/损坏 | `test_workspace_*`、`test_two_repo_isolation`、`test_corrupt_registry_is_quarantined` |
| 无 secret/绝对路径 | `test_trust_metadata_never_contains_secret_values`、`test_overview_and_setup_do_not_leak_absolute_paths` |
| self-hosted | `test_self_hosted_tree_is_reported_not_crashed`、`test_self_hosted_repo_is_not_offered_onboarding` |
| 预览 token/写盘 | `tests/integration/ui/test_ui_preview.py` |
| R3 预检 | `tests/integration/ui/test_ui_r3.py` |
| registry 单元 | `tests/unit/test_local_ui_workspace.py` |

### 8.3 Playwright 核对（本次）

- 启动：`PYTHONPATH=src` + 临时 fixture（含 2 个 repo、profile、ledger），
  `create_server(..., workspace_path=...)`。
- 宽度：1440×900、390×844；路由：Overview、Setup、Evidence、Workspace、Add-repo、
  Empty、No-token。
- 结果：console error 0；布局、断点、抽屉/dialog、空态与本文一致。
- 限制：fixture 的配置/快照组合不覆盖全部状态；未验证真实仓库、真实 root/canary。
- 观察缺陷：Setup 的 `[object Object]` 与孤立 `null`（见 §0），需实现修复。

### 8.4 与既有文档的关系

- [本机控制台设计](../adoption/local-ui.md)：实现基线；本文是其页面级 UI 规范。
- [Console information architecture](../history/console-ia.md)：历史 IA 研究；v1 已收敛为
  顶部栏 + 单列 + 抽屉。
- [Setup experience](../history/setup-experience.md)：安全边界与凭据矩阵仍有效；线性 12 步
  由四阶段清单取代。
- 本文不修改 ADR/RFC/历史；若产品方向变化，新增文档而非改写历史。

> 再次声明：以上为**本机 v1** 的 UI 设计基线与验收标准，不构成 production、
> 远程托管或多用户支持声明。
