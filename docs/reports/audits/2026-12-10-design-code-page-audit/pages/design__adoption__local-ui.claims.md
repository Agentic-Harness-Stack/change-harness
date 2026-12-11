# Page audit: docs/design/adoption/local-ui.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (implemented v1 product baseline plus target/current-live split around the required check)
Audit state: claims-extracted
Doc reader: batch3-doc-2 (Doc Reader)
Code verifier: pending

## Scope notes

- The page declares status "已实现（v1 …），2026-12-10 核对" (L3); most claims are presented as current implementation behavior.
- C06-C07 are mixed: one condition is marked target and another says the current live ruleset has not enforced it.
- Chinese quotes are reproduced verbatim. Table rows are flattened with escaped pipes where needed.
- No code-agreement judgment is made in this file; Status and Evidence are left for the Code Verifier.

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C01 | "状态：已实现（v1 单列产品界面；代码在 `src/change_harness/local_ui/`），2026-12-10 核对。" (L3) | status/path | current | candidate: `src/change_harness/local_ui/`; `ch ui` command path | pending | Status date and implementation location are testable. |
| C02 | "不变量：裁决仍由 `policy`/`verify`/`permit`/ledger 产生；控制台不读 token，不创建 App/secret/root，不执行合并。" (L6-L7) | authority/behavior | current | candidate: local UI decision path; token access; merge path | pending | Negative boundary claims (no token, no App/secret/root creation, no merge). |
| C03 | "打开 `ch ui` 默认进入**当前目录仓库的概览**。" / "没有仓库时显示“添加仓库”空态。" / "多仓库通过顶部 switcher 切换；“全部仓库”是二级页，不是默认首页。" (L18-L20) | behavior/order | current | candidate: `ch ui` startup route; workspace empty state; repo switcher | pending | Default landing and navigation hierarchy are testable. |
| C04 | "\| 未接入 \| 无 `change-harness.yaml` \| 开始接入 \|" through "\| 需处理 \| 快照有失败项、过期或漂移 \| 修复问题 \|" (L25-L30) | state-machine/count | current | candidate: four-state derivation; state labels and primary actions | pending | Four states, predicates, and primary button labels. |
| C05 | "“已受保护”必须同时满足：" / "1. config 有效" / "2. `root/apps.yaml` 中两个 App 条目含 `app_id`/`installation_id`；安装状态与权限验证为 target，当前快照不调用 GitHub" / "3. `admission` environment + 10 个 secret 名称存在" (L32-L36) | fields/counts/behavior | current + target | candidate: protection state derivation; `root/apps.yaml`; admission environment secrets | pending | Two App entries with two fields; exactly ten secret names; GitHub is not called by the current snapshot. |
| C06 | "**target:** required check `change-harness/verdict` 生效；当前 live ruleset 尚未强制该 check，因此当前 v1 不得把“已受保护”建立在它之上。" (L38) | live status/target | current (live) + target | candidate: GitHub ruleset; `change-harness/verdict` required check; protection state logic | pending | Explicit live-ruleset gap; target check name. |
| C07 | "6. 正 canary 已合并" / "7. 反 canary 被拒绝" / "8. 保护快照未过期" / "“已配置”不等于“已受保护”。" (L39-L43) | behavior/count | current | candidate: canary reports; protection snapshot freshness; state derivation | pending | Positive and negative canary are separate conditions; snapshot freshness. |
| C08 | "**待验证**：本地配置/App/root 已存在，但没有有效保护快照；主按钮是“运行保护检查”。" / "**部署实例**：本仓库/self-hosted 树；不提供消费者接入，只读查看。" (L45-L47) | behavior/state | current | candidate: UI state derivation; self-hosted marker; read-only rendering | pending | Two display-only substates. |
| C09 | "第一屏只保留五项：" / "1. 仓库名 + 状态 + 最近检查时间" / "5. “保护依据”摘要：最近 canary、required check、Root/信任" (L51-L57) | UI/count | current | candidate: overview API/rendering | pending | Exactly five first-screen items; summary contents. |
| C10 | "四阶段，已完成折叠，只展开当前阶段：" / stage 1 "检测仓库、确认验证命令、写入本地脚手架" / stage 2 "两个 App、environment、secrets" / stage 3 "signing key、离线 root ceremony、导入验证" / stage 4 "required check、正/反 canary、保护快照" (L63-L70) | workflow/order | current | candidate: setup API and UI stages; scaffold action; handoff paths | pending | Four ordered stages and their task sets. |
| C11 | "安全动作必须“预览并写入”，显示将写/不会写。" / "敏感动作只提供“复制命令”/“打开终端步骤”，执行后“我已执行，重新检查”。" / "不提供 root/App/secret 的“执行”按钮。" / "老仓库第 1 步先“检查已有配置”，显示复用/修复/冲突；不覆盖已有 App/secret/root/ruleset。" (L72-L75) | permissions/behavior | current | candidate: scaffold preview; setup action controls; old-repo reconcile path | pending | Preview-before-write, command-copy-only sensitive actions, no execute buttons, no overwrite. |
| C12 | "第一层是三条摘要：" / "- 裁决：最近事件、条数、是否已验证" / "- 就绪：本地/远程状态、最后验证" / "- 信任：凭据/App/root 的已验证/缺失/过期" (L79-L83) | UI/fields | current | candidate: evidence API and summary rendering | pending | Three summaries and their field sets. |
| C13 | "ch protection refresh" / "ch protection status [--json]" (L96-L97) | command | current | candidate: `ch protection` CLI | pending | Exact subcommands and optional JSON flag. |
| C14 | "`refresh` 执行本地检查、远程 readiness（有 token 时）、root 验证、rules/settings 检查，并读取可选的 canary 报告。" (L100-L101) | behavior/scope | current | candidate: protection refresh implementation; remote readiness; rules/settings checks | pending | Four check families plus optional canary report. |
| C15 | "快照写入 `$XDG_STATE_HOME/change-harness/repos/<repo_id>/protection.json`（默认 `~/.local/state/...`），原子写、0600、不含 secret。" (L102-L103) | path/security | current | candidate: protection snapshot writer; XDG state path; file mode | pending | Exact path template, default root, atomic write, 0600, no secret. |
| C16 | "默认 24h 过期；过期后 UI 降级为“需处理”。" / "UI 只读快照；缺失/过期/失败都不显示“已受保护”。" (L104-L105) | timing/live status | current | candidate: snapshot expiry logic; UI state derivation | pending | 24h default and fail-closed display. |
| C17 | "\| GET \| `/api/v1/workspace` \| 工作区与仓库列表 \|" through "\| POST \| `/api/v1/workspace/active` \| 切换 active repo \|" (L109-L123) | API/paths/count | current | candidate: local UI HTTP routes | pending | Thirteen routes across workspace, repo read views, and two POST actions. |
| C18 | "所有 `/api/*` 需要 bearer token；POST 还需要同源 Origin、`application/json`、64 KiB 上限。浏览器不接收 token/App 私钥/passphrase/root 材料。" (L125-L126) | permissions/limits | current | candidate: API auth middleware; origin/content-type/body-size checks; browser payloads | pending | Bearer token on all API routes; three POST constraints; secret material never sent to browser. |
| C19 | "只绑定 `127.0.0.1`。" / "token 只在 URL fragment → `sessionStorage`，不写 cookie/query。" / "仓库路由只接受 workspace registry 中的 repo ID，不接受客户端路径。" / "唯一仓库写入是显式预览后的本地脚手架；不创建 App/secret/root，不联网。" / "保护快照是本地观测缓存，不是签名授权；同一用户的本地 agent 仍可能修改它。" (L130-L136) | security/authority | current | candidate: bind address; token storage; repo-ID routing; scaffold write; snapshot trust model | pending | Six boundary properties, including snapshot's non-authoritative status. |
| C20 | "`tests/test_ui_server.py`：HTML/JS、路由、四状态、setup、evidence、scaffold、多 repo/IDOR、无 secret/绝对路径。" / "`tests/unit/admission/test_protection.py`：状态派生、快照读写、过期、无 secret。" / "Playwright：桌面/移动、当前仓库、切换、抽屉、中文、无 console error。" (L141-L145) | test inventory | current | candidate: `tests/test_ui_server.py`; `tests/unit/admission/test_protection.py`; Playwright specs | pending | Named test files and covered behaviors; acceptance claim. |

## Findings

- `C05`-`C07` are the page's key mixed claims: the UI must not treat the target required check as currently enforced.
- `C15`-`C16` give exact snapshot path/mode/expiry contracts suitable for direct comparison.
- `C17`-`C18` give route and request constraints; `C19` gives the security boundary.
- Design/implementation conflict (if any): not assessed by Doc Reader.
- Target claim that is correctly not implemented: C06's required-check condition is explicitly marked target and explicitly not currently enforced.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: pending
- `owner_decision`: no
- Next action: Code Verifier to compare C01-C20 against `src/change_harness/local_ui/`, protection code, CLI, and the named tests.
