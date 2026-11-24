# Change Harness Active Review Findings

- 状态：Active；仅保留后续必须修改的走查意见
- 最后确认：2026-11-24；基于 `7f207cc`（`main`）加本 PR 的 `fix(attestation)` cherry-pick，全量测试见 PR
- 本文件是唯一 active findings registry；历史快照、已修复项、已由 ADR 解决的设计选择、长文评审均已删除

## 初心与判断标准

只保留服务于以下目标、且**在当前 HEAD 仍可复现**的问题：

1. **human out of the loop**：R0-R3 由确定性 verifier + 独立 agent quorum + root-signed grant 推进，不做 per-PR 人工审批。
2. **agent 协同**：独立性必须来自可验证的 trust domain/registry，不能是 agent 自报的 vendor/model/framework 字符串。
3. **exact tree**：验证的树必须等于最终落地的树；失败要可阻止/可回滚/可审计。
4. **机器证据**：测试、policy、attestation、permit、receipt 必须可签名、可绑定、可复现。
5. **root 守宪法**：C0-critical 保留 root；C0-scoped 用 standing grant；常规 upstream 由 agent quorum 维护。
6. **社区级工程**：分层、契约、测试、文档、打包、CI 要让外部开发者能理解和扩展。

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | Root seat registry 仍是未签名 candidate，不是 live root artifact；signed registry 校验能力已有，但没有 live root-signed registry；model_family 仍是自报字符串，第三方框架隐藏 model 时没有 `unknown`/provenance 路径。 | `docs/operations/root-registry.md`（candidate, not signed/live）；`src/change_harness/registry.py`；`src/change_harness/attestation.py` |
| D-04 | P0 | Admission 仍不是 gate：`trusted_evidence` 继续用 `admission_shadow` 生成 `admission.ok`；新 `admission_quorum`（signed registry + attestations + quorum verdict）只是写入 evidence，`verify_documents`/permit 没有消费它；shadow admission 仍被 permit 记为 `admission_ok=true`。 | `scripts/trusted_evidence.py`；`src/change_harness/verify.py`；`src/change_harness/permit.py`；离线提交 `4f582de` |
| D-06 | P1 | Exact-tree 仍无事前阻止：`merge_pr.mjs` 直接 GitHub merge；`merge_queue.py` 只是 primitive；没有 `merge_group`；actual tree 是 post-merge 校验 + FAILED，无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs`；`src/change_harness/merge_queue.py`；`docs/operations/r1-readiness.md` |
| D-07 | P1 | Permit/ledger 审计字段仍未落地：`permit_issue` 只传 bundle/ttl/merge-ref；`build_permit` 仍默认 App/installation、`check_run_id=0`、`epoch=1`、空 revocation、常量 gate digest；report 仍用 evidence key 签名；ledger event 未签名/链验证。 | `src/change_harness/permit.py`；`scripts/permit_issue.py`；`src/change_harness/report.py`；`scripts/merge_pr.mjs` |
| D-08 | P0 | C0/root 仍未闭环：`admission.grant_verifier` 只接收 grant id，无法验证 grant scope/path/risk；C0-critical 与 C0-scoped 未区分；RootApproval/revocation/freeze/key history 未执行。Environment/secrets 已完成，C0 grant/approval 仍开放。 | `src/change_harness/admission.py`；`docs/design/c0-standing-grants.md`；`docs/operations/r1-readiness.md` |
| D-09 | P1 | Upstream 仍不可执行：`upstream/pins.yaml` 全部 `status: pending`；没有 compatibility/conformance/SBOM 的 CI 强制；`upstream-adoption.md` 仍是 Draft。T4 branch `09c2d61` 有收敛方案但未合入。 | `upstream/pins.yaml`；`docs/design/upstream-adoption.md`；`ci.yml`；T4 branch |
| D-11 | P1 | 决策可解释性/审计导出仍缺：`ch why`/`ch observe` 仍是 `not implemented in the design-stage skeleton`；没有结构化 decision export。T5 branch `5a49746` 有实现但未合入。 | `src/change_harness/cli.py:246-247`；T5 branch |
| D-12 | P2 | 工程目录/模块组织仍非 community-grade：`src` 平铺、`scripts` 混合、tests 平铺、spec 仍只有 6 个旧 schema、packaging/CI/community 不足；ADR 0001 layout 未执行；README Repository layout/Documentation 仍过期（含指向已删除 review 的链接）。T6 branch `f5a663f` 有 schema 方案但未合入。 | `docs/adr/0001-layout.md`；`README.md`；`src/`；`scripts/`；`tests/`；`spec/v0.1/`；`pyproject.toml`；`Makefile` |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与本地 agent 同一 Windows Administrator 用户共处；`D:\secure` 不是安全边界。ADR 0006 已声明，但 bootstrap/root scripts 仍从 agent-writable checkout 读取/解密密钥。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py`；`scripts/root_sign_policy.ps1`；`scripts/root_decrypt_key.mjs` |
| D-15 | P0 | Hidden tests 已 main-controlled，但不是独立 oracle：actual IDs/counts 来自 head 代码进程 stdout；hidden tests 与 PR head `src` 同 Python 进程，head 代码可改 `unittest`/`sys.modules`/退出并伪造输出。 | `scripts/hidden_tests.py`；`scripts/trusted_evidence.py`；`hidden_tests/`；`.github/workflows/verdict.yml` |
| D-16 | P1 | Attestation producer/consumer drift：`Attestation` 已有 `key_id` 字段（`attestation.py:119`），但 attestation 文档没有 schema discriminator；`agent_attest.py` 产出 DSSE envelope，而 `check_admission_inputs.py` 只接受 plain attestation JSON，两者之间没有直连路径。 | `scripts/agent_attest.py`；`src/change_harness/attestation.py`；`scripts/check_admission_inputs.py`；离线提交 `f5a663f` |
| D-17 | P1 | `verify_documents` 仍接受 R1+ gate admission 而没有 bundle `verification` block；`permit_issue` 在 issuing path 强制 verification/artifact 绑定，但直接调用 verify 的消费者可绕过。 | `src/change_harness/verify.py`；T2 branch `4f582de` residual |
| D-18 | P2 | Linux/ECS 测试可移植性不足：`Makefile` 和 `test_timeout_is_not_passed` 使用 `python`，ECS 只有 `python3.11`，无 shim 时该测试 fail；`pyproject` 要求 Python >=3.12，而 ECS 默认 3.11；没有 install path。 | `Makefile:1-8`；`tests/test_runtime_guard.py:207`；ECS smoke（Anolis 8.8，Python 3.11.13） |

## ECS smoke（2026-11-24）

在阿里云 ECS（Anolis 8.8，4 vCPU / 15GB，Python 3.11.13，Node 24，无 cosign）上传 tracked HEAD（`2a014b2`）到 `/root/change-harness-test` 后：

- `python3.11 -m unittest discover -s tests`：**874 tests**；仅 `test_timeout_is_not_passed` 失败，因为测试命令调用 `python`，ECS 只有 `python3.11`。
- 加临时 PATH shim（`python -> python3.11`）后：**874 tests OK**；`make validate` OK。
- 未安装 cosign，因此未执行真实签名/e2e；full gate 仍未在 ECS 上运行。
- 结论：ECS 可以作为 **dev/test 机**跑单元测试；**完整 change-harness gate 仍不是可部署服务**，依赖 GitHub App/check-run/workflow/OIDC，仓库也没有 Dockerfile/compose/systemd/deploy 资产（见 `docs/operations/README.md`）。

## 下一步顺序

### 现在可做（不依赖离线 root 或新密钥）

1. **D-04**：让 `admission_quorum` 成为 permit/verify 的 gate authority——`verify_documents` 对 R1+ 要求 `admission_quorum`，并拒绝 shadow authority。离线提交 `4f582de` 已含实现，需 rebase。
2. **D-17**：`verify_documents` 对 R1+ 要求 bundle `verification` block；同属 `4f582de`。
3. **D-16**：给 attestation 文档加 schema discriminator，并让 `agent_attest.py` 能输出 plain attestation（或让 `check_admission_inputs` 接受 DSSE envelope）。
4. **D-06**：merge queue 接 candidate-tree 预检（`merge_group` 或 merge 前 tree 复算）。
5. **D-07**：permit 审计字段落地（app/installation/check_run/epoch/revocation/gate digest/ledger seq）。
6. **D-11**：`ch why` / `ch observe`；离线提交 `5a49746` 可复用。
7. **D-09**：upstream pins 机器校验；离线提交 `09c2d61` 可复用，注意 `gates.lock`/`ci.yml` 冲突。
8. **D-12**：layout/community 收敛；离线提交 `f5a663f` 提供 spec schema 部分。

### 需要 operator 或离线 root 才能完成

- **D-02**：live root-signed seat registry（签名需要离线 root key）。
- **D-08**：C0 grant/approval/revocation/freeze 闭环。
- **D-13**：本地 custody 迁到独立账户、硬件或外部 signer。
- **D-15**：独立 hidden-test oracle（独立进程/容器与独立 runner）。

### 说明

- T1/T4/T5/T6 的远程分支已删除，但对应提交仍在仓库对象库中可访问（`3ef296b`、`09c2d61`、`5a49746`、`f5a663f`）。按提交复用，不要再引用分支名。
- D-03 已在本 PR 通过 cherry-pick `fix(attestation): enforce unique quorum seat names` 修复：`required_seats` 按 unique seat 名计数，并新增 `required_seat_names`。

## 当前边界

- 当前 gate 仍必须表述为 **R0-only preview + executable primitives**；不能宣称 L5 或 R1-R3 已完成。
- R1 仍 blocked：root-signed seat registry、per-agent keys/attestations、hidden oracle、verification-report required CI、R1 tests-only gate、merge queue candidate tree（见 `docs/operations/r1-readiness.md`）。
- D-04 的新重点：`admission_quorum` 已验证并写入 evidence，但还没有成为 permit/verify 的 gate authority；需要把 quorum verdict 接到 admission/permit，而不是继续用 shadow admission。
- D-11/D-09/D-12 的离线修复提交（`5a49746`/`09c2d61`/`f5a663f`）尚未合入当前 HEAD；不能把提交内容当成 main 已修。对应远程分支已删除，按提交复用。
- 已删除：D-01、D-03（unique seat 已修）、D-05、D-10、D-14、I-01..I-06，以及全部历史快照/长文/incident 记录。
- D-13 需要 operator/root 的独立账户/硬件/外部 signer；不能由本地 agent 自签解决。
