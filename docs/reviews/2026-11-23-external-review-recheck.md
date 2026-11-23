# Change Harness 外部评审复审（2026-11-23）

> **Historical snapshot**：本文是 `0523cc3` 基线复审。Active findings 以 `docs/reviews/README.md` 为准；已修复项（如 C-02 R0-only 表述、C-04 actual tree）已从 active 移除并在 README Closed 表记录。不要用本 snapshot 的状态表作为当前 open 清单。

- 复审对象：工作区 `E:\source_code\change-harness`
- 原评审基线：`3c823c0`（`docs: add c0 standing grant design (#71)`）
- 本次复审版本：`0523cc3`（`docs/default-c0-smoke`）
- `main` 版本：`b0df281`（`fix: default to c0 and nul-safe path classification`）
- 说明：工作区当前在 `docs/default-c0-smoke`，与 `main` 的差异只有 `docs/status.md` 两行；代码内容与 `main` 一致。
- 测试：`PYTHONPATH=src python -m unittest discover -s tests -v` → **56 tests OK**（Python 3.12.10，Windows）。

> **设计目标校正**：目标是 **human out of the loop、agent 之间协同、尽量少的人工参与**。本文中 “R1-R3 需要 review” 指 **独立 agent quorum + signed attestation + 确定性证据**，不是人工 per-PR review；`R0-only` 是临时 containment，不是目标；CODEOWNERS 只是 C0-critical/root bypass 的最后兜底。完整自纠见原评审 §13。

> 结论先行：**没有全部处理完毕。**
>
> - P0-01（artifact 隔离）已修；
> - P0-03（permit/ledger/merge 授权）大部分修；
> - P0-04（实际落树）已从“完全不校验”变成“合并后校验并记录”，但不是“合并前阻止”；
> - P0-02（测试证据）和 P0-05（policy/schema/C0）仍是部分修复；
> - 多数 P1 仍未修，且出现了一个重要的产品表述漂移：**代码现在只允许 R0 自动合并，README/SECURITY 仍写 L5 all-risk R0-R3。**

---

## 1. 本次复审状态矩阵

| 原 finding | 状态 | 当前证据与说明 |
|---|---|---|
| P0-01 不可信 artifact 在带密钥 job 中解析 | **已修** | 新增无密钥 `inspect` job（`.github/workflows/verdict.yml:19-46`）；`inspect_artifact.py:23-88` 只读 `evidence-raw.json`，限制条目/大小，拒绝 `..`/绝对路径/符号链接；`verify` job 下载 sanitized artifact 后才 materialize secrets（`:103-117`）。测试：`tests/test_inspect_artifact.py`。 |
| P0-02 测试证据自报 / 无独立 OIDC | **部分修** | OIDC 已实现：`evidence.yml:22-26,37-52`、`verify_oidc.mjs`、`inspect_artifact.py`；`trusted_evidence.py:74-90` 要求 verified OIDC、repo、ref。base-tree tests（`evidence.yml:28-35`）也是改进。但 `trusted_evidence.py:103-114` 仍复制 raw 的 `tests`/`execution`；`ci_evidence.py:68-70` 仍由 PR head 脚本执行测试并生成计数；没有 JUnit/log digest/hidden-test oracle。`docs/reviews/2026-11-23-oidc-provenance.md:13-19` 自己也把这些列为 open P1。 |
| P0-03 permit/ledger/merge 授权 | **大部分修** | `merge_pr.mjs:23-42` 要求并校验 permit 字段/TTL；`:166` 在 merge 前写持久 ledger `CONSUMED`；`:187` 写 `MERGED`；merge job 先验证 permit/evidence/report 签名（`verdict.yml:203-207`）；replay 检查在 `merge_pr.mjs:100-102`。残留：`permit.py:39-47` 的 `authority_set_hash`/`epoch`/`revocation_digest`/`ledger_seq`/`check_run_id` 仍是常量/硬编码；ledger event 未签名；`merge_pr.mjs:160` App ID 硬编码；`LocalLedger._existing` 仍只检查 request_id（`ledger.py:108-115`）。 |
| P0-04 精确树 / 合并竞态 / 实际落树 | **部分修（检测而非阻止）** | `merge_pr.mjs:173-187` 现在 fetch merge commit、比较实际 tree；不一致写 `FAILED` 并非零退出；`merged=false` 也非零退出。仍直接 `PUT /merge`（`:167-171`），没有 `merge_group`；main 在检查后移动仍可能先合并，再被事后判定 `FAILED`；没有 auto-revert。 |
| P0-05 policy/schema/C0 | **部分修** | `default_risk` 改为 `C0`（`policies/change-harness.policy.json:6`）；`policy.py:35-45` 修了常见 `**`；NUL-delimited paths（`ci_evidence.py:54-61`、`policy.py:90-100`、`diff_paths.py`）；evidence schema 允许 `limitations`/空 `signatures`/OIDC claims（`spec/v0.1/evidence-bundle.schema.json`）。但：没有 `jsonschema` 强制校验；`grants.py:20-25` 仍是旧 matcher；`CODEOWNERS` 仍缺 `src/`、`scripts/`、`policies/`；`gates.lock` 仍只 pin `verify.py`；`docs/review/**` vs 实际 `docs/reviews/**` 的 R0/R3 语义仍有问题。 |
| P1 permit 字段与身份配置 | **未修** | `permit.py:18-20,39-47` 仍硬编码 App/installation、假 `merge_group_ref`、常量 epoch/revocation/ledger_seq、`check_run_id=0`；`merge_pr.mjs:160` 仍硬编码 `app.id === 5871655`。 |
| P1 报告签名 / 独立 decision key | **未修** | `verdict.yml:166` 仍用 evidence key 签 report；`docs/design/a1-evidence.md:89` 自己列为 remaining；permit 有独立 key，但 report 没有。 |
| P1 ledger 可审计性 | **部分** | 已有持久 `CONSUMED`/`MERGED`/`FAILED`（`merge_pr.mjs:96-132,166-187`），但 event 未签名，`receipt.schema.json` 仍未使用，`prev` 链没有 verifier，ledger 分支保护仍依赖外部 ruleset；如果 `MERGED` append 失败，merge 已发生但 receipt 缺失。 |
| P1 rename 计数 / CRLF / 本地 ledger | **未修** | `verdict.yml:94-101` 仍用 `--no-renames` 的路径数对比 API `changed_files`，rename 很可能被误杀且没有测试；`check_trust_policy.py:12-13` 与 `signature.py` 的 raw digest 规则仍不一致；`LocalLedger._existing` 仍只比 request_id。 |
| P1 gate pin / CODEOWNERS | **部分/未修** | `gates.lock` 更新了 `verify.py` 与 evidence schema 的 pin；但仍没有 pin `trusted_evidence.py`、`inspect_artifact.py`、`verify_oidc.mjs`、`diff_paths.py`、`merge_pr.mjs`、workflows；`CODEOWNERS` 仍缺 `src/`、`scripts/`、`policies/`，且仍包含不存在的 `/core/gate/`。 |
| P1 C0/root/revocation/freeze/budget | **设计-only** | `grants.py`、`root/standing-grants.example.json`、`root_sign_grants.ps1` 已加入，但 `trusted_evidence.py` 没有调用 grants；没有 grant signature 验证、seat quorum、revocation、freeze、budget、key history；`root/revocations/`、`root/forge.lock` 仍不存在。`docs/status.md:87` 也写 “activation waits”。 |
| P1 文档/产品表述 | **变差/需澄清** | 代码现在 `trusted_evidence.py:93-94` 拒绝所有非 R0，但 `README.md:97`、`SECURITY.md:5`、`docs/status.md:46` 仍写 L5 all-risk R0-R3。`README.md:9,58,94` 与 `docs/reviews/2026-11-23-oidc-provenance.md:19` 的 “ledger per-run” 需要拆成两个概念：**permit-consumption ledger 仍是 local `$RUNNER_TEMP`**，**merge-event ledger 已是持久 branch**；两者都叫 “ledger” 会误导。 |
| P1 测试/CI/可复现性 | **部分** | 测试从 35 增至 56，新增 `diff_paths`、`grants`、`inspect_artifact`、policy globstar、OIDC 结构测试。但仍没有 `merge_pr.mjs`/`check_run.mjs`/`verify_oidc.mjs` 的真实测试，没有 GitHub API mock，没有 schema 校验，没有 lint/actionlint/shellcheck，没有 `actions/setup-python`，没有 pin `ubuntu-latest`/Python/Node。 |
| P1 upstream pins / cost / observability | **未修** | `upstream/pins.yaml` 仍全部 pending，CI 仍不检查；没有 budget/circuit breaker/auto-revert；`ch why`/`ch observe` 仍未实现；audit 仍以 artifact 为主。 |

---

## 2. 本次复审发现的新问题/回归

1. **代码行为已改成 R0-only，但产品文档仍宣称 L5 all-risk**
   - 代码：`trusted_evidence.py:93-94` 对任何非 R0 直接追加 error。
   - 文档：`README.md:97`、`SECURITY.md:5`、`docs/status.md:46` 仍写 R0-R3 自动合并。
   - 影响：外部读者会以为 R1-R3 仍可自动合并；实际会被 verdict 拒绝。反之，如果以后重新打开 R1-R3，当前 P0-02 的“测试证据自报”会立刻重新成为实质风险。

2. **`docs/reviews/**` 被政策当成 R0**
   - `policies/change-harness.policy.json:41-43` 写的是 `docs/review/**`（单数），实际目录是 `docs/reviews/`（复数）。
   - `docs/reviews/**` 落到 `docs/**`（R0），意味着评审报告、OIDC 复盘、状态类文档可以被自动合并。对一个以 audit/evidence 为卖点的项目，这是治理漏洞。
   - 建议：`docs/reviews/**` 至少 R3，或 C0；`docs/status.md`、`docs/plan.json` 也应作为受保护的项目真相文档处理。

3. **rename 计数误杀风险仍在**
   - `verdict.yml:76` 使用 `git diff --name-only -z --no-renames`，`:96-101` 与 GitHub API 的 `changed_files` 比较。
   - GitHub 对 rename 通常计 1 个文件，而 `--no-renames` 产生 2 条路径；任何 rename PR 都可能在这里 fail closed。
   - 没有对应测试；`tests/test_diff_paths.py` 只测 NUL 解析，不测与 API 计数的交互。

4. **OIDC verifier 没有真实测试**
   - `tests/test_inspect_artifact.py` 用一个假 Node 脚本输出 claims，没有验证 `verify_oidc.mjs` 的 JWKS、ref、run_id、workflow_ref、过期逻辑。
   - 真实 OIDC 只在 live PR #87/#90 上验证；如果 GitHub claims 类型/格式变化，可能 fail closed（安全但脆弱）。
   - `evidence.yml` 仍在 `id-token: write` 的同一 job 跑 PR 代码，PR 代码可以 mint/覆盖 token；`docs/reviews/2026-11-23-oidc-provenance.md:16` 已列为 open P1。

5. **实际落树校验发生在 merge 之后，没有 auto-revert**
   - `merge_pr.mjs:177-187` 是“事后检测”：如果 main 在检查后移动，merge 已发生，脚本只能写 `FAILED`。
   - 对“admission controller”来说，需要 merge queue/`merge_group`，或至少 auto-revert + 告警；当前只是把事故从“静默错误记录”变成“显式失败记录”。

6. **`trusted_evidence` 仍复制 raw tests/execution**
   - OIDC 只证明 artifact 来自那个 run，不证明 `tests`/`verdict` 由可信 harness 计算。
   - 目前靠 `scripts/**`/`.github/**` 的 C0 + R0-only 兜底；如果恢复 R1-R3，这是首要 reopened issue。

7. **`permit` 的审计字段仍是装饰**
   - `epoch=1`、`revocation_digest` 空、`authority_set_hash` 常量、`ledger_seq=1`、`check_run_id=0`、`merge_group_ref` 假 ref、App ID 硬编码。
   - merge 现在校验 permit 的 bindings/TTL，但不校验 epoch/revocation/authority；这些字段无法支撑“谁在什么授权下放行”的审计问题。

8. **`check_trust_policy` 的 pin 覆盖仍不完整**
   - 只 pin `src/change_harness/verify.py` 和 schema、公钥；没有 pin 新增的 `trusted_evidence.py`、`inspect_artifact.py`、`verify_oidc.mjs`、`diff_paths.py`、`merge_pr.mjs`、workflow。
   - `gates.lock` 里还有未被检查的 `public-key` 条目；`gate.commit` 也不与 HEAD 比较。

9. **本地 ledger 的 `_existing` bug 仍未修**
   - `LocalLedger.consume` 命中已有记录时只比较 `request_id`，不比较 permit digest/bindings（`ledger.py:108-115`）；`lookup` 会检查，二者语义不一致。

10. **`CODEOWNERS` 仍与 C0 策略不一致**
    - `src/**`、`scripts/**`、`policies/**` 是 C0，但没有 code owner；`/core/gate/` 路径不存在。
    - 如果保留人工/root 兜底，这会让 bypass 变更未必触发正确 reviewer；但主路径仍应是 machine-readable seat/authority registry + agent quorum，而不是把 CODEOWNERS 当主控制面。

---

## 3. 逐项回答“之前是否已经处理完毕”

- **P0-01：是，已处理。** 带密钥 job 不再解析原始 artifact；新增无密钥 inspect + safe parser + OIDC 校验。
- **P0-02：没有完全处理。** OIDC 和 base-tree tests 是实质改进，但测试计数/执行信息仍由 PR-run harness 生成；在 R0-only 下风险被限制，在恢复 R1-R3 时风险回来。需要 JUnit/log digest、hidden tests、可信 harness 或“由 trusted job 重跑”。
- **P0-03：大部分处理。** permit 现在是 merge 的必需输入，TTL/签名/持久 CONSUMED 都在；但 permit 的审计字段仍是假的，ledger 未签名，App ID 仍硬编码。可以认为“single-use 基本成立”，但不能认为“authorization provenance 完整”。
- **P0-04：部分处理。** 实际 landed tree 已校验并记录，merge 失败已非零退出；但没有 merge queue/自动回滚，竞态仍是“先 merge 后失败”。如果要“精确树保证”，还没完成。
- **P0-05：部分处理。** default C0、常见 globstar、NUL paths、schema 字段漂移都修了；但 schema 未强制执行、`grants._match` 仍旧、`CODEOWNERS`/`gates.lock`/review-doc 分类仍有洞。C0 standing grant 仍是设计 + 未接线。
- **P1：大部分未完成。** 具体见上面的矩阵。

---

## 4. 复审建议（按优先级）

1. **先把 R0-only 的产品表述统一**
   - 更新 `README.md`、`SECURITY.md`、`docs/status.md`、`docs/design/trusted-verifier.md`：当前实际是 “R0-only auto-merge；R1-R3 需要独立的 agent quorum/证据”，不是 L5 all-risk，也不是人工 per-PR review。
   - 如果目标仍是 R0-R3，先补 P0-02 的独立测试证据 + agent quorum，再打开；R0-only 只是临时 containment。

2. **把 `docs/reviews/**`、`docs/status.md`、`docs/plan.json` 纳入更强的 truth-doc 保护**
   - 修 `policies/change-harness.policy.json` 的 `docs/review/**` 单复数错误。
   - 评审/状态文档是项目真相，不应作为普通 R0 文档自动合并；优先用 agent quorum + signed attestation 保护，只有宪法级 truth 才 C0/root。

3. **补 P0-02 的独立证据**
   - 由 main 上的 pinned harness 生成 evidence，或在 trusted job 重跑测试。
   - 增加 JUnit/log digest；R1+ 增加 hidden tests/coverage/mutation。
   - 把 token minting 从 PR-code job 拆出去；测试子进程不要拿到 token-request 环境。

4. **把 P0-04 从“事后检测”变成“事前阻止”**
   - 使用 merge queue/`merge_group` 重新 gate candidate tree；或实现串行 merge + auto-revert。
   - 继续保留实际落树校验和 `FAILED` 记录。

5. **让 permit 字段真实**
   - `epoch`/`revocation_digest`/`authority_set_hash`/`check_run_id`/`app_id`/`merge_group_ref` 从真实配置/授权计算；不要用常量。
   - 把 `permit_digest` 和 permit 签名在 merge 脚本中直接校验，不只依赖 workflow step。

6. **补 gate pin 与兜底 reviewer 配置**
   - `gates.lock` pin 所有 gate 脚本/workflow，或 pin 一个 verifier container digest；删除/校验 dangling `public-key`；检查 `gate.commit`。
   - 主路径应是 machine-readable seat/authority registry + agent quorum；如果保留人工兜底，再让 `CODEOWNERS` 覆盖 `src/**`、`scripts/**`、`policies/**`、`Makefile`、`pyproject.toml`，删除不存在的 `/core/gate/`。CODEOWNERS 不是 agent 协同的主控制面。

7. **补测试**
   - `verify_oidc.mjs` 的真实 JWKS/ref/run/expiry 测试（用本地 JWKS fixture）。
   - `merge_pr.mjs` 的 mock GitHub API 测试：permit 过期、replay、landed tree mismatch、merge 失败、ledger append 失败。
   - rename 计数测试；schema validation 测试；workflow/actionlint。
   - 当前 56 个单测全绿，但没有覆盖这些关键路径。

---

## 5. 一句话结论

**P0-01 已经处理完毕；P0-03/P0-04 已从“缺失”变成“有实现、但仍不完整”；P0-02/P0-05 是部分修复；P1 大多数仍在。** 现在最准确的表述是：**一个 R0-only、带持久 CONSUMED ledger 的 preview merge gate**，还不是 README 宣称的 L5 all-risk admission controller，也不是完整的 constitutional root。
