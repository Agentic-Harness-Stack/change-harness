# 第三方评审报告（v3, commit 16e1de0）批判性核验

> Historical third-party critique retained for the record; revalidate claims against the current HEAD.


> 核验基准：初始 main `8868809`（评审基准 `16e1de0` 之后 22 个提交）；本轮推进期间
> main 又前进到 `049aeba`（#590–#597），涉及 epoch/root 生命周期的若干报告项已被并行修复。
> 方法：只用当前代码实测/读码核验，不采信报告注释、docstring 或"维护者策略输入"的转述——
> 这正与报告自身附录 B"声明不作为事实来源"的方法论一致，也用于审视报告本身。

## 一、对报告整体的判断

报告事实扎实、对抗复审流程可信（第三节能主动推翻自己的结论是加分项），但有三点需要批判性看待：

1. **基准过时**：报告停在 `16e1de0`，其后 22 个提交修掉了它列为 P0 的一项（重复 `pins:` 键）和部分 chain 语义。
2. **"宽松合入策略"是转述，不是可核验事实**：报告把"维护者策略输入"当作重排严重度的依据。仓库内没有该策略的声明性证据；且报告自己 v2→v3 的教训恰好证明"策略声明不能替代影响路径核查"。因此凡被此策略降级的项，本报告一律按"产品路径能否被外部 adopter 触发"重新判断，而不是接受其降级。
3. **严重度只随代码事实，不随叙事**：报告 F1 的降级→回升反转说明分级受立场影响。核验只回答"当前代码是否如此"。

## 二、逐条核验结论

| 发现 | 报告结论 | 当前核验 | 判定 |
|---|---|---|---|
| F1 重复 `pins:` 键 | P0 立即修 | 当前 `root/gates.lock` 只有一个 `pins:`（#572 已修） | **过时，已修复** |
| F1 gates.lock 未签名锚 | 高·产品缺陷 | 事实成立：lock 无签名；consumer full-layout 复刻同模式；`check_trust_policy.py` 无验签 | **成立，但属 owner 决策面**（改信任锚设计 + pin 重算），本轮不强推 |
| F2#1 epoch 两源不一致 | 默认 C0 approval 必失败 | builder 写 revocations epoch(0)，`cli.py:856` verifier 读 gates epoch(1)；但 **enforce workflow `:922` 显式传 `--epoch "$POLICY_EPOCH"`**，生产路径已覆盖 | **部分成立**：生产不阻断；裸调用有文档/实现相反。降为文档债，非产品阻断 |
| F2 nonce 未实现 | single-use 承诺落空 | `root_approval.py` 全文无 nonce 消费；schema 仅 minLength | **成立**（未兑现承诺），需协议设计（ledger 查重），本轮不强推 |
| F2 threshold 2-of-3 | schema 支持但零消费 | `grep threshold src/ scripts/ gate/` 零命中 | **成立**（文档过度承诺），低成本修法是撤回文档承诺 |
| F2 revoked key_id 未比对 | 撤销手势无效 | `revoked[]` 无 key_id 语义比对 | **成立**（fail-open 面），需改验签，本轮可评估 |
| F2 compromised recovery 不撤销 | epoch 不强制提升 | `#594`（main `049aeba` 之前）已修：kind=compromised 必须令 head epoch > base epoch，否则 TAMPERING | **已修复**（本轮核验期间由并行提交完成） |
| F3.1 secrets 豁免正则通配 | 泄 consumer 合并密钥 | `check_workflow_boundaries.py:611-613` 正则 owner/repo 仍为 `[A-Za-z0-9_.-]+` 通配符 | **成立** |
| F3.2 runner 调用方指定 | 特权 job 可被调度到不可信 host | 需核验，属 consumer 侧 + GitHub settings | 待核验，偏 owner 面 |
| F3.3 C0 审批读错事件字段 | reusable 路径必失败 | `enforce.yml:630` 确为 `github.event.pull_request.number`，而同文件多处用 `workflow_run.pull_requests[0]` | **成立**（一行修复，fail-closed 方向） |
| F4 配置即代码 RCE | reviewer command 任意 argv + 继承 env + cwd=PR worktree | `reviewers.py:526` `dict(os.environ)`、`:566` `cwd=worktree`；`consumer_config.py` command 无白名单；`cli.py:106` `CHANGE_HARNESS_SCRIPTS` 注入 | **成立** |
| F5 C0 floor 打洞 | 单条 override 把 C0 降到 R0 | 实测复现成立（未知路径经 `risk_overrides` 可降到 R0），但报告复现例子 `docs/random.md` 在 default policy 里本就是 R0（`r0: docs/**`），选错例子；更关键：`r0: ["zzz/**"]` 这类 additive tier 列表同样免 demotion 达成 R0（`_ADDITIVE_LIST_FIELDS` 无 guard），删掉 `sane` 只堵一条等价入口 | **事实内核成立，但结论越界，已撤回**：这是 ADR 0014 §1 明确授权的 consumer 自有路径分类能力，`_lowered` docstring 明说兜底 C0 "nothing to loosen, callers decide"；真正收紧需改 ADR（Proposed）+ 同时 guard tier-list，属 owner 决策面 |
| F5 autonomy 覆盖 | 名义 tighten-only 实为原样覆盖 | 实测：`_merge_policy` 中 autonomy 走 `copy.deepcopy`，base R0 + overlay R3-unrestricted → R3 | **成立** |
| F6 跨语言 parity 名存实亡 | TTL 常量 6+ 处，注释谎称 fails CI | `merge_pr.mjs:10-12` 注释与 `check_trust_policy.py` 实现一致地被证伪；无跨语言比对测试 | **成立**（性价比最高） |
| F7/F8/F9 成本/时序/文档 | 多类 | 多为 owner 面或需计量实现 | 部分成立，偏路线图 |

## 三、本轮已推进 / 认可清单

### 已合入（PR #597，main `049aeba`）

核验过程中发现的一处真实回归，与 F1/F2 的 seal 语义同源，优先级最高：

- **恢复 mypy zero baseline**：#586 合入时打破-zero ratchet，4 个类型错误全在 `root_establishment.py`。根因 `SealProof` 三个死字段（`payload`/`verifier`/`label` 从未被读取）+ `base_policy_path` 未收窄。已收敛 `SealProof` 为真实使用的 `signature`+`label`，显式拒绝收窄。
- **issue #587 sigstore digest fail-closed**：bundle 声明的 `messageDigest` 必须等于 policy 的 SHA-256，否则拒绝；堵住"签名字符串合法但指向别的文档"的绕过。补端到端正负测试。

验证：mypy 0 errors / ruff 全绿 / 3082 tests OK（skipped 29）/ live_pins ok+drift 空 / CI 全绿。

### 第二轮推进（本轮）：选点、批判性复核、落地

按用户要求选出"两个最认可的点"并先核验 GitHub 是否已有 PR/Issue 或已入库：两点均未入库、无对应 PR/Issue（#353/#573 是 extends 策略、#323 是 Node lockfile、#588 是模块 parity，机制均不同）。

1. **F6 跨语言 TTL parity（已实施）**：`merge_pr.mjs:10-12` 声称 TTL 漂移"fails CI"，实际无人检查 merger 侧常量。新增 `tests/test_cross_language_parity.py`，正则提取 JS 的 `MAX_PERMIT_TTL_SECONDS`，与 `check_trust_policy.py`/`check_lightweight_trust.py` 常量及 `trust-policy.json` 约束比对，含"提取器能发现漂移"的负向测试。纯测试新增、零 pin 影响、CI 的 `unittest discover -s tests` 会收集。
2. **F3.3 C0 审批事件字段（已实施）**：`enforce.yml` 由 workflow_run 触发、payload 无 `pull_request` 对象，但 :630 用 `github.event.pull_request.number` → C0 审批解析必然失败（:566 已用正确的 `workflow_run.pull_requests[0].number`）。改为同源读取 + 静态断言测试，repin `gate_workflows_digest`。

### F5 的批判性撤回（重要）

第一次核验把 F5 C0 floor 列为"实测成立、待推进"。**第二轮深挖后撤回**：

- 报告复现例子 `docs/random.md` 在 default policy 里本就是 R0（`r0: docs/**`、`**/*.md`），选错例子；真正的未知路径（`zzz/unknown.xyz`）经 `risk_overrides` 降到 R0 确实成立，但 `r0: ["zzz/**"]` 这类 additive tier 列表**同样免 demotion 达成 R0**（`_ADDITIVE_LIST_FIELDS` 无 guard）。
- 删掉 `sane` 的 C0 过滤只堵住 `risk_overrides` 一条入口，tier-list 入口仍开——制造不一致，不是补洞。
- ADR 0014 §1 明确授权 consumer 命名自有路径并分类；`_lowered` docstring 明说兜底 C0 是 "nothing to loosen, callers decide there"，`sane` 正是那个 caller 决定。`_floor_risk` docstring 的"demotion"措辞才是偏差。
- 结论：真正收紧需改 ADR 0014（仍 Proposed）+ 同时 guard tier-list，属 **owner 决策面**，不作为 fail-closed 正确性修复自主推进。实验性改动已回滚。

### 暂不强推（owner 决策面 / 需协议设计）

F1 签名锚、F2 nonce/threshold/revoked（compromised 提升已由 #594 修复）、F3.1 secrets 正则、F3.2 runner、F4 RCE 沙箱、F5（见上）、F7/F8。整理为带证据的 issue 或后续批次，不擅自改变信任模型。

## 四、全局执行约束（认可报告这一条）

`root/gates.lock` 的 `gate_scripts_digest` / `gate_workflows_digest` pin 住了本轮几乎所有要改的文件
（`policy.py`、`cli.py`、`build_root_approval.py`、`change-harness-enforce.yml`、`check_trust_policy.py` 等）。
任何改动都必须用 `tools/live_pins.py --root .` 给出的 expected 值重算，绝不能手算，也不能把
"pin 未更新导致的 CI 红"误判为"修复引入回归"而回滚正确修复。
