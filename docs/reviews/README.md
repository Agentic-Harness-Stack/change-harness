# Change Harness Active Review Findings

- 状态：Active；仅保留后续必须修改的走查意见
- 最后确认：2026-11-23；观察 HEAD `6d7543b`（`feat/vs1-prerequisites`），测试 460 OK；HEAD 仍在移动，执行前重新核对
- 本文件是 `docs/reviews/` 唯一保留的评审文档；历史快照、已修复项、已由 ADR 解决的设计选择、长文综述均已删除

## 初心与判断标准

目标不是罗列问题，而是保证：

1. **human out of the loop**：R0-R3 由确定性 verifier + 独立 agent quorum + root-signed grant 推进，不做 per-PR 人工审批。
2. **agent 协同**：独立性必须来自可验证的 trust domain/registry，不能是 agent 自报的 vendor/model/framework 字符串。
3. **exact tree**：验证的树必须等于最终落地的树；失败要可阻止/可回滚/可审计。
4. **机器证据**：测试、policy、attestation、permit、receipt 必须可签名、可绑定、可复现。
5. **root 守宪法**：C0-critical 保留 root；C0-scoped 用 standing grant；常规 upstream 由 agent quorum 维护。
6. **社区级工程**：分层、契约、测试、文档、打包、CI 要让外部开发者能理解和扩展。

不服务于这些目标的意见不保留。

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | SeatRegistry 仍不是“可信来源”：admission 只在调用方传入 registry 时才强制；registry 本身没有 root 签名/registry digest；vendor/model/framework/context 仍是登记值，第三方框架隐藏 model 时没有 `unknown`/provenance 路径。 | `src/change_harness/attestation.py:164-216,439-460`；`src/change_harness/admission.py:188-214` |
| D-03 | P1 | `verify_quorum` 只防 `(principal, seat)` 重复，不强制 seat 名唯一；`required_seats` 按 accepted attestation 数，不按 unique seat。两个 principal 使用同一 seat 仍可满足 quorum。 | `src/change_harness/attestation.py:494-534` |
| D-04 | P0 | Admission 仍是 shadow，不是 gate：`trusted_evidence` 用 `service:change-harness`、空 reviewers/attestations/quorum/registry 生成 `admission.ok`；`permit_issue` 不传真实 authority/verification；`verify_documents` 对 R1+ 仍不要求 admission 存在；shadow admission 会被记录成 `admission_ok=true`。 | `scripts/trusted_evidence.py:213-300,408-425,490-497`；`scripts/permit_issue.py:18-22`；`src/change_harness/permit.py:54-68,163-165`；`src/change_harness/verify.py:81-111` |
| D-06 | P1 | Exact-tree 仍无事前阻止：`merge_pr.mjs` 直接 GitHub merge；`merge_queue.py` 只是 primitive；没有 `merge_group`；actual tree 是 post-merge 校验 + FAILED，无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs:134-187`；`src/change_harness/merge_queue.py`；`docs/design/ledger.md` |
| D-07 | P1 | Permit/ledger 审计字段仍未落地：`permit_issue` 只传 bundle/ttl/merge-ref；`build_permit` 仍默认 App/installation、`check_run_id=0`、`epoch=1`、`revocation_digest=empty`、`gate_digest` 常量；report 仍用 evidence key 签名；ledger event 未签名/链验证。 | `src/change_harness/permit.py:33-42,111-128,142`；`scripts/permit_issue.py:18-22`；`src/change_harness/report.py`；`scripts/merge_pr.mjs:96-132` |
| D-08 | P0 | C0/root 仍未闭环：`admission.grant_verifier` 只接收 grant id，无法验证 grant scope/path/risk；C0-critical 与 C0-scoped 在 admission 中没有区分；RootApproval/revocation/freeze/key history 未执行；repo-scoped Actions secrets 仍未迁到 protected environment/external signer。 | `src/change_harness/admission.py:383-387`；`docs/design/c0-standing-grants.md:7-9`；`docs/design/role-contract.md`；`.github/workflows/verdict.yml` |
| D-09 | P1 | Upstream 仍不可执行：`upstream/pins.yaml` 全部 `status: pending`；没有 compatibility/conformance/SBOM 的 CI 强制；`upstream-adoption.md` 仍是 Draft。 | `upstream/pins.yaml`；`docs/design/upstream-adoption.md`；`ci.yml` |
| D-11 | P1 | 缺 observability/cost/error semantics/versioning：`ch why`/`ch observe` 未实现；RFC §13 budget/circuit breaker 未落到 profile；DENY/INCOMPLETE/ERROR 语义不统一；schema/versioning 策略未完成。 | `src/change_harness/cli.py`；README/RFC §13；`spec/` |
| D-12 | P1 | 工程目录/模块组织仍非 community-grade：`src` 平铺、`scripts` 混合生产/运维/研究、tests 平铺、spec 缺新原语 schema、packaging/CI/community 不足；ADR 0001 layout 已有但迁移未执行。目录迁移是 C0 gate-pin/trust-policy 变更，不是 cleanup。 | `docs/adr/0001-layout.md`；`README.md` Repository layout；`src/`；`scripts/`；`tests/`；`spec/`；`pyproject.toml`；`Makefile`；`.github/CODEOWNERS` |

## 当前边界

- 当前 gate 仍必须表述为 **R0-only preview + executable primitives**；不能宣称 L5 或 R1-R3 已完成。
- 恢复 R1-R3 的顺序：D-02/D-03 的 signed registry + unique seat；D-04 的 admission/permit 绑定；D-06 的 exact-tree 阻止；D-08 的 C0/grant/secrets。
- D-09/D-11/D-12 是后续必须项，不阻塞 R0-only containment。
- 已删除：D-01（ADR 0002 已解决设计选择）、D-05（runtime env/process/head/JUnit 已修）、D-10（docs/ADR/design index 已补）、I-01..I-06（已修/已递归 pin/已由新测试覆盖），以及全部历史快照/长文/incident 记录。
- 如果上述已删除项重新出现，开新 ID；不要恢复旧文档。
