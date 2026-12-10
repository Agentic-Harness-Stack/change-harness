# GitHub Agentic Workflows (gh-aw) 集成设计（v2，多角色评审后）

> Target design (Phase 0), not current enforcement. See ADR 0040/0041-0044.


- 状态：**Proposed；多角色评审已完成；Phase 0 scaffold 已实现；等待 ADR + C0/root 批准，未进入 Phase 1**
- 日期：2026-11-25
- 基线：`main 2ecd439`
- 关联：`role-contract.md`、`runtime-contract.md`、`upstream-adoption.md`、`a1-evidence.md`、`c0-and-root.md`、`docs/operations/r1/r1-readiness.md`、`docs/operations/r1/r1-ceremony.md`
- 外部项目：`github/gh-aw`（MIT；研究 commit `8efe395`；已确认存在 security advisory，退役过版本）

## 0. 决策与边界

**Adopt gh-aw as the GitHub agent-execution substrate, not as the admission controller.**

- gh-aw：workflow 编译/lock、engine 执行、read-only agent、sandbox、network allowlist、safe-outputs、detection、MCP/gh-proxy、self-hosted runner。
- change-harness：policy、evidence、attestation、quorum、permit、exact tree、ledger、root、required check、merge authority。
- **gh-aw 的 `merge-pull-request`、GitHub review APPROVE、`create-check-run`、detection 都不能成为 change-harness 的 authority。**
- **签名 key 不能出现在 PR-triggered workflow 中**；gh-aw reviewer 必须 keyless，只产出 artifact。
- 本设计改变 gh-aw 在 `upstream-adoption.md` 中的 post-v0.1/M5 定位、C0 和部署拓扑，因此必须先有 ADR + root/C0 批准；未批准前只允许 **Phase 0 advisory**，且不参与 R1/quorum/merge。

### 0.1 为什么需要 ADR

这不是“引入一个库”，而是：

- 新增长期 GitHub agent execution plane；
- 新增 `.github/workflows/*.md` / `.lock.yml` / actions-lock 的 C0 生命周期；
- 改变 upstream 的 seam/phase；
- 影响 R1 的 reviewer quorum 路径。

ADR：`docs/adr/0008-gh-aw-agent-execution-adoption.md`（Proposed）。

## 1. 多角色评审结论

| 角色 | 投票 | 关键结论 |
|---|---|---|
| Architect | AGREE WITH CHANGES | 两平面正确；签名必须在 main-controlled signer；拆分 port |
| Security / Code Reviewer | BLOCK as written | PR job 持签名 key、签 agent 原始输出、subject 可伪造是 P0 |
| QA Verifier | CONDITIONAL | safe-output schema 接法错误、缺离线 lock/conformance/negative tests |
| Repo Guardian | BLOCK / REQUEST CHANGES | 违反 upstream scope/C0；pin 不完整；缺 ADR |

**综合结论：REQUEST CHANGES。**  
v2 已修正：签名移出 PR workflow、拆分 port、修正 safe-output、signer 派生 subject、补 C0/ADR/pin/negative criteria。未重新评审前，Phase 0 只允许 advisory。

## 2. 目标架构

```text
Kilo / external author
        |
        | PR
        v
[gh-aw reviewer workflow]  PR-triggered, keyless, read-only
  - sandbox/network allowlist
  - structured findings artifact
  - advisory check-run
  - NO signing key, NO PR/merge write
        |
        | artifact (run id, head, claims)
        v
[main-controlled attestation workflow]  workflow_run, OIDC, protected environment
  - checkout base/main only; never PR head
  - download artifact; validate schema
  - derive subject from API/git
  - verify seat registry/key; sign attestation
        |
        v
[change-harness evidence/quorum/permit/ledger]
        |
        v
[change-harness required check + merger]
```

### 2.1 两个平面

| 平面 | 系统 | 职责 |
|---|---|---|
| Agent execution | gh-aw | 运行 agent、sandbox、engine、safe outputs、detection |
| Change admission | change-harness | policy/evidence/attestation/quorum/permit/exact tree/merge/ledger |

### 2.2 明确不做

- 不让 gh-aw merge/create PR/push branch（reviewer workflow）；
- 不让 GitHub review APPROVE 作为 quorum；
- 不让 gh-aw check-run 成为 required check；
- 不让 detection 成为 authority；
- 不让 PR workflow 持有 `REVIEWER_KEY` 或任何 `CHANGE_HARNESS_*` signing key；
- 不让 attestation job checkout/execute PR head；
- 不使用 `pull_request_target`。

## 3. Ports 与契约

### 3.1 拆分 port

```text
AgentPort            # runtime manifest / model claim only
ReviewerWorkflowPort # offline compile/lock verification in trusted CI
AttestationPort      # sign only in trusted signer; verify in change-harness
```

- `AgentPort` 不包含 `compile`/`attest`。
- `ReviewerWorkflowPort` 不运行 agent；只消费 C0 committed lock，校验 digest。
- `AttestationPort` 只在 main-controlled signer 使用；per-seat key 来自 protected environment/KMS/HSM。

### 3.2 Workflow manifest（provider-neutral）

```json
{
  "workflow_id": "doc-harness-reviewer",
  "source_digest": "sha256:...",
  "lock_digest": "sha256:...",
  "engine": {"name": "...", "version": "..."},
  "model_claim": {"value": "...", "source": "provider_signed|gateway_signed|framework_signed|self_reported|unknown", "verified": false},
  "permissions": {"contents": "read"},
  "network_policy_digest": "sha256:...",
  "safe_output_policy_digest": "sha256:...",
  "trigger": "pull_request",
  "provider_ext": {"gh_aw_version": "..."}
}
```

`provider_ext` 是不透明扩展；core 不依赖 gh-aw 内部字段。

## 4. gh-aw reviewer workflow（Phase 0）

源文件路径：`.github/workflows/doc-harness-reviewer.md`（不是 `.github/aw/*.md`）。

```markdown
---
name: doc-harness-reviewer
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
permissions:
  contents: read
  pull-requests: read
  actions: read
strict: true
network:
  allowed: []
tools:
  github:
    mode: gh-proxy
    toolsets: [pull_requests, repos]
    min-integrity: approved
  bash: false
  edit: false
  web-fetch: false
  web-search: false
safe-outputs:
  upload-artifact:
    allowed-paths: ["reports/**"]
    max-uploads: 1
    retention-days: 7
  create-check-run:
    name: gh-aw-review-advisory
    target: triggering
    max: 1
  noop:
    report-as-issue: false
  report-incomplete:
    create-issue: false
  report-missing-tool:
    create-issue: false
  report-missing-data:
    create-issue: false
  report-failure-as-issue: false
---

Review the PR and write `reports/reviewer-output.json` using the schema
`change-harness/gh-aw-reviewer-output/v1`.
Do not approve or merge. Findings are claims, not authority.
```

说明：

- agent job 无 secrets、无写权限；
- `upload-artifact` 只上传报告，不签名；
- `create-check-run` 仅 advisory，名称不得使用 `change-harness/verdict`；
- `target: triggering` / `max: 1` 显式；
- 关闭 report-* 自动 issue 写；
- 不配置 `merge-pull-request`/`create-pull-request`/`push-to-pull-request-branch`；
- GitHub review 若启用，只允许 `COMMENT`/`REQUEST_CHANGES`。

## 5. Reviewer output schema（claim）

`spec/runtime/schemas/gh-aw-reviewer-output.schema.json`：

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["schema", "recommendation", "findings", "authorizes_merge"],
  "properties": {
    "schema": {"const": "change-harness/gh-aw-reviewer-output/v1"},
    "recommendation": {"enum": ["NO_FINDINGS", "REQUEST_CHANGES", "NOOP"]},
    "findings": {
      "type": "array",
      "maxItems": 500,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["severity", "file", "line", "message"],
        "properties": {
          "severity": {"enum": ["error", "warning", "info"]},
          "file": {"type": "string"},
          "line": {"type": "integer", "minimum": 0},
          "rule_id": {"type": "string"},
          "message": {"type": "string", "maxLength": 4000},
          "fingerprint": {"type": "string"}
        }
      }
    },
    "subject_claim": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "repo": {"type": "string"},
        "pr_number": {"type": "integer"},
        "base_sha": {"type": "string"},
        "head_sha": {"type": "string"},
        "tree_sha": {"type": "string"}
      }
    },
    "authorizes_merge": {"const": false}
  }
}
```

- agent 输出是 **claim**，不是 evidence；
- subject 由 signer 从 event/API/git 派生，agent 的 `subject_claim` 只用于 mismatch 检测；
- `findings_digest` 由 signer 计算；
- `recommendation` 不是 merge authority；`REQUEST_CHANGES`/`NOOP` 不能变成 APPROVE；
- 不允许 `evidence_digest`/`verdict: APPROVE`/prose-only authority。

## 6. Main-controlled attestation

新 workflow：`.github/workflows/gh-aw-attest.yml`

```yaml
on:
  workflow_run:
    workflows: ["doc-harness-reviewer"]
    types: [completed]
permissions:
  actions: read
  contents: read
  id-token: write
jobs:
  attest:
    if: github.event.workflow_run.event == 'pull_request' && github.event.workflow_run.conclusion == 'success'
    runs-on: ubuntu-latest
    environment: admission
    steps:
      - uses: actions/checkout@<40-hex>
        with:
          ref: ${{ github.event.repository.default_branch }}
          persist-credentials: false
      - run: <pinned change-harness install>
      - run: change-harness gh-aw-attest --run-id ... --artifact ...
```

要求：

- **不 checkout PR head，不执行 PR code**；
- signer 从 `workflow_run` + API 派生 repo/PR/base/head/tree；
- 下载 gh-aw artifact，按 schema 校验；
- 从 root-signed seat registry 取 seat/principal/vendor/model/framework/context；
- 校验 workflow lock digest、run id/attempt、event、head/tree；
- 计算 findings digest；
- 使用 protected environment/KMS/HSM/external signer；key 命名 `CHANGE_HARNESS_*`；
- 生成 signed attestation artifact；
- 不 merge、不 write PR、不 approve；
- 同一 `(seat, subject, run_id)` 只允许一个 attestation；nonce/expiry/CAS。

### 6.1 数据绑定

Signed attestation 必须包含：

- repo, pr_number, change_id, base_sha, head_sha, tree_sha；
- policy_digest, workflow_digest, lock_digest, seat_registry_digest；
- run_id, run_attempt, workflow_ref, event_name；
- seat, principal, vendor, framework, model_claim/provenance；
- recommendation, findings_digest, detection_disposition；
- issued_at, expires_at, nonce, authority_set_hash（quorum 时）；
- `authorizes_merge: false`。

## 7. 安全模型

### 7.1 Trust boundary

| 层 | 可信度 | 说明 |
|---|---|---|
| PR code | untrusted | 不进入 signer |
| gh-aw reviewer | untrusted execution | read-only, no secrets |
| artifact | untrusted | signer 必须校验 schema/subject |
| attestation signer | trusted | main-controlled, protected env/KMS |
| change-harness gate | trusted | policy/quorum/permit/merge |
| root | constitutional | offline |

### 7.2 必须控制

- agent job `contents: read`，无 write；
- no secrets in agent/post-steps；
- no `pull_request_target`；
- no PR checkout in signer；
- no `merge-pull-request`/`create-pull-request`/push branch/APPROVE；
- compiled lock scanner rejects forbidden handlers and writes；
- `create-check-run` 名称 `gh-aw-review-advisory`，不进 ruleset；
- required check 绑定 change-harness App ID；
- network allowlist 最小；
- sanitized event text；
- detection 只作为 gate input（可 veto，不授权）；
- engine/model pin；禁用隐式 routing/substitution；
- model provenance unknown → advisory，不计入 quorum；
- gh-aw 安全版本/ advisory / SBOM / license。

### 7.3 Fork / 外部作者

- 只支持同仓库分支；fork PR 不进入 signer（无 secrets），除非另有 keyless artifact bridge + main signer。
- 不使用 `pull_request_target`。
- 在 consumer policy 中明确作者范围。

## 8. Quorum 与 required check

- quorum = N 个独立 workflow run/seat，每个有自己的 attestation；
- R1 = 1 个独立 reviewer；
- change-harness 跨 run 编排 quorum；
- required check 是独立的 `change-harness/verdict`（App-owned），不是 gh-aw check-run；
- gh-aw detection/check-run/comment 只作 UX/信号。

## 9. Upstream、pin、C0

### 9.1 Upstream pin（ADR 批准后才 active）

```yaml
- id: gh-aw
  repo: github/gh-aw
  seam: agent-execution
  kind: binary
  channel: canary          # production only after ADR+conformance+canary
  status: active
  version: "<fixed, >= 0.85.4 and not in blocked range>"
  ref: "v<fixed>"
  commit: "<40-hex>"
  digest: "sha256:<64-hex>"
  license: "MIT"
  owner: "seat:integrator"
  last_verified: "2026-11-25"
  expires: "2026-12-25"
  sbom: "upstream/sbom/gh-aw.json"
  compatibility_key: "gh_aw"
  conformance: "tests/upstream/gh_aw"
  fallback: "previous pinned gh-aw (N-1) rollback drill"
  exit: "review/reviewers.py adapter preserving attestation schema"
```

- 不 vendor Go 源码、不 fork；
- 不用 `gh extension install github/gh-aw` 当 pin；用 release binary/digest；
- `gh aw version` 断言 >= 0.85.4 且不在 blocked range；
- 监控 GHSA/安全公告；24h/72h；
- MIT attribution / SBOM / license check；
- `gh aw upgrade` 是 C0/root 操作。

### 9.2 C0

以下全部 C0：

- `.github/workflows/*.md`（gh-aw 源）
- `.github/workflows/*.lock.yml`
- `.github/aw/**`（若使用 shared imports）
- `.github/aw/actions-lock.json`
- `upstream/pins.yaml` / compatibility / SBOM
- `docs/adr/0008-*`
- 任何 workflow 权限/trigger/secret 变更

## 10. Compile / lock / conformance

- 离线：`gh aw compile --strict --validate` + `git diff --exit-code`（或 `gh aw list --json` 检查 compiled）；
- 记录 `source_sha256`、`lock_sha256`、gh-aw version/commit、actions-lock digest；
- 离线 fixtures：source + expected lock + provenance；缺 fixture fail closed；
- 静态检查拒绝：
  - `merge-pull-request`
  - `create-pull-request` / `push-to-pull-request-branch`
  - `submit-pull-request-review` with APPROVE
  - `pull_request_target`
  - `contents: write` / `pull-requests: write` / `issues: write` / `actions: write` in agent job
  - secrets in agent job
  - missing target/max
  - broad network
- ECS：`runs-on` + `runs-on-slim`；ARC DinD/EC2 Docker；Fargate 不支持 systemd/Docker socket；Cloud Hypervisor 不自托管；非 root、`$RUNNER_TEMP`、egress firewall 或 fail closed；signer 不在 ECS。

## 11. 落地阶段

### Phase 0（允许，advisory only）

- gh-aw reviewer workflow source + lock；
- keyless artifact + advisory check；
- 不接 attestation/quorum/merge；
- 验证：schema、lock drift、no-write scanner、findings 质量、延迟/成本。

### Phase 1（ADR 后）

- main-controlled signer；
- signed attestation；
- change-harness shadow evidence；不 enforce。

### Phase 2（R1 shadow）

- Kilo author + 1 independent gh-aw reviewer；
- 5-10 R1 PR；seeded defects；no merge authority；
- negative cases 全 fail closed。

### Phase 3（R1 enforce）

- required check；
- quorum/permit/ledger；
- gh-aw 仍不 merge；
- 只有 R1 readiness 全部通过才开放。

### Phase 0 implementation status（2026-11-25）

- 设计/ADR：`docs/design/hosts/gh-aw-integration.md`、`docs/adr/0008-gh-aw-agent-execution-adoption.md`（Proposed）
- Claim adapter：`951c4e2`，`src/change_harness/gh_aw.py`，52 tests
- Signer template：`e879aa0`，`examples/gh-aw/gh-aw-attest.yml`、`scripts/ops/gh_aw/attest.py`，74 tests
- Conformance：`9fddc60`，`spec/integrations/gh-aw/reviewer/`，7 tests
- ECS guidance：`4edcc7c`，`docs/operations/pilots/gh-aw-ecs.md`，13 tests
- Phase 0 integration：visible **1195 tests OK**；静态 checker `ok:true`
- 仍无：签名 authority、quorum、permit、merge、R1 enforce、pinned active upstream
- 多角色结论仍为 **REQUEST CHANGES/conditional**；Phase 0 只 advisory

## 12. 验收与 negative tests

- [ ] lock drift/missing/orphan/tamper fail；
- [ ] forbidden handler/permission scanner fail；
- [ ] agent job no secrets/no write；
- [ ] signer no PR checkout；subject mismatch fail；
- [ ] unsigned/wrong key/wrong seat/self-review/stale/tampered/replay fail；
- [ ] model substitution/unknown provenance not quorum；
- [ ] detection warning blocks or is explicit gate input；
- [ ] gh-aw check-run not required；
- [ ] no merge/PR write；
- [ ] fork path fail closed；
- [ ] ECS no keys/root；firewall active or fail closed；
- [ ] R1 shadow zero false-negative on seeded security defects; cost/latency ceiling.

## 13. 风险与开放问题

1. gh-aw experimental + security advisory；pin safe release。
2. safe-output custom job raw output；signer 必须自校验。
3. Kilo 非 gh-aw engine；author external。
4. 模型/供应商独立性仍由 change-harness 保证。
5. GitHub-only；ForgePort 保留。
6. generated lock C0；compile root approval。
7. detection 非 authority。
8. cost/token 预算。
9. `review/reviewers.py` 与 gh-aw adapter 只能一个 canonical authority；fallback 需 conformance。
10. R1 仍受 `r1-readiness` blockers 限制；本设计不是恢复 R1 的捷径。
