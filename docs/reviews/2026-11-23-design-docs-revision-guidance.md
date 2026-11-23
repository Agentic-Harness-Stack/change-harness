# Change Harness 设计文档修订意见（2026-11-23）

- 状态：Draft guidance，供实现/评审 agent 拆分任务
- 基线：`main` `b0df281`；工作区 `0523cc3`；56 tests OK
- 最新复审：`HEAD 5bd67b7`；140 tests OK；新增 ForgePort / attestation-quorum / roles / runtime / verification-profile 原语。最新 findings 见 `docs/reviews/2026-11-23-new-commits-review.md`；本文的 P0 冲突仍然有效，且部分已进入代码。
- **Active findings 以 `docs/reviews/README.md` 为准**。已修复项已从本文 active 列表移除；本文只保留 snapshot/closure 说明。
- 范围：`docs/design/**`、`docs/rfc/0001-change-harness.md`、`docs/review/0001-findings.md`、`docs/roadmap.md`、`docs/plan.json`、`upstream/pins.yaml`
- 使用方式：
  1. 先处理 §1 的全局冲突和 §2 的文档生命周期；
  2. 再按 §3 的 per-doc 修订项拆任务；
  3. 一份文档只允许一个 writer，先 claim/分支，不要并行重写同一份；
  4. 完成一项就更新 `last_verified`/`verified_against`，并在 `docs/design/README.md` 索引里更新状态。

> 本文是**修订意见**，不是新的架构宣言。目标不是增加文档数量，而是让现有设计可执行、可验证、可并发维护。

---

## 0. 总体判断

### 0.1 做得好的部分

- `c0-and-root.md`：C0 是“宪法类”而非风险类的定位正确；root approval、forge protection、freeze、1-of-1 风险都写清楚了。
- `c0-standing-grants.md`：R0-R3 / C0-scoped / C0-critical 三层，符合“少人工、agent 协同”的目标。
- `role-contract.md`：角色分离、reviewer routing、独立性 tuple、secrets P0 是全局最重要的契约之一。
- `a1-evidence.md`、`permit-signing.md`、`ledger.md`、`merger-identity.md`：对签名、permit、ledger、merger 分离有明确设计。
- `runtime-contract.md`、`verification-profile.md`：已经意识到“测试通过 ≠ 可准入”，并把 main-controlled evidence、cadence 引入。
- `upstream-adoption.md`（Draft）：本轮新增，方向对齐既有设计，但仍需评审。

### 0.2 主要问题

1. **文档之间冲突**：R3 root vs L5 no-human、两个 ledger 混名、README target claims（OPA/Rego/exact-tree/merge queue）与当前实现不一致。R0-only 表述冲突已关闭（G-03/C-02）。
2. **文档与代码漂移**：C0 path 漂移（`core/gate/**` vs `src/`/`scripts/`）、upstream pins 全 pending、trusted-verifier/merger-identity 的 ledger 表述 stale。
3. **契约不够可执行**：RootApproval/standing grant/attestation/AgentPort/evidence independence/exact-tree 仍是“设计”，没有可测试的 contract。
4. **没有文档生命周期**：没有 index、owner、status、last_verified、supersedes；并发 agent 很容易改冲突。
5. **上游/供应链仍是 wishlist**：pins pending、无 compatibility/conformance/SBOM/license；roadmap M5、plan 无节点。

### 0.3 结论

**需要持续完善，但优先级不是“写更多”，而是：收敛冲突 → 契约化 → 文档生命周期 → 上游止血。** 建议把文档分成四类管理：

| 类型 | 文档 | 更新策略 |
|---|---|---|
| 宪法/决策 | `c0-and-root.md`、`c0-standing-grants.md`、`role-contract.md`、`root-ceremony.md`、`signature-choice.md` | 只在 C0/root 决策变化时更新；稳定、可追溯 |
| 活跃契约 | `trusted-verifier.md`、`runtime-contract.md`、`verification-profile.md`、`permit-signing.md`、`ledger.md`、`merger-identity.md`、`upstream-adoption.md` | 随实现/里程碑持续更新；必须 `last_verified` |
| 历史 | `production-secrets.md`、`r0-smoke.md`、旧 audit/review | 冻结，只加 historical banner/链接 |
| 缺失 | AgentPort/attestation、evidence independence、exact-tree、port contracts、root approval/revocation、observability、cost、error semantics、versioning、secrets custody | 按 §4 新增，必须有 owner/acceptance |

---

## 1. 全局冲突（P0，必须先收敛）

### G-01：R3 root approval vs L5 no-human vs R0-only

**证据**

- `docs/design/role-contract.md:21-27`：R3 有 2 个 independent reviewers + **root approval before merge**。
- `src/change_harness/roles.py:138-149`：R3 `root_required=True`，已进入代码。
- `docs/design/c0-standing-grants.md:7`：R0-R3 是 “existing L5 path, no human per PR”。
- `README.md:9-11,97`、`SECURITY.md:5`：当前是 R0-only preview；R1-R3 target gated on agent quorum。
- `scripts/trusted_evidence.py:168-169`：当前实际拒绝所有非 R0。
- `docs/design/role-contract.md:37`：当前实现是 default-C0/R0-only。

**必须做的决定**

选择唯一目标，并写进 ADR/status：

- A. **R0-R3 全部 L5 + agent quorum**，R3 不 per-change root；C0-critical 才 root；
- B. R3 保留 root approval（更保守，但增加人工）；
- C. 分阶段：R0-R2 L5，R3 先 root，后续 standing grant 替代。

**建议**：A，或 C 的过渡态；但无论选哪个，必须同时更新：

- `role-contract.md`
- `c0-standing-grants.md`
- `README.md`
- `SECURITY.md`
- `docs/status.md`
- `docs/rfc/0001-change-harness.md`（如改变 v0.1 scope）

**验收**：一套 routing matrix；代码/文档/README 不再互相矛盾；`trusted_evidence` 的风险门与矩阵一致。

### G-02：两个 ledger 混名

**证据**

- `docs/design/ledger.md:3-22`：persistent merge ledger branch + JSONL。
- `docs/design/merger-identity.md:46-48`：residual 仍写 “ledger remains per-run”。
- `README.md:9,58`：permit ledger per-run 是准确的；但 README 的 “ledger” 仍容易被读成 merge ledger。
- `docs/design/trusted-verifier.md:47`：ledger per-run（stale）。
- `scripts/merge_pr.mjs`：已有 pre-merge `CONSUMED` + post-merge `MERGED`/`FAILED`（以当前代码为准）。

**问题**：两个不同对象都叫 “ledger”：

1. **permit-consumption ledger**：本地 `$RUNNER_TEMP`，用于 CLI/consume；
2. **merge-event ledger**：persistent branch，用于 merge receipt/audit。

**修订**

- 在 `docs/design/README.md` 或 glossary 定义两个名字；
- `ledger.md` 同时描述两者，明确生命周期、存储、保护、replay 语义；
- `merger-identity.md`/`trusted-verifier.md`/`README`/release notes 更新为准确表述；
- report/permit 字段与文档命名一致。

**验收**：全文搜索 “ledger” 能区分对象；没有“per-run 但已 persistent”的自相矛盾。

### G-03：CLOSED（2026-11-23）

**关闭证据**

- `README.md:9-11,97`、`SECURITY.md:5`、`docs/status.md` 已改为 R0-only preview / R1-R3 target；原来 “README/SECURITY/status 写 L5 all-risk” 的具体 claim 已修复。
- closure 记录见 `docs/reviews/README.md` C-02。

**残余（不是原 G-03）**

- README/RFC 仍可能把 OPA/Rego、in-toto/DSSE、merge queue、receipt 写成 target/working，与实际 custom classifier/cosign blob/direct merge 不一致；由 G-08 和 `docs/reviews/README.md` D-10 跟踪。
- 三态标记（current/target/not implemented）仍建议做，但不再作为 active G-03。

### G-04：C0 path 漂移

**证据**

- `docs/design/c0-and-root.md:18` 写 `core/gate/**`。
- 实际 gate code 在 `src/change_harness/**`、`scripts/**`、`.github/workflows/**`。
- `policies/change-harness.policy.json:7-15` 已把 `src/**`、`scripts/**`、`upstream/**`、`spec/**`、`policies/**` 列为 C0。
- `root/` 设计中的 `policy/`、`forge.lock`、`revocations/` 实际缺失。

**修订**

- 更新 C0 集为实际路径；保留 `core/gate/**` 仅作为概念名，或删除；
- 加一张 C0 path → policy glob → 测试 fixture 的表；
- 标记 `forge.lock`/`revocations/` 为 “design-only, missing”；
- 把 `upstream/pins.yaml`、`root/gates.lock` 的 C0 属性写清楚；
- 加 C0 path 的 negative tests（rename/NUL/Unicode/symlink/submodule）。

### G-05：secrets P0

**证据**

- `docs/design/role-contract.md:40`：repo-scoped Actions secrets 必须移到 protected environment/external signer，才能让 untrusted agents 安全运行 PR workflows。
- `docs/design/production-secrets.md` 是 historical，不构成当前方案。
- 当前 `verdict.yml` 仍在 job 中 materialize App/evidence/permit keys。

**修订**

- 新增 `secrets-custody.md` 或更新 `production-secrets.md`（重新激活）：
  - protected environment / external signer / OIDC 方案；
  - 哪些 job 可以接触哪些 key；
  - untrusted PR code 永不进入带密钥 job；
  - key rotation/emergency revoke。
- 把该 P0 标为 M1 前置，不是“后续优化”。

### G-06：model family 独立性

**证据**

- `docs/design/role-contract.md:29`：reviewer 必须在 vendor、model family、framework、context 上不同。
- `spec/v0.1/evidence-bundle.schema.json:53-61`：`model` 是必填字符串，但没有 provenance。
- 第三方框架可能隐藏/路由/抽象 model。

**修订**

- 新增 `agent-seat-attestation.md`：
  - `RuntimeManifest.model_claim`：`provider_signed` / `gateway_signed` / `framework_signed` / `self_reported` / `unknown`；
  - 只有强 provenance 才计入 `distinct_model_family`；
  - `unknown` 时用 vendor/runtime/gateway/principal/context 补足，或降为 advisory；
  - 不允许填假 model。
- 若允许 `unknown` 替代，更新 `role-contract.md` 和 policy；这是 C0/root 决策。
- 最实际路径：per-seat model gateway + signed inference attestation。

### G-07：upstream pins 全是 pending

**证据**

- `upstream/pins.yaml:11-17,19-30,31-42,43-54` 全部 pending。
- `github-merge-queue` 的 `ref: "2022-11-28"`、`commit: "api-version"`、`digest: "api-version"`（`:59-61`）不是 pin。
- `ci.yml:16-27` 没有 upstream check；`Makefile` 没有 `upstream-check`。

**修订**

- Phase 0 先行：registry schema、清理假 pin、pin cosign/GitHub API、single tuple、CI fail on pending/expired。
- 不要等 M5 才做；registry 是 M1 的前置。
- 具体见 `docs/design/upstream-adoption.md`。

### G-08：未实现能力被写成已实现

- OPA/Rego：当前 `policy.py` 是自研 shadow classifier；RFC/roadmap 声明 OPA。
- in-toto/DSSE：A1 是 cosign blob；`signature-choice` 推荐 A，但实现不是 DSSE。
- merge queue：README 说 post-v0.1；代码是 direct merge + post-check。
- receipt：ledger event 未签名，`receipt.schema.json` 未被使用。

**修订**：所有文档用 `current / target / not implemented` 三态；每项附证据；不要在 README/RFC 中混用。

### G-09：roadmap/plan 不一致

- `docs/roadmap.md:51-58`：M5 才是 upstream absorption。
- `docs/plan.json` 没有 upstream 节点；H1 exit 也没有 upstream。
- 建议：把 Phase 0 registry/pins/CI 提前为 M0.5 或 M1 前置；在 plan 加 upstream 节点；M5 保留 adapter/watch/compatibility。

### G-10：文档生命周期缺失

- 没有 `docs/design/README.md` 索引；没有 status/owner/last_verified/supersedes。
- 并发 agent 无法判断哪份是 normative、哪份是 historical、哪份正在改。

**修订**：见 §2，这是本轮最优先的“元修订”。

---

## 2. 文档生命周期与索引（先做）

### 2.1 新增 `docs/design/README.md`

内容至少：

| Doc | Status | Owner | Last verified against | Normative | Supersedes | Next review |
|---|---|---|---|---|---|---|
| `c0-and-root.md` | active | seat:root-arch | `b0df281` | yes | — | M1 |
| `role-contract.md` | active | seat:architecture | `b0df281` | yes | — | M2 |
| ... | ... | ... | ... | ... | ... | ... |

### 2.2 每份活跃文档加 front matter

```yaml
status: draft | active | historical | superseded
owner: seat:architecture | seat:verifier | seat:integrator | seat:root
last_verified: 2026-11-23
verified_against: <commit>
supersedes: <doc or null>
normative: true | false
next_review: M1 | M2 | date
```

### 2.3 docs-check

新增 `make docs-check`（或扩展现有）：

- front matter 必填；
- status 合法；
- `verified_against` 是可达 commit；
- links 存在；
- historical 文档不能出现在“current”索引；
- `upstream/pins.yaml` production 无 pending；
- `docs/design/README.md` 覆盖所有 design docs。

### 2.4 历史文档冻结

- `production-secrets.md`：保留 historical banner，链接到新的 secrets custody 文档。
- `r0-smoke.md`：保留 historical；不作为当前 acceptance。
- 旧 review/audit：保留；在索引中标记 historical。
- 不要删除历史；删除会破坏审计链。

---

## 3. 逐文档修订意见

### 3.1 `c0-and-root.md`

**状态**：active，宪法级；需要可执行化。

**保留**

- C0 是 constitutional class；
- root approval 字段（repo/base/head/result_tree/c0_paths_digest/policy_digest/epoch/nonce/TTL/root_key_id）；
- forge protection、freeze、1-of-1 风险。

**修订**

1. C0 path 集改为实际路径：`src/change_harness/**`、`scripts/**`、`.github/workflows/**`、`.github/actions/**`、`spec/**`、`policies/**`、`upstream/pins.yaml`、`root/gates.lock`、agent definitions、build/test config、signing code；`core/gate/**` 仅保留为概念名或删除。
2. 明确 `root/forge.lock`、`root/revocations/`、`root/policy/` 当前缺失；不要写成已存在。
3. 补 RootApproval verifier 的 contract：签名算法、key digest、C0 path digest 来源（base tree）、epoch/revocation、nonce/TTL、失败语义。
4. 补 freeze token 的 executable spec：不依赖 offline key；如何撤销/恢复；自动 degrade 的条件。
5. 补 C0-scoped standing grant 与 RootApproval 的关系：C0-scoped 走 grant；C0-critical 走 root。
6. 对齐 `root/trustees.yaml` 的 custody 描述（hardware vs offline-encrypted-file）。

**验收**

- C0 path 表与 policy 一致；有 fixture；
- RootApproval 正/负例；
- `root/` 布局与文档一致；
- freeze/rotation 有测试或明确未实现。

### 3.2 `c0-standing-grants.md`

**状态**：active；设计对，代码只 parser。

**修订**

1. 定义 grant schema/签名/issuer：`grant_id`、`issued_by`、`valid_from/until`、`scopes[]`、`forbidden_paths`、`required_seats`、`require_distinct_vendor`、`risk`、`epoch`、`revocation`。
2. `forbidden_paths` 必须 deny-overrides；grant 只能收窄 policy，不能覆盖 C0-critical。
3. `trusted_evidence`/`permit` 必须绑定 `grant_id`/`grant_digest`/`scope_digest`/quorum。
4. 明确 C0-scoped 的两个 seat 独立性；model family 见 G-06。
5. `upstream/pins.yaml` 是 C0；grant 可用于常规 upstream bump，但 gate-critical 仍 per-change root。
6. 补 negative tests：no grant、expired、wrong path、same vendor、self-approval、C0-critical。
7. 把 `grants.py` 的 matcher 与 `policy.py` 统一（当前 `grants._match` 仍是旧语义）。

**验收**

- signed grant 可验证；
- quorum 可验证；
- 未授权 C0-scoped 仍 fail closed；
- C0-critical 不能自授权。

### 3.3 `role-contract.md`

**状态**：active；全局最关键，必须先收敛。

**修订**

1. 解决 G-01：R3 root approval vs L5 no-human；选定目标并更新 routing matrix。
2. 明确 current vs target：当前 R0-only；R1-R3 需要 quorum/证据；不要写成已实现。
3. 定义 signed attestation contract：谁签、绑定 repo/change/base/head/policy/tree/expiry；author/fixer 不能 review；attester 不能自我批准。
4. 模型 family 可获得性：新增 `model_claim` provenance；`unknown` 是否允许作为独立维度，需 policy/C0 决策。
5. secrets P0：写成 M1 前置；链接到 secrets custody 设计。
6. 补 reviewer routing 与 cost：max 2 seats；R0 0；R1 1；R2 2；R3/C0 见 G-01。
7. 补 truth docs（status/plan/reviews）的 quorum/routing。

**验收**

- routing 与 README/SECURITY/status 一致；
- attestation 可验证；
- 独立性 tuple 可测试；
- secrets P0 有方案和 owner。

### 3.4 `root-ceremony.md`

**修订**

1. 增加 freeze token 的具体格式/验证/恢复；不依赖 offline key。
2. 增加 key history/rotation：旧公钥保留与有效期，保证历史 receipt 可验证。
3. 增加 successor key/2-of-3 的迁移路径（schema 支持，v0.1 1-of-1）。
4. 对齐 `trustees.yaml` custody；hardware/offline-encrypted-file 不能混写。
5. 补 restore drill 的 evidence 和时间点。

**验收**

- freeze/rotation/restore 有 drill；
- 旧 receipt 可验证；
- custody 描述一致。

### 3.5 `a1-evidence.md`

**修订**

1. 明确 A1 与 A2 的边界：A1 = cosign blob + `--insecure-ignore-tlog`；A2 = DSSE/in-toto/keyless/transparency；不要把 A2 写成已实现。
2. 补独立 report/decision key；当前 report 仍用 evidence key。
3. 补 JUnit/log digest、hidden-test oracle、container/image digest。
4. 补 upstream versions 记录（EvidenceBundle/MergePermit）。
5. 补 raw artifact digest 与 token 生命周期；不要泄露 token。
6. 补 key rotation/history。

**验收**

- A1 正/负例；
- report key 分离；
- JUnit/log 可验证；
- 文档不声称 in-toto/DSSE 已实现。

### 3.6 `signature-choice.md`

**修订**

1. 标注为 decision record；A 是推荐，但 A1 实现是 blob，DSSE 是后续。
2. 明确 predicate/versioning（`https://changeharness.dev/attestation/evidence/v1` 等）。
3. 明确 A2/keyless 的触发条件与风险。
4. 不要与 `a1-evidence` 冲突；引用其 current status。

### 3.7 `trusted-verifier.md`

**修订**

1. 更新 stale 内容：main-run OIDC、inspect/test/verify 分层、keyless tests、R0-only、persistent merge ledger。
2. 删除/修正 “ledger is per-run”；按 G-02 使用两个名字。
3. 补 no-PR-code-with-secrets 的 trust boundary；链接 role-contract secrets P0。
4. 补 current residual：report key、merge queue、JUnit/hidden、R0-only。
5. 加 `verified_against` commit。

**验收**

- 与当前 workflow 一致；
- 不再声称 per-run ledger；
- trust boundary 可审计。

### 3.8 `runtime-contract.md`

**修订**

1. 明确当前未实现；列出 M1/M2 的前置。
2. 定义 main-controlled runner、keyless、env scrubbing、JUnit/hidden、timeout、artifact digest、container digest。
3. 定义 runtime evidence 与 signed EvidenceBundle 的绑定。
4. 定义失败语义：missing JUnit/zero tests/failed command/timeout → fail closed。
5. 与 `verification-profile` 的 `verify`/`merge` cadence 对齐。

**验收**

- 正/负例；
- 不从 PR job 取 evidence；
- container digest 记录。

### 3.9 `verification-profile.md`

**修订**

1. 把 upstream check/conformance/canary/SBOM 映射到 verify/merge/daily/weekly。
2. 增加 cost/budget phase（RFC §13）。
3. 增加 exact-tree/merge profile（candidate tree / merge_group）。
4. 补 profile schema/version、adopter-owned 示例、`ch init/doctor` 计划。
5. 明确缺失 phase 时 fail closed；不让 profile 降低 risk/C0。

**验收**

- zeren/doc-harness 示例可读；
- missing phase 阻断；
- upstream/cost 覆盖。

### 3.10 `permit-signing.md`

**修订**

1. 标记 `authority_set_hash`/`revocation_digest`/`gate_digest`/`epoch`/`ledger_seq` 为 placeholder；production 前必须真实。
2. 定义 merge-time permit 验证（不只 workflow step）：TTL/expiry/nonce/epoch/revocation/check_run_id/app_id/result_tree。
3. 定义 permit-consumption ledger vs merge-event ledger 的关系。
4. 补 detached signature 的 key digest/rotation。
5. 补 negative tests：expired/wrong key/replay/epoch/revocation/stale tree。

**验收**

- merge 不依赖仅 report；
- placeholder 清零；
- 审计字段可解释。

### 3.11 `ledger.md`

**修订**

1. 按 G-02 拆成两个 ledger 名称与生命周期。
2. 补 pre-merge `CONSUMED`、事件签名、prev hash/chain verify、export、retention。
3. 补 branch protection（no force-push/delete/App bypass）、drift 检查。
4. 补实际 landed_tree/merge_commit/report/evidence digest。
5. 补失败语义：merge 后 append 失败如何告警/补偿；不得静默成功。
6. 后端迁移：git ref → Postgres/Tessera；兼容矩阵。

**验收**

- replay/concurrent/crash/chain 测试；
- receipt 可验证；
- 文档不再混名。

### 3.12 `merger-identity.md`

**修订**

1. 更新 residual：persistent merge ledger、permit required/TTL、actual tree、report key。
2. 把 App ID/installation 从硬编码改为 `root/apps.yaml` 单一事实来源。
3. 补 ruleset/branch protection 依赖；merger 不能创建 check；adjudicator 不能 merge。
4. 补 merge 失败/树不一致/ledger append 失败的处理。
5. 加 `verified_against`。

### 3.13 `production-secrets.md`

**修订**

- 保持 historical，但加 banner：“当前 secrets P0 见 role-contract/secrets-custody”；
- 或重写为 `secrets-custody.md`（推荐），包含 protected environment/external signer、job 级最小权限、rotation/revoke。
- 不要把 historical 文档当 current acceptance。

### 3.14 `r0-smoke.md`

- 保持 historical；加链接到当前 `trusted-verifier.md`/`docs/status.md`；
- 不作为当前实现证据。

### 3.15 `upstream-adoption.md`

**状态**：Draft；需要评审后 active。

**修订/确认**

1. 保持 `upstream/pins.yaml` C0；不要降级；用 standing grant + quorum。
2. v0.1 只保留实际 upstream；single tuple；recorded fixtures；live canary 仅 cosign/GitHub API；无 experimental。
3. A1 cosign blob 是 current；DSSE/in-toto 是 A2；merge queue post-v0.1；OPA 是目标，custom classifier 是 shadow。
4. 补 owner/last_verified/acceptance；加 `docs/design/README.md` 索引。
5. 与 `0001-findings` 的 “drop unused/experimental” 对齐。
6. 不要与另一个 agent 的实现 PR 并行改同一份；先 claim。

---

## 4. 缺失的文档/契约

| 文档 | 优先级 | 内容 | 验收 |
|---|---|---|---|
| `docs/design/README.md` | P0 | 索引/status/owner/last_verified | 覆盖全部 docs |
| `agent-seat-attestation.md` | P1 | seat/principal/vendor/framework/runtime/model_claim/context；signed attestation；quorum | 正/负例；model unknown |
| `evidence-independence.md` | P1 | main-controlled runner、JUnit/log/hidden、OIDC、upstream versions | 不从 PR job 取 evidence |
| `exact-tree-merge.md` | P1 | merge_queue/merge_group、serial fallback、actual tree、auto-revert、receipt | stale head/tree mismatch |
| `port-contracts.md` | P1 | ForgePort/PolicyEnginePort/EvidencePort/MergeQueuePort/LedgerPort | conformance fixtures |
| `root-approval.md` | P1 | RootApproval/standing grant/revocation/epoch/freeze/key history | C0 负例 |
| `secrets-custody.md` | P0 | protected env/external signer/rotation/least privilege | secrets P0 关闭 |
| `observability.md` | P2 | ch why/observe/audit events/metrics/export | 可重建决策 |
| `cost-and-budget.md` | P2 | RFC §13 budget/circuit breaker/canary cost | 85%/100% 行为 |
| `error-semantics.md` | P2 | DENY/INCOMPLETE/ERROR/exit code/fail closed | 统一映射 |
| `versioning.md` | P2 | schema/predicate/upstream/version channels | 兼容矩阵 |

---

## 5. 修订顺序（建议）

### Phase A：文档止血（现在，1-2 天）

1. 新增 `docs/design/README.md` + front matter；
2. 解决 G-01（R3/L5/R0-only）并更新 README/SECURITY/status；
3. 解决 G-02（ledger 命名）并更新 ledger/merger/trusted-verifier/README；
4. 修 G-04 C0 path 列表；
5. 加 historical banner（production-secrets/r0-smoke）；
6. 写 `secrets-custody.md` 草案；
7. 标记 `upstream-adoption.md` Draft/owner。

### Phase B：v0.1 契约（M1/M2）

1. OPA 迁移 ADR + PolicyEnginePort；
2. `evidence-independence.md` + runtime contract 更新；
3. `exact-tree-merge.md` + merge queue/serial 决策；
4. `permit-signing`/`ledger` production 字段；
5. RootApproval/revocation/freeze spec；
6. port contracts + conformance fixtures；
7. upstream Phase 0 registry/CI/SBOM。

### Phase C：agent 协同（M3/M4）

1. `agent-seat-attestation.md`；
2. model_claim provenance；
3. role-contract 更新；
4. reviewer tools/SARIF；
5. standing grant 接线；
6. R1-R3 恢复条件。

### Phase D：post-v0.1

1. GitLab/Gerrit ForgePort；
2. Postgres/Tessera；
3. transparency log；
4. upstream matrix/experimental；
5. observability/cost。

---

## 6. 并发 agent 协作规则

1. **一份文档一个 writer**：先 claim/分支；不要两个 agent 同时重写 `role-contract`/`ledger`/`trusted-verifier`。
2. **先读当前 HEAD**：`last_verified`/`verified_against` 必须绑定 commit；rebase 后重新定位行号。
3. **小 PR**：每次只改一份文档或一组相关契约；不要“全量重写 docs”。
4. **upstream-adoption.md 是 Draft**：由正在推进实现的会话认领；不要在未 claim 时并行修改。
5. **truth docs 用 agent quorum**：status/plan/reviews 不是普通 R0；用 signed attestation/quorum。
6. **C0-critical 用 root/standing grant**：root/verifier/policy/keys/required checks 的文档变更按 C0 处理。
7. **历史文档不动**：只加 banner/链接；不要删除审计链。
8. **不新增无 owner 的文档**：每份新文档必须有 owner、status、acceptance、next_review。

---

## 7. 不要做的事

- 不要为了“文档完整”继续堆新设计；先收敛冲突。
- 不要增加 per-PR human review；目标是人环外、agent 协同。
- 不要把 `upstream/pins.yaml` 从 C0 降级；它是 gate 的一部分。
- 不要声称 OPA/in-toto/DSSE/merge queue/receipt 已实现，除非代码/测试证明。
- 不要把 historical 文档当 current acceptance。
- 不要在两个 agent 之间并行重写同一份 active doc。
- 不要引入没有 conformance/fallback/exit 的 upstream。
- 不要用 fake model 字符串满足独立性；`unknown` 必须显式。
- 不要让 truth docs 作为普通 R0 自动合并。

---

## 8. 本轮 Definition of Done

- [ ] `docs/design/README.md` 覆盖所有 design docs，含 status/owner/last_verified/normative/supersedes。
- [ ] G-01 R3/L5/R0-only 决策写入 ADR/status，README/SECURITY/status/role-contract 一致。
- [ ] G-02 ledger 两名字全文统一；ledger/merger/trusted-verifier/README 一致。
- [ ] G-04 C0 path 列表与 policy 一致；有 fixture。
- [ ] G-05 secrets P0 有 `secrets-custody.md` 方案和 owner。
- [ ] G-06 model family provenance/unknown 规则写入角色/attestation 文档。
- [ ] G-07 upstream pins production 无 pending；CI `upstream-check` 生效。
- [ ] OPA/in-toto/DSSE/merge queue/receipt 使用 current/target/not implemented 三态。
- [ ] historical 文档有 banner/链接。
- [ ] 缺失契约（AgentPort/evidence/exact-tree/ports/root/revocation/observability/cost/error/versioning）有 owner 和计划。
- [ ] `make docs-check` 通过。
- [ ] 没有两个 agent 并行改同一份文档。

---

## 9. 需要 C0/root 决策的开放问题

1. R3 是 root approval 还是 agent quorum + standing grant？
2. `require_distinct_model_family` 是否允许 `unknown` + 其他维度补足？
3. `upstream/pins.yaml` 的常规 bump 是否走 standing grant？范围/期限/quorum？
4. A2 DSSE/in-toto 的 trigger 和 predicate 由谁定义？
5. merge queue 是否必须进入 v0.1，还是 serial + auto-revert 可接受？
6. ledger 后端何时转 Postgres/Tessera？
7. secrets 迁移到 protected environment/external signer 的时间点？
8. v0.1 是否保留 gh-aw/PR-Agent，还是按 findings drop unused？
9. truth docs 的 quorum 与 C0 边界？
10. 历史文档的保留/删除策略（建议保留）。

---

## 10. 一句话

**这轮修订的目标不是“让设计更完整”，而是“让设计可执行、可验证、可并发维护”。** 先做 index/冲突收敛/历史冻结，再做 port/evidence/exact-tree/root 契约，最后才是新 upstream 和 agent adapters。
