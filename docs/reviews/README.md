# Change Harness Active Review Findings

- 状态：Active；仅保留后续必须修改的走查意见
- 最后确认：2026-11-24；`integration/doc-harness-2026-11-24`，基于 main `24b236c`
- 验证：visible **1082 tests OK**；hidden **9 tests OK**；Node **14 pass**
- 本文件是唯一 active findings registry；历史快照/已修复项/长文评审已删除

## Integration candidate

7 个并发任务已合入本候选分支：

| Task | Commit | 结果 |
|---|---|---|
| T1 bootstrap | `98e9f93` | 零必填引导、自动检测、生成 `.github`/config/profile/ownership；不配置 GitHub |
| T2 settings | `6abeded` | `ch consumer-apply`，ruleset/required check/environment/App/merge queue plan/apply |
| T3 policy | `7d0c32f` | `default.policy.json`、overlay schema、package source/test、doc-harness policy 移到 examples |
| T4 R1 auth | `2d24123` | R1+ 要求 verification + admission_quorum；permit 绑定；shadow 不能授权 |
| T5 reviewers | `24515cd` | reviewer 配置/运行接口、JSON/SARIF、独立性、attestation callback |
| T6 exact-tree | `f8f3460` | candidate-tree 预检、stale head/base、direct-merge 拒绝 |
| T7 example | `f7b9265` | doc-harness 最小 adoption 示例 + ECS runner 指南 |

Integration 之后还更新了：

- `hidden_tests/` R1 positive fixtures（加 verification/quorum，不放宽）
- `root/gates.lock` combined digests:
  - verifier `sha256:3083baf...`
  - gate_scripts `sha256:b962469...`
  - evidence/merge-permit schema pins

**C0 提醒**：hidden fixtures、gate scripts、schemas、gates.lock 都需要 root 批准/重签后才能进入 main。

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | Root seat registry 仍是未签名 candidate；没有 live root-signed registry；model_family 仍是自报字符串，第三方框架隐藏 model 时没有 `unknown`/provenance 路径。 | `docs/operations/root-registry.md`；`src/change_harness/registry.py`；`src/change_harness/attestation.py` |
| D-06 | P1 | Exact-tree 仍无事前阻止：候选树预检和 `--require-merge-queue` 已落地，但 direct 仍是默认；没有真实 merge queue/`merge_group`；post-merge 失败无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs`；`src/change_harness/merge_queue.py`；`docs/operations/r1-readiness.md` |
| D-07 | P1 | Permit/ledger 审计字段仍未落地：App/installation、`check_run_id=0`、`epoch=1`、空 revocation、常量 gate digest；report 仍用 evidence key；ledger event 未签名/链验证。 | `src/change_harness/permit.py`；`src/change_harness/report.py`；`scripts/merge_pr.mjs` |
| D-08 | P0 | C0/root 仍未闭环：grant verifier 只接收 grant id，无法验证 scope/path/risk；C0-critical 与 C0-scoped 未区分；RootApproval/revocation/freeze/key history 未执行；environment 已接线，C0 授权仍开放。 | `src/change_harness/admission.py`；`docs/design/c0-standing-grants.md`；`docs/operations/r1-readiness.md` |
| D-09 | P1 | Upstream 仍未 production-ready：`upstream/pins.yaml` 仍有 pending；没有 compatibility/conformance/SBOM 的 CI 强制。 | `upstream/pins.yaml`；`docs/design/upstream-adoption.md`；`ci.yml` |
| D-11 | P1 | `ch why`/`ch observe` 仍是 not implemented；没有结构化 decision export。 | `src/change_harness/cli.py` |
| D-12 | P2 | 目录/文档/CI 仍非 community-grade：`src` 平铺、scripts 混合、tests 平铺、spec 仍缺 emitted artifact schema、README 链接过期；ADR 0001 layout 未执行。 | `docs/adr/0001-layout.md`；`README.md`；`src/`；`scripts/`；`tests/`；`spec/`；`pyproject.toml`；`Makefile` |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与本地 agent 同一 Windows Administrator 用户共处；`D:\\secure` 不是安全边界。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py`；`scripts/root_sign_policy.ps1` |
| D-15 | P0 | Hidden tests 已 main-controlled，但不是独立 oracle：actual IDs/counts 来自 head 代码进程 stdout；head 代码可改 `unittest`/`sys.modules`/退出并伪造输出。 | `scripts/hidden_tests.py`；`scripts/trusted_evidence.py`；`hidden_tests/`；`.github/workflows/verdict.yml` |
| D-16 | P1 | Attestation producer/schema/consumer drift：`agent_attest.py` 输出 `key_id`，但 `Attestation` dataclass 和 schemas 尚未统一；没有 schema discriminator。 | `scripts/agent_attest.py`；`src/change_harness/attestation.py`；`spec/v0.1/` |
| D-18 | P2 | Linux/ECS 可移植性：`Makefile`/测试仍假设 `python`；ECS 只有 `python3.11`；`pyproject` 要求 >=3.12；无 install path。 | `Makefile`；`tests/test_runtime_guard.py`；ECS smoke |
| D-19 | P1 | 配置 schema 分裂：bootstrap 的 `change-harness.yaml`、settings 的 strict YAML、reviewers 的 `reviewers:` block、policy overlay/ownership 各有 loader；没有统一 schema，adopter 配置容易被某个 consumer 拒绝。 | `scripts/consumer_init.py`；`src/change_harness/github_settings.py`；`src/change_harness/reviewer_config.py`；`src/change_harness/policy.py`；`examples/adopters/doc-harness/ownership.example.json` |
| D-20 | P1 | Bootstrap 生成 `change-harness-pr.yml`/`change-harness-verdict.yml` caller，含 `REPLACE_WITH_PINNED_COMMIT_SHA`；当前没有对应 reusable workflows，且实际 workflow 是 `evidence.yml`/`verdict.yml`。一键接入仍不可用。 | `scripts/consumer_init.py`；`.github/workflows/` |

## 已关闭（candidate；main 合并后关闭）

- **D-03**：unique seat/`required_seat_names` 已在 candidate；hidden/visible tests 通过。
- **D-04**：R1+ 要求真实 gate admission；shadow 不能授权。
- **D-17**：R1+ 要求 verification block 并绑定 permit；hidden fixtures 已补足，未放宽。
- D-01/D-05/D-10/D-14/I-01..I-06 及历史快照已删除。

## 当前边界

- 当前 gate 仍是 **R0-only preview + executable primitives**；R1 仍被 root-signed registry、per-agent keys/attestations、hidden oracle、verification required CI、R1 tests-only gate、merge queue candidate tree 阻塞。
- integration candidate 已通过 visible/hidden/Node 测试，但 C0 pins/hidden fixtures 需要 root 批准/重签，不能直接视为 main 已修。
- D-13 需要 operator/root 独立账户/硬件/外部 signer；不能由本地 agent 自签解决。
