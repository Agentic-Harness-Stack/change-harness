# Change Harness 外部架构评审

> **Historical snapshot**：本文是 `3c823c0` 基线评审。Active findings 以 `docs/reviews/README.md` 为准；已修复项（如 C-01/C-04/C-05）已从 active 移除并在 README Closed 表记录，不再作为当前 open opinion。

- 日期：2026-11-23
- 评审对象：`E:\source_code\change-harness`
- 审查基线：`3c823c09f6ff8a70b2d9b42f2c45e1a8c5bcf204`
  （`docs: add c0 standing grant design (#71)`）
- 审查范围：`README`、RFC、design、reviews、GitHub Actions、`src/`、`scripts/`、`tests/`、`root/`、`spec/`
- 审查方式：逐文件阅读 + 35 个单元测试 + 针对 policy matcher / evidence / merge 路径的定向探测
- 结论：**设计叙事强，代码仍是 GitHub Actions 原型；当前不能作为面向不可信贡献者的 admission controller。**

> 给其他 agent 的使用说明：
>
> 1. 本文是独立评审，不是任务指派；修复前请先读第 2、3、4 节。
> 2. 第 7 节给出了按 P0/P1 拆分的 backlog 和验收标准，可直接作为任务输入。
> 3. 行号基于上述基线；rebase 后请重新定位。
> 4. 仓库明确写了 “experimental red mode / not production-safe”。本文不是指控作者隐藏问题，而是指出：即使按 red mode 的标准，仍有一些信任边界和正确性问题需要先修。
>
> **设计目标校正（2026-11-23 复盘）**：本项目的目标是 **human out of the loop、agent 之间协同、尽量少的人工参与**，不是增加人工审批。本文中任何 “R1-R3 需要 review / CODEOWNERS / 每 PR root approval” 的表述，都应读作 **C0-critical 的最后兜底**，而不是 R1-R3 的主路径。R1-R3 的正解是 **agent quorum + 独立 attestation + 确定性证据**；`R0-only` 是当前临时 containment，不是目标状态。`standing grant` 设计是对的方向。

---

## 1. 执行摘要

这个项目的**问题定义**和**设计文档**质量高于多数同类项目：它把“agent 吞吐量超过人类审批吞吐量”作为问题，把 change 看成需要 admission control 的对象，提出 C0/constitutional root、exact-tree permit、signed evidence、split adjudicator/merger 等概念，并且用 final audit、incident、key-rotation 文档记录了失败。这些是加分项。

问题在于**实现语义**：

- 它说 “verify independently produced evidence”，但测试结果、CI OIDC、execution 信息主要由 PR 触发的 job 产出，trusted verifier 只做路径检查和字段复制。
- 它说 “single-use, tree-bound permit”，但 permit 在 `$RUNNER_TEMP` 的 per-run ledger 中消费，merge 阶段既不读 permit，也不检查 TTL，真正授权 merge 的是一份签名 report。
- 它说 “record what actually landed”，但 merge 后没有校验实际 landed tree，ledger event 未签名，且记录的是报告里的期望树。
- 它说 “constitutional root：keys、revocation、budget、freeze”，但 revocation/freeze/budget 没有实现，C0 依赖手工 admin bypass。新增的 `c0-standing-grants.md` 是合理方向，但只是设计。
- 它说 “OPA/Rego、in-toto/DSSE、CI OIDC、merge queue”，实际是自研 glob 分类器、cosign 签原始 JSON、直接 GitHub merge API，且没有 `merge_group`。

35 个单元测试全部通过，但测试的是纯函数；没有 schema 校验测试、CLI/签名测试、GitHub API mock、workflow 集成测试，也没有评审文档里列出的 20/20 negative fixtures、并发 consume、p95、shadow 一致率等验收项。因此 “35 tests pass” 不能支撑 “trusted verifier working” 的产品表述。

---

## 2. 审查基线与复现

### 2.1 代码位置

工作区副本：

```text
E:\source_code\change-harness
```

当前 HEAD：

```text
3c823c09f6ff8a70b2d9b42f2c45e1a8c5bcf204
docs: add c0 standing grant design (#71)
```

该提交相对上一版只新增/修改了：

```text
docs/design/c0-standing-grants.md
docs/plan.json
docs/status.md
```

源码、workflow、测试未变化，因此此前基于 `b366499` 的代码结论仍然成立。

### 2.2 测试命令与结果

```powershell
cd E:\source_code\change-harness
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```

结果：35 tests OK（Python 3.12.10，Windows）。

注意：

- 不设置 `PYTHONPATH=src` 时，5 个测试模块因 `ModuleNotFoundError: change_harness` 失败；`Makefile` 和 CI 会设置该变量。
- `tests/test_report.py` 通过 `from test_verify import ...` 依赖 discovery 把 `tests/` 放进 `sys.path`；直接运行单个测试文件会失败。
- 没有安装 `jsonschema`，schema 测试只检查 JSON 可解析、包含 `$schema/title/type`，没有真正校验文档。

### 2.3 定向探测

policy matcher：

```text
_match("docs/a.md",  "**/*.md")   -> False
_match("foo/bar.pth", "**/*.pth") -> False
_match("foo/conftest.py", "**/conftest.py") -> True
_match("a/b/c.pth", "*.pth") -> True   # fnmatch 的 * 跨目录，属于隐式行为
```

evidence/schema 一致性：

```text
ci_evidence 生成 top-level "limitations"
evidence schema: additionalProperties=false
=> 生成的 evidence 不符合自己的 schema

trusted_evidence 将 signatures 设为 []
evidence schema: signatures.minItems=1
=> 签名后的 evidence 也不符合自己的 schema
```

---

## 3. README 五个承诺 vs 实现

| README 承诺 | 代码现实 | 关键证据 | 判定 |
|---|---|---|---|
| 精确树绑定、single-use permit | 只校验 PR head tree；直接 merge；没有 merge_group；不校验实际 landed tree；merge 不读 permit | `scripts/merge_pr.mjs:65-73,90-94,127-142` | 部分成立，核心不成立 |
| Verdict 是计算出来的，不是 agent 自报 | 测试计数、CI OIDC、execution 由 PR job 产出并复制；只重算路径分类 | `.github/workflows/evidence.yml:17-34`；`scripts/trusted_evidence.py:64-95` | 部分成立，核心不成立 |
| Constitutional root：keys、revocation、budget、freeze | 无 revocation/freeze/budget 实现；C0 路径硬失败；RootApproval 只有 schema | `src/change_harness/permit.py:43-55`；`root/authority.yaml:6-15` | 设计成立，实现不成立 |
| Composition：OPA、in-toto/DSSE、Sigstore、merge queue | 自研 glob；cosign 签原始 JSON；直接 GitHub merge；上游 pin 全 pending | `src/change_harness/policy.py:57-82`；`src/change_harness/signature.py:46-85` | 仅 Sigstore 部分成立 |
| Signed receipt：记录实际落地内容 | ledger event 未签名、merge 后写、记录期望树；receipt schema 未被使用 | `scripts/merge_pr.mjs:97-155`；`spec/v0.1/receipt.schema.json` | 不成立 |

---

## 4. P0 findings

### P0-01：不可信 artifact 在带密钥的 job 中被解析

**现象**

`verdict.yml` 先把 App key、evidence key、permit key 写进 `$RUNNER_TEMP`：

- `.github/workflows/verdict.yml:40-49`

然后才下载并 `unzip -o` PR evidence run 产出的 artifact：

- `.github/workflows/verdict.yml:51-89`（下载与解压在 `:84-89`）

该 artifact 来自执行 PR 代码的 `evidence.yml`。PR 可以修改 `evidence.yml`（虽然 `.github/workflows/**` 随后会被 C0 拒绝，但 artifact 在 C0 判定之前已经进入带密钥的 job）。当前没有校验 zip 条目数、大小、路径、文件类型，也没有 safe extractor。

**影响**

- 带密钥的 job 直接处理不可信产物，违反 trust boundary。
- 如果 unzip 版本、符号链接或条目路径处理不严，存在路径穿越/覆盖可信脚本的风险；即使没有 RCE，也存在 DoS 和审计污染。
- 先 materialize secrets、后解析 artifact，使得“即使 PR 最终被拒绝，密钥也已经和攻击者输入同处一个 job”。

**建议**

1. 无密钥 job 先做 PR 身份、base/ref/fork、file list、C0/diff 检查。
2. 在无密钥、受限容器中安全解析 artifact：限制条目数、单文件大小、总大小、路径 `..`、绝对路径、符号链接、文件类型；只接受预期的 schema。
3. 最后在独立 signing job 中 materialize 密钥，只对已验证的结构化结果签名。
4. 更彻底：evidence 由 main 上的 pinned harness 生成，而不是执行 PR head 的 `ci_evidence.py`。

**验收标准**

- 在 materialize 任何私钥之前，C0/身份/diff 检查已经完成。
- 恶意 artifact（zip-slip、超大文件、符号链接、错误 schema、重复条目）被拒绝，且不接触密钥。
- 有对应 negative test 或 workflow drill。

### P0-02：测试证据仍然是自报

**现象**

`evidence.yml` 在 `pull_request` 中 checkout PR head，并运行 PR head 里的 `scripts/ci_evidence.py` 和测试：

- `.github/workflows/evidence.yml:17-34`

`ci_evidence.py` 用测试进程 return code 生成 `tests` 和 `verdict`：

- `scripts/ci_evidence.py:121-135`

`trusted_evidence.py` 只验证 repo/base/head 和 path 分类，然后：

```python
evidence = dict(raw)
...
evidence["verdict"] = "PASS"
```

- `scripts/trusted_evidence.py:64-95`

测试计数、`ran_on_head`、`trusted_test_set`、`execution`、`ci_oidc` 仍然是 PR job 的自报值。

**影响**

- “independently produced evidence” 在当前版本不成立。
- `ci_oidc` 只是从环境变量拼出来的 dict，没有验证 GitHub OIDC JWT 的 `iss/aud/sub/repository_id/workflow_ref/run_id/sha`。
- 没有 JUnit XML、log digest、coverage、mutation、hidden tests。
- 安全性完全押在 C0 路径黑名单和测试套件强度上；一旦分类器有洞，或目标仓库测试覆盖不足，证据层没有第二道独立校验。
- `docs/design/trusted-verifier.md:43-49` 已经承认 “raw tests 没有被独立 attest”，但 `README.md:54-58` 仍写成 “gate recomputes digests and verdicts”。

**建议**

1. 由 main 上的 pinned harness 生成证据，或至少在 trusted job 中重跑测试。
2. 生成并验证 JUnit XML / log digest；把测试结果与 `(tree_sha, policy_digest, verifier_image_digest)` 绑定。
3. 验证 GitHub OIDC JWT，或删除 “CI OIDC” 的表述。
4. R2/R3 增加 hidden tests、base-tree tests、coverage、mutation、security scan。
5. 不能只拒绝 `tests/**` 变更；这会让正常行为变更无法更新测试，同时仍不能证明测试覆盖了新行为。

**验收标准**

- forged raw evidence / 伪 OIDC / 无 JUnit digest 的 evidence 不能得到 success。
- 至少一个 hidden-test 或 base-tree-test 场景能拒绝“测试被弱化/未覆盖”的变更。
- `docs/design/trusted-verifier.md` 与 README 的表述一致。

### P0-03：permit/ledger/merge 授权不是第一类对象

**现象**

`verdict.yml` 在 `$RUNNER_TEMP/ledger` 中消费 permit：

- `.github/workflows/verdict.yml:121`

这是 per-run、不可持久化的 ledger。merge job 不读取 permit 或 ledger，只验证签名报告和 App-owned check-run：

- `.github/workflows/verdict.yml:149-186`
- `scripts/merge_pr.mjs:22-28`

permit 中的多个字段是常量或假值：

- `authority_set_hash`、`epoch=1`、`revocation_digest`、`ledger_seq=1`：`src/change_harness/permit.py:43-55`
- `check_run_id=0`：permit 在 check-run 创建之前生成
- `merge_group_ref` 是拼出来的假 ref：`src/change_harness/permit.py:39`
- `app_id`/`installation_id` 有硬编码默认值：`src/change_harness/permit.py:18-20`

**影响**

- “single-use” 只在同一个 job 内成立；跨 run 无法防止 replay。
- merge 不检查 permit 的 TTL、nonce、epoch、revocation，也不验证 permit 签名。
- 签名报告实际上就是 merge 的 bearer token，尽管 `src/change_harness/report.py:112` 写着 `"authorizes_merge": false`。
- 报告只要 PR 仍 open、head/base 没变、check-run 仍 success，就可以被重放去 merge；10 分钟 TTL 在 merge 阶段无效。
- `LocalLedger._existing` 只比较 `request_id`，不比较 permit digest/bindings，与 `lookup` 不一致：`src/change_harness/ledger.py:108-115`。

**建议**

1. 引入第一类 `MergeAuthorization` / `MergePermit`：独立 key 签发，包含 `permit_id`、`nonce`、`result_tree_sha`、`expires_at`、`single_use`、`check_run_id`、`ledger_seq`、`policy_digest`、`evidence_bundle_digest`。
2. merge 前必须原子消费到持久化 CAS ledger（protected ref / DB / Tessera），消费失败或已存在则拒绝。
3. merge 后写入签名 receipt，记录实际 landed tree。
4. merge 阶段验证 permit 签名、TTL、nonce、epoch、revocation、check-run 绑定；report 只作为审计文档，不再兼作 merge token。
5. `LocalLedger._existing` 增加 permit digest 和 bindings 校验。

**验收标准**

- 同一 permit 跨 run replay 被拒绝。
- 过期 permit、错误签名、错误 epoch、未消费 permit 都不能 merge。
- merge 流程不存在仅凭 report 即可放行的路径。
- ledger 是持久化的、可验证的、不可静默回滚的。

### P0-04：精确树、合并竞态与实际落树

**现象**

`merge_pr.mjs` 检查 head、base、fork 和 head tree：

- `scripts/merge_pr.mjs:60-73`

然后直接 merge：

- `scripts/merge_pr.mjs:90-94`

没有 merge queue，也没有 `merge_group` candidate-tree re-gating。检查 `base == main` 与真正 merge 之间存在时间窗；main 被另一个 PR 推进后，squash 结果树可能不等于 head tree。

合并成功后没有 fetch merge commit 比较实际 tree；ledger 直接写入报告里的期望值：

- `scripts/merge_pr.mjs:127-142`

这违反 RFC 自己写的 invariant：`MERGED` 要求 `landed_tree == permit.result_tree_sha`：

- `docs/rfc/0001-change-harness.md:158`

另外，`merged.merged !== true` 时脚本只打印结果并以 0 退出：

- `scripts/merge_pr.mjs:157-159`

如果 GitHub API 返回 200 但 `merged=false`，workflow 会显示成功，实际没有合并。

**影响**

- “exact-tree” 只在单线程、无并发合并时近似成立。
- 审计记录可能声称 landed tree 是 A，实际是 B。
- merge 失败可能被静默当作成功。

**建议**

1. 使用 GitHub merge queue / `merge_group`，对 candidate tree 重新 gate。
2. 如果坚持直接 merge：
   - merge 前 serialize（锁/单并发）；
   - merge 后 fetch merge commit，比较实际 tree；
   - 不一致则 auto-revert/告警，并标记 receipt 失败。
3. `merged.merged !== true` 必须非零退出。
4. ledger event 记录实际 `landed_tree_sha`，不是报告里的期望值。

**验收标准**

- 并发移动 main 的 drill 不能产生“报告树 ≠ 实际树”而不被发现。
- merge 失败时 workflow 必须失败。
- ledger/receipt 有实际 landed tree，并能验证 permit 的 `result_tree_sha`。

---

## 5. P1 findings

### P1-01：policy matcher、schema 与 contract 不可靠

- `policy.py` 的 `_match` 不支持通用 `**`：
  - `src/change_harness/policy.py:35-40`
  - `match("docs/a.md", "**/*.md")` 为 False；`match("foo/bar.pth", "**/*.pth")` 为 False。
  - 其余交给 `fnmatch`，而 `fnmatch` 的 `*` 跨 `/`；`*.pth` 会意外匹配嵌套路径。
- schema 测试只 parse，不校验：
  - `tests/test_schemas.py:10-18`
- 实际 evidence 不符合 schema：
  - `scripts/ci_evidence.py:135` 增加 `limitations`，schema 是 `additionalProperties: false`。
  - `scripts/trusted_evidence.py:93` 把 `signatures` 设为 `[]`，schema 要求 `minItems: 1`。
- `policy.py` 返回 `ALLOW_POLICY_ONLY`，不在 `policy-decision.schema.json` 的 `ALLOW/DENY/ESCALATE` 枚举里。
- `receipt.schema.json`、`change-contract.schema.json`、`root-approval.schema.json` 没有对应实现。
- `root/gates.lock` 只 pin 了 `verify.py`，没有 pin `trusted_evidence.py`、`policy.py`、`permit.py`、`report.py`、`signature.py`、workflow；permit 的 `gate_digest` 是常量（`src/change_harness/permit.py:41`）。
- `CODEOWNERS` 只覆盖 `root/`、`.github/`、`spec/`、不存在的 `core/gate/`、`upstream/`；没有覆盖 `src/`、`scripts/`、`policies/`、`Makefile`、`pyproject.toml`：
  - `.github/CODEOWNERS:1-6`

**建议**

- 用经过测试的 matcher 或 OPA/Rego；为 `**`、rename、Unicode、submodule、symlink、大小写、超长路径建立表驱动测试。
- 在 gate 中强制 JSON Schema 校验；把 schema 与实现的字段漂移测试纳入 CI。
- 统一配置源，去掉硬编码 App ID；把 `gates.lock` 扩展到全部 gate 脚本/workflow，或改为 pin 一个 verifier container digest。
- 如果保留人工兜底，补 `CODEOWNERS` 的 C0 路径覆盖并加入 `CODEOWNERS` 自身；主路径应是 machine-readable seat/authority registry + agent quorum，而不是 CODEOWNERS。

### P1-02：C0/root/revocation/freeze 仍是设计

- `root/authority.yaml:6-15` 声明 red mode、freeze、budget 要求，但代码不读它。
- `root/revocations/`、`root/forge.lock` 不存在；`docs/design/c0-and-root.md:36-44` 描述的目录与实际不符。
- `verify.py:70-71` 对 `risk_class == "C0"` 直接报错；没有 RootApproval 验证。
- C0 变更依赖 root 手工 ruleset bypass；bypass 本身没有签名、ledger、审计 artifact。
- 没有 revocation epoch、freeze、budget breaker、auto-revert。
- 没有 key history：`root/trust-policy.json:7-16` 只有当前 evidence/permit key；key rotation 后旧 report 无法验证。
- `root/trustees.yaml:10-11` 写的是 `offline-encrypted-file`，而文档多处说 hardware key；安全姿态不一致。
- `check_trust_policy.py` 不重新计算公钥 fingerprint，只比较字符串；`gates.lock` 的 `gate.commit` 没有和 HEAD 比较。

**建议**

- 要么实现 **standing grant（C0-scoped）+ RootApproval（C0-critical）+ agent quorum + revocation epoch + freeze + budget + key history**，要么在 README/状态页明确写 “C0 是 admin bypass，不是可验证的 root authorization”。不要用“每个 C0 都 root 审批”替代 standing grant。
- 将 `root/forge.lock`、ruleset、App 权限、required checks 做成 as-code，并加入 drift 检测。
- key rotation 保留旧公钥及有效期，保证历史 receipt 可验证。

### P1-03：permit 字段与身份配置没有单一事实来源

- `permit.py:18-20` 硬编码 app/installation。
- `merge_pr.mjs:84` 硬编码 `app.id === 5871655`。
- `policy_verify_report.py:15-16` 也硬编码。
- `root/apps.yaml:9-21,28-40` 是配置源，但代码不读。
- `authority_set_hash`、`epoch`、`revocation_digest`、`ledger_seq` 是常量；`check_run_id=0`。

**建议**

- 从 `root/` 的统一 config 读取 App/installation/key/seat/epoch；在启动时校验；permit/report 绑定实际 check-run id。
- 删除“看起来有、实际是常量”的字段，避免审计误判。

### P1-04：具体正确性 bug

- rename 计数：`verdict.yml:76` 用 `--no-renames`，`:79-83` 与 API `changed_files` 比较。GitHub API 对 rename 通常计 1 个文件，而 `--no-renames` 产生 2 条路径，可能误杀任何 rename PR。没有测试。
- `LocalLedger._existing` 只比较 `request_id`：`src/change_harness/ledger.py:108-115`。
- `merge_pr.mjs:157-159` 在 `merged=false` 时退出 0。
- `check_trust_policy.file_digest` 归一化 CRLF（`scripts/check_trust_policy.py:12-13`），`signature.public_key_digest` 用原始 bytes（`src/change_harness/signature.py:19-20`）；Windows checkout 可能通过 policy 检查但 cosign key digest 失败。
- `ci_evidence.py` / `trusted_evidence.py` 用 `write_text` 写 JSON；Windows 会写 CRLF，签名跨平台不一致。
- `canonical_bytes` 没有 `allow_nan=False`；`_parse_time` 接受 naive datetime。
- `merge_pr.mjs` / `check_run.mjs` / `signature.py` / `policy.py` 的 subprocess/fetch 没有 timeout。
- `verdict.yml` 多处 `|| true` 和 `if [ -f report.json ]; then exit 0; fi`（`:102,114-125`），把策略拒绝和脚本崩溃混在一起；merge job 没有显式 `permissions:`（`:149-153`）。
- `merge_pr.mjs:184` 有 `sleep 2`，没有解释/退避策略。
- `parse_tests` 只解析 `Ran N tests`，不区分 skipped/expected failure：`scripts/ci_evidence.py:24-34`。

### P1-05：测试、CI 与可复现性

- `ci.yml` 只做 compileall + unittest + plan check：`.github/workflows/ci.yml:16-24`。
- 没有 `jsonschema`、`actionlint`、`ruff`、`mypy`、`shellcheck`、Node 测试。
- 没有 `merge_pr.mjs` / `check_run.mjs` / `ci_evidence.py` / `trusted_evidence.py` / workflow 的集成测试。
- 没有 GitHub API mock，没有 artifact 攻击测试，没有 rename 测试，没有 base 移动/并发 merge 测试。
- 没有 `actions/setup-python`；`ubuntu-latest`、`python3`、`node`、`jq`、`unzip` 未 pin；没有容器 digest。
- `upstream/pins.yaml` 所有 upstream 都是 `pending`，但 `ci.yml` 不检查；`github-merge-queue` 的 `commit/digest` 是 `"api-version"`，违反自身格式要求：
  - `upstream/pins.yaml:3-5,11-17,59-61`
- 评审文档里的 20/20 negative fixtures、0/50 C0 fixtures、并发 consume、p95、shadow 一致率、revert drill、cost 等验收项（`docs/review/0001-findings.md:200-210`）没有对应测试。

### P1-06：文档、状态与社区

- README 顶部诚实地写了 “not production-safe”，但状态表和多篇文档给出 “working/complete” 的强表述。
- `docs/releases/v0.1.md:26-36` 说 ledger 不持久；`docs/status.md:75-83` 说 persistent ledger 已完成；`merge_pr.mjs` 又在写 `ledger` 分支。三个地方对 “ledger” 的定义不一致。
- README 说不是 merge queue、不调度 merge，但 `merge_pr.mjs` 直接 merge；说 native merge queue，但代码没有 `merge_group`。
- RFC 里的 OPA/Rego、in-toto/DSSE、CI OIDC、seats/attestations、two-phase permit、merge queue、protected CAS ledger、RootApproval、revocation/freeze、budget/auto-revert、hidden tests/coverage/mutation 大部分未实现。
- `docs/status.md:7-9` 说 “P0 hardening complete”，而 final audit（历史文档）说 “NOT ACHIEVED as an authorization boundary”，residual P1 也仍存在。
- 社区角度：README 鼓励 issue，但仓库网页 404（私有），没有 install path、demo、issue template、CoC、release artifact/PyPI；外部贡献者无法本地复现 GitHub App + ruleset + secrets 的路径。
- `ch why` / `ch observe` 未实现；没有结构化审计日志、metrics、export；这个产品的价值在 audit，当前 report 只是临时 artifact。

---

## 6. 新增 `c0-standing-grants.md` 的增量评审

新增提交 `3c823c0` 只加了设计文档：

- `docs/design/c0-standing-grants.md:1-55`

方向是对的：root 签宪法和 scoped grant，agent 在 grant 内执行，C0-critical 仍 root-only。但实现前需要解决：

1. **grant 只能收窄，不能放大**
   - `adapters/**`、`docs/design/**` 这类 scope 必须与 policy 的 C0 集合做交集。
   - `forbidden_paths` 必须是 deny-overrides。
   - grant 不能覆盖 `root/**`、`.github/**`、`src/**`、`scripts/**`、`spec/**`、`policies/**`、签名 key 等 C0-critical 路径。

2. **两席位 quorum 不能靠自报**
   - 需要 signed attestation，绑定 `subject_digest`、seat、principal、vendor、model、prompt digest、App ID。
   - 需要 vendor/trust-domain registry；不同 App ID ≠ 不同 vendor，同一 vendor 多 App 仍可能串谋。
   - 当前 evidence schema 有 `attestations` 字段，但代码没有验证逻辑。

3. **代码目前对 C0 是硬失败**
   - `verify.py:70-71`、`trusted_evidence.py:73-74` 看到 C0 直接报错。
   - 需要新增 `C0_SCOPED` 状态，并让 evidence/permit 绑定 `grant_id`、`grant_digest`、`scope_digest`、`quorum`。
   - 否则审计无法回答“凭哪张 grant、哪两个席位放行”。

4. **grant 必须进入信任链**
   - `root/standing-grants.json` 要 root-signed，并进入 `gates.lock`/trust-policy，带 epoch、revocation、expiry。
   - path matching 不要复用当前 `policy.py` 的 `**` 语义，否则 grant scope 会重蹈“看起来匹配、实际不匹配”的洞。

5. **没有解决测试证据自报**
   - C0-scoped 仍要求 “signed evidence”，但当前 evidence 的 `tests` 是 PR job 自报的。
   - grant 只是把“人工审查”换成“两个 agent 的签名”；如果两个 agent 共用测试套件和上下文，独立性仍是声明而非证明。

**结论**：记录为 **design-only**，不要计入 H1 的 exit criteria 完成项；先完成 P0 的 artifact 隔离、持久 ledger、merge permit、实际落树校验，再实现 grant。

---

## 7. 建议的修复顺序与 backlog

> 注：本节是基线时的 backlog，阅读时请结合 §13 的设计目标校正。R1-R3 的 “review” 应理解为 agent quorum + 独立证据，不是人工 per-PR review；C0-scoped 应走 root-signed standing grant，而不是每个 C0 都 per-change root。

### Phase 0：先止血（不改变产品语义）

目标：让当前 preview 不再具备“看起来是 gate，实际可绕过/可重放”的危险默认。

| ID | 严重度 | 事项 | 关键文件 | 验收 |
|---|---|---|---|---|
| CH-P0-01 | P0 | 带密钥 job 不解析不可信 artifact；先 C0/身份检查，再 safe parse，最后独立 signing | `verdict.yml` | 密钥 materialize 前完成 C0；恶意 artifact 被拒绝 |
| CH-P0-02 | P0 | 测试证据由可信 harness 生成/重跑；JUnit/log digest；OIDC 验证；hidden tests | `evidence.yml`、`ci_evidence.py`、`trusted_evidence.py` | forged raw evidence / 伪 OIDC 不能 success |
| CH-P0-03 | P0 | 第一类 MergePermit + 持久 CAS ledger + TTL/nonce/epoch/revocation + merge 校验 | `permit.py`、`ledger.py`、`merge_pr.mjs`、`verdict.yml` | 跨 run replay、过期、未消费均被拒绝 |
| CH-P0-04 | P0 | merge queue/`merge_group` 或实际落树校验 + auto-revert；`merged=false` 必须失败 | `merge_pr.mjs`、`.github/workflows` | 并发移动 main 不产生“报告树 ≠ 实际树” |
| CH-P1-01 | P1 | policy matcher + JSON Schema 强制校验 + contract 对齐 | `policy.py`、`test_schemas.py`、`spec/` | `**`/rename/Unicode 表驱动测试；schema 校验实际文档 |
| CH-P1-02 | P1 | C0/root/revocation/freeze/key history/forge.lock | `root/`、`verify.py`、`trusted_evidence.py` | C0 有可验证授权；旧 receipt 可验证 |
| CH-P1-03 | P1 | 配置单一事实来源，去硬编码 App ID；permit 绑定真实 check-run | `permit.py`、`merge_pr.mjs`、`root/apps.yaml` | 改 App/installation 只改一处 |
| CH-P1-04 | P1 | 修 rename 计数、`_existing`、CRLF、timeouts、`|| true`、merge job permissions | `verdict.yml`、`ledger.py`、`check_trust_policy.py` | 对应回归测试 |
| CH-P1-05 | P1 | CI：schema/lint/actionlint/shellcheck/JS tests/e2e；pin Python/runner/container | `ci.yml`、`pyproject.toml` | `make lint`/`make test`/`make e2e` 全绿 |
| CH-P1-06 | P1 | 文档 capability matrix；对齐 README/RFC/status/release | `README.md`、`docs/` | 不再出现“已实现/未实现”矛盾 |
| CH-P1-07 | P2 | 公开 demo/mock forge/install path/issue template/CoC | `docs/`、`scripts/` | 外部贡献者可本地复现 happy/negative path |

### Phase 1：可信 admission（结构性）

1. **Trust boundary**
   - 明确区分：untrusted PR execution / artifact parsing / trusted verifier / signing authority / merger。
   - 最理想：trusted verifier 是独立服务或 pinned container，不运行在同一 workflow 的 PR 上下文里。

2. **Evidence**
   - main/pinned harness 生成 evidence；in-toto Statement + DSSE；JUnit/log/coverage/mutation digest；OIDC 或 App identity。
   - 把 `policy_digest`、`verifier_digest`、`runner_image_digest`、`grant_digest` 都绑定进 evidence/permit。

3. **Decision**
   - OPA/Rego 或等价的确定性策略引擎；路径 + 内容 + diff 大小 + 文件类型 + 依赖 + 生成文件 + 测试变更。
   - 风险 class 由 gate 计算，contract 只能声明、不能降级。

4. **Authorization**
   - 独立 admission key；MergePermit 是 capability，不是 report 的副产品。
   - 持久 CAS ledger；consume-before-merge；receipt 记录实际 landed tree。

5. **Execution**
   - 原生 merge queue / `merge_group`；expected head；base 移动则重新 gate；失败自动 revert/告警。

6. **Governance**
   - RootApproval / standing grant / revocation / freeze / budget / key history。
   - Rulesets、App 权限、required checks 的 as-code + drift detection。

### Phase 2：产品化与社区

- 可运行的本地 demo（mock forge），覆盖成功、C0 拒绝、replay、stale head、rename、artifact 攻击、merge 竞态。
- `ch why` / `ch observe` / audit export / metrics。
- 成本模型：per-PR 预算、merge-queue 放大、evidence cache、docs-only fast path。
- 公开仓库/安装路径/release artifact/issue template/CoC；如果继续私有，就不要把 Apache-2.0 + CONTRIBUTING 当作社区承诺。

---

## 8. 目标架构草图

```text
[Untrusted PR run]  (no secrets)
        |
        v
[Artifact]  content-addressed, size-limited, schema-validated
        |
        v
[Untrusted parser / sandbox]  (no secrets, no host mounts)
        |
        v
[Trusted verifier]  pinned image, code from main, no PR code
        |
        +--> [Evidence: in-toto/DSSE, JUnit/log/coverage, OIDC]
        +--> [Policy decision: OPA/Rego, digest-bound]
        |
        v
[Admission service]  separate key, separate trust domain
        |
        v
[MergePermit]  TTL, nonce, epoch, result_tree_sha, evidence/policy digests
        |
        v
[Persistent CAS ledger]  consume-before-merge, idempotency key
        |
        v
[Merge queue / merge_group]  candidate-tree re-gate
        |
        v
[Receipt]  actual landed tree, signed, hash-chained
        |
        v
[Audit / why / observe / export]
```

关键原则：

- **不要**把 GitHub Actions workflow 叫作 trusted verifier；它只是执行环境。
- **不要**用 per-run `$RUNNER_TEMP` ledger 实现 single-use。
- **不要**让 report 既说 “authorizes_merge: false” 又实际授权 merge。
- **不要**把 “路径黑名单 + 自报测试” 叫作独立证据。
- **不要**在没有 C0 root authorization、revocation、freeze 的情况下声称 constitutional root。
- **要**让每个 permit/receipt 都能回答：哪个 principal、哪份 evidence、哪个 policy、哪棵树、哪次 merge、实际落树是什么。

---

## 9. 值得保留的部分

- 问题定义清晰：agent throughput vs human approval throughput。
- C0/constitutional root 的概念是正确的，即使实现未完成。
- exact-tree、single-use permit、signed evidence、receipt 的方向正确。
- adjudicator / merger 身份分离是正确的方向，比单 App 全权限好。
- shadow 模式、red mode 声明、final audit、incident、key rotation 文档体现了较强的工程反思文化。
- 35 个纯函数测试和 schema 文件说明核心概念已有最小落地，不是纯 PPT。

---

## 10. 已知/已承认的限制（避免重复发现）

以下内容在仓库文档中已有记录，评审时不应把它们当作“新发现”；但它们仍然是阻断生产/不可信贡献者的原因：

- per-run ledger，不是持久 CAS：`docs/design/trusted-verifier.md:43-49`、`docs/releases/v0.1.md:31`。
- 没有 `merge_group` candidate-tree re-gating：同上。
- raw tests 没有被独立 attest：`docs/design/trusted-verifier.md:45`。
- 没有 RootApproval 自动化；C0 硬失败 + root bypass：`docs/releases/v0.1.md:13,33`。
- 没有 GitLab/Gerrit 实现：README。
- 没有 auto-deploy/release：README。
- 没有 production-grade transparency log；cosign 使用 `--insecure-ignore-tlog`：`docs/design/signature-choice.md`、`docs/design/a1-evidence.md`。
- 1-of-1 solo root，key loss 可能不可恢复：`root/trustees.yaml`、`docs/design/c0-and-root.md`。

---

## 11. 开放问题（需要产品/架构决策）

1. v0.1 的威胁模型是“同仓库 agent PR”还是“不可信外部贡献者”？前者可以接受更多 red-mode 限制；后者必须先完成 P0-01/02/03/04。
2. GitHub Actions + App 是否被接受为可信 verifier 的宿主？如果不是，需要独立服务或 pinned container + digest。
3. “single-use” 是 v0.1 必须，还是 post-v0.1？如果是必须，per-run ledger 不能存在。
4. Evidence 标准是自定义 JSON、in-toto/DSSE，还是两者兼容？当前文档和代码不一致。
5. C0 是全部 root per-change，还是允许 standing grant + agent quorum？如果允许，grant 的 scope/quorum/revocation 必须先定义。
6. 持久 ledger 的 backend 是 protected git ref、Postgres，还是 Tessera/Rekor？不同选择影响 CAS 和 audit 语义。
7. 是否接受“docs-only” fast path？当前 docs PR 仍会跑完整测试并生成 permit。
8. 是否要把 `README`/状态页的 “working/complete” 改成 capability matrix？这是对外信任问题，不只是文档问题。

---

## 12. 附录

### A. 复现命令

```powershell
cd E:\source_code\change-harness
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v

python -c "from change_harness.policy import _match; print(_match('docs/a.md','**/*.md')); print(_match('foo/bar.pth','**/*.pth'))"
```

### B. 关键行号索引

| 主题 | 位置 |
|---|---|
| PR head 执行测试/证据 | `.github/workflows/evidence.yml:17-34` |
| trusted verifier 复制 raw | `scripts/trusted_evidence.py:64-95` |
| 测试计数解析 | `scripts/ci_evidence.py:24-34,121-135` |
| permit 字段 | `src/change_harness/permit.py:18-20,39,41,43-55` |
| verify C0/测试检查 | `src/change_harness/verify.py:70-71,78-90` |
| policy matcher | `src/change_harness/policy.py:35-40,57-82` |
| ledger 幂等检查 | `src/change_harness/ledger.py:108-115` |
| merge/report 检查 | `scripts/merge_pr.mjs:22-28,60-73,90-94,157-159` |
| ledger append | `scripts/merge_pr.mjs:97-155` |
| workflow secrets/download | `.github/workflows/verdict.yml:40-49,51-89` |
| workflow sign/consume | `.github/workflows/verdict.yml:104-125` |
| merge job | `.github/workflows/verdict.yml:149-186` |
| schema 测试 | `tests/test_schemas.py:10-18` |
| trust policy 检查 | `scripts/check_trust_policy.py:12-13,52-69` |
| gates pin | `root/gates.lock:14-30` |
| CODEOWNERS | `.github/CODEOWNERS:1-6` |
| 新 standing grant 设计 | `docs/design/c0-standing-grants.md:11-39,47-53` |

### C. 严重度定义

- **P0**：信任边界可被绕过、merge 授权可伪造/重放、密钥暴露面、默认行为可能造成错误合并。
- **P1**：生产可用性/可审计性/正确性阻断项；不会立即导致未授权 merge，但不能支撑产品承诺。
- **P2**：工程质量、文档、社区、可复现性、UX。

### D. 一句话结论

**当前更像一个带 merge 按钮的 policy-shadow prototype，而不是可信的 change admission controller。** 在打开 auto-merge 之前，至少先完成 “可信证据 + 第一类 merge permit + 持久 ledger + 实际落树校验” 这四件事；否则建议只用于 shadow/demo，并明确告诉使用者：C0 是手工 bypass，证据是 PR 自报，permit 不是真正的 single-use。

---

## 13. 设计目标校正与评审自纠（2026-11-23 复盘）

本节用于纠正上面评审中那些**默认了 human-in-the-loop**、与本项目目标不一致的建议。项目目标应理解为：

- **人退到环外**：不做 per-PR human approval，不把“人工 review”当作主控制面。
- **agent 之间协同**：author、reviewer、fixer、merger 是不同 seat；未来主要是 agent 互相 attest、互相挑战、共同推进工程。
- **root 是权威源，不是 reviewer**：root 签宪法、standing grant、revocation、freeze；C0-critical 才保留最后的人工/root 兜底。
- **确定性机器证据优先**：能由机器验证的，不靠 prose/label/self-report；agent 的判断必须以 signed attestation 进入证据链。

### 13.1 需要校正的建议

| 我之前的建议 | 为什么不符合目标 | 校正后的建议 |
|---|---|---|
| “R1-R3 需要 review” | 容易被读成人工 per-PR review | R1-R3 需要 **独立的 agent quorum + signed attestation + 确定性测试证据**；不是人工 review |
| “C0 每个 PR 都 root approval” | 会把人重新拉回 per-PR 环内 | C0-scoped 用 **root-signed standing grant + 两个独立 agent seat**；只有 C0-critical（gate/verifier/root/signing key/agent 权限/required checks）才 per-change root signature 或 root bypass |
| “补 CODEOWNERS 覆盖 src/scripts/policies” | CODEOWNERS 是人工 reviewer 机制，不是 agent 协同的主路径 | 主路径是 **machine-readable seat/authority registry + signed attestation + quorum**；CODEOWNERS 只作为 C0-critical/root bypass 的最后兜底 |
| “R0-only 是产品状态” | R0-only 是止血，不是目标；直接把它当终态会阻止 agent 协同推进 R1-R3 | 明确写“R0-only 是临时 containment”；恢复 R1-R3 的前置条件是 agent quorum、独立证据、hidden tests、exact-tree |
| “docs/reviews 至少 R3 或 C0” | C0 会重新引入人工 root；不是所有 truth docs 都需要 root | truth docs（status/review/plan）需要 **agent quorum + signed attestation + 可验证证据**；只有宪法级 truth 才 C0 |
| “必须用 OPA/Rego、in-toto/DSSE” | 技术选型不是目的；自定义但可验证的 policy/evidence 也可以成立 | 先保证 **claim 与实现一致、schema 可执行、测试可复现**；OPA/in-toto 是可选实现，不是硬性要求 |
| “公开仓库/社区/install path”是优先项 | 这是 adoption/community 问题，不是 agent 协同 gate 的阻断项 | 保留为 P2；先完成 agent-to-agent trust、evidence、merge authorization、observability |
| “RootApproval 自动化” | 容易理解成每个 C0 都要人 | 用 **standing grant 授权 C0-scoped**；RootApproval 只用于 C0-critical 或 grant 之外的例外 |
| “merge queue / auto-revert” | 这不是人工机制，和 agent 协同不冲突 | 保留：exact-tree 需要 merge queue/`merge_group` 或串行 merge + 实际落树校验 + auto-revert |
| “JUnit/log/hidden tests” | 不是人工，是机器证据 | 保留，并且应由 **独立 agent/独立 trust domain** 运行，而不是同一个 PR-run harness 自报 |

### 13.2 在这个目标下，真正核心的优先级

1. **Agent-to-agent trust**
   - `Seat`/`Principal`/`AuthorityGrant` 真正可执行；author/reviewer/fixer/merger 不能同 principal。
   - 两个 seat 的独立性需要绑定 vendor、model family、framework、credentials、context isolation、prompt/policy digest；不能只靠“两个 App ID”。
   - `attestations` 必须 signed，绑定 subject digest；当前 schema 有字段，但代码没有验证。

2. **独立测试证据**
   - PR-run harness 仍然能决定 `tests`/`verdict`；这必须改为 main/pinned harness，或多个独立 agent 在隔离环境重跑。
   - 加 JUnit/log digest；R1+ 加 hidden tests/coverage/mutation；测试子进程不能拿到 OIDC token-request 环境。
   - `R0-only` 只是 containment，不是“证据问题已解决”。

3. **Merge authorization**
   - 保留 permit + 持久 CAS ledger + TTL + actual landed tree；这是 agent 自动合并的基础。
   - 继续把 `epoch`/`revocation_digest`/`authority_set_hash`/`check_run_id`/`app_id`/`merge_group_ref` 变成真实值，否则 grant/quorum 无法审计。

4. **Exact tree**
   - merge queue/`merge_group` 或串行 merge；事后 tree check + `FAILED` 只是检测，不是阻止。
   - 失败 auto-revert/告警；ledger 记录实际 landed tree。

5. **C0 standing grants**
   - root 签 grant；grant scope 只能收窄 policy，`forbidden_paths` deny-overrides；grant 不能覆盖 gate/verifier/root/signing key/agent 权限。
   - C0-scoped 需要两个独立 agent seat + signed attestation + deterministic evidence；C0-critical 才 per-change root。
   - grant 要进 `gates.lock`/trust-policy，带 epoch/revocation/expiry；`grants.py` 的 matcher 也要和 `policy.py` 一致（当前 `grants._match` 仍旧）。

6. **Truth docs 与 observability**
   - status/plan/reviews 不是普通 R0 文档；至少需要 agent quorum + signed attestation；宪法级才 C0。
   - `ch why`/`ch observe`、结构化 audit、metrics、ledger export 是 agent 协同的“共享记忆”，优先级应高于社区安装路径。

7. **Policy/schema**
   - `default_risk=C0` 是对的方向；继续补 JSON Schema 强制校验、matcher 表驱动测试、NUL/rename/Unicode/submodule/symlink 测试。
   - 修 `docs/review/**` 单复数；不要让 review/status 文档作为普通 R0 自动合并。

### 13.3 不应该再提的建议

- 不要把“增加人工 per-PR review”作为修复 agent 协同 gate 的主要方案。
- 不要要求每个 C0-scoped 变更都走 root/human；应该走 standing grant + agent quorum。
- 不要把 CODEOWNERS 当作主控制面；它是 C0-critical 的兜底。
- 不要为了“合规叙事”强行要求 OPA/in-toto；先保证 claim 与实现一致、schema/测试可执行。
- 不要把 `R0-only` 当作目标状态；它只是当前安全止血。
- 不要把公开仓库/社区/安装路径列为阻断项；它们是 P2。

### 13.4 校正后的结论

当前代码是一个 **R0-only、带持久 CONSUMED ledger 的 preview merge gate**；P0-01 已修，P0-03/P0-04 大部分修，P0-02/P0-05 部分修。**要走向“人环外、agent 协同”的目标，下一步不是加人工，而是补：agent quorum/attestation、独立测试证据、真实 permit/ledger 字段、merge queue/auto-revert、standing grant 接线、truth-doc quorum、observability。**
