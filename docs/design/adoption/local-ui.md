# 本机控制台（`ch ui`）：仓库接入与保护状态

> 状态：已实现（v1 单列产品界面；代码在 `src/change_harness/local_ui/`），2026-12-10 核对。
> 主用户：仓库负责人/接入者。
> 主任务：确认这个仓库是否受保护，并完成当前唯一需要的下一步。
> 不变量：裁决仍由 `policy`/`verify`/`permit`/ledger 产生；控制台不读 token、不接收
> 私钥/secret/root，不执行合并；GitHub App 仅通过 Manifest Flow 创建，仍需人类在 GitHub
> 点击 Install，凭据只进本地 SecretStore 引用。

## 1. 产品结构

```text
顶部栏：Change Harness · repo switcher · 添加仓库 · 全部仓库 · 帮助 · 刷新
区域：  概览 | 接入 | 证据
主内容：单列，max 880px
详情：  按需右侧抽屉，不常驻
```

- 打开 `ch ui` 默认进入**当前目录仓库的概览**。
- 没有仓库时显示“添加仓库”空态。
- 多仓库通过顶部 switcher 切换；“全部仓库”是二级页，不是默认首页。
- 中文 only；`root`、`App`、`ch` 命令、路径、`R0/C0` 等技术标识符保留英文。

### 2.1 添加仓库：URL 或本地路径

“添加仓库”只有一个主输入“仓库地址”，二选一：

- `https://github.com/owner/repo`、`https://gitlab.example/group/repo`、`ssh://...`、`git@...`：判定为托管仓库；本机后端校验 URL、clone 到状态目录，再读取本地检出。
- `/home/you/src/repo`、`~/src/repo`：判定为本地代码；直接纳管，不 clone、不覆盖。

URL 不做浏览器端 GitHub token 处理；私有仓库使用本机 git credential helper/SSH。clone 目标已存在且是同一仓库时可复用；指向不同仓库或非空非 git 目录时拒绝。添加成功后进入仓库概览；检测默认分支、CI、已有配置和接入状态，再显示“开始接入”。

检测页和接入准备页共用只读“验证配置（自动）”卡片：运行时/版本、依赖管理与锁文件、test/build/static 命令、CI 矩阵/检查、要求状态和执行环境都来自检测结果，不在页面内要求重新确认 profile 或 checks；来源与 digest 收进默认折叠的高级详情。字段缺失时显示“验证要求待补充”，无 test 时提示“可先 R0/shadow，R2 不启用”，不推测 Python/pytest。执行环境初始为“尚未绑定 runner”，页面不暗示测试在本机运行，也不声称保护已生效。

检测页和接入准备页还共用只读“CI 验证”摘要，前端只请求 `GET /api/v1/repos/{id}/ci-guidance`（端点或字段暂缺时不阻断主流程）：已有 CI 列出检测到的检查并标记“待绑定/已有候选”，不声称检查通过或分支保护生效；未发现 CI 时给出“生成推荐验证工作流 / 使用外部 CI / 稍后配置”，Gerrit 等 unsupported 平台只引导绑定外部 CI 而不伪造生成按钮；无测试命令或缺少验证要求时只提示“可先 R0/shadow，R2 不启用”。候选工作流仅在预览抽屉中展示路径、完整 YAML、前置条件与要求，并明确“预览不会写入任何文件”；只有候选 `write_supported` 为 true 且后端提供写入动作时才显示写入按钮，否则仅预览/复制。UI 不新增 root、reviewer、密钥或第二个保护分支控件。

“验证配置（自动）”的“配置检查”区还读取 `GET /api/v1/repos/{id}/repair-plan` 提供
“应用检测到的 CI 命令 / 修复验证命令”：预览抽屉展示精确前/后命令与剩余人工阻塞项
（例如 root/apps 占位），确认只提交预览令牌并仅替换验证配置档案中的精确 phase 命令
字段，不修改 root/、App 或密钥；成功后刷新检测/接入，剩余阻塞项与 CI 绑定完成前仍
不进入 R2/真实保护；没有已验证建议时禁用按钮并说明原因，不编造命令。

检测页的“Workflow 模板”状态来自只读 drift 检查：识别宿主仓库、尚未生成、当前模板、过旧模板和旧 inline layout，并检查模板版本标记、40 位 commit pin、旧 `*-reusable.yml` 文件及可变 GHCR tag。旧模板可点击“升级 Workflow 模板”进入预览/确认抽屉：预览列出精确 add/replace/delete 与前后 digest，确认令牌只允许新增/更新生成的 thin-caller workflow、删除已废弃 workflow，不修改 profile/config/root/App/secrets/ruleset；本地写入后仍需通过正常 PR 流程提交（受保护仓库/C0 改动需相应审批）。CLI 等价入口：`consumer_init --check-upgrade`（只读预览）与 `--apply-upgrade`（幂等应用）。

本地代码如果检测到 `origin`，提示可绑定托管平台；没有 remote 时显示“本地未托管”，不能据此声称已有远程保护。

保护分支在“接入 → 准备”页显示为唯一的“保护分支（base branch）”输入，默认取
`change-harness.yaml` 的显式 `branch`，否则取检测到的默认分支，再否则取 `main`；
操作员可以编辑。可选候选生成区不提供第二个分支输入，而是显示并消费同一个草稿值。
脚手架生成的 `change-harness.yaml`（`branch` 与 `environment.deployment_branch`）、
候选 `ruleset` 和 `base-ref` caller 都使用这个值；无效值或与已有配置冲突时失败关闭。
当前版本只保护一个分支，多分支是后续独立保护单元，不能用通配符假装支持。

## 2. 四状态

| 状态 | 判定 | 主按钮 |
|---|---|---|
| 未接入 | 无 `change-harness.yaml` | 开始接入 |
| 接入中 | 有配置，但保护快照缺失/不完整 | 继续接入 |
| 已受保护 | 快照新鲜，且 required checks 全部通过 | 查看保护详情 |
| 需处理 | 快照有失败项、过期或漂移 | 修复问题 |

“已受保护”必须同时满足：

1. config 有效
2. `root/apps.yaml` 中两个 App 条目含 `app_id`/`installation_id`；安装状态与权限验证为 target，当前快照不调用 GitHub
3. `admission` environment + 10 个 secret 名称存在
4. root policy 验证通过；evidence/permit 公钥存在性由 config/local UI 检查，快照不把它们当作已完成的密码学验证
5. **target:** required check `change-harness/verdict` 生效；当前 live ruleset 尚未强制该 check，因此当前 v1 不得把“已受保护”建立在它之上。
6. 正 canary 已合并
7. 反 canary 被拒绝
8. 保护快照未过期

“已配置”不等于“已受保护”。

显示层还有两个细分：
- **待验证**：本地配置/App/root 已存在，但没有有效保护快照；主按钮是“运行保护检查”。
- **部署实例**：本仓库/self-hosted 树；不提供消费者接入，只读查看。

## 3. 概览

第一屏只保留五项：

1. 仓库名 + 状态 + 最近检查时间
2. 一句状态解释
3. 唯一主按钮
4. “接下来”三条
5. “保护依据”摘要：最近 canary、required check、Root/信任

不放指标卡、最近裁决列表、完整检查表、账本或凭据明细；这些进“证据”或抽屉。

## 4. 接入

四阶段，已完成折叠，只展开当前阶段：

| 阶段 | 任务 | 操作 |
|---|---|---|
| 1 准备 | 检测仓库、确认验证命令、写入本地脚手架 | UI 安全动作：预览并写入 |
| 2 身份与凭据 | 创建准入身份 / 创建合并身份（host-neutral；GitHub Manifest Flow，GitLab/Gerrit 指南），随后 admission environment 与 reviewer 公钥/本机 reviewer 密钥生成 | 两个身份主行动；环境/评审/Install 交接；每席“生成本机 reviewer 密钥”自动填入公钥（私钥仅本机 SecretStore）；末尾 secondary 重新检查 |
| 3 Root 与密钥 | signing key、离线 root ceremony、导入验证 | 终端/离线交接 |
| 4 验证 | required check、正/反 canary、保护快照 | 终端交接 + 重新检查 |

- 安全动作必须“预览并写入”，显示将写/不会写。
- 敏感动作只提供“复制命令”/“打开终端步骤”，执行后“我已执行，重新检查”。
- 不提供 App ID/Installation ID/权限表/私钥/secret 的输入或“执行”按钮；GitHub 身份只
  暴露 `创建准入身份` / `创建合并身份`，Install 点击必须显式进行；环境与评审步骤与身份
  创建分开。
- 老仓库第 1 步先“检查已有配置”，显示复用/修复/冲突；不覆盖已有 App/secret/root/ruleset。

## 5. 证据

第一层是三条摘要：

- 裁决：最近事件、条数、是否已验证
- 就绪：本地/远程状态、最后验证
- 信任：凭据/App/root 的已验证/缺失/过期

点开后进入对应 section：

- 裁决列表 → 事件详情（证据、permit、ledger、结果树/合并提交）；未验证账本明确标注。
- 就绪检查表 + remote coverage。
- 信任与凭据元数据；不显示 secret 值。

## 6. 保护快照

UI 不读 GitHub token，因此不能从配置推断“受保护”。operator 在终端运行：

```bash
ch protection refresh
ch protection status [--json]
```

- `refresh` 执行本地检查、远程 readiness（有 token 时）、root 验证、rules/settings
  检查，并读取可选的 canary 报告。
- 快照写入 `$XDG_STATE_HOME/change-harness/repos/<repo_id>/protection.json`
  （默认 `~/.local/state/...`），原子写、0600、不含 secret。
- 默认 24h 过期；过期后 UI 降级为“需处理”。
- UI 只读快照；缺失/过期/失败都不显示“已受保护”。

## 7. API

| Method | Path | 作用 |
|---|---|---|
| GET | `/api/v1/workspace` | 工作区与仓库列表 |
| GET | `/api/v1/repos/{id}/overview` | 状态、解释、主行动、三条下一步、保护依据 |
| GET | `/api/v1/repos/{id}/setup` | 四阶段、当前任务、reconcile、安全动作 |
| GET | `/api/v1/repos/{id}/evidence` | 三条摘要 + 裁决/就绪/信任 |
| GET | `/api/v1/repos/{id}/protection` | 保护快照 |
| GET | `/api/v1/repos/{id}/r3` | R3 离线就绪预检（只读） |
| GET | `/api/v1/repos/{id}/adoption` | 采纳计划（本地 workflow，只读） |
| GET | `/api/v1/repos/{id}/ci-binding` | CI 绑定/观测（可带 `head_sha`；仅注入 transport 时读取 check-run） |
| GET | `/api/v1/repos/{id}/admissions` | 裁决列表 |
| GET | `/api/v1/repos/{id}/readiness` | 就绪检查 |
| GET | `/api/v1/repos/{id}/trust` | 信任元数据 |
| POST | `/api/v1/repos/{id}/actions/workflow-upgrade` | 预览/确认生成 workflow 模板升级：`preview:true` 返回变更/digest/一次性令牌；确认仅写白名单 workflow 文件并删除废弃 inline/reusable 文件；不改 profile/root/App/secrets/ruleset |
| GET | `/api/v1/repos/{id}/root-approvals` | 只读等待 root 审批的 C0 PR inbox；仅返回命令交接，不接收 root 密钥 |
| POST | `/api/v1/repos/{id}/actions/scaffold` | 预览/写入本地脚手架 |
| POST | `/api/v1/repos/{id}/actions/ci-binding` | 预览/确认非 secret CI 绑定（仅本地状态，不改仓库/不启用保护） |
| POST | `/api/v1/repos/{id}/actions/reviewer-keygen` | 为单个本地 reviewer 席位生成 ECDSA P-256 密钥：请求仅 `seat`/`replace`；私钥只写入本机 SecretStore（0600），响应仅 `public_key`/`key_id`/`status`；已有公钥/本机密钥须 `replace:true`；无 OpenSSL 等失败关闭返回中文错误；不写仓库 |
| POST | `/api/v1/repos/{id}/actions/provider-credentials` | 仅接收 `provider` 与 `api_key`，把 Kilo Cloud / WorkBuddy personal API key 写入本机 SecretStore（稳定引用名），响应仅返回 provider、GitHub secret 名、runtime env 名与引用，绝不返回或记录 key 值；未知 provider/字段失败关闭 |
| GET | `/api/v1/repos/{id}/identity/environment` | 只读不透明 admission 环境/密钥同步状态（无 secret 值）；含 reviewer plan 要求的 provider/reviewer 密钥映射与 `CODEBUDDY_INTERNET_ENVIRONMENT` 变量名 |
| POST | `/api/v1/repos/{id}/identity/environment/sync` | 预览/确认 admission 环境与映射密钥/变量同步（`preview_token` 绑定，不使用浏览器 token/secret 值）；保留原 10 个 secret 流程并按 reviewer provider/runner 合同增量映射 |
| POST | `/api/v1/workspace/repos` | 添加仓库：接受 `source` URL 或绝对路径；URL 由本机 clone |
| POST | `/api/v1/workspace/active` | 切换 active repo |

所有 `/api/*` 需要 bearer token；POST 还需要同源 Origin、`application/json`、
64 KiB 上限。浏览器不接收 token/App 私钥/passphrase/root 材料。

## 8. 安全边界

- 只绑定 `127.0.0.1`。
- token 只在 URL fragment → `sessionStorage`，不写 cookie/query。
- 仓库路由只接受 workspace registry 中的 repo ID，不接受客户端路径。
- 路径脱敏；文件读取有 symlink/大小限制；账本明确“未验证”。
- 仓库写入只有显式预览后的本地脚手架、兼容的非 secret `root/apps.yaml` 登记动作，以及
  GitHub 身份回调自动记录非 secret slug/App ID/Installation ID；不接收用户输入私钥/secret/root。
  CI binding 只写仓库外的本地非 secret 状态（预览 token 确认，0600），不改仓库文件、
  不启用保护/required checks、不声称通过。
- 本机 reviewer 密钥生成（`POST .../actions/reviewer-keygen`）由后端使用内部 OpenSSL 助手为单个
  local/self-hosted runner 席位（provider-agnostic，适配器由用户选择）生成 ECDSA P-256 密钥对；私钥只进本地 `SecretStore`
  （当前 0600 文件 fallback，目录 0700），绝不返回浏览器/响应/日志，绝不写入仓库；响应仅
  `public_key`/`key_id`/`status`。已有公钥或本机密钥时必须显式 replace/rotation（`replace:true`），
  生成材料跨席位唯一；重复、无效生成器或缺少 OpenSSL 时失败关闭并返回清晰中文错误，不覆盖
  任何 secret/元数据、不写仓库。公钥 PEM 兼容现有 `reviewerPublicKeyError`/cosign 验证路径。
- Reviewer UI Provider/适配器为用户可选列表与可选模板（不固定要求 Kilo/WorkBuddy 等供应商）：
  本地/自托管 Agent 框架（command，模型/API key 由 Agent 内管理）、供应商托管 Agent API
  （http-json，模型由供应商管理且不作为必填字段，凭据仅经本机安全输入/keyring）、可选低保障
  Raw-model API（base URL+model+key，非 Agent 框架，非默认）；`runner_location=remote` 的席位
  隐藏本机 keygen，使用非 secret 邀请/加入流程由远端生成并仅返回 `.pub` 公钥。高级
  vendor/model_family/framework/context/signing 由 Provider 预设派生或折叠，不强制用户填写。
  后端 provider/runner 合同（`change_harness.hosts.reviewer_providers`）默认 cloud/HTTP 与
  `workbuddy-code-cli`/`kilo-cloud` 为 `runner_location=github-actions`，`local-agent` 保持
  `local`；`workbuddy-code-cli` 为个人 Code CLI 路径，只要求个人 API key（`ck_...`），不要求也不
  接受 Enterprise ID/Agent ID/Session ID；`workbuddy-managed-agent` 作为独立可选适配器仅在
  自身 provider 下要求这些字段。`/config` 与 setup `plan_defaults` 暴露 provider presets。
- Environment sync 在原 10 个 admission secret 之外，按已写入的 `.change-harness/reviewer-plan.json`
  增量映射 `CHANGE_HARNESS_KILO_API_KEY`、`CHANGE_HARNESS_WORKBUDDY_API_KEY` 与每个
  `github-actions` 席位的 `CHANGE_HARNESS_REVIEWER_<SEAT>_PRIVATE_KEY`，并为 WorkBuddy Code CLI
  写入非 secret 变量 `CODEBUDDY_INTERNET_ENVIRONMENT=internal`；缺失 API 凭据或 reviewer 密钥
  作为 blocker 报告且不编造值。preview/confirm/idempotency 与旧 10-secret 流程保持兼容；响应、
  日志、审计记录与仓库计划均不含 secret 值。
  剩余设计假设：供应商标识/凭据的本机安全输入/keyring 流程与 raw-model endpoint/model 字段
  尚未完全进入前端 plan schema；本切片仅提供后端凭据存入口与合同。
- 状态/仓库视图默认不联网；仅 GitHub Manifest loopback 回调以及显式注入只读
  `ci_transport`/`ci_token_provider` 时的 CI check-run 观测访问 GitHub API（测试用离线
  fake）；私钥等只进本地 `SecretStore` 引用（当前为 0600 文件 fallback，未接
  OS keychain/vault，已文档化）。CI 绑定 GET 只有在匹配 head SHA、期望 check 名、
  App/installation 身份和成功 conclusion 时才标记 `evidence_obs=observed`；GitLab 仅
  契约、Gerrit 不支持，均不伪造 check-run。
- 状态/仓库视图不联网；仅 GitHub Manifest loopback 回调交换访问 GitHub API（注入
  `HttpTransport`，测试用离线 fake）；私钥等只进本地 `SecretStore` 引用（当前为
  0600 文件 fallback，未接 OS keychain/vault，已文档化）。admission 环境/密钥同步的
  预览只读，确认通过本机已授权的 `gh` CLI transport 写环境/分支策略并在 stdin 传值，
  不返回 token/secret 值、不在 argv/日志留值，且从不声称 protected/verified；缺失的
  App 私钥拒绝确认，缺失的 evidence/permit 签名值只报告不编造。
- 单机单用户单 token；未来 hosted 必须重新设计 per-repo 授权。
- 保护快照是本地观测缓存，不是签名授权；同一用户的本地 agent 仍可能修改它。
  真正的保护来自 GitHub required check、root 验证和 ledger，而不是 UI 的徽章。

## 9. 验收

- `tests/integration/ui/test_ui_reviewer_keygen.py`：本机 reviewer 密钥生成 API/Service（唯一性、
  公开字段响应、无私钥泄露、重复/显式 replace、无效/缺少 OpenSSL 失败关闭、预览无写入、
  SecretStore 0600/0700 权限）与 Playwright reviewer-onboarding 生成/自动填充/状态/无私钥输入。
- `tests/integration/ui/test_ui_server.py`：HTML/JS、路由、四状态、setup、evidence、scaffold、
  多 repo/IDOR、无 secret/绝对路径。
- `tests/integration/ui/test_ui_identity_provisioning.py`：identity 数据、占位/状态转换、
  两角色权限/secret 分离、回调 state/CSRF/重放拒绝、无 secret 泄露、GitLab/Gerrit 指南。
- `tests/integration/ui/test_local_ui_ci_binding.py`：CI binding 预览/确认、无 secret
  状态、awaiting_auth/observed/mismatch/error、注入 transport/token、head SHA 查询、
  GitLab 契约/Gerrit 不支持。
- `tests/unit/hosts/test_ci_binding.py`：GitHub check-run 观测抽象、App/installation
  校验、缺失 check、API 错误、无 secret 泄露和 host support 声明。
- `tests/integration/ui/test_ui_environment_secret_sync.py`：admission 环境/密钥同步预览
  无写入、确认、缺失 auth/repo/branch/identity/secret、命令失败、无 secret 泄露与幂等重跑；
  `tests/unit/hosts/test_environment_secret_sync.py` 与
  `tests/unit/hosts/test_github_admin_transport.py` 覆盖 domain 与 `gh` transport。
- `tests/integration/ui/test_ui_environment_sync_github_actions.py`、
  `tests/unit/hosts/test_environment_secret_sync_github_actions.py` 与
  `tests/unit/review/test_reviewer_providers.py`：最小 WorkBuddy CLI/Kilo Cloud 配置、provider/
  runner 兼容性、secret 名称到 runtime env 映射、缺失/重复 blocker、provider credential 入口、
  无 secret 泄露、旧 10-secret 流程与 legacy Managed Agent 行为。
- `tests/integration/ui/test_local_ui_ci_binding_ui.py` 与
  `tests/integration/ui/test_local_ui_environment_sync_ui.py`：前端契约守卫（候选/观测
  分离、中文 auth/错误、预览令牌、环境同步状态、无 secret 输入/泄露、无虚假保护声明）。
- `tests/ui/production/identity-wizard.spec.ts`：真实向导顺序、两个主行动、无输入框、
  状态与无 protected claim。
- `tests/ui/production/ci-binding.spec.ts`：真实服务器 + 离线 fake：候选 vs 观测、绑定/观测、
  无 auth、错误、GitLab 不支持与无候选阻塞、无 secret/保护/claim 泄露。
- `tests/ui/production/environment-sync.spec.ts`：真实服务器 + 离线 fake：secret 名称
  可用/缺失/已同步、预览/确认与幂等重跑、缺签名密钥部分同步、缺必需 App 密钥禁用确认、
  无 gh auth 中文指引、非 GitHub 禁用、无 secret 值/文件泄露、无保护/R2 声明。
- `tests/ui/fixtures/ci_sync_ui_fixture.py`：CI/env 离线 fake 与 marker 校验夹具。
- `tests/unit/admission/test_protection.py`：状态派生、快照读写、过期、无 secret。
- `ch onboard`/docs 测试继续通过。
- Playwright（target；当前仓库没有该套件）：桌面/移动、当前仓库、切换、抽屉、中文、无 console error。

## 10. 与其他文档

- [Console information architecture](../history/console-ia.md)：历史 IA 研究；v1 外壳
  已收敛为顶部栏 + 单列 + 抽屉，本文是实现基线。
- [Setup experience](../history/setup-experience.md)：接入安全边界和凭据矩阵仍有效；
  线性 12 步被四阶段清单取代。
- [Design references](../research/design-references.md)：参考产品的信息层级仍适用；v1
  不采用常驻三栏。
- [UI design specs](../ui/README.md)：页面清单、布局/内容规格、设计系统、a11y 与测试计划。
