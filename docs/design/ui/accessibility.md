# Change Harness UI Accessibility

> 状态：WCAG 2.2 AA 目标规范与差距清单（target + audit），2026-12-10。
> 覆盖：本机控制台 `src/change_harness/local_ui/assets/` 与实验性 Remote UI
> `services/control-plane/src/control_plane/remote_ui/`。
> 本文不宣称已通过 WCAG 2.2 AA，也不宣称 Remote UI 已生产可用。

## 1. 结论摘要

本机控制台已经具备一批正确的无障碍基础：`lang="zh-CN"`、skip link、全局
`:focus-visible`、`main tabindex="-1"`、图标按钮 `aria-label`、抽屉/对话框
`aria-modal` 与 Esc 关闭、表单错误 `role="alert"`、toast live region、
`prefers-reduced-motion` 归零、表格 `th scope`。这些是“已有实现”，不是
“已经验收”。

主要差距：

1. 抽屉和“添加仓库”对话框没有焦点约束（focus trap），背景也没有 `inert`；
   Tab 可以跑到模态之外，关闭前的焦点恢复只在“添加仓库”实现。
2. 四阶段手风琴使用 `<button>` 但没有 `aria-expanded`/`aria-controls`，
   屏幕阅读器无法获知展开状态。
3. 区域导航只用 `.active` class，没有 `aria-current`。
4. 路由切换与异步加载没有 live region 或标题焦点管理，页面内容变化可能
   不被播报。
5. Light 主题的 `--faint: #717a74` 在 `#fafaf8` 上约 4.24:1，低于普通
   文本 4.5:1；它被用于 12px 文本。
6. 主题切换按钮没有 `aria-pressed`，标签不随状态变化。
7. 表格横向滚动容器 `.table-wrap` 不可键盘聚焦，也没有可访问名称。
8. Fatal 错误容器是 `role="alert"`，但焦点不会移到错误处。
9. Remote UI 没有 skip link、没有显式 `:focus-visible`、没有
   `aria-current`；错误页不移动焦点。
10. 仓库/CI 没有 Playwright 或 axe-core，因此上述项没有浏览器级回归门禁；
    详见 [testing.md](testing.md)。

## 2. 范围与假设

- 目标用户：仓库负责人/接入者（本机）；单租户、单节点实验部署的操作员/
  评审者（Remote）。
- 目标标准：WCAG 2.2 Level AA，桌面与移动浏览器；键盘、屏幕阅读器、
  200% 缩放、400% 放大、浅色/深色、reduced motion。
- 支持边界：本机控制台是当前产品界面；Remote UI 是 experimental，
  本文只规定其可达性目标，不声称生产支持。
- 未观测：没有运行中的 Remote UI 实例；本次未用真实屏幕阅读器做人工
  会话；Playwright/axe 未安装。因此“现状”以 DOM/CSS 静态审计为准，
  所有浏览器行为项标记为待验证。

## 3. WCAG 2.2 AA 逐项要求

图例：**已具备** = 代码中有明确实现；**部分** = 有实现但存在缺口；
**目标** = 需要新增；**待验证** = 依赖浏览器/人工测试。

| SC | 要求 | 本机现状 | Remote 现状 | 行动 |
|---|---|---|---|---|
| 1.3.1 Info and Relationships | 结构、列表、表格、标签可由程序确定 | 部分：`ol/ul/dl/table`、`th scope` 已有；手风琴缺 `aria-expanded`；导航缺 `aria-current` | 部分：`facts/badges` 用 `dl`、`config` 用 `th scope="row"`；导航缺 `aria-current` | 补 ARIA 状态；见 §5.1 |
| 1.3.2 Meaningful Sequence | DOM 顺序有意义 | 已具备：header → main → drawer/dialog；CSS 不改变阅读顺序 | 已具备 | 保持 |
| 1.4.3 Contrast (Minimum) | 普通文本 ≥4.5:1，大文本 ≥3:1 | 部分：Light `--faint` 4.24:1 | 部分：Remote 未逐对验证；迁移 token 后需重测 | 改为 `#6b746e`；自动化 |
| 1.4.4 Resize Text | 200% 可读 | 待验证 | 待验证 | Playwright 200% |
| 1.4.10 Reflow | 320px 宽无需双向滚动 | 部分：表格在 `.table-wrap` 内滚动，但容器不可聚焦 | 待验证：`table.config` 无滚动包装 | 给滚动区 `tabindex/role/aria-label`；移动端验证 |
| 1.4.11 Non-text Contrast | UI 组件/图形 ≥3:1 | 部分：focus ring 与边框需逐项验证 | 部分：链接 focus 仅下划线 | 统一 focus ring |
| 1.4.12 Text Spacing | 行高/字距调整不裁切 | 待验证 | 待验证 | 注入间距样式测试 |
| 1.4.13 Content on Hover or Focus | 悬浮/聚焦内容可关闭、可 hover、持久 | 不适用：无自定义 tooltip | 不适用 | 不新增不可关闭 tooltip |
| 2.1.1 Keyboard | 所有功能可键盘完成 | 部分：原生控件可键盘；滚动表格不可聚焦 | 部分：链接/按钮可键盘；无 skip link | 补滚动区与焦点环 |
| 2.1.2 No Keyboard Trap | 焦点不被困住 | 部分：无 trap，因此不困住，但模态不完整 | 部分：无 trap | 实现可退出的模态 trap |
| 2.2.2 Pause, Stop, Hide | 自动更新可暂停/停止/隐藏 | 部分：toast 1.8s 自动消失；无暂停 | 部分：无自动移动内容 | toast 不承载唯一信息；提供持久错误 |
| 2.4.1 Bypass Blocks | 跳过重复内容 | 已具备：skip link → `#main` | 目标：无 skip link | 远程加 skip link |
| 2.4.3 Focus Order | 焦点顺序合理 | 部分：无模态 trap；路由后焦点不移动 | 部分 | 见 §5.2 |
| 2.4.6 Headings and Labels | 标题/标签描述主题 | 已具备：h1 sr-only，页面 h2，区块 h3 | 已具备：每页 h1 | 保持层级连续 |
| 2.4.7 Focus Visible | 键盘焦点可见 | 已具备：`:focus-visible` 2px accent；`main` 例外 | 部分：仅链接/退出按钮 hover/focus 下划线 | 远程补统一 focus ring |
| 2.4.11 Focus Not Obscured (Minimum) | 焦点不被 sticky/overlay 完全遮挡 | 部分：sticky topbar；无 scroll-padding | 待验证 | `scroll-padding-top` |
| 2.5.7 Dragging Movements | 无必须拖拽的操作 | 已具备：无拖拽 | 已具备 | 保持 |
| 2.5.8 Target Size (Minimum) | 目标 ≥24×24 CSS px | 已具备（图标 34px；链接接近 24px）；44px 仅推荐 | 部分：文本链接未测 | 移动端主操作 ≥44px |
| 3.2.6 Consistent Help | 帮助机制位置一致 | 已具备：header “帮助” | 目标：无帮助入口 | 统一位置或明确不提供 |
| 3.3.7 Redundant Entry | 不重复要求已输入信息 | 已具备：单表单流程 | 已具备：OAuth 不重复 | 保持 |
| 3.3.8 Accessible Authentication | 不要求认知测试/记忆密码 | 已具备：token 从 URL fragment 注入；无密码 | 已具备：GitHub OAuth；无 CAPTCHA | 保持，不添加认知挑战 |
| 4.1.2 Name, Role, Value | 控件名称/角色/状态可编程 | 部分：手风琴/主题切换缺状态 | 部分：导航缺当前项 | 补 ARIA |
| 4.1.3 Status Messages | 状态消息无需聚焦即可播报 | 部分：toast 有；路由/加载/错误不完整 | 部分：无 live region | 见 §5.3 |

补充：Remote UI 的 OAuth 登录满足 3.3.8 的“无密码/无认知测试”方向；
不得添加要求用户抄写 code、记忆 state 或识别图片的步骤。

## 4. 颜色、主题与对比度

### 4.1 语义色与文本

- 状态必须同时有文本、形状/圆点和颜色；现有 `.state-badge` 与
  `.badge` 都输出文本，符合“不只靠颜色”。
- 禁止用绿色表示“已配置”或“未验证”；绿色只用于 `ok`（已受保护/
  通过/已验证）。
- Light `--faint` 改为 `#6b746e`（4.62:1）；若保留 `#717a74`，只能用于
  ≥24px 或 ≥18.66px bold 的大文本，不得用于 `.task-detail` 12px。
- 边框、focus ring、选中态属于非文本对比要求（1.4.11）：focus ring
  与相邻背景至少 3:1；当前 accent 在深色背景约 9.72:1，满足。

### 4.2 主题

- 深色为默认品牌主题；Light 跟随 `prefers-color-scheme`，显式切换持久化
  到 `localStorage("ch_ui_theme")`（`app.js:1479`）。
- 主题切换必须保持当前路由、滚动位置与焦点；不得触发整页重载。
- `color-scheme: dark light` 已声明（`index.html:6`）；Remote UI 使用
  `color-scheme: light dark`（`assets.py:22`），目标统一。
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
- 状态徽章：文本必须自解释，如“未验证”“已受保护”，不能只有“OK”。

### 5.2 焦点顺序与模态

本机键盘顺序（正常页面）：skip link → repo switcher → 添加仓库 → 全部仓库
→ 帮助 → 主题 → 刷新 → 区域导航 → 主内容控件。抽屉打开后：抽屉关闭 →
抽屉内容；对话框打开后：路径输入 → owner/name → 取消 → 添加（或标题关闭）。

必须实现：

1. **Skip link**：第一个 Tab 可见；激活后焦点落到 `#main`，并让 `#main`
   的焦点可见（例如聚焦其中 h1 或显示 outline）。
2. **抽屉/对话框 focus trap**：打开时保存 `document.activeElement`；
   将背景设为 `inert`（或 `aria-hidden` + 禁止交互）；Tab/Shift+Tab 在
   模态内循环；Esc 关闭；关闭后焦点返回触发元素。当前 `openDrawer` 只
   聚焦关闭按钮（`app.js:419`），没有 trap；`openAddRepo` 保存并恢复焦点
   （`app.js:1429`、`1438`），但同样没有 trap。
3. **抽屉/对话框滚动锁定**：打开时阻止背景滚动，关闭时恢复；不能通过
   遮罩点击之外的路径让焦点落到背景。
4. **路由切换**：`hashchange` 后把焦点移到新页面主标题或 `#main`，并通过
   live region 播报页面名称；不要只在 `document.title` 更新。
5. **Fatal 错误**：`role="alert"` 保持，但把焦点移到错误标题或将错误放在
   `main` 开头并聚焦；错误恢复动作（重新运行 `ch ui`）必须可键盘到达。
6. **Sticky 顶栏**：`scroll-padding-top` ≥ 顶栏高度；锚点/焦点滚动后不被
   遮挡（2.4.11）。
7. **无键盘陷阱**：模态 trap 必须允许 Esc 退出；非模态区域不得拦截 Tab。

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
  对话框 `h2`；不要把视觉大小当作层级。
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
  下全部 `animation/transition: none`（`styles.css:1150`）。不得新增
  自动播放、闪烁或无限循环动画。
- Toast 自动消失不构成“必须暂停”的内容，但错误/成功结果必须在页面
  持久可见或可再次获取。

## 8. Remote UI 专项

- 当前 `<html lang="en">` 与全英文文案一致；若迁移为中文优先，必须把
  `lang` 改为 `zh-CN`，并对保留的英文技术词使用 `lang="en"` 包裹或确保
  上下文可读。不得出现中文页面仍声明 `lang="en"`。
- 加 skip link → `main`；给 `nav.links` 当前页加 `aria-current="page"`。
- 统一 focus-visible：链接、退出按钮、OAuth 按钮、返回登录链接。
- 错误页焦点移到 `h1` 或错误面板；`role="alert"` 只用于动态错误，不要
  让整页静态错误重复播报。
- 配置表/审计表在窄屏使用可聚焦滚动容器或改为定义列表；不得让整页
  横向滚动。
- `.badge.good/.bad/.neutral` 的值文本必须自解释（如 `verified` 与
  `failed`），不能只靠红绿。
- Publication 页的 state/publisher/verdict badge 必须有文字 label；reasons 使用
  `ul/li`；长 SHA/digest 允许 `overflow-wrap:anywhere`；空态与错误页不得只靠颜色。
- CSP 已禁止脚本（`default-src 'none'`）；无障碍增强不得引入内联脚本，
  应通过服务端 HTML 属性与 CSS 完成。

## 9. 人工与自动化验证

### 9.1 自动化（目标，当前缺失）

- axe-core：每页/每状态跑 `wcag2a`、`wcag2aa`、`wcag21aa`、`wcag22aa`；
  阻断 serious/critical；颜色对比在 Light/Dark 各跑一次。
- Playwright：键盘路径、焦点 trap、跳转链接、200%/400% 缩放、reduced
  motion、320px 重排、表格滚动、live region 文本。
- 对比度 token 脚本：对 §4.3 组合计算并阻断低于阈值。
- HTML 契约测试：现有 `tests/integration/ui/test_ui_server.py` 已覆盖
  HTML/JS、路由、四状态、无 secret/绝对路径；继续保留。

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
| P0 | 抽屉/对话框无 focus trap、背景非 inert | 2.1.2、2.4.3 | trap + inert + 返回焦点 | `app.js:419`、`1429` |
| P0 | Light `--faint` 对比度 4.24:1 | 1.4.3 | 改 `#6b746e` | `styles.css:10`、`44` |
| P1 | 手风琴无 `aria-expanded/controls` | 1.3.1、4.1.2 | 补 ARIA 与 `hidden` | `app.js:845` |
| P1 | 区域导航无 `aria-current` | 1.3.1、4.1.2 | 当前项标记 | `app.js:338` |
| P1 | 路由/加载无播报、焦点不移动 | 2.4.3、4.1.3 | live region + 标题焦点 | `app.js:1376` |
| P1 | 表格滚动容器不可聚焦/无名称 | 2.1.1、4.1.3 | `tabindex=0 role=region aria-label` | `styles.css:795` |
| P1 | 主题切换无状态 | 4.1.2 | `aria-pressed`/动态标签 | `index.html:34` |
| P2 | Fatal 错误不移动焦点 | 2.4.3 | 聚焦错误标题 | `app.js:249` |
| P2 | Drawer 标题是 `strong` 非 heading | 1.3.1 | 改 `h2` | `index.html:52` |
| P2 | 表单错误未关联输入 | 3.3.1、1.3.1 | `aria-describedby`/`aria-invalid` | `index.html:67` |
| P2 | Remote 无 skip link/focus-visible/aria-current | 2.4.1、2.4.7、1.3.1 | 统一 shell | `assets.py:334` |
| P2 | Remote 语言/i18n 分叉 | 3.1.1、3.1.2 | 统一 key + `lang` | `assets.py:359` |
| P3 | 目标尺寸 44px 未覆盖移动主操作 | 2.5.8（24px 已满足） | 移动端增大 | `styles.css:363` |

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
- 未运行 Playwright/axe-core 与真实屏幕阅读器会话；浏览器行为项待验证。
- Remote UI 仍为 experimental；不得据此宣称 hosted、生产或多租户支持。
- 不改变裁决、证据、permit、ledger 的权威来源；无障碍修复不得引入
  UI-only 业务逻辑。
