# Change Harness Active Review Findings

- 状态：Active；仅保留 doc-harness 可用前必须处理的事项
- 最后确认：2026-11-25；`integration/doc-harness-usable`，基于 `integration/doc-harness-2026-11-24`
- 验证：visible **1161 tests OK**（skip 1）；hidden **9 OK**；Node **14 pass**
- 本文件是唯一 active registry；历史/已修复/长文评审已删除

## Usage candidate

5 个 onboarding 任务已合入：

| Task | Commit | 结果 |
|---|---|---|
| Quickstart | `3ae59fa` | doc-harness R0 docs quickstart、profile、truth-doc ownership |
| Packaging | `1e17c60` | `pip install -e .`、wheel data、py.typed、ch entrypoint、install docs |
| ECS runner | `f8caf81` | 非 root/ephemeral self-hosted runner installer + systemd |
| Config unification | `20fabcd` | `consumer_config` 单一 schema；settings/reviewer 共用 |
| One-click CLI/workflows | `5536715` | `ch bootstrap/plan/apply/doctor`；reusable workflows；真实 pinned ref |

集成后修复：

- quickstart R0 与 unified config 的 R1 断言冲突
- 新 CLI/worfklow 与 config 的兼容
- hidden/Node tests

## 已关闭（candidate；main 合并后关闭）

- **D-03** unique seat / `required_seat_names`
- **D-04** R1+ gate admission；shadow 不能授权
- **D-17** R1+ verification block + permit 绑定
- **D-19** consumer config schema 统一：`consumer_config.py` + schema；settings/reviewer delegates
- **D-20** reusable caller 真实存在并 pin 到 source HEAD；`ch bootstrap` 零参数

## Active findings

| ID | 严重度 | 当前仍必须修改的事项 | 当前证据 |
|---|---|---|---|
| D-02 | P0 | root seat registry 仍不是 live root-signed artifact；model_family 仍是自报字符串，第三方框架隐藏 model 时没有 `unknown`/provenance。 | `docs/operations/root-registry.md`；`src/change_harness/registry.py`；`src/change_harness/attestation.py` |
| D-06 | P1 | exact-tree 仍无事前阻止：候选树预检存在，但 direct 仍是默认；没有真实 merge queue/`merge_group`；post-merge 失败无 auto-revert；receipt/ledger 未签名。 | `scripts/merge_pr.mjs`；`src/change_harness/merge_queue.py`；`docs/operations/r1-readiness.md` |
| D-07 | P1 | permit/ledger 审计字段仍不完整：App/installation、`check_run_id=0`、`epoch=1`、空 revocation、常量 gate digest；report 仍用 evidence key；ledger event 未签名。 | `src/change_harness/permit.py`；`src/change_harness/report.py`；`scripts/merge_pr.mjs` |
| D-08 | P0 | C0/root 仍未闭环：grant verifier 只接 grant id，无法验证 scope/path/risk；C0-critical 与 C0-scoped 未区分；RootApproval/revocation/freeze/key history 未执行。 | `src/change_harness/admission.py`；`docs/design/c0-standing-grants.md`；`docs/operations/r1-readiness.md` |
| D-09 | P1 | upstream 仍有 pending pins；没有 compatibility/conformance/SBOM 的 CI 强制。 | `upstream/pins.yaml`；`docs/design/upstream-adoption.md`；`ci.yml` |
| D-11 | P1 | `ch why`/`ch observe` 仍未实现；没有结构化 decision export。 | `src/change_harness/cli.py` |
| D-12 | P2 | 目录/文档/CI 仍非 community-grade：`src` 平铺、scripts 混合、tests 平铺、spec 仍缺 emitted artifact schema、README 链接过期；ADR 0001 layout 未执行。 | `docs/adr/0001-layout.md`；`README.md`；`src/`；`scripts/`；`tests/`；`spec/`；`pyproject.toml`；`Makefile` |
| D-13 | P0 | 本地 root/App/merger/evidence/permit 私钥仍与本地 agent 同一 Windows Administrator 用户共处；`D:\\secure` 不是安全边界。 | `docs/adr/0006-local-agent-trust-boundary.md`；`scripts/bootstrap.py`；`scripts/root_sign_policy.ps1` |
| D-15 | P0 | hidden tests 已 main-controlled，但不是独立 oracle：actual IDs/counts 来自 head 代码进程 stdout；head 代码可改 `unittest`/`sys.modules`/退出并伪造输出。 | `scripts/hidden_tests.py`；`scripts/trusted_evidence.py`；`hidden_tests/`；`.github/workflows/verdict.yml` |
| D-18 | P2 | ECS/Linux 可移植性：`pyproject` 要求 Python >=3.12，ECS 默认 3.11；wheel/editable 的 scripts 分发仍需验证；`make test` 还依赖工具链。 | `pyproject.toml`；`Makefile`；`docs/operations/install.md`；ECS smoke |
| D-21 | P1 | wheel-only install 不包含 `scripts/consumer_init.py`/`doctor.py`；`ch bootstrap` 当前依赖 source checkout 或 `CHANGE_HARNESS_SCRIPTS`。一键安装仍不完整。 | `pyproject.toml`；`docs/operations/install.md`；`src/change_harness/cli.py` |

## 当前边界

- **R0 docs**：usage candidate 已具备 bootstrap/plan/apply/doctor、quickstart、profile、ownership；但尚未在 doc-harness 上完成真实 App/root/environment + shadow canary。
- **R1 code**：仍 blocked。需要 root-signed registry、per-agent keys/attestations、独立 hidden oracle、verification required CI、R1 tests-only gate、merge queue candidate tree。
- **C0**：新 workflows、packaging、CLI/config 变更需要 root 审批；hidden fixtures/pins 也是 candidate。
- **人工步骤**：App 安装 consent、root 签名、operator secrets 仍不可完全消除；目标是把它们压缩成一次 setup + 后续零参数。
- **不建议**：把 `root: reference` 当生产；把 `ch bootstrap` 的 wheel-only 路径当完成；在 root/ECS 上放私钥。
