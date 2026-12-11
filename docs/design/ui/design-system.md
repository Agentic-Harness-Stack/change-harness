# Change Harness UI Design System

> 状态：设计规范（target spec），基于 2026-12-10 的代码与文档审计。
> 范围：本机控制台 `src/change_harness/local_ui/` 与实验性 Remote UI
> `services/control-plane/src/control_plane/remote_ui/`。
> 本文不宣称 Remote UI、target service 或任何 hosted 形态已生产可用。

## 1. 证据边界与阅读顺序

本规范的事实来源：

- 本机控制台实现基线：[local-ui.md](../adoption/local-ui.md) 与
  `src/change_harness/local_ui/assets/index.html`、`styles.css`、`app.js`。
- Remote UI 当前状态：[final-control-plane-service.md §9](../control-plane/final-control-plane-service.md#9-remote-ui-implementation-status-2026-12-09)，
  `remote_ui/assets.py` 的内联样式与 `remote_ui/web.py` 的页面组装。
- 发布与支持边界：[release-channels.md](../../operations/release-channels.md)；
  Remote UI 属 target/experimental，本文的视觉统一是 target，不是现状声明。
- 设计审计：[audit-2026-12-10.md](../../reports/audits/2026-12-10-design-page-audit.md)。

未观测项：仓库与 CI 当前没有 Playwright 依赖（见 [testing.md](testing.md)），
本次未对运行中的本机控制台截图，也没有可用的真实 Remote UI 实例。
因此本文的“当前值”来自 CSS/DOM 代码；“目标值”是待实现规范，二者分开标注。
不要据本文推断像素级视觉效果已经验收。

## 2. 设计原则

1. **Evidence-first**：状态 → 原因 → 唯一主行动 → 证据摘要 → 详情。
   顺序与 [local-ui.md](../adoption/local-ui.md) 第 3 节一致。
2. **Configured ≠ verified ≠ protected**：视觉层不得用同一个绿色同时表达
   “已配置”“已验证”“已受保护”。状态词与颜色语义必须一一对应。
3. **一个页面一个主按钮**：主按钮使用 `primary`；次级动作使用 `ghost`、
   `link` 或文本按钮，视觉权重必须更低。
4. **Handoff beats hidden execution**：App、secret、root、ruleset、merge 等
   敏感动作只给命令/文档交接与“我已执行，重新检查”，不提供伪执行按钮。
5. **Local / Remote 同一语言**：共享语义 token、组件形状、状态词、层级和
   间距节奏；差异只在导航密度与租户上下文，不在品牌与交互语法。
6. **中文优先、结构可 i18n**：本机控制台中文优先，技术标识符保留英文；
   Remote UI 的目标字符串也必须走同一套语义 key，不得静默分叉。
7. **默认无障碍**：键盘、焦点、对比度、状态播报、reduced motion 是组件
   契约的一部分，不是页面末尾的补丁。

## 3. Token 架构

### 3.1 命名约定

所有共享 token 使用 `--ch-` 前缀，按“基础 → 语义 → 组件”三层组织：

```text
--ch-color-*        基础色板与语义色
--ch-font-*         字体族、字号、字重、行高
--ch-space-*        间距刻度
--ch-radius-*       圆角
--ch-elevation-*    阴影/层级
--ch-motion-*       时长与缓动
--ch-size-*         容器、抽屉、触控目标
--ch-z-*            层级
```

组件只消费语义 token，禁止在组件内直接写十六进制颜色或魔法间距。
当前本机控制台在 `styles.css:1` 使用 `--bg`、`--surface` 等短名；Remote UI
在 `assets.py:20` 使用 `--bg`、`--surface`、`--line` 等另一套短名。
目标是把两者映射到同一套 `--ch-*` 语义名，而不是长期维护两套色板。

### 3.2 颜色 token（canonical target）

以本机控制台的深色优先品牌为 canonical；Remote UI 迁移到同一语义角色。
下表“目标值”是共享规范值，当前代码值仅作迁移对照。

| 语义 token | Dark 目标值 | Light 目标值 | 当前 local | 当前 remote |
|---|---|---|---|---|
| `--ch-color-bg` | `#0b0e0d` | `#fafaf8` | 同 | `#12171e` / `#f6f7f9` |
| `--ch-color-surface` | `#111513` | `#ffffff` | 同 | `#1a222c` / `#ffffff` |
| `--ch-color-surface-raised` | `#171d1a` | `#f3f6f4` | `--surface-2` | 无独立层 |
| `--ch-color-border` | `#26312c` | `#dde5e0` | 同 | `#303b49` / `#d8dee7` |
| `--ch-color-border-strong` | `#3b4c44` | `#b9c9c1` | 同 | 无 |
| `--ch-color-text` | `#e8ece9` | `#171a17` | 同 | `#e7ecf3` / `#1c2430` |
| `--ch-color-text-muted` | `#a3ada8` | `#5a625c` | 同 | `#a4afbd` / `#5b6675` |
| `--ch-color-text-faint` | `#737f79` | `#6b746e` | Light 为 `#717a74` | 无 |
| `--ch-color-accent` | `#3ecf8e` | `#0b7a52` | 同 | `#7db4ff` / `#0b62d6` |
| `--ch-color-accent-strong` | `#2bb47a` | `#095f41` | 同 | 无 |
| `--ch-color-accent-soft` | `rgba(62,207,142,.12)` | `rgba(11,122,82,.10)` | 同 | 无 |
| `--ch-color-on-accent` | `#04130e` | `#ffffff` | `--accent-ink` | `#0c1219` / `#ffffff` |
| `--ch-color-ok` | `#57c79a` | `#1c6b4f` | 同 | `--good-text` |
| `--ch-color-warn` | `#d9a441` | `#8a5a00` | 同 | 无 |
| `--ch-color-danger` | `#ee7a6e` | `#b3261e` | 同 | `--bad-text` |
| `--ch-color-info` | `#8db7e8` | `#1d4ed8` | 同 | `--accent` 复用 |

关键修正：Light 的 `--ch-color-text-faint` 目标改为 `#6b746e`。当前
`#717a74` 在 `#fafaf8` 上约 4.24:1，低于 WCAG 2.2 AA 对普通文本的 4.5:1；
它被用于 12px 的 `.task-detail`（`styles.css:623`）等文本，属于现存差距。
深色 `#737f79` 约 4.66:1，可用于普通文本，但不应用于大面积低对比装饰。

状态色语义固定：

| 语义 | 颜色角色 | 使用场景 | 禁止 |
|---|---|---|---|
| `ok` | `--ch-color-ok` | 已受保护、检查通过、已验证 | 未验证/过期/仅配置 |
| `warn` | `--ch-color-warn` | 接入中、待验证、需操作、快照将过期 | 已受保护 |
| `danger` | `--ch-color-danger` | 失败、受阻、权限拒绝、网络错误 | 仅“未运行” |
| `info` | `--ch-color-info` | 安全边界说明、部署实例、只读提示 | 成功结论 |
| `skip` | `--ch-color-text-faint` + `surface-raised` | 未验证、未运行、未知 | 任何肯定结论 |

禁止只靠颜色传达状态。现有 `.state-badge` 同时输出文本和圆点
（`styles.css:389`、`app.js:148`），这是正确方向；Remote UI 的 badge
也同时渲染值文本（`assets.py:390`）。新增状态必须保留文本。

### 3.3 对比度基线

以下为 2026-12-10 用 WCAG 相对亮度公式计算的近似值，目标是所有普通文本
≥ 4.5:1、大文本 ≥ 3:1、非文本 UI 边界 ≥ 3:1：

| 组合 | 比率 | 结论 |
|---|---|---|
| Dark text / bg | 16.26:1 | 通过 |
| Dark muted / bg | 8.40:1 | 通过 |
| Dark faint / bg | 4.66:1 | 通过（普通文本） |
| Dark accent / bg | 9.72:1 | 通过 |
| Dark on-accent / accent | 9.52:1 | 通过 |
| Light text / bg | 16.79:1 | 通过 |
| Light muted / bg | 6.02:1 | 通过 |
| Light faint 当前 `#717a74` / bg | 4.24:1 | **不通过**，须改 `#6b746e` |
| Light faint 目标 `#6b746e` / bg | 4.62:1 | 通过 |
| Light on-accent / accent | 5.36:1 | 通过 |
| Remote Light muted / bg | 5.44:1 | 通过 |
| Remote Dark muted / bg | 8.09:1 | 通过 |

远程蓝色 accent 迁移后必须重新验证；不能因为 Remote 当前对 white 的
5.63:1 就推断所有组合都通过。自动化检查方案见 [testing.md](testing.md)。

### 3.4 字体与排版

| Token | 目标值 | 用途 |
|---|---|---|
| `--ch-font-sans` | `"Inter", "PingFang SC", "HarmonyOS Sans SC", "MiSans", "Microsoft YaHei", "Noto Sans CJK SC", ui-sans-serif, system-ui, sans-serif` | 正文与界面 |
| `--ch-font-mono` | `ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace` | 命令、digest、ID |
| `--ch-text-display` | `clamp(26px, 4vw, 34px)/1.1`, weight 700, tracking `-0.035em` | 状态主标题 |
| `--ch-text-h1` | `24px/1.2`, weight 700, tracking `-0.02em` | 页面标题 |
| `--ch-text-h2` | `22px/1.25`, weight 650, tracking `-0.02em` | 仓库名 |
| `--ch-text-h3` | `18px/1.3`, weight 650 | 区块标题 |
| `--ch-text-body` | `15px/1.55`, weight 400 | 默认正文 |
| `--ch-text-body-sm` | `14px/1.5` | 主叙事段落 |
| `--ch-text-sm` | `13px/1.5` | 按钮、表格、辅助文本 |
| `--ch-text-xs` | `12px/1.45` | 细节、时间、错误补充 |
| `--ch-text-micro` | `11px/1.3`, weight 700, tracking `.14em` | Kicker/表头 |
| `--ch-weight-regular` | 400 | 正文 |
| `--ch-weight-medium` | 600 | 按钮、标签 |
| `--ch-weight-semibold` | 650 | 标题、强调 |
| `--ch-weight-bold` | 700 | Display、表头 |

当前本机控制台使用 15px 基准（`styles.css:92`），Remote UI 未设基准字号，
依赖浏览器默认 16px（`assets.py:58`）。目标统一为 15px 基准；命令、digest、
时间必须使用 `font-variant-numeric: tabular-nums`，避免数字跳动。

中文文本不使用 `text-transform: uppercase`；该属性只用于英文 kicker 与
表格英文表头。Remote UI 当前全英文（`<html lang="en">`，`assets.py:359`），
这是 i18n 差距，不是共享语言的目标状态。

### 3.5 间距、圆角、尺寸

间距以 4px 为基准，允许 2px/6px/10px 半步值以兼容现有视觉：

| Token | 值 | 典型用途 |
|---|---|---|
| `--ch-space-0-5` | 2px | 徽章内微调 |
| `--ch-space-1` | 4px | 图标与文本 |
| `--ch-space-1-5` | 6px | 紧凑堆叠 |
| `--ch-space-2` | 8px | 按钮组、字段 |
| `--ch-space-2-5` | 10px | 行内间距 |
| `--ch-space-3` | 12px | 卡片内边距下限 |
| `--ch-space-4` | 16px | 抽屉/对话框内边距 |
| `--ch-space-5` | 20px | 页面块间距 |
| `--ch-space-6` | 24px | Hero 内边距 |
| `--ch-space-8` | 32px | 空态、区块分隔 |
| `--ch-space-10` | 40px | 页面级留白 |
| `--ch-space-12` | 48px | 大屏留白 |
| `--ch-space-16` | 64px | 底部留白 |

| Token | 值 | 用途 |
|---|---|---|
| `--ch-radius-sm` | 6px | 按钮、输入框、命令块 |
| `--ch-radius-md` | 8px | 卡片、空态、通知容器 |
| `--ch-radius-lg` | 12px | 对话框、抽屉头部可选 |
| `--ch-radius-pill` | 999px | badge、状态徽章 |

| Token | 值 | 用途 |
|---|---|---|
| `--ch-size-content` | 880px | 本机主内容最大宽度 |
| `--ch-size-header` | 1180px | 顶部栏最大宽度 |
| `--ch-size-drawer` | 430px | 详情抽屉 |
| `--ch-size-dialog` | 520px | 添加仓库对话框 |
| `--ch-size-control` | 24px | WCAG 2.2 最小目标（下限，不满足例外时） |
| `--ch-size-touch` | 44px | 触控/键盘主操作推荐目标 |

当前图标按钮 34×34（`styles.css:363`），普通按钮高度约 33px，满足
WCAG 2.2 `2.5.8 Target Size (Minimum)` 的 24px 下限，但未达到 44px
推荐触控目标。移动端主操作、抽屉关闭、对话框关闭应提升到 44px。

### 3.6 Elevation 与层级

| Token | 值 | 用途 |
|---|---|---|
| `--ch-elevation-0` | 无阴影，`1px solid border` | 普通卡片、面板 |
| `--ch-elevation-1` | `0 8px 24px rgba(0,0,0,.28)` | sticky 元素（可选） |
| `--ch-elevation-2` | `0 18px 48px rgba(0,0,0,.40)` | 抽屉、对话框、toast |
| `--ch-z-topbar` | 20 | 顶部栏 |
| `--ch-z-drawer-backdrop` | 40 | 抽屉遮罩 |
| `--ch-z-drawer` | 50 | 详情抽屉 |
| `--ch-z-dialog` | 60 | 模态对话框 |
| `--ch-z-toast` | 70 | 状态 toast |

Light 主题阴影必须换成低透明度绿黑（当前 `rgba(16,35,27,.12)`），
不得在浅色背景上使用深色主题的 0.4 黑色阴影。

### 3.7 Motion

| Token | 值 | 用途 |
|---|---|---|
| `--ch-motion-fast` | 120ms | 按钮/链接 hover、颜色变化 |
| `--ch-motion-base` | 160ms | 视图进入、toast 进出 |
| `--ch-motion-slow` | 240ms | 抽屉/对话框（如实现） |
| `--ch-motion-ease` | `cubic-bezier(.2, 0, 0, 1)` | 标准缓动 |
| `--ch-motion-dwell` | 1800ms | toast 停留 |

现有实现：`#view` 使用 `rise 160ms`（`styles.css:1076`），toast 使用
150ms（`styles.css:1000`），已覆盖 `prefers-reduced-motion: reduce`
（`styles.css:1150`）。目标保持“无自动播放、无无限动画、无闪烁”，
所有 motion 必须在 reduced motion 下归零。

## 4. 组件清单与状态契约

### 4.1 本机控制台组件

| 组件 | 当前选择器/构造 | 必须支持的状态 | 无障碍契约 |
|---|---|---|---|
| Skip link | `.skip-link`（`index.html:13`） | default、focus | 首个可聚焦元素；触发后焦点到 `#main` |
| 顶部栏 | `.topbar`、`.topbar-inner` | sticky、滚动后 | `header` landmark；不遮挡焦点 |
| 品牌 | `.brand`、`.brand-mark` | 单态 | SVG `aria-hidden`；文本可读 |
| 仓库切换器 | `#repo-switcher` `<select>` | 有仓库、无仓库（disabled）、多仓库 | `aria-label="切换仓库"`；原生 select 键盘语义 |
| 按钮 | `.btn` + `primary/ghost/icon/small` | default、hover、focus-visible、active、disabled、loading | 真实 `<button>`/`<a>`；图标按钮有 `aria-label`；loading 时 `aria-busy` |
| 文本链接按钮 | `.link` | default、hover、focus | 不小于 24×24 目标；不作为唯一导航 |
| 区域导航 | `.area-nav [data-area]` | default、hover、active | 目标：`aria-current="page"`；当前仅 `.active` class |
| 页面头 | `.page-kicker/.page-title/.page-sub` | 单态 | 每页一个 `h1` 层级（当前 h1 为 sr-only 全局标题，页面标题是 h2） |
| Hero 状态 | `.hero`、`.hero-state` | 六种产品状态 | 状态徽章含文本；主标题为真实 heading |
| 下一步 | `.steps` | 0–3 条 | `<ol>` 语义；序号 CSS 不替代文本顺序 |
| 保护依据 | `.basis` | pass/fail/skip | 状态 + 详情 + 查看按钮；按钮有可区分名称（目标：`查看<检查名>`） |
| 四阶段手风琴 | `.phase-head` `<button>` | 折叠、展开、当前、完成、受阻 | 目标：`aria-expanded`、`aria-controls`；隐藏 body 用 `hidden` |
| 任务行 | `.task` | todo/doing/done/blocked/needs_operator | 状态文本；动作与状态分离 |
| 命令块 | `.command` + 复制按钮 | default、已复制、复制失败 | `code` 可选中；复制结果由 live region 播报 |
| 通知 | `.notice` + `info/warn/danger` | 静态、可关闭（不要求） | danger 用 `role="alert"`；其他 `role="status"` |
| 徽章 | `.badge`、`.state-badge`、`.tone-*` | ok/warn/fail/skip/info | 文本必须独立表达状态；圆点为装饰 |
| 空态 | `.empty` | 无仓库、无证据、无审计 | 标题 + 解释 + 一个行动；不可只显示插图 |
| 证据摘要 | `.evidence-summary` | 三行摘要、无数据 | 列表语义；每行可进入详情 |
| 卡片 | `.card` | 普通、loading、error | 标题层级连续；不使用卡片模拟按钮 |
| 检查列表 | `.check-list` | pass/fail/skip/pending | 结果文本 + 细节；表格化时保留 `th scope` |
| 计划网格 | `.plan-grid`、`.plan-column` | 2 列、1 列 | 移动端单列；列标题为 heading |
| 表格 | `.table-wrap table` | 有数据、空、横向滚动 | 滚动区域可聚焦并有名称；表头 `scope="col"` |
| 定义列表 | `.kv` | 有值、缺值 | `dl/dt/dd`；缺值显示 `—` 而非空 |
| 抽屉 | `#drawer`、`.drawer-backdrop` | closed、open、long content | `role="dialog"`、`aria-modal="true"`、焦点进入/约束/返回；Esc 关闭 |
| 对话框 | `#add-repo-dialog` | closed、open、验证错误、提交中 | `aria-labelledby/aria-describedby`；焦点约束；错误 `role="alert"` |
| 表单字段 | `.field input` | default、focus、invalid、disabled | 可见 label；错误用 `aria-describedby` 关联；`required` |
| Toast | `#toast` | hidden、show | `role="status" aria-live="polite"`；不抢焦点；重复消息可重播 |
| Fatal | `#fatal` | hidden、错误 | `role="alert"`；错误后焦点移到错误标题或提供跳转 |
| 评审席网格 | `.reviewer-grid` | 3 列、1 列 | 每个席位标题为 heading；命令可复制 |
| 主题切换 | `#theme` | dark/light | 目标：`aria-pressed` 或可读状态；当前只有 `aria-label` |

当前已具备的正确实现：跳转链接、`main tabindex="-1"`、全局
`:focus-visible`（`styles.css:1080`）、图标按钮 `aria-label`
（`index.html:34`、`53`、`63`）、抽屉/对话框 `aria-modal`、Esc 关闭与
打开后聚焦关闭按钮（`app.js:419`、`1435`）、表单错误 `role="alert"`
（`index.html:75`）、toast live region（`index.html:83`）。

### 4.2 Remote UI 组件

| 组件 | 当前构造 | 必须支持的状态 | 无障碍契约 |
|---|---|---|---|
| 站点头部 | `header.site`（`assets.py:66`） | 登录页无导航、内页有导航 | `header` + `nav aria-label`；品牌文本 |
| 导航链接 | `nav.links a` | default、hover、focus | 当前 focus 仅下划线；需 `:focus-visible` 轮廓 |
| 退出表单 | `form.logout` + CSRF hidden | 有 session、无 session | 按钮可键盘操作；不依赖颜色 |
| 页面标题 | `main > h1` | 每页一个 | 与 `<title>` 一致 |
| Facts | `.facts dl` | 有值、缺值 | `dt/dd`；租户/仓库/操作员始终可见 |
| 状态徽章 | `.badge.good/.bad/.neutral` | good/bad/neutral | 值文本必须自解释；颜色不唯一 |
| Evidence 列表 | `.evidence` | 有数据、空 | 链接可聚焦；digest `code`；空态文本 |
| 配置表 | `table.config` | 有数据、空 | `th scope="row"`；只读说明 |
| 只读说明 | `.muted` | 单态 | 明确“不改变配置/审批/证据” |
| 登录面板 | `.panel`、`a.button` | 登录、错误 | 单一主行动；OAuth 按钮有可读名称 |
| 错误页 | `.panel`、`.error-code` | 401/403/503/500/过期 | 错误码可读；返回登录链接；不泄露 token/path |
| 审计面板 | `.panel` + `config_table` | 有事件、空 | 事件顺序/时间/actor 可读；digest 可复制 |
| Publication 面板 | `.panel` + `badges` + `config_table` + `.reasons` | request/outcome/decision、空 | state/publisher/verdict 有文字 label；digest 可换行；原因使用 `ul/li` |

Remote UI 当前缺口：`<html lang="en">` 与中文优先目标不一致；无 skip link；
无显式 `:focus-visible`；无 `aria-current`；错误页没有把焦点移到错误标题。
这些是 [accessibility.md](accessibility.md) 中的修复项，不是现状优点。

### 4.3 产品状态模型

| 状态 | 本机文案 | Tone | 允许的主行动 | 数据前提 |
|---|---|---|---|---|
| `unconfigured` | 未接入 | skip | 开始接入 | 无 `change-harness.yaml` |
| `in_progress` | 接入中 | warn | 继续接入 | 配置存在但不完整 |
| `pending_verification` | 待验证 | warn | 运行保护检查 | 本地配置/App/root 存在，无有效快照 |
| `protected` | 已受保护 | ok | 查看保护详情 | 快照新鲜且全部通过（见 local-ui.md 第 2 节） |
| `attention` | 需处理 | danger | 修复问题 | 失败、过期或漂移 |
| `self-hosted` | 部署实例 | info | 查看证据（只读） | 部署树，不提供消费者接入 |

检查状态：`pass` → “通过”/ok，`fail` → “失败”/danger，`skip` → “未验证”/skip。
阶段/任务状态：done/doing/todo/blocked/needs_operator/pending_verification。
任何新状态必须先进入此表，再进入代码与测试；禁止 UI-only 状态。

Remote UI 状态：`authenticated`、`unauthenticated`、`tenant_denied`、
`store_unavailable`、`internal_error`、`expired_session`。每个错误页使用固定
文案与参考码，不渲染异常、token、state、code 或绝对路径（`web.py:2063`）。

## 5. Local / Remote 共享视觉语言

### 5.1 共享结构

两个界面必须共享同一信息骨架：

```text
Header（品牌 + 上下文 + 全局动作）
  └─ Context bar（仓库，或 tenant/repository/operator）
      └─ Page title + 一句解释
          ├─ 状态/结论（一个主行动）
          ├─ 证据摘要 / 配置摘要
          └─ 详情（本机用 drawer；Remote 用独立页或 panel）
```

Remote UI 的租户、仓库、操作员必须在每个认证后页面可见（`web.py:1576`），
与本机控制台的 repo switcher 承担同一“上下文永远可见”的职责。

### 5.2 当前差异与迁移映射

| 维度 | 本机控制台 | Remote UI | 目标 |
|---|---|---|---|
| Accent | 绿色 `#3ecf8e` | 蓝色 `#0b62d6` | 统一 `--ch-color-accent`（绿色品牌） |
| 字体 | Inter + CJK 回退 | `system-ui` | `--ch-font-sans` |
| 基准字号 | 15px | 浏览器默认 | 15px |
| 内容宽度 | 880px（header 1180px） | 60rem=960px | 880px（header 1180px） |
| 圆角 | 6/8px | 0.45/0.6rem | 6/8/12px token |
| 状态色 | ok/warn/danger/info/skip | good/bad/neutral | 五语义状态 + skip |
| 导航 | 顶部栏 + 区域导航 | 顶部站点导航 | 同骨架，密度可不同 |
| 语言 | 中文优先 | 英文 | 中文优先，i18n key 共享 |
| 焦点样式 | `:focus-visible` 2px accent | 仅链接下划线 | 统一 focus ring |
| 空态 | `.empty` 虚线容器 | `.empty` 斜体段落 | 统一空态组件 |

迁移顺序建议：先 token 别名（不改变视觉）→ 字体/宽度/圆角 → 状态色 →
组件样式 → Remote 文案 i18n。每一步都必须有截图与 axe 证据。

### 5.3 排版与内容层级

- 每页只有一个页面标题；区块标题按 h2 → h3 → h4 连续，不跳级。
- 首屏（above the fold）最多 5 个内容块：状态、解释、主行动、三条下一步、
  证据/配置摘要。不得把指标墙、完整表格、凭据放首屏。
- 技术标识符（`root`、`App`、`ch`、路径、`R0/C0`、repo ID、digest）保留
  英文与等宽字体；解释文本用用户语言。
- 状态词必须是完整短语（“配置有效”而不是“OK”），并区分
  “已配置/已验证/已受保护”。

## 6. 响应式断点

共享断点（以 CSS px 为准）：

| 名称 | 范围 | 布局行为 |
|---|---|---|
| `compact` | < 600px | 单列；顶部栏换行；repo switcher 全宽；抽屉全宽；表格横向滚动；按钮触控目标 ≥44px |
| `tablet` | 600–879px | 单列内容；顶部栏可换行；plan/reviewer 网格单列；区域导航可横向滚动 |
| `laptop` | 880–1179px | 主内容 880px；顶部栏 1180px；plan 网格 2 列；reviewer 3 列（空间足够时） |
| `desktop` | ≥ 1180px | 居中 880px 内容 + 1180px header；不引入常驻三栏 |

现有实现断点：`max-width: 880px` 将 reviewer 网格变为单列
（`styles.css:1047`）；`max-width: 860px` 顶部栏换行、repo switcher
全宽、plan 网格单列（`styles.css:1085`）；`max-width: 560px` 隐藏品牌字、
basis/evidence 摘要压缩、抽屉全宽（`styles.css:1118`）。目标保留这些
行为，但把 860/880 合并为一个 `laptop` 断点，并补齐 600px 触控规则。

规则：

- 页面不得产生非预期横向滚动；`320px` 宽、200% 缩放、400% 放大下仍可读。
- 表格允许在 `.table-wrap` 内横向滚动，但滚动容器必须可键盘聚焦并有
  可访问名称；不得让整页横向滚动。
- 顶部栏 sticky 时使用 `scroll-padding-top`，保证锚点/焦点不被遮挡。
- 抽屉在 `compact` 下全宽；在 `laptop+` 下最大 430px。
- Remote UI 的 facts/badges 使用 `auto-fit, minmax(12rem, 1fr)` 自适应
  （`assets.py:132`），目标与上述断点对齐，不引入第二套断点。
- 不采用常驻三栏、dashboard-first 指标墙或横向时间线。

## 7. 交互与状态规则

- **主行动唯一**：同一视口只有一个 `primary`；次级动作用 ghost/link。
- **Hover 不是唯一反馈**：所有 hover 效果必须有 focus-visible 等价物。
- **异步**：请求开始显示 loading 状态（按钮 `aria-busy`、页面 skeleton 或
  文本“正在读取…”）；失败显示 fatal/notice，并给出下一步；15s 超时
  （`app.js:262`）显示“本地服务没有及时响应”。
- **安全写**：脚手架必须 preview → 确认 token → write；预览抽屉显示
  “将写入/不会做/有效期”，确认失败不写入（`app.js:905`）。
- **交接**：终端命令块 + 复制 + “我已执行，重新检查”；不提供 root/App/
  secret 执行按钮。
- **空态**：标题 + 一句解释 + 一个主行动；无仓库时禁用 switcher 并显示
  “添加仓库”。
- **错误**：错误容器 `role="alert"`，文案不包含 secret/token/绝对路径；
  401 清理 sessionStorage 并提示重新运行 `ch ui`（`app.js:289`）。
- **主题**：跟随 `prefers-color-scheme`，允许显式切换并持久化到
  `localStorage`（`app.js:1479`）；切换后不丢失当前路由与焦点。
- **不做**：UI-only 业务状态、隐藏执行敏感动作、静默自动刷新、无确认的
  破坏性操作、仅颜色传达的状态。

## 8. 设计系统验收清单

- [ ] 所有新组件只使用 `--ch-*` 语义 token。
- [ ] Light/Dark 两套 token 均通过对比度基线。
- [ ] 每个组件在 default/hover/focus/active/disabled/loading/error 下有定义。
- [ ] 每个产品状态在组件与文案矩阵中有唯一映射。
- [ ] Local 与 Remote 共享字体、间距、圆角、状态色与焦点样式。
- [ ] `compact/tablet/laptop/desktop` 四个断点均有截图证据。
- [ ] 组件具备键盘路径、可访问名称与状态播报。
- [ ] 变更附 Playwright/axe/visual regression 证据；在工具未接入前标记 gap。

## 9. 明确非声明

- 本文不是 Remote UI 或 target service 的生产支持声明。
- 本文不表示设计已在运行实例上逐页验收；Playwright 与截图当前缺失。
- 本文不改变 policy/verify/permit/ledger 的裁决权，也不新增 UI 业务状态。
- Remote UI 仍是 experimental；发布冻结与非声明见
  [release-channels.md](../../operations/release-channels.md)。
