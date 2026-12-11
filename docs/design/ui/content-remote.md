# Remote UI 文案与状态矩阵（experimental / single-tenant / GitHub-only）

> 状态：experimental。本文定义 Remote UI 的目标文案、状态词、错误恢复和 handoff；
> 不是 production、multi-tenant 或 HA 声明。Remote UI 只读，不能 approve/sign/merge。
>
> 证据状态：**visual unverified**。没有运行中的 Remote UI 实例，因此没有截图；
> 视觉、响应式和屏幕阅读器结论必须在真实 HTTPS 实例上复核。当前实现是英文硬编码
> （`lang="en"`），下表的 zh-CN 文案是 **目标提案**，不是已实现文案。
>
> 代码证据：`services/control-plane/src/control_plane/remote_ui/assets.py`、
> `web.py`；测试证据：`services/control-plane/tests/test_control_plane_web.py`。
> 完整页面规范见 [remote-ui.md](remote-ui.md)。

## 1. 文案原则

- **一句话说清状态**：标题 + 一句原因 + 一个下一步；不写营销句、不堆 metrics。
- **中文优先，技术标识保留英文**：`GitHub`、`OAuth`、`callback`、`session`、`CSRF`、
  `origin`、`tenant`、`repo`、`operator`、`control-plane`、`store`、`evidence`、
  `Digest`、`Reviewer`、`Grant`、`Verification` 保持原样。
- **configured ≠ verified ≠ protected**：不得用“已受保护”描述仅有的 badge 数据。
- **错误固定、非秘密**：不显示 token、code、state、secret、绝对路径、数据库文件名、
  堆栈或原始异常。固定字符串 + `Reference: code` 供支持定位。
- **不制造能力**：没有 multi-tenant、跨租户 admin、HA、GitLab/Gerrit UI、GitHub App
  install、配置写入、审批、签名、permit、merge 的文案或按钮。
- **状态不只靠颜色**：badge 必须有文字 label；good/bad/neutral 只是视觉 tone。
- **文案可 i18n**：使用稳定 key，不拼接句子；占位符只用于 code/tenant/repo 等
  已脱敏值；中文标点统一。

## 2. 全局文案

当前代码没有 i18n key；下表 key 是目标命名，英文列是当前实际字符串（证据）。

| Key（proposal） | zh-CN（target） | 当前 en（evidence） | 位置 |
|---|---|---|---|
| `remote.brand` | Change Harness Remote UI | `Change Harness Remote UI` | 全局 header |
| `remote.nav.dashboard` | 概览 | `Dashboard` | 业务页 nav |
| `remote.nav.config` | 配置 | `Configuration` | 业务页 nav |
| `remote.nav.evidence` | 证据 | `Evidence` | 业务页 nav |
| `remote.nav.publication` | 发布状态 | `Publication` | 业务页 nav |
| `remote.nav.audit` | 审计 | 当前 nav 无此项（仅正文 `View audit log`） | 目标 nav |
| `remote.action.signout` | 退出登录 | `Sign out` | header logout form |
| `remote.action.audit` | 查看审计日志 | `View audit log` | Dashboard/Config/Evidence/Publication 正文 |
| `remote.action.publication` | 查看发布详情 | `View publication details` | Dashboard/Evidence 正文 |
| `remote.action.signin` | 返回登录 | `Return to sign in` | 所有 error 页 |
| `remote.error.reference` | 参考代码：{code} | `Reference: {code}` | 所有 error 页 |
| `remote.readonly.note` | 只读视图。此页面不会修改配置、审批或证据。 | `Read-only view. This page does not change configuration, approvals, or evidence.` | Configuration |

## 3. 状态词与 tone

当前 `_tone()` 按 raw value 归一化后决定 tone；下表是目标翻译与使用约束。

| Raw status | Tone | zh-CN | en | 使用约束 |
|---|---|---|---|---|
| `approved` | good | 已批准 | Approved | 仅 Reviewer 等字段；不等于 protected |
| `granted` | good | 已授权 | Granted | 仅 Grant 字段；不等于 permit 已签发 |
| `verified` | good | 已验证 | Verified | 必须有 evidence；不等于 protected |
| `pass` / `passed` | good | 通过 | Pass | evidence/check 结果 |
| `ready` | good | 就绪 | Ready | 就绪，不是已合并 |
| `success` | good | 成功 | Success | 操作结果 |
| `valid` | good | 有效 | Valid | 有效，不等于新鲜 |
| `true` / `yes` | good | 是 | Yes | 布尔结果 |
| `ok` | good | 正常 | OK | 通用正常 |
| `blocked` | bad | 已阻止 | Blocked | 明确阻止项 |
| `denied` | bad | 已拒绝 | Denied | 审批/请求被拒 |
| `error` | bad | 错误 | Error | 失败状态 |
| `expired` | bad | 已过期 | Expired | 时间/状态过期 |
| `fail` / `failed` | bad | 未通过 | Failed | 检查失败 |
| `invalid` | bad | 无效 | Invalid | 数据/签名无效 |
| `missing` | bad | 缺失 | Missing | 缺少证据/字段 |
| `revoked` | bad | 已撤销 | Revoked | session/permit 撤销 |
| `false` / `no` | bad | 否 | No | 布尔否定 |
| `unknown` | neutral | 未知 | Unknown | 默认；不得显示为绿色 |
| `configured` | neutral | 已配置 | Configured | 不得显示为已验证/已受保护 |
| `recorded` | neutral | 已记录 | Recorded | evidence 存在，不等于验证通过 |
| 其他 raw value | neutral | 原样显示（技术标识） | Raw value | 不要静默翻译成“正常” |

**禁止文案**：

- “已受保护” / “Protected” / “Production ready” / “High availability” / “Multi-tenant”
  在没有对应数据与证据时不得出现。
- 不得把 `reviewer=approved` + `grant=granted` + `verification=verified` 三个 badge
  自动拼成“受保护”；当前 `UISnapshot` 没有 protection snapshot/freshness 字段。
- 不得把 `unknown` 写成“安全”或“正常”。

## 4. 页面文案矩阵

### 4.1 Login（`/ui/login`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.login.title` | 登录 | `Sign in` |
| `remote.login.subtitle` | 单租户控制面 | `Single-tenant control plane` |
| `remote.login.intro` | 使用 GitHub 登录，查看此部署的 control-plane 状态、配置和证据。 | `Sign in with GitHub to view this deployment's control-plane status, configuration, and evidence.` |
| `remote.login.boundary` | 仅限已绑定的 GitHub 仓库和 operator；此页面不授予审批、签名或合并权限。 | 当前无（target） |
| `remote.login.cta` | 使用 GitHub 继续 | `Continue with GitHub` |
| `remote.login.next` | 1）使用 GitHub 授权；2）返回此部署；3）查看概览。 | 当前无（target） |

### 4.2 OAuth callback（`/ui/callback`）

成功没有用户可见文案：303 到 `/ui/`。失败文案按 code 固定，见 §5。

| 场景 | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| 成功 | —（无页面） | —（303 redirect） |
| 失败标题 | 见 §5 对应 code | 见 §5 |

### 4.3 Auth error / forbidden / expired

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.error.return` | 返回登录 | `Return to sign in` |
| `remote.error.reference` | 参考代码：{code} | `Reference: {code}` |
| `remote.error.unauth.title` | 需要登录 | `Sign in required` |
| `remote.error.unauth.message` | 查看此页面需要有效 session。 | `A valid session is required to view this page.` |
| `remote.error.tenant.title` | 未授权 | `Not authorized` |
| `remote.error.tenant.message` | 此 session 未获此部署授权。 | `This session is not authorized for the deployment.` |
| `remote.error.csrf.title` | 退出被拒绝 | `Sign-out rejected` |
| `remote.error.csrf.message` | CSRF token 无效。 | `The CSRF token is invalid.` |
| `remote.error.origin.title` | 请求被拒绝 | `Request rejected` |
| `remote.error.origin.message` | 请求 origin 不允许。 | `The request origin is not allowed.` |
| `remote.error.store.title` | 暂不可用 | `Unavailable` |
| `remote.error.store.message` | control-plane store 不可用。 | `The control-plane store is unavailable.` |
| `remote.error.internal.title` | 暂不可用 | `Unavailable` |
| `remote.error.internal.message` | 请求无法完成。 | `The request could not be completed.` |

### 4.4 Dashboard（`/ui/`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.dashboard.title` | 概览 | `Dashboard` |
| `remote.dashboard.context.tenant` | 租户 | `Tenant` |
| `remote.dashboard.context.repo` | 仓库 | `Repository` |
| `remote.dashboard.context.operator` | 操作者 | `Operator` |
| `remote.dashboard.status` | 状态 | `Status` |
| `remote.dashboard.badge.reviewer` | Reviewer | `Reviewer` |
| `remote.dashboard.badge.grant` | Grant | `Grant` |
| `remote.dashboard.badge.verification` | Verification | `Verification` |
| `remote.dashboard.status.explain` | 状态来自 control-plane 数据；绿色仅表示字段取值，不等于已受保护。 | 当前无（target） |
| `remote.dashboard.cta.evidence` | 查看证据 | 当前无主按钮（target） |
| `remote.dashboard.evidence` | 证据 | `Evidence` |
| `remote.dashboard.evidence.empty` | 尚未记录证据。 | `No evidence is recorded yet.` |
| `remote.dashboard.next` | 1）核对仓库/operator；2）查看证据；3）查看审计日志。 | 当前无（target） |

### 4.5 Configuration（`/ui/config`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.config.title` | 配置 | `Configuration` |
| `remote.config.readonly` | 只读视图。此页面不会修改配置、审批或证据。 | `Read-only view. This page does not change configuration, approvals, or evidence.` |
| `remote.config.table.key` | 配置项 | 当前 table 无 `<thead>`（target header） |
| `remote.config.table.value` | 值 | 当前 table 无 `<thead>`（target header） |
| `remote.config.empty` | 没有可用的配置值。 | `No configuration values are available.` |
| `remote.config.cta.evidence` | 查看证据 | 当前无主按钮（target） |
| `remote.config.next` | 1）核对关键配置；2）查看证据；3）查看审计日志。 | 当前无（target） |

### 4.6 Evidence（`/ui/evidence`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.evidence.title` | 证据 | `Evidence` |
| `remote.evidence.verification` | 验证 | `Verification` |
| `remote.evidence.badge.reviewer` | Reviewer | `Reviewer` |
| `remote.evidence.badge.grant` | Grant | `Grant` |
| `remote.evidence.badge.verification` | Verification | `Verification` |
| `remote.evidence.list` | 证据 | `Evidence` |
| `remote.evidence.empty` | 尚未记录证据。 | `No evidence is recorded yet.` |
| `remote.evidence.digest` | Digest | `Digest` |
| `remote.evidence.cta.audit` | 查看审计日志 | `View audit log` |
| `remote.evidence.next` | 1）打开 evidence 链接；2）核对 Digest；3）查看审计日志。 | 当前无（target） |

### 4.7 Publication（`/ui/publication`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.publication.title` | 发布状态 | `Publication` |
| `remote.publication.note` | 只读 publication/证据视图。状态来自注入的 control-plane 数据；此页不能签名、mint permit、授权合并或修改 host state。 | 对应 `publication_note()` 英文 |
| `remote.publication.requests` | 发布请求 | `Publication requests` |
| `remote.publication.requests.empty` | 尚未记录发布请求。 | `No publication requests are recorded yet.` |
| `remote.publication.outcome` | 发布者结果 | `Publisher outcome` |
| `remote.publication.outcome.empty` | 尚未记录发布者结果。 | `No publisher outcome is recorded yet.` |
| `remote.publication.digests` | 证据与 permit | `Evidence and permit` |
| `remote.publication.digests.empty` | 尚未记录证据或 permit digest。 | `No evidence or permit digest is recorded yet.` |
| `remote.publication.decisions` | 最近决策 | `Recent decisions` |
| `remote.publication.decisions.empty` | 尚未记录最近决策。 | `No recent decisions are recorded yet.` |
| `remote.publication.reasons.empty` | 尚未记录原因。 | `No reasons are recorded.` |
| `remote.publication.cta.audit` | 查看审计日志 | `View audit log` |

Published/Status/Verdict/State 值使用 §3 的 tone 规则；`pending`、`action_required`、
`unknown` 为 neutral；`failed`/`blocking` 为 bad；`published`/`success` 为 good，
但仍不代表 merge authority。

### 4.8 Audit（`/ui/audit`）

| Key | zh-CN（target） | 当前 en（evidence） |
|---|---|---|
| `remote.audit.title` | 审计 | `Audit` |
| `remote.audit.events` | 审计事件 | `Audit events` |
| `remote.audit.empty` | 尚未记录审计事件。 | `No audit events are recorded yet.` |
| `remote.audit.seq` | 序号 | `Sequence` |
| `remote.audit.time` | 时间 | `Time` |
| `remote.audit.actor` | 操作者 | `Actor` |
| `remote.audit.action` | 动作 | `Action` |
| `remote.audit.target` | 目标 | `Target` |
| `remote.audit.result` | 结果 | `Result` |
| `remote.audit.digest` | Digest | `Digest` |
| `remote.audit.cta.dashboard` | 返回概览 | 当前无主按钮（target） |
| `remote.audit.next` | 1）查看最近事件；2）对照 Digest；3）返回概览。 | 当前无（target） |

## 5. 错误码与恢复矩阵

所有错误都是固定页面；没有 JS 重试按钮。`Reference:` 是支持定位用的弱化文本，
不是错误详情。

| code | HTTP | zh-CN 标题 | zh-CN 解释 | 当前 en（evidence） | 恢复/下一步 |
|---|---:|---|---|---|---|
| `unauthenticated` | 401 | 需要登录 | 查看此页面需要有效 session。 | `Sign in required` / `A valid session is required to view this page.` | 重新登录；session 可能已过期 |
| `tenant_denied` | 403 | 未授权 | 此 session 未获此部署授权。 | `Not authorized` / `This session is not authorized for the deployment.` | 确认绑定 operator/org/repo；无 tenant 切换 |
| `origin_rejected` | 403 | 请求被拒绝 | 请求 origin 不允许。 | `Request rejected` / `The request origin is not allowed.` | 从部署的 HTTPS origin 重试 |
| `csrf_invalid` | 403 | 退出被拒绝 | CSRF token 无效。 | `Sign-out rejected` / `The CSRF token is invalid.` | 刷新页面后重试 |
| `store_unavailable` | 503 | 暂不可用 | control-plane store 不可用。 | `Unavailable` / `The control-plane store is unavailable.` | 部署者检查 store/volume；稍后重试 |
| `internal_error` | 500 | 暂不可用 | 请求无法完成。 | `Unavailable` / `The request could not be completed.` | 携带 Reference 联系部署者 |
| `login_unavailable` | 500 | 登录不可用 | 无法开始登录。 | `Sign-in unavailable` / `Sign-in could not be started.` | 返回登录重试；部署者检查 OAuth 配置 |
| `oauth_denied` | 400 | 登录未完成 | OAuth 登录未完成。 | `Sign-in not completed` / `OAuth login was not completed.` | 返回登录，重新授权 |
| `state_expired` | 400 | 登录已过期 | OAuth state 已过期，请重新登录。 | `Sign-in expired` / `OAuth state expired. Start sign-in again.` | 返回登录；检查系统时间 |
| `state_replayed` | 400 | 登录已使用 | OAuth state 已被使用，请重新登录。 | `Sign-in already used` / `OAuth state was already used. Start sign-in again.` | 不要复用旧 callback URL |
| `state_mismatch` | 400 | 登录被拒绝 | OAuth state 被拒绝，请重新登录。 | `Sign-in rejected` / `OAuth state was rejected. Start sign-in again.` | 从 `/ui/login` 重新开始 |
| `callback_invalid` | 400 | 登录被拒绝 | OAuth callback 无效。 | `Sign-in rejected` / `OAuth callback is invalid.` | 检查 callback URL 是否精确匹配 |
| `session_unavailable` | 500 | 登录失败 | 无法签发 session。 | `Sign-in failed` / `A session could not be issued.` | 检查 session backend/store |
| `exchange_failed` | 502 | 登录失败 | OAuth code exchange 失败。 | `Sign-in failed` / `OAuth code exchange failed.` | 检查网络/部署配置后重试 |
| `identity_invalid` | 502 | 登录失败 | OAuth identity 无效。 | `Sign-in failed` / `OAuth identity is invalid.` | 确认 GitHub 账号可返回 operator id |
| `audit_unavailable` | 500 | 登录失败 | 无法记录登录审计。 | `Sign-in failed` / `The login could not be recorded.` | 检查 audit/store；不会签发 session |
| `internal_error`（callback 路径） | 500 | 登录失败 | 请求无法完成。 | `Sign-in failed` / `The request could not be completed.` | 重试；携带 Reference |

补充：

- Callback 的 `tenant_denied` 文案是 “This identity is not authorized for the deployment.”，
  页面级的 `tenant_denied` 是 “This session is not authorized…”。目标中文可统一为
  “此身份/会话未获此部署授权”，但必须保持“无 tenant 切换”。
- `state_expired` 与 session expired 不是同一个状态：前者是 OAuth state（400），后者当前
  落为 `unauthenticated`（401），用户只能“重新登录”。若产品需要区分，需 UI 消费
  `SessionExpiredError`；当前未实现。
- `origin_rejected` 可能出现在 `/ui/login/start`、`/ui/callback`、logout；文案一致，
  不暴露允许的 origin 列表。
- `store_unavailable` 不得渲染 SQLite 路径、文件名、object URI 或异常文本。

## 6. 状态矩阵

| 状态 | 触发 | 页面 | 目标文案 | 主行动 | 禁止 |
|---|---|---|---|---|---|
| anonymous | 无 session | Login | 登录 + GitHub 说明 | 使用 GitHub 继续 | 显示 tenant 数据 |
| authenticated | 有效绑定 session | Login → 303 | 无 | 概览 | 停留登录页 |
| loading | 整页请求 | 所有页 | 浏览器加载态 | — | 编造 spinner/skeleton |
| empty evidence | 无 evidence | Dashboard/Evidence | 尚未记录证据。 | 查看证据/审计 | 绿色 verified |
| empty audit | 无 audit events | Audit | 尚未记录审计事件。 | 返回概览 | 隐藏空态 |
| empty config | reader 返回空 | Configuration | 没有可用的配置值。 | 查看证据 | 显示空白表格 |
| configured-not-verified | 有配置、无 verified evidence | Dashboard/Config | 已配置，尚未验证（目标） | 查看证据 | 写成已受保护 |
| verified | verification=verified 且有 evidence | Dashboard/Evidence | 已验证；仍不等于已受保护 | 查看证据 | 写成 protected |
| protected | 需要新鲜 protection snapshot + required checks + evidence | 当前不可表达 | 当前不得显示 | — | 仅凭三个 badge 显示 |
| blocked | bad vocabulary | Dashboard/Evidence | 存在阻止项（目标） | 查看证据 | 只显示红色 |
| expired (OAuth state) | state TTL 超时 | Callback error | 登录已过期 | 返回登录 | 自动重放 |
| expired (session) | session idle/absolute TTL 超时 | Error | 需要登录（当前不区分） | 重新登录 | 静默刷新 |
| permission denied | tenant/operator/repo 不匹配 | Error | 未授权 | 返回登录 | tenant 切换/申请入口 |
| network error | 请求失败/断网 | 浏览器级 | 无 app 文案 | 重试 | 伪造内部错误页 |
| store unavailable | store closed/read fail | Error | 暂不可用 | 返回登录 | 路径/堆栈 |
| target/unsupported | UI disabled、非 GitHub forge、未实现能力 | 404/无 UI | 无 | 部署者/CLI/webhook | 多租户/HA/production 文案 |

**configured / verified / protected 的文案规则**：

1. `configured` 只能写“已配置”或 neutral；不得用绿色。
2. `verified` 只能写“已验证”，并链接 Evidence；不得写“已受保护”。
3. `protected` 当前没有 data contract；在新增 `protection_snapshot`、`required_checks`、
   `evidence_freshness` 等字段并通过验收前，禁止渲染该词。
4. 任何“绿色”都必须同时有文字状态与 evidence 入口；没有 evidence 时不得显示绿色。

## 7. Handoff 矩阵

Remote UI 是只读面；handoff 必须明确“UI 不执行”，而不是隐藏执行。

| 问题/动作 | UI 表面 | Handoff | 执行者 | UI 不得 |
|---|---|---|---|---|
| GitHub 授权 | Login CTA → `/ui/login/start` | 在 GitHub 完成 OAuth；callback 必须 `https://<host>/ui/callback` | 用户/operator | 接收或显示 GitHub token |
| callback/state 失败 | Callback error | 重新从 `/ui/login` 开始；部署者检查 OAuth App callback、HTTPS origin、系统时间 | 用户/部署者 | 显示 code/state/secret/堆栈 |
| tenant/operator/repo 不匹配 | `tenant_denied` 403 | 确认 `CHANGE_HARNESS_TENANT_ID`、`EXPECTED_REPO`、`EXPECTED_OPERATOR`/org 绑定；使用绑定账号 | 部署者/用户 | tenant/repo 切换、跨租户申请 |
| session 过期 | `unauthenticated` 401 | 重新登录；部署者检查 session TTL/store | 用户/部署者 | 自动续期或静默重试 |
| store 不可用 | `store_unavailable` 503 | 检查 SQLite path、volume、权限、磁盘、schema | 部署者 | 显示路径/文件名/堆栈 |
| evidence 为空 | Empty state | 检查 webhook 摄取、store evidence reader、数据链路 | 部署者 | 手动上传/写入 evidence |
| evidence 外部链接 | Evidence item | 在 GitHub/对象存储打开；`rel="noreferrer noopener"` | 用户 | 在 UI 内嵌远程图片/脚本 |
| config 为空 | Empty state | 检查 config snapshot/store；默认 metadata 只显示非 secret 字段 | 部署者 | 配置编辑/保存 |
| audit 为空 | Empty state | 检查 audit reader/store、login/logout 是否发生 | 部署者 | 写入/删除/导出 audit |
| logout | `POST /ui/logout` + CSRF | 刷新页面后重试；部署者检查 origin 配置 | 用户/部署者 | GET logout、无 CSRF 退出 |
| UI disabled | 404 | 部署者设置 `CHANGE_HARNESS_REMOTE_UI` 并使 UI 成功构建 | 部署者 | 伪造“即将上线”页 |
| 非 GitHub forge | 无 UI login | 使用 CLI/webhook/status publication；新增 forge 需 adapter + tests | 部署者 | 声称 GitLab/Gerrit UI |
| multi-tenant/HA | 无 UI | 不在当前范围；需要新的授权模型/共享 store | owner | 用文案暗示已支持 |

## 8. 可访问性与本地化文案要求

- **Language**：中文页面必须 `lang="zh-CN"`；当前实现是 `lang="en"` + 英文硬编码。
  技术标识符保持英文，不翻译 route、header、字段名。
- **Label**：链接/按钮使用动作动词；不用“点击这里”。`Sign out` 的 accessible name 为
  “退出登录”；`Continue with GitHub` 为“使用 GitHub 继续”。
- **Status**：badge 文本必须可读；颜色只是辅助。`unknown` 必须读作“未知”，不能读成
  空字符串。
- **Errors**：`h1` + 原因 + `Reference:`；Reference 不是错误详情。整页加载后目标把焦点
  放到 `h1`；当前无 JS/live region。
- **Numbers/identifiers**：sequence、Digest、repo、operator 原样显示；不要用 `title`
  属性替代可见文本。
- **Length**：中文文案保持短句；错误解释不超过两句；主 CTA 不超过 8 个汉字（GitHub 除外）。
- **No dark patterns**：不使用“安全”“已保护”“生产就绪”作为装饰性 copy。
- **No silent divergence**：Remote UI 与 local console 共享术语（repo、operator、
  evidence、verification、Digest），但 Remote UI 不复制 local console 的本地写操作文案。

## 9. 文案验收

- **代码断言（当前英文，未在本文运行）**：
  - `test_login_landing_renders_a_sign_in_link` 断言 `Sign in`、`Continue with GitHub`。
  - `test_dashboard_empty_evidence_state` 断言 `No evidence is recorded yet.` 与 `unknown`。
  - `test_config_page_is_read_only` 断言 `Read-only view` 且无 form/textarea。
  - `test_evidence_page_lists_links_and_empty_state` 断言 evidence/empty。
  - `test_audit_empty_and_missing_store_fallbacks` 断言 `No audit events are recorded yet.`。
  - `test_store_unavailable_and_paths_are_not_rendered` 断言 `Reference: store_unavailable`
    且无路径。
- **若切换到 zh-CN**：上述英文断言必须同步改为 key/翻译断言；在 i18n 落地前，不能把
  本文中文文案当作已实现。切换后需新增 `lang="zh-CN"`、中文标点、长度/换行检查。
- **安全检查**：所有页面/错误/日志中不得出现 client secret、state secret、session secret、
  code、state、session token、CSRF token、绝对路径、数据库文件名、object URI。
- **禁用词检查**：禁止出现“已受保护/Protected/Production/High availability/Multi-tenant”
  作为当前能力；除非有对应数据、证据和明确 release claim。
- **视觉/朗读验收**：Playwright 1280/768/390 + axe + 键盘 + 200% zoom；当前
  **visual unverified**（无 live instance，无截图）。
- **状态 fixture**：anonymous、authenticated、state expired/replay、oauth denied、
  exchange/identity failure、audit failure、tenant denied、session expired、store closed、
  empty config/evidence/audit、blocked/verified/unknown badge。每个 fixture 断言标题、
  解释、主 CTA、Reference 与“不泄露 secret/path”。

## 10. 非声明与未支持

- 不声明 multi-tenant Remote UI、跨租户 admin、GitLab/Gerrit UI、HA、PostgreSQL/
  Redis/queue runtime、跨 replica revocation、production traffic 或 production deployment。
- 不声明 GitHub App install/bind、`/v1` API、live OAuth traffic 或 §6.3 acceptance gates
  已完成；这些在 `docs/design/control-plane/final-control-plane-service.md` §9 中仍为
  not implemented/live。
- 不声明 UI 能 approve、sign、mint permit、merge、修改 config/evidence/audit。
- 没有 live instance 时，不生成、引用或暗示任何 Remote UI 截图。

## 11. 参考

- [remote-ui.md](remote-ui.md)：页面、布局、状态、安全、响应式、可访问性与验收。
- `docs/operations/control-plane-remote-ui.md`：部署、OAuth、single-tenant、single-instance。
- `docs/design/control-plane/final-control-plane-service.md` §9：实现状态与 non-claims。
- `services/control-plane/src/control_plane/remote_ui/assets.py`：当前英文文案与 HTML 片段。
- `services/control-plane/src/control_plane/remote_ui/web.py`：错误码、session、CSRF、origin。
- `services/control-plane/tests/test_control_plane_web.py`：文案/状态/安全测试证据。
- `docs/operations/release-channels.md`：release freeze 与 non-claims。
