# Change Harness Active Review Findings

- 状态：Active；R1 engineering candidate 末段
- 最后确认：2026-11-25；`integration/doc-harness-r1`（基于 `integration/doc-harness-usable`）
- 验证：visible **1242 tests OK**（skip 1）；hidden **9 OK**；Node **24 pass**
- R1 E2E：`tools/r1/r1_e2e.py` positive + unsigned/wrong-key/duplicate-seat/self-review/stale/duplicate-principal 全部按预期
- 本文件是唯一 active registry；历史/已修复/长文评审已删除

## R1 integration

6 个 R1 任务已合入：

| Task | Commit | 结果 |
|---|---|---|
| R1 verification | `e13cf04` | R1+ 必须绑定 verification report；report 生成/签名/校验 |
| R1 profile | `ce51686` | R1 tests-only；R2/R3 保持 full；evaluate/validate 只强制 required phase |
| R1 hidden/tests-only | `53ee440` | per-test subprocess、private nonce/result、expected IDs、test 删除/弱化拒绝 |
| R1 root/agent | `e084342` | ephemeral test root、per-seat keys、signed registry、attestations、quorum E2E |
| R1 candidate tree | `251c3d7` | 非 R0 默认 candidate/predicted tree；stale base/head、mismatch fail closed |
| R1 canary/doctor | `be2701b` | R1 doctor、canary/rollback/证据清单、R1 example profile |

Integration 后修复：

- `profiles/doc-harness.r1.example.json` R1 改为 tests-only
- `tests/test_r1_doctor.py` 对齐 R1/R0 profile 期望
- combined `root/gates.lock` 重算
- `R1 E2E` 通过

## 已关闭（candidate；main 合并后关闭）

- **D-03** unique seat / `required_seat_names`
- **D-04** R1+ gate admission；shadow 不能授权
- **D-17** R1+ verification block + permit 绑定
- **D-19** consumer config schema 统一
- **D-20** reusable workflows + pinned callers
- **R1 tests-only gate**：R1 只要求 `tests`；static/docs 仍是独立 CI/R0 检查，不是 R1 merge authority

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | 生产 root-signed seat registry 仍未创建；ephemeral E2E 工具已有，但真实 root/agent keys/registry 仍需 operator；model_family 仍是自报字符串，第三方框架隐藏 model 时没有 `unknown`/provenance。 | `tools/r1/r1_e2e.py`；`docs/operations/r1-root-agent.md`；`docs/operations/root-registry.md`；`src/change_harness/attestation.py` |
| D-06 | P1 | 非 R0 默认 candidate-tree precheck 已实现；但没有原生 GitHub merge queue/`merge_group`，check 与 merge 仍有非原子竞态，post-merge 失败无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs`；`src/change_harness/merge_queue.py`；`docs/operations/r1-readiness.md` |
| D-07 | P1 | permit/ledger 审计字段仍不完整：App/installation、`check_run_id=0`、`epoch=1`、空 revocation、常量 gate digest；report 仍用 evidence key；ledger event 未签名。 | `src/change_harness/permit.py`；`src/change_harness/report.py`；`scripts/merge_pr.mjs` |
| D-08 | P0 | C0/root 仍未闭环：grant verifier 只接 grant id，无法验证 scope/path/risk；C0-critical 与 C0-scoped 未区分；RootApproval/revocation/freeze/key history 未执行。 | `src/change_harness/admission.py`；`docs/design/c0-standing-grants.md`；`docs/operations/r1-readiness.md` |
| D-09 | P1 | upstream 仍有 pending pins；没有 compatibility/conformance/SBOM 的 CI 强制。 | `upstream/pins.yaml`；`docs/design/upstream-adoption.md`；`ci.yml` |
| D-11 | P1 | `ch why`/`ch observe` 仍未实现；没有结构化 decision export。 | `src/change_harness/cli.py` |
| D-12 | P2 | 目录/文档/CI 仍非 community-grade：`src` 平铺、scripts 混合、tests 平铺、spec 仍缺 emitted artifact schema、README 链接过期；ADR 0001 layout 未执行。 | `docs/adr/0001-layout.md`；`README.md`；`src/`；`scripts/`；`tests/`；`spec/`；`pyproject.toml`；`Makefile` |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与本地 agent 同一 Windows Administrator 用户共处；`D:\\secure` 不是安全边界。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py`；`scripts/root_sign_policy.ps1` |
| D-15 | P0 | hidden tests 已有 private reporter/expected IDs，但仍在同一 OS/进程边界执行 head code；没有真正 sandbox；head code 仍可能检查/篡改 live interpreter。 | `scripts/hidden_tests.py`；`scripts/trusted_evidence.py`；`hidden_tests/` |
| D-18 | P2 | ECS/Linux 可移植性：`pyproject` 要求 Python >=3.12，ECS 默认 3.11；wheel/editable scripts 分发仍需验证；`make test` 依赖工具链。 | `pyproject.toml`；`Makefile`；`docs/operations/install.md`；ECS smoke |
| D-21 | P1 | wheel-only install 不包含 `scripts/consumer_init.py`/`doctor.py`；`ch bootstrap` 仍依赖 source checkout 或 `CHANGE_HARNESS_SCRIPTS`。 | `pyproject.toml`；`docs/operations/install.md`；`src/change_harness/cli.py` |

## R1 仍 blocked 的非代码项

1. 生产 root key/seat registry 未创建；`tools/r1` 只做 ephemeral test root。
2. per-agent 生产 keys/attestations 未创建。
3. App installation / `admission` environment / secrets 需要 operator 一次完成。
4. C0 pin/trust-policy 需要 root 批准。
5. OS-level hidden-test sandbox 未实现。
6. native merge queue/auto-revert 未实现。

## 当前边界

- **R0 docs**：usage candidate 可用；R1 engineering candidate 已合入。
- **R1 code**：engineering path 已通过 visible/hidden/Node/E2E；但 **production R1 still blocked by root/operator actions** 和 D-02/D-08/D-13/D-15。
- **不能宣称**：R1 live、完整 merge queue、full sandbox、production root。
- **下一步**：root/operator 完成 key/registry/App/env/secrets，然后 doc-harness R1 shadow 5-10 PR，再 enforce。
