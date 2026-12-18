# Change Harness UI Testing

> 状态：测试计划（target）+ 当前差距审计，2026-12-10；当前状态更新于
> 2026-12-13。
> 范围：本机控制台、实验性 Remote UI、设计系统 token 与组件状态。
> 已提交的 Playwright + axe 套件位于 `tests/ui/`，由 `.github/workflows/ci.yml`
> 的 `ui-browser` job 运行（非必需检查）；视觉回归、真实 Remote 实例与可用性
> 测试仍未落地。

## 1. 当前事实与关键差距

### 1.1 已存在的测试

- `tests/integration/ui/test_ui_server.py`：静态 HTML/JS、bearer token、路由、
  四状态、setup、evidence、scaffold、多 repo/IDOR、无 secret/绝对路径、
  Host 校验、只读边界。
- `tests/integration/ui/test_ui_preview.py`、`tests/integration/ui/test_ui_r3.py`：
  预览与 R3 只读行为。
- `tests/unit/admission/test_protection.py`：状态派生、快照读写、过期、
  无 secret。
- `tests/e2e/`：当前是 Python 运行时/准入 E2E，不是浏览器 UI 测试。
- `tests/contract/docs`：文档契约检查。

这些 pytest 测试能证明 HTML/API 契约；DOM 交互、焦点顺序、颜色对比和 console
error 现由 `tests/ui/` 的 Playwright/axe 套件覆盖（见 §1.2），视觉回归与真实
Remote 实例仍未覆盖。

### 1.1.1 已取代的一次性核对

历史上的 local console 页面规格曾使用一次性 Playwright（Chromium headless）
smoke，仅用于截图/布局核对；该临时核对已被提交的 `tests/ui/` 套件取代。套件由
`package.json`/`package-lock.json` 固定 `@playwright/test` 1.66.0 与
`@axe-core/playwright` 4.14.1，并由 `ui-browser` CI job 运行。详见
[tests/ui/README.md](../../../tests/ui/README.md)。

### 1.2 缺失的工具（gap）

| 项目 | 现状 | 影响 |
|---|---|---|
| Playwright | `tests/ui/` 有 `package.json`、`package-lock.json`、`playwright.config.ts`、`specs/`、`production/`；`ci.yml` 的 `ui-browser` job 运行 `npm test` | 已提供浏览器级交互、响应式、axe 与 console 检查 |
| Playwright browsers | CI 每次安装 Chromium（`npx playwright install --with-deps chromium`）；浏览器未提交/未缓存 | 可在 CI 复现 Chromium 桌面视口，安装耗时增加 |
| 视觉回归 baseline | 无 | 无法阻断非预期视觉变化 |
| axe-core / `@axe-core/playwright` | `@axe-core/playwright` 4.14.1；`specs/accessibility.spec.ts` 与 production specs 对 serious/critical 阻断 | 已有自动化 WCAG 2.2 AA 门禁 |
| console error 断言 | `tests/ui/specs/console.spec.ts` 及 production fixture 的 console/pageerror 捕获 | 已有前端运行时错误检查 |
| 对比度 token 检查 | `tests/integration/ui/test_ui_a11y_static.py` 计算对比度并断言 `#6b746e`/`#fafaf8` >= 4.5；本地 token 已为 `#6b746e` | Light `--faint` 4.24:1 已修复 |
| 真实 Remote UI 实例 | 未提供 | Remote 视觉与无障碍只能标记 `unverified` |
| 可用性测试记录 | 无 | 无法证明任务完成率/理解度 |

**结论：Playwright + axe 已在 repo/CI，Chromium 桌面阻断集已落地；`ui-browser`
仍不是 required check。** 视觉回归 baseline、真实 Remote 实例、可用性测试和
WebKit/Firefox/完整视口矩阵仍是 gap；本文不把这些未落地项当作已覆盖。

## 2. 测试策略

测试金字塔：

```text
        人工可用性（每里程碑，5–8 人）
      ↑
浏览器 E2E + 视觉回归 + axe（每个 PR，目标）
    ↑
DOM/HTML 契约 + API 契约（现有 pytest）
  ↑
Token/文案/状态单元检查（pytest 或脚本）
```

原则：

- **状态优先**：测试按“产品状态 × 路由 × 视口 × 主题”组织，不按组件数量。
- **确定性**：固定 fixture、固定时间、固定 repo ID、屏蔽动态 digest/时间；
  禁止依赖真实网络、真实 GitHub token、真实 OAuth。
- **不伪造远程**：Remote UI 只在真实实例或注入 provider 的测试应用上跑；
  无实例时写 `unverified`，不生成假截图。
- **无障碍是门禁**：axe serious/critical 阻断；键盘/焦点/缩放为必测场景。
- **证据可追溯**：每个失败关联路由、状态、视口、浏览器、截图/trace。

## 3. 测试目录与工具（已落地）

以下结构是历史上的接入草案，已被提交的 `tests/ui/` 套件取代；实际布局见
[tests/ui/README.md](../../../tests/ui/README.md)：

```text
tests/ui/
  package.json / package-lock.json
  playwright.config.ts              # 原型，静态服务器
  playwright.production.config.ts   # 真实 Local/Remote，无静态服务器
  fixtures/                         # 临时 workspace、Python fixture、axe/console helpers
  specs/                            # 原型：overview/setup/evidence/mode/seats/console/accessibility
  production/                       # 真实 local-console、local-empty、remote-console
```

依赖已安装并固定：`@playwright/test` 1.66.0、`@axe-core/playwright` 4.14.1；
`npm ci` 使用提交的 `package-lock.json`。没有 `visual/` 目录或视觉 baseline。

启动方式：production specs 用 Python fixture 启动真实 `ch ui` 或 Remote UI
服务，绑定 `127.0.0.1`，注入临时 token 与 workspace；禁止使用真实用户目录或
真实凭据。测试结束后清理临时目录。

## 4. 视口、主题与浏览器矩阵

| 维度 | 取值 | 目的 |
|---|---|---|
| Desktop | 1440×900、1280×800 | 宽屏、laptop 断点 |
| Laptop edge | 880×900、860×900 | 断点边界（现有 860/880） |
| Tablet | 768×1024、600×900 | 单列重排 |
| Mobile | 390×844、320×568 | compact、触控、400% 重排 |
| DPR | 1、2 | 视觉回归清晰度 |
| Theme | dark、light、system | token 对比与截图 |
| Motion | no-preference、reduce | 动画归零 |
| Zoom | 100%、200%、400% | 1.4.4/1.4.10 |
| Browser | Chromium、WebKit、Firefox（目标） | 跨引擎；先 Chromium 阻断 |

最低阻断集：Chromium + 1280×800 + dark/light + 320px + reduced motion。
完整矩阵在 nightly 或发布前跑，避免每个 PR 过慢。

## 5. 路由与状态矩阵

### 5.1 本机控制台

| 路由 | 状态 | 必测 |
|---|---|---|
| `#/` / `#/r/<id>` | unconfigured、in_progress、pending_verification、protected、attention、self-hosted | 状态词、tone、主行动、三条下一步、保护依据 |
| `#/r/<id>/setup` | 四阶段展开/折叠、老仓库 reconcile、reviewer 卡、R3/adoption 只读 | 手风琴、命令复制、交接、锁定动作 |
| `#/r/<id>/evidence` | 三条摘要、空证据、裁决/就绪/信任抽屉 | 摘要进入详情、未验证标注 |
| `#/repos` | 空 workspace、单 repo、多 repo、失效路径 | 切换、prune/forget 确认、空态 |
| `#/help` | 静态 | 标题、链接、返回 |
| 抽屉 | 检查详情、证据详情、scaffold 预览 | 焦点、Esc、长内容滚动 |
| 对话框 | 添加仓库、校验错误、提交中 | label、错误播报、焦点返回 |
| fatal | 缺 token、401、网络超时、无法读取仓库 | 文案、恢复动作、无 secret/path |
| toast | 复制成功/失败、保存、切换 | live region、重复消息 |

### 5.2 Remote UI（仅实验性实例/注入 provider）

| 路由 | 状态 | 必测 |
|---|---|---|
| `/ui/login` | 未登录 | 单一 CTA、无导航、标题 |
| `/ui/login/start` | 重定向 | 不泄露 state；错误处理 |
| `/ui/callback` | 成功、失败、过期、绑定不匹配 | 固定错误页、无 token/code/path |
| `/ui/` | 有数据、空证据 | tenant/repo/operator、status、evidence |
| `/ui/config` | 有配置、空 | 只读说明、表格语义 |
| `/ui/evidence` | 有数据、空 | 链接、digest、空态、publication 摘要 |
| `/ui/publication` | 有 request/outcome/decision、空、request-only、pending/published/blocked | request state、publisher/check、evidence/permit digest、reasons、固定 readonly/无 authority |
| `/ui/api/publication` | 有数据、空、401/403/500/503 | allowlisted JSON、`authorizes_merge: false`、无 token/key/path |
| `/ui/audit` | 有事件、空 | 链顺序、时间、actor、digest |
| 401/403/503/500 | unauthenticated、tenant_denied、store_unavailable、internal_error | 文案、参考码、返回登录 |
| `/ui/logout` | 有/无 CSRF、跨站 Origin | 拒绝路径、固定错误 |

Remote 必须有可注入的 fake provider/ASGI app；不得在测试中调用真实
GitHub OAuth 或打开外网 socket。没有真实实例时，视觉截图与浏览器可达性
标记 `unverified`，不进入 baseline。

## 6. Playwright 场景清单

### 6.1 导航与状态

1. 打开带 token 的 URL，断言概览标题、仓库名、状态、主按钮、三条下一步。
2. 依次切换 `概览 → 接入 → 证据`，断言 `aria-current`、标题、URL、
   无 console error。
3. 切换仓库，断言 active repo、页面重载、无旧仓库残留。
4. 六种状态 fixture 分别断言状态文案、tone class、主行动、无“绿色误报”。
5. 空 workspace：switcher disabled、空态、添加仓库主行动。
6. 帮助页与返回；全部仓库页。

### 6.2 接入与安全写

1. 四阶段：当前阶段默认展开；点击折叠/展开；断言 `aria-expanded`。
2. 敏感任务只出现“复制命令/打开文档/我已执行，重新检查”，不出现执行按钮。
3. scaffold 预览：显示将写入/不会做/有效期；确认写入成功后 toast + 刷新。
4. 预览 token 缺失/失效：不写入，提示重新预览。
5. 复制命令：成功/失败路径，toast 播报，按钮文本恢复。

### 6.3 证据与抽屉

1. 三条摘要进入对应 section；返回不丢失状态。
2. 打开检查详情抽屉：焦点到关闭按钮、Tab 在抽屉内循环（目标）、Esc 关闭、
   焦点返回触发按钮。
3. 长内容抽屉可滚动；背景不可滚动。
4. 未验证 ledger 明确标注，不显示“已验证”。

### 6.4 表单

1. 添加仓库：空路径原生校验；错误显示 `role="alert"`；`aria-describedby`。
2. 提交中按钮 disabled + `aria-busy`；成功后进入新仓库概览。
3. 取消/遮罩/Esc 关闭并返回焦点。
4. 路径/owner 输入不进入 URL、日志或错误文本。

### 6.5 错误与安全

1. 缺 token：fatal 文案、无 API 调用、重跑 `ch ui` 指引。
2. 401：清理 sessionStorage、提示重新运行。
3. 15s 超时：显示“本地服务没有及时响应”。
4. 任意页面/错误/抽屉不出现 secret、token、绝对路径、私钥、passphrase。
5. Remote 错误页不出现 token、code、state、路径、异常栈。

### 6.6 键盘与焦点

1. 首个 Tab 是 skip link；Enter 后焦点到 `#main`。
2. 完整键盘路径：导航 → 主行动 → 抽屉 → 关闭 → 返回。
3. 模态打开时 Tab 不逃逸（目标）；Esc 可退出；关闭后焦点返回。
4. 所有 focus 可见；sticky 顶栏不遮挡焦点。
5. 主题切换保持焦点与路由；`aria-pressed`/名称正确（目标）。
6. 表格滚动容器可聚焦并用方向键滚动（目标）。

### 6.7 响应式与缩放

1. 320×568：无整页横向滚动；顶部栏换行；抽屉全宽。
2. 600/860/880 边界：plan/reviewer 网格、repo switcher 换行符合规范。
3. 200%/400%：文本不裁切、按钮不重叠、焦点环可见。
4. Light/Dark：状态色、边框、focus ring 可见。
5. reduced motion：`#view`/toast 无动画。

## 7. 视觉回归（Visual Regression）

### 7.1 截图集

每个“路由 × 关键状态 × 主题 × 视口”生成稳定截图：

- 概览：unconfigured、in_progress、pending_verification、protected、attention。
- 接入：当前阶段展开、老仓库 reconcile、命令块、预览抽屉。
- 证据：三条摘要、空证据、检查详情抽屉。
- 全部仓库：空、多 repo。
- 添加仓库：默认、校验错误、提交中。
- 错误：缺 token、401、超时 fatal。
- Remote（仅真实/注入实例）：login、dashboard、config、evidence、audit、
  401/403/503。

### 7.2 稳定性

- 固定 fixture 的时间、repo ID、digest、tenant/operator；UI 时间格式固定
  `zh-CN`，必要时注入固定时钟。
- 对动态区域使用 `mask`（时间、digest、随机 ID），但不要 mask 状态/CTA。
- 禁用光标闪烁与动画；`prefers-reduced-motion: reduce`。
- 字体固定：测试环境安装 Inter/Noto Sans CJK 或使用打包字体；否则不同
  机器截图会漂移。当前仓库没有字体资产，这是接入前需要解决的 gap。
- 阈值：像素差异 >0.1% 失败；抗锯齿差异用 `maxDiffPixelRatio` 控制，
  不允许用高阈值掩盖真实变化。
- baseline 存放于 `tests/ui/visual/__screenshots__/`，更新必须经过评审并
  附“为什么变化”的说明；禁止无审查 `--update-snapshots`。

### 7.3 视觉检查点

- 间距/圆角/字体是否使用 token；是否出现硬编码颜色。
- 状态色是否符合语义（绿≠配置完成）。
- 主按钮是否唯一且视觉最强。
- 对比度是否通过（截图不能替代 token 计算）。
- 移动端是否溢出、裁切、遮挡。

## 8. axe-core 无障碍测试

### 8.1 接入

使用 `@axe-core/playwright`：

```ts
const results = await new AxeBuilder({ page })
  .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
  .analyze();
expect(results.violations.filter(v => ["serious", "critical"].includes(v.impact))).toEqual([]);
```

### 8.2 覆盖

- 每个路由/状态/主题跑一次；抽屉/对话框打开后再跑一次。
- 重点规则：`color-contrast`、`html-has-lang`、`document-title`、
  `landmark-*`、`heading-order`、`label`、`aria-*`、
  `button-name`、`link-name`、`duplicate-id`、
  `scrollable-region-focusable`、`target-size`（如 axe 版本支持）。
- Light/Dark 分开；`color-contrast` 在背景图/渐变上可能误报，需要人工
  复核并记录豁免。
- axe 不能验证：焦点顺序、focus trap、屏幕阅读器语义、缩放重排、
  文案理解；这些由 Playwright 场景与人工测试覆盖。

### 8.3 豁免

豁免必须记录：规则、路由/组件、原因、owner、到期日、替代人工证据。
禁止永久全局禁用 `color-contrast` 或 `aria-*`。

## 9. 对比度与 token 测试

建议脚本读取 `design-system.md` 的 token 表或 CSS 变量，计算：

- 普通文本 4.5:1；大文本 3:1；非文本 3:1。
- Light/Dark 两套；Remote 迁移后单独跑。
- 输出失败组合与建议值；CI 阻断。

最低覆盖：`text/bg`、`text/surface`、`muted/bg`、`faint/bg`、
`accent/bg`、`on-accent/accent`、`ok/warn/danger/info` 对 `bg`、
`focus-ring/bg`、`border/surface`。

Light `--faint` 已是 `#6b746e`（对 `#fafaf8` 约 4.62:1），由
`tests/integration/ui/test_ui_a11y_static.py` 断言 >= 4.5；原型使用 `#667069`。
其余 token 组合仍建议纳入同一脚本。

## 10. 可用性测试

### 10.1 目标与对象

- 对象：仓库负责人/接入者（本机）；内部操作员/评审者（Remote 实验）。
- 每轮 5–8 人；中文母语；至少 2 人使用键盘/辅助技术。
- Remote UI 仅在实例可用时做内部测试；不作为生产可用性声明。

### 10.2 任务

1. 判断当前仓库是否“已受保护”，并说出依据。
2. 找到当前唯一需要做的下一步，并完成/交接。
3. 打开保护依据或证据详情，找到最近 canary 与 required check。
4. 在接入页完成一次安全的“预览并写入”或正确选择终端交接。
5. 从错误（缺 token/401/网络失败）恢复。
6. 在移动端完成仓库切换与查看证据。
7. Remote：登录、查看 dashboard/config/evidence/audit、从 403/过期恢复。

### 10.3 指标

- 任务成功率（完成/部分/失败）。
- 首次正确行动时间；总任务时间。
- 错误次数与类型（误点、误解状态、找不到下一步）。
- SEQ（Single Ease Question，1–7）。
- 无障碍观察：键盘路径、焦点丢失、屏幕阅读器播报问题。
- 引用原话，不记录敏感信息；不录屏含 token 的 URL。

### 10.4 判定

- 成功率 <80% 或关键任务出现“把未验证当已保护”即阻断发布说明。
- 任何参与者无法用键盘完成主流程，按 P0 处理。
- 结果写入测试报告；不修改实现或发布声明。

## 11. CI 接入（已实施，非必需检查）

`.github/workflows/ci.yml` 的 `ui-browser` job 已运行 Playwright：Node 24.13.1、
Python 3.12、`npm ci`、`npx playwright install --with-deps chromium`、`npm test`。
它启动真实 `ch ui` 与 Remote UI 的 loopback fixture，不涉及 release 或 publish
路径；该 job 故意不是 required check。

Nightly 目标仍未实施：WebKit/Firefox、完整视口矩阵、完整视觉 baseline、axe
全量、人工可用性记录与真实 Remote 实例。PR 的阻断证据目前来自 `ui-browser`
的非必需 job 与 pytest 契约测试；不得把未落地的矩阵或实例说成已覆盖。

## 12. 测试数据与安全

- 临时 workspace、临时 repo、临时 token；测试结束删除。
- 不读取真实 `~/.local/state`、真实 GitHub token、真实 App 私钥。
- fixture 中不出现真实 secret/path；用明显的假值并断言 UI 不渲染。
- 截图/trace 不得包含 token URL、secret、绝对路径；必要时在 fixture 阶段
  就脱敏。
- Remote 测试不打开外网 socket；OAuth/store 用 fake transport/provider。

## 13. 追溯矩阵（目标模板）

下表已对齐当前生产测试的主要入口；具体断言以 `tests/ui/production` 和 `tests/integration/ui` 为准。

| 需求 | 路由/组件 | 测试 | 证据 |
|---|---|---|---|
| 四状态正确显示 | `#/r/<id>` | `local-console.spec.ts` / `local-empty.spec.ts` | 截图 + 断言 |
| 主行动唯一 | 概览 hero | `local-console.spec.ts` / `local-empty.spec.ts` | 截图 + DOM |
| 手风琴语义 | 接入 phase | `local-console.spec.ts` / `config-repair.spec.ts` | axe + 键盘 |
| 抽屉焦点 | 检查详情 | `local-console.spec.ts` | trace + 人工 |
| 安全写预览 | scaffold drawer | `local-console.spec.ts` / `config-repair.spec.ts` | 截图 + API 断言 |
| 无 secret/path | 所有页面/错误 | `remote_ui_sanitization.py` / production text assertions | 文本断言 |
| 对比度 | tokens | `tests/contract/ui/test_design_tokens.py` + axe | 计算报告 |
| WCAG 2.2 AA | 全部 | `production/*.spec.ts` axe gate | axe JSON |
| Remote 错误页 | `/ui/*` | `remote-console.spec.ts` | 仅实例 |

## 14. 退出标准与 gap 登记

退出标准：

- [ ] Chromium 阻断集全绿：导航、四状态、setup、evidence、表单、键盘、
      320px、Light/Dark、reduced motion。
- [ ] 无 console error（允许清单需 owner/到期日）。
- [ ] axe serious/critical 为 0；豁免有记录。
- [ ] 视觉 baseline 经评审；动态区域已 mask。
- [ ] 对比度 token 全通过。
- [ ] 键盘-only 主流程通过；模态可退出且焦点返回。
- [ ] 可用性测试达到成功率阈值。
- [ ] Remote 仅在真实实例上验收，否则标记 `unverified`。

当前 gap 登记：

| Gap | 状态 | 解除条件 |
|---|---|---|
| Playwright 不在 repo/CI | closed | `tests/ui/` 与 `ui-browser` job 已落地（非必需检查） |
| 无视觉 baseline | open | 确定性 fixture + 字体 + 评审后的截图 |
| 无 axe-core | closed | `@axe-core/playwright` 4.14.1 + serious/critical 阻断 |
| 无浏览器矩阵 | open | Chromium 已落地，再扩 WebKit/Firefox |
| 无 Remote 实例 | open | 提供真实/可注入实例；否则保持 `unverified` |
| 无可用性记录 | open | 完成 5–8 人任务测试并归档 |
| Light `faint` 对比度 | closed | token 已改 `#6b746e` 并通过静态测试 |

## 15. 非声明

- Playwright 与 axe-core 已在 `tests/ui/` 及 `ui-browser` CI job 中存在并运行
  （该 job 非必需检查）；本文不表示视觉回归、真实 Remote 实例或可用性测试
  已经存在或通过。
- 不表示 Remote UI、target service 或 hosted 形态已生产可用。
- 不修改实现、workflow、release 文件或支持声明；CI 接入需单独评审。
- 测试不得伪造 Remote 截图，不得使用真实 secret/token，不得把“配置完成”
  当作“已受保护”。
