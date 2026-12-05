# 第三方评审报告（v3, commit 16e1de0）批判性核验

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
| F5 C0 floor 打洞 | 单条 override 把 C0 降到 R0 | 实测：`base default_risk=C0` + `risk_overrides{docs/random.md:R0}` 无 demotions → classify=R0 | **成立**（fail-open），且测试文件声称 universal C0 不可降级——保护的是显式 c0_paths，不含 default_risk 兜底 |
| F5 autonomy 覆盖 | 名义 tighten-only 实为原样覆盖 | 实测：`_merge_policy` 中 autonomy 走 `copy.deepcopy`，base R0 + overlay R3-unrestricted → R3 | **成立** |
| F6 跨语言 parity 名存实亡 | TTL 常量 6+ 处，注释谎称 fails CI | `merge_pr.mjs:10-12` 注释与 `check_trust_policy.py` 实现一致地被证伪；无跨语言比对测试 | **成立**（性价比最高） |
| F7/F8/F9 成本/时序/文档 | 多类 | 多为 owner 面或需计量实现 | 部分成立，偏路线图 |

## 三、本轮已推进 / 认可清单

### 已合入（PR #597，main `049aeba`）

核验过程中发现的一处真实回归，与 F1/F2 的 seal 语义同源，优先级最高：

- **恢复 mypy zero baseline**：#586 合入时打破-zero ratchet，4 个类型错误全在 `root_establishment.py`。根因 `SealProof` 三个死字段（`payload`/`verifier`/`label` 从未被读取）+ `base_policy_path` 未收窄。已收敛 `SealProof` 为真实使用的 `signature`+`label`，显式拒绝收窄。
- **issue #587 sigstore digest fail-closed**：bundle 声明的 `messageDigest` 必须等于 policy 的 SHA-256，否则拒绝；堵住"签名字符串合法但指向别的文档"的绕过。补端到端正负测试。

验证：mypy 0 errors / ruff 全绿 / 3082 tests OK（skipped 29）/ live_pins ok+drift 空 / CI 全绿。

### 下一批认可、待推进

按"安全增益 × 可验证 × 不越 owner 决策面"排序：

1. **F5 C0 floor 打洞**（fail-open，实测成立，23 测试基线保护，改动小）——`policy.py` 丢弃 C0 floor 的逻辑。
2. **F5 autonomy 覆盖**（与 C0 floor 同族，但 autonomy 词汇表设计需谨慎，先评估再定）。
3. **F6 跨语言 parity 测试**（纯测试新增，零生产语义风险，性价比最高）。
4. **F3.3 C0 审批事件字段**（一行修复，fail-closed 方向，workflow 在 pin 集需 repin）。
5. **F1 重复 pins 键** —— 已修，不重复劳动。
6. **F2#1 epoch 文档债** —— 随 F3.3 一并修正 builder 的误导性注释。

暂不强推（owner 决策面 / 需协议设计）：F1 签名锚、F2 nonce/threshold/revoked（compromised 提升已由 #594 修复）、F3.1 secrets 正则、F3.2 runner、F4 RCE 沙箱、F7/F8。这些将整理为带证据的 issue 或后续批次，不擅自改变信任模型。

## 四、全局执行约束（认可报告这一条）

`root/gates.lock` 的 `gate_scripts_digest` / `gate_workflows_digest` pin 住了本轮几乎所有要改的文件
（`policy.py`、`cli.py`、`build_root_approval.py`、`change-harness-enforce.yml`、`check_trust_policy.py` 等）。
任何改动都必须用 `tools/live_pins.py --root .` 给出的 expected 值重算，绝不能手算，也不能把
"pin 未更新导致的 CI 红"误判为"修复引入回归"而回滚正确修复。
