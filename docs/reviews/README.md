# Change Harness Active Review Findings

> **Snapshot note (2026-11-24):** active finding count is 9 at this snapshot; revalidate against the page-audit bundle before treating it as current.

- 状态：Active；仅保留后续必须修改的走查意见
- 最后确认：2026-11-24；基于 `6e233d6`（`main`）加本 PR 移植的离线提交 `4f582de`（R1+ gate authority）。**Snapshot warning:** this registry predates ADR 0040-0044 and the current ruleset; revalidate before relying on any open finding.
- 本文件是唯一 active findings registry；历史快照、已修复项、已由 ADR 解决的设计选择、长文评审均已删除
- Active finding count at HEAD: 9 (D-02, D-06, D-07, D-08, D-12, D-13, D-15, D-19, D-20)

## 初心与判断标准

只保留服务于以下目标、且**在当前 HEAD 仍可复现**的问题：

1. **human out of the loop**：R0-R3 由确定性 verifier + 独立 agent quorum + root-signed grant 推进，不做 per-PR 人工审批。
2. **agent 协同**：独立性必须来自可验证的 trust domain/registry，不能是 agent 自报的 vendor/model/framework 字符串。
3. **exact tree**：验证的树必须等于最终落地的树；失败要可阻止/可回滚/可审计。
4. **机器证据**：测试、policy、attestation、permit、receipt 必须可签名、可绑定、可复现。
5. **root 守宪法**：C0-C/C0-S 采用 per-change root + 两个 C0-scoped seats，C0 standing grant 被拒绝；R3 可用 root-signed grant；常规 upstream 由 agent quorum 维护。
6. **社区级工程**：分层、契约、测试、文档、打包、CI 要让外部开发者能理解和扩展。

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | Root seat registry 仍是未签名 candidate，不是 live root artifact；signed registry 校验能力已有，但没有 live root-signed registry；model_family 仍是自报字符串，第三方框架隐藏 model 时没有 `unknown`/provenance 路径。 | `docs/operations/root/root-registry.md`（candidate, not signed/live）；`src/change_harness/custody/registry.py`；`src/change_harness/verification/attestation.py` |
| D-06 | P2 | Exact-tree 的事前阻止已实现（`merge_tree_check.py` 在拿 merger key 前用 `git merge-tree` 预测落地树并与 permit 比对，冲突/不一致即拒绝）。剩余：没有 GitHub `merge_group` 队列、post-merge 不一致无自动回滚、receipt/ledger 事件未签名。 | `gate/github/merge_pr.mjs`；`src/change_harness/review/merge_queue.py`；`scripts/merge_tree_check.py` |
| D-07 | P1 | Permit/ledger 审计字段部分落地：App/installation/epoch/gate digest 从 root/gates.lock 与 workflow secrets 派生；revocation_digest 从 root/revocations.json 派生并校验结构（schema、每条 key_id/reason/revoked_at），非 R0 缺文件即拒签；check_run_id 写入 ledger 并与 permit 校验。仍缺：签发时 ledger_seq 仍是占位、report 仍用 evidence key 签名、ledger event 未签名/链验证。 | src/change_harness/verification/permit.py；scripts/permit_issue.py；gate/github/merge_pr.mjs；src/change_harness/report.py |
| D-08 | P0 | C0/root 仍未闭环：canonical 模型要求 C0-C/C0-S per-change root + 两个 C0-scoped seats，并拒绝 C0 standing grant；仓库里还没有 wiring 的 per-change C0 verifier、root-signed C0 manifest 或 lock split；C0-C 与 C0-S 的路径集合仍未落地；RootApproval/revocation/freeze/key history 未执行。 | `src/change_harness/verification/admission.py`；`src/change_harness/root/grants.py`；`docs/design/admission/c0-standing-grants.md`；`docs/operations/r1/r1-readiness.md` |
| D-12 | P2 | 工程目录/模块组织仍非 community-grade：src 平铺、scripts 混合生产/运维/研究、tests 平铺、packaging（无 install path/Dockerfile）与 community 文件不足；ADR 0001 的首次 Phase 1 切片已执行（`gate/admission-tests`、`gate/github`）；`src`/`scripts`/`tests` 分层仍待执行，README/Documentation 已开始修正。spec schema 部分已补齐（attestation/ledger-event/policy-profile/runtime-evidence/standing-grant/verification-profile）。 | docs/adr/0001-layout.md；README.md；src/；scripts/；	ests/；pyproject.toml；Makefile |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与本地 agent 同一 Windows Administrator 用户共处；`D:\secure` 不是安全边界。ADR 0006 已声明，但 bootstrap/root scripts 仍从 agent-writable checkout 读取/解密密钥。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py`；`scripts/ceremony/root_sign_policy.ps1`；`scripts/ceremony/root_decrypt_key.mjs` |
| D-15 | P2 | Hidden tests 在独立解释器（python -I -B）中运行：无 site、无环境变量、无脚本目录注入；结果走 JSON；运行前后比对 unittest 方法、uiltins.__import__、sys.exit 身份，并记录新增 sys.path 条目与 sitecustomize/usercustomize 导入，任一出现即失败。剩余：head 代码仍与 hidden tests 同进程（导入期可产生副作用），真正独立仍需独立进程/容器。 | scripts/run_admission_tests.py；scripts/admission_test_runner.py；gate/admission-tests/ |
| D-19 | P1 | Ledger 已有 git 锚点，且锚点不可省略：每个协议期 MERGED 必须带 `merge_commit_sha`/`result_tree_sha`（缺失即报错，不再 `continue`），commit 必须存在、在分支上、tree 匹配，且 `--repo-name` 绑定仓库；锚点与链共用同一份逐行解析，行内裸 `\r` 不能再制造“两个视图”；legacy 前缀按**行 sha256** pin（仅那 6 行可以是 legacy，“重造 legacy 历史”失效）。已补：事件可选 Ed25519 签名 + `check_ledger.py --ledger-trusted-key` 验签；协议期 `MERGED` 的 `pr` 与 commit subject 绑定，`head_sha` 继续按父提交/`merge_style` 校验；新增 `scripts/receipt_issue.py` 把 receipt 绑定到 permit/PR/tree/consumed_seq/checkpoint。仍缺：默认 live merger 未配置 root-pinned 签名密钥，workflow 未调用 receipt producer。 | `scripts/check_ledger.py`；`src/change_harness/verification/ledger.py`；`.github/workflows/ci.yml` |
| D-20 | P1 | author-agnostic 改造的文档声称了代码无法校验的属性：多份文档写“reviewer 必须在 principal/seat/credential/trust domain 上不同”，但 `Attestation`/`SeatBinding` 没有 credential/trust_domain 字段，`_distinct_conflict` 只比较 vendor/model_family/framework/context；`r1-live-admission.md` 的“已具备确定性拒绝”列出 `CONNECTOR_NOT_ALLOWED`/`NO_CONTENT_SIGNER`/same-user custody 等代码中不存在的位置；`0009` 与 `role-contract.md` 仍写“代码排除 author/fixer、拒绝 self-review”，而 6bec475 已移除这些输入；6bec475 未同提交更新 gate pin，2715ff1 才补上，期间 main 门禁失败。 | `docs/design/admission/role-contract.md`；`docs/design/admission/r1-live-admission.md`；`docs/adr/0009-author-agnostic-admission.md`；`docs/adr/0005-human-minimal-operating-policy.md`；`docs/rfc/0001-change-harness.md`；`src/change_harness/verification/attestation.py` |

## Historical snapshots

Historical reviews and third-party critiques live in
[`archive/`](archive/README.md); they are not active findings.

- [Third-party report critique, 2026-12-04](archive/third-party-report-2026-12-04-critique.md) — historical third-party critique; revalidate its claims against the current HEAD.

## ECS smoke（2026-11-24）

在阿里云 ECS（Anolis 8.8，4 vCPU / 15GB，Python 3.11.13，Node 24，无 cosign）上传 tracked HEAD（`2a014b2`）到 `/root/change-harness-test` 后：

- `python3.11 -m unittest discover -s tests`：**874 tests**；仅 `test_timeout_is_not_passed` 失败，因为测试命令调用 `python`，ECS 只有 `python3.11`。
- 加临时 PATH shim（`python -> python3.11`）后：**874 tests OK**；`make validate` OK。
- 未安装 cosign，因此未执行真实签名/e2e；full gate 仍未在 ECS 上运行。
- 结论：ECS 可以作为 **dev/test 机**跑单元测试；**完整 change-harness gate 仍不是可部署服务**，依赖 GitHub App/check-run/workflow/OIDC，仓库也没有 Dockerfile/compose/systemd/deploy 资产（见 `docs/operations/README.md`）。

## 下一步顺序

### 现在可做（不依赖离线 root 或新密钥）

1. **D-07 余项**：revocation 列表来源（可做）；report 签名 key、ledger event 签名需新密钥。
2. **D-12 余项**：src/scripts/tests 分层搬迁、packaging/install path、README layout 修正。
3. **D-15 余项**：把 hidden tests 放到独立进程/容器（或不同主机），消除导入期副作用窗口。

### 需要 operator 或离线 root 才能完成

- **D-02**：live root-signed seat registry（签名需要离线 root key）。
- **D-08**：C0 grant/approval/revocation/freeze 闭环。
- **D-13**：本地 custody 迁到独立账户、硬件或外部 signer。
- **D-15**：把 hidden tests 移入独立进程/容器或不同主机，消除导入期副作用窗口。

### 说明

- T1/T4/T5/T6 的远程分支已删除，但对应提交仍在仓库对象库中可访问（`3ef296b`、`09c2d61`、`5a49746`、`f5a663f`）。按提交复用，不要再引用分支名。
- D-03 已在本 PR 通过 cherry-pick `fix(attestation): enforce unique quorum seat names` 修复：`required_seats` 按 unique seat 名计数，并新增 `required_seat_names`。

## 当前边界

- 当前 gate 仍必须表述为 **R0-only preview + executable primitives**；不能宣称 L5 或 R1-R3 已完成。
- R1 仍 blocked：root-signed seat registry、per-agent keys/attestations、hidden oracle、verification-report required CI、R1 tests-only gate、merge queue candidate tree（见 `docs/operations/r1/r1-readiness.md`）。
- D-04/D-17 已通过采用离线提交 `4f582de` 修复：R1+ 走真实 gate（signed registry + attestations + quorum + verification），shadow admission 不能通过非 R0，permit/verify 拒绝 shadow authority 与缺失 verification block。R1 仍未 live，因为缺少 root-signed registry 与真实 agent attestations。
- 已删除：D-01、D-03（unique seat 已修）、D-04/D-17（gate authority 已接入）、D-05、D-09（upstream pins 已机器校验并进 CI）、D-10、D-11（ch why/ch observe 已合入）、D-14、D-16（DSSE envelope 已被接受并按 PAE 验签，schema discriminator 已强制）、D-18（可移植性已修：测试用 sys.executable、Makefile 探测 python3、requires-python >=3.12）、I-01..I-06、D-21（cosign 3.1.4→3.1.6 已应用，2026-12-07；待 CI canary），以及全部历史快照/长文/incident 记录。
- D-13 需要 operator/root 的独立账户/硬件/外部 signer；不能由本地 agent 自签解决。
