# Remote UI UX 规范（experimental / single-tenant / GitHub-only）

> 状态：experimental。Remote UI 是 **single-tenant、GitHub-only、single-instance** 的只读发布面，
> 不是 production、multi-tenant 或 HA 产品。它不能 sign、mint permit 或 merge。
> 本文是 UX 规范，不是实现完成声明。
>
> 证据状态：**visual unverified**。当前环境没有运行中的 Remote UI 实例，因此本文
> **没有截图**，也不从代码推断视觉质量。布局、响应式、对比度、焦点环等视觉结论必须
> 在真实 HTTPS 实例上用 Playwright 复核；本文只依据页面代码、样式表、路由测试和运维文档
> 描述可验证的结构与行为。
>
> 主要代码证据：`services/control-plane/src/control_plane/remote_ui/web.py`、
> `services/control-plane/src/control_plane/remote_ui/assets.py`、
> `services/control-plane/tests/test_control_plane_web.py`。
> 边界与部署证据：`docs/operations/control-plane-remote-ui.md`、
> `docs/design/control-plane/final-control-plane-service.md` §9。

## 1. 产品边界与非声明

- **single-tenant**：一次部署只绑定一个 `TenantBinding`（`tenant_id` + GitHub
  `provider` + `repo`）；没有 tenant switcher、cross-tenant admin 或 per-forge login。
- **GitHub-only**：登录、OAuth callback、operator/org/repo 绑定都按 GitHub 实现；
  GitLab/Gerrit 没有 Remote UI login。新增 forge 需要独立 adapter 与测试，不能靠文案假装支持。
- **read-only**：页面只读。唯一的状态变更入口是 `POST /ui/logout`（以及后端存在、
  但当前页面壳未暴露的 `/ui/logout/all`）。没有配置编辑、审批、签名、permit、merge 或
  evidence 写入按钮。
- **single-instance**：SQLite 是 single-writer read model；OAuth state 与 session 持久化在同一
  文件。没有 shared DB、Redis、PostgreSQL runtime 或跨 replica session revocation。
  因此 UI 不显示“高可用”“多副本”“生产可用”等状态。
- **不能从 UI 推断保护**：`reviewer_status`、`grant_status`、`verification_status` 是
  provider/store 提供的字段。绿色 badge 只表示该字段取到了 good vocabulary，不等于
  “已受保护”。当前 data contract 没有 protection snapshot 的新鲜度字段，所以本规范
  **禁止**仅凭这些 badge 显示“已受保护”。
- **不虚构远程截图**：没有 live instance 时，所有视觉观察标记 `unverified`，并在
  acceptance 中列为阻塞项，而不是用代码或草图冒充截图。

## 2. 页面清单与全局壳

### 2.1 路由清单

| Route | Method | 页面/行为 | Auth | 当前证据 |
|---|---|---|---|---|
| `/ui/login` | GET | Login landing；已有有效 session 时 303 到 `/ui/` | 匿名 | `web.py:1348` |
| `/ui/login/start` | GET | 签发 single-use OAuth state，303 到 GitHub | 匿名 + origin 检查 | `web.py:1367` |
| `/ui/callback` | GET | 校验 state、exchange、绑定 tenant、签发 session；成功 303 | OAuth callback | `web.py:1394` |
| `/ui/` | GET | Dashboard | session + tenant/operator/repo | `web.py:1533` |
| `/ui/config` | GET | Configuration（只读） | session + binding | `web.py:1605` |
| `/ui/evidence` | GET | Evidence（只读） | session + binding | `web.py:1667` |
| `/ui/publication` | GET | Publication（只读：请求/发布者/摘要/决策） | session + binding | 本次新增 |
| `/ui/api/publication` | GET | Publication JSON（只读，allowlisted） | session + binding | 本次新增 |
| `/ui/audit` | GET | Audit（只读，tenant-scoped） | session + binding | `web.py:1739` |
| `POST /ui/logout` | POST | CSRF + origin/referer 校验后退出 | session + CSRF | `web.py:1798` |
| `POST /ui/logout/all` | POST | 后端可撤销该 operator 的全部 session；当前壳无按钮 | session + CSRF | `web.py:1844` |
| `/ui/assets/app.css` | GET | 唯一样式表，`Cache-Control: public, max-age=300` | 匿名 | `web.py:1341` |

`/ui` 相关路由只在 `CHANGE_HARNESS_REMOTE_UI` 为真或注入 `RemoteUI` 时注册；
否则进程只有 `/healthz` 和 webhook 路由。UI disabled 时没有自定义的“未启用”页面，
直接 404；这属于 unsupported/target 状态，不是可设计的页面。

### 2.2 全局壳（当前实现）

```text
header.site
  └─ .bar: “Change Harness Remote UI” + nav.links（Dashboard / Configuration /
     Evidence / Publication / Sign out）
main（max-width: 60rem，单列）
  └─ h1 + optional subtitle + page body
```

- **当前没有** footer、status strip、右侧 drawer、常驻三栏或全局搜索。
- `nav.links` 只在 `nav=True` 的业务页渲染；login 与 error 页没有业务导航。
- Audit 当前不是顶部 nav 项；Dashboard/Config/Evidence 正文里有一个
  “View audit log” 链接，Audit 页没有反向的主 CTA。
- 顶部 “Sign out” 是 `form.logout` + 透明按钮，视觉上弱于正文主行动；它不是主 action。
- 字体使用 `system-ui`；颜色支持 `prefers-color-scheme: light dark`；没有 JavaScript。

### 2.3 全局状态语义

| 术语 | 含义 | UI 允许的表达 | 禁止 |
|---|---|---|---|
| configured | 有配置/数据，但没有验证证据 | “已配置”或 neutral badge | 绿色“已受保护” |
| verified | `verification_status` 为 verified 且有对应 evidence | “已验证”，并链接到 Evidence | 把 verified 写成 protected |
| protected | 需要新鲜 protection snapshot + evidence + required checks | 当前 contract 不足以表达；不得显示 | 用 reviewer/grant/verification badge 拼出 protected |
| blocked | 字段为 blocked/denied/failed/expired 等 bad vocabulary | bad badge + 解释 + 查看证据 | 只靠红色不写文字 |
| expired | OAuth state、session 或 evidence 过期 | 明确写“已过期/重新登录” | 把 expired 伪装成网络错误 |
| permission denied | tenant/operator/repo 不匹配 | “未授权” + 返回登录 | 提供 tenant 切换或“申请跨租户权限” |
| store unavailable | store 读失败/closed | 503 固定页 | 显示数据库路径、文件名或堆栈 |
| target/unsupported | UI 未启用、非 GitHub forge、未实现能力 | 不渲染页面或明确“不支持” | 用 multi-tenant/HA/production 文案包装 |

### 2.4 全局安全基线（所有页面适用）

- **S1 Cookie**：`__Host-ch_session`、`__Host-ch_oauth_state`；`Secure`、`HttpOnly`、
  `SameSite=Lax`、`Path=/`。HTTP 下 login 不工作，不提供降级。
- **S2 不泄露**：响应体、错误页、redirect URL、audit 中不得出现 client secret、
  session secret、state secret、authorization code、session token、CSRF token、绝对路径。
  authorize URL 携带 OAuth `state` 是协议要求，属于唯一例外；正文不渲染它。
- **S3 OAuth state**：single-use、TTL（默认 600s）、与 `__Host-ch_oauth_state` cookie
  双绑定；callback 校验 state cookie 与 state token 一致；失败清除 state cookie。
- **S4 Session**：HMAC session；绑定 tenant/operator/repo；idle 与 absolute expiry
  （默认 1800s / 3600s，可配置）；server-side revocation；logout 需要 session-derived CSRF。
- **S5 Origin/CSRF**：`POST /ui/logout`、`/ui/logout/all` 需要允许的 `Origin` 或
  `Referer`；缺省或跨站返回固定 `origin_rejected`。CSRF 可来自 header、JSON 或 HTML form。
- **S6 Headers**：`Cache-Control: no-store`、`Pragma: no-cache`、`nosniff`、
  `X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、HSTS、COOP/CORP `same-origin`、
  restrictive `Permissions-Policy`；CSP 为 `default-src 'none'`、`script-src 'none'`、
  `style-src 'self'`、`img-src 'self'`、`connect-src 'none'`、`frame-ancestors 'none'`、
  `base-uri 'none'`、`form-action 'self'`。
- **S7 渲染安全**：所有动态文本 HTML-escaped；href 只接受 `http(s)` 或 app-local `/ui/`；
  path-like 值显示 `[redacted]`；key 名含 `secret/token/password/credential/private_key/
  authorization/cookie` 的配置行不渲染；外部 evidence link 加 `rel="noreferrer noopener"`。
- **S8 只读**：没有 sign、permit、approve、merge、config write、evidence write 路由或按钮。
- **S9 单租户**：`?tenant=`、`?repo=` 等查询参数若与 binding 不一致返回 403；
  没有 tenant/repo 切换控件。
- **S10 Audit**：配置 audit backend（如 `CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG` 的
  hash-chained `AuditLog`）时，login/logout 写 audit；login audit 失败 fail closed。
  audit 页 tenant-scoped、只读，不显示数据库路径或 object URI。

### 2.5 全局响应式基线

| 断点 | 目标行为 | 当前代码证据 |
|---|---|---|
| Desktop ≥1024px | `main` 最大 60rem；单列；facts/badges 自适应 2–3 列 | `assets.py` `max-width: 60rem`、`minmax(12rem, 1fr)` |
| Tablet 640–1023px | 仍单列；facts/badges 1–2 列；header nav 可换行 | flex-wrap 存在；无显式断点 |
| Mobile <640px | 单列；header 换行；facts/badges 1 列；config table 应堆叠；长 digest 换行 | 无 media query；仅 `overflow-wrap:anywhere`；**visual unverified** |

当前样式表没有桌面/平板/手机断点（只有 light/dark color scheme）；因此移动端表格是否
可读是未验证项。验收时不能把“代码里能换行”当作“移动端可用”。

### 2.6 全局可访问性基线（WCAG 2.2 AA target）

- **A1 Language**：当前 `<html lang="en">`；若采用中文文案，必须改为 `lang="zh-CN"`，
  技术标识符（route、header、字段名）保持英文。当前中文化未实现。
- **A2 Landmarks**：`header`、`main`、`nav aria-label="Remote UI"` 已存在；目标补 skip link。
- **A3 Keyboard/focus**：所有链接/按钮可 Tab 到达；当前 hover/focus 只加下划线，目标提供
  清晰 focus indicator（至少 3:1 对比）。
- **A4 Contrast**：正文、muted、badge 文本、链接达到 AA；badge 不得只靠颜色表达状态，
  必须有文字 label。
- **A5 Tables/lists**：config 使用 `<th scope="row">`；目标补 `caption`。audit 每个事件是
  独立表格/区块，目标补可访问名称。evidence 使用列表语义。
- **A6 Links**：evidence link 文本要有描述性；外部链接 rel 已设置；避免“click here”。
- **A7 Errors**：错误页用 `h1` + 纯文本原因 + `Reference:`；整页加载后焦点应落在 `h1`。
  当前无 JS/live region；若未来做局部刷新，必须加 `aria-live`。
- **A8 Motion/zoom**：当前无动画；新增动画必须尊重 `prefers-reduced-motion`。
  200% zoom / 320 CSS px 下不得出现横向滚动（config table 是主要风险）。

## 3. `/ui/login` — Login landing

### Purpose

回答“我如何以绑定的 GitHub 身份进入这个 single-tenant 控制面，并查看只读状态？”
这是入口页，不是产品介绍页；不展示 metrics、tenant 列表或配置细节。

### Entry / exit

- Entry：匿名访问 `/ui/login`；或从任何 `unauthenticated` 错误页的 “Return to sign in”。
- Exit：主 CTA → `/ui/login/start` → GitHub authorize → `/ui/callback` → `/ui/`。
- 已有有效 session（且 tenant/operator/repo 匹配）时，`/ui/login` 直接 303 到 `/ui/`，
  不显示登录页。
- 已有 session 但 tenant 不匹配或已失效时，当前实现按匿名处理并显示登录页；
  不渲染“切换 tenant”。

### Layout zones

- **Top bar**：全局 `header.site`，品牌 “Change Harness Remote UI”；login 页无 nav。
- **Primary panel**：`main > h1`（Sign in）+ subtitle（Single-tenant control plane）+
  `.panel`（说明 + CTA）。max-width 60rem；实际内容短，目标可将 panel 收窄到 28rem。
- **Status strip / secondary panel / drawer / footer**：无。login 页保持最小。

### Above-the-fold content priority

1. 产品身份：“Change Harness Remote UI”。
2. 页面标题“登录”与 single-tenant 说明。
3. 一句登录目的（GitHub、只读状态/配置/证据）。
4. 唯一主按钮“使用 GitHub 继续”。
5. 目标补充一句 GitHub-only + 已绑定 operator/repo 的边界说明（当前缺失）。

### Primary action

- **唯一主 action**：“使用 GitHub 继续” → `/ui/login/start`。
- 没有次要按钮；“Sign out” 不在匿名 login 页出现。
- Handoff：登录与授权在 GitHub 完成；UI 不接收 GitHub token，不提供本地执行入口。

### States

| 状态 | 触发 | 页面表现 | 恢复 |
|---|---|---|---|
| loading | 整页请求 | 浏览器加载态；无 app spinner | — |
| anonymous | 无 session cookie | 正常 login panel | CTA |
| authenticated | 有效且绑定的 session | 303 → `/ui/`，无页面 | 无 |
| stale/invalid session | cookie 无效/过期 | 静默回到 login panel | 重新登录 |
| tenant/repo mismatch session | `authorize_session` 失败 | 静默回到 login panel | 重新登录；无切换 |
| origin rejected | `/ui/login/start` 跨站或 Origin 不允许 | 403 `origin_rejected` error page | 从同源页面重试 |
| login start unavailable | 生成 state/authorize URL 失败 | 500 `login_unavailable` | 返回登录重试 |
| network error | GitHub 不可达/客户端断网 | 浏览器级错误或 GitHub 错误；无 app 内 loading | 重试 |
| unsupported | `CHANGE_HARNESS_REMOTE_UI` false | 路由 404；无页面 | 由部署者启用 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前代码 en（evidence） |
|---|---|---|
| 标题 | 登录 | `Sign in` |
| 副标题 | 单租户控制面 | `Single-tenant control plane` |
| 解释 | 使用 GitHub 登录，查看此部署的控制面状态、配置和证据。 | “Sign in with GitHub to view this deployment's control-plane status, configuration, and evidence.” |
| 边界说明 | 仅限已绑定的 GitHub 仓库和 operator；此页面不授予审批、签名或合并权限。 | 当前无此句（gap） |
| 主 CTA | 使用 GitHub 继续 | `Continue with GitHub` |
| 下一步（3 条） | 1）使用 GitHub 授权；2）返回此部署；3）查看概览。 | 当前无 next-step 列表 |
| 错误恢复 | 返回登录；检查 callback URL 与 HTTPS origin 后重试。 | 错误页只提供 `Return to sign in` |

完整字符串与 key 见 [content-remote.md](content-remote.md)。

### Data contract

- Route：`GET /ui/login`；不消费业务数据。
- 可选 query：`tenant`；若存在，必须等于 binding，否则按匿名处理。
- Cookie：读取 `__Host-ch_session` 判断是否已登录。
- 退出：`GET /ui/login/start` 生成 `LoginStart.authorize_url`、`state`、
  `state_ttl_seconds`；设置 `__Host-ch_oauth_state`，不渲染 state 到正文。
- 不渲染 tenant/repo/operator/status/evidence；不接收或显示 GitHub token。

### Security constraints

- S1/S2/S3/S6：state cookie 的 `Secure/HttpOnly/SameSite=Lax/Path=/` 与 no-store 必须保持。
- `/ui/login/start` 必须做 origin 检查；跨站返回 `origin_rejected`，不跟随跳转。
- 登录页不得显示 OAuth client secret、state secret、session secret、code 或绝对路径。
- 只有 GitHub OAuth；不提供“使用 GitLab/Gerrit 登录”或“选择 tenant”的控件。

### Responsive

- Desktop/tablet：单列 panel，主 CTA 与说明同宽；max 60rem。
- Mobile <640px：header 品牌与 nav 均可换行；panel 占满可用宽度；CTA 不应溢出。
- 当前没有针对 login panel 的窄宽度规则；**visual unverified**。

### Accessibility

- `h1` 为“登录”；CTA 是 `<a class="button">`，accessible name 为“使用 GitHub 继续”。
- 键盘顺序：品牌 → 标题/说明 → CTA；无 nav 干扰。
- 若增加边界说明，使用普通段落，不放在 placeholder 或 tooltip 中。
- 目标 `lang="zh-CN"`；当前 `lang="en"` 与英文文案一致，但中文化尚未实现。

### Acceptance

- 代码测试：`LoginRouteTests.test_login_landing_renders_a_sign_in_link`、
  `test_authenticated_login_redirects_to_the_dashboard`、
  `test_login_start_redirects_with_state_and_secure_state_cookie`、
  `test_login_start_rejects_a_cross_origin_request`、
  `test_security_headers_cover_csp_transport_and_isolation`。
- Playwright（待 live instance）：1280×800、768×1024、390×844；anonymous、
  authenticated redirect、origin rejected；无 console error；CTA 键盘可达。
- 视觉验收：**unverified**（无 live instance，无截图）。

## 4. `/ui/callback` — OAuth callback

### Purpose

回答“GitHub 授权返回后，这个浏览器能否安全地换成绑定 tenant 的 session？”
成功时没有可见页面，只有 303 跳转；失败时显示固定错误页。

### Entry / exit

- Entry：GitHub redirect 到 `GET /ui/callback?code=...&state=...`（或 `?error=...`）。
- Success exit：303 → `/ui/`，设置 `__Host-ch_session`，清除 state cookie。
- Failure exit：固定 HTML 错误页（无 nav）+ “Return to sign in”；清除 state cookie。

### Layout zones

- Success：无页面（空 body 的 303 response）。
- Failure：全局 header + `main > h1`（错误标题）+ `.panel`（message、`Reference: code`、
  “Return to sign in”）；无 nav、status strip、drawer、footer。
- max-width 60rem；错误页保持最小。

### Above-the-fold content priority

1. 错误标题（如“登录已过期”）。
2. 一句非技术原因（发生了什么）。
3. 恢复动作“返回登录”。
4. `Reference: code`（支持用，弱化显示）。
5. 不显示 code/state/token/secret/堆栈。

### Primary action

- Success：无用户 action；系统 303。
- Failure：**唯一主 action**“返回登录” → `/ui/login`。
- Handoff：OAuth App callback、HTTPS origin、GitHub 授权由部署者/用户在 GitHub 侧处理；
  UI 不提供“重试 exchange”按钮或调试细节。

### States

| 状态 | 触发 | HTTP/code | 表现 |
|---|---|---|---|
| loading | 从 GitHub 返回、整页请求中 | — | 无 app loading；成功时 303 |
| success | state/cookie 匹配，exchange 与 binding 成功 | 303 → `/ui/` | 设置 session，清除 state |
| OAuth denied | query 有 `error` | 400 `oauth_denied` | “登录未完成” |
| state missing/mismatch | 无 state cookie 或 cookie ≠ state | 400 `state_mismatch` | “登录被拒绝” |
| state expired | single-use state 超时 | 400 `state_expired` | “登录已过期” |
| state replayed | state 已消费 | 400 `state_replayed` | “登录已使用” |
| callback invalid | callback/code/state 形状无效 | 400 `callback_invalid` | “登录被拒绝” |
| exchange failed | 网络/transport/exchange 失败或未配置 | 502 `exchange_failed` | “登录失败” |
| identity invalid | 缺少/非法 operator identity | 502 `identity_invalid` | “登录失败” |
| tenant/operator/repo/provider mismatch | identity 与 binding 不一致 | 403 `tenant_denied` | “未授权” |
| session unavailable | 无法签发/持久化 session | 500 `session_unavailable` | “登录失败” |
| audit unavailable | login audit 写入失败 | 500 `audit_unavailable` | “登录失败”，不设 session |
| origin rejected | Origin 存在但不允许 | 403 `origin_rejected` | “请求被拒绝” |
| network error | GitHub/transport 不可达 | 502 `exchange_failed` 或浏览器级 | “登录失败”/浏览器错误 |
| internal error | 未分类异常 | 500 `internal_error` | “登录失败” |

### Copy matrix

| 状态 | 目标标题 | 目标解释 | 主 CTA | 恢复/下一步 |
|---|---|---|---|---|
| success | —（无页面） | — | — | 303 到概览 |
| `oauth_denied` | 登录未完成 | OAuth 登录未完成。 | 返回登录 | 重新授权；检查 GitHub 授权页 |
| `state_expired` | 登录已过期 | OAuth state 已过期，请重新登录。 | 返回登录 | 重新开始；检查系统时间 |
| `state_replayed` | 登录已使用 | OAuth state 已被使用，请重新登录。 | 返回登录 | 不要复用旧 callback URL |
| `state_mismatch` | 登录被拒绝 | OAuth state 被拒绝，请重新登录。 | 返回登录 | 从 `/ui/login` 重新开始 |
| `callback_invalid` | 登录被拒绝 | OAuth callback 无效。 | 返回登录 | 检查 callback URL 是否精确匹配 |
| `exchange_failed` | 登录失败 | OAuth code exchange 失败。 | 返回登录 | 检查网络/部署配置后重试 |
| `identity_invalid` | 登录失败 | OAuth identity 无效。 | 返回登录 | 确认 GitHub 账号可返回 operator id |
| `tenant_denied` | 未授权 | 此 identity 未获此部署授权。 | 返回登录 | 确认绑定 operator/org/repo；无 tenant 切换 |
| `session_unavailable` | 登录失败 | 无法签发 session。 | 返回登录 | 检查 store/session backend |
| `audit_unavailable` | 登录失败 | 无法记录登录审计。 | 返回登录 | 检查 audit/store；不会签发 session |
| `origin_rejected` | 请求被拒绝 | 请求 origin 不允许。 | 返回登录 | 从部署的 HTTPS origin 重试 |
| `internal_error` | 登录失败 | 请求无法完成。 | 返回登录 | 重试；携带 Reference 联系部署者 |

完整错误码表见 [content-remote.md](content-remote.md)。

### Data contract

- Query：`code`、`state`、`error`（存在 `error` 时不 exchange）。
- Cookie：`__Host-ch_oauth_state`（必须与 `state` 一致）、`__Host-ch_session`
  （若存在，作为 previous session，在成功后被 revoke）。
- Exchange identity：`operator_id/operator/login/sub/user`；
  `tenant_id/tenant`、`provider`、`repo/repository/project/target`（若存在必须匹配 binding）；
  `expected_org`/`expected_operator` 由 adapter 校验。
- Result：`LoginResult(session_token, operator_id, tenant_id, target, csrf_token)`。
- Side effects：single-use state consume；login audit append；session issue；previous session
  revoke；state cookie clear；session cookie set。
- 不渲染 code、state、token、identity 原始对象或异常文本。

### Security constraints

- S1/S2/S3/S4/S6/S10 全部适用。
- 成功前必须同时验证 state cookie 与 state token；缺一不可。
- `Origin` 存在时必须通过 origin 检查；否则 `origin_rejected`。
- 成功时 replacement session 先签发，再 revoke previous browser session，防止旧 cookie 重放。
- 失败页不得包含 OAuth error description、code、state、token、secret、路径或堆栈。
- 成功 redirect 不带任何 query/fragment 中的敏感值。

### Responsive

- 失败页与 login 同壳；单列 panel，移动端占满宽度。
- 成功无页面，无响应式问题。
- 当前错误页没有断点；**visual unverified**。

### Accessibility

- 失败页 `h1` 是错误标题；message 与 `Reference:` 为普通文本；返回链接可键盘访问。
- 错误页无 nav，键盘顺序短。
- 错误发生后整页加载；目标将焦点置于 `h1`，屏幕阅读器先读标题与原因。
- 参考代码使用可读文本，不只靠颜色。

### Acceptance

- 代码测试：`test_callback_rejects_missing_or_mismatched_state`、
  `test_callback_rejects_expired_state`、`test_callback_rejects_replayed_state`、
  `test_callback_sets_session_cookie_and_audits_login`、
  `test_callback_binds_identity_to_tenant_repo_and_provider`、
  `test_bound_operator_mismatch_is_forbidden`、
  `test_exchange_and_identity_failures_are_generic`、`test_audit_failure_fails_login_closed`、
  `test_oauth_error_parameter_is_rejected_without_exchange`、
  `test_callback_rejects_a_cross_origin_fetch`。
- Playwright（待 live instance）：成功 redirect 后 cookie 行为；每个错误 fixture 的标题、
  Reference、返回链接；无 secret/path 文本；无 console error。
- 视觉验收：**unverified**。

## 5. Auth error / forbidden / expired

### Purpose

回答“为什么当前页面不可用，我下一步能做什么？”该页面覆盖 `401 unauthenticated`、
`403 tenant_denied`、`403 origin_rejected`/`csrf_invalid`、`503 store_unavailable`、
`500 internal_error` 等固定错误，不暴露内部实现。

### Entry / exit

- Entry：任意受保护页面（`/ui/`、`/ui/config`、`/ui/evidence`、`/ui/audit`）的 session
  校验失败、tenant/operator/repo 不匹配、store 失败或未分类异常；也包括 logout 的
  CSRF/origin 失败。
- Exit：`Return to sign in` → `/ui/login`；用户重新登录后回到 `/ui/`。
- 没有自动重试、tenant 切换、权限申请或“联系管理员”表单；single-tenant 边界下不提供
  跨租户操作。

### Layout zones

- 全局 header（品牌，无 nav）+ `main > h1` + `.panel`（message + `Reference:` + 返回链接）。
- 无 status strip、secondary panel、drawer、footer。
- max-width 60rem；错误页保持最小，不显示页面数据。

### Above-the-fold content priority

1. 错误标题（如“需要登录”“未授权”“暂不可用”）。
2. 一句可执行的原因说明。
3. 主恢复动作“返回登录”。
4. 弱化的 `Reference: code`。
5. 不显示 session、tenant、repo、operator、store 路径或异常详情。

### Primary action

- **唯一主 action**：“返回登录” → `/ui/login`。
- 对 `store_unavailable`/`internal_error`，返回登录不一定修复问题，但仍是唯一安全的
  UI 行动；不提供“重试”按钮（当前无 JS）。
- Handoff：部署者检查 OAuth/session/store/tenant 配置；用户确认 GitHub 身份；UI 不提供
  配置编辑或 tenant 切换。

### States

| 状态 | 触发 | HTTP/code | 文案基调 |
|---|---|---|---|
| loading | 整页请求 | — | 浏览器加载态；无 app spinner |
| session expired | cookie 过期 | 401 `unauthenticated` | 重新登录；当前与 invalid 不可区分 |
| missing/invalid session | 无 cookie/签名错误 | 401 `unauthenticated` | 重新登录 |
| forbidden tenant/operator/repo | binding 不匹配 | 403 `tenant_denied` | 未授权；无切换 |
| logout CSRF invalid | 缺/错 CSRF | 403 `csrf_invalid` | 退出被拒绝 |
| origin rejected | Origin/Referer 不允许 | 403 `origin_rejected` | 请求被拒绝 |
| store unavailable | store closed/read probe 失败 | 503 `store_unavailable` | 暂不可用 |
| internal/provider mismatch | 未分类异常或 provider claims 冲突 | 500 `internal_error` | 暂不可用 |
| network error | 客户端断网/服务不可达 | 浏览器级 | 无 app 内页面 |

### Copy matrix

| code | 目标标题 | 目标解释 | 主 CTA | 恢复 |
|---|---|---|---|---|
| `unauthenticated` | 需要登录 | 查看此页面需要有效 session。 | 重新登录 | session 可能已过期；重新登录 |
| `tenant_denied` | 未授权 | 此 session 未获此部署授权。 | 返回登录 | 确认 GitHub operator/org/repo；无 tenant 切换 |
| `csrf_invalid` | 退出被拒绝 | CSRF token 无效。 | 返回概览 | 刷新页面后重试 |
| `origin_rejected` | 请求被拒绝 | 请求 origin 不允许。 | 返回登录 | 从部署的 HTTPS origin 重试 |
| `store_unavailable` | 暂不可用 | control-plane store 不可用。 | 返回登录 | 部署者检查 store/volume；稍后重试 |
| `internal_error` | 暂不可用 | 请求无法完成。 | 返回登录 | 携带 Reference 联系部署者 |

### Data contract

- 仅消费 HTTP status 与固定 `code`；不消费 store/provider 数据。
- 错误页字段：`title`、`message`、`code`、`login_link`；`Reference:` 只在 code 非空时渲染。
- 不包含 `tenant_id`、`repo`、`operator_id`、`session`、`token`、`path`、exception text。

### Security constraints

- S2/S6/S7：固定文案，不回显异常；不显示 cookie、session、token、数据库路径。
- `tenant_denied` 不提供 tenant 列表或“申请访问”；single-tenant 下没有跨租户入口。
- logout 错误仍需 origin/CSRF 校验；失败不清除 session（除成功 logout）。
- no-store/CSP/HSTS 等 headers 与正常页一致。

### Responsive

- 单列 panel；移动端占满宽度；无表格/长内容。
- 错误标题与 Reference 可换行；**visual unverified**。

### Accessibility

- `h1` 为错误标题；`Reference:` 使用普通文本，字号可读；返回链接可键盘访问。
- 不依赖颜色表达错误；标题和文本已表达。
- 目标 focus 到 `h1`；屏幕阅读器不会先读全局 nav（当前无 nav）。

### Acceptance

- 代码测试：`SessionRouteTests.test_missing_invalid_and_expired_sessions_are_unauthenticated`、
  `test_session_tenant_mismatch_is_forbidden`、
  `OriginAndRevocationRouteTests.test_origin_and_referer_are_enforced_for_state_changes`、
  `test_missing_csrf_is_rejected_from_an_allowed_origin`、
  `test_logout_store_failure_is_a_generic_503`、
  `StoreBackedPageTests.test_store_unavailable_and_paths_are_not_rendered`。
- Playwright（待 live instance）：401/403/503 fixture；每个 code 的标题/解释/Reference；
  不出现路径或 secret；无 console error。
- 视觉验收：**unverified**。

## 6. `/ui/` — Dashboard

### Purpose

回答“这个绑定的 repository 当前处于什么状态，证据在哪里，我下一步看什么？”
这是只读状态页，不是指标墙，也不是控制台操作页。

### Entry / exit

- Entry：登录成功后的默认页；顶部 nav “Dashboard”；其他页面的返回路径。
- Exit：Evidence（主路径）、Audit（查看日志）、Configuration（nav）；Sign out（utility）。
- 直接链接：`/ui/`；可带 `?tenant=`/`?repo=`，但必须匹配 binding，否则 403。

### Layout zones

- **Top bar**：品牌 + nav（Dashboard / Configuration / Evidence / Sign out）。
- **Context facts**：Tenant、Repository、Operator（`dl.facts`，auto-fit 12rem）。
- **Secondary link**：`View audit log`（当前在 facts 之后）。
- **Status panel**：`h2 Status` + Reviewer/Grant/Verification badges。
- **Publication summary**：`h2 Publication` + Publication/Publisher badges +
  `View publication details` → `/ui/publication`（只读）。
- **Evidence panel**：`h2 Evidence` + evidence list 或 empty。
- 无 drawer/footer/status strip；单列 max 60rem。

### Above-the-fold content priority

1. Tenant + Repository + Operator 上下文（确认“我看的是哪个绑定”）。
2. Reviewer/Grant/Verification 三个状态 badge。
3. 一句状态解释（目标；当前缺失）：这些字段意味着什么、是否可视为 protected。
4. 唯一主 action“查看证据”。
5. Evidence 摘要（最近条目/空态），完整列表在下方。

当前实现顺序是 facts → audit link → Status → Evidence；没有独立的状态解释或主按钮。
这是 UX gap，不应通过视觉截图声称已满足。

### Primary action

- **目标唯一主 action**：“查看证据” → `/ui/evidence`。
- 次要：`View audit log` → `/ui/audit`；nav 的 Configuration/Evidence 是导航，不是主 CTA。
- `Sign out` 是 header utility，视觉弱化，不作为主 action。
- Handoff：只读。需要修复配置/证据时，由部署者通过 control-plane 数据链路处理；
  UI 不提供写入。

### States

| 状态 | 触发 | 表现 | 主 action |
|---|---|---|---|
| loading | 无 JS；整页请求 | 浏览器加载，无 app spinner | — |
| populated | provider/store 有数据 | facts + badges + evidence | 查看证据 |
| empty store | 无 config/evidence | status `unknown` + “尚未记录证据” | 查看证据 |
| configured-not-verified | 有配置、无 verified evidence | neutral/unknown；不得绿色 protected | 查看证据 |
| verified | verification=verified 且有 evidence | “已验证”；仍不写 protected | 查看证据 |
| blocked | bad vocabulary | bad badge + 解释 | 查看证据 |
| unauthenticated | session 缺/过期 | 401 error page | 重新登录 |
| forbidden | tenant/operator/repo mismatch | 403 error page | 返回登录 |
| store unavailable | store closed/read fail | 503 error page | 返回登录 |
| provider mismatch | data 与 binding 不一致 | 500 `internal_error` | 返回登录 |
| network error | 请求失败 | 浏览器级 | 重试 |
| unsupported | UI disabled | 404 | 部署者启用 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前代码 en（evidence） |
|---|---|---|
| 标题 | 概览 | `Dashboard` |
| 上下文 | 租户 / 仓库 / 操作者 | `Tenant` / `Repository` / `Operator` |
| 状态区 | 状态 | `Status` |
| badge labels | Reviewer / Grant / Verification | 同左 |
| 解释 | 状态来自控制面数据；绿色仅表示字段取值，不等于已受保护。 | 当前无解释（gap） |
| 主 CTA | 查看证据 | 当前无主按钮（gap） |
| 次 CTA | 查看审计日志 | `View audit log` |
| Evidence 空态 | 尚未记录证据。 | `No evidence is recorded yet.` |
| 下一步（3 条） | 1）核对仓库/operator；2）查看证据；3）查看审计日志。 | 当前无列表 |

### Data contract

- Route：`GET /ui/`；`UIView = page_view(session)`。
- `snapshot.tenant_id`、`snapshot.repo`：来自 `TenantBinding`；用于 facts。
- `session.operator_id`：当前登录 operator。
- `snapshot.reviewer_status/grant_status/verification_status`：string；`unknown` 默认。
- `view.evidence`：`UIEvidence(title, href, status, digest)`，最多 50 条。
- `view.config`：本页不渲染；由 Configuration 页使用。
- `view.publication.latest.state` / `view.publication.outcome.status`：Publication/
  Publisher 摘要 badge；缺失时显示 `unknown`，不推断为 protected。
- `csrf_token`：从 session 派生，仅用于 logout form，不显示为文本。
- Dashboard 不显示 freshness/timestamp/protection snapshot；当前 contract 没有这些字段。

### Security constraints

- S4/S5/S6/S7/S9：session 绑定、no-store、CSP、escaping、tenant/repo 查询校验。
- 不显示 session token、CSRF token 值、store 路径、object URI 或 secret 配置。
- Evidence href 只接受 `http(s)` 或 `/ui/`；外部链接 `rel="noreferrer noopener"`。
- 绿色 badge 不得单独承载“protected”含义；不得加入“已受保护”文案除非新鲜证据可验证。

### Responsive

- Desktop：facts/badges auto-fit；单列，max 60rem。
- Tablet：2 列 facts/badges；header nav 可换行。
- Mobile：facts/badges 1 列；evidence 标题/摘要/长 digest 换行；**visual unverified**。

### Accessibility

- `h1` 概览；`h2` 状态/证据形成层级；badge 同时有 label 与文本值，不只靠颜色。
- 上下文 facts 使用 `dl/dt/dd`；evidence 使用 `ul`。
- 主 action 与 audit link 是普通链接；目标 focus 清晰。
- 长 repository/operator 名 `overflow-wrap:anywhere`。

### Acceptance

- 代码测试：`test_dashboard_shows_session_and_provider_data`、
  `test_dashboard_empty_evidence_state`、
  `test_dashboard_rejects_mismatched_provider_claims`、
  `test_pages_read_persisted_store_data_and_audit`、
  `test_ui_responses_do_not_render_secrets_or_paths`、
  `test_dynamic_values_are_html_escaped`。
- Playwright（待 live instance）：populated/empty/blocked/verified/forbidden/store down；
  1280/768/390；无 console error；status 文本与 badge 一致。
- 视觉验收：**unverified**。

## 7. `/ui/config` — Configuration

### Purpose

回答“这个绑定的部署当前有哪些非 secret 配置项，它们是否与预期一致？”
页面只读；不修改配置、审批或证据。

### Entry / exit

- Entry：顶部 nav “Configuration”；Dashboard 也可通过 nav 到达。
- Exit：Evidence（主路径）、Audit（日志）、Dashboard（nav）。
- 无编辑/保存/取消状态；没有 form 或 `textarea`。

### Layout zones

- Top bar + nav。
- Context facts（Tenant/Repository/Operator）。
- `View audit log` 链接。
- Read-only note（`.muted`）。
- `h2 Configuration` + `table.config`（两列，key/value）。
- 单列 max 60rem；无 drawer/footer。

### Above-the-fold content priority

1. 上下文 facts（确认绑定）。
2. “只读视图”声明（防止误以为可编辑）。
3. 配置摘要/关键行（目标：先显示少量关键项）。
4. 唯一主 action“查看证据”。
5. 完整配置表（下方滚动查看）。

当前实现直接把完整 table 放在正文；没有摘要/主按钮。目标需避免“整张表在第一屏”，
尤其移动端。该目标尚未实现，视觉未验证。

### Primary action

- **目标唯一主 action**：“查看证据” → `/ui/evidence`。
- 次要：`View audit log`；nav。
- Handoff：配置变更由部署者/配置链路完成，UI 不提供写入口；无“保存”“应用”按钮。

### States

| 状态 | 触发 | 表现 | 主 action |
|---|---|---|---|
| loading | 整页请求 | 浏览器加载态；无 app spinner | — |
| populated | config_reader/store/default_config 有值 | 只读 table | 查看证据 |
| default metadata | 无 reader、无 store config | 显示 tenant/provider/target/repo/project/operator | 查看证据 |
| empty | reader 返回空 mapping | “没有可用的配置值。” | 查看证据 |
| secret keys present | key 名含 secret markers | 该行完全不渲染 | 查看证据 |
| long values | >500 chars | 截断加省略号；可换行 | 查看证据 |
| unauthenticated/forbidden/store down | session/store 失败 | 对应 error page | 返回登录 |
| network error | 请求失败 | 浏览器级 | 重试 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前代码 en（evidence） |
|---|---|---|
| 标题 | 配置 | `Configuration` |
| 只读声明 | 只读视图。此页面不会修改配置、审批或证据。 | `Read-only view. This page does not change configuration, approvals, or evidence.` |
| 表头 | 配置项 / 值 | 当前 table 无 `<thead>`，每行 `<th scope="row">` |
| 空态 | 没有可用的配置值。 | `No configuration values are available.` |
| 主 CTA | 查看证据 | 当前无主按钮（gap） |
| 次 CTA | 查看审计日志 | `View audit log` |
| 下一步（3 条） | 1）核对关键配置；2）查看证据；3）查看审计日志。 | 当前无列表 |

### Data contract

- Route：`GET /ui/config`；`UIView.config`。
- 来源优先级：`config_reader(session)` → `snapshot.config` → `default_config()`。
- `default_config` 字段：`tenant_id`、`provider`、`target`、`repo`、`project`、`operator_id`。
- 行格式：`(key, value)`；key 排序；最多 100 行；key 最多 100 chars，value 最多 500 chars。
- 跳过 secret key markers 与 mapping/list values；bool → `true/false`；None → `none`。
- 不显示 store path、object URI、secret 值或原始异常。

### Security constraints

- S4/S5/S6/S7/S9：只读、escaping、secret key 过滤、path redaction。
- 不渲染 `client_secret`、`state_secret`、`session_secret`、token、password、cookie 等 key。
- 页面没有 form；不得出现 `action="/ui/config"`、`textarea`、`input type=text`。
- 目标若有“复制值”交互，必须避免把 secret 带入剪贴板；当前无该交互。

### Responsive

- Desktop：两列表格，key 列 40%。
- Tablet：保持两列但长值换行。
- Mobile：目标把 key/value 堆叠为定义列表或卡片；当前 CSS 仍是 table，**visual unverified**，
  可能出现横向拥挤。

### Accessibility

- 表格需有 caption（目标）；每行 key 为 `th scope="row"`（当前已具备）。
- 只读声明为普通段落，不是 disabled 控件。
- 长 key/value 可换行；200% zoom 下不得横向滚动（目标验收）。
- 当前无编辑控件，键盘顺序简单。

### Acceptance

- 代码测试：`test_config_page_is_read_only`、
  `test_config_and_evidence_readers_remain_supported`、
  `test_pages_read_persisted_store_data_and_audit`、
  `test_audit_empty_and_missing_store_fallbacks`、
  `test_ui_responses_do_not_render_secrets_or_paths`。
- Playwright（待 live instance）：populated/default/empty/secret-key/long-value/store down；
  390px 表格可读性；无 console error。
- 视觉验收：**unverified**。

## 8. `/ui/evidence` — Evidence

### Purpose

回答“有哪些 evidence 支持当前状态，digest/链接是否可核对？”
Evidence 是只读列表，不是执行或上传页面。

### Entry / exit

- Entry：顶部 nav “Evidence”；Dashboard 主 action；Configuration 主 action。
- Exit：Audit（主路径）、Dashboard/Configuration（nav）；外部 evidence link 离开 UI。
- 无上传、删除、下载打包或筛选控件。

### Layout zones

- Top bar + nav。
- Context facts。
- `View audit log` 链接。
- `h2 Verification` + Reviewer/Grant/Verification badges。
- `h2 Publication` + Publication/Publisher badges + evidence/permit digest（若有）+
  `View publication details` → `/ui/publication`。
- `h2 Evidence` + `ul.evidence` 或 empty。
- 单列 max 60rem；无 drawer/footer。

### Above-the-fold content priority

1. 上下文 facts。
2. Verification 状态摘要。
3. 最近 evidence 条目（title/status/digest）。
4. 唯一主 action“查看审计日志”。
5. 完整 evidence 列表（最多 50 条，下方滚动）。

### Primary action

- **目标唯一主 action**：“查看审计日志” → `/ui/audit`。
- 次要：外部 evidence link（每条）；nav；无批量操作。
- Handoff：evidence 的生成/上传由控制面链路完成；UI 不提供重试、签名或上传按钮。

### States

| 状态 | 触发 | 表现 | 主 action |
|---|---|---|---|
| loading | 整页请求 | 浏览器加载态；无 app spinner | — |
| populated | evidence 有 items | title/status/digest/link | 查看审计日志 |
| empty | 无 evidence | “尚未记录证据。” | 查看审计日志 |
| invalid href | href 非 http(s)/`/ui/` | 该 item 只显示 title/status，不可点 | 查看审计日志 |
| secret/path digest | path-like | 显示 `[redacted]` | 查看审计日志 |
| unauthenticated/forbidden/store down | session/store 失败 | error page | 返回登录 |
| network error | 请求/外链失败 | 浏览器级或外链目标错误 | 重试 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前代码 en（evidence） |
|---|---|---|
| 标题 | 证据 | `Evidence` |
| 状态区 | 验证 | `Verification` |
| badge labels | Reviewer / Grant / Verification | 同左 |
| 列表标题 | 证据 | `Evidence` |
| 空态 | 尚未记录证据。 | `No evidence is recorded yet.` |
| 条目标签 | 标题 / 状态 / Digest | title / status badge / digest |
| 主 CTA | 查看审计日志 | `View audit log` |
| 下一步（3 条） | 1）打开 evidence 链接；2）核对 digest；3）查看审计日志。 | 当前无列表 |

### Data contract

- Route：`GET /ui/evidence`；`UIView.evidence`。
- 来源：`evidence_reader(session)` 或 `snapshot.evidence`。
- 本页额外渲染 `view.publication.evidence_digest` / `permit_digest` 与
  `_publication_summary_html()`；缺失时显示摘要空态，不显示 protected。
- `UIEvidence`：`title`（≤300）、`href`（http(s) 或 `/ui/`，≤2048）、`status`（≤120）、
  `digest`（≤200）；最多 50 条。
- `href` 不接受 `file:`、相对路径、userinfo、query/fragment 的 app-local 链接。
- 不显示 object URI、store path、原始异常。

### Security constraints

- S4/S5/S6/S7/S9：session 绑定、no-store、CSP、escaping、safe href。
- 外部链接加 `rel="noreferrer noopener"`；CSP `img-src 'self'` 禁止远程图片。
- path-like title/digest 显示 `[redacted]`；不把 evidence 内容注入 HTML。
- 无上传/删除/签名入口；不能通过 UI 改变 evidence。

### Responsive

- Desktop：单列 evidence list；title 与 meta 分行。
- Tablet：同上；长 digest 换行。
- Mobile：title/status/digest 纵向堆叠；`overflow-wrap:anywhere`；**visual unverified**。

### Accessibility

- `h2` 验证/证据；evidence 为 `ul/li`，每个 title 是文本或链接。
- 状态 badge 有文字；digest 是 `code`，可被屏幕阅读器逐字读取。
- 外链文本描述具体 evidence；不要只写“link”。
- 空态是普通段落，不是隐藏内容。

### Acceptance

- 代码测试：`test_evidence_page_lists_links_and_empty_state`、
  `test_config_and_evidence_readers_remain_supported`、
  `test_pages_read_persisted_store_data_and_audit`、
  `test_ui_responses_do_not_render_secrets_or_paths`、
  `test_dynamic_values_are_html_escaped`。
- Playwright（待 live instance）：populated/empty/invalid-href/redacted/store down；
  长 digest 移动端；无 console error。
- 视觉验收：**unverified**。

## 9. `/ui/publication` — Publication

### Purpose

回答“这条变更的 publication request 现在是什么状态，publisher/check 给出了什么结果，
evidence/permit 的 digest 是什么，最近的 decision 是什么？”
这是只读的 publication/publisher 证据页，不是发布控制台，也不是 merge authority。

### Entry / exit

- Entry：顶部 nav “Publication”；Dashboard / Evidence 的 “View publication details” 链接。
- Exit：Audit（主路径，`View audit log`）；Dashboard / Evidence（nav）；Sign out（utility）。
- 直接链接：`/ui/publication`；可带 `?tenant=`/`?repo=`，但必须匹配 binding，否则 403。

### Layout zones

- **Top bar**：品牌 + nav（Dashboard / Configuration / Evidence / Publication / Sign out）。
- **Context facts**：Tenant、Repository、Operator（`dl.facts`）。
- **Read-only note**：声明该页不能 sign、mint permit、authorize merge 或修改 host state。
- **`h2 Publication requests`**：每个 request 一个 `.panel`，state badge + 身份/SHA/digest 行；
  空态为 `No publication requests are recorded yet.`。
- **`h2 Publisher outcome`**：Published/Status badge、check name、evidence/permit digest、
  reasons；空态为 `No publisher outcome is recorded yet.`。
- **`h2 Evidence and permit`**：只显示已格式校验的 evidence/permit digest；缺失时显示空态。
- **`h2 Recent decisions`**：每个 decision 一个 `.panel`（Verdict badge + 时间/action/risk/
  check/target/digest/reasons）；空态为 `No recent decisions are recorded yet.`。
- **Audit link**：`View audit log` → `/ui/audit`。
- 单列 max 60rem；无 drawer/footer；没有写按钮。

### Above-the-fold content priority

1. Tenant / Repository / Operator 上下文。
2. 最新 publication request 的 state 与 delivery/change。
3. Publisher/check outcome（published、status、check name、reasons）。
4. Evidence/permit digest。
5. 最近 decision 摘要；完整 audit 走 `/ui/audit`。

### Primary action

- **唯一主 action**：“查看审计日志” → `/ui/audit`。
- 次要点：每条 publication request 只读，不可重试、取消、发布或签名。
- Handoff：publication 由 control-plane/publisher/merger 链路执行；UI 只读取注入的
  read-only provider，不触发 host write，也不替代 gate/permit。

### States

| 状态 | 触发 | 表现 | 主 action |
|---|---|---|---|
| loading | 整页请求 | 浏览器加载态；无 app spinner | — |
| populated | provider 有 request/outcome/decision | panels + badges + digests | 查看审计日志 |
| empty | 无 provider 或 provider 返回空 | 各 section 显示空态 | 查看审计日志 |
| request only | 只有 request，无 outcome | request panel + outcome 空态 | 查看审计日志 |
| pending | `state=pending` | neutral badge；不显示为已发布 | 查看审计日志 |
| published | `state=published` / `published=true` | good badge；仍不等于 merge authority | 查看审计日志 |
| failed/blocking | `state=failed` / `status=blocking` | bad badge；reasons 可见 | 查看审计日志 |
| invalid digest | digest 不是 sha256/hex | 该 digest 字段不渲染 | 查看审计日志 |
| secret/path in text | reason 含 token/私钥/绝对路径 | 显示 `[redacted]` | 查看审计日志 |
| provider mismatch | 数据 tenant/repo 与 binding 不一致 | 500 `internal_error` | 返回登录 |
| provider unavailable | provider 抛 store 错误 | 503 `store_unavailable` | 返回登录 |
| unauthenticated/forbidden | session 缺/错或跨 tenant | 401/403 error page | 登录/返回 |
| unsupported | UI disabled | 404 | 部署者启用 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前 en（evidence） |
|---|---|---|
| 标题 | 发布状态 | `Publication` |
| 只读声明 | 只读 publication/证据视图。状态来自注入的 control-plane 数据；此页不能签名、mint permit、授权合并或修改 host state。 | 同义英文（`publication_note()`） |
| 请求区 | 发布请求 | `Publication requests` |
| 请求空态 | 尚未记录发布请求。 | `No publication requests are recorded yet.` |
| 发布者区 | 发布者结果 | `Publisher outcome` |
| 发布者空态 | 尚未记录发布者结果。 | `No publisher outcome is recorded yet.` |
| 摘要区 | 证据与 permit | `Evidence and permit` |
| 摘要空态 | 尚未记录证据或 permit digest。 | `No evidence or permit digest is recorded yet.` |
| 决策区 | 最近决策 | `Recent decisions` |
| 决策空态 | 尚未记录最近决策。 | `No recent decisions are recorded yet.` |
| 主 CTA | 查看审计日志 | `View audit log` |

### Data contract

- Routes：`GET /ui/publication`（HTML）、`GET /ui/api/publication`（JSON）。
- 来源优先级：`publication_reader` / `publisher_reader` / `decision_reader` →
  `publication_provider` 对象的 `publication()` / `publisher_outcome()` / `decisions()` →
  `data_provider` 返回的 `publications`/`publication`、`publisher`、
  `decisions` 键。所有 reader 支持 sync/async。
- `UIPublicationRequest`：delivery_id、state、provider、repo、change_id、base/head/tree
  SHA、policy/evidence/permit digest、created_at；最多 10 条。
- `UIPublisherOutcome`：published、status、check_name、reasons（最多 8 条）、
  evidence/permit digest、idempotent_replay。
- `UIDecision`：seq、timestamp、actor、action、verdict、risk、check_name、target、
  evidence/permit digest、reasons；最多 20 条。
- JSON：`tenant_id`、`repository`、`read_only: true`、`authorizes_merge: false`、
  `merge: not_performed`、`publication`、`publications`、`publisher`、`digests`
  （evidence/permit）、`decisions`、`audit`（最近 50 条 tenant-scoped audit event）。
- digest 只接受 `sha256:<64 hex>` 或 40–64 hex；其他值不渲染。

### Security constraints

- S4/S5/S6/S7/S9/S10：session + tenant/repo binding、no-store、CSP、escaping、
  tenant-scoped audit；GET 无 CSRF 需求，但不注册任何写入路由。
- provider 数据按 allowlist 提取；不复制整个 mapping，不渲染 token、私钥、header、
  raw webhook body、OAuth/session secret、DB path 或 object URI。
- reason/actor/target 等自由文本经 `_safe_text` / `_text`；token-like 值、私钥 marker
  和嵌入的绝对路径显示 `[redacted]`。
- 页面固定声明“不授权合并”；JSON 固定 `authorizes_merge: false`、
  `merge: not_performed`，不读取 provider 的 authority 声明。

### Handoff

- publication/check 的实际执行属于 control-plane/publisher；permit/merge 属于 gate/merger。
- UI 不提供 retry、cancel、publish、sign、mint permit、approve 或 merge 按钮。
- 若状态与预期不符，部署者检查注入 provider 的数据链路与 audit，不在 UI 修复。

### Responsive

- Desktop/tablet：单列 panels；reasons 与 digest 自动换行。
- Mobile：badge 与 key/value 行纵向堆叠；长 SHA/digest 使用 `overflow-wrap:anywhere`。
- 视觉验收：**unverified**（无 live instance，无截图）。

### Accessibility

- `h2`：Publication requests / Publisher outcome / Evidence and permit / Recent decisions。
- state/status/verdict 使用带文字 label 的 badge，不只靠颜色。
- reasons 使用 `ul/li`；digest 使用 `code`/可换行文本；空态是普通段落。
- 键盘路径只经过 nav、audit link；没有隐藏写操作。

### Acceptance

- 代码测试：`PublicationViewTests.test_publication_page_shows_requests_outcome_and_decisions`、
  `test_publication_empty_state_and_read_only_api`、
  `test_injected_publication_provider_and_individual_readers`、
  `test_publication_api_returns_allowlisted_json_and_aliases`、
  `test_publication_api_requires_a_bound_session`、
  `test_publication_failures_are_generic_and_fail_closed`、
  `test_publication_values_are_escaped_and_redacted`、
  `test_async_publication_reader_is_supported`。
- Playwright（待 live instance）：populated/empty/request-only/pending/published/blocked/
  provider mismatch/store down；1280/768/390；无 console error。
- 视觉验收：**unverified**。

## 10. `/ui/audit` — Audit

### Purpose

回答“这个 tenant 的只读 audit chain 最近记录了哪些 login/logout/操作事件？”
Audit 是 tenant-scoped 的只读证据页，不是管理后台或导出工具。

### Entry / exit

- Entry：Dashboard/Config/Evidence 的 “View audit log” 链接；目标顶部 nav 可直达。
- Exit：Dashboard/Evidence（nav 或返回）；无行内操作。
- 无筛选、搜索、分页、导出、删除或链验证按钮。

### Layout zones

- Top bar + nav（当前 nav 不含 Audit，但正文链接可到）。
- Context facts（Tenant/Repository/Operator）。
- `h2 Audit events`。
- 每个 event 一个 `.panel` + `table.config` 行（Sequence/Time/Actor/Action/Target/Result/Digest）。
- 空态段落；单列 max 60rem；无 drawer/footer。

### Above-the-fold content priority

1. 上下文 facts。
2. 最近 audit event 摘要（目标；当前直接列表）。
3. chain/结果说明（目标；当前无 chain 验证状态）。
4. 唯一主 action“返回概览”。
5. 完整事件列表（最多 50 条，下方滚动）。

### Primary action

- **目标唯一主 action**：“返回概览” → `/ui/`。
- 次要：无；每条事件不可操作。
- Handoff：audit 写入由服务端 login/logout 与业务事件完成；UI 不提供写入、导出或删除。

### States

| 状态 | 触发 | 表现 | 主 action |
|---|---|---|---|
| loading | 整页请求 | 浏览器加载态；无 app spinner | — |
| populated | audit_reader/store 有 events | event panels | 返回概览 |
| empty | 无 events | “尚未记录审计事件。” | 返回概览 |
| missing reader | `audit_reader=None` | empty | 返回概览 |
| store unavailable | store closed/read fail | 503 error page | 返回登录 |
| forbidden | tenant/repo mismatch | 403 error page | 返回登录 |
| network error | 请求失败 | 浏览器级 | 重试 |

### Copy matrix

| 项 | 目标 zh-CN（proposal） | 当前代码 en（evidence） |
|---|---|---|
| 标题 | 审计 | `Audit` |
| 分区 | 审计事件 | `Audit events` |
| 字段 | 序号 / 时间 / 操作者 / 动作 / 目标 / 结果 / Digest | `Sequence` / `Time` / `Actor` / `Action` / `Target` / `Result` / `Digest` |
| 空态 | 尚未记录审计事件。 | `No audit events are recorded yet.` |
| 主 CTA | 返回概览 | 当前无主按钮（gap） |
| 下一步（3 条） | 1）查看最近事件；2）对照 Digest；3）返回概览。 | 当前无列表 |

### Data contract

- Route：`GET /ui/audit`；`audit_view(session)`。
- `UIAuditEvent`：`seq`（≤32）、`timestamp`（≤80）、`actor`（≤120）、`action`（≤120）、
  `target`（≤200）、`result`（≤120）、`digest`（≤200）。
- 来源：`StoreViewProvider.audit` → `Store.list_audit(tenant_id, limit=50)`；最多 50 条。
- 字段为空则不渲染该行；全部为空则显示 empty。
- 不显示 DB path、object URI、tenant 之外的跨租户事件。

### Security constraints

- S4/S5/S6/S7/S9/S10：tenant-scoped、只读、escaping、path redaction。
- audit 事件中的 target/actor 动态值必须 escaping；path-like 值 `[redacted]`。
- 无导出/下载；不把 audit 原始 JSON 或链内部结构暴露给浏览器。
- 不显示其他 tenant 的事件；不提供 tenant 选择器。

### Responsive

- Desktop：每事件一个 panel；字段两列。
- Tablet：panel 单列；字段可换行。
- Mobile：事件 card/表格纵向堆叠；长 digest 换行；**visual unverified**。

### Accessibility

- `h2` 审计事件；每个事件需要可访问名称（目标 caption/summary）。
- 字段用 row header；digest 用 `code`；空态为普通文本。
- 无操作控件；键盘只经过 nav 和返回链接。
- 目标若增加筛选，必须提供 label 与 live region；当前无。

### Acceptance

- 代码测试：`test_pages_read_persisted_store_data_and_audit`、
  `test_audit_empty_and_missing_store_fallbacks`、
  `test_store_pages_are_tenant_and_repo_isolated`、
  `test_store_unavailable_and_paths_are_not_rendered`。
- Playwright（待 live instance）：populated/empty/store down/forbidden；长 digest；
  手机宽度；无 console error。
- 视觉验收：**unverified**。

## 11. Store / empty / error / unsupported 状态矩阵

| 条件 | HTTP | code | 可观察页面 | 目标文案 | 主行动 | 禁止 |
|---|---|---|---|---|---|---|
| 无 store / 无数据 | 200 | — | Dashboard/Config/Evidence/Audit | 空态文案 + unknown/neutral | 查看证据/日志 | 绿色 protected |
| store closed/read fail | 503 | `store_unavailable` | Error | “暂不可用…” | 返回登录 | 路径/文件名/堆栈 |
| tenant/operator/repo mismatch | 403 | `tenant_denied` | Error | “未授权…” | 返回登录 | tenant 切换 |
| session 缺/无效/过期 | 401 | `unauthenticated` | Error | “需要登录…” | 重新登录 | 伪造过期专用页；当前不能区分 |
| provider 数据与 binding 冲突 | 500 | `internal_error` | Error | “请求无法完成” | 返回登录 | 回显冲突值 |
| OAuth state 过期 | 400 | `state_expired` | Callback error | “登录已过期…” | 返回登录 | 自动重放 state |
| OAuth state 重放 | 400 | `state_replayed` | Callback error | “登录已使用…” | 返回登录 | 复用旧 callback |
| OAuth 拒绝 | 400 | `oauth_denied` | Callback error | “登录未完成…” | 返回登录 | 显示 GitHub error detail |
| exchange/identity 失败 | 502 | `exchange_failed`/`identity_invalid` | Callback error | “登录失败…” | 返回登录 | token/code/state |
| audit 写入失败 | 500 | `audit_unavailable` | Callback error | “无法记录登录审计” | 返回登录 | 签发 session |
| logout CSRF 缺/错 | 403 | `csrf_invalid` | Error | “退出被拒绝…” | 返回概览 | 清除 session |
| logout origin 不允许 | 403 | `origin_rejected` | Error | “请求被拒绝…” | 返回登录 | 跨站退出 |
| UI disabled | 404 | — | 无 | — | 部署者启用 | 伪造“未启用”页 |
| 非 GitHub forge | — | — | 无 UI login | — | 使用 CLI/webhook/status | 声称多 forge UI |
| network error | — | — | 浏览器级 | — | 重试 | 伪造 app 内错误页 |
| evidence stale | `fresh=false` | `需要处理` | 当前可表达 | target | 需要 freshness 字段 | 显示 protected |

补充：

- **loading**：所有页面都是 server-rendered，没有 JS/`connect-src`，因此没有 app 内
  loading spinner、skeleton 或局部刷新。不要为文档编造 loading 视觉。
- **empty**：Dashboard/Evidence 共用 “No evidence is recorded yet.”；Audit 使用
  “No audit events are recorded yet.”；Config 使用 “No configuration values are available.”。
- **configured-not-verified**：只能通过 neutral/unknown badge + 解释表达；不能用绿色。
- **verified**：仍需 evidence；只有 `fresh=true` 的证据才能升级为 protected。
- **protected**：仅当评审/授权/验证状态为正且至少一条证据 `fresh=true` 时可表达；
  没有 freshness、证据为空或失败/过期时显示待验证/需要处理。Store provider 必须提供
  `expires_at`（或等价 freshness），否则该部署保持安全的待验证状态。
- **target/unsupported**：多租户、HA、PostgreSQL、GitLab/Gerrit UI、GitHub App install
  绑定、`/v1` API 都不在当前 Remote UI 页面中；不要用空状态暗示“即将支持”。
- **visual**：以上所有状态均未在 live instance 上截图或测量；`unverified`。

## 12. 跨页响应式与可访问性验收

### 11.1 Responsive 验收

- 视口：1280×800（desktop）、768×1024（tablet）、390×844（mobile）。
- 必须无横向滚动；header/nav 可换行；facts/badges 1 列（mobile）；config table 不得挤压
  到不可读；audit 长 digest 可换行；login/error panel 不溢出。
- 目标：<640px 时 config 从 table 改为 stacked key/value；当前未实现，验收会失败/未验证。
- 深色模式：`prefers-color-scheme: dark` 下 badge/链接/正文对比度仍需 AA。
- 视觉状态：**unverified**。

### 11.2 Accessibility 验收

- axe/Playwright a11y：无 critical/serious；`lang` 正确；`h1` 唯一；landmarks 正确。
- 键盘：Tab 顺序为 header → nav → main → 主 CTA；focus 可见；无键盘陷阱。
- 200% zoom / 320 CSS px：可读、可操作、无横向滚动。
- 屏幕阅读器：badge 文本、错误 Reference、evidence digest、audit 字段可读。
- `prefers-reduced-motion`：当前无动画；新增动画需降级。
- 目标中文文案需 `lang="zh-CN"`；当前英文页面 `lang="en"`，中文化未实现。

## 13. 验收汇总与未决问题

### 12.1 验收汇总

| 页面 | 代码测试证据（未在本文运行） | 视觉状态 |
|---|---|---|
| Login | `LoginRouteTests` + security headers | `unverified` |
| Callback | `LoginRouteTests` callback/origin/audit | `unverified`（成功无页面） |
| Auth error | `SessionRouteTests` + origin/store tests | `unverified` |
| Dashboard | `SessionRouteTests` + `StoreBackedPageTests` | `unverified` |
| Configuration | `test_config_page_is_read_only` + store tests | `unverified` |
| Evidence | `test_evidence_page_lists_links_and_empty_state` + store tests | `unverified` |
| Publication | `PublicationViewTests` + JSON/empty/failure tests | `unverified` |
| Audit | `test_pages_read_persisted_store_data_and_audit` + empty/store tests | `unverified` |
| Store/error | `test_store_unavailable_and_paths_are_not_rendered` | `unverified` |

所有页面还必须通过：无 console error、无 secret/path/token 文本、CSP/HSTS/no-store 头存在、
键盘可达、移动端无横向滚动。由于没有 live instance，这些不能标记为已验收。

### 12.2 未决问题（必须由 owner/实现回答）

1. **Live instance**：是否有可访问的 HTTPS Remote UI 实例？没有则所有视觉/响应式/a11y
   验收保持 `unverified`。
2. **Freshness/protected contract**：`UISnapshot` 没有 protection snapshot、timestamp、
   required-check 或 evidence freshness 字段。要满足“never green without fresh evidence”，
   需要新增什么字段？在字段落地前不得显示“已受保护”。
3. **中文与 i18n**：当前 `lang="en"`、英文硬编码。目标中文文案是否进入实现？若进入，
   必须统一字符串来源，避免 Remote UI 与 local console 静默分叉。
4. **主 action**：Dashboard/Config/Evidence/Audit 当前没有统一的主按钮。目标主 action
   是否分别为“查看证据/查看证据/查看审计日志/返回概览”？需要设计确认。
5. **Session expired 区分**：当前 session 过期、无效、缺失都返回同一个 `401 unauthenticated`。
   是否需要独立的“session 已过期”文案？这需要 auth/UI 暴露 `SessionExpiredError`。
6. **Audit 导航与链状态**：Audit 是否进入顶部 nav？是否需要显示 chain 验证状态？
   当前 UI 只显示事件字段，没有链验证 badge。
7. **Mobile config table**：是否接受 stacked key/value，而非横向表格？
8. **Login 边界说明**：是否在 login 页明确 GitHub-only、single-tenant、只读、不可
   approve/sign/merge？当前没有这段文案。

## 14. 参考

- `docs/operations/control-plane-remote-ui.md`：部署、OAuth、single-tenant、single-instance 边界。
- `docs/design/control-plane/final-control-plane-service.md` §9：Remote UI 实现状态与
  non-claims。
- `services/control-plane/src/control_plane/remote_ui/web.py`：路由、session、CSRF、错误码。
- `services/control-plane/src/control_plane/remote_ui/assets.py`：HTML shell、样式、登录/错误片段。
- `services/control-plane/tests/test_control_plane_web.py`：路由/状态/安全/ store 测试。
- `docs/design/adoption/local-ui.md`：local console 的视觉语言与只读/证据优先基线。
- `docs/operations/release-channels.md`：single-tenant/single-node/non-production claims。
