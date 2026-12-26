# Change Harness 开源第三方组件引入设计

> Target design, not current enforcement. The target sections supersede the earlier current-state framing; see ADR 0040/0041-0045.


- 状态：Machine-validated；`upstream/upstream_check.py` 在 CI 中校验 pins（schema、status 字段、digest、license、owner、expiry、fallback），`spec/upstream/schema.json` 是契约
- 版本：0.2（在读完既有 design docs 后修订）
- 日期：2026-11-23
- 基线：`main` `b0df281`；工作区 `0523cc3`
- 目标读者：integrator、实现 agent、QA/verifier agent、root

> **本文的定位**：不是另起一套架构，而是在既有 RFC、role contract、runtime contract、verification profile、signature/ledger/permit/root 设计之上，补“第三方组件如何被引入、固定版本、验证、升级、回滚”的可执行方案。
>
> **不可动摇的目标**：human out of the loop；agent 之间协同；尽量少的人工参与；root 只保留宪法级权力。上游维护也必须由 agent 在 quorum/grant 下完成，而不是 per-PR 人工审批。

---

## 0. 设计依据（已阅读）

本文显式对齐以下文档：

| 文档 | 对本文的约束 |
|---|---|
| `docs/rfc/0001-change-harness.md` §12-§15 | upstream 列表、stable seam、version channels、upstream watch、24h/72h、30 天 upstream-first、cost、C0/trust model |
| `docs/design/authority/c0-and-root.md` | `upstream/pins.yaml` 与 `root/gates.lock` 属于 C0；root approval；revocations；forge lock/drift 为目标；freeze；1-of-1 风险 |
| `docs/design/admission/c0-standing-grants.md` | R0-preview / R1–R3 风险层；R3 standing grant；C0 所有 scope per-change root + 两个 C0-scoped seats；C0 grant 被拒绝 |
| `docs/design/admission/role-contract.md` | R0-preview/R1/R2/R3/C0 的 reviewer routing；R2+ target author/operator exclusion；R3 candidate binding；secrets P0 |
| `docs/design/architecture/runtime-contract.md` | evidence 必须由 main-controlled runner 生成，不能信任 PR job |
| `docs/design/verification/verification-profile.md` | verify/merge/daily/weekly 四种 cadence；profile 是 adopter-owned contract |
| `docs/design/history/signature-choice.md` | A1：cosign + root-held key；A2 keyless 后置 |
| `docs/design/history/a1-evidence.md` | 当前 cosign blob、`--insecure-ignore-tlog`；independent report signature/JUnit/merge queue 仍是 remaining |
| `docs/design/permits/permit-signing.md` | evidence/permit 分离 key；detached signature；authority/epoch/ledger_seq 仍是 placeholder |
| `docs/design/permits/ledger.md` | persistent merge ledger branch；`CONSUMED` pre-merge receipt 仍是 remaining |
| `docs/design/permits/merger-identity.md` | adjudicator 与 merger 分离；merge preconditions；report/ledger residual |
| `docs/operations/root/root-ceremony.md` | freeze token 不依赖 offline key；rotation 是 C0；1-of-1 |
| `docs/reviews/archive/0001-findings.md` §11 | v0.1 只保留实际使用的 upstream；single tested tuple；recorded fixtures；drop experimental channel |
| `docs/roadmap.md` | M5 才是 upstream absorption；M4 是 agent seats；M6 release |
| `docs/plan.json` | 目前没有 upstream 节点；H1 exit 未包含 upstream |
| `upstream/pins.yaml` | 当前全部 pending；`github-merge-queue` 是假 pin |
| `docs/status.md` / `README.md` | 当前是 R0-only containment / preview；L5 all-risk 是目标，不是已实现 |

**本文不修改这些既有决策**；若需要改（例如把 upstream 从 C0 降级），必须走 C0/root + ADR。

---

## 1. 结论

1. 现有设计**有原则**，但 upstream absorption 仍是 wishlist：
   - `upstream/pins.yaml` 全部 pending；
   - 没有 compatibility/conformance/SBOM/license；
   - 没有 adapter/ports；
   - `upstream/**` 是 C0，agent 没有可执行的维护路径；
   - roadmap 把 upstream 放在 M5，plan 没有节点。

2. 正确做法不是“看到好轮子就加依赖”，而是：
   - 先 registry（pin/digest/license/owner/expiry/exit）；
   - 再 seam（ports/adapters，不把 vendor 调用写进 core）；
   - 再 conformance（recorded fixtures + 有限 canary）；
   - 再 gate（trusted path 才能影响 verdict）；
   - 最后才是 agent 维护（standing grant + quorum）。

3. v0.1 不应扩大 upstream 范围：
   - 只保留实际使用的 upstream；
   - single tested tuple；
   - recorded fixtures 为默认；
   - live canary 只用于 cosign 和 GitHub API version header；
   - 不启用 experimental channel。

4. R0-only 是 containment，不是终态。上游引入必须服务“恢复 R1-R3 + reviewer quorum”的路径，不能成为绕过 gate 的理由。

---

## 2. 既有设计对上游引入的硬约束

### 2.1 C0 约束

`docs/design/authority/c0-and-root.md:18` 明确把以下项列为 C0：

- `upstream/pins.yaml`
- `root/gates.lock`
- gate/verifier/permit/evidence code
- `spec/**` 中 permit/evidence/policy schema
- `.github/workflows/**`、`.github/actions/**`
- agent definitions/permission manifests
- build/test config（`pyproject.toml`、lockfiles、`conftest.py`、pytest plugins）
- signing/verification code 和 key references

因此：

- **不能把 `upstream/pins.yaml` 整体降级为 R2/R3**；这本身是 C0 变更。
- 常规 upstream bump 是 C0：走 **per-change root + 两个 C0-scoped seats**，不是 C0 standing grant；只有 R3 才使用 root-signed standing grant。
- gate-critical upstream（cosign/OPA/in-toto/merge queue/verifier）仍是 C0-critical：per-change root 或由 root 明确签发的窄 grant。
- 如果未来要把“非 gate 工具”拆到单独 registry，必须先通过 C0/root 修改 C0 集和 policy；不能在本设计中默认发生。

### 2.2 Role contract 约束

`docs/design/admission/role-contract.md` 的 Risk routing 定义了 reviewer-only routing：

| Risk | Reviewers | Additional authority |
|---|---|---|
| R0 | 0 | verifier + adjudicator + merger |
| R1 | 1 registered reviewer + hidden/verification | verifier + adjudicator + merger |
| R2 | 2 reviewer seats (independence claimed; verified only with supporting evidence) | verifier + adjudicator + merger |
| R3 | 2 reviewer seats: owner/domain + independent/security | root-signed R3 standing grant; otherwise per-change root or block |
| C0 (all scopes) | `single-owner`: owner root approval; `multi-custodian`: 2 C0-scoped reviewer seats (target) | profile-selected approval; `multi-custodian` per-change root + two seat proofs; **no C0 standing grant** |

`role-contract.md` 的 base contract 只检查 distinct claimed principal/seat；vendor/model family/framework/context 的差异按 provenance 计入；credential/trust domain 不是当前 `Attestation` 字段，不能声称已验证。author 的身份/框架/model/context 不是 admission 输入，self-review 不在 base contract 范围内（ADR 0009）。`role-contract.md` 还指出一个 blocking P0：**repo-scoped Actions secrets 必须移到 protected environment 或 external signer，才能让 untrusted collaborators/agents 安全运行 PR workflows**。

这与本文直接相关：

- agent adapter/upstream bump 不能把 untrusted PR code 放进带 secrets 的 job；
- upstream 维护的 quorum 必须按 role contract 的 routing，不得自创“两个 agent 就够”；
- model family 的可获得性问题见 §9.3，不能假装一定拿得到。

> R3 的 root authority 采用 root-signed standing grant；C0-C/C0-S 都使用 per-change root + 两个 C0-scoped seats，C0 grant 被拒绝。R1 只承诺 1 个 registered reviewer + hidden/verification，不承诺强 pairwise independence；author/self-review 不在 admission 范围内（ADR 0009）。

### 2.3 Runtime/evidence 约束

`docs/design/architecture/runtime-contract.md:5-22` 要求：

- evidence 由 main-controlled runner 生成；
- runtime job 必须 keyless；
- 不能信任 PR job 的测试结果；
- 当前 runtime evidence 还没接入 signed bundle（`:24-30`）。

因此：

- upstream 的 evidence producer（JUnit/SARIF/DSSE）应放在 main-controlled runner 或独立 attest job；
- PR-side adapter 只能产生 raw input，不能直接决定 verdict；
- `EvidencePort` 必须支持 raw/claimed/verified 三态（`raw` 未签名、`claimed` 有签名但无 functionary、`verified` 通过 functionary/freshness/binding），不能把 self-reported 当 trusted。

### 2.4 Verification profile 约束

`docs/design/verification/verification-profile.md:3-12` 定义：

- `verify`：快速 PR feedback；
- `merge`：candidate-tree / merge-queue verification；
- `daily`：drift/matrix/trend；
- `weekly`：soak/non-functional/supply-chain/recovery。

上游检查应映射到 profile：

| 检查 | cadence |
|---|---|
| pin schema/pending/digest/license | `verify` |
| adapter conformance（recorded fixtures） | `merge` |
| compatibility tuple / canary | `daily` |
| advisory/SBOM/deprecation/restore | `weekly` |

不要另起一套 ad hoc workflow；把它接入 profile。

### 2.5 Signature/permit/ledger 约束

- `docs/design/history/a1-evidence.md:7-31`：A1 是 cosign blob + `--insecure-ignore-tlog=true`；DSSE/in-toto 是 A2/后续，不是当前已实现。
- `docs/design/history/signature-choice.md:26-36`：推荐 A（cosign + root key，in-toto/DSSE envelope），但 `:38-41` 明确不能在未验证时声称 verified。
- `docs/design/permits/permit-signing.md:5-14,61-66`：evidence/permit 分离 key；detached signature；authority_set_hash/revocation_digest/gate_digest/epoch/ledger_seq 仍是 placeholder。
- `docs/design/permits/ledger.md:3-22`：ledger 是 persistent merge branch + JSONL；pre-merge `CONSUMED` receipt 仍是 remaining；branch protection 必需。

因此本文的 upstream 设计：

- 不要求 v0.1 立刻切 DSSE；A1 继续，DSSE 作为 A2/C0 决策；
- 不把 permit placeholder 当真实授权字段；
- 不把 local ledger 和 persistent merge ledger 混名；
- 所有 upstream 版本要记录进 EvidenceBundle/MergePermit（`docs/rfc:409`）。

### 2.6 Roadmap/plan 约束

- `docs/roadmap.md:51-58`：M5 才是 upstream absorption（pins/compatibility、gh-aw、PR-Agent、fixtures、watch）。
- `docs/roadmap.md:39-52`：M4 才是 AgentPort/seats/attestations。
- `docs/plan.json` 没有 upstream 节点；H1 exit 也没有 upstream。

本文建议：

- 把 **Phase 0（registry/pins/CI/SBOM）** 提前为 M0.5/前置工作，因为它不引入新轮子，只是把现有依赖变成可审计的；
- 实际 adapter 仍按 M4/M5；
- 在 `docs/plan.json` 增加 upstream 节点，避免“roadmap 有、plan 没有”。

### 2.7 v0.1 的 upstream 范围

`docs/reviews/archive/0001-findings.md:170-172` 明确：

- compatibility.json 在 v0.1 是 **single tested tuple**，不是组合矩阵；
- recorded fixtures 是默认；live canary 只用于 cosign 和 GitHub API version header；
- **drop unused upstreams 和 experimental channel**。

因此本文的 v0.1 active subset 只能是：

- cosign（已用）；
- GitHub API version header / check-run（已用）；
- OPA（roadmap M1/M2 的声明目标；当前 custom classifier 是 shadow）；
- in-toto/DSSE（roadmap M2 目标；A1 是过渡）；
- 其他（gh-aw、PR-Agent、GitLab/Gerrit、Tessera/Rekor、agent adapters）按 M4/M5/post-v0.1，不进入 v0.1 gate。

---

## 3. 当前状态与差距

| 能力 | 当前 | 差距 |
|---|---|---|
| Upstream registry | `upstream/pins.yaml` 有 5 个条目，全部 pending；merge queue 是假 pin | 无 digest/license/SBOM/owner/expiry/fallback/exit；CI 不校验 |
| Compatibility | 无 `upstream/compatibility.json` | 无法回答哪些组合被测过 |
| Conformance | 无 adapter contract tests | 无法验证行为兼容 |
| Ports/adapters | `ForgePort` primitive（role contract）；无 PolicyEnginePort/EvidencePort/MergeQueuePort/LedgerPort 完整实现 | 换 vendor 要改 core |
| Policy engine | 自研 `policy.py:57-82` shadow classifier | RFC/roadmap 声明 OPA；实现/claim 漂移 |
| Evidence format | cosign blob（A1） | in-toto/DSSE 只在设计/roadmap，未实现 |
| Merge queue | `merge_group` exact-tree workflow；serial merge + actual tree check | 已有 candidate-tree re-gate 与 conflict/stale fail-closed；仍缺 auto-revert 和 ruleset required-check 配置 |
| Ledger | persistent merge branch + local permit ledger | pre-merge `CONSUMED` receipt、签名、链验证仍缺 |
| Agent seats | `root/authority.yaml` 配置 + `grants.py` parser | 未接线 attestation/quorum；model family 获取不可靠 |
| Supply chain | cosign checksum；Actions SHA | 无 SBOM/license/dependency review；Python/Node/OPA/runner 未 pin |
| Agent maintenance | upstream 是 C0；C0 per-change approval 未接线 | 常规 bump 需要 root + 两个 C0-scoped seats；没有 C0 standing grant，复杂度和少人工目标有冲突 |
| v0.1 scope | R0-only；upstream 全 pending | 不能把上游引入当成恢复 R1-R3 的捷径 |

---

## 4. 设计原则

1. **Registry before dependency**
   - 没有 pin/digest/license/owner/expiry/conformance/fallback/exit 的组件不进入 production。

2. **Seam before integration**
   - core 不 import vendor SDK；只通过 ports/adapters。
   - 依赖稳定协议（DSSE/JUnit/SARIF/OPA bundle/GitHub API version），不依赖 prompt/compiler/lockfile 内部。

3. **Trusted path vs untrusted path**
   - trusted path（带密钥的 verify/merge）：只运行 main-controlled、pinned、conformance 通过的组件；
   - untrusted path（PR-side）：无密钥、无 token-request、只能产生 raw input。

4. **Pin, don't float**
   - commit/digest/checksum；GitHub Actions SHA；容器 image digest；Python/Node lockfile。

5. **v0.1 narrow, post-v0.1 broad**
   - v0.1 single tuple + recorded fixtures + cosign/GitHub API canary；
   - 不启用 experimental channel；
   - 其他轮子按 roadmap M4/M5/post-v0.1 引入。

6. **Agent-maintained, root-constitutional**
   - `upstream/pins.yaml` 保持 C0；常规 bump 走 per-change root + 两个 C0-scoped seats；standing grant 只覆盖 R3，不能覆盖 C0；
   - gate-critical 走 C0-critical/per-change root；
   - 不增加 per-PR human review。

7. **No fork by default**
   - upstream-first 30 天；下游 patch 必须有 removal/exit。

8. **No claim without implementation**
   - 文档不能声称 OPA/in-toto/DSSE/merge queue 已实现；
   - 当前 A1/cosign blob 就是 A1，不是 in-toto。

---

## 5. v0.1 Upstream Scope（active subset）

| 组件 | 角色 | 当前 | v0.1 决策 |
|---|---|---|---|
| cosign | evidence/permit/report blob 签名 | 已用；pinned version/checksum | keep；pin in `pins.yaml`；补 report key/rotation |
| GitHub API/check-run | verdict/merge | 已用 | keep；pin `X-GitHub-Api-Version` |
| GitHub merge queue | candidate-tree re-gate | 未用；README 说 post-v0.1 | **post-v0.1**；v0.1 用 serial merge + actual tree check；不能声称 exact-tree 已完成 |
| OPA/Conftest | deterministic policy | 自研 classifier shadow | **M1/M2 目标**；pin bundle/version/conformance；在迁移前明确 shadow |
| in-toto/DSSE | evidence envelope | A1 cosign blob | **M2 目标**；A1 继续；DSSE 需要 C0 决策和新 predicate |
| JUnit/SARIF | structured test/review evidence | JUnit partial；SARIF none | 先 JUnit，SARIF 在 review tools 接入时 |
| gh-aw | safe-output authorization | pending；无 adapter | **post-v0.1/M5**；只接 safe-outputs/decision_evidence，不接 compiler internals |
| PR-Agent/CodeRabbit/Greptile | review findings | 无 | **M5**；只接 JSON/SARIF，不接 prose |
| Tessera/Rekor | receipt/inclusion proof | 无 | **post-v0.1**；先 git ref/Postgres |
| GitLab/Gerrit | forge adapter | 无 | **post-v0.1**；ForgePort 之后 |
| Agent frameworks | seat adapters | config only | **M4**；AgentPort + attestation；不能进 trusted path |

---

## 6. Target Architecture

```text
[Agent seats]
  Kilo / Workbuddy / Qwen / Doubao / OpenClaw / Codex / Claude / OpenHands
        |
        v
[AgentPort] -> RuntimeManifest / signed Attestation
        |
        v
[ChangeContract] -> [EvidenceBundle] -> [PolicyDecision] -> [MergePermit] -> [Merge] -> [Receipt]
        |                  |                    |                  |             |
        |                  |                    |                  |             +--> [MergeQueuePort] (post-v0.1)
        |                  |                    |                  +----------------> [ForgePort]
        |                  |                    +-----------------------------------> [PolicyEnginePort]
        |                  +------------------------------------------------------> [EvidencePort]
        +-------------------------------------------------------------------------> [LedgerPort]

[UpstreamRegistry]
  pins / compatibility / SBOM / conformance / owner / expiry / fallback / exit
        |
        +--> verify: pin/check
        +--> merge: adapter conformance
        +--> daily: compatibility/canary
        +--> weekly: advisory/SBOM/deprecation/restore
```

### 6.1 Ports（最小集）

| Port | 作用 | v0.1 |
|---|---|---|
| `PolicyEnginePort` | OPA/Conftest 或自研 shadow 的稳定接口 | 先接 OPA 目标；当前 custom classifier 不可作为最终 authority |
| `EvidencePort` | cosign/DSSE/JUnit/SARIF 的验证/解析 | cosign + JUnit；DSSE 后置 |
| `ForgePort` | GitHub/GitLab/Gerrit 的 PR/check/merge | GitHub；其他 post-v0.1 |
| `MergeQueuePort` | `merge_group`/candidate tree | exact-tree workflow added; required-check optional; v0.1 fallback serial + actual tree |
| `LedgerPort` | CAS append/replay/chain/export | persistent branch; Postgres/Tessera later |
| `AgentPort` | RuntimeManifest/attestation/model_claim | M4 |
| `Clock`/`BudgetPort` | 测试性与成本 | v0.1 简单实现 |

### 6.2 数据契约要点

- `ChangeContract`：repo/base/head/tree/patch/change_id/risk claim；risk 由 gate 计算，contract 不能降级。
- `EvidenceBundle`：subject/policy/tests/attestations/OIDC/upstream versions；必须记录每个 upstream 版本（`docs/rfc:409`）。
- `PolicyDecision`：allow/deny/escalate + risk + policy_digest + grant/quorum。
- `MergePermit`：permit_id/subject/candidate（result）tree/expires/nonce/evidence/policy/grant digests；ADR 0045 要求绑定 landing object，`result_tree` 是 candidate/result tree，不是 PR head；placeholder 字段在 production 前必须真实。
- `Receipt`：actual landed_tree/merge_commit/ledger_seq/signatures。
- `RuntimeManifest`：seat/principal/vendor/framework/runtime_image_digest/model_claim/context_digest。
- `UpstreamPin`：见 §7。

---

## 7. Upstream Registry 与 Conformance

### 7.1 `upstream/pins.yaml` 目标字段

```yaml
version: 1
updated_at: "2026-11-23"
policy: >
  production pins require ref/commit/digest/owner/last_verified/expires/license/conformance;
  pending fails CI; gate-critical bumps are C0-critical.
upstreams:
  - id: sigstore-cosign
    repo: sigstore/cosign
    seam: dsse-bundle-verification
    category: binary
    trusted_path: true
    channel: production        # v0.1: production | canary only
    status: active             # active | pending | deprecated
    version: "3.1.6"
    ref: "v3.1.6"
    commit: "252f10a80ba871152a12e5ee324ad1e02c85d079"
    digest: "sha256:318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6"
    license: "Apache-2.0"
    sbom: "upstream/sbom/cosign.json"
    owner: "seat:verifier"
    last_verified: "2026-12-07"
    expires: "2027-02-05"
    conformance: "tests/upstream/cosign"
    compatibility: "upstream/compatibility.json#cosign"
    fallback: "previous pinned cosign"
    exit: "DS sigstore verifier / other DSSE verifier"
```

规则：

- `channel: production` 不允许 `status: pending`；
- v0.1 只允许 `production`/`canary`；experimental 按 `0001-findings:172` 后置；
- `trusted_path: true` 必须有 artifact digest、SBOM、conformance、canary；
- 缺 `commit/digest/license/owner/expiry/conformance/fallback` 直接 fail；
- every EvidenceBundle/MergePermit 记录 actual upstream versions（`docs/rfc:409`）。

### 7.2 `upstream/compatibility.json`

v0.1 只需 **single tested tuple**（`0001-findings:170`）：

```json
{
  "v0.1": {
    "change_harness": "0.1.x",
    "cosign": "3.1.6",
    "opa": "not-yet-in-gate",
    "in_toto": "not-yet-in-gate",
    "github_api": "2022-11-28",
    "runner": "ubuntu-24.04",
    "python": "3.12"
  }
}
```

post-v0.1 再扩展为矩阵。不要现在就做组合爆炸。

### 7.3 Conformance（v0.1 务实版）

| Seam | v0.1 test |
|---|---|
| cosign/EvidencePort | sign/verify/tamper/wrong key/expired；recorded fixtures |
| GitHub API/ForgePort | base/head/check app id/merge preconditions；recorded fixtures |
| PolicyEnginePort | OPA bundle eval（迁移后）或 shadow classifier fixture；unknown → deny |
| LedgerPort | CAS/replay/crash/concurrent；local + branch |
| AgentPort | 不在 v0.1 gate；M4 做 RuntimeManifest/attestation |

`docs/reviews/archive/0001-findings.md:171`：recorded fixtures 默认；live canary 只用于 cosign 和 GitHub API version header。不要为每个组件做 live canary。

### 7.4 CI/Profile 接入

| 检查 | cadence |
|---|---|
| `upstream-check`（schema/pending/digest/license/owner/expiry） | `verify` |
| adapter conformance | `merge` |
| compatibility/canary | `daily` |
| advisory/SBOM/deprecation/restore | `weekly` |

新增 Make targets：

```text
make upstream-check
make upstream-conformance
make upstream-sbom
```

`ci.yml` 运行 `upstream-check` + `upstream-conformance` + `upstream-sbom`。

### 7.5 Trusted path pin

- `root/gates.lock` 目前只 pin `verify.py`；扩展为全部 gate scripts/workflows，或 pin verifier container digest（推荐）。
- delete/check dangling `public-key`；`gate.commit` 与 HEAD 比较。
- trusted-path 组件变更必须更新 pin，否则 C0-critical fail。

---

## 8. 版本通道与升级策略

| 通道 | v0.1 | 规则 |
|---|---|---|
| production | 允许 | pinned commit/digest/checksum；conformance；SBOM；fallback |
| canary | 允许（仅 cosign/GitHub API） | daily/weekly shadow；失败开 task；不直接 gate |
| experimental | **不启用** | post-v0.1；按 `0001-findings:172` 删除 |

策略（对齐 RFC §12）：

- gate-critical bump **never auto-merge**（`docs/rfc:417`）；走 per-change root + 两个 C0-scoped seats。
- security advisory：24h 评估，72h mitigate（`docs/rfc:418`）。
- breaking change：一个 release 内修复（`docs/rfc:419`）。
- upstream-first：下游 patch 30 天后必须 upstream 或移除（`docs/rfc:421`）。
- 每个 pin 有 previous known-good + rollback。
- freezes/rotation 按 `root-ceremony.md:49-54`。

---

## 9. Agent 维护、C0 与独立性

### 9.1 权限分层

| 变更 | 授权 |
|---|---|
| `upstream/pins.yaml`、`root/gates.lock` | **C0**；per-change root + 两个 C0-scoped seats；无 C0 standing grant |
| cosign/OPA/in-toto/merge queue/verifier | **C0-critical**；per-change root + 两个 C0-scoped seats |
| adapter code（非 gate） | 按 risk；R1/R2 需 role-contract 的 reviewer routing |
| docs/status/plan/reviews | truth docs；reviewer quorum + signed attestation；宪法级才 C0 |
| non-gate tooling（如未来拆出） | 只有在 root 批准新 C0 集/registry 后才可 R2/R3；本文不默认 |

**不要**把 `upstream/pins.yaml` 降级为 R2/R3。它是 C0，因为它能改变 gate 实际运行的代码/工具。

### 9.2 Agent workflow

```text
upstream-watch opens task/PR
  -> agent claims task
  -> update pin + compatibility + SBOM + license
  -> run conformance/canary (profile cadence)
  -> sign evidence
  -> reviewer attestations in distinct seats (independence claimed/verified per role contract)
  -> C0 gate: profile-selected (`single-owner` owner root approval or `multi-custodian` per-change root + two C0-scoped seats)
  -> admission/merge
  -> post-merge canary
  -> update status/plan
```

- 常规 bump 不需要人工 per PR；需要的是 root 预先签发的窄 grant + reviewer quorum。
- C0-C/C0-S 仍需要 per-change root + 两个 C0-scoped seats；没有 C0 standing grant；不能由 agent 自授权。
- secrets P0（`role-contract.md` 的 Current implementation）：在 untrusted agents 能安全运行 PR workflow 之前，先把 repo-scoped Actions secrets 移到 protected environment 或 external signer；upstream adapter 不得在带 secrets 的 job 里执行 PR 代码。

### 9.3 Model family 与独立性

`role-contract.md` 的 base contract 只要求 distinct claimed principal/seat；vendor/model family/framework/context 的差异按 provenance 计入；credential/trust domain 不是当前 schema 字段，不能声称已验证。author 不参与该判断（ADR 0009）。第三方框架可能隐藏 model。设计上必须：

- `RuntimeManifest.model_claim` 带 provenance：
  - `provider_signed` / `gateway_signed`：可作强证据；
  - `framework_signed`：仅当框架本身是受信依赖时计入；
  - `self_reported` / `unknown`：**不计入 model family independence**。
- 如果 model 被隐藏：
  - 标记 `unknown`；
  - 用 distinct vendor/framework/runtime/gateway/principal/context 补足；
  - 或把该 seat 降为 advisory，不计入 quorum；
  - 不得填一个假 model 字符串。
- 若要放宽 reviewer 之间的 `require_distinct_model_family`，必须改 role-contract/policy（C0/root 决策），不能由实现偷偷改；该要求不涉及 author。

最实际的可验证路径：per-seat model gateway（记录并签名 model/provider/version），或 provider-signed manifest；框架自报不足以作为独立依据。

---

## 10. 与现有 R0-only 的关系

- 本设计不要求立即恢复 R1-R3。
- Phase 0/1 可在 R0-only 下完成：registry、pin、CI、conformance、OPA 迁移、JUnit、trusted pin。
- 恢复 R1-R3 的前置条件：
  1. role-contract routing + agent attestation/quorum 可验证；
  2. main-controlled runner 的独立测试证据（JUnit/log/hidden）；
  3. exact-tree 事前阻止（merge queue 或 serial + auto-revert）；
  4. C0 per-change approval + 两个 C0-scoped seats 接线；
  5. upstream registry/conformance/SBOM 全绿；
  6. secrets P0 解决（role-contract）。
- 在这些条件满足前，R0-only 是 containment，不是产品终态。

---

## 11. 分阶段路线图（对齐 roadmap/plan）

### Phase 0（建议前置到 M0.5）：Registry 止血

- `upstream/pins.yaml` schema + 清理假 pin；
- `upstream/compatibility.json` single tuple；
- `make upstream-check` + CI；
- SBOM/license 工具；
- `docs/status`/`plan.json` 增加 upstream 节点。

验收：

- v0.1 active upstream 无 pending；
- 缺 digest/license/owner/expiry 时 CI fail；
- 不再有假 `github-merge-queue` pin。

### Phase 1（M1/M2）：Gate-critical 迁移

- OPA 迁移（当前 shadow classifier → OPA）；pin bundle/version；
- JUnit evidence；DSSE/in-toto 作为 A2/C0 决策（不强制 v0.1）；
- `PolicyEnginePort`/`EvidencePort`；
- trusted-path pin；
- merge queue 仍 post-v0.1；v0.1 用 serial + actual tree，明确不足。

验收：

- R0-only 不变；
- OPA/conformance 通过；
- JUnit/log digest 可验证；
- A1 仍可回滚。

### Phase 2（M3/M4）：Agent 协同

- `AgentPort` + RuntimeManifest/attestation；
- role-contract routing；
- reviewer tools via SARIF/JSON（M5 也可）；
- standing grant 接线；
- R1-R3 恢复只在 §10 条件下。

验收：

- 两个独立 seat 的 attestation 可验证；
- model unknown 不伪造；
- non-gate upstream bump 不需要人工；
- C0 所有 scope 都走 per-change root；standing grant 只覆盖 R3，不能覆盖 C0。

### Phase 3（post-v0.1）：多 forge/ledger 后端

- GitLab/Gerrit `ForgePort`；
- Postgres/Tessera ledger；
- transparency log；
- merge queue if not earlier。

### Phase 4（M5）：持续吸收

- `upstream-watch.yml`；
- compatibility matrix expansion；
- deprecation/rollback drills；
- cost/budget；
- upstream-first policy。

---

## 12. 验收标准与指标

每个 production pin：

- [ ] commit/digest/checksum；
- [ ] license + SBOM；
- [ ] owner + expiry + last_verified；
- [ ] conformance；
- [ ] compatibility tuple；
- [ ] fallback/exit；
- [ ] trusted-path pin；
- [ ] ADR/decision；
- [ ] rollback drill；
- [ ] EvidenceBundle/MergePermit 记录版本。

指标：

- v0.1 production pending = 0；
- active upstream 100% pin/license/SBOM；
- conformance 覆盖 100% active adapters；
- upstream bump MTTR；
- C0 grant/root 审计完整率；
- R0-only 退出条件达标率；
- secrets P0 关闭。

---

## 13. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 上游停更/弃坑 | owner + expiry + fallback/exit；季度 review |
| 供应链攻击 | commit/digest/checksum、SBOM、canary、trusted pin、SLSA 后置 |
| License 不兼容 | allowlist + CI；复用 `check_licenses.py`/`generate_sbom.py`（migration keep） |
| API drift | single tuple → matrix；conformance；GitHub API version header |
| OPA 迁移风险 | 先 shadow 对比，再切 gate；保留 rollback |
| DSSE 迁移风险 | A1 保持；A2 单独 C0 决策；不虚假声称 |
| GitHub 锁定 | ForgePort；post-v0.1 adapter |
| Agent 串谋 | role-contract reviewer-only independence tuple；randomized seats/blind verdicts；model provenance |
| model 被框架隐藏 | unknown 不计入；gateway/provider attestation；advisory seat |
| secrets P0 | protected env/external signer before untrusted agents |
| 成本失控 | RFC §13 budget；canary 限流；85%/100% degrade/pause |
| R0-only 被当终态 | 明确 containment；§10 退出条件 |

---

## 14. 开放问题（需 C0/root 决策）

1. **R3 root authority**：R3 may use a root-signed R3 standing grant; without one it uses per-change root or blocks. C0 approval follows ADR 0053: `single-owner` owner-signed root approval via verdict, or `multi-custodian` per-change root + two C0-scoped seats; C0 standing grants are rejected.
2. **OPA 迁移**：OPA 是 RFC/roadmap 目标；当前 custom classifier 是 shadow。确认迁移时间、bundle 签名、policy 分发。
3. **DSSE/in-toto**：A1 cosign blob 是否足够 v0.1？A2/DSSE 何时必须？predicate 由谁定义？
4. **Merge queue**：v0.1 是否接受 serial + actual tree + auto-revert 作为 exact-tree 的临时替代？还是必须上 merge queue？
5. **Ledger**：persistent merge branch 的 pre-merge CONSUMED、签名、protection；何时转 Postgres/Tessera？
6. **Upstream C0 grant**：root 是否愿意签发窄的 upstream maintenance grant？范围/期限/quorum 是什么？
7. **Model family**：role-contract 在 reviewer 之间的 `require_distinct_model_family` 是否允许 `unknown` + 其他维度补足？需要 policy 变更吗？（author 不参与该判断，见 ADR 0009。）
8. **v0.1 active subset**：gh-aw/PR-Agent 是否进入 v0.1？按 findings 建议 drop unused。
9. **License policy**：allowlist 是否允许 AGPL/SSPL？
10. **Secrets P0**：何时把 repo-scoped Actions secrets 移到 protected environment/external signer？

---

## 15. 初始 Backlog

| ID | 任务 | 验收 |
|---|---|---|
| UP-001 | pins schema + `upstream-check` + CI | pending/expired/digest/license fail |
| UP-002 | 清理假 pin；pin cosign/GitHub API | active upstream no pending |
| UP-003 | compatibility single tuple | v0.1 tuple |
| UP-004 | SBOM/license（复用 migration tools） | 100% active |
| UP-005 | OPA 迁移 ADR + PolicyEnginePort | conformance + rollback |
| UP-006 | JUnit EvidencePort | log/count/tree binding |
| UP-007 | DSSE/in-toto ADR（A2） | C0 decision; no false claim |
| UP-008 | MergeQueuePort ADR | v0.1 fallback or post-v0.1 |
| UP-009 | Ledger pre-merge CONSUMED + protection | replay/crash |
| UP-010 | AgentPort/RuntimeManifest/attestation | M4 quorum; model unknown |
| UP-011 | upstream standing grant | R3 only; C0 uses per-change root |
| UP-012 | `upstream-watch.yml` | weekly advisory/task |
| UP-013 | docs/claims alignment | OPA/in-toto/ledger/merge queue no drift |
| UP-014 | plan.json upstream node | roadmap/plan aligned |

---

## 16. 结论

- 现有设计已经把 **C0 per-change approval、R3 standing grant、role contract、runtime contract、verification profile、A1 signature、permit/ledger、merger identity、root ceremony** 定义清楚；上游引入必须建立在这些之上，而不是绕开它们。
- v0.1 的正确动作是：**registry + pin + CI + conformance + SBOM + OPA/JUnit 迁移**，不是引入一堆新轮子。
- 长期动作是：**AgentPort/attestation、standing grant、merge queue、DSSE、多 forge、Tessera**，按 roadmap M4/M5/post-v0.1。
- 一切上游引入都必须满足：**可 pin、可验证、可回滚、有 exit、agent 可维护、root 守宪法**。

---

## 17. 2026-12-07 复核更新

本节只记录变化，不重写上面的设计。

- **注册表已不再是“全部 pending”**：`upstream/pins.yaml` 现有 2 个 production pin（`sigstore-cosign` `3.1.6`、`github-rest-api` `2022-11-28`）和 13 个 experimental evidence/harness pin（OPA、Syft、OSV、Conftest、in-toto、in-toto/attestation、actionlint、gitleaks、zizmor、GitHub attest-build-provenance、Scorecard、harden-runner、CTRF），未使用的 gh-aw/in-toto/OPA/merge-queue 假 pin 已移除；`upstream/upstream_check.py` 在 CI 中校验 schema/pending/digest/license/owner/expiry。
- **仍未进入 gate 的**：OPA、in-toto/DSSE、SLSA、TUF、SPIFFE、github merge queue、JUnit 之外的工具。`upstream/compatibility.json` 现在记录 `opa: 1.23.0`（`shadow-only`）和 `in_toto: 3.1.0`（`format-only`）；它们仍不在 gate authority 内。
- **2026-12-07 已修**：4 处 mutable action tag 已换成 40-hex commit；`sigstore-cosign` 从 `3.1.4` 升到 `3.1.6`（4 个 GHSA），并重算 `root/gates.lock`。SBOM/CVE/许可证已接入（Syft + OSV，high/critical 会红）；Scorecard 已接入；GitHub attestation 为 push-only flag-gated；`merge_group` exact-tree workflow 已接入但 required-check 未配置；weekly `upstream-watch` 已接入；OPA shadow/bundle parity 已接入，OPA 仍不是 authority（2026-12-08）。
- **社区选型更新**：SLSA GitHub Generator 与 SLSA Verifier 已 **archived**，不应新接入；GitHub 原生 `actions/attest-build-provenance`/`actions/attest` 是维护中的替代。OPA/Conftest/Regal、Syft/Grype/OSV、OpenVEX、zizmor/actionlint、gitleaks、Scorecard 进入 P0/P1。详见 [0002 开源组件审查](../../reviews/archive/0002-open-source-integration-review.md)。
- **机器可读候选清单**：`tools/oss_candidates.json`；刷新命令 `python3 tools/oss_landscape.py`。
- **建议顺序**：先 P0（workflow SHA pin + actionlint/zizmor + SBOM/CVE/secret + OPA shadow + in-toto/SLSA/Sigstore bundle + GitHub attestation），再 P1（OPA authority、Rekor/timestamp、`merge_group`、CTRF/SARIF、OpenVEX、Renovate/Dependabot），最后 P2（TUF/SPIFFE/ledger 后端/GUAC/Chainloop；这些是 deferred/reference，按 external-design-register.md 决策，不是 v0.1 依赖）。
- **文档规则**：任何 gate-critical 组件只要在文档里被点名，就必须在 `upstream/pins.yaml` 有 active pin 和 conformance，或明确标注 `design-only`；不能继续让“声明—注册表—实现”三方漂移。
- **Review 是 evidence layer，不是 authority**：deterministic SAST + LLM review + 可选 human seat；按风险取 quorum；独立性/多样性/head-tree 绑定；任何 vendor 都不能单独决定 merge。见 backlog 的 Review reliability 任务。
- **可执行任务清单**：[OSS integration backlog](oss-integration-backlog.md)（含 P0/P1/P2、依赖、验收、C0 标记）；只读缺口报告：`python3 tools/integration_readiness.py --root .`。
