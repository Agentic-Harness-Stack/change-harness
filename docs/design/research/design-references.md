# 设计参考：多仓库控制台与任务页

> Reference snapshot. External project facts may be stale; not a current-enforcement claim.


> 状态：参考研究；v1 实际采用顶部栏 + 单列 + 抽屉。
> 关系：这是 [Console information architecture](../history/console-ia.md) 的参考依据。
> 原则：**借鉴成熟产品的布局与交互模式，不复制视觉皮肤，不从零发明。**
> 参考是 pattern-level（列表-详情、检查器、项目切换、状态带），不是像素级仿制。

> 实现状态：v1 产品界面采用“顶部栏 + 单列 + 按需抽屉”，不使用常驻三栏；
> 本文的参考产品仍用于信息层级、列表-详情、状态带和项目切换，具体外壳以
> [Local console](../adoption/local-ui.md) 为准。

## 0. 结论

change-harness 控制台不是“仪表盘”，而是**一个持续存在的导航栏 + 一个工作对象 +
一个上下文检查器**。成熟产品里这对应三种稳定模式：

1. **三栏工作台（navigation / work / inspector）**：Linear、Sentry、VS Code、
   PagerDuty、Stripe DetailPage、Gmail 三栏。
2. **列表-详情（master-detail）**：Oracle Alta、Apple Split Views、Windows
   List/details、Android List-Detail；用于 Admissions、Portfolio、Trust 列表。
3. **项目/实体切换（project/entity switcher）**：Vercel 的 team/project、
   Backstage 的 catalog entity、GitHub 的 repo context；用于多仓库。

因此这里是参考模式/候选 shell；当前已实现的 v1 Local UI 单列 shell 是基线，以下不是固定实现承诺：

```text
┌──────────────┬──────────────────────────────────────┬─────────────────────┐
│ 左：导航      │ 中：当前工作对象                      │ 右：上下文/检查器    │
│ 目录/切换器   │ 列表或详情/当前步骤                   │ 证据/下一步/交接     │
│ 220–260px    │ 流式，max 1080（阅读 720）            │ 320–400px，可折叠    │
└──────────────┴──────────────────────────────────────┴─────────────────────┘
```

不是每个页面都三栏：Portfolio/Add repo 可以两栏或单栏；Admissions/Setup/Trust
适合三栏；Repo Home 是“两栏 + 状态带”。

## 1. 参考产品与可借鉴点

| 参考 | 来源 | 它证明了什么 | 借什么 | 不借什么 |
|---|---|---|---|---|
| **Linear** | [Linear redesign](https://linear.app/blog/how-we-redesigned-the-linear-ui)、[command menu](https://www.raphaelsalaja.com/work/command-menu)、[navigating](https://linear.app/enablement/guides/navigating-linear) | 左侧 220–230px 导航 + 列表 + 右侧详情/检查器；⌘K 命令菜单；高密度但低噪音 | 左侧导航的密度、⌘K、右栏上下文、键盘优先、低对比侧栏 | issue tracker 的领域模型；把一切做成“issue” |
| **Sentry Issue Details** | [docs](https://docs.sentry.io/product/issues/issue-details/)、[new UI](https://sentry.io/changelog/new-issue-details-ui-now-available) | 中间是 issue/event 主内容，右侧是 activity/context 可折叠 sidebar；信息层级 + progressive disclosure | 右栏放 evidence/activity/“what changed”；可折叠；主次分明 | 事件流/告警流的复杂度；把所有 tag 都塞进右栏 |
| **GitHub PR Overview** | [PR overview changelog](https://github.blog/changelog/2026-11-19-improvements-on-the-pull-request-overview-in-public-preview/)、[status checks](https://docs.github.com/en/pull-requests/reference/status-checks) | 顶部 merge readiness summary + checks；右侧 reviewers/development/actions；失败/可选检查分层 | **verdict band**（可否合并/缺什么）、checks 分组、右侧操作栏、readiness summary | GitHub 特有的 label/密度；把可选检查算成 blocked |
| **Vercel** | [project dashboard](https://vercel.com/docs/projects/project-dashboard)、[deployments](https://vercel.com/docs/deployments)、[navigation redesign](https://vercel.com/changelog/dashboard-navigation-redesign-rollout) | team/project switcher；项目下 deployments 列表；deployment inspector + checks；侧栏可折叠 | **workspace → repo → run/decision 的层级**；项目切换器；inspector 的 Status/Logs/Resources 分组；移动端底部栏 | 营销化的项目卡片；把所有东西做成 deployment |
| **Backstage Catalog** | [catalog](https://backstage.io/docs/features/software-catalog/)、[entity relations](https://backstage.io/docs/getting-started/viewing-entity-relationships/)、[catalog customization](https://backstage.io/docs/features/software-catalog/catalog-customization) | repo/component 是实体；实体页有 About/Relations/ownership；tabs 可分组 | **Repo as entity**：owner、relations、tabs；多仓库 catalog 的过滤器/所有权模型 | 插件 sprawl；把每个集成做成一级 tab |
| **Argo CD Application Details** | [design wiki](https://github.com/argoproj/argo-cd/wiki/Application-details-page-design)、[application details](https://oneuptime.com/blog/post/2026-02-26-argocd-view-application-details-ui/view)、[resource tree](https://oneuptime.com/blog/post/2026-02-26-argocd-resource-tree-view/view) | 顶部 header 同时显示 sync + health 两个独立状态；中间 resource tree；右侧详情；diff 先看后操作 | **两个独立状态维度**（决定 vs 证据/新鲜度）、顶部摘要、树/依赖视图、diff 预览 | Kubernetes 资源树的具体结构；把 sync 按钮直接放主界面 |
| **Stripe Dashboard / DetailPage** | [DetailPage](https://docs.stripe.com/stripe-apps/components/detailpage)、[full-page patterns](https://docs.stripe.com/stripe-apps/patterns/full-page-apps)、[dashboard basics](https://docs.stripe.com/dashboard/basics) | 左侧 job-based 导航；列表→详情；DetailPage 主列 + 次列；breadcrumbs；一个 primary action | **两列详情页**（主内容 + 右侧上下文）、breadcrumbs、动作位置、空状态 | 支付领域命名；把服务产品全塞进侧栏 |
| **PagerDuty Incident Details** | [incidents overview](https://docs.pagerduty.com/incident-management/incidents/overview)、[operations console](https://docs.pagerduty.com/ai-automation/aiops/operations-console) | 列表 → 事件详情；Timeline tab；右侧 side panel 放上下文； acknowledge/resolve 动作明确 | **事件/账本 timeline**、右侧上下文、明确的状态动作、可调宽 side panel | on-call 排班/升级策略；把“ack”做成无审计的按钮 |
| **VS Code** | [user interface](https://code.visualstudio.com/docs/editing/getting-started/userinterface)、[custom layout](https://code.visualstudio.com/docs/configure/custom-layout)、[UX guidelines](https://code.visualstudio.com/api/ux-guidelines) | Activity Bar + Primary Sidebar + Editor + Secondary Sidebar/Panel + Status Bar；布局可移动/折叠；命令面板 | **本地工具的 shell**：左 activity rail、可折叠 sidebar、中央工作区、右/下辅助面板、状态栏、⌘K | 编辑器/文件树的复杂度；把“面板”做成永久占位 |
| **三栏/列表-详情模式** | [Oracle Alta master-detail](https://www.oracle.com/webfolder/ux/middleware/alta/patterns/masterdetail.html)、[Apple Split Views](https://developer.apple.com/design/human-interface-guidelines/split-views)、[Windows list/details](https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/list-details)、[Android list-detail](https://developer.android.com/develop/adaptive-apps/guides/list-detail)、[Shadcn mail app](https://shadcnexamples.com/mail-app) | 列表 + 详情可同屏；窄屏堆叠；三栏只在额外导航列真正有价值时使用；选中态必须明确 | **Admissions 三栏**：左筛选/列表、中详情、右证据/许可/账本；窄屏折叠为列表→详情；URL 记录选中项 | 列表过窄、详情被挤压、移动端硬塞三栏、选中态不明显 |

## 2. 左栏：导航与持续上下文

**参考**：Linear 侧栏（220–230px，28px 行高）、VS Code Activity Bar + Primary
Sidebar、Vercel team/project switcher、Backstage catalog filters、Stripe
job-based navigation。

**职责**

- 全局：Workspace 名称、Repo switcher、`+ Add repo`、Find（⌘K）、Alerts、
  Help/Preferences。
- 仓库内：Overview / Admissions / Readiness / Trust / Setup；当前项高亮；
  阻塞 badge；可折叠。
- 过滤/视图：Admissions 的状态/风险/时间过滤；Trust 的凭据类型过滤。
- **不承担**：当前对象的详情、证据、操作（这些归中/右栏）。

**规格**

| 项 | 值 | 参考 |
|---|---|---|
| 宽度 | 220–260px 展开；56–64px 折叠 | Linear 220–230；VS Code activity rail |
| 行高 | 28–32px | Linear 28px |
| 层级 | 全局区 / 仓库区 / 过滤区；最多 3 层 | VS Code 3–5 views 上限 |
| 切换 | 点击或 ⌘K；不整页刷新 | Linear/Vercel |
| 状态 | 当前 repo、checkout、tier、health dot、alert count | Vercel project switcher |
| 多仓库 | 按 owner/repo 分组；多 checkout 展开 | Backstage entity/catalog |

**不借**：把所有集成做成左侧一级入口（Backstage 插件 sprawl）；侧栏比主内容更亮
（Linear 的设计教训是导航应后退）。

## 3. 中栏：当前工作对象

**参考**：Linear 列表+详情、Sentry issue event 主区、GitHub PR overview 的
readiness summary、Stripe DetailPage primary column、Argo CD application tree、
PagerDuty incident timeline。

**职责**

- Portfolio：repo 表格/卡片（owner、tier、health、last decision、alerts）。
- Repo Home：**verdict band**（当前状态/为什么/下一步），下面 key facts +
  recent decisions + checkout preview（明确标“本地”）。
- Admissions：decision list → decision detail；主区放 verdict、risk、reasons、
  evidence、permit、ledger 的**主叙事**。
- Setup：当前步骤/依赖图/plan diff；主区只放当前 step，不把所有 step 堆成
  stepper。
- Trust：凭据/App/root 的 inventory 或详情主列。
- Readiness：check 表 + coverage。
- 右栏放“证据/上下文/下一步”，中栏不要重复。

**规格**

- 内容 max 1080px；阅读型内容 720px；大表格可全宽。
- 一个页面一个 primary action；次行动进 overflow/右栏。
- 顶部 48–64px header：对象名、scope、状态、更新时间、refresh。
- 中栏顶部用 **verdict band**（96–120px）而不是巨型状态字；参考 GitHub
  merge readiness + Argo header 的两个独立状态。
- 空/错/部分数据：一个说明 + 一个 next action；不要空白卡片。

**中栏的“两个独立状态”**（借 Argo CD）：

| 维度 | 例子 | 不能混为 |
|---|---|---|
| 决定/生命周期 | ALLOW / REFUSE / ATTENTION / ENFORCE / SHADOW / DISABLED | 证据是否有效 |
| 证据/新鲜度 | VERIFIED / STALE / SKIP / INVALID / UNKNOWN | 决定本身 |

## 4. 右栏：上下文检查器

**参考**：Sentry Activities Sidebar（可折叠、活动/上下文）、Linear 右侧 issue
detail、Stripe DetailPage secondary column、PagerDuty side panel、VS Code
Secondary Sidebar/Panel。

**职责**

- 当前对象的元数据：repo/checkout、owner、branch、policy digest、App/
  installation、fingerprint、last verified。
- 证据/“未证明什么”：evidence digest、permit、ledger seq、coverage。
- **Next action**：唯一的 canonical next + 可复制命令 + 安全等级
  （只读/会写入/operator/破坏性）+ nonce/TTL。
- 终端 handoff 状态：waiting / consumed / expired / failed。
- 活动/时间线：最近决定、App 验证、凭据轮换、root 事件。
- **不承担**：全局导航、长列表、主叙事；不放 secret 值。

**规格**

- 320–400px；可折叠/可调宽；窄屏变成底部 sheet 或抽屉。
- 右栏第一屏必须能回答“下一步是什么”；命令块 + 影响说明。
- 右栏只显示当前选中对象的上下文；切换对象必须整体替换，不能残留上一个
  repo 的数据（跨 repo 泄漏是 IA/安全 bug）。
- 参考 Sentry 的 progressive disclosure：活动/上下文可折叠，不默认全展开。

## 5. 页面到三栏的映射

| 页面 | 左栏 | 中栏 | 右栏 |
|---|---|---|---|
| Portfolio | Workspace/owner 过滤、repo switcher | repo 表格/卡片、alerts、最近决定 | 选中 repo 摘要 + “打开”/“Add repo” |
| Add repo | 返回 workspace | 本地目录/校验/将读取什么 | 安全说明/不会写什么（可无右栏） |
| Repo Home | 仓库内导航 | verdict band + key facts + recent decisions + checkout preview | next action + coverage + “not proven” |
| Admissions | 过滤 + decision list | decision detail 主叙事 | evidence/permit/ledger/next handoff |
| Readiness | 仓库内导航 | checks 表 + coverage | 选中 check 的修复命令/最后验证 |
| Trust / Credentials | Trust 子导航/类型过滤 | credential/App/root inventory 或详情 | 指纹/最后验证/轮换 handoff |
| Setup | phase/依赖图 | 当前 step + plan diff + reconcile | 终端 handoff/命令/nonce/状态 |
| Incident | 仓库内导航 | incident timeline/影响 | freeze/revoke handoff + 当前状态 |
| Help | Help 目录 | 文档/术语/错误目录 | 上下文帮助（可选） |

## 6. 明确不借鉴的东西

| 反模式 | 来源教训 | 我们的替代 |
|---|---|---|
| Dashboard-first / card soup | 许多通用 SaaS 首页 | 一个 verdict band + key facts；表格优先 |
| 巨型状态字/渐变/发光 | 当前 v0 原型 | 签章台式 verdict band；emerald 只做仪表灯 |
| 嵌套卡片 | 通用 dashboard | 规则线 + 平铺 section；只给对象加边框 |
| 把 About 做成一级 tab | 当前 5-tab | About → Help utility |
| 把所有集成做成一级入口 | Backstage 插件 sprawl | 全局栏 4–5 个 utility，其余上下文 |
| 在浏览器里编辑 trust/secret | 通用 admin console | 只读元数据 + 终端 handoff |
| 全量实时刷新所有 repo | 通用监控 dashboard | 列表缓存摘要，detail 才 live；coverage/freshness |
| 移动端硬塞三栏 | 桌面布局直接缩 | 列表→详情堆叠；右栏改 bottom sheet |
| 一个“全局允许”聚合 | 监控 dashboard | 只给计数/覆盖/unknown；不跨 repo 合成 authority |

## 7. 布局实现建议

- CSS Grid：`grid-template-columns: 240px minmax(0, 1fr) 360px;`
  `grid-template-areas: "nav main inspector";`
- 断点：
  - ≥1280px：三栏。
  - 960–1279px：左栏可折叠，右栏可折叠；主区优先。
  - <960px：单栏；左栏抽屉；右栏底部 sheet；列表→详情堆叠（参考 Windows
    list/details 的 stacked 模式）。
- 选中项在 URL：`#/r/<repoKey>/admissions/<decisionId>`；刷新/新标签可恢复。
- 键盘：⌘K 全局；`j/k` 列表移动；`Enter` 打开；`Esc` 关闭右栏/抽屉。
- 右栏 handoff 命令必须带 repo scope、cwd、写入影响、nonce/TTL、状态。
- 不引入前端框架也能做：原生 CSS Grid + 事件委托；未来可替换渲染层。

## 8. 参考清单（可点击）

- Linear: https://linear.app/blog/how-we-redesigned-the-linear-ui
- Linear command menu: https://www.raphaelsalaja.com/work/command-menu
- Linear navigation: https://linear.app/enablement/guides/navigating-linear
- Sentry Issue Details: https://docs.sentry.io/product/issues/issue-details/
- Sentry new issue UI: https://sentry.io/changelog/new-issue-details-ui-now-available
- GitHub PR overview: https://github.blog/changelog/2026-11-19-improvements-on-the-pull-request-overview-in-public-preview/
- GitHub status checks: https://docs.github.com/en/pull-requests/reference/status-checks
- Vercel project dashboard: https://vercel.com/docs/projects/project-dashboard
- Vercel deployments: https://vercel.com/docs/deployments
- Vercel navigation redesign: https://vercel.com/changelog/dashboard-navigation-redesign-rollout
- Backstage catalog: https://backstage.io/docs/features/software-catalog/
- Backstage relations: https://backstage.io/docs/getting-started/viewing-entity-relationships/
- Backstage catalog customization: https://backstage.io/docs/features/software-catalog/catalog-customization
- Argo CD application details design: https://github.com/argoproj/argo-cd/wiki/Application-details-page-design
- Argo CD application details UI: https://oneuptime.com/blog/post/2026-02-26-argocd-view-application-details-ui/view
- Argo CD resource tree: https://oneuptime.com/blog/post/2026-02-26-argocd-resource-tree-view/view
- Stripe DetailPage: https://docs.stripe.com/stripe-apps/components/detailpage
- Stripe full-page patterns: https://docs.stripe.com/stripe-apps/patterns/full-page-apps
- PagerDuty incidents: https://docs.pagerduty.com/incident-management/incidents/overview
- PagerDuty Operations Console side panel: https://docs.pagerduty.com/ai-automation/aiops/operations-console
- VS Code UI: https://code.visualstudio.com/docs/editing/getting-started/userinterface
- VS Code layout: https://code.visualstudio.com/docs/configure/custom-layout
- VS Code UX guidelines: https://code.visualstudio.com/api/ux-guidelines
- Oracle Alta master-detail: https://www.oracle.com/webfolder/ux/middleware/alta/patterns/masterdetail.html
- Apple Split Views: https://developer.apple.com/design/human-interface-guidelines/split-views
- Windows list/details: https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/list-details
- Android list-detail: https://developer.android.com/develop/adaptive-apps/guides/list-detail
- Shadcn three-pane mail: https://shadcnexamples.com/mail-app
