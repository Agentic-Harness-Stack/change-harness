# 0002 开源组件引入与供应链证据栈审查

> Historical review snapshot. Do not use as current integration scope; see ADR 0040 and the ADR index.


- 日期：2026-12-07
- 基线：`main` `c2e5238`
- 审查角色：架构师 / 开源社区工程
- 方法：阅读 RFC、`docs/design/*`、`docs/adr/*`、`src/`、`scripts/`、`gate/`、`.github/workflows/*`；用 `gh search repos` 与 `gh api repos/<owner>/<repo>` 对 GitHub 上的候选项目做快照（star/license/archived/last push，2026-12-07）。
- 机器可读候选清单：`tools/oss_candidates.json`
- 复现工具：`python3 tools/oss_landscape.py --candidates tools/oss_candidates.json`

> 本文是设计审查，不是对产品正确性的认证。star 数只是快照，不是选型依据；选型依据是信任边界、协议/格式、许可证、维护活跃度、可 pin 可验证、退出路径。

> 任务编号 `OSS-xxx` 仅用于 `docs/design/research/oss-integration-backlog.md` 的追踪，不是代码标识符或外部标准；代码/pin/manifest 使用描述性文字。

## 0. 结论

设计原则是对的，但**开源轮子的引入还不充分，而且“声明—注册表—实现”三者有漂移**。

1. **原则正确**：`registry before dependency`、`seam before integration`、`trusted path vs untrusted path`、`pin, don't float`、`standards over invention` 都是成熟供应链项目的正确做法。
2. **注册表太小**：`upstream/pins.yaml` 只有 2 个 active pin（cosign 仍是 canary，GitHub API 是 production）；`compatibility.json` 明确写着 OPA、in-toto “not-yet-in-gate”。设计文档里已出现 OPA、in-toto/DSSE、SLSA、TUF、SPIFFE、merge queue、JUnit、gh-aw 等组件，但注册表不能证明它们被 pin、被 conformance、被记录进 permit/evidence。
3. **自身供应链卫生不足**：一个“变更准入控制器”如果自己的 Actions、依赖、SBOM、CVE、许可证、secret、workflow 静态分析没有闭环，就无法支撑“production-grade supply-chain guarantees”。review 时发现 4 处 mutable action tag（`change-harness-verify.yml` 的 `@v7`；已于 2026-12-07 修），没有 SBOM/CVE/许可证/secret/Scorecard/actionlint/zizmor 的常规检查，也没有 `merge_group` 的候选树再准入。
4. **最值得立即补的五件事**：OPA 从 shadow 走向 authority；in-toto/SLSA/Sigstore bundle 的互操作；Syft + OSV/Grype + OpenVEX 的 SBOM/CVE/VEX；workflow 硬化（SHA pin、actionlint、zizmor、harden-runner）；GitHub `merge_group` 的 exact-tree 闭环。
5. **可以后置的**：TUF、SPIFFE/SPIRE、Tessera/Trillian/immudb、GUAC/Chainloop、ORT/ScanCode、OpenTelemetry、可复现构建。它们解决的是更后一层的身份/根信任/规模/合规问题，不应先于基本供应链卫生。

**总判断：架构方向成立；开源集成成熟度“部分覆盖”，尚不足以支撑 README/RFC 中面向 production 的口气。** 建议把所有对外表述收敛到“R0-only preview + executable primitives”，并把本文第 6 节的 P0 作为进入 R1+ 的前置条件。

## 1. 范围与方法

- 审查对象：第三方组件怎么选、怎么接、怎么 pin、怎么验证、怎么退出；不审查业务代码的每个分支。
- 已读设计：RFC 0001 §5/§9/§12/§15；`prior-art.md`；`upstream-adoption.md`；`role-contract.md`；`runtime-contract.md`；`verification-profile.md`；`a1-evidence.md`；`signature-choice.md`；`keyless-signing-mode.md`；`c0-and-root.md`；`c0-standing-grants.md`；`ledger.md`；`merge_queue.py`；`gh-aw-integration.md`；`integrations/`；`upstream/pins.yaml`。
- GitHub 搜索：按 provenance、policy、SBOM、vulnerability、VEX、workflow security、secret scanning、code review、test evidence、identity、transparency、ledger、merge queue、dependency updates 等类别做 `gh search repos --sort stars`；对重点仓库用 `gh api` 取精确 star/license/archived/last push。
- 快照日期：2026-12-07。star 数会变化；以候选清单和工具重新生成的结果为准。

## 2. 现状盘点：设计 vs 实现

### 2.1 注册表与实现

| 组件 | 设计中的位置 | 当前实现 | 证据 |
|---|---|---|---|
| Sigstore/cosign | A1 签名、keyless reviewer attestation | 已用；evidence/permit/report 仍 `--insecure-ignore-tlog=true`；cosign pin 仍是 `canary`，缺 tag commit | `upstream/pins.yaml`；`a1-evidence.md`；`verdict.yml` |
| GitHub REST API | verdict/merge/check-run | 已用；`X-GitHub-Api-Version` 有 production pin | `upstream/pins.yaml` |
| in-toto Statement / DSSE | EvidenceBundle | 自定义 `Statement v1` + 自定义 predicate；DSSE PAE 自实现；不是完整 in-toto attestation/verification | `src/change_harness/intoto.py`；`dsse.py` |
| SLSA provenance | RFC/roadmap | 只有“in-toto Statement”包装；没有 SLSA predicate、没有 `slsa-verifier` conformance | `intoto.py`；`docs/design/research/prior-art.md` |
| Sigstore bundle | keyless reviewer 身份 | keyless reviewer 用 Sigstore bundle；evidence 仍是 blob + `--insecure-ignore-tlog`，两条签名路径 | `keyless-signing-mode.md`；`scripts/check_admission_inputs.py` |
| OPA / Conftest | RFC 声明 OPA 为 policy authority | 自研 `policy.py` 是实际 authority；`policies/parity/cases.json` 只是 parity corpus；没有 `opa eval`、没有 signed bundle、没有 OPA pin | `src/change_harness/policy.py`；`policies/parity/` |
| JUnit | runtime/evidence | 有 schema 解析/构建与 trusted test 结果；没有 CTRF；hidden oracle 仍是进程内改进版 | `src/change_harness/junit.py`；`run_admission_tests.py` |
| Merge queue | provider-neutral port | `merge_queue.py` 只是原语；没有 GitHub `merge_group`/batch/queue epoch 的真实接线；`merge_tree_check.py` 是事前预测 | `merge_queue.py`；`gate/github/merge_pr.mjs` |
| TUF | ADR 0003 目标 | 设计决策，未实现；root/policy/gates 目前是单一签名文件 + 自研校验 | `c0-and-root.md`；`prior-art.md` |
| SPIFFE/SPIRE | ADR 0003 目标 | 设计决策，未实现；当前身份是 GitHub OIDC + 每 seat 的 key/identity | `role-contract.md`；`keyless-signing-mode.md` |
| SBOM / CVE / 许可证 / VEX | prior-art 的 “Adopt later” | 没有 CI 常规检查；没有 Syft/Grype/OSV/OpenVEX；`upstream_check.py` 只验证 pin 的 `license` 字段，不扫描依赖 | `upstream/`；`.github/workflows/ci.yml` |
| Workflow 安全 | 未成体系 | 大多数 action 已 SHA pin；`change-harness-verify.yml` 有 4 处 `@v7`；无 actionlint/zizmor/harden-runner | `.github/workflows/` |
| Scorecard / secret scan | 未成体系 | 无；`gitleaks`/`trufflehog` 未接 | `.github/workflows/` |
| Dependency update | 未成体系 | 无 Renovate/Dependabot 策略；action bump 没有“重算 pin + conformance”流程 | `.github/` |
| Artifact/evidence 存储 | 未定 | cosign 本地 bundle + GitHub artifact；没有 OCI/ORAS/notation；没有长期时间戳 | `verdict.yml`；`a1-evidence.md` |
| Transparency | Rekor/Tessera 仅在设计 | 没有 Rekor inclusion proof；`--insecure-ignore-tlog` 明确关掉了 tlog 校验 | `a1-evidence.md`；`verdict.yml` |
| Agent execution | gh-aw Phase 0 | `integrations/gh-aw.json` 存在，pin 为 null，status `phase-0`；不是 authority | `integrations/gh-aw.json` |
| 第三方 integration manifest | `integrations/README.md` | 已有 `gh-aw.json`，并补齐了 `cosign.json`/`in-toto.json`/`junit.json`；其余 P0 仍缺 manifest/conformance/example | `integrations/` |

### 2.2 注册表事实

- `upstream/pins.yaml`：2 个条目。
  - `sigstore-cosign`：`channel: canary`，缺 tag commit，明确不能升 production。
  - `github-rest-api`：`kind: api`，production。
- `upstream/compatibility.json`：`opa: not-yet-in-gate`，`in_toto: not-yet-in-gate`。
- `integrations/`：4 个 manifest（gh-aw、cosign、in-toto、junit）；后三个把已在代码中使用的组件正式登记，但仍需补 pin/conformance 的完整闭环。
- `spec/upstream/schema.json`：pin 字段设计是合理的，但“pin 存在”不等于“组件已接”。

### 2.3 具体缺陷（可在当前 HEAD 复现）

1. **4 处 mutable action tag（fixed 2026-12-07）**：`.github/workflows/change-harness-verify.yml:97,104,112,146` 的 `actions/checkout@v7`、`actions/setup-python@v7`、`actions/upload-artifact@v7`。其余工作流大多已 SHA pin；这 4 处是消费者面向的 reusable workflow，属于 gate 路径。
2. **`--insecure-ignore-tlog=true` 遍布 evidence/verify 路径**：`verdict.yml`、`change-harness-enforce.yml`、`scripts/check_lightweight_trust.py`、`trusted_evidence.py`、`check_admission_inputs.py` 等。A1 的设计选择可以理解，但文档必须明确“这不是 transparency-log-backed evidence”，且在线模式应有升级路径。
3. **OPA 没有真正接入**：`policy.py` 是 authority；`policy_parity.py` 只对本地 classifier 做 parity，不调用 OPA。`prior-art.md` 的 “OPA is the only policy authority” 目前是目标，不是实现。
4. **没有 SBOM/CVE/许可证/secret 检查**：`ci.yml` 只做 compile、schema、runtime、trust policy、upstream-check 等；没有 Syft/OSV/Grype/Trivy/gitleaks/Scorecard。
5. **没有 `merge_group`**：`merge_queue.py` 是原语，`merge_pr.mjs` 做的是“合并前预测树 + 合并后实际树检查”；这不能替代 GitHub merge queue 的“对候选树重新跑 required checks”。
6. **没有 upstream-watch**：RFC 要求 weekly release/advisory 检查；当前没有 workflow/scheduled job。
7. **文档漂移**：`program-status.md` 说 “OPA parity corpus implemented”，`prior-art.md` 说 “OPA is the only policy authority”，`upstream-adoption.md` 说 OPA 是目标；读者无法从一处判断 OPA 到底是不是 authority。

## 3. 社区 landscape（2026-12-07 快照）

> 选型看的是“能不能成为可信路径上的证据生产者/校验者”，不是 star 排名。以下只列与架构直接相关的项目。

### 3.1 Provenance / attestation / transparency

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [sigstore/cosign](https://github.com/sigstore/cosign) | 6,508 | Apache-2.0 | active | 已用；继续作为签名/验证的基线 |
| [in-toto/in-toto](https://github.com/in-toto/in-toto) | 1,064 | Apache-2.0（GitHub 识别 NOASSERTION） | active | Adopt 格式；不要自造 envelope |
| [in-toto/attestation](https://github.com/in-toto/attestation) | 406 | Apache-2.0（NOASSERTION） | active | Adopt predicate/Statement 规范 |
| [in-toto/witness](https://github.com/in-toto/witness) | 623 | Apache-2.0 | active | Adapt/评估：可做 attestation 验证框架 |
| [slsa-framework/slsa](https://github.com/slsa-framework/slsa) | 1,979 | NOASSERTION | active | Adopt 规范；映射 evidence 到 SLSA predicate |
| [slsa-framework/slsa-github-generator](https://github.com/slsa-framework/slsa-github-generator) | 608 | Apache-2.0 | **archived** | 不要新接入；GitHub native attestation 取代 |
| [slsa-framework/slsa-verifier](https://github.com/slsa-framework/slsa-verifier) | 352 | Apache-2.0 | **archived** | 不要新接入；用 cosign/GitHub attestation 验证 |
| [actions/attest-build-provenance](https://github.com/actions/attest-build-provenance) | 1,071 | MIT | active | Adapt：GitHub 原生 build provenance |
| [actions/attest](https://github.com/actions/attest) | 197 | MIT | active | Adapt：通用 attestation |
| [sigstore/rekor](https://github.com/sigstore/rekor) | 1,243 | Apache-2.0 | active | Adapt：inclusion proof |
| [sigstore/fulcio](https://github.com/sigstore/fulcio) | 907 | Apache-2.0 | active | 已用（keyless） |
| [sigstore/timestamp-authority](https://github.com/sigstore/timestamp-authority) | 149 | Apache-2.0 | active | Defer：长期时间戳 |
| [chainloop-dev/chainloop](https://github.com/chainloop-dev/chainloop) | 623 | Apache-2.0 | active | Evaluate：最接近的 agentic SDLC 供应链平台 |
| [guacsec/guac](https://github.com/guacsec/guac) | 1,586 | Apache-2.0 | active | Evaluate：SBOM/SLSA/attestation 图数据库 |
| [tektoncd/chains](https://github.com/tektoncd/chains) | 280 | Apache-2.0 | active | Defer：只在采用 Tekton 时相关 |

### 3.2 Policy / authorization

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [open-policy-agent/opa](https://github.com/open-policy-agent/opa) | 12,569 | Apache-2.0 | active | **Adopt now**：唯一 policy authority 候选 |
| [open-policy-agent/conftest](https://github.com/open-policy-agent/conftest) | 3,312 | Apache-2.0（NOASSERTION） | active | Adopt：policy test harness |
| [open-policy-agent/regal](https://github.com/open-policy-agent/regal) | 416 | Apache-2.0 | active | Adapt：Rego lint |
| [open-policy-agent/gatekeeper](https://github.com/open-policy-agent/gatekeeper) | 4,306 | Apache-2.0 | active | Reject for source admission（K8s only） |
| [kyverno/kyverno](https://github.com/kyverno/kyverno) | 8,418 | Apache-2.0 | active | Reject for source admission（K8s only） |
| [cedar-policy/cedar](https://github.com/cedar-policy/cedar) | 1,930 | Apache-2.0 | active | Defer：OPA 的替代引擎 |
| [openfga/openfga](https://github.com/openfga/openfga) | 6,251 | Apache-2.0 | active | Reject：ReBAC，不是变更风险策略 |
| [permitio/opal](https://github.com/permitio/opal) | 5,530 | Apache-2.0 | active | Defer：OPA 策略分发层，规模上来再说 |
| [cerbos/cerbos](https://github.com/cerbos/cerbos) | 4,679 | Apache-2.0 | active | Defer：应用授权，不是 source admission |

### 3.3 SBOM / vulnerability / VEX / license

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [anchore/syft](https://github.com/anchore/syft) | 10,033 | Apache-2.0 | active | **Adopt now**：SBOM 生成 |
| [anchore/grype](https://github.com/anchore/grype) | 13,419 | Apache-2.0 | active | **Adopt now**：消费 SBOM 做 CVE |
| [aquasecurity/trivy](https://github.com/aquasecurity/trivy) | 40,068 | Apache-2.0 | active | Adapt：更广的扫描器；与 Grype 二选一为主 |
| [google/osv-scanner](https://github.com/google/osv-scanner) | 11,722 | Apache-2.0 | active | **Adopt now**：OSV.dev 依赖漏洞 |
| [actions/dependency-review-action](https://github.com/actions/dependency-review-action) | 938 | MIT | active | **Adopt now**：PR 依赖/许可证 diff |
| [CycloneDX/cdxgen](https://github.com/cdxgen/cdxgen) | 1,148 | Apache-2.0 | active | Adapt：CycloneDX 生成，语言覆盖好 |
| [protobom/protobom](https://github.com/protobom/protobom) | 339 | Apache-2.0 | active | Defer：多 SBOM 格式归一化 |
| [microsoft/sbom-tool](https://github.com/microsoft/sbom-tool) | 2,100 | MIT | active | Defer：SPDX 生成，可作为备选 |
| [openvex/vexctl](https://github.com/openvex/vexctl) | 220 | Apache-2.0 | active | Adapt：VEX 生成/转换/签名 |
| [openvex/spec](https://github.com/openvex/spec) | 202 | CC0-1.0 | active | Adopt 规范：不可利用性声明 |
| [DependencyTrack/dependency-track](https://github.com/DependencyTrack/dependency-track) | 4,586 | Apache-2.0 | active | Defer：平台，不是 gate |
| [oss-review-toolkit/ort](https://github.com/oss-review-toolkit/ort) | 2,129 | Apache-2.0 | active | Defer：许可证合规流水线 |
| [aboutcode-org/scancode-toolkit](https://github.com/aboutcode-org/scancode-toolkit) | 2,694 | Apache-2.0（NOASSERTION） | active | Defer：文件级许可证扫描 |

### 3.4 Workflow / CI / secret / supply-chain posture

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [zizmorcore/zizmor](https://github.com/zizmorcore/zizmor) | 7,257 | MIT | active | **Adopt now**：Actions 静态分析 |
| [rhysd/actionlint](https://github.com/rhysd/actionlint) | 4,467 | MIT | active | **Adopt now**：workflow 语法/表达式检查 |
| [step-security/harden-runner](https://github.com/step-security/harden-runner) | 1,314 | Apache-2.0 | active | Adapt：runner 级 egress/审计 |
| [step-security/secure-repo](https://github.com/step-security/secure-repo) | 336 | AGPL-3.0 | active | 许可证审查后再用 |
| [gitleaks/gitleaks](https://github.com/gitleaks/gitleaks) | 31,612 | MIT | active | **Adopt now**：secret scan |
| [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog) | 29,902 | AGPL-3.0 | active | Defer：AGPL，gate 路径需法务审查 |
| [ossf/scorecard](https://github.com/ossf/scorecard) | 5,903 | Apache-2.0 | active | **Adopt now**：上游/自身供应链健康度 |
| [ossf/scorecard-action](https://github.com/ossf/scorecard-action) | 437 | Apache-2.0 | active | Adapt：Scorecard 的官方 Action |
| [ossf/allstar](https://github.com/ossf/allstar) | 1,465 | Apache-2.0 | active | Defer：组织级策略执行 |
| [mindersec/minder](https://github.com/mindersec/minder) | 438 | Apache-2.0 | active | Evaluate：供应链策略平台 |
| [l3montree-dev/devguard](https://github.com/l3montree-dev/devguard) | 228 | NOASSERTION | active | Evaluate：SBOM/CVE/VEX/attestation 平台 |

### 3.5 Review / static analysis / test evidence

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [alibaba/open-code-review](https://github.com/alibaba/open-code-review) | 58,523 | Apache-2.0 | active | Adapt advisory：JSON/SARIF findings，不是 authority |
| [The-PR-Agent/pr-agent](https://github.com/The-PR-Agent/pr-agent) | 16,922 | MIT | active | Adapt advisory |
| [semgrep/semgrep](https://github.com/semgrep/semgrep) | 18,229 | LGPL-2.1 | active | Adapt advisory：SARIF |
| [github/codeql](https://github.com/github/codeql) | 10,456 | MIT | active | Adapt advisory：SARIF |
| [reviewdog/reviewdog](https://github.com/reviewdog/reviewdog) | 9,793 | MIT | active | Adapt：把 linter/SAST 结果回写 PR |
| [danger/danger](https://github.com/danger/danger) | 5,699 | MIT | active | Defer：PR 约定检查，不是 authority |
| [junit-team/junit-framework](https://github.com/junit-team/junit-framework) | 7,064 | EPL-2.0 | active | Adopt：JUnit XML 基线 |
| [allure-framework/allure2](https://github.com/allure-framework/allure2) | 5,596 | Apache-2.0 | active | Defer：报告展示 |
| [ctrf-io/ctrf](https://github.com/ctrf-io/ctrf) | 108 | MIT | active | Adapt：JSON 测试报告标准 |
| [test-summary/action](https://github.com/test-summary/action) | 449 | MIT | active | Defer：UX |

### 3.6 Identity / root trust / ledger / merge queue

| 项目 | ★ | License | 状态 | 判断 |
|---|---:|---|---|---|
| [spiffe/spire](https://github.com/spiffe/spire) | 2,652 | Apache-2.0 | active | Defer：非 GitHub workload identity |
| [spiffe/spiffe](https://github.com/spiffe/spiffe) | 1,924 | Apache-2.0 | active | Adopt 概念/规范，后接实现 |
| [theupdateframework/python-tuf](https://github.com/theupdateframework/python-tuf) | 1,734 | Apache-2.0 | active | Adapt later：root/policy 新鲜度 |
| [theupdateframework/go-tuf](https://github.com/theupdateframework/go-tuf) | 727 | Apache-2.0 | active | Defer |
| [sigstore/rekor](https://github.com/sigstore/rekor) | 1,243 | Apache-2.0 | active | Adapt：transparency |
| [google/trillian](https://github.com/google/trillian) | 3,770 | Apache-2.0 | active | Defer：ledger 后端 |
| [transparency-dev/tessera](https://github.com/transparency-dev/tessera) | 270 | Apache-2.0 | active | Defer：tile-based tlog |
| [codenotary/immudb](https://github.com/codenotary/immudb) | 9,061 | NOASSERTION（BSL 需审查） | active | Defer：不可变 DB |
| [oras-project/oras](https://github.com/oras-project/oras) | 2,522 | Apache-2.0 | active | Defer：OCI 证据存储 |
| [notaryproject/notation](https://github.com/notaryproject/notation) | 506 | Apache-2.0 | active | Defer：OCI 签名备选 |
| [kubernetes-sigs/prow](https://github.com/kubernetes-sigs/prow) | 338 | Apache-2.0 | active | Adapt 语义参考，不部署 |
| [uber/submitqueue](https://github.com/uber/submitqueue) | 261 | Apache-2.0 | active | Evaluate：speculative merge queue |
| [bors-ng/bors-ng](https://github.com/bors-ng/bors-ng) | 1,527 | Apache-2.0 | **archived** | Reject 部署；只引用语义 |
| [Mergifyio/mergify](https://github.com/Mergifyio/mergify) | 340 | Apache-2.0 | active | Reject 作为 trust root；SaaS |
| [renovatebot/renovate](https://github.com/renovatebot/renovate) | 23,406 | AGPL-3.0 | active | Adapt：依赖/Action 更新，需许可证审查 |
| [dependabot/dependabot-core](https://github.com/dependabot/dependabot-core) | 5,896 | MIT | active | Adapt：Actions 更新 |

> 注：Zuul 不在 GitHub（opendev.org），diffoscope/reprotest 也不在 GitHub（Debian salsa）；它们仍是 merge queue/可复现构建的参考实现，只是本表没有 GitHub star 可比。

## 4. 差距（G1–G10）

### G1 声明—注册表—实现漂移

`prior-art.md` 的 “OPA is the only policy authority”、`program-status.md` 的 “OPA parity corpus implemented”、`upstream-adoption.md` 的 “OPA 是 M1/M2 目标” 三种说法并存。读者无法从注册表看出哪个组件真的在 trusted path。**修复：每个 gate-critical 组件必须在 `upstream/pins.yaml` 有 active pin，或有明确的 `status: design-only` 文档标记；CI 对 “文档点名但注册表没有” 的组件 fail（UP-013）。**

### G2 Policy authority 仍是自研 classifier

OPA 是社区事实标准（12.5k stars），有 bundle、签名、Wasm、测试、Rego lint。当前 `policy.py` 是可测试的，但它是“自研 DSL + 自研语义”，与 RFC 的 “OPA policy bundle” 不一致。**修复顺序：先 shadow（`opa eval` 对比 parity corpus）→ 再 authority；保留 rollback 和 signed bundle digest。**

### G3 Evidence 格式互操作不足

- 有 in-toto Statement 包装，但 predicate 是自定义 URI；没有 SLSA provenance 映射。
- keyless reviewer 用 Sigstore bundle；evidence/permit/report 用 cosign blob + `--insecure-ignore-tlog`；两条路径的验证语义不同。
- 没有 Rekor inclusion proof；没有 RFC3161 时间戳；长期验证依赖 trust root 文件。
**修复：统一到 in-toto Statement v1 + DSSE + Sigstore bundle；自定义 predicate 作为 `predicateType` 扩展；SLSA provenance 作为 build/evidence 的标准映射；在线模式校验 tlog，离线模式记录 trusted root 与时间戳。**

### G4 Gate 自身供应链卫生

没有 SBOM、CVE、许可证策略、secret scan、Scorecard、actionlint/zizmor、harden-runner；4 处 mutable action tag。**修复：先修 4 处 `@v7` 为 SHA；接入 zizmor/actionlint/gitleaks/Syft/OSV/Scorecard；把 action bump 纳入 Renovate/Dependabot + pin 重算 + conformance。**

### G5 Exact-tree 没有 merge_group

`merge_tree_check.py` 是事前预测，`merge_pr.mjs` 合并后检查实际树；这不能替代 GitHub merge queue 对 candidate tree 重跑 required checks。**修复：P1 接 `merge_group`（GitHub native）或明确“serial + auto-revert”是 v0.1 的临时替代，并在 README/status 里写清楚。**

### G6 Transparency / 长期证据

`--insecure-ignore-tlog=true` 是明确的已知限制，但当前 evidence/permit/report 全部走这条路。**修复：在线模式用 Sigstore bundle + Rekor inclusion；离线模式用 `--trusted-root` + timestamp；把选择写进 permit/evidence 的 `transparency` 字段。**

### G7 Identity / root freshness

GitHub OIDC + 每 seat key/identity 对 v0.1 足够；SPIFFE/SPIRE 和 TUF 是后置。**不要为了“标准”而过早引入 SPIRE/TUF；先把 registry/SBOM/OPA 闭环。**

### G8 Review tooling 没有结构化入口

PR-Agent/Open Code Review/Semgrep/CodeQL 都能产出 JSON/SARIF，但当前没有 SARIF 解析、严重度映射、去重、与 reviewer attestation 的绑定。**修复：先接 SARIF 2.1.0（只读、advisory），不要把 prose 或 GitHub APPROVE 当 authority。**

### G9 Test evidence 只有 JUnit

JUnit 是正确基线，但现代 runner 更常输出 JSON（CTRF）。**修复：JUnit 保留；增加 CTRF 解析作为可选格式；hidden oracle 独立进程/容器仍是 P2。**

### G10 Governance / 运营

- 没有 `upstream-watch.yml`（weekly release/advisory）。
- 没有 license allowlist 的 CI 策略（`upstream_check.py` 只验证字段，不判断许可证是否允许）。
- 新组件没有 `integrations/<name>.json` manifest/conformance/example。
- 没有成本预算与扫描器运行预算。
**修复：把“新增组件”的 definition of done 写死：manifest + pin + license + conformance + example + docs + rollback/exit。**

## 5. 目标集成架构

### 5.1 四环模型

```text
Ring 0  Core (zero dependency)
  src/change_harness 的纯标准库实现；只依赖自有的 spec/ 契约
  不 import 任何 vendor SDK；不执行网络；不把工具输出当布尔授权

Ring 1  Trusted-path evidence & decision tools (pinned binaries)
  cosign / OPA / in-toto / SLSA mapper / Syft / Grype / OSV / JUnit / CTRF / SARIF parser
  只在 main-controlled runner 或 protected environment 中运行
  产物签名；版本/digest 写入 EvidenceBundle/MergePermit

Ring 2  Untrusted / advisory adapters
  PR-side scanners, review agents, gh-aw, PR-Agent, CodeQL, Semgrep, gitleaks...
  只产生 raw input；无 secrets；无 merge 权限；不直接决定 verdict

Ring 3  Operational backends (post-v0.1)
  GitHub merge queue, ForgePort adapters, TUF, SPIFFE/SPIRE, Rekor/Tessera/Trillian,
  OCI/ORAS, OpenTelemetry, GUAC/Chainloop
  替换后端不改 core；以 port/adapter 隔离
```

### 5.2 Ports 与候选实现

| Port | 作用 | 当前 | 目标/候选 |
|---|---|---|---|
| `PolicyEnginePort` | 风险策略求值 | 自研 `policy.py` | OPA（authority）+ Conftest/Regal（测试/lint）；本地 classifier 仅 shadow |
| `EvidencePort` | 证据签名/验证/解析 | cosign blob；DSSE PAE；JUnit | in-toto Statement v1 + DSSE + Sigstore bundle；JUnit/CTRF；SARIF；SLSA provenance |
| `SupplyChainPort` | SBOM/CVE/VEX/Scorecard | 无 | Syft（CycloneDX）+ OSV/Grype + OpenVEX + Scorecard；只产 evidence |
| `IdentityPort` | 工作负载身份 | GitHub OIDC；seat key/identity | 保持；SPIFFE/SPIRE 后置；Fulcio keyless 已用 |
| `ForgePort` | PR/check/merge | GitHub | GitHub 先行；GitLab/Gerrit post-v0.1 |
| `MergeQueuePort` | 候选树再准入 | 原语 + 预测树 | GitHub `merge_group`；Bors/Zuul/Prow 语义参考 |
| `LedgerPort` | 追加/回放/CAS | git ref + JSONL | Tessera/Trillian/immudb 后置；事件签名优先 |
| `ReviewPort` | reviewer findings | attestation/quorum | SARIF/JSON 入口；PR-Agent/Open Code Review 只作 advisory |
| `TransparencyPort` | inclusion/timestamp | 无（ignore-tlog） | Rekor + timestamp-authority；离线 trusted root |
| `RootTrustPort` | 根/策略新鲜度 | 单文件签名 | TUF-shaped metadata（后置） |

### 5.3 信任边界

- **PR 侧（untrusted）**：可以跑 Semgrep/CodeQL/gitleaks/PR-Agent/gh-aw；没有签名 key、没有 `contents: write`、没有 `pull_request_target`、没有 secrets。
- **main-controlled（trusted）**：checkout base/main 或受控 runner；下载 raw artifact；重新计算 subject；用 cosign/OPA/Syft/OSV 产生可签名的 evidence；签发 permit。
- **merge/ledger（trusted）**：独立 App/identity；消费 permit；检查 candidate/actual tree；写 ledger。
- **禁止**：把 PR job 的测试结果、review 评论、GitHub APPROVE、第三方 check-run 直接当 authority；把 vendor SaaS queue 当 trust root；把 agent framework 的自报 state 当 evidence。

### 5.4 数据格式

| 领域 | 采用 | 备注 |
|---|---|---|
| Attestation | in-toto Statement v1 + DSSE | 自定义 predicate 用版本化 URI |
| Signature | Sigstore bundle v0.3 / cosign | keyless 与 key 模式并存 |
| Provenance | SLSA provenance | build/evidence 映射 |
| Test | JUnit XML + CTRF | JUnit 基线；CTRF 可选 |
| Static analysis | SARIF 2.1.0 | 只读、advisory |
| SBOM | CycloneDX 1.6（SPDX 可选） | Syft/cdxgen 生成 |
| Vuln | OSV schema / Grype JSON | 统一为内部 `VulnerabilityFinding` |
| VEX | OpenVEX | 只接受签名的 VEX |
| Policy | OPA bundle + Rego | bundle digest/version 入 permit |
| Timing | RFC3161 timestamp | 长期证据 |
| Transparency | Rekor entry / inclusion proof | 在线；离线 trusted root |

## 6. 采纳矩阵

### P0 — 现在做（进入 R1+ 的前置）

1. **修 4 处 mutable action tag**：`change-harness-verify.yml` 的 checkout/setup-python/upload-artifact 改为 40-hex SHA；加 `zizmor` + `actionlint` 到 CI/pre-commit。
2. **Gate 自身供应链**：Syft → CycloneDX SBOM；OSV-Scanner/Grype 扫依赖；gitleaks 扫 secret；Scorecard 出 posture；dependency-review-action 在 PR 上做依赖/许可证 diff。
3. **OPA shadow parity**：用 `opa eval` 对 `policies/parity/cases.json` 跑同一批 case，和 `policy.py` 对比；差异即 fail；先在 shadow，后切 authority。
4. **Attestation 互操作**：把 EvidenceBundle 映射到 in-toto Statement + SLSA predicate；引入 Sigstore bundle 验证；对 `--insecure-ignore-tlog` 给出在线/离线两种显式模式。
5. **GitHub native attestation**：对 GitHub Actions 产物使用 `actions/attest-build-provenance`/`actions/attest`，用 `gh attestation verify` 验证；保留 cosign 作为 provider-neutral/离线路径。
6. **注册表补真**：为实际在 gate 中的组件补 active pin（至少 cosign 的 tag commit、OPA 版本/bundle、JUnit/CTRF 格式版本、Syft/OSV/Grype 工具版本）；不再保留“假 pin”。

### P1 — 下一阶段（M1/M2）

- OPA authority（signed bundle + rollback + conformance）；Regal/Conftest。
- Rekor inclusion / timestamp-authority；把 transparency 状态写入 evidence。
- `merge_group` 候选树再准入；queue epoch/batch 绑定；失败重排队列。
- CTRF 解析；SARIF 2.1.0 解析；reviewdog/PR-Agent/Open Code Review 的 advisory 入口。
- OpenVEX/vexctl：只对“已分析、签名”的不可利用性做 suppression。
- Renovate/Dependabot：action/dependency bump 的 pin 重算 + conformance + 证据。
- harden-runner（先 audit，后 enforce）。
- Scorecard 阈值：新上游引入前检查；对自身 weekly 出报告。

### P2 — 后置（post-v0.1）

- TUF-shaped root/policy metadata（root-signing / python-tuf）。
- SPIFFE/SPIRE workload identity。
- Tessera/Trillian/immudb ledger 后端；事件签名。
- GUAC/Chainloop 作为只读 supply-chain graph/evidence index。
- ORT/ScanCode 的许可证合规流水线。
- ORAS/notation 的 OCI 证据存储。
- OpenTelemetry 的 gate/cost 可观测性。
- 可复现构建（Bazel/Nix/reprotest/diffoscope）。
- 多 forge（GitLab/Gerrit）。

### Reject（不要作为 authority）

- Agent orchestration frameworks（LangGraph/AutoGen/CrewAI/MCP 编排层）——只能 propose。
- PR prose、GitHub APPROVE、第三方 check-run、SaaS merge queue——只能是 input。
- Gatekeeper/Kyverno/OpenFGA/Cerbos——K8s/应用授权，不是 source admission。
- 已归档的 `slsa-github-generator` / `slsa-verifier` / `bors-ng`——不要新接入；用维护中的替代。
- AGPL 工具（trufflehog、renovate、secure-repo）放进 gate-critical 路径前必须法务审查；优先 MIT/Apache-2.0 替代（gitleaks、Dependabot）。

## 7. 路线图与验收

| 阶段 | 交付 | 验收证据 |
|---|---|---|
| P0.1 Workflow harden | 4 处 SHA pin；zizmor/actionlint；harden-runner audit | CI 绿；zizmor 0 high；无 mutable `uses:` |
| P0.2 Supply chain | Syft SBOM；OSV/Grype；gitleaks；Scorecard；dependency-review | SBOM artifact；0 new critical；secret 0；Scorecard 报告 |
| P0.3 OPA shadow | `opa eval` + parity corpus；Regal/Conftest | parity 100%；差异 fail；rollback 文档 |
| P0.4 Attestation interop | in-toto/SLSA predicate；Sigstore bundle；在线/离线模式 | cosign/gh attestation 双向验证；tamper 负例 |
| P0.5 Registry truth | 每个 gate 组件 active pin + conformance + license | `make upstream-check` 0 pending；manifest 齐全 |
| P1.1 Merge queue | `merge_group` 再准入；candidate tree 绑定 | stale head/reorder 拒绝；landed tree == candidate |
| P1.2 Review evidence | SARIF/CTRF 入口；advisory 绑定 | 解析/去重/严重度测试；不改变 authority |
| P1.3 Transparency | Rekor/timestamp；permit 记录 | inclusion proof 可离线验证 |
| P2 | TUF/SPIFFE/ledger backends/GUAC | 按需，不阻塞 v0.1 |

## 8. 本轮落地

本轮只做**不改 gate/C0 行为**的部分：

1. 新增本文（审查、landscape、差距、矩阵、路线图）。
2. 更新 `docs/design/research/prior-art.md`：补充 2026-12 的组件矩阵、精确的 “已实现/未实现” 状态、P0/P1/P2 顺序。
3. 新增 `tools/oss_candidates.json`：机器可读候选清单（repo/category/seam/decision/priority/phase/trusted_path/pin_required/license/why/exit）。
4. 新增 `tools/oss_landscape.py`：用 `gh` 拉取 star/license/archived/last push，校验候选清单与许可证策略，输出 Markdown/JSON；支持离线 `--metadata` 快照。
5. 新增 `tests/test_oss_landscape.py`：纯函数/校验/报告测试，不联网。
6. 更新 `tools/README.md`。
7. 新增 `docs/design/research/oss-integration-backlog.md`：OSS-001..OSS-058，含 P0/P1/P2、依赖、验收、C0 标记和责任边界。
8. 在 `docs/plan.json` 增加 `U0`–`U5` 上游节点，分别覆盖注册表/workflow、OPA、SBOM/CVE/VEX、attestation、merge queue、reviewer connectors/gh-aw。
9. 新增 `tools/integration_readiness.py` + `tests/integration/test_integration_readiness.py`：只读检查 mutable action refs，以及每个 P0 候选的 pin/manifest/conformance 缺口。
10. 新增 `integrations/cosign.json`、`integrations/in-toto.json`、`integrations/junit.json`，把已实现的组件正式登记（authority 仍为 none）。

**没有做**（需要 root/C0 或后续 PR）：修改 `.github/workflows/**`、`upstream/pins.yaml`、`root/gates.lock`、签名路径、OPA authority 切换。这些在本文中列为 P0/P1，并给出验收标准。

**2026-12-07 后续推进**：新增只读 `tools/upstream_watch.py`（release/advisory/expiry/stale）；新增 `integrations/open-code-review.json`、`examples/open-code-review/`、`spec/integrations/open-code-review/`（advisory connector）；live watch 发现 cosign 3.1.4 受 4 个 GHSA 影响（patched 3.1.6）。**OSS-001/OSS-002/OSS-003/OSS-007/OSS-020 已应用**：4 个 action 已 SHA pin，cosign 升到 3.1.6，`ci.yml` 新增 actionlint + gitleaks job 和 `--fail-on-workflow` pin guard，新增 weekly `upstream-watch.yml`；OPA shadow `policy.rego` 在 corpus 上 50/50、OPA 单测 9/9、Regal/Conftest 已接、bundle build/sign/verify 工具已就绪，Syft/OSV SBOM+CVE 与 SBOM 许可证策略已接入，zizmor 以 advisory 接入；actionlint/gitleaks/zizmor 已补 pin/manifest/conformance；GitHub attestation 已 flag-gated 接入，Fulcio 走 Sigstore trust root，dependency-review/Grype 转 P2 defer，Scorecard 私有仓库 weekly report、harden-runner audit、CTRF validate/JUnit conversion 已接入，`merge_group` exact-tree workflow 已接入；`root/gates.lock` 已重算；本地 smoke 通过，待 CI canary。

## 9. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 许可证不兼容（AGPL/LGPL/BSL/NOASSERTION） | allowlist + review list；gate-critical 优先 MIT/Apache-2.0；必要时进程隔离/法务审查 |
| 上游归档/停更 | `archived`/`last push` 检查；pin + expiry；fallback/exit；Scorecard |
| 供应链攻击（Action/tool） | SHA/digest pin；zizmor/actionlint；harden-runner；最小权限；SBOM/provenance |
| Scanner 噪音/成本 | 只在风险触发/ nightly/weekly 跑重扫描；只 gate new critical；缓存 SBOM |
| 假阳性/假阴性 | 多扫描器交叉；VEX 需签名和证据；不把单一 scanner 当 authority |
| 声明漂移 | 文档/注册表/实现三方对齐；CI 检查 “文档点名的 gate 组件必须有 pin” |
| 迁移风险（OPA/DSSE/TUF） | shadow → conformance → authority；保留 rollback；旧路径至少一个 release |
| 供应商锁定 | port/adapter；标准格式；记录版本；exit 策略 |
| 成本失控 | 2 分钟预算；扫描器分级；budget/circuit breaker；不跑全矩阵 |

## 附录 A：复现

```bash
# 1) 机器可读候选清单（离线）
python3 tools/oss_landscape.py --candidates tools/oss_candidates.json --metadata /tmp/oss-meta.json

# 2) 实时刷新（需要 gh auth；写快照供离线复现）
python3 tools/oss_landscape.py --candidates tools/oss_candidates.json --write-metadata /tmp/oss-meta.json --out /tmp/oss-report.md

# 3) 只看 JSON
python3 tools/oss_landscape.py --candidates tools/oss_candidates.json --metadata /tmp/oss-meta.json --json

# 4) 现有 gate 检查
make upstream-check
python3 tools/check_docs_integrity.py --root .
python3 -m unittest tests.test_oss_landscape -v
```

## 附录 B：主要来源

- Sigstore/cosign: <https://github.com/sigstore/cosign>
- in-toto: <https://github.com/in-toto/in-toto> / <https://github.com/in-toto/attestation>
- SLSA: <https://github.com/slsa-framework/slsa>
- GitHub artifact attestations: <https://github.com/actions/attest-build-provenance> / <https://github.com/actions/attest>
- OPA: <https://github.com/open-policy-agent/opa> / <https://github.com/open-policy-agent/conftest> / <https://github.com/open-policy-agent/regal>
- Syft/Grype: <https://github.com/anchore/syft> / <https://github.com/anchore/grype>
- OSV: <https://github.com/google/osv-scanner>
- OpenVEX: <https://github.com/openvex/spec> / <https://github.com/openvex/vexctl>
- Scorecard: <https://github.com/ossf/scorecard>
- zizmor/actionlint: <https://github.com/zizmorcore/zizmor> / <https://github.com/rhysd/actionlint>
- gitleaks: <https://github.com/gitleaks/gitleaks>
- GitHub merge queue: <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue>
- TUF: <https://github.com/theupdateframework/python-tuf>
- SPIFFE/SPIRE: <https://github.com/spiffe/spiffe> / <https://github.com/spiffe/spire>
- Rekor: <https://github.com/sigstore/rekor>
- Chainloop: <https://github.com/chainloop-dev/chainloop>
- GUAC: <https://github.com/guacsec/guac>
