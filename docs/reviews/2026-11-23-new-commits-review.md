# Change Harness 新提交评审（2026-11-23）

- 状态：Review only，供实现 agent / QA / root 参考
- 复审 HEAD：`5bd67b7`（`fix: enforce verification autonomy ceiling`）
- 测试：`PYTHONPATH=src python -m unittest discover -s tests -v` → **140 tests OK**
- 复审范围：
  - `dc23db7 feat: add provider-neutral forge port`
  - `bda4119 feat: add executable agent quorum primitive`
  - `3164814 feat: add reviewer routing plan`
  - `44440e4 feat: add adopter runtime evidence runner`
  - `9528212 feat: execute verification profiles`
  - `5bd67b7 fix: enforce verification autonomy ceiling`
  - 对应 `docs/design/role-contract.md`、`runtime-contract.md`、`verification-profile.md` 更新
  - 既有 `trusted-verifier.md`、`a1-evidence.md`、`ledger.md`、`c0-standing-grants.md`
- 说明：本文件只做评审，不改源码/设计文档。
- **Active findings 以 `docs/reviews/README.md` 为准**。本文件是 `5bd67b7` 的 snapshot；已修复项已从 active 表移除，只在 README 的 Closed 表保留 closure evidence。

---

## 0. 结论

这一轮推进是实质性的：

- 新增 **ForgePort**（provider-neutral change/commit/merge primitive）；
- 新增 **Attestation/Quorum**（signed claim + independence tuple + deterministic quorum）；
- 新增 **Role routing**（R0-R3/C0 reviewers + root requirement）；
- 新增 **Runtime evidence runner**（keyless env scrub + JUnit + timeout + `authorizes_merge:false`）；
- 新增 **Verification profile**（verify/merge/daily/weekly + autonomy ceiling）；
- 测试从 56 增至 140。

但这些仍是 **primitive**，不是 gate 能力：

- Attestation/quorum 没有接入 `trusted_evidence`/permit/verdict；
- Role routing 没有接入 gate；R3 的 root requirement 与 “R0-R3 L5 no-human” 目标冲突；
- Runtime/verification profile 没有接入 signed evidence bundle；
- ForgePort 没有替换 `merge_pr.mjs` 的 GitHub 直连；
- 当前 gate 仍是 **R0-only**，不能对外声称 L5/R1-R3。

**本轮的 review 重点不是“又缺什么功能”，而是“这些 primitive 的信任边界和契约是否足以支撑 agent quorum”。**

---

## 1. 新能力状态

| 能力 | 代码 | 状态 | 关键风险 |
|---|---|---|---|
| ForgePort / ChangeRef / Commit | `src/change_harness/forge.py:24-131` | primitive + tests | 未接入实际 GitHub/GitLab adapter；merge 仍走 `merge_pr.mjs` |
| Attestation / Quorum | `src/change_harness/attestation.py:89-421` | primitive + tests | 独立性字段仍是 self-asserted；seat uniqueness/policy binding 缺失 |
| Role routing | `src/change_harness/roles.py:37-259` | primitive + tests | R3 root 与 L5 目标冲突；seats informational；无 max seats |
| Runtime evidence | `src/change_harness/runtime.py:47-126` | primitive + tests | env scrub 不完整；JUnit 可选；head 未验证；child process 未杀 |
| Verification profile | `src/change_harness/verification.py:28-208`、`verify_profile.py:13-57` | primitive + CLI | 未接入 signed evidence/permit；phase command 信任边界 |
| Autonomy ceiling | `verification.py:161-181`、`tests/test_verification.py` | implemented primitive | 只在 profile 层；gate 仍未使用 |

---

## 2. 全局冲突的状态（相对 `2026-11-23-design-docs-revision-guidance.md`）

| ID | 冲突 | 状态 | 说明 |
|---|---|---|---|
| G-01 | R3 root vs L5 no-human vs R0-only | **仍开放，且已进入代码** | `roles.py:138-149` 明确 R3 `root_required=True`；`c0-standing-grants.md:7` 仍说 R0-R3 no human；README/SECURITY 现在写 R0-only；目标 L5 未决 |
| G-02 | permit ledger vs merge ledger 混名 | **仍开放（命名/审计）** | README 已准确写 permit ledger per-run；但 `ledger.md` 仍写 pre-merge CONSUMED remaining，`merger-identity.md:46-48` 仍 per-run，merge ledger 未签名 |
| G-04 | C0 path 漂移 | **未修** | `c0-and-root.md:18` 仍 `core/gate/**`；实际 `src/`/`scripts/` |
| G-05 | secrets P0 | **未修** | `role-contract.md:40` 仍 blocking；runtime/adapter 未接入 protected env/external signer |
| G-06 | model family 独立性 | **更严重** | `attestation.py:48`/`roles.py:43` 把 `model_family` 设为必填 string；无 provenance/unknown；第三方框架隐藏 model 时只能伪造或无法使用 |
| G-07 | upstream pins pending | **未修** | `upstream/pins.yaml` 仍全 pending；`ci.yml` 仍无 upstream check |
| G-08 | 未实现能力被写成已实现 | **部分** | 新增 primitive 的 docs 有些写“implemented”，但 gate 未接线；`runtime-contract` 仍写 not implemented，已 stale |
| G-09 | roadmap/plan 不一致 | **未修** | plan 仍无 upstream 节点；M5 仍最后 |
| G-10 | 文档生命周期缺失 | **未修** | 仍无 `docs/design/README.md`、front matter、owner/last_verified |

> **已关闭**：G-03（README/SECURITY/status vs R0-only）于 2026-11-23 关闭；README/SECURITY/status 已改为 R0-only preview / R1-R3 target。按本 review 机制，G-03 不再作为 active finding；closure 见 `docs/reviews/README.md` C-02。README 中 OPA/Rego/exact-tree/merge queue 的 target 表述仍由 G-08/D-10 跟踪。

---

## 3. 新 findings

### NC-01（P0 for L5）：quorum 的独立性是 self-asserted，不是 machine-checked

**证据**

- `Attestation` 的 `vendor`、`model_family`、`framework`、`context` 都是必填字符串（`attestation.py:44-55,109-129`）。
- `verify_quorum` 只比较 string 值（`attestation.py:205-238`），并要求签名验证器通过（`:283-406`）。
- 但 `signature_verifier(attestation)` 只验证“某个 key 签了这段内容”，没有验证：
  - 这个 key 属于 `attestation.principal`；
  - 这个 principal 属于 `attestation.vendor`/`seat`；
  - `framework`/`context` 与运行时 manifest 一致；
  - `model_family` 来自 provider/gateway 的可验证来源。

**影响**

一个 operator 如果控制两个 principals/keys，可以提交两条内容不同（vendor/model/framework/context）的 attestation，满足 quorum；单 agent 也可以伪造“独立”tuple。**这正是 agent collusion 的核心风险，当前 primitive 没有解决。**

**建议**

1. 引入 **trusted seat registry**：seat → principal → vendor/framework/runtime/context 的 root-signed 映射；attestation 只引用 registry 条目，不自由填 vendor/model。
2. `signature_verifier` 返回 key/issuer，并校验 key 属于 registry 中的 principal。
3. 或者 attestation 由 **独立 trust domain 的 gateway** 签发 `RuntimeManifest`，由 verifier 从 manifest 派生独立性字段。
4. 加 negative test：两个 principal 填不同 vendor 但同一 registry/vendor → 拒绝；单 agent 伪造 tuple → 拒绝。

### NC-02（P1）：`required_seats` 没有强制 seat 唯一性

**证据**

- `attestation.py:372-406` 检查 `(principal, seat)` 重复和 principal 重复，但**不检查 seat 名重复**。
- `roles.py:37-51` 的 `Reviewer.seats` 是 informational；`roles.py:177-185` 只比较 vendor/model/framework/context；`role-contract.md:29` 说有 seats，但 routing 不强制。
- `required_seats` 在 `attestation.py:412` 按 `len(ordered)` 计数，不是 unique seat 数。

**影响**

两个不同 principal 使用同一个 seat 名可以满足 `required_seats=2`；seat 是审计/职责边界，不能只当标签。role contract 的 “seat” 语义被削弱。

**建议**

- `QuorumPolicy` 增加 `required_seat_names` 或 `allowed_seats`；`verify_quorum` 强制 unique seat；
- `roles.route_change` 强制 selected reviewers 的 seats 不重叠（或明确 seats 只是显示）；
- 加 negative test：same seat + different principals → reject。

### NC-03（P1）：R3 root requirement 与 L5 目标冲突，且已固化到代码

**证据**

- `roles.py:138-149`：R3 profile `root=True`，reason “root approval is required before merge”。
- `test_roles.py` 有 `test_r3_requires_root_approval`。
- `c0-standing-grants.md:7`：R0-R3 existing L5 path, no human per PR。
- `README.md:97`/`SECURITY.md:5`：L5 all-risk。
- `trusted_evidence.py:168-169`：R0-only。

**影响**

现在不是“文档冲突”，而是**三套行为同时存在**：R3 root（roles）、R0-only（gate）、L5（README/c0-standing-grants）。实现 agent 无法判断哪个是目标。

**建议**

- 先做一个 C0/root 决策 ADR：
  - A：R0-R3 L5 + agent quorum，R3 不 per-change root；
  - B：R3 per-change root（保守过渡）；
  - C：R0-R2 L5，R3 用 standing grant + quorum。
- 同步更新 `roles.py`、`role-contract.md`、`c0-standing-grants.md`、`README`、`SECURITY`、`docs/status`。
- 在决策前，**不要**把 R3 root 描述成 L5。

### NC-04（P1）：Attestation 没有绑定 policy/evidence/grant

**证据**

- `Attestation` 只有 `repo/base_sha/head_sha/change_id`（`attestation.py:44-55`）；没有：
  - `policy_digest`
  - `tree_sha`（head 决定 tree，但 policy/subject digest 不在）
  - `evidence_bundle_digest`
  - `grant_id`/`grant_digest`
  - `key_id`/`issuer`/`signature_scheme`
- `role-contract.md:29` 说 attestations bind repository/change/base/head/policy/expiry；实现缺 policy。
- `verify_quorum` 没有 policy 参数（`attestation.py:241-251`）。

**影响**

Reviewer 的 APPROVE 可能是在不同 policy/不同 evidence 下做出的；gate 无法证明“这个 reviewer 看到了当前 policy/证据”。对 agent 协同这是审计缺口。

**建议**

- Attestation 增加 `policy_digest`、`evidence_bundle_digest`、`tree_sha`、`grant_id`、`key_id/issuer`；
- `verify_quorum` 增加 policy/evidence/grant 参数，绑定 subject；
- attestation 里记录 `issued_at`/`expires_at` 的 max TTL 和 clock skew；
- 加 negative test：policy mismatch → reject。

### NC-05（P1）：model family 必填，第三方框架无法诚实表达

**证据**

- `attestation.py:48`、`attestation.py:109-129` 要求 `model_family` 非空。
- `roles.py:43` 同样要求 `Reviewer.model_family` 非空。
- `attestation.py:205-238` 当 `require_distinct_model_family=True` 时比较字符串。
- 第三方框架可能隐藏/路由 model；用户已提出这个场景。

**影响**

框架如果隐藏 model，seat 只能：
1. 填假字符串（审计污染，且可伪造独立性）；
2. 无法通过校验（advisory seat 也不能用）；
3. 由 gateway 代填，但当前没有 gateway attestation 字段。

**建议**

- 把 `model_family` 改为 `model_claim` 对象：
  ```json
  {"value": "...", "source": "provider_signed|gateway_signed|framework_signed|self_reported|unknown", "verified": true|false, "evidence_digest": "sha256:..."}
  ```
- 只有强 provenance 计入 `require_distinct_model_family`；
- `unknown` 时用 vendor/runtime/gateway/principal/context 补足，或降为 advisory；
- 这是 role-contract/policy 变更，需要 C0/root 决策；
- 最实际路径：per-seat gateway 签名 inference manifest。

### NC-06（P1）：runtime env scrub 不完整，JUnit/head 语义不一致

**证据**

- `runtime.py:24-25` 按环境变量名含 `key|token|secret|password|credential` 剥离；但保留 `GITHUB_ENV`、`GITHUB_PATH`、`GITHUB_OUTPUT`、`GITHUB_STEP_SUMMARY`、`ACTIONS_*` URL、`RUNNER_*` 等。
- `runtime.py:69-80` `shell=True`；`phase.command` 来自 profile；如果 profile 是 PR 可控，等于任意命令执行（虽然 keyless）。
- `subprocess.run(timeout=...)` 只杀 shell，不一定杀子进程树（`runtime.py:69-87`）。
- `junit` 参数可选；`runtime.py:94-109` 只有提供 JUnit 时才检查；`runtime-contract.md:14` 说 “missing JUnit ... fail closed”，实现不一致。
- JUnit 全 skipped 时 `tests>0`、`failures/errors=0` 会通过（`runtime.py:103-108`），而 `trusted_evidence.py:182-183` 拒绝 skipped；两套语义不一致。
- `head_sha` 只是记录（`runtime.py:53,111-113`），没有用 `git rev-parse HEAD` 校验 workdir 实际 head。

**影响**

- 如果 runtime/profile 与后续带密钥步骤同 job，`GITHUB_ENV`/`GITHUB_PATH` 可污染后续步骤；这不是“keyless”能完全防住的。
- 子进程孤儿可继续占用资源/写文件。
- “missing JUnit/zero tests fail closed” 只对显式 `--junit` 成立；没有 JUnit 的 runtime 会通过。
- 全 skipped JUnit 与 trusted tests 语义冲突。

**建议**

- 改显式 allowlist 或剥离所有 `GITHUB_*`/`ACTIONS_*`/`RUNNER_*`/CI env；禁止写 `GITHUB_ENV`/`GITHUB_PATH`/`GITHUB_OUTPUT`。
- 用 process group/Job object 杀进程树；记录 `killed_tree`。
- `verify-profile` 对要求 JUnit 的 phase 强制 `junit`；全 skipped 视为失败（或要求 expected test IDs）。
- 记录并校验 head（`git rev-parse HEAD` 或 adapter 传入的 trusted head）。
- profile 文件应视为 adopter-owned/C0 或外部 trusted profile；不要让 PR 任意改 phase command。

### NC-07（P1）：verification profile 未接入 signed evidence/permit

**证据**

- `verify_profile.py:50-56` 生成 `verification.json`，包含 `runtime`、`phase_results`、`authorizes_merge:false`；但没有签名，也没有写入 EvidenceBundle/MergePermit。
- `verification.py:205-207` `evaluate` 只返回 `passed`/`authorizes_merge:false`。
- `runtime-contract.md:24-30` 明确 runtime evidence 未接入 signed bundle。
- `verification-profile.md:16` 说 artifact digest binding/merge queue 是 follow-up。

**影响**

Profile 结果目前只是 CLI 报告，不是 gate evidence；即使 `passed=true` 也不能影响 verdict。不要把它描述成“已接入 admission”。

**建议**

- 定义 `verification.json` 的 digest/schema，并由 main-controlled runner 签入 EvidenceBundle；
- 把 profile result 的 `tree_sha`/`policy_digest`/`runtime digests` 绑定到 permit；
- 未接入前在 docs/status 标 “primitive/CLI only”。

### NC-08（P2）：ForgePort 只是 primitive，未替换 GitHub 直连

**证据**

- `forge.py:78-98` 定义 `ForgePort`/`MergePort`；`MemoryForge` 只是 test adapter。
- `merge_pr.mjs` 仍直接 GitHub API（`merge_pr.mjs:134-187`）；没有使用 `ForgePort`。
- `forge.py` 没有 check-run/adjudicator publish port，也没有 merge queue/actual tree port。

**影响**

provider-neutral 仍是设计/primitive；“GitHub-only”风险未降低。不要声称已经多 forge。

**建议**

- 加 GitHub adapter 实现 `ForgePort`/`MergePort`，并让 `merge_pr` 走 adapter（或明确 adapter follow-up）；
- 加 `CheckRunPort`/`MergeQueuePort`；
- 先做 contract tests，再替换直连；不要一次性重写 merge。

### NC-09（P1）：文档 stale / 新原语未反映

| 文档 | 现状 | 应更新 |
|---|---|---|
| `runtime-contract.md:24-30` | 写 “not yet implemented”，但 runner/CLI 已存在 | 标 “primitive implemented; not gate-wired”；补 JUnit/head/env 缺口 |
| `role-contract.md:37-39` | 写 ForgePort/attestation/routing “primitive/being added” | 标 actual primitives; still not gate-wired |
| `trusted-verifier.md:47` | “ledger is per-run” | 拆 permit ledger vs merge ledger |
| `merger-identity.md:46-48` | “ledger remains per-run” | 更新 persistent merge ledger + permit TTL/actual tree |
| `ledger.md:17-21` | 写 pre-merge CONSUMED remaining | 代码已 pre-merge CONSUMED；更新 |
| `docs/status.md:37-47` | “agent quorum not implemented” | “primitive exists, not gate-wired” |
| `docs/design/c0-standing-grants.md:7` | R0-R3 no human | 与 `roles.py` R3 root 冲突；ADR 决策 |
| `docs/design/role-contract.md:26` | R3 root | 同上 |
| `upstream-adoption.md` | Draft | 更新新 primitives 状态；仍 non-gate |

### NC-10（P1）：测试覆盖新原语的“负信任”仍不足

已有 140 tests，覆盖：
- attestation subject/expiry/author/fixer/verdict/duplicate vendor/model/framework/context；
- roles routing/independence/author/fixer/R3 root；
- runtime failure/timeout/JUnit failure/head validation；
- verification profile cadence/ceiling/C0;
- forge provider-neutral memory.

仍缺：
- attestation **seat uniqueness**、policy/evidence/grant binding、model unknown/provenance、registry spoofing、key/issuer binding、max TTL/duplicate id；
- roles **seat uniqueness/max seats**、R3/L5 conflict policy test；
- runtime **GITHUB_ENV/GITHUB_PATH injection**、no-JUnit behavior、all-skipped JUnit、child tree kill、actual head verification、profile trust；
- profile → **signed evidence/permit** integration；
- ForgePort → actual GitHub adapter/merge; merge queue/actual tree;
- gate integration: attestation/roles into permit/verdict;
- schema validation (jsonschema) for new artifacts (attestation, runtime, verification, standing grant).

---

## 4. 建议的下一步（按优先级）

### P0（在恢复 R1-R3 / 声称 L5 之前）

1. **解决 R3/L5 决策**：写 ADR，更新 roles/role-contract/c0-standing-grants/README/status。
2. **trusted seat registry + provenance**：attestation 不自由填 vendor/model/framework/context；由 registry/manifest 派生。
3. **seat uniqueness + policy/evidence binding**：`required_seat_names`、`policy_digest`、`evidence_bundle_digest`、`grant_id`。
4. **model_claim provenance/unknown**：允许 opaque framework 诚实表达；强 evidence 才计入独立性。
5. **gate wiring**：attestation/quorum → permit authority_set_hash；role plan → required reviewers；未接线前标 primitive。
6. **runtime env/JUnit/head/child process**：env allowlist、JUnit required/skipped、head verification、process tree kill。
7. **secrets P0**：protected env/external signer；runtime/adapter 不得在带 secrets job 跑 PR 代码。

### P1

1. 文档 lifecycle/index/front matter。
2. ForgePort actual adapter + CheckRun/MergeQueue port。
3. verify-profile → signed evidence/permit; artifact digests.
4. upstream pins Phase 0/CI.
5. add negative tests listed in NC-10.
6. reconcile docs/status readable.

### P2

- cost/budget, observability (`ch why`/`ch observe`), multi-forge, ledger backend, error semantics/versioning.

---

## 5. 一句话

这一轮把 **ForgePort、attestation/quorum、role routing、runtime、verification profile** 从概念推进到可执行 primitive，测试也从 56 增至 140，这是实质性进展；但 **quorum 的独立性仍是 self-asserted、seat/policy binding 缺失、R3/L5 冲突已进入代码、runtime env/JUnit 仍不符合 doc、这些 primitive 都还没接入 gate**。所以当前仍应表述为 **R0-only preview + executable primitives**，不能对外声称 L5 / agent quorum 已完成。
