# Change Harness Active Review Findings

- 状态：Active；仅保留后续必须修改的走查意见
- 最后确认：2026-11-24；观察 HEAD `890fa22`（`main`），726 tests OK；HEAD 仍在移动，执行前重新核对
- 本文件是 active findings registry；同目录的日期快照属于历史记录，不是 active findings；已修复项和已由 ADR 解决的设计选择只在下方注明

## 初心与判断标准

只保留服务于以下目标、且在**当前 HEAD 仍可复现**的问题：

1. **human out of the loop**：R0-R3 由确定性 verifier + 独立 agent quorum + root-signed grant 推进，不做 per-PR 人工审批。
2. **agent 协同**：独立性必须来自可验证的 trust domain/registry，不能是 agent 自报的 vendor/model/framework 字符串。
3. **exact tree**：验证的树必须等于最终落地的树；失败要可阻止/可回滚/可审计。
4. **机器证据**：测试、policy、attestation、permit、receipt 必须可签名、可绑定、可复现。
5. **root 守宪法**：C0-critical 保留 root；C0-scoped 用 standing grant；常规 upstream 由 agent quorum 维护。
6. **社区级工程**：分层、契约、测试、文档、打包、CI 要让外部开发者能理解和扩展。

不满足这些条件、已经修复、或只是“好想法”的条目已删除。

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | Root seat registry 仍是**未签名的 candidate**，不是 live root artifact；`SeatRegistry`/`registry.py` 只把 `key_id` 当 metadata；gate 的 admission shadow 不加载 registry/attestations。第三方框架隐藏 model 时仍没有 `unknown`/provenance 路径，model_family 仍是自报字符串。 | `docs/operations/root-registry.md`（Status: candidate, not signed/live）；`src/change_harness/attestation.py:164-216,439-460`；`src/change_harness/admission.py:188-214` |
| D-03 | P1 | `verify_quorum` 仍只防 `(principal, seat)` 重复，不强制 seat 名唯一；`required_seats` 按 accepted attestation 数，不按 unique seat。两个 principal 共用同一 seat 仍可满足 quorum。 | `src/change_harness/attestation.py:494-534` |
| D-04 | P0 | Main 上 admission 仍是 shadow，不是 gate：`trusted_evidence` 用 `service:change-harness`、空 reviewers/attestations/quorum/registry 生成 `admission.ok`，且仍只接受 R0；`permit_issue` 不传真实 authority/verification；shadow admission 会被 permit 记为 `admission_ok=true`。T2 branch `4f582de` 已加 optional gate path（signed registry/attestations/quorum、shadow 拒绝 R1、permit 绑定），但 R1 仍被默认 R0 ceiling + 无 root-signed registry 阻塞，未集成。 | main：`scripts/trusted_evidence.py:529-575,685-695,745-836`；`scripts/permit_issue.py:18-22`；`src/change_harness/permit.py:54-68,163-165`；`src/change_harness/verify.py:139-161`；T2 branch `4f582de` |
| D-06 | P1 | Exact-tree 仍无事前阻止：`merge_pr.mjs` 直接 GitHub merge；`merge_queue.py` 只是 primitive；没有 `merge_group`；actual tree 是 post-merge 校验 + FAILED，无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs:134-187`；`src/change_harness/merge_queue.py`；`docs/operations/r1-readiness.md`（Merge queue candidate tree: primitive only） |
| D-07 | P1 | Permit/ledger 审计字段仍未落地：`permit_issue` 只传 bundle/ttl/merge-ref；`build_permit` 仍默认 App/installation、`check_run_id=0`、`epoch=1`、`revocation_digest=empty`、`gate_digest` 常量；report 仍用 evidence key 签名；ledger event 未签名/链验证。 | `src/change_harness/permit.py:33-42,111-128,142`；`scripts/permit_issue.py:18-22`；`src/change_harness/report.py`；`scripts/merge_pr.mjs:96-132` |
| D-08 | P0 | C0/root 仍未闭环：`admission.grant_verifier` 只接收 grant id，无法验证 grant scope/path/risk；C0-critical 与 C0-scoped 在 admission 中没有区分；RootApproval/revocation/freeze/key history 未执行。Environment `admission` 已创建、main-only、admin bypass false；verify/merge 已接线；environment secrets 已上传，repo-scoped secrets 已删除，doctor PASS。C0 grant/approval 仍未闭环。 | `src/change_harness/admission.py:383-387`；`docs/design/c0-standing-grants.md:7-9`；`docs/operations/r1-readiness.md`；`docs/operations/workflow-boundaries.md`；`.github/workflows/verdict.yml:101,265` |
| D-09 | P1 | Upstream 仍未 production-ready：main 的 `upstream/pins.yaml` 仍全部 `status: pending`；T4 branch `09c2d61` 已删除未用占位、把 GitHub API 设为 production、cosign 设为 canary（缺 commit）、加 single tuple/checker/CI，但未合并且是 C0。Residual：cosign production commit、SBOM、compatibility 扩展、design/upstream-adoption 同步。 | `upstream/pins.yaml`；T4 branch `09c2d61`；`docs/design/upstream-adoption.md`；`ci.yml` |
| D-11 | P1 | 决策可解释性/审计导出仍缺：`ch why`/`ch observe` 仍是 `not implemented in the design-stage skeleton`；没有结构化 decision export。 | `src/change_harness/cli.py:246-247` |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与运行本地 agent 的同一 Windows Administrator 用户共处；`D:\\secure` 不是安全边界。ADR 0006 已声明本地 agent 不在签名边界内，但 bootstrap/root scripts 仍从 agent-writable checkout 读取/解密密钥，且没有脚本 digest/独立 principal 强制。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py:271-329`；`scripts/root_sign_policy.ps1:9-12,34,37`；`scripts/root_decrypt_key.mjs:21`；`docs/design/root-ceremony.md` |
| D-15 | P0 | Hidden tests 已 main-controlled 并接入 workflow，但仍不是独立 oracle：实际 IDs/counts 来自 head 代码进程的 stdout；hidden tests 与 PR head `src` 在同一 Python 进程执行，head 代码可改 `unittest`/`sys.modules`/提前退出并伪造输出；hidden report 虽进入 evidence，actual IDs 仍是 run self-report。 | `scripts/hidden_tests.py:86-123,248-305,327-379`；`scripts/trusted_evidence.py:274-345,835-836`；`hidden_tests/test_invariants.py`、`hidden_tests/test_r1_guards.py`；`.github/workflows/verdict.yml:91-100` |
| D-16 | P1 | Attestation producer/schema/consumer drift：`scripts/agent_attest.py` 输出 `key_id`，但 `Attestation` dataclass 没有该字段；attestation 没有 schema discriminator，严格消费者 `Attestation(**document)` 会失败。T6 的 schema 只能镜像文档，不能解决消费端绑定。 | `scripts/agent_attest.py`；`src/change_harness/attestation.py:98-145`；T6 `spec/v0.1/attestation.schema.json`（branch f5a663f） |
| D-17 | P1 | `verify_documents` 仍接受 R1+ gate admission 而没有 bundle `verification` block；`permit_issue` 在 issuing path 强制 verification/artifact 绑定，但直接调用 verify 的消费者仍可绕过。T2 为保持 main-controlled R1 fixtures 暂时保留。 | `src/change_harness/verify.py`；T2 branch `4f582de`（residual note） |
| D-12 | P2 | 工程目录/模块组织仍非 community-grade：`src` 平铺、`scripts` 混合生产/运维/研究、tests 平铺、spec 仍只有 6 个旧 schema、packaging/CI/community 不足；ADR 0001 layout 已接受但迁移未执行，README Repository layout/Documentation 仍过期（含指向已删除 review 的链接）。T6 branch f5a663f 已补 6 个 schema，但尚未集成；verification-report/hidden-tests/subject-evidence/artifact-manifest/local-ledger/test-manifest 仍缺。 | `docs/adr/0001-layout.md`；`README.md` Repository layout/Documentation；`src/`；`scripts/`；`tests/`；`spec/v0.1/`；`pyproject.toml`；`Makefile`；`.github/CODEOWNERS`；T6 branch f5a663f |

## 当前边界

- 当前 gate 仍必须表述为 **R0-only preview + executable primitives**；不能宣称 L5 或 R1-R3 已完成。
- 恢复 R1-R3 的顺序：D-02/D-03 的 signed/live registry + unique seat；D-04 的 admission/permit 绑定；D-06 的 exact-tree 阻止；D-08/D-13 的 C0/grant/本地 custody；D-15 的独立 hidden-test oracle。
- Environment secrets 迁移完成（PR #181），repo fallback 已删除，doctor PASS；D-14 已关闭。
- D-09/D-11/D-12 是后续必须项，不阻塞 R0-only containment；D-12 是 community-readiness，不是 R1 的 gate blocker。
- 已删除：D-01（ADR 0002 已解决设计选择）、D-05（runtime env/process/head/JUnit 已修）、D-10（docs/ADR/design index 已补）、D-14（environment secrets/canary/delete-only 已完成）、I-01..I-06（已修/已递归 pin/已由新测试覆盖），以及全部历史快照/长文/incident 记录。
- 如果上述已删除项重新出现，开新 ID；不要恢复旧文档。
