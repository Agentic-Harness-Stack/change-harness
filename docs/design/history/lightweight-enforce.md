# Lightweight Enforce: reusable admission without copying the gate tree

> Historical/design snapshot. Not current enforcement; see ADR 0040 and the gate scripts.


状态：历史设计；后续已在 `change-harness-enforce.yml` / `check_lightweight_trust.py` 落地，但仍受 ADR 0040 约束。
日期：2026-11-26

## 结论

轻量 enforce 的关键不是把 `verdict.yml` 复制进消费者树再改路径，而是把 change-harness 内部两类东西彻底分离：

- **机制（mechanism）**：`scripts/`、`src/`、`gate/`、`policies/`、workflow 模板、`gate/admission-tests/`。可中心化、可复用、可统一升级，全部留在 change-harness 仓库。
- **身份（identity）**：root 信任锚、adjudicator 与 merger App、verifier 公钥、verification profile。每部署独立、绝不复用工厂身份，留在消费者树与消费者 admission environment。

机制通过「reusable workflow + 固定 SHA 自 checkout 到 `.change-harness/`」提供；身份通过「消费者 admission environment secrets + 消费者树 `root/`」承载。消费者树不出现任何 gate 脚本，信任属性不依赖物理拷贝。

本设计只覆盖 R0 自动合并的首个闭环。R1 仍受独立评审、隐藏测试 oracle、root 托管方式约束，不在此放宽。

## 要解决的本质问题

change-harness 要解决的本质问题始终没变：让写码者（且写码者就是 agent 自己）提交的变更，被独立证据和确定性决策授权合并，全程无需人盯，且写码者无法自证操纵。

完整自托管路径把整套 gate 机制物理拷贝进每个仓库来保证独立性，代价是：

1. 每个消费者仓库都要落地 70+ gate 文件，通用工程核心与消费者实例混在一起；
2. gate 升级要逐仓库同步，无法中心化演进；
3. 消费者要理解密钥、cosign、App、environment 才能接入，违背零 GitHub 知识目标。

轻量 enforce 必须在不拷贝 gate 树的前提下，保持完整 enforce 的四条信任属性：证据与授权分离、独立 App 身份、exact-tree 绑定、可审计。这是判断本设计成立与否的唯一标准，而不是「reusable 能不能跑通」。

## 现状与差距（基于代码事实）

已确认的事实：

- `change-harness-pr.yml`（reusable）已实现双 checkout：消费者树 + change-harness 到 `.change-harness/`，ref 用 `github.job_workflow_sha`，并以 `PYTHONPATH=.change-harness/src python3 .change-harness/scripts/...` 运行 gate 逻辑。机制远程加载的技术路径已被验证。
- `change-harness-verdict.yml`（reusable）在 `mode == enforce` 时显式 `exit 1`（「Refuse the enforce preview」），shadow 用仓库 `GITHUB_TOKEN` 发布 advisory check。
- 真正能自动合并的 `verdict.yml` 不是 reusable（`on workflow_run`），且硬依赖仓库根的 `scripts/`、`src/`、`gate/`、`root/gates.lock`、`policies/`。
- `check_trust_policy.py` 要求 `GATE_SCRIPT_FILES`（70+ 项）、`GATE_WORKFLOW_FILES`、`spec/admission/schemas/*`、`src/change_harness/verify.py` 全部存在，消费者树天然不满足，无法在轻量路径运行。
- 运行时真正从 `root/gates.lock` 读取的字段只有：`epoch`、`evidence_public_key_digest`、`permit_public_key_digest`，以及文件自身的 digest（`permit_issue.py` 的 `gate_digest`）。其余 pin 字段在 enforce 运行时不被读取。

差距：轻量路径只建到 shadow（advisory）。能产生可合并 required verdict、并以独立 App 身份执行合并的 reusable 工作流尚不存在；配套的 root 签名轻量权威文档与轻量信任校验也不存在。

## 核心架构：机制与身份分离

### 双 checkout 模型

reusable enforce 工作流内每个 job 采用两个 checkout：

| 来源 | 位置 | 提供内容 | 凭据 |
|---|---|---|---|
| 消费者仓库 | 工作区根 | 消费者代码、`profiles/`、`root/` 身份 | 默认 |
| change-harness | `.change-harness/` | 全部 gate 机制、通用 policy、admission-tests | `persist-credentials: false` |

change-harness 的 checkout ref 固定为 `github.job_workflow_sha`，即薄 caller `uses:` 所 pin 的同一 commit。gate 脚本无法被 PR 动态替换。

调用约定：

- gate 脚本：`PYTHONPATH=.change-harness/src python3 .change-harness/scripts/<name>`
- 通用风险 policy：`.change-harness/policies/universal.policy.json`
- 消费者 profile：消费者树 `profiles/change-harness.json`
- 消费者 verifier 公钥：消费者树 `root/trusted-evidence.pub`、`root/trusted-permit.pub`

已验证的子目录可行性：`verification_report.py` 等用 `Path(__file__).parents[1]` 定位自身 `src`，在 `.change-harness/` 下指向正确；`trusted_tests.py`、`merge_tree_check.py` 默认以 `Path.cwd()` 为消费者仓库根执行 git 操作，路径全部参数化，不依赖 gate 脚本位于仓库根。

### 不依赖物理拷贝的信任链

机制远程化后，信任由三个独立的 pin 承担，缺一不可：

1. **机制版本 pin**：薄 caller 的 `uses:` 固定到审计 SHA，reusable 内 `job_workflow_sha` 保证实际运行的 gate 代码就是该版本。机制完整性由 change-harness 自身的 `gates.lock` 在其仓库内保护，消费者不重复 pin。
2. **秘密物化 pin**：签名私钥与 App 私钥只在声明 `environment: admission` 的 job 内物化，受 admission 部署保护规则约束；无 secret 的 job 不接触这些材料。
3. **身份锚 pin**：消费者 root 签名的 `lightweight-policy.json` 记录 verifier 公钥 digest、root fingerprint、App 标识，运行时校验实际公钥与声明一致，防止身份被替换。

## 设计决策

### D1 新增 reusable enforce 工作流，不复用 shadow 工作流

新增 `change-harness-enforce.yml`（`on: workflow_call`），承载完整 inspect → test → verify → merge 链路。不在 `change-harness-verdict.yml` 内打开 enforce，原因是该文件的设计前提是「只用 GITHUB_TOKEN、不持有 secret」，与 enforce 的独立 App 身份和 admission secret 需求互斥；混在一个文件会让信任边界模糊。

### D2 特权 job 通过 job 级 environment 访问消费者 secret

verify、merge job 在 job 层声明固定环境：

```
environment: admission
```

依据 GitHub 官方机制：reusable workflow 的 job 声明 `environment` 时，使用该环境的 secret，而非 caller 显式传递的 secret；`on.workflow_call` 不支持 `environment` 关键字，环境 secret 不能也无需通过 caller 的 `secrets:` 传递。caller 薄 job 本身禁止声明 job 级 `environment`。

环境名不暴露为 input，固定为 `admission`。两点理由：一是 R0 傻瓜接入由 `ch bootstrap` 统一创建 admission 标准环境，允许自定义环境名只会增加用户决策与出错面，违背零 GitHub 知识目标；二是 `check_workflow_boundaries` 静态校验特权 job 的 environment 必须是字面量 admission，动态表达式 `${{ inputs.environment }}` 无法在不削弱静态保证的前提下通过。job 内直接引用 `${{ secrets.CHANGE_HARNESS_* }}`，解析消费者仓库 admission 环境，即消费者独立 App 与签名密钥，不出现工厂 App 标识。

### D3 证据产生前置到 preflight，enforce 模式上传 evidence-raw

扩展 `change-harness-pr.yml` reusable：`mode == enforce` 时，在现有静态 preflight 之外，按 `evidence.yml` 同口径运行 `ci_evidence.py`，产出并上传 `evidence-raw` artifact；`mode == shadow` 保持现状，不跑测试，保持轻量。

`ci_evidence.py` 调用时 `--repo .`（消费者代码）、`--policy .change-harness/policies/universal.policy.json`，测试在消费者 worktree 上执行。

### D4 用一个 root 签名的轻量权威文档替代 trust-policy + gates.lock

完整自托管路径把 root 签名的 `trust-policy.json` 与不签名的 `gates.lock` 分开，是因为 `gates.lock` 随 gate 脚本频繁变动，不想每次都动用 root 重签，改由 `check_trust_policy` 交叉验证。这个分离成立的前提是本地存在需要 pin 的 gate 脚本、workflow、schema。

轻量路径没有这些文件，`gates.lock` 里那些会频繁变动的 pin 全部消失；剩下的 epoch、root fingerprint、verifier 公钥 digest、App 标识、reuse SHA 都是相对稳定的身份信息，不再有「频繁变动又不想重签」的内容。因此本设计把它们合并进一个 root 签名的轻量权威文档 `root/lightweight-policy.json`（配套 `.bundle`），schema 为 `change-harness/lightweight-policy/v0.1`：

- `schema`、`epoch`、`root_fingerprint`、`valid_from`、`valid_until`
- `reuse.repository`、`reuse.ref`：change-harness pin SHA，与薄 caller `uses:` 一致
- `apps.adjudicator`、`apps.merger`：各自的 `app_id`、`installation_id`
- `evidence.public_key`、`evidence.digest`、`permit.public_key`、`permit.digest`

任何身份字段的变更都需要 root 重新签名，这是比「不签名 lock + 交叉验证」更强而非更弱的控制，同时信任链少一个中间层。移除 `gate_scripts_digest`、`gate_workflows_digest`、`schemas/*`、`verifier_digest`：这些机制在 change-harness 仓库侧由其自身的 `gates.lock` 保护。当前 LegacyPilot `root/gates.lock` 是完整自托管模板（含 `REPLACE_WITH_*` 占位），在切换点删除并由轻量权威文档取代。

### D5 新增轻量信任校验，替代 check_trust_policy

新增 gate 脚本 `check_lightweight_trust.py`，在 verify job 签名前执行，先验证文档自身的 root 签名，再校验：

1. 文档在 `valid_from` / `valid_until` 有效期内；
2. 消费者 `root/trusted-evidence.pub`、`trusted-permit.pub` 的实际 digest 与文档声明一致，且两者不同；
3. `root/trustees.public.pem` 的 fingerprint 与文档、`root/trustees.yaml` 一致；
4. `reuse.ref` 与 `github.job_workflow_sha` 一致；
5. 环境中实际使用的 adjudicator / merger App ID 与文档声明一致。

不校验 gate 脚本与 workflow 完整性：那是 change-harness 仓库内 `check_trust_policy.py` 的职责。校验失败即 fail-closed，不签发 permit。

### D6 ledger 直接复用现有 merger 逻辑

`merge_pr.mjs` 通过 merger App token 自动确保 ledger 分支（不存在时从 main 创建）并追加 hash 链事件（CONSUMED → MERGED / FAILED）。该逻辑是纯 API 调用，与 gate 脚本位置无关，轻量路径直接复用。ledger 写入身份是消费者 merger App，满足消费者独立身份。

### D7 边界规则在薄 caller 与机制侧分别闭合

- 消费者薄 caller 不声明 `environment`、不直接引用 PR head，`check_workflow_boundaries` 扫描消费者树时无违规。
- `change-harness-enforce.yml` 位于 change-harness 仓库，由其自身 CI 检查；其 environment job 只 checkout main，PR 数据通过 artifact 与 API 解析，不直接 checkout PR head，符合「environment job 不引用 PR head」的规则精神。
- 旧 `review-gate.yml` 的 `pull_request_target` 阻塞在受控切换点删除该 workflow 时闭合，不在本设计内为单 workflow 开口子。

## 工作流结构（伪代码，非业务实现）

### change-harness-enforce.yml

```
on:
  workflow_call:
    inputs:
      profile:     { type: string, default: profiles/change-harness.json }
      runner:      { type: string, default: '["ubuntu-latest"]' }

jobs:
  inspect:
    # 无 secret：checkout main + .change-harness；下载 evidence-raw；
    # OIDC + inspect_artifact 产出 evidence-sanitized
  test:
    # 无 secret：subject_evidence；policy.classify 确认 R0；
    # trusted_tests；run_admission_tests；R0 不产生 verification report
  verify:
    environment: admission
    # check_lightweight_trust；物化 App/签名密钥；trusted_evidence 重算；
    # sign evidence；permit_issue（epoch 与 gate digest 取自 lightweight-policy）；sign permit；
    # cli consume/verify；adjudicator App 经 check_run.mjs 发布 verdict
    #
    # Step contract: a step consumes only what the previous step produced.
    # A rejected change emits no evidence.json, so sign/consume refuses and
    # prints the reasons from report.json instead of letting cosign report a
    # file-not-found. The same guard covers permit_issue.py failing, exiting
    # zero without writing permit.json, and producing an empty permit.bundle.
    # Verify failing on a rejection is expected: the merge job still runs so
    # the App can publish the verdict, and every step that actually merges
    # still requires verdict conclusion == success.
  merge:
    needs: verify
    environment: admission
    # 校验签名授权；物化 merger 密钥；merge_tree_check 预测；
    # merger App 经 merge_pr.mjs 合并并写 ledger
```

### 薄 caller 生成（consumer_init 改造点）

- `mode == shadow`：生成现有薄 caller，调用 `change-harness-verdict.yml`。
- `mode == enforce`：verdict 薄 caller 的 `uses:` 改为 `change-harness-enforce.yml@<ref>`；preflight 薄 caller 不变，由 reusable 侧根据 mode 增加 evidence-raw。
- mode 切换通过重新运行生成器完成，不手工编辑薄 caller。
- 现有 `_validate_args` 中 enforce 强制要求 `--reviewers` 的校验，对 R0 无 reviewer 的自动合并不适用，需按 autonomy 分级调整（R0 enforce 不要求 reviewer，R1 仍要求）。

## 风险与待实测验证点

以下为推断，需在 canary 真实运行确认，未确认前不视为成立：

1. admission 的 deployment branch policy 当前配置为 custom branch、仅 main。`workflow_run` 触发的 reusable job 部署到 admission 时，该 branch policy 是否放行，需实测；若拦截，需在不削弱保护的前提下调整部署策略。
2. 官方文档与第三方资料在「是否需要 `secrets: inherit`」上表述存在出入。本设计以 GitHub 官方文档为准（job 级 environment 直接使用环境 secret），canary 必须实测确认环境 secret 在无显式 inherit 时可用；若实测需要，再补 caller inherit 并评估其暴露面。
3. reusable 工作流跨仓库 checkout change-harness 依赖 GITHUB_TOKEN 具备对同组织私有仓库的读取能力，需确认调用方 token 权限足够。
4. 轻量权威文档与新 gate 脚本本身属于 change-harness 的 gate-critical 变更，落地时按 change-harness 自身规则重算 pin 并走 root 自举通道，不豁免质量门。

## 实施顺序与任务映射

1. 本设计成文并评审（任务 #32）。
2. doctor 增加 `--root-dir`，使消费者树本地校验指向正确 root（任务 #31）。
3. 确定并实现轻量权威文档 schema 与轻量信任校验（任务 #33，对应 D4、D5）。
4. 实现 `change-harness-enforce.yml` 与 preflight evidence 扩展，补单元测试，走 root 自举合并（D1–D3、D6）。
5. 受控切换：替换 LegacyPilot 薄 caller 与轻量权威文档、删除旧 review-gate、ruleset required check 切换、建 ledger 分支，docs-only canary 验证 R0 自动合并并确认 ledger CONSUMED/MERGED（任务 #34，对应 D7）。
