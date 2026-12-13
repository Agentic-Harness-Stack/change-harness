# Change Harness UI Accessibility

> 状态：WCAG 2.2 AA 目标规范与差距清单（target + audit），2026-12-10；
> 2026-12-13 按 `74b3f62` 的 UI v2 与浏览器测试基座刷新现状部分。
> 覆盖：本机控制台 `src/change_harness/local_ui/assets/` 与实验性 Remote UI
> `services/control-plane/src/control_plane/remote_ui/`。
> 本文不宣称已通过 WCAG 2.2 AA，也不宣称 Remote UI 已生产可用。

## 1. 结论摘要

本机控制台已经具备一批正确的无障碍基础：`lang="zh-CN"`、skip link、全局
`:focus-visible`、`main tabindex="-1"`、图标按钮 `aria-label`、抽屉/对话框
`aria-modal`、focus trap、背景 `inert`、Esc 关闭与关闭后焦点返回、手风琴
`aria-expanded`/`aria-controls`、区域导航 `aria-current`、主题切换
`aria-pressed`、表单错误 `role="alert"`、toast live region、
`prefers-reduced-motion` 归零、表格 `th scope`。这些是“已有实现”，不是
“已经验收”。

UI v2（#809/#810/#851/#870）已修复旧差距清单中的以下项，并由
`tests/integration/ui/test_ui_a11y_static.py` 回归覆盖：

- 抽屉/“添加仓库”对话框的 focus trap、背景 `inert` 与焦点返回；
- 四阶段手风琴的 `aria-expanded`/`aria-controls`；
- 区域导航的 `aria-current="page"`；
- Light 主题 `--faint` 的 AA 对比度（`#6b746e`）；
- 主题切换的 `aria-pressed` 与状态相关标签；
- Remote UI 的 skip link、`:focus-visible`、`aria-current` 与 `lang="zh-CN"`。

截至 `74b3f62` 仍存在的差距：

1. 路由切换与异步加载没有 live region 或标题焦点管理，页面内容变化可能
   不被播报。
2. 表格横向滚动容器 `.table-wrap` 不可键盘聚焦，也没有可访问名称。
3. Fatal 错误容器是 `role="alert"`，但焦点不会移到错误处。
4. Drawer 标题仍是 `<strong>`，不是 heading。
5. “添加仓库”的错误没有通过 `aria-describedby`/`aria-invalid` 关联输入。
6. Remote UI 错误页仍不移动焦点。
7. 浏览器级回归门禁存在（`tests/ui` 的 Playwright + axe-core），但
   `ui-browser` 不是 required check；详见 [testing.md](testing.md)。

## 2. 范围与假设

- 目标用户：仓库负责人/接入者（本机）；单租户、单节点实验部署的操作员/
  评审者（Remote）。
- 目标标准：WCAG 2.2 Level AA，桌面与移动浏览器；键盘、屏幕阅读器、
  200% 缩放、400% 放大、浅色/深色、reduced motion。
- 支持边界：本机控制台是当前产品界面；Remote UI 是 experimental，
  本文只规定其可达性目标，不声称生产支持。
- 未观测：没有运行中的 Remote UI 实例；本次未用真实屏幕阅读器做人工
  会话。浏览器测试基座已存在（`tests/ui`，Playwright + axe-core），本次
  未在本机运行完整套件。因此“现状”以 DOM/CSS 静态审计与静态回归测试为准，
  依赖真实浏览器/人工会话的行为项标记为待验证。

## 3. WCAG 2.2 AA 逐项要求

图例：**已具备** = 代码中有明确实现；**部分** = 有实现但存在缺口；
**目标** = 需要新增；**待验证** = 依赖浏览器/人工测试。

| SC | 要求 | 本机现状 | Remote 现状 | 行动 |
|---|---|---|---|---|
| 1.3.1 Info and Relationships | 结构、列表、表格、标签可由程序确定 | 部分：`ol/ul/dl/table`、`th scope`、手风琴 `aria-expanded`/`controls`、导航 `aria-current` 已有；`.table-wrap` 无名称，drawer 标题仍为 `<strong>` | 部分：`facts/badges` 用 `dl`、`config` 用 `th scope="row"`、导航有 `aria-current` | 补表格滚动区名称与 drawer heading；见 §5.1 |
| 1.3.2 Meaningful Sequence | DOM 顺序有意义 | 已具备：header → main → drawer/dialog；CSS 不改变阅读顺序 | 已具备 | 保持 |
| 1.4.3 Contrast (Minimum) | 普通文本 ≥4.5:1，大文本 ≥3:1 | 已具备：Light `--faint` `#6b746e` 通过 token 测试 | 部分：Remote 未逐对验证；迁移 token 后需重测 | 保持 token 测试 |
| 1.4.4 Resize Text | 200% 可读 | 待验证 | 待验证 | Playwright 200% |
| 1.4.10 Reflow | 320px 宽无需双向滚动 | 部分：表格在 `.table-wrap` 内滚动，但容器不可聚焦/无名称 | 待验证：`table.config` 无滚动包装 | 给滚动区 `tabindex/role/aria-label`；移动端验证 |
| 1.4.11 Non-text Contrast | UI 组件/图形 ≥3:1 | 部分：focus ring 与边框需逐项验证 | 部分：链接 focus 仅下划线 | 统一 focus ring |
| 1.4.12 Text Spacing | 行高/字距调整不裁切 | 待验证 | 待验证 | 注入间距样式测试 |
| 1.4.13 Content on Hover or Focus | 悬浮/聚焦内容可关闭、可 hover、持久 | 不适用：无自定义 tooltip | 不适用 | 不新增不可关闭 tooltip |
| 2.1.1 Keyboard | 所有功能可键盘完成 | 部分：原生控件可键盘；`.table-wrap` 不可聚焦 | 部分：链接/按钮可键盘；skip link 已有 | 补滚动区与焦点环 |
| 2.1.2 No Keyboard Trap | 焦点不被困住 | 已具备：focus trap、背景 `inert`、Esc 与关闭后焦点返回 | 部分：无模态 trap | 保持本地 trap；Remote 如新增模态需同样可退出 |
| 2.2.2 Pause, Stop, Hide | 自动更新可暂停/停止/隐藏 | 部分：toast 1.8s 自动消失；无暂停 | 部分：无自动移动内容 | toast 不承载唯一信息；提供持久错误 |
| 2.4.1 Bypass Blocks | 跳过重复内容 | 已具备：skip link → `#main` | 已具备：skip link → `#main` | 保持 |
| 2.4.3 Focus Order | 焦点顺序合理 | 部分：模态 trap 已有；路由后焦点不移动 | 部分 | 补路由焦点；见 §5.2 |
| 2.4.6 Headings and Labels | 标题/标签描述主题 | 已具备：h1 sr-only，页面 h2，区块 h3 | 已具备：每页 h1 | 保持层级连续 |
| 2.4.7 Focus Visible | 键盘焦点可见 | 已具备：`:focus-visible` 2px accent；`main` 例外 | 已具备：统一 `:focus-visible` | 保持 |
| 2.4.11 Focus Not Obscured (Minimum) | 焦点不被 sticky/overlay 完全遮挡 | 部分：sticky topbar；无 scroll-padding | 待验证 | `scroll-padding-top` |
| 2.5.7 Dragging Movements | 无必须拖拽的操作 | 已具备：无拖拽 | 已具备 | 保持 |
| 2.5.8 Target Size (Minimum) | 目标 ≥24×24 CSS px | 已具备（图标 34px；链接接近 24px）；44px 仅推荐 | 部分：文本链接未测 | 44px 仅作为移动/触控建议，不是 AA 缺口 |
| 3.2.6 Consistent Help | 帮助机制位置一致 | 已具备：侧栏“帮助与术语” | 目标：无帮助入口 | 统一位置或明确不提供 |
| 3.3.7 Redundant Entry | 不重复要求已输入信息 | 已具备：单表单流程 | 已具备：OAuth 不重复 | 保持 |
| 3.3.8 Accessible Authentication | 不要求认知测试/记忆密码 | 已具备：token 从 URL fragment 注入；无密码 | 已具备：GitHub OAuth；无 CAPTCHA | 保持，不添加认知挑战 |
| 4.1.2 Name, Role, Value | 控件名称/角色/状态可编程 | 部分：手风琴/主题切换状态已有；`.table-wrap` 仍缺名称 | 部分：导航已有当前项 | 补表格名称 |
| 4.1.3 Status Messages | 状态消息无需聚焦即可播报 | 部分：toast 有；路由/加载/错误不完整 | 部分：无 live region | 见 §5.3 |

补充：Remote UI 的 OAuth 登录满足 3.3.8 的“无密码/无认知测试”方向；
不得添加要求用户抄写 code、记忆 state 或识别图片的步骤。

## 4. 颜色、主题与对比度

### 4.1 语义色与文本

- 状态必须同时有文本、形状/圆点和颜色；现有 `.state-badge` 与
  `.badge` 都输出文本，符合“不只靠颜色”。
- 禁止用绿色表示“配置中”或“未验证”；绿色只用于 `ok`（保护已生效/
  通过/已验证）。
- Light `--faint` 当前为 `#6b746e`，已通过 token 对比度测试；`#717a74`
  是旧值，不应再作为当前缺口引用。若回退到 `#717a74`，只能用于
  ≥24px 或 ≥18.66px bold 的大文本，不得用于 `.task-detail` 12px。
- 边框、focus ring、选中态属于非文本对比要求（1.4.11）：focus ring
  与相邻背景至少 3:1；当前 accent 在深色背景约 9.72:1，满足。

### 4.2 主题

- 深色为默认品牌主题；Light 跟随 `prefers-color-scheme`，显式切换持久化
  到 `localStorage("ch_ui_theme")`（`app.js:3052,3069`）。
- 主题切换必须保持当前路由、滚动位置与焦点；不得触发整页重载。
- 本机 `color-scheme` 已声明（`index.html:6`）；Remote UI 使用
  `color-scheme: light dark`（`remote_ui/assets.py:27,58-60`），目标统一。
- 在 forced-colors/high contrast 模式下，不能依赖背景图或 `box-shadow`
  表达边界；保留 1px 实线边框与文本。

### 4.3 对比度验收

自动化按 token 计算所有“前景/背景”组合，至少覆盖：

```text
text / bg, text / surface, muted / bg, faint / bg,
accent / bg, on-accent / accent,
ok / bg, warn / bg, danger / bg, info / bg,
focus-ring / bg, focus-ring / surface,
border / surface, border-strong / surface
```

普通文本 ≥4.5:1；大文本 ≥3:1；图形/控件边界 ≥3:1。Light 与 Dark 分开
跑；Remote 迁移后单独跑。截图取色不是充分证据，以 token 计算 + axe
`color-contrast` + 人工抽查为准。

## 5. 键盘、焦点与屏幕阅读器

### 5.1 语义与名称

目标结构：

```text
header.topbar
  a.skip-link
  div.brand
  select#repo-switcher[aria-label]
  button#add-repo
  nav.area-nav[aria-label="仓库区域"]
    button[aria-current="page"]（概览/接入/证据）
main#main[tabindex="-1"]
  h1.sr-only
  section ... h2/h3
aside#drawer[role="dialog"][aria-modal="true"][aria-labelledby="drawer-title"]
  h2#drawer-title（当前是 strong，需升级为 heading）
div#add-repo-dialog[role="dialog"][aria-modal="true"][aria-labelledby][aria-describedby]
```

要求：

- 四阶段：`button.phase-head` 加 `aria-expanded="true|false"` 与
  `aria-controls="phase-body-<id>"`；body 用 `hidden` 或 `aria-hidden`
  与视觉折叠保持一致。
- 区域导航：当前项用 `aria-current="page"`，不能只靠 `.active` 下划线。
- 主题切换：使用 `aria-pressed="true|false"`，或动态 `aria-label`
  （如“切换到浅色主题/切换到深色主题”）；状态变化通过 live region 或
  按钮名称变化可感知。
- 抽屉标题使用 `h2`；抽屉内区块使用 `h3`，不要把 `<strong>` 当标题。
- 所有图标按钮只含图形时必须有 `aria-label`；装饰 SVG 使用
  `aria-hidden="true"` 与 `focusable="false"`（现有品牌 SVG 已如此）。
- 表格：`th scope="col"`（本机 `table()`），`th scope="row"`（Remote
  config table）；表格前提供 caption 或可访问名称。
- 状态徽章：文本必须自解释，如“未验证”“保护已生效”，不能只有“OK”。

### 5.2 焦点顺序与模态

本机键盘顺序（正常页面）：skip link → repo switcher → 添加仓库 → 全部仓库
→ 帮助 → 主题 → 刷新 → 区域导航 → 主内容控件。抽屉打开后：抽屉关闭 →
抽屉内容；对话框打开后：路径输入 → owner/name → 取消 → 添加（或标题关闭）。

必须实现（除标注“已实现”外仍为目标）：

1. **Skip link（已实现）**：第一个 Tab 可见；激活后焦点落到 `#main`。
2. **抽屉/对话框 focus trap（已实现）**：打开时保存
   `document.activeElement`，背景设为 `inert`，Tab/Shift+Tab 在模态内循环，
   Esc 关闭，关闭后焦点返回触发元素；见 `setShellInert`、`trapFocus` 与
   `state.lastFocus`（`app.js:700-745,2997-3011`），静态测试断言 trap/inert/restore。
3. **抽屉/对话框滚动锁定**：打开时阻止背景滚动，关闭时恢复；不能通过
   遮罩点击之外的路径让焦点落到背景。
4. **路由切换**：`hashchange` 后把焦点移到新页面主标题或 `#main`，并通过
   live region 播报页面名称；不要只在 `document.title` 更新。当前仍未实现
   （`app.js:2924-2995`）。
5. **Fatal 错误**：`role="alert"` 保持，但把焦点移到错误标题或将错误放在
   `main` 开头并聚焦；错误恢复动作（重新运行 `ch ui`）必须可键盘到达。
   当前 `setFatal` 只替换内容，不移动焦点（`app.js:419-423`）。
6. **Sticky 顶栏**：`scroll-padding-top` ≥ 顶栏高度；锚点/焦点滚动后不被
   遮挡（2.4.11）。
7. **无键盘陷阱（已实现）**：模态 trap 允许 Esc 退出；非模态区域不拦截 Tab。

### 5.3 状态播报

| 事件 | 容器 | 期望 |
|---|---|---|
| 异步路由开始 | 页面/按钮 | `aria-busy="true"` + 可见“正在读取…” |
| 路由完成 | `#view` 上方 live region | 播报“已进入<页面名>” |
| 保存/复制/切换成功 | `#toast` | `role="status" aria-live="polite"`，文本可理解 |
| 失败/权限/网络 | `#fatal` 或 `.notice-danger` | `role="alert"`，不抢焦点但可被读到 |
| 表单验证失败 | `#add-repo-error` | `role="alert"`，并用 `aria-describedby` 关联输入 |
| 加载中按钮 | `.btn[aria-busy]` | 禁用重复提交，保留可读名称 |
| 主题切换 | toast/按钮 | 播报“已切换到浅色/深色主题” |

注意：页面加载时静态出现的 `role="status"` 通知可能被一次性朗读，造成
噪音；静态说明用普通文本或 `role="note"`，只有动态变化使用 live region。
toast 1.8s 消失不应承载唯一错误信息；错误必须同时留在页面上。

### 5.4 屏幕阅读器行为

- Landmarks：`header`（顶部栏）、`nav[aria-label="仓库区域"]`、`main`、
  `aside[role="dialog"]`。隐藏的抽屉/对话框因 `hidden` 不进入可访问树。
- 标题层级：全局 `h1`（sr-only）→ 页面 `h2` → 区块 `h3` → 子块 `h4`；
  对话框 `h2`；不要把视觉大小当作层级。当前 drawer 标题仍是 `<strong>`
  （`index.html:120`），是待修复项。
- 列表：下一步是 `ol`，保护依据/证据摘要是 `ul/ol`，键值对是 `dl`；
  不要用一串 `div` 模拟列表。
- 命令块：`<code>` 内容可读；复制按钮名称为“复制”，复制后按钮文本变
  “已复制”并由 toast 播报；不要只改变图标。
- 表格：表头与单元格关联；横向滚动区域有 `role="region"`、
  `aria-label`、`tabindex="0"`，让键盘用户可滚动。
- 徽章：读文本，不读圆点；SVG 装饰不读。
- Remote：认证后页面必须朗读 tenant/repository/operator 上下文；错误页
  朗读固定错误与参考码，不朗读 token/state/code/路径。

## 6. 表单与认证

- 添加仓库：`本地路径` 为必填，`owner/name（可选）` 为可选；使用
  `<label>` 包裹输入（现有结构），错误用 `role="alert"` 并通过
  `aria-describedby` 关联；提交中按钮 `disabled` 且 `aria-busy="true"`，
  文本改为“正在添加…”；成功后焦点进入新页面标题。
- 不使用 placeholder 代替 label；现有 placeholder 仅作示例。
- 错误文案保留技术标识符，但不暴露绝对路径、token、secret、passphrase。
- Remote 登录：单一“Continue with GitHub”主行动；OAuth 失败页提供
  “Return to sign in”；不要求用户记忆/抄写 state 或 code（3.3.8）。
- 会话过期：401 页面明确“会话已过期，请重新登录”，并提供登录链接；
  不自动循环重试。
- 3.3.7：同一流程不重复要求已提供的路径/仓库信息；OAuth 不在 UI 重复
  输入凭据。

## 7. 缩放、重排与动效

- 200% 文本缩放：不裁切按钮文本、不重叠 badge、不丢失焦点环。
- 320px 宽 / 400% 放大：单列重排；表格只在容器内横向滚动；抽屉全宽；
  顶部栏换行不遮挡主内容。
- 文本间距覆盖（line-height 1.5、paragraph 2、letter-spacing .12em、
  word-spacing .16em）后仍可读。
- 动效：`#view` 160ms、toast 150ms；`prefers-reduced-motion: reduce`
  下全部 `animation/transition: none`（`styles.css:2215`）。不得新增
  自动播放、闪烁或无限循环动画。
- Toast 自动消失不构成“必须暂停”的内容，但错误/成功结果必须在页面
  持久可见或可再次获取。

## 8. Remote UI 专项

- 当前 Remote 页面声明 `lang="zh-CN"`，文案已中文化；保留的英文技术词
  按上下文可读处理。不得出现中文页面仍声明 `lang="en"`。
- skip link → `main` 与 `nav.links` 当前页 `aria-current="page"` 已实现。
- 统一 `:focus-visible` 已覆盖链接、退出按钮、OAuth 按钮与返回登录链接。
- 错误页焦点仍未移动；目标是把焦点移到 `h1` 或错误面板，`role="alert"`
  只用于动态错误，不要让整页静态错误重复播报。
- 配置表/审计表在窄屏使用可聚焦滚动容器或改为定义列表；不得让整页
  横向滚动。
- `.badge.good/.bad/.neutral` 的值文本必须自解释（如 `verified` 与
  `failed`），不能只靠红绿。
- Publication 页的 state/publisher/verdict badge 必须有文字 label；reasons 使用
  `ul/li`；长 SHA/digest 允许 `overflow-wrap:anywhere`；空态与错误页不得只靠颜色。
- CSP 已禁止脚本（`default-src 'none'`）；无障碍增强不得引入内联脚本，
  应通过服务端 HTML 属性与 CSS 完成。

## 9. 人工与自动化验证

### 9.1 自动化（已有基座，门禁未 required）

- axe-core：`tests/ui` 已使用 `@axe-core/playwright` 4.14.1，对原型与真实
  local/Remote 页面按 serious/critical 阻断。
- Playwright：`tests/ui` 覆盖原型与真实 local/Remote surface，包括 skip
  link、键盘导航、Escape 关闭模态与页面级 axe 检查。
- 对比度 token 脚本：`tests/integration/ui/test_ui_a11y_static.py` 已覆盖
  Light `--faint`；§4.3 的全组合矩阵仍是目标。
- 200%/400% 缩放、reduced motion、320px 重排与 live region 文本的浏览器
  断言仍是目标。
- HTML 契约测试：现有 `tests/integration/ui/test_ui_server.py` 已覆盖
  HTML/JS、路由、四状态、无 secret/绝对路径；继续保留。
- CI：`.github/workflows/ci.yml` 的 `ui-browser` 运行上述浏览器套件，但
  按设计不是 required check；浏览器回归会可见失败而不扩大 required 集合。

### 9.2 人工

- 键盘-only：完成“添加仓库 → 概览 → 接入 → 证据 → 打开抽屉 → 关闭”。
- 屏幕阅读器：NVDA/Firefox（Windows）、VoiceOver/Safari（macOS/iOS）
  各一轮；记录标题、地标、状态播报、模态焦点。
- 200%/400% 缩放与 320px：检查重排、裁切、焦点遮挡。
- Light/Dark/forced-colors：检查状态色、边框、focus ring。
- 真实 Remote UI 仅在实例可用时测试；否则标记 `unverified`，不伪造
  截图或结论。

## 10. 差距清单（按优先级）

| 优先级 | 差距 | 影响 SC | 修复方向 | 证据 |
|---|---|---|---|---|
| P1 | 路由/加载无播报、焦点不移动 | 2.4.3、4.1.3 | live region + 标题焦点 | `app.js:2924-2995` |
| P1 | 表格滚动容器不可聚焦/无名称 | 2.1.1、4.1.3 | `tabindex=0 role=region aria-label` | `app.js:389` |
| P2 | Fatal 错误不移动焦点 | 2.4.3 | 聚焦错误标题 | `app.js:419-423` |
| P2 | Drawer 标题是 `strong` 非 heading | 1.3.1 | 改 `h2` | `index.html:120` |
| P2 | 表单错误未关联输入 | 3.3.1、1.3.1 | `aria-describedby`/`aria-invalid` | `index.html:127-146` |
| P2 | Remote 错误页不移动焦点 | 2.4.3 | 聚焦 `h1` 或错误面板 | `remote_ui/assets.py:1417` |

## 11. 验收清单

- [ ] 所有 P0/P1 差距关闭或有带 owner/日期的豁免记录。
- [ ] axe-core 在 Light/Dark、桌面/移动、所有路由与状态无 serious/critical。
- [ ] 键盘-only 流程无陷阱、焦点可见、模态可退出、关闭后焦点返回。
- [ ] 屏幕阅读器能读标题层级、状态、错误、表格与 live 更新。
- [ ] 200%/400% 缩放与 320px 无内容丢失或横向整页滚动。
- [ ] Light/Dark/forced-colors 对比度通过。
- [ ] reduced motion 下无动画。
- [ ] Remote UI 仅在真实实例可观测时验收；否则标记 `unverified`。
- [ ] 不出现 token、secret、绝对路径、私钥、passphrase。

## 12. 非声明

- 本文不是 WCAG 2.2 AA 合规证书，也不是生产支持声明。
- 浏览器测试基座存在，但本页未记录一次完整的本地套件运行结果；未进行
  真实屏幕阅读器会话。依赖浏览器/人工会话的行为项仍待验证。
- `ui-browser` 不是 required check；门禁存在不等于合并被强制阻断。
- Remote UI 仍为 experimental；不得据此宣称 hosted、生产或多租户支持。
- 不改变裁决、证据、permit、ledger 的权威来源；无障碍修复不得引入
  UI-only 业务逻辑。
