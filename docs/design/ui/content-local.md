# 本机控制台文案与术语基线（zh-CN，v1 历史）

> 状态：**v1 历史文案基线（2026-12-10）**。本文记录 `ch ui` v1 顶栏外壳的文案，
> 仅供历史对照；它不是 `74b3f62` 的现状，也不是 target 设计。当前实现已迁移到
> UI v2 外壳，实际文案以 `src/change_harness/local_ui/assets/app.js` 与
> [product-system-v2](product-system-v2/README.md) 为准。
> 配套：[local-console.md](local-console.md)。原文只覆盖 `ch ui` v1 的文案矩阵与
> 术语表，不覆盖 CLI 文案，也不构成 production/远程控制台声明。
> 原事实来源：`src/change_harness/local_ui/assets/app.js`、`index.html`、`api.py`、
> `workspace.py`，以及 `tests/integration/ui/*`。2026-12-10 核对；2026-12-13
> 冻结为历史文档。

## 1. 语言与语气

- 主体语言：简体中文（`zh-CN`）。
- 保留英文的技术词：`Change Harness`、`root`、`App`、`admission`、`environment`、
  `required check`、`canary`、`ledger`、`permit`、`verdict`、`R0/R1/R3/C0`、`ch` 命令、
  文件名/路径/字段名/digest/sha。
- 语气：事实、克制、可执行；不营销、不承诺、不吓唬。
- 一个界面只说一件事：状态 + 原因 + 唯一下一步。
- 不使用“我们”“我们认为”；用“本页”“控制台”“保护快照”。
- 不用“安全”“保证”“100%”“生产可用”等绝对化承诺；改为“只读”“未验证”“本地观测”。
- 不把“已配置”写成“已受保护”；不把“本地快照”写成“签名授权”。
- 错误文案给原因与动作，不贴 traceback、不贴绝对路径、不回显 token/secret。
- 按钮用动宾结构（`添加仓库`、`预览并写入`、`查看证据`）；状态用名词/形容词
  （`未接入`、`待验证`、`需处理`）。

## 2. 术语表

| 中文 | English / 技术标识 | 用法 | 不要写成 |
|---|---|---|---|
| 本机控制台 | local console / `ch ui` | 产品名 | 云端控制台、Web 平台 |
| 仓库 | repo / repository | 泛指 | 项目、代码库（可偶用“仓库”） |
| 工作区 | workspace | 本机 registry 的仓库集合 | 组织、团队空间 |
| 仓库切换器 | repo switcher | topbar 控件 | 项目选择器 |
| 概览 | Overview | 区域名 | 首页、仪表盘 |
| 接入 | Setup / onboarding | 区域名 | 安装、配置向导 |
| 证据 | Evidence | 区域名 | 审计、报表 |
| 保护 | Protection | 区域名 / 快照语义 | 安全防护、防火墙 |
| 保护快照 | protection snapshot | `ch protection refresh` 产物 | 证书、授权书 |
| 未接入 | unconfigured | 无 `change-harness.yaml` | 未安装、未配置 |
| 接入中 | in_progress | 有配置、快照缺失/不完整 | 配置中 |
| 待验证 | pending_verification | 本地 setup 具备、快照缺失 | 待上线、待发布 |
| 已受保护 | protected | 新鲜快照 + required checks 全 pass | 已上线、已安全 |
| 需处理 | attention | 失败/过期/漂移 | 错误、危险 |
| 部署实例 | self-hosted | Change Harness 自身部署树 | 生产环境、服务器 |
| 裁决 | verdict / adjudication | required check 结论 | 审批、投票 |
| 许可 | permit | 合并许可 | 通行证 |
| 账本 | ledger | `ledger/events.jsonl` 等 | 日志、数据库 |
| 事件 | ledger event | `MERGED`/`CONSUMED`/`FAILED`/`REFUSED` | 记录、条目 |
| 就绪 | readiness | doctor/readiness | 健康检查（可注释） |
| 信任 | trust | App/root/凭据元数据 | 证书信任链 |
| 凭据 | credential metadata | 只显示元数据 | 密钥、密码 |
| 观察时间 | observed_at | 检查时间 | 更新时间 |
| 未验证 | unverified / `skip` | 没有观测证据 | 失败、未知错误 |
| 只读 | read_only | 不写仓库 | 只展示 |
| 预览并写入 | preview & write | scaffold 安全动作 | 一键安装、自动修复 |

## 3. 状态词表

### 3.1 保护状态（`STATE_LABELS`）

| key | 文案 | 语义 |
|---|---|---|
| `unconfigured` | 未接入 | 无 `change-harness.yaml` |
| `in_progress` | 接入中 | 快照缺失/不完整 |
| `protected` | 已受保护 | 新鲜且全通过 |
| `attention` | 需处理 | 失败/过期/漂移 |
| `pending_verification` | 待验证 | 本地 setup 存在、快照缺失 |
| `self-hosted` | 部署实例 | 不执行消费者接入 |

### 3.2 检查项（`CHECK_LABELS`）

| key | 文案 |
|---|---|
| `config` | 基础配置 |
| `apps` | 两个 App |
| `environment` | environment 与密钥 |
| `root` | Root 与签名 |
| `rules` | required check |
| `canary_positive` | 正 canary |
| `canary_negative` | 反 canary |

### 3.3 任务 / 阶段

| 值 | 文案 |
|---|---|
| `done` | 已完成 |
| `doing` | 进行中 |
| `todo` | 待开始 |
| `needs_operator` | 待操作员 |
| `blocked` | 受阻 |
| `pending_verification` | 待验证 |

阶段状态由任务聚合：全 `done` → 已完成；含 `blocked` → 受阻；含
`todo/needs_operator/doing` → 进行中；否则待开始。

### 3.4 Reviewer（`reviewerStateLabel`）

| 值 | 文案 |
|---|---|
| `ready` | 已就绪 |
| `identity_pending` | 待公钥 |
| `test_pending` | 待测试 |
| `test_failed` | 测试失败 |
| `registry_pending` | 待 root 签名 |
| `canary_pending` | 待 live canary |
| `canary_failed` | canary 失败 |
| `blocked` | 受阻 |
| 其他 | 未配置 |

### 3.5 事件（`eventLabel`）

| 值 | 文案 |
|---|---|
| `MERGED` | 已合并 |
| `CONSUMED` | 已消费 |
| `FAILED` | 失败 |
| `REFUSED` | 已拒绝 |
| `ALLOW` | 允许 |
| `BLOCK` | 阻止 |

### 3.6 R3 检查（`R3_CHECK_LABELS`）

| key | 文案 |
|---|---|
| `config` | 基础配置 |
| `config_autonomy` | 配置自治等级 |
| `profile` | 验证配置 |
| `required_check` | required check |
| `authority` | Root 授权 |
| `authority_ceiling` | Root 风险上限 |
| `review_policy` | 评审策略 |
| `seat_registry` | 评审席注册表 |
| `standing_grant` | 常设授权 |
| `hidden_tests` | 隐藏测试 |
| `root_policy` | Root 策略 |
| `distribution` | 分发 |
| `distribution_source` | 分发来源 |
| `canary` | canary |

### 3.7 文档（`docLabel`）

| key | 文案 |
|---|---|
| `readme` | README |
| `install` | 安装 |
| `consumer_root` | 消费者 Root |
| `github_app_setup` | GitHub App 设置 |

## 4. 全站控件与系统文案

| 位置 | 文案 | 备注 |
|---|---|---|
| skip link | `跳到主要内容` | 首个焦点 |
| brand | `Change Harness` | ≤560px 仅符号 |
| switcher aria | `切换仓库` | `aria-label` |
| switcher 空 | `还没有仓库` | disabled |
| 添加仓库 | `添加仓库` | primary |
| 全部仓库 | `全部仓库` | — |
| 帮助 | `帮助` | — |
| 主题 | `切换明暗主题` | `aria-label` + title；图标 `◐` |
| 刷新 | `刷新` | — |
| 区域 nav | `概览` / `接入` / `证据` | `aria-label="仓库区域"` |
| drawer 关闭 | `关闭详情` | `aria-label`；图标 `×` |
| dialog 关闭 | `关闭` | `aria-label` |
| 复制 | `复制` → `已复制` | 1.2s 后复原 |
| 复制成功 toast | `已复制` | — |
| 复制失败 toast | `复制失败，请手动选择命令` | — |
| 通用空值 | `—` | `text()` fallback |
| 未知时间 | `尚未检查` | 无 `observed_at` |
| 主题持久化 | `ch_ui_theme` | localStorage；失败静默 |
| 会话 token | `ch_ui_token` | sessionStorage；401 时删除 |

## 5. Overview 文案矩阵

| 元素 | 文案 | 触发/说明 |
|---|---|---|
| kicker | `概览` | 固定 |
| 标题 | `仓库状态` | 固定 |
| 副标题 | `最近检查：{zh-CN 时间}` | 有 `last_checked` |
| 副标题 | `尚未生成保护快照` | 无 `last_checked` |
| repo meta | `本地检出：{display_name}` | 只显示 basename |
| 状态词 | 见 §3.1 | `display_state` |
| 未接入 | `这个仓库还没有接入 Change Harness。先进入影子模式，不会阻止合并。` | — |
| 接入中 | `接入还没有完成；完成下面的步骤后才会显示“已受保护”。` | — |
| 需处理 | `当前保护未通过：{reason}。` | `reason` 经 `apiText` 本地化 |
| 已受保护 | `合并由 Change Harness 准入；保护快照仍然有效。` | 不夸大 |
| 待验证 | `本地配置和身份已存在；运行保护检查后才会显示“已受保护”。` | — |
| 部署实例 | `这是 Change Harness 的部署实例，不执行消费者接入；请只读查看或使用维护者命令。` | — |
| 未知 | `保护状态未知。` | 兜底 |
| 主行动 | 见 local-console §2.5 | 唯一 primary |
| 次行动 | `查看证据` | 永远 ghost |
| 接下来 | `接下来` / `只做当前这一步，其他步骤完成后会折叠。` | — |
| 步骤 | `完成准备` / `完成身份与根信任` / `完成验证` | 未受保护时 |
| 步骤 | `保护快照有效` / `裁决可查` / `定期重新验证` | 已受保护时 |
| 依据 | `保护依据` / `只有快照全部通过且未过期，才算已受保护。` | — |
| 依据行 | `最近 canary` / `required check` / `Root / 信任` | 顺序固定 |
| 依据空值 | `尚未验证` | 无 detail |
| 按钮 | `查看` | 建议改为 `查看最近 canary` 等 |

## 6. Setup 文案矩阵

| 元素 | 文案 | 备注 |
|---|---|---|
| kicker | `接入` | — |
| 标题 | `接入这个仓库` | — |
| 副标题 | `一次只展开当前阶段；敏感操作只在终端执行。` | — |
| 安全边界 | `本页可以预览并写入本地脚手架；App 安装、密钥、root 和 canary 需要操作员在终端或浏览器完成；浏览器不接收密钥。` | 常驻 |
| 待验证 | `本地配置已存在` / `App、root 或配置已经存在，但还没有有效的保护快照。优先运行 ch protection refresh；不要重复安装。` | 条件 |
| 已有配置 | `已有配置` / `老仓库先复用能复用的，不覆盖已有 App、密钥、root 或规则。` | — |
| 复用/修复/人工 | `复用` / `需修复` / `需人工` | reconcile |
| 四阶段 | `四阶段` / `已完成的阶段折叠；当前阶段默认展开。` | — |
| 阶段 1 | `准备` | — |
| 阶段 2 | `身份与访问` | — |
| 阶段 3 | `Root 与密钥` | — |
| 阶段 4 | `验证` | — |
| 检测仓库 | `检测仓库` / `确认当前目录、分支、已有配置和模式。` | — |
| 检测 detail | `已发现 change-harness.yaml` / `还没有配置` | — |
| 保护分支 | `保护分支（base branch）` / `默认来自仓库检测或 change-harness.yaml；当前版本只保护一个分支。` | 唯一输入；候选区显示同值 |
| 保护分支提示 | `这是本页唯一的保护分支输入。修改后先预览；预览不会写入配置或保护任何分支。` | — |
| 保护分支错误 | `保护分支无效：只能包含字母、数字、点、下划线、连字符和斜杠；不能以 -、/、. 开头或以 /、. 结尾，不能包含空格、.. 或 //。` | 失败关闭 |
| 保护分支冲突 | `保护分支冲突：现有 change-harness.yaml 已声明 {declared}，与本次选择的 {selected} 不一致；预览不会静默改写保护分支。` | 失败关闭 |
| 候选共用 | `保护分支沿用上方第 1 步的“保护分支（base branch）”：{branch}。本表单不再提供第二个分支输入。` | — |
| 验证命令 | `确认验证命令` / `确认 static/tests 命令和风险映射；不确认就不写入。` | — |
| 写脚手架 | `写入本地脚手架` / `写出配置、验证配置、策略和 workflow；不创建 App、密钥或 root。` | — |
| 写 detail | `{n} 个文件待写入` | 相对路径 |
| 按钮 | `预览并写入` | 唯一 primary |
| 已完成 | `已完成` | 无动作 |
| 等待配置 | `等待配置` | — |
| App | `安装两个 App` / `adjudicator 不写内容，merger 不写裁决；需要两次安装。` | 文档 |
| App 缺 | `当前只有 {n}/2 个 App；按文档创建并安装后重新检查。` | — |
| 文档按钮 | `打开 App 设置文档` / `打开文档` | 新标签 |
| environment | `创建 admission 环境与密钥` / `环境限制保护分支，且管理员不能绕过；密钥值只在终端处理。` | 文档 |
| root | `完成 root 签名与验证` / `root 私钥只在离线 ceremony 中使用；UI 只读验证结果。` | — |
| required check | `启用 required check` / `ruleset 必须要求 change-harness/verdict，且不能破坏已有保护。` | — |
| canary+ | `正 canary 合并` / `docs-only PR 必须由 merger 合并并写入 ledger。` | — |
| canary− | `反 canary 拒绝` / `C0 路径必须被拒绝；只有正例不算验证。` | — |
| refresh | `生成保护快照` / `运行保护检查，写入带时间和 digest 的本地快照；UI 只读。` | — |
| refresh detail | `快照缺失或过期时不会显示“已受保护”。` | — |
| 命令按钮 | `复制检查命令` / `复制命令` | — |
| 重查 | `我已执行，重新检查` | — |
| Reviewer | `Reviewer 公钥与席位` / `支持 triple（3 席，默认）与 dual（2 个自动评审席，Provider/适配器可选）；本机 runner 可生成并保管密钥，远端 runner 通过邀请/加入仅返回公钥；不接收私钥，不创建 root/App。` | — |
| Reviewer 空 | `尚未写入 Reviewer 评审计划` / `选择 assurance 并填写席位；预览只校验不写入，确认后写入评审计划与公钥。` | — |
| Reviewer 保障模式 | `triple · 3 个评审席（默认）` / `dual · 2 个自动评审席（provider 可选）` / `single 未受支持；若未来支持也仅限 R1/pilot，不能用于 R2。` | — |
| Reviewer C0 | `C0 在 dual 模式下受阻：C0 仍需要 3 个独立评审席与 root（3-of-3）。` | — |
| Reviewer 公钥 | `公钥（仅公钥 PEM 或 base64）` / `从文件读取公钥（.pub / 文本公钥）` / 只接受 `.pub`，不接收或保存私钥。 | — |
| Reviewer 反馈 | `待公钥` / `待测试` / `评审计划/公钥已写入，保护尚未生效` | — |
| Reviewer 未注册 | `未注册 principal` | — |
| Reviewer 公钥 | `公钥已导入` / `公钥未导入` | — |
| Reviewer 未规划 | `未规划 adapter` | — |
| Reviewer 状态失败 | `reviewer 状态不可用` | danger |
| Reviewer 状态 | `Reviewer 状态` / `读取 reviewer roster/default 或测试状态失败。` | — |
| R3 标题 | `R3 就绪` | — |
| R3 说明 | `只读离线预检；签名只检查是否存在，不验证，也不代表 R3 已上线。` | 必须 |
| R3 徽章 | `已就绪` / `受阻` | — |
| R3 空 | `没有本地阻塞项` / `仍需独立验证 root、评审席、隐藏测试和 canary；本页不声称 R3 已上线。` | — |
| R3 错误 | `预检不可用` | danger |
| R3 修复 | `修复：{fix}` | — |
| 采纳 | `采纳计划` / `只读计划；应用 required check 需要另行确认。` | — |
| 采纳列 | `必须` / `仅建议` / `从必需中退场` / `冲突` | 计划列 |
| 采纳只读 | `只读` | — |

## 7. Evidence 文案矩阵

| 元素 | 文案 |
|---|---|
| kicker | `证据` |
| 标题 | `能不能信` |
| 副标题 | `先看三条摘要，再决定查看哪一块。` |
| 摘要 1 | `裁决`；`{n} 条账本事件；尚未在界面内验证` |
| 摘要 2 | `就绪`；`本地：{通过/警告/失败/未运行} / 远程：{通过/警告/失败/未运行}` |
| 摘要 3 | `信任`；`{present}/{total} 项凭据元数据存在` |
| 按钮 | `查看` |
| 裁决 drawer | `裁决与账本` |
| 裁决 notice | `未验证` / `账本事件来自本地工作树或 ledger 分支；控制台尚未验证哈希链或签名。` |
| 空账本 | `还没有账本事件。` |
| 表头 | `序号` / `类型` / `PR` / `时间` |
| 就绪 drawer | `就绪检查`；`状态`；`本地` / `远程`；`检查项` |
| 信任 drawer | `信任与凭据`；`只显示元数据，不显示密钥值。`；`凭据` |
| 单条裁决 | `裁决 #{seq}`；`事件` / `证据`；`类型` / `PR` / `许可` / `时间`；`结果树` / `合并提交` / `报告摘要` / `证据摘要` |
| 单条 notice | `未验证` / `该事件尚未在界面内验证哈希链或签名。` |
| 状态词 | `通过` / `警告` / `失败` / `未运行`；`已合并` / `已消费` / `失败` / `已拒绝` / `允许` / `阻止` |

## 8. Protection 文案矩阵

| 元素 | 文案 |
|---|---|
| 标题 | `保护` / `{检查项}` |
| 结果 | `通过` / `失败` / `跳过` / `未验证` |
| 来源/时间 | `来源` / `时间` |
| 空观测 | `尚未验证` |
| 快照 | `检查时间` / `过期时间` / `digest` |
| 过期 | `保护快照已过期` |
| 缺失 | `尚未生成保护快照` |
| 不完整 | `保护快照不完整` |
| 通过 | `所有必需检查通过` |
| 命令 | `ch protection refresh`；按钮 `复制` |
| 部署实例 | `这是 Change Harness 的部署实例，不执行消费者接入。` |
| 说明 | `保护快照是本地观测缓存，不是签名授权；真正的保护来自 required check、root 和 ledger。` |

## 9. Workspace / switcher 文案矩阵

| 元素 | 文案 |
|---|---|
| switcher 空 | `还没有仓库` |
| switcher 项 | `{owner/name} · {display_name} · {状态}` |
| 全部仓库 | `全部仓库` |
| 页面 kicker/标题 | `工作区` / `全部仓库` |
| 副标题 | `选择一个仓库；切换仓库不会改变授权。` |
| 清理按钮 | `清理失效检出` |
| 清理 confirm | `只移除路径已不存在的工作区条目；不会删除任何文件。继续？` |
| 清理 toast | `已清理 {n} 个失效检出` |
| 表头 | `仓库` / `本地检出` / `状态` / `最近检查` / `告警` / `操作` |
| 空态 | `还没有仓库` / `添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。` / `添加仓库` |
| dialog 标题 | `添加仓库` |
| dialog 说明 | `输入本地检出的绝对路径。只写本地工作区注册表，不创建 App、密钥或 root。` |
| dialog 补充 | `v1 需要本地检出：控制台只读取本地配置、验证配置和账本，不使用 GitHub token；远程安装发现尚未实现。` |
| 字段 | `本地路径` / `owner/name（可选）` |
| placeholder | `/home/you/src/repo` / `owner/name` |
| 校验 | `请输入本地路径` |
| 取消/添加 | `取消` / `添加` |
| 添加成功 | `仓库已添加` |
| 移除 | `移除` |
| 移除 confirm | `从工作区移除 {name}？不会删除本地文件。` |
| 移除成功 | `已从工作区移除` |

## 10. 空态与错误文案矩阵

| 场景 | 文案 | 角色/备注 |
|---|---|---|
| 缺 token 标题 | `缺少会话令牌` | `role="alert"` |
| 缺 token 说明 | `请重新运行 ch ui，并打开终端打印的 URL。令牌只在 URL 片段中。` | — |
| token 拒绝 | `会话令牌被拒绝，请重新运行 ch ui 并打开终端打印的 URL` | 清除 sessionStorage |
| 无 repo 标题 | `还没有仓库` | h2 |
| 无 repo 说明 | `添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。` | — |
| 无 repo 按钮 | `添加仓库` | primary |
| 读取失败标题 | `无法读取仓库` | `role="alert"` |
| 读取失败原因 | `{error.message}` | 已脱敏 |
| 超时 | `本地服务没有及时响应` | fetch abort |
| 帮助不可用 | `帮助不可用` | danger |
| 路由 404 | `ui.route.not_found` | `error.code` |
| 仓库 404 | `ui.repo.not_found` / `no such repo in the workspace` | 前端回 Workspace |
| 裁决 404 | `ui.admission.not_found` / `no such ledger event` | toast |
| 方法不允许 | `ui.method.not_allowed` / `This console is read-only; use GET.` | 英文服务端 |
| host 拒绝 | `ui.host.rejected` / `This console only serves 127.0.0.1.` | 英文服务端 |
| origin 拒绝 | `ui.origin.rejected` / `only the local console origin may write` | 英文服务端 |
| 内容类型 | `ui.content_type.required` / `Content-Type must be application/json` | 英文服务端 |
| 长度 | `ui.length.required` / `Content-Length is required` | 英文服务端 |
| 体积 | `ui.body.too_large` / `request body is too large` | 英文服务端 |
| 无效 JSON | `ui.body.invalid` / `request body is not valid JSON` | 英文服务端 |
| 路径必填 | `ui.workspace.path_required` / `path is required` | 英文服务端 |
| 添加失败 | `ui.workspace.add_failed` / `{reason}` | 脱敏 basename |
| repo 必填 | `ui.workspace.repo_required` / `repo_id is required` | — |
| preview 必填 | `ui.action.preview_required` / `confirming a write requires a preview token; run preview first` | — |
| scaffold 失败 | `ui.action.scaffold_failed` / `{Class}: scaffold failed` | 不泄露路径 |

服务端错误信封固定：`{"schema":"change-harness/ui-error/v0.1","error":{"code","message"}}`。
前端优先显示 `error.message`，否则 `HTTP {status}`。

## 11. 字段 → 文案映射（`apiText`）

服务端 detail/reason 常为英文技术句；前端 `apiText` 做一层本地化。已知映射必须保留：

| 英文/技术串 | 中文 |
|---|---|
| `no change-harness.yaml` | 缺少 change-harness.yaml |
| `no protection snapshot` | 尚未生成保护快照 |
| `protection snapshot expired` | 保护快照已过期 |
| `protection snapshot is incomplete` | 保护快照不完整 |
| `all required checks passed` | 所有必需检查通过 |
| `root policy is not configured` | 尚未配置 root 策略 |
| `root signature bundle or public key is not configured` | 尚未配置 root 签名包或公钥 |
| `root policy still contains REPLACE_WITH placeholders` | root 策略仍包含 REPLACE_WITH 占位符 |
| `root signature verified and document matches` | root 签名已验证且文档一致 |
| `no token; remote checks were not run` | 没有令牌；未运行远程检查 |
| `remote environment and secrets passed` | 远程环境与密钥通过 |
| `required check and settings are converged` | required check 与设置已收敛 |
| `no canary report` | 没有 canary 报告 |
| `failed checks: {list}` | 失败检查：{list} |
| `unverified checks: {list}` | 未验证检查：{list} |
| `setup checks still pending: {list}` | 接入检查仍未完成：{list} |
| `remote readiness is {x}, not PASS` | 远程就绪为 {x}，不是通过 |
| `settings still need to be applied: {list}` | 设置仍需应用：{list} |
| `settings blockers: {list}` | 设置阻塞：{list} |
| `mode={m} autonomy={a}; R3 requires enforce/R3` | 模式={m}，自治={a}；R3 需要 enforce/R3 |
| `current_risk_ceiling={x}; R3 is not authorized` | 当前风险上限={x}；R3 未获授权 |
| `{n}/2 App(s) with id and installation in root/apps.yaml` | root/apps.yaml 中 {n}/2 个 App 具有 ID 与安装 ID |

未命中的字符串原样显示；技术标识符（文件名、命令、字段名、sha）保持英文。

## 12. 动态插值与格式

- 时间：`new Date(value).toLocaleString("zh-CN")`；无效值回退原串；空值 `尚未检查`。
- 数量：`{n} 条` / `{n} 个文件` / `{n}/2 个 App`；不要“1 条/个”特判也可接受。
- 仓库：`{owner/name}`；本地检出只显示 basename。
- 路径：一律相对或 basename，绝不拼接绝对 checkout 路径。
- 命令：`<code>` 原样展示，可复制；不在文案里加引号。
- 缩写：`R0/R1/R3/C0`、`PR`、`sha`、`digest` 原样。
- 标点：中文全角标点；命令、字段、路径用半角/原样。
- 引号：界面引用状态词用中文引号，如“已受保护”。

## 13. 禁用与避免

| 禁止 | 原因 | 替代 |
|---|---|---|
| “已上线”“生产可用” | 超出本地 v1 事实 | “已受保护”（仅快照支撑时） |
| “签名授权”“证书有效” | 快照不是签名 | “保护快照有效” |
| “保证安全”“100%” | 不可承诺 | “本地观测”“只读” |
| “一键修复/自动安装” | UI 不做敏感动作 | “预览并写入”“复制命令” |
| “错误：null”“[object Object]” | 实现缺陷 | 空值 `—`；对象字段显式取属性 |
| 直接展示绝对路径 | 泄露本机目录 | basename / `.` / `~` |
| 展示 secret/token/私钥 | 安全边界 | 只显示元数据/存在性 |
| 英文整句直接给用户 | 语言不一致 | `apiText` 映射或服务端中文 |
| 通用“查看”无对象 | 读屏不友好 | `查看裁决` / `查看就绪` / `查看信任` |

## 14. 已知文案/渲染缺陷（v1 历史，2026-12-10）

以下为 2026-12-10 Playwright 核对 v1 时观察到的实现问题，仅作历史记录，不应
作为 `74b3f62` 的当前缺陷引用。截至 UI v2：第 1、2 条已修复；第 3 条路径已
不可达；三个通用“查看”按钮仍在 Evidence 摘要卡上；第 5 条移动端目标不适用于
desktop-only 的 v2 目标。

1. Setup 的 Reviewer 席位卡片出现 `[object Object]`：
   `app.js:674-678` 将 `{ text: "..." }` 作为 `el` 的 child 传入，`append` 对其
   `String()` 化。应改为 `el("p", { class: "muted", text: ... })`。
2. Setup 安全边界 notice 下方出现孤立 `null`：同区段存在把 `null` 渲染为文本的路径；
   应在 `append`/`el` 处统一跳过 `null` 并使用 `text()` 兜底。
3. Overview `保护依据` 的 `查看` 打开 drawer 时，标题使用 `CHECK_LABELS[checkId]`，
   而 `checkId` 为 `canary`/`required_check`/`root`，不在词表中，导致标题回落为英文 id。
   应补充映射：`canary → 最近 canary`、`required_check → required check`、
   `root → Root / 信任`。
4. 三个 `查看` 按钮同名，缺少对象限定；应改为 `查看{doc}` 形式。
5. 移动端按钮高度约 34px，低于 44px 触控目标建议；应在 ≤560px 提高命中区。

## 15. 维护规则

- 本文已冻结为 v1 历史；新增状态/字段与文案变更更新 UI v2 文档与实现，不再回写本文。
- 服务端新增英文 detail：必须在 `apiText` 增加映射，或直接返回中文。
- 新增按钮：遵循“一页一个 primary”；文案用动宾结构；补 `aria-label`（图标按钮）。
- 新增错误：使用 `ui-error/v0.1`；文案给原因 + 动作；不得含路径/token/secret。
- 中文为默认；未来 i18n 需保持 key 稳定。
- 不把本文当作 production/远程控制台的文案承诺；hosted 形态需单独评审。
