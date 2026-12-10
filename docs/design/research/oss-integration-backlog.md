# OSS Integration Backlog

> Decision note: [external-design-register.md](external-design-register.md) is the
> adopt/borrow/reference/defer/reject record. Backlog rows are candidates, not
> approvals. SPIFFE/DID/VC, GUAC graph, Nix/Bazel, Temporal/Cedar/FROST are
> deferred/rejected for v0.1 unless the register/specific ADR says otherwise.


- 状态：Proposed；任务完成状态需以当前 `integration_readiness` 结果为准
- 初始基线：`main` `c2e5238`（2026-12-07 快照，不是当前状态）
- 来源：[0002 开源组件审查](../../reviews/archive/0002-open-source-integration-review.md)
- 机器可读候选：`tools/oss_candidates.json`
- 只读缺口报告：`python3 tools/integration_readiness.py --root .`
- 设计约束：`docs/design/research/upstream-adoption.md` §4；`integrations/README.md`；ADR 0003。

本文把“要引入哪些开源项目”变成可执行任务。每个任务都必须满足 Definition of Done；没有 pin、manifest、conformance 的组件不算引入。

## 0. ID 说明

`OSS-xxx` 是本文内部的 backlog 追踪编号，**不是** API、标准编号、GitHub issue 或代码标识符，也不应出现在日志/异常/函数名里。代码、pin、manifest、运维文档请用描述性文字；需要指回任务时写“见 `docs/design/research/oss-integration-backlog.md` 的 <任务标题>”。`OSS-` 只在本文和指向本文的评审记录中使用。

## 0. 初始快照（2026-12-07；可能已过期）

`integration_readiness.py` 在 2026-12-07 的实测结果如下。当前状态请重新运行下方只读命令，不要把快照数字当作当前结论：

- P0 候选：13 个；**0 个缺口**。
- 缺 pin/manifest/conformance：0 / 0 / 0。
- 处理结果：GitHub attestation 以 flag-gated 方式接入；Fulcio 通过 Sigstore trust root 传递固定（`pin_required: false`）；dependency-review 因私有 Team 仓库未启用 Code Security 转 P2 defer；Grype 因 OSV 已是主扫描器转 P2 defer。
- Workflow：0 处 mutable action（2026-12-07 已把 4 处换成 40-hex commit）。
- 已有：cosign/GitHub API 两个 pin；gh-aw/cosign/in-toto/junit 四个 manifest；gh-aw reviewer 与 JUnit/in-toto/cosign 测试作为现有 conformance；JUnit/in-toto wrapper/DSSE PAE 的实现代码。

这不是“开始设计”，而是“开始收口”。

## 1. Definition of Done（任何第三方引入）

一个组件只有在同时满足以下条件后，才能从 `planned` 进入 `active`：

1. **Pin**：`upstream/pins.yaml` 有 active 条目（version/ref/commit 或 digest/license/owner/last_verified/expires/fallback/exit；API 用 version，binary 用 digest）。
2. **Manifest**：`integrations/<name>.json`，`authority: "none"`，adapter/tool/conformance/examples/docs 路径齐全。
3. **Conformance**：`spec/integrations/<name>/` 有正例、负例、fixture；升级时先跑它。
4. **License**：在 `tools/oss_candidates.json` 的 allow/review/block 策略中有明确结论；AGPL/NOASSERTION/BSL 需法务或 ADR。
5. **Trust boundary**：标清 trusted/untrusted；PR 侧无 secrets、无 merge/approve；trusted 侧 main-controlled、可回滚。
6. **Evidence binding**：实际版本/digest/命令/bundle digest 写入 EvidenceBundle/MergePermit，可重放。
7. **Fallback/exit**：有 previous known-good、回滚步骤、替代方案；不把 vendor 当 trust root。
8. **Docs/tests**：设计、运维、adopter 文档；单元/conformance/负例测试；C0 变更按仓库规则审批。

## 2. P0：进入 R1+ 之前必须完成

### P0-A 注册表与 workflow 真实性

| ID | 任务 | 依赖 | 交付/验收 | C0 |
|---|---|---|---|---|
| OSS-001 | 修 4 处 mutable action tag | — | `change-harness-verify.yml` 的 checkout/setup-python/upload-artifact 改为 40-hex SHA；`readiness.py` 0 mutable | 是 |
| OSS-002 | 接 actionlint + zizmor | OSS-001 | CI/pre-commit 固定版本；0 high；与 `check_workflow_boundaries.py` 不重复 | 是（CI） |
| OSS-003 | 接 gitleaks | — | PR + main 扫描；baseline 入库；0 secret；MIT | 是（CI） |
| OSS-004 | 补 cosign/JUnit/in-toto 的 manifest+pin+conformance | — | 三个 `integrations/*.json`；cosign tag commit；JUnit/in-toto 格式版本与 fixtures | 部分 |
| OSS-005 | 新增 `upstream-watch` | — | weekly release/advisory 报告；pin 过期/新 advisory 开 task；gh-aw 在列 | 是（CI） |
| OSS-006 | 注册表补真 | OSS-004 | 每个 C0-critical 组件 active pin；`compatibility.json` 不再 `not-yet-in-gate` 与实际冲突 | 部分 |
| OSS-007 | cosign 3.1.4 → 3.1.6 安全升级 | OSS-005 | 4 个 GHSA（<=3.1.5，patched 3.1.6）；更新 3 个 workflow 的 URL/sha256、pin、`root/gates.lock`；跑 canary | 是（C0） |

### P0-B SBOM / CVE / VEX / license

| ID | 任务 | 依赖 | 交付/验收 | C0 |
|---|---|---|---|---|
| OSS-010 | Syft SBOM | OSS-001 | CycloneDX SBOM artifact；repo + container；版本/digest 入 evidence | 是（CI） |
| OSS-011 | OSV/Grype/Trivy 扫描 | OSS-010 | 只 gate new critical/high；结果 JSON；0 未处理 critical | 是（CI） |
| OSS-012 | dependency-review-action | — | PR 依赖/许可证 diff；advisory；不替代 trusted scan | 是（workflow） |
| OSS-013 | OpenVEX/vexctl | OSS-011 | 只接受签名 VEX；不可利用性有 provenance；不能无证据 suppress | 部分 |
| OSS-014 | license 策略 | OSS-010 | allow/review/block CI 检查；AGPL/NOASSERTION 不静默通过 | 是（CI） |

### P0-C OPA

| ID | 任务 | 依赖 | 交付/验收 | C0 |
|---|---|---|---|---|
| OSS-020 | OPA shadow parity | OSS-004 | `opa eval` 跑 `policies/parity/cases.json`；与 `policy.py` 100% 一致；差异 fail | 是（policy） |
| OSS-021 | OPA authority | OSS-020 | signed bundle + version/digest 入 permit；rollback 到 shadow；负例 | 是（C0-critical） |
| OSS-022 | Regal + Conftest | OSS-021 | Rego lint/test；policy 变更先跑；0 lint | 否 |

### P0-D Attestation / transparency 互操作

| ID | 任务 | 依赖 | 交付/验收 | C0 |
|---|---|---|---|---|
| OSS-030 | in-toto/SLSA 映射 | OSS-004 | Statement v1 + SLSA provenance；自定义 predicate 只作为版本化扩展 | 是（evidence） |
| OSS-031 | Sigstore bundle 统一 | OSS-030 | keyless 与 evidence 同一 bundle 语义；在线/离线模式显式 | 是（evidence） |
| OSS-032 | GitHub 原生 attestation | — | `actions/attest-build-provenance`/`actions/attest` + `gh attestation verify`；cosign 保留 provider-neutral | 是（workflow） |
| OSS-033 | Rekor/timestamp | OSS-031 | 在线 inclusion proof；离线 trusted root + RFC3161；`--insecure-ignore-tlog` 有明确模式 | 是（evidence） |

## 3. P1：M1/M2 补齐

| ID | 任务 | 依赖 | 交付/验收 | C0 |
|---|---|---|---|---|
| OSS-040 | GitHub `merge_group` 再准入 | OSS-030 | candidate tree 重跑 required checks；stale head/reorder 拒绝；landed tree == candidate | 是（C0） |
| OSS-041 | OCR advisory connector | OSS-004 | `integrations/open-code-review.json` + pin + conformance + example；`change-harness.yaml` reviewer seat；JSON/SARIF；无 secrets 的 PR 侧或 `admission` 环境；`can_sign=false` 时不计 quorum | 部分 |
| OSS-042 | PR-Agent / SARIF / reviewdog | OSS-041 | `parse_reviewer_output` 接 SARIF 2.1.0；去重/严重度；advisory | 部分 |
| OSS-043 | CTRF | OSS-004 | JUnit 保留；CTRF 解析；负例/格式校验 | 否 |
| OSS-044 | Scorecard | — | weekly 报告；新上游阈值；不成为 merge authority | 是（CI） |
| OSS-045 | Renovate/Dependabot | OSS-001 | action/dependency bump 自动 PR；重算 pin；跑 conformance；AGPL Renovate 法务确认 | 是（CI） |
| OSS-046 | harden-runner | — | 先 audit，后 enforce；egress allowlist；不替代 SHA pin | 是（CI） |
| OSS-047 | gh-aw Phase 1 | OSS-005 | pin `v1.2.2` commit；weekly watch；canary 编译 example + conformance；ADR/root 批准 | 是（C0） |

### 3.1 Review reliability：第三方 review 如何进入可靠流程

目标不是“让一个 AI reviewer 说 LGTM”，而是让 review 成为**可验证、可组合、可审计的 evidence layer**。可靠性来自 evidence diversity + independence + exact-tree binding，不是单模型。

| ID | 任务 | 依赖 | 交付/验收 | 优先级/C0 |
|---|---|---|---|---|
| OSS-060 | Deterministic review evidence | OSS-002/003 | Semgrep/CodeQL 产出 SARIF；gitleaks/actionlint/zizmor 已接；findings 归一化；无 LLM；按严重度决定 advisory/gate | P0 / 是（CI） |
| OSS-061 | Reviewer attestation + independence | OSS-004 | per-seat key/registry；attestation 绑定 head/tree；记录 tool/model/prompt 版本；distinct principal/vendor/model/framework/context；author/merger 不能同席 | P0 / 是（C0） |
| OSS-062 | LLM review connector（OCR/PR-Agent） | OSS-061 | 外部 CLI + JSON/SARIF；pinned 版本；PR 侧无 secrets；`can_sign=false` 时 advisory；mode A/C 签名后才可能计入 quorum | P1 / 部分 |
| OSS-063 | Risk-based quorum + evidence diversity | OSS-061 | R0=deterministic；R1=1 个注册 reviewer + hidden/verification；R2=2 个独立 reviewer；R3/C0=human/root；策略数据化 | P1 / 是（C0） |
| OSS-064 | Review receipt / findings lifecycle | OSS-063 | findings 的 resolved/dismissed 有证据；去重/严重度；review evidence digest 写入 ledger | P1 / 部分 |
| OSS-065 | Human reviewer seat | OSS-063 | 可选，用于 R3/C0；签名 attestation；不做 per-PR 默认人工审批 | P2 / 部分 |
| OSS-066 | Post-merge regression signal / auto-revert | OSS-040 | 合并后 canary/regression；失败可自动 revert；不声称 deploy 保障 | P2 / 是（C0） |

**可靠 review 流程**：

1. PR 打开：deterministic checks（tests/SAST/secret/SBOM）先产 evidence。
2. reviewer seats（LLM/human）运行；输出 JSON/SARIF；attestation 绑定 head/tree；按策略检查独立性/多样性。
3. gate 计算风险；按风险取 quorum；findings 是 input，不是 approval。
4. permit 绑定 exact tree；merger 合并；ledger 记录 review evidence digest。
5. 合并后信号/auto-revert 关闭“review 通过但落地回归”的缺口。

**边界**：无人化 = **没有 per-PR 人工审批**，不是没有人类治理；root/keys/policy/revocation/budget/emergency stop 仍在人手里。review 工具可以多样，但任何一个 vendor 都不能成为 authority。

## 4. P2：post-v0.1

| ID | 任务 | 依赖 | 交付/验收 |
|---|---|---|---|
| OSS-050 | TUF-shaped root/policy metadata | OSS-021 | python-tuf；root/targets/snapshot/timestamp；rollback/freeze 测试 |
| OSS-051 | SPIFFE/SPIRE | OSS-041 | 非 GitHub workload identity；与 GitHub OIDC 并存 |
| OSS-052 | Trillian/Tessera/immudb | OSS-033 | ledger 后端；事件签名；容量/回放 |
| OSS-053 | GUAC/Chainloop | OSS-033 | 只读 evidence graph/index；不作为 authority |
| OSS-054 | ORT/ScanCode | OSS-014 | 文件级 license/copyright；企业合规 |
| OSS-055 | ORAS/notation | OSS-031 | OCI evidence storage；离线验证 |
| OSS-056 | OpenTelemetry | — | gate/cost trace；不承载 evidence |
| OSS-057 | 可复现构建 | OSS-010 | Bazel/Nix/reprotest/diffoscope；adopter 选项 |
| OSS-058 | GitLab/Gerrit | OSS-040 | 多 forge adapter；不改变 core |

## 5. 第一批 10 个工作日

1. **Day 1**：OSS-007（cosign 3.1.4→3.1.6 安全升级，root/C0）+ OSS-001（4 个 SHA pin）；跑 `integration_readiness.py --fail-on-p0` 变绿。
2. **Day 2**：OSS-002/003（actionlint、zizmor、gitleaks）；固定版本；CI 只报 high。
3. **Day 3**：OSS-004（cosign/JUnit/in-toto manifest+conformance）+ OSS-060（Semgrep/CodeQL/SARIF deterministic review evidence）；先补已有组件，不新增依赖。
4. **Day 4-5**：OSS-010/011（Syft + OSV/Grype）；先 nightly，后 PR diff；只 gate new critical。
5. **Day 6-7**：OSS-020（OPA shadow）；用现有 parity corpus，不切 authority。
6. **Day 8**：OSS-030（in-toto/SLSA 映射）+ OSS-061（reviewer attestation/independence 设计）；保留旧 bundle 兼容。
7. **Day 9**：OSS-032（GitHub attestation canary）+ OSS-062（OCR advisory canary）；cosign 路径不变。
8. **Day 10**：OSS-005（upstream-watch）+ OSS-063（quorum 策略草案）；把 gh-aw/OPA/Syft/OSV/Scorecard 纳入。

## 6. 责任边界

| 角色 | 负责 |
|---|---|
| Root/C0 | workflow、pin、permit、ledger、C0-critical 路径、OPA authority、merge_queue |
| Platform/engineering | adapter、conformance、manifest、README、CI 非 C0 部分、readiness 工具 |
| Adopter/客户 | root 密钥、App、`admission` environment、profile、reviewer seat 选择；OCR 的模型/密钥/许可证 |
| Reviewer/agent | 只产 findings；不 merge、不 approve、不持有签名 key |

**客户不需要默认关注 OCR/OPA/Syft 的内部实现**；客户只选择 profile/seat 和信任边界。平台方把工具 pin、conformance、升级/回滚封装好。

## 7. 与现有 backlog 的映射

- `docs/design/research/upstream-adoption.md` UP-001..UP-014：本文把它们拆成 OSS-001..OSS-066；UP-012 `upstream-watch` = OSS-005；UP-013 claims alignment = OSS-006；UP-014 plan node = 本文对应 `docs/plan.json` U0..U6。
- 审查 G1..G10：G1=OSS-006；G2=OSS-020/021；G3=OSS-030/031/033；G4=OSS-001..003/010..014；G5=OSS-040；G6=OSS-033；G7=OSS-050/051；G8=OSS-041/042/060..065；G9=OSS-043；G10=OSS-005/014。

## 8. 非目标

- 不把 OPA/Syft/OCR/PR-Agent 的源码 vendor 进 `src/change_harness`。
- 不让任何第三方 check-run/approve/merge/queue 成为 authority。
- 不在 R0-only 阶段引入 reviewer quorum 或 OCR 作为必选。
- 不为了“用上工具”而跳过 pin/conformance/license/rollback。

## 9. 进展（2026-12-07）

- **2026-12-08 readiness**：`docs/reports/audits/2026-12-08-overnight-readiness.md` 记录 R0 candidate 状态、15 个 pin、0 个 P0 inventory 缺口，以及 root/外部计划阻塞（OPA authority、R1 registry、attestation flag、dependency-review/Grype defer、transparency、zizmor triage）。Independent review 的 must-fix 已在 follow-up 修复一部分，见报告 §2.2。

- **OSS-005 已实现**：`tools/upstream_watch.py` + `tests/test_upstream_watch.py`（7 个测试）。只读报告 expiry、stale verification、新 release、security advisory、archived；不自动 bump。
- **OSS-002 zizmor triage（2026-12-08）**：zizmor 1.33.1 报告 29 个 high findings（17 template-injection、6 github-app、5 github-env、1 dangerous-trigger）。新增 `docs/operations/history/zizmor-triage.md`；blocking 需 workflow 硬化 C0，当前保持 advisory。
- **OSS-033 模式工具（2026-12-08）**：`tools/verify_sigstore_bundle.py` 显式 offline/online 验证；offline 加 `--insecure-ignore-tlog=true`，online 不加。online Rekor/timestamp 仍未启用。
- **OSS-033 文档收口（2026-12-07）**：新增 `docs/design/verification/transparency-modes.md`，明确 offline/no-inclusion 与 online/Rekor 两种模式；online 仍未启用。
- **OSS-030 部分应用（2026-12-07）**：`tools/evidence_statement.py` 输出标准 in-toto Statement v1；SLSA predicate 映射和 Sigstore bundle 统一仍未完成。
- **OSS-043 CTRF 已接入（2026-12-07）**：`tools/ctrf_report.py` 支持 CTRF validate 与 JUnit→CTRF 转换；JUnit 仍是 gate baseline；CTRF 0.3.0 pin/manifest/conformance 已补。
- **OSS-046 harden-runner（2026-12-08）**：review-security 第一步运行 `step-security/harden-runner` v2.24.0，`egress-policy: audit`、`disable-sudo: true`；只记录 egress，不阻塞。此前 org Actions allowlist 导致的 startup_failure 已不再作为当前状态；pin/manifest/conformance 已补。
- **OSS-044 Scorecard 已接入（2026-12-07）**：`.github/workflows/scorecard.yml` weekly + push main + dispatch；私有仓库 `publish_results: false`，SARIF 只作 artifact，不上传 code scanning；`ossf/scorecard-action` v2.6.0 pin/manifest/conformance 已补。
- **Promotion gate（2026-12-08）**：新增 `make promotion-check`（readiness/pins/upstream/trust/workflow boundaries/docs/encoding/plan）和只读 CI `promotion-check` job；`tools/check_trust_policy.py` 包装器避免 Makefile 依赖 `PYTHONPATH`。
- **R1 机制验证（2026-12-08）**：`scripts/ops/r1/r1_e2e.py` 用 ephemeral keys 跑通两席 registry/attestation/quorum 正例，并拒绝 unsigned registry、wrong key、duplicate seat、self-review、stale head、duplicate principal。生产 root-signed registry 仍是 blocker。
- **P0 收口（2026-12-07）**：GitHub `actions/attest-build-provenance` v4.2.2 以 `vars.ENABLE_ATTESTATIONS` flag-gated 接入并补 pin/manifest；Fulcio 以 `keyless.py` + `tests/test_keyless.py` 登记，trust root 走 Sigstore；dependency-review/Grype 明确转 P2 defer。P0 缺口从 4 降到 **0**。
- **OSS-002/003 已应用（2026-12-07）**：actionlint `1.7.12`、gitleaks `8.30.1`、zizmor `1.33.1` 已补 experimental pin + manifest + `tests/workflows/test_workflow_security_steps.py` conformance；三者都只是 review evidence。：`ci.yml` 新增只读 `review-security` job；actionlint `1.7.12` 与 gitleaks `8.30.1` 以 SHA-256 校验后运行；gitleaks 用 `.gitleaks.toml` 只 allowlist 测试 fixture。zizmor 暂缓：本机 glibc 太旧，CI runner 可跑，但还没做本地 conformance，避免盲接。
- **OSS-005 CI 已应用（2026-12-07）**：新增 `.github/workflows/upstream-watch.yml`（weekly + workflow_dispatch，只读、job summary + artifact）；已加入 `GATE_WORKFLOW_FILES` 并重算 `root/gates.lock`。
- **OSS-040 部分应用（2026-12-07）**：新增 `merge_group` workflow + `scripts/merge_group_check.py`；用 three-way `read-tree` 重建 expected tree，和 `head_sha^{tree}` 精确比较；C0/conflict/stale ref 均 fail-closed。仍需在 ruleset 把 `exact-tree` 设为 required，并补 auto-revert。
- **OSS-021 准备（2026-12-07）**：`scripts/ops/opa_bundle.py` 可 build/sign/verify bundle；CI 跑 bundle build + bundle parity。authority switch 仍未启用，等待 root 签名材料与 rollback 演练。
- **OSS-020 已应用（2026-12-07）**：`policies/parity/policy.rego` + `tools/opa_shadow.py`，OPA `1.23.0` 在 parity corpus 上 **50/50**；CI 已下载并校验 OPA、跑 shadow。OPA 仍是 shadow，Python classifier 仍是 authority；OSS-021 才切 authority。
- **OSS-014 部分应用（2026-12-07）**：SBOM 的 `purl` 包按 `tools/oss_candidates.json` 的 allow/review/block 策略检查；SSPL 会阻断，AGPL/NOASSERTION 只报 review。ORT/ScanCode 仍未接。
- **OSS-002 zizmor 已接入（advisory, 2026-12-07）**：`zizmor-action@bd12...`（zizmor `1.33.1`，`advanced-security: false`、`min-severity: high`、`online-audits: false`）。本机 glibc 太旧无法本地验证，因此先 advisory，不阻塞；下一步在 runner 上收 findings 后再转 blocking。
- **OSS-022 已应用（2026-12-07）**：`policies/parity/policy_test.rego` 9/9 通过；Regal `0.43.0` 已接（`.regal/config.yaml` 只忽略有注释的约定规则）；Conftest `0.71.1` 已接（`spec/admission/conformance/policy/conftest/` 的 C0 fixture 必须 deny，R0 fixture 必须 allow）。
- **OSS-010/011 已应用（2026-12-07）**：`tools/supply_chain_audit.py` + Syft `1.57.2` + OSV-Scanner `2.7.1`；CI 生成 CycloneDX SBOM、跑 OSV，high/critical 会红；pins/manifests 已补。
- **OSS-007 已应用（2026-12-07）**：cosign `3.1.4` → `3.1.6`；5 对 URL/sha256、pin、compatibility、`root/gates.lock` 已更新；本地用 3.1.6 验证了现有 trust-policy bundle 和新的 sign/verify 流程；待 CI canary。
- **OSS-041/060/062 已起骨架**：`integrations/open-code-review.json`、`examples/open-code-review/`、`spec/integrations/open-code-review/`（JSON + SARIF fixtures），以及 `tests/test_open_code_review_connector.py`。OCR 仍是 advisory；pin 为 null，未进入 quorum。
- **OSS-061 复用现有能力**：`ReviewerSpec`/`CommandReviewerAdapter`/`parse_reviewer_output` 已能消费 JSON/SARIF；live seat registry 与 per-agent key 仍需要 root/operator。
- **OSS-001 已应用（2026-12-07）**：4 个 mutable action 的 tag SHA 已写入 workflow，`root/gates.lock` 已重算；`ci.yml` 新增 `integration_readiness.py --fail-on-workflow` guard，mutated action 会直接红。原解析值：
  - `actions/checkout@v7` → `3d3c42e5aac5ba805825da76410c181273ba90b1`
  - `actions/setup-python@v7` → `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`
  - `actions/upload-artifact@v7` → `cf430e030ddbb5b0abf93d22962f4752f3646cd9`
  - 改 `.github/workflows/change-harness-verify.yml` 会改变 `GATE_WORKFLOW_FILES` digest，必须由 root 在同一变更里重签/重算 `root/gates.lock`；agent 不单独改 C0。
- **2026-12-10 复核**：`tools/integration_readiness.py --root .` 当前为 12 个 P0 candidate、0 个 P0 inventory gap、无 workflow finding；不要使用本节早期的“未开始”快照。
