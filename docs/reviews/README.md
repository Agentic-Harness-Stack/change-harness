# Change Harness 评审台账（Review Registry）

- 状态：Active
- 当前复审 HEAD：`e2e4659`
- 最后验证：2026-11-23
- 定位：**唯一 active findings 清单**。所有 date-stamped review 文档都是快照，不再作为“当前未修项”的依据。

---

## 1. 机制（固定流程）

### 1.1 为什么需要这个台账

并发 agent 推进时，评审文档会快速过期。如果已经修复的意见继续留在 active 列表里：

- 实现 agent 会重复修已经修好的东西；
- reviewer 会把历史快照当成当前状态；
- 真正 open 的设计问题会被“已完成”噪音淹没。

因此采用 **Active / Closed** 两态：

- **Active**：当前 HEAD 仍然存在、需要设计/实现决策的事项。
- **Closed**：已在当前 HEAD 通过代码/测试/文档证明修复的事项；只保留一行 closure evidence，不再作为意见重复。
- **Superseded**：被新设计/ADR 取代；指向新 ID。

### 1.2 关闭规则

一条 finding 只有满足以下条件才能从 Active 移到 Closed：

1. **有当前 HEAD 证据**：commit、测试、schema、workflow、doc line；
2. **证据覆盖原 finding 的具体 claim**；
3. **不是“设计上同意”**：设计文档改了不等于实现修了；实现修了也不等于设计契约写了；
4. **partial fix 不关闭原 finding**：关闭原 finding，另开一个更窄的 residual ID；
5. **closed 不删除历史**：从 active 移除，但在 Closed 表保留一行，供审计。

### 1.3 更新流程

1. 读当前 HEAD；更新 `last_verified`。
2. 对每条 Active finding 重新验证；已修的移到 Closed。
3. 新 finding 用新 ID；不要复用旧 ID。
4. 更新 date-stamped review 文档时，只保留 snapshot 价值；active 状态以本文件为准。
5. 一份文档一个 writer；先 claim/分支；不要并行重写同一份 review。
6. 评审只给建议，不直接改源码/设计文档（除非任务明确授权）。

### 1.4 设计 finding vs 实现 finding

| 类型 | 关闭条件 |
|---|---|
| Design | 对应 design/ADR 已更新，且与实现/约束一致 |
| Implementation | 当前 HEAD 的代码 + 测试/演练通过 |
| Documentation | 文档与当前 HEAD 一致，且有 `last_verified` |
| Process | 机制被写入 registry/CI，并有执行记录 |

**不要把 design 关闭当成 implementation 关闭，反之亦然。**

### 1.5 严重度

- **P0**：会破坏信任边界、授权、精确树、C0/root、agent 独立性；阻止 L5/生产。
- **P1**：阻止 v0.1 stable 或造成审计/可复现性缺陷。
- **P2**：工程质量、文档、社区、可维护性。

### 1.6 检查触发点

每次以下事件后必须复审：

- 新的 gate/attestation/runtime/policy commit；
- 新的 design/ADR；
- 准备恢复 R1-R3 或宣称 L5；
- 准备 release；
- 安全事件/密钥轮换/ledger 异常。

---

## 2. Active findings（只列当前仍 open 的）

### 2.1 Design findings

| ID | 严重度 | Finding | 当前证据 | 需要什么 |
|---|---|---|---|---|
| D-01 | P0 | R3 routing 冲突：`role-contract`/`roles.py` 要 R3 root approval，`c0-standing-grants` 说 R0-R3 no human；当前 gate 又是 R0-only | `docs/design/role-contract.md:26`；`src/change_harness/roles.py:138-149`；`docs/design/c0-standing-grants.md:7`；`scripts/trusted_evidence.py:168-169` | 一个 C0/root ADR 选定目标并同步 role-contract / roles / c0-standing-grants / README / status |
| D-02 | P0 | Quorum 的独立性是 self-asserted：vendor/model/framework/context 来自 attestation 自由字段，无 trusted seat registry/provenance；单 operator 可伪造独立 tuple | `src/change_harness/attestation.py:44-55,109-129,205-238`；`src/change_harness/roles.py:37-51` | root/registry 绑定 seat→principal→vendor/framework/runtime/context；或 gateway 签 RuntimeManifest；加 spoofing 负例 |
| D-03 | P1 | Attestation 未绑定 policy/evidence/grant，且 seat 不唯一；`required_seats` 按 attestation 数，不按 unique seat | `src/change_harness/attestation.py:44-55,372-406,412`；`src/change_harness/roles.py:177-185` | `policy_digest`/`evidence_bundle_digest`/`grant_id`/`key_id`；`required_seat_names` 或 unique seat；负例 |
| D-04 | P0 | 新 primitive 没有接入 admission gate：attestation/quorum、role routing、runtime、verification profile、ForgePort 都未进入 `trusted_evidence`/permit/verdict；当前仍 R0-only | `scripts/trusted_evidence.py:168-169`；`src/change_harness/attestation.py` 无 gate import；`scripts/merge_pr.mjs:134-187` 仍 GitHub 直连 | 设计“primitive → ChangeContract/Evidence/Decision/Permit”的 orchestration；明确 authority_set_hash/role plan/profile evidence 的落点 |
| D-05 | P1 | Runtime/profile 信任边界未定义：profile command 是可执行代码；env scrub 不完整；JUnit/head/process tree 语义与 doc 不一致；未签入 evidence | `src/change_harness/runtime.py:24-25,69-109`；`src/change_harness/verify_profile.py:35-56`；`docs/design/runtime-contract.md:14,24-30` | profile owner/trust；env allowlist；JUnit required/skipped；head 校验；process tree kill；signed evidence 绑定 |
| D-06 | P1 | Exact-tree 仍未“事前阻止”：没有 merge queue/`merge_group`；当前 serial + post-merge actual tree check + FAILED，无 auto-revert；receipt/ledger 签名缺失 | `scripts/merge_pr.mjs:167-187`；`docs/design/ledger.md:17-21`；`docs/design/a1-evidence.md:87-91` | merge queue 或 serial+auto-revert 的 ADR；actual landed tree、signed receipt、ledger chain |
| D-07 | P1 | Permit/ledger 审计字段仍是 placeholder：epoch/revocation/authority/check_run_id；report 仍用 evidence key 签名；ledger event 未签名 | `src/change_harness/permit.py:39-47`；`src/change_harness/report.py`；`scripts/merge_pr.mjs:96-132` | 真实字段/revocation/epoch；独立 report key；ledger event 签名/chain verify |
| D-08 | P0 | C0/root/secrets 仍不完整：C0 path 漂移；`root/forge.lock`/`revocations/` 缺失；RootApproval 未实现；repo-scoped Actions secrets 仍是 blocking P0 | `docs/design/c0-and-root.md:18,36-44`；`docs/design/role-contract.md:40`；`root/` 实际布局 | C0 path 对齐；RootApproval/revocation/freeze；secrets 移到 protected env/external signer |
| D-09 | P1 | Upstream adoption 仍未可执行：pins 全 pending；无 compatibility/conformance/SBOM/license；`upstream-adoption.md` 是 Draft | `upstream/pins.yaml:3-5,11-17,59-61`；`ci.yml:16-27`；`docs/design/upstream-adoption.md` | Phase 0 registry/CI/SBOM；single tuple；v0.1 active subset；owner/review |
| D-10 | P1 | 文档生命周期缺失：无 `docs/design/README.md`/front matter/owner/last_verified；多份 docs stale；README 仍有过期 target claims | `docs/design/` 无 index；`runtime-contract.md:24-30`；`trusted-verifier.md:47`；`merger-identity.md:46-48`；`README.md:38,46,57-58` | 建 index/status/owner；historical banner；current/target/not-implemented 三态 |
| D-11 | P1 | 缺 observability/cost/error semantics/versioning 设计：`ch why`/`ch observe` 未实现；RFC §13 budget 无 profile/circuit breaker；DENY/INCOMPLETE/ERROR 语义不统一 | `README`/RFC §13；`src/change_harness/cli.py` 无 why/observe；report/verification 多处 `authorizes_merge:false` | 设计文档 + acceptance：audit export、budget 85/100 行为、错误码/exit code、schema/versioning |

### 2.2 Implementation findings

| ID | 严重度 | Finding | 当前证据 | 需要什么 |
|---|---|---|---|---|
| I-01 | P1 | rename 计数仍可能误杀：`--no-renames` 路径数 vs API `changed_files`；无测试 | `.github/workflows/verdict.yml:142-149` | 统一 path 计数/previous_filename 测试 |
| I-02 | P1 | local ledger `_existing` 只比较 request_id，不比较 permit digest/bindings；`lookup` 却比较；语义不一致 | `src/change_harness/ledger.py:108-115` | 统一 `(permit_id, permit_digest, request_id)`；负例 |
| I-03 | P1 | runtime env scrub 不剥离 `GITHUB_ENV`/`GITHUB_PATH`/`GITHUB_OUTPUT`/`ACTIONS_*`；子进程可污染后续步骤；timeout 只杀 shell | `src/change_harness/runtime.py:24-25,69-87` | env allowlist/全剥离；process tree kill；负例 |
| I-04 | P1 | runtime JUnit 可选；全 skipped 会通过；head 只记录不校验 | `src/change_harness/runtime.py:94-113`；`docs/design/runtime-contract.md:14` | JUnit required/skipped 语义；head 绑定；负例 |
| I-05 | P1 | 新 primitive 缺负信任测试：seat uniqueness、policy/evidence binding、model unknown、registry spoofing、GITHUB_ENV 注入、profile→signed evidence | `tests/test_attestation.py`；`tests/test_roles.py`；`tests/test_runtime_guard.py`；`tests/test_verification.py` | 加对应负例；schema 校验（jsonschema） |
| I-06 | P2 | trusted-path pin 仍只覆盖 `verify.py`；`gates.lock` dangling `public-key`；`gate.commit` 未与 HEAD 比较 | `scripts/check_trust_policy.py:52-69`；`root/gates.lock` | pin 全部 gate scripts/workflows 或 container digest |

---

## 3. Closed findings（只留 closure evidence）

| ID | 原 finding | 关闭证据 |
|---|---|---|
| C-01 | 不可信 artifact 在带密钥 job 中解析 | 新增无密钥 `inspect` job + `inspect_artifact.py` safe parser + main-run OIDC；`.github/workflows/verdict.yml:19-58`；`scripts/inspect_artifact.py` |
| C-02 | README/SECURITY/status 仍写 L5 all-risk，与 R0-only 实现冲突 | README/SECURITY/status 已改为 R0-only preview / R1-R3 target；`README.md:9-11,97`；`SECURITY.md:5`；`docs/status.md` |
| C-03 | trusted tests 全 skipped 仍可能通过 | `scripts/trusted_evidence.py:182-183` 拒绝 skipped；commit `02af606`；`tests/test_trusted_evidence.py:test_parse_all_skipped_is_failure` |
| C-04 | merge 不校验实际 landed tree，`merged=false` 仍成功 | `scripts/merge_pr.mjs:173-187`：失败非零、actual tree 比较、MERGED/FAILED 记录 |
| C-05 | merge 不读 permit、不检查 TTL、permit consumption 不在 merge 前 | `scripts/merge_pr.mjs:26-42,166`：permit/TTL/CONSUMED 前置；`consume` 在 merge 前 |
| C-06 | 常见 `**` matcher / NUL-quoted path 分类漏洞 | `src/change_harness/policy.py` matcher 修复；`diff_paths.py` NUL；`tests/test_policy.py`、`tests/test_diff_paths.py` |
| C-07 | Evidence schema 与 producer 漂移（limitations/signatures/OIDC 字段） | `spec/v0.1/evidence-bundle.schema.json` 已接受当前字段；`tests/test_schemas.py` parse；仍有 schema 强制校验缺（I-05） |
| C-08 | merge job 权限过宽 / `sleep 2` / `merged=false` 静默 | merge job 已显式 permissions；sleep 移除；`merged=false` 非零；`.github/workflows/verdict.yml:254-296`；`merge_pr.mjs:173-176` |
| C-09 | R0-only 产品表述 | 同 C-02；README/SECURITY/status 对齐 |
| C-10 | role-contract/attestation/reviewer routing 只是“being added” | 已有 `attestation.py`、`roles.py`、`forge.py`、`runtime.py`、`verification.py` primitives；但未 gate-wired（D-04） |

> Closed 只表示“原 finding 的具体 claim 已修”，不代表相关设计问题全部关闭。例如 C-04 关闭“完全不校验 actual tree”，但 D-06 仍 open“没有 merge queue/auto-revert”。

---

## 4. 历史快照

以下文件是 snapshot，不维护 active 状态；active 以本 README 为准：

- `2026-11-23-external-architecture-review.md`：基线 `3c823c0`。
- `2026-11-23-external-review-recheck.md`：基线 `0523cc3`。
- `2026-11-23-design-docs-revision-guidance.md`：文档修订建议，已含最新 pointer；P0 冲突仍以本 README 的 D-01/D-08 为准。
- `2026-11-23-new-commits-review.md`：`e2e4659` 新提交评审；新 finding 已并入本 README。
- `2026-11-23-oidc-provenance.md`：OIDC provenance 专项评审/记录。
- `2026-11-22-final-audit.md`、`2026-11-22-trusted-verifier-p0.md`、`2026-11-22-key-rotation.md`、`2026-11-23-exact-diff-incident.md`：历史/事件记录。

---

## 5. 当前结论

- 当前 gate 仍应表述为 **R0-only preview + executable primitives**。
- L5/agent quorum 的主要 blocker 是 **D-01/D-02/D-04**，不是“再写一个 primitive”。
- 已修复项（C-01..C-10）不再作为 active 意见；如果重新出现，开新 ID。
- 设计评审应优先看 **D-01..D-11**；实现评审优先看 **I-01..I-06**。
- 下一次复审触发点：任何 gate/attestation/runtime/policy/design commit，或准备恢复 R1-R3 / release。

## 6. 2026-11-23 follow-up

- New response: `docs/reviews/2026-11-23-review-response.md`.
- Closed: I-02 ledger replay binding now compares permit digest/bindings; evidence in `src/change_harness/ledger.py` and `tests/test_ledger.py`.
- Partial only: D-02 seat registry added but not mandatory; I-03 env scrub widened but process-tree kill open; I-04 JUnit skipped rejected but actual HEAD check open.
- Active remains: D-01/D-03/D-04/D-05/D-06/D-07/D-08, I-01, I-05, I-06.


## 6. Snapshot review files

The following date-stamped files are snapshots, not active findings. Active status remains in this registry.

- `2026-11-23-architecture-layout-consensus.md`
- `2026-11-23-external-architecture-review.md`
- `2026-11-23-external-review-recheck.md`
- `2026-11-23-new-commits-review.md`
- `2026-11-23-design-docs-revision-guidance.md`
