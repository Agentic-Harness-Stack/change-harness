# Change Harness 用户手册

本手册指导你在代码仓库中部署和运营 Change Harness，让智能体持续提交代码变更，同时把合并授权、证据和最高权限留在人和受控系统手里。

适用读者是负责安装、配置和维护门禁的平台、DevEx 或安全工程师。智能体是被约束对象，不是本手册的操作者。

## 如何使用本手册

| 你的目标 | 阅读章节 |
| --- | --- |
| 第一次接入，跑通首个自动合并 | 第 3–8 章，按顺序操作 |
| 查看裁决、处理被拦截的变更 | 第 9 章 |
| 升级、备份、版本固定 | 第 12 章 |
| 排查问题 | 第 13 章 |
| 查阅术语和深入参考 | 第 14–15 章 |

命令约定：所有命令以 `ch` 开头，需要 Python 3.12 或更高版本；尖括号（如 `<仓库名>`）表示需要替换的占位值。

## 目录

1. [它解决什么问题](#1-它解决什么问题)
2. [核心概念](#2-核心概念)
3. [安装](#3-安装)
4. [接入一个仓库](#4-接入一个仓库)
5. [配置 root 与信任策略](#5-配置-root-与信任策略)
6. [创建 GitHub App](#6-创建-github-app)
7. [就绪检查](#7-就绪检查)
8. [规则集与首次金丝雀](#8-规则集与首次金丝雀)
9. [日常使用](#9-日常使用)
10. [控制平面（可选）](#10-控制平面可选)
11. [提升自主等级](#11-提升自主等级)
12. [运维](#12-运维)
13. [故障排查](#13-故障排查)
14. [术语对照](#14-术语对照)
15. [参考文档](#15-参考文档)

## 1. 它解决什么问题

当团队开始让智能体承担越来越多的编码工作，原来为“人写代码”设计的把关机制，在合并这一环节暴露出四个相互关联的信任问题。

- **人工把关跟不上智能体的产出。** 智能体几分钟就能提交一批合并请求，而每个请求仍需人逐个审查、点击合并。产出速度提高了，把关速度没有变，结果要么队列堆积，要么人被迫草草放行。
- **“检查通过”可能是代码自己说了算。** 常规 CI 直接运行待合并代码自带的流程和脚本，而智能体可以在请求里一并改掉这些脚本，让检查跳过、放水，或直接报“通过”。让被检查的对象定义检查规则，等于让考生自己批改试卷，这样的“通过”不能作为放行依据。
- **批准的是一个版本，落地的可能是另一个。** 审查针对的是某个具体版本，但合并前的变基、压缩、排队合并会重新生成代码，最终进入主干的版本未必还是当时逐行看过的那份。传统门禁没有把授权和“最终落地的精确版本”绑定，因此无法证明进门的就是被批准的那份。
- **出了问题，难以还原当时的决策。** 谁批准的、依据什么检查、用的哪版策略、最终落了哪份，分散在会过期的日志里，事后无法可靠还原，也就难以审计和定责。

Change Harness 针对这四个问题，在合并环节建立独立的授权与证据层。它要回答的不是“这个请求看起来对不对”，而是“这棵精确的代码树是否被授权、谁授权的、依据什么证据、以后能不能再验证”。

## 2. 核心概念

理解以下几个概念，后面的操作就有了对应关系。

- **证据（evidence）**：由受信任的环境在待审变更之外重新计算和运行得到的结果，包括实际差异、测试结果和策略检查。待审代码无法生成或签名自己的证据。
- **许可（permit）**：一张一次性、短时效的授权，绑定基线、目标版本、结果代码树、证据摘要、策略摘要和有效期。任何一项不匹配，许可在合并前失效。
- **账本（ledger）**：签名的哈希链记录，按顺序保存裁决和最终代码树，可供之后回放。
- **root**：每个部署独立的离线权威，负责策略、密钥、撤销、冻结和预算，不参与逐变更评审。
- **风险分级**：门禁根据变更触及的路径计算风险，变更不能自行选择。当前预览只自动处理 R0；R1 至 R3 逐级增加评审要求，C0 是最高受控集合，只能由 root 批准。
- **fail-closed（默认拒绝）**：证据缺失、过期、格式错误或含义不明确时，一律拒绝，缺失永远不会被当作通过。

## 3. 安装

### 3.1 从源码安装

Change Harness 运行时只依赖 Python 3.12 标准库，没有第三方运行时依赖。

```bash
git clone https://github.com/Agentic-Harness-Stack/change-harness.git
cd change-harness
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
ch --help
ch version
```

Windows PowerShell 下激活虚拟环境的命令是 `.venv\Scripts\Activate.ps1`，其余步骤相同。

如果需要在本机运行完整测试，安装测试附加依赖：

```bash
python -m pip install -e ".[test]"
```

### 3.2 使用原生包安装

正式发布提供免 Python 环境的原生包：Windows 便携版 ZIP 和 Linux 的 deb、rpm 包，内置运行时。

- Windows：下载 ZIP 并校验 SHA256，解压后直接运行 `ch.exe`，无需管理员权限。
- Linux：通过 `dpkg -i` 或 `rpm -i` 安装，安装后可直接使用 `ch`，并提供默认绑定本地回环地址的系统服务。

原生包的构建与目录说明见 [deploy/native/README.md](../deploy/native/README.md)。

### 3.3 先在本地体验（可选）

如果想在改动真实仓库之前先理解策略和评审流程，可以运行无密钥的本地演示。它会在临时目录生成示例策略，不联网、不读取任何密钥：

```bash
ch demo
```

输出会列出示例策略和后续步骤（评审者生成公钥、root 签名等），帮助你在正式接入前建立整体认识，随后再进入第 4 章。

## 4. 接入一个仓库

接入通过 `ch bootstrap` 完成，它在目标仓库中生成精简的工作流调用文件、配置文件、验证框架骨架和归属文件，不访问网络、不修改 GitHub 设置、不接触密钥材料。

### 4.1 先预演

在目标仓库根目录执行，只查看将要写入的内容，不实际修改：

```bash
ch bootstrap --dry-run
```

### 4.2 正式生成

```bash
ch bootstrap
```

不带参数时使用默认值：模式为 shadow（只报告、不拦截），自主等级为 R0，布局为 lightweight。生成的调用文件通过 `--ref` 指定的固定版本引用 Change Harness，建议在进入强制模式前固定到一个经过核验的版本，而不是直接引用会移动的分支。

确认生成内容无误后，再按需提升模式。已有文件与目标内容不同时，`ch bootstrap`
默认跳过；要让 `--mode`/`--ref` 的升级生效，必须在同一命令加 `--force`：

```bash
ch bootstrap --mode enforce --ref <经过核验的版本> --force
```

只预览而不写入时使用 `--dry-run`。不加 `--force` 的第二次运行只会报告跳过并保留
旧配置。各参数的完整含义可通过 `ch bootstrap --help` 查看。

## 5. 配置 root 与信任策略

`ch bootstrap` 不生成 root 目录，root 脚手架需要单独创建。

### 5.1 生成 root 脚手架

`ch bootstrap` 会在输出中给出与所选布局对应的脚手架命令，直接复制该行运行即可。默认 lightweight 布局的命令是：

```bash
python /path/to/change-harness/scripts/init_consumer_root.py \
  --out /path/to/目标仓库 --mode lightweight
```

该命令只写入带占位符的模板文件，包括受托人、应用、权威机构和策略文件，所有需要填写的值都标记为 `REPLACE_WITH_...`，不会生成任何密钥或签名。lightweight 布局写入 `root/lightweight-policy.json`，不写版本锁定文件；需要完整布局时改用 `--mode full`，差异见 [consumer-root 文档](operations/start/consumer-root.md)。

### 5.2 替换占位符

```bash
grep -rn REPLACE_WITH_ root/
```

此命令应最终没有任何输出。需要填写的内容包括：

- 受托人身份、密钥编号和公钥；
- 裁决与合并两个应用的信息；
- 权威机构配置，试点期间保持当前自主上限为 R0；
- 策略文件中的有效期、公钥摘要和复用版本。

### 5.3 生成 root 密钥并签名

root 密钥在离线机器上生成和使用，私钥和口令不进入仓库、CI 或智能体上下文。需要 cosign 兼容的 PEM 时走仪式脚本，依赖 Node 和 cosign；只在本机签名时走纯 Python 路径，无需 Node 和 cosign。

纯 Python 路径如下，需要 PyNaCl，可通过 `pip install -e ".[bootstrap]"` 安装：

```bash
# 口令通过环境变量提供，变量缺失时直接失败，不会交互提示
export CHANGE_HARNESS_ROOT_PASSPHRASE='<足够长的口令>'
ch root keygen --store file --path <仓库外路径>/root-key.enc

# 签名强制在终端交互确认，没有自动确认参数
ch root sign-doc --store file --path <仓库外路径>/root-key.enc \
  --document root/lightweight-policy.json \
  --out root/lightweight-policy.signature.json

# 验证只使用公钥
ch root verify-doc --public-key <keygen 输出的公钥> \
  --document root/lightweight-policy.json \
  --signature root/lightweight-policy.signature.json
```

`.enc` 文件必须放在仓库外，不要提交。完整布局下签名对象换成 `root/trust-policy.json`，cosign 路径和完整离线仪式见 [consumer-root 文档](operations/start/consumer-root.md)。

### 5.4 校准风险策略

如果需要按本仓库的目录逐项确定风险分级，使用策略校准。它先预览代表性路径，确认后才写入：

```bash
ch policy calibrate --plan <计划文件>
ch policy calibrate --plan <计划文件> --write
```

多数情况下 `ch bootstrap` 已生成可直接使用的策略覆盖文件，无需手动校准。

## 6. 创建 GitHub App

Change Harness 使用两个职责不同的 GitHub App，这一步需要在 GitHub 管理界面人工完成，命令行无法代替。

- **裁决应用（adjudicator）**：拥有检查写入权限，可读取内容、元数据和合并请求，负责发布裁决，但不能合并。
- **合并应用（merger）**：拥有内容和合并请求写入权限，负责执行合并，但不能签发裁决。

两个应用都只安装在当前目标仓库。创建后把应用编号和安装信息填入 `root/apps.yaml`。详细的权限项和配置步骤见 [GitHub App 配置](operations/start/github-app-setup.md)。

## 7. 就绪检查

`ch doctor` 是只读的就绪检查，分为本地层和远程层，不写入任何内容。

```bash
ch doctor
```

- 本地层检查配置文件、root 实例、模板身份和仓库信息，无需令牌。
- 远程层检查 GitHub 环境、分支策略和密钥名称，需要只读令牌；没有令牌时远程层标记为 SKIP，表示未检查，而不是通过。

需要机器可读结果时加 `--json`。检查项的完整清单见 [doctor 说明](operations/start/doctor.md)。

## 8. 规则集与首次金丝雀

### 8.1 配置规则集

在 GitHub 规则集中：

- 要求通过测试和裁决检查；
- 要求使用合并请求、保持线性历史，阻止强制推送和分支删除；
- 仅把 root 身份设为可绕过的主体；
- 开启合并后自动删除分支。

### 8.2 跑两次文档类金丝雀

先提交一个只修改文档的合并请求，预期顺序是：证据运行、裁决运行并通过、合并应用执行合并、账本记录许可已消费和已合并。再提交第二个文档类请求，确认路径一致。

连续两次文档类合并无需人工点击合并，即表示 R0 自动通道工作正常。整体试点的验收清单见 [pilot 流程](operations/start/pilot.md)。

### 8.3 当前能自动处理哪些变更

跑通后，门禁当前可自动合并的 R0 级变更主要是文档类修改。测试代码按策略至少为
R1；依赖更新按策略为 R2（默认消费者策略把 `dependency_risk` 设为 C0），它们
不属于当前 R0 预览的自动通道，需要相应的评审席位或 root 批准。这些能力的启用
条件见[第 11 章](#11-提升自主等级)。

## 9. 日常使用

### 9.1 只读观察与解释

```bash
ch observe --repo .
ch why <变更ID> --path <变更路径> --policy policies/consumer.policy.json
```

`observe` 基于实际差异重新计算风险，只做本地反馈，不能授权合并。`why` 的第一个
参数是变更 ID，不是文件路径；路径通过 `--path`（或 `--repo/--base/--head` 差异）
提供。`why` 同样只读、不授权。

### 9.2 本地控制台与保护状态

```bash
ch ui
```

`ui` 在本机启动只读控制台，展示仓库保护状态、接入进度、证据和信任缺口。首次接入或状态不完整时，界面会直接给出下一步引导，例如提示运行 `ch protection refresh`。它不读取 GitHub 令牌，不创建应用、密钥或 root 密钥，仓库视图始终只读。无头机器使用 `--no-open`。

不启动界面时，可在命令行查看同一份保护快照：

```bash
ch protection status
ch protection refresh
```

`status` 只读当前保护状态，支持 `--json`。`refresh` 重新观察本地和远程环境并写入快照，默认 24 小时有效；远程核对通过 `--token-env` 指定只读令牌，不提供令牌时只核对本地，远程项标记为未检查。两条命令都不会修改 GitHub 设置，也不能授权合并。

### 9.3 怎么读裁决，被拦截怎么办

裁决结果有三类：

- PASS：证据和策略均满足，可进入合并；
- BLOCKED：风险或证据不满足，输出会指明具体原因；
- INCOMPLETE：必要证据缺失，永远不会通过。

被拦截时先按输出中的原因核对：是否触及了需要更高权限或 root 批准的路径，证据是否缺失或过期。不要通过重复提交来尝试绕过，默认拒绝机制不会因为重试而改变结论。

## 10. 控制平面（可选）

除命令行外，Change Harness 提供独立的控制平面服务，需要单独安装服务包：

```bash
python -m pip install change-harness "change-harness-control-plane[server]"
ch server --check
ch server
```

`ch server --check` 只校验环境配置并退出，不绑定端口。服务默认监听 `127.0.0.1:8765`；任何非本地回环的部署都应在前面加上 TLS 和认证。控制平面是单租户、只读页面，账本仍是权威记录。远程界面和升级说明见 [控制平面文档](operations/control-plane-remote-ui.md)。

## 11. 提升自主等级

R1 及以上当前不会自动放行，需要先具备对应的前置条件：

- R1：一名注册评审者加验证证据；
- R2：两名位于不同席位的评审者；
- R3：两名独立评审者加 root 签署的常设授权；
- C0：始终需要 root 批准，永不自动合并。

评审席位通过 `ch reviewer` 管理，可查看三个席位、密钥编号和独立性：

```bash
ch reviewer setup --plan <reviewer-plan.json>
ch reviewer status
```

在 root 签署席位注册表并签发常设授权之前，非 R0 变更会在准入环节被默认拒绝。这部分能力的当前状态以 [项目状态](program-status.md) 为准。

## 12. 运维

- **升级与回退**：控制平面使用 SQLite 备份接口，支持按镜像摘要回退，升级前应在干净环境演练，见 [升级说明](operations/control-plane-upgrade.md)。
- **版本固定**：通过
  `ch pin apply --root . --record establishments/<slug>.pin.json --actor <github-login>`
  应用经过评审的固定记录（可先加 `--dry-run`），记录之外的任何内容都会被拒绝。
  说明见 [root adoption](operations/root/root-adoption.md)。
- **已知缺口**：当前能力与后续规划之间的差异集中记录在 [known-gaps](operations/known-gaps.md)，属于待处理项，运维时需要纳入跟踪。
- **紧急停止**：冻结属于人工操作，包括以 root 身份绕过规则、停用应用和轮换密钥；自动冻结机制仍在设计中。

## 13. 故障排查

| 现象 | 原因与处理 |
| --- | --- |
| 找不到命令 ch | 虚拟环境未激活，使用虚拟环境中的绝对路径，或重新 `pip install -e .`。 |
| ModuleNotFoundError | 运行命令的解释器未安装本包，确认解释器与安装时一致。 |
| requires-python 报错 | Python 版本低于 3.12，安装 3.12 并重建虚拟环境。 |
| doctor 远程层显示 SKIP | 未提供令牌，远程环境未检查；配置只读令牌后重跑。 |
| 变更被 INCOMPLETE 拦截 | 必要证据缺失，按输出补齐，不要重复提交。 |
| 二进制文件导致检查失败 | 确认使用的版本已包含共享补丁构造；旧版本对二进制文件存在证据不一致问题。 |
| 许可被拒绝为重放 | 许可一次性有效，已消费后不能再次使用，需重新走准入。 |

## 14. 术语对照

| 中文 | 英文 | 简要含义 |
| --- | --- | --- |
| 证据 | evidence | 变更之外独立采集的测试与检查结果 |
| 许可 | permit | 绑定精确代码树的一次性授权 |
| 账本 | ledger | 保存裁决与最终树的哈希链记录 |
| 裁决 | verdict | 门禁给出的 PASS/BLOCKED/INCOMPLETE 结果 |
| 根权限 | root | 每个部署独立的离线最高权威 |
| 默认拒绝 | fail-closed | 证据不足或不明时一律拒绝 |
| 版本固定 | pin | 对上游引用做摘要锁定 |
| 评审法定人数 | quorum | 各风险等级要求的评审签名数 |

完整术语定义见 [术语表](glossary.md)。

## 15. 参考文档

- [文档索引](README.md)
- [项目状态](program-status.md)
- [运维手册总览](operations/README.md)
- [GitHub App 配置](operations/start/github-app-setup.md)
- [许可与账本语义](operations/gate/permit-and-ledger.md)
- [C0 与 root](design/authority/c0-and-root.md)
- [角色与职责分离](design/admission/role-contract.md)
- [已知缺口](operations/known-gaps.md)
- [架构决策记录](adr/README.md)
