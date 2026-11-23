# Change Harness 工程架构与目录组织评审（多角色共识）

- 状态：Multi-role review consensus，供实现 agent / root 参考
- 评审日期：2026-11-23
- 观察基线：工作区 `HEAD a49045c`（`docs: refresh progress after prior art integrations`）；`python -m unittest discover -s tests` → **356 tests OK**
- 基线说明：评审过程中 HEAD 发生过移动（`18e6ac0` → `a49045c`/`eda5932`）；本文结论基于 `a49045c` 附近的工作树，执行前需重新核对 HEAD。
- 评审方式：4 个独立只读角色并行评审，再由本文件汇总共识；未修改源码/设计文档。
- 角色：
  - Architect（分层、边界、模块化）
  - Code Reviewer（对抗性、耦合、重复、信任边界）
  - QA Verifier（测试、schema、CI、可复现性）
  - Repo Guardian（治理、文档生命周期、社区、发布）

---

## 0. 共识结论

**四角色一致：APPROVE WITH CHANGES（有条件同意）。**

- 目标方向正确：`src/tests/spec/docs/root/upstream` 的顶层骨架、modular monolith、ports/adapters、docs lifecycle 都是对的。
- 当前目录组织仍处于 **prototype-grade**：`src` 平铺、`scripts` 混杂、docs sprawl、tests 平铺、spec 不完整、packaging/CI/community 不足。
- **没有任何角色认为这是“纯清理”**：目录重组触及 `src/**`、`scripts/**`、`policies/**`、`.github/workflows/**`、`root/gates.lock`、`root/trust-policy.bundle`，是 **C0/root 迁移**，会改变 gate pin 和签名；如果当成普通 refactor 执行，会让 gate 不可验证。
- 四角色都要求：**先做 truth reconciliation，再做目录迁移；先 extract 再 move；先补 contract/schema/CI，再换目录。**

主观评分（社区认可标准，不是个人可用）：

| 维度 | 评分 | 共识 |
|---|---:|---|
| 顶层目录 | 5.5/10 | 骨架对，但缺少 examples/tools/gate/conformance，README layout 过期 |
| `src` 分层 | 4/10 | 平铺 22+ 模块；domain/ports/application/adapters/cli 未分离 |
| `scripts` | 3.5/10 | 生产 gate 逻辑、CI、运维、研究脚本混在一起；Node/PowerShell 无测试 |
| `docs` | 5/10 | 内容强，但 review/reviews、status/program-status、r0-smoke 重复，无索引 |
| `tests` | 5.5/10 | 356 tests，负例文化好；但平铺、schema 只 parse、无 Node/workflow/install e2e |
| 社区可用性 | 3/10 | 无 install/demo/examples/CoC/issue templates/CHANGELOG；SECURITY 无渠道 |
| **总体** | **约 5/10** | 方向 8/10，执行组织 5/10 |

---

## 1. 四角色投票

| 角色 | 投票 | 核心关切 |
|---|---|---|
| Architect | **APPROVE WITH CHANGES** | 目标树正确；必须加依赖规则/import-linter；不要为每个模块造 port；Node gate 不应叫 tools |
| Code Reviewer | **AGREE WITH CHANGES** | 重组是 C0 迁移，会破坏 gate pin；先 extract 再 move；Node gate 属于 pinned gate，不是 dev tools |
| QA Verifier | **AGREE WITH CHANGES** | 356 tests 不等于 gate 可验证；schema 只 parse；缺 installed-wheel/e2e/workflow/Node/PowerShell gate |
| Repo Guardian | **AGREE WITH CHANGES** | 先做 truth reconciliation（L5 vs R0-only）再动目录；docs 必须一索引一 status；社区文件/SECURITY 渠道缺失 |

**共识**：`APPROVE WITH CHANGES`。没有任何角色投 REJECT，但都拒绝“直接大爆炸搬目录”。

---

## 2. 共同确认的问题（按严重度）

### P0-1：真相不一致，必须先修

- `root/authority.yaml` 仍声明 L5/auto-merge 语义；`policies/change-harness.policy.json` 仍有 L5/risk ceiling 配置。
- 但 `README.md`、`SECURITY.md` 现在是 **R0-only preview**；`docs/roadmap.md` 仍写 L5 all-risk；`docs/program-status.md` 与 `docs/status.md` 互相矛盾。
- `root/authority.yaml` 与 README 的不一致，比目录本身更严重：一个以“verdict computed, not asserted”为卖点的项目，不能有互斥的 trust anchors。
- **动作**：在任何目录迁移前，先做 autonomy/truth reconciliation，并更新 ADR/status/README/roadmap。

### P0-2：目录迁移是 C0/root 迁移，不是 cleanup

- `root/gates.lock` pin 了 verifier/schema/script/workflow digest；`scripts/check_trust_policy.py` 的 allowlist/glob 只匹配一层 `src/change_harness/*.py`、`scripts/*.py`、`scripts/*.mjs`。
- 把文件移入 `domain/ports/application/adapters/cli` 或 `scripts/ci/ops/dev` 会导致：
  - `gate-scripts-present` 失败；
  - 新子目录文件不被 `extra_gate_files` 发现；
  - `gates.lock`/trust-policy 签名失效。
- **动作**：把重组定义成 C0 migration：
  - 保留兼容 facade（如 `verify.py` 继续 re-export）；
  - 递归 pin pattern；
  - 重新生成 `gates.lock`；
  - root 重新签 `trust-policy`；
  - 增加“新子目录未 pin 文件必须 fail”的负例；
  - 一个原子 C0 PR 或 expand/contract 迁移，不能留下红的主干。

### P0-3：生产 gate 逻辑在 `scripts/`，且重复

- `scripts/trusted_evidence.py`（304 行）承担 admission 关键逻辑；`scripts/ci_evidence.py` 重复 `parse_tests`；`scripts/trusted_evidence.py`/`evidence.yml`/`verdict.yml` 重复 base-tree/worktree 逻辑；`src/change_harness/report.py`、`scripts/trusted_evidence.py`、`scripts/ci_evidence.py` 各自拼 evidence/report。
- Tests 通过 `sys.path`/importlib 直接加载 scripts，不是按安装包测试。
- **动作**：先把 gate orchestration 抽到 `src/change_harness/application/`，把 CI/test 执行抽到 adapter；scripts 只保留 argv 薄入口；去重 `parse_tests`/worktree/report builder；增加 installed-wheel 的 e2e。

### P1-1：`src` 平铺，依赖方向不可执行

- 22+ 模块同级，`domain/ports/application/adapters/cli` 混杂；`cli.py` 直接 import concrete adapters；`policy.py` 调 git；`signature.py` 调 cosign；`forge.py` 同时有 port 和 `MemoryForge`。
- **动作**：layered modular monolith；`domain` 无 I/O，`application` 只依赖 domain+ports，adapters 实现 ports，cli 只调用 application；用 import-linter/architecture test 强制。
- **但不要过度**：只为真实 seam 建 port（Forge/Identity/MergeQueue/Policy/Signature/Ledger/Clock），不要给每个模块造 interface。

### P1-2：`scripts` 混杂，Node gate 代码无 package/test

- `scripts/` 混合生产 gate、permit/policy、root ceremony、shadow/parity、plan、trust-policy；Python/Node/PowerShell 三种语言。
- `merge_pr.mjs`、`check_run.mjs`、`verify_oidc.mjs` 是 production gate，不是 dev tools；重复 App/JWT 逻辑，App ID 硬编码，无 `package.json`/Node tests。
- **动作**：
  - `scripts/ci`、`scripts/ops/root`、`scripts/dev` 薄入口；
  - production Node gate 放 `gate/github/`（或 `scripts/github/`），带 `package.json`+lockfile+tests+pin；**不要放 `tools/`**（tools 只给 dev）；
  - PowerShell 明确 Windows-only，放 `scripts/ops/root/`，加 Pester 或跨平台替代。

### P1-3：`docs` 生命周期缺失

- `docs/review/` 单数 vs `docs/reviews/` 复数；`docs/status.md` vs `docs/program-status.md`；`docs/r0-smoke*` 4 份重复；`docs/adr` 只有 0002/0003，没有 0001/index；`docs/reviews/README.md` 的 HEAD 已 stale，且链接了 5 个 untracked 文档。
- README Repository layout 仍写 “src/ CLI skeleton and structural verifier”，遗漏 `scripts/`、`policies/`、`profiles/`、`examples/`、ADR/reviews。
- **动作**：
  - `docs/README.md` 索引 + front matter（status/owner/last_verified/verified_against/supersedes）；
  - `docs/reviews/README.md` 作为唯一 active registry；
  - `docs/reports/` 放 shadow/audit/smoke/release/history；
  - `docs/design/` 只放 active contracts；`docs/operations/` 放 root/secrets/branch/release runbook；
  - 合并 status/program-status；保留 `docs/rfc`；`docs/releases` 可保留；
  - ADR 0001 补 layout，建 ADR index；
  - untracked review docs 先 commit 或删除，再修链接。

### P1-4：`spec` 不完整且不强制执行

- 只有 6 个 schema；attestation/grant/runtime evidence/verification profile/ledger event/upstream pins 都没有。
- `test_schemas.py` 只 parse + 检查 `$schema/title/type`；没有 jsonschema；`policy.py` 已 emit 不在 schema enum 的 `ALLOW_POLICY_ONLY`。
- **动作**：
  - `spec/README.md` 作为 schema registry（ID → file → producer → consumer → owner → validation test）；
  - 补所有 emitted schema 和负例；
  - `spec/conformance/` fixtures（DSSE/in-toto/OPA/GitHub/GitLab）；
  - CI 用 jsonschema 真正 validate，not parse。

### P1-5：tests 平铺，关键 gate 未被测试

- 356 tests 是加分项，但 `trusted_evidence.py` 只测 `parse_tests`；`trusted_tests.py` 无测试；`merge_pr.mjs`/`check_run.mjs`/`verify_oidc.mjs` 无真实测试；无 installed wheel/install/e2e/workflow/actionlint/Pester。
- **动作**：
  - `tests/unit`、`tests/contract`（含 schema）、`tests/integration`、`tests/workflows`、`tests/package`、`tests/e2e`、`tests/fixtures`；`tests/js` 只在有 JS tests 时创建；
  - 加 jsonschema、installed-wheel、temp-git e2e、workflow self-test、Node/PowerShell tests；
  - 不要让七个目录变成空壳；先有 test target，再建目录。

### P1-6：`root`/`policies`/`profiles`/`upstream` 混杂

- `root/` 里放 `*.example.*`；`root/README` 声称有 `revocations/`，实际没有；`authority.yaml`/`apps.yaml` 是 root-owned config，不是 example。
- `policies/` 混 live policy + adopter examples + parity fixtures；`profiles/` 只有 examples；`upstream/` 只有 pins。
- **动作**：
  - `root/` 只保留 anchors + root-owned config；`*.example.*` 移到 `examples/root`；
  - adopter policies/profiles/parity 移到 `examples/adopters` 或 `tests/fixtures`；
  - `upstream/` 增加 README/compatibility/SBOM/decisions；`prior-art` 与 `upstream-adoption` 收敛为一份 canonical + ADR。
  - 更新 policy 分类，避免 `examples/**` 默认 C0、`docs/reports/**` 默认 R0。

### P1-7：社区面与打包不足

- `pyproject` 只有最小 metadata；无 dev deps/optional extras/package data/py.typed/urls/classifiers。
- `Makefile` 只有 test/validate/runtime；CI 无 lint/type/schema/e2e/docs/upstream-check/JS/PowerShell/package。
- 无 CODE_OF_CONDUCT/GOVERNANCE/MAINTAINERS/CHANGELOG/issue templates/Dependabot；SECURITY 无邮箱/Advisory/SLA。
- README 说 “no install path”；无 examples/demo；但 `ch` entry point 已存在。
- **动作**：补齐社区文件、install/demo、CI gates、package data、actionlint。

---

## 3. 共识目标树（修正版）

```text
change-harness/
├── src/change_harness/
│   ├── domain/              # pure values/invariants; no I/O
│   ├── ports/               # only real seams: Forge, Identity, MergeQueue, Policy, Signature, Ledger, Clock
│   ├── application/         # verify, decide, issue, consume, merge, admission, profile
│   ├── adapters/            # github, gitlab, cosign, dsse/intoto, opa, ledger, runtime
│   ├── cli/                 # thin commands
│   └── __init__.py
├── gate/github/             # pinned production Node gate (package.json/lockfile/tests)
├── scripts/
│   ├── ci/                  # thin workflow entrypoints
│   ├── ops/root/            # root ceremony/keys (C0)
│   └── dev/                 # shadow/parity/plan
├── tests/
│   ├── unit/
│   ├── contract/            # includes schema validation
│   ├── integration/
│   ├── workflows/
│   ├── package/             # wheel/sdist/install
│   ├── e2e/                 # temp-git admission/merge
│   ├── fixtures/
│   └── js/                  # only if Node tests exist
├── spec/
│   ├── README.md            # schema registry
│   ├── v0.1/                # all emitted schemas
│   └── conformance/
├── docs/
│   ├── README.md            # Start here / index
│   ├── rfc/
│   ├── adr/                 # 0001.. + README index
│   ├── design/              # active contracts only
│   ├── operations/          # root/secrets/branch/release runbooks
│   ├── reviews/             # active review registry + reports
│   ├── reports/             # shadow/audit/smoke/history
│   ├── releases/
│   ├── status.md            # one canonical status
│   ├── roadmap.md
│   └── plan.json
├── policies/                # canonical/self policy
├── profiles/                # canonical profile examples
├── examples/
│   ├── local/               # mock-forge demo
│   ├── adopters/            # zeren/doc-harness policies/profiles
│   └── root/                # example grants/trustees
├── upstream/
│   ├── README.md
│   ├── pins.yaml
│   ├── compatibility.json
│   ├── sbom/
│   └── decisions/
├── root/                    # real anchors + root-owned config only
├── .github/
│   ├── workflows/
│   ├── actions/
│   ├── ISSUE_TEMPLATE/
│   ├── CODEOWNERS
│   ├── dependabot.yml
│   └── pull_request_template.md
├── Makefile
├── pyproject.toml
├── package.json             # only if Node tools remain
├── README.md
├── README.zh-CN.md
├── CONTRIBUTING.md
├── SECURITY.md
├── CODE_OF_CONDUCT.md
├── GOVERNANCE.md
├── MAINTAINERS.md
├── CHANGELOG.md
└── LICENSE
```

**修正说明：**

- **Node gate 不叫 tools**：`merge_pr.mjs`/`check_run.mjs`/`verify_oidc.mjs` 是 production gate，放 `gate/github/` 或 `scripts/github/`；`tools/` 只给 dev。
- **tests 不要空壳**：先有 target/测试，再建目录；`schema` 可归入 `contract`，不必单独第七类。
- **ports 只给真实 seam**；不要为每个模块造 interface。
- **root 保留 root-owned config**：`authority.yaml`/`apps.yaml` 不是 example，不移动；只移动 `*.example.*`。
- **保持 `docs/rfc` 和 `docs/releases`**；`docs/reports` 放 snapshot/shadow/audit/smoke。
- **policy 必须同步改**：`examples/**`、`docs/reports/**`、`docs/operations/**`、`spec/README.md`、`gate/**` 的分类要明确，否则新目录会默认 C0 或意外 R0。

---

## 4. 执行前置条件（四角色一致）

在移动任何文件前，必须满足：

1. **Truth reconciliation**
   - `root/authority.yaml` + `policies/change-harness.policy.json` 与 README/SECURITY/status/roadmap 的 autonomy 说法一致；
   - 明确 R0-only current 与 L5 target 的边界；
   - 修正 `docs/program-status` vs `status` 的 tests/HEAD 矛盾；
   - 修正 `root/README` 声称存在但实际缺失的 `revocations/`。

2. **C0 migration 计划**
   - 保留 `verify.py` 等兼容 facade；
   - `check_trust_policy` 递归 pattern；
   - 重新生成 `gates.lock`；
   - root 重新签 `trust-policy`；
   - 负例：新子目录未 pin 文件必须 fail；
   - 同一 PR/同一 C0 序列完成 workflows/scripts/tests 路径更新。

3. **Destination map**
   - 22 个 `src` 模块、所有 `scripts`、所有 docs 逐个映射到目标目录；不能写 “etc.”；
   - `MemoryForge` -> `tests/fakes`；
   - `parse_tests`/evidence builder/worktree 逻辑去重。

4. **Contract/QA 前置**
   - 补所有 emitted schema + `spec/README` registry；
   - `jsonschema` 真正 validate；
   - installed-wheel/e2e/workflow/Node/PowerShell gates；
   - CI 调用 Makefile targets，不只跑 unittest。

5. **Docs lifecycle**
   - `docs/README` + front matter；
   - 一个 status；一个 review registry；
   - historical/snapshot 分离；
   - commit 或删除当前 untracked review docs，修好链接。

6. **Community baseline**
   - CoC/GOVERNANCE/MAINTAINERS/CHANGELOG/issue templates/Dependabot/actionlint；
   - SECURITY 真实渠道；
   - install/demo/examples。

---

## 5. 迁移阶段（共识）

### Phase 0：真相与护栏（不移动文件）

- 修 autonomy/truth 矛盾；一个 status；更新 review registry HEAD/last_verified；commit/delete untracked review docs。
- 加 layout ADR（0001）、`docs/README`、`docs/adr/README`、`docs/design/README`。
- 加 `import-linter` or architecture test、`docs-check`、`upstream-check` stub；CI 先跑 lint/type/schema/jsonschema。
- 修 CODEOWNERS：删 `/core/gate/`，覆盖 `src/`、`scripts/`、`policies/`、`profiles/`、`tests/`；solo ownership 写进 GOVERNANCE。

### Phase 1：docs/tests/scripts 边界

- 合并 `docs/review` -> `docs/reviews`；`status`/`program-status` 合一；`r0-smoke*`/shadow/audit -> `docs/reports/`。
- tests 先加 fixtures/contract/schema/e2e，再按层移动；`MemoryForge` -> tests/fakes。
- scripts 生产逻辑抽到 `src`；scripts 变薄；Node 移到 `gate/github` + package.json/tests。
- 更新 Makefile/CI 调用新 targets。

### Phase 2：src 分层与 root/examples 分离

- 逐步移动 `src/change_harness/*` -> domain/ports/application/adapters/cli；保留 re-export shim；每步 tests 绿。
- 移动 `root/*.example.*`、adopter policies/profiles/parity -> examples；root 只留 anchors/config。
- 重新生成 gates.lock、root re-sign；负例验证未 pin 新文件 fail。
- 更新 workflows/scripts/tests 路径；不要留下红的主干。

### Phase 3：社区/打包/CI 硬化

- `examples/local` mock forge + `make demo`；README install path；`pip install -e .` quickstart。
- pyproject dev deps/package data/py.typed/urls/classifiers；Makefile lint/typecheck/schema/e2e/docs/upstream-check/demo。
- CoC/GOVERNANCE/MAINTAINERS/CHANGELOG/issue templates/Dependabot/actionlint/Pester/Node tests。
- 只有在这些之后，才宣称 community-ready。

---

## 6. 不要做的事

- 不要大爆炸搬目录；这是 C0 migration，不是 cleanup。
- 不要为了“社区好看”引入 microservices/多仓库；v0.1 是 layered modular monolith。
- 不要为每个模块造 port；只为真实 seam。
- 不要把 production Node gate 放 `tools/`；`tools` 只给 dev。
- 不要创建空 tests 目录；先有 test target/fixtures。
- 不要移动 `root/authority.yaml`/`apps.yaml` 当 example；它们是 root-owned config。
- 不要在没有 policy 更新的情况下把 examples/docs/reports 放进新目录；默认 C0 会让示例不可改。
- 不要链接 untracked review docs 到 canonical registry；先 commit 或删除。
- 不要让 review/status docs 作为普通 R0 自动合并；truth docs 需要更强证据/审批。
- 不要用“加人工 per-PR review”解决；目标是 agent-native/human-out-of-loop。
- 不要在并行 agent 正在改文件时直接 `git mv`；先 claim/冻结/one writer。

---

## 7. 验收标准

社区/架构完成的 Definition of Done：

- [ ] 新贡献者可 `pip install -e .`、运行 `make test`/`make lint`、跑 `examples/local` demo。
- [ ] `src` 分层清楚，import-linter 通过；domain 不 import adapter/cli。
- [ ] `scripts` 只含薄入口/ops/dev；生产逻辑在 `src` 或 pinned `gate/github`。
- [ ] `tests` 有 unit/contract/integration/workflows/package/e2e/fixtures；jsonschema 真正 validate；Node/PowerShell 有测试。
- [ ] `spec` 覆盖所有 emitted schema；`spec/README` 是 registry；conformance fixtures 存在。
- [ ] `docs` 一索引、一 status、一 review registry；历史/active 分离；README layout/docs links 不再过期。
- [ ] `root` 只有 anchors/config；examples 在 `examples/`；`root/README` 与文件一致。
- [ ] `upstream` 有 pins/compatibility/SBOM/decisions；CI `upstream-check` 对 pending fail。
- [ ] `gates.lock`/trust-policy 与当前树一致；C0 迁移有 root 签名；新子目录未 pin 文件 fail。
- [ ] `.github` CODEOWNERS 与 policy 一致；无 `/core/gate/`；社区文件完整；SECURITY 有真实渠道。
- [ ] 没有 untracked review docs 被 canonical registry 链接；review registry 的 HEAD/last_verified 准确。
- [ ] CI required checks 覆盖 lint/type/schema/e2e/docs/upstream/JS/package，而不只是 unittest。

---

## 8. 一句话共识

**四角色一致认为：目标目录和架构方向正确，但不能当作“整理文件”执行；必须先做 truth reconciliation 和 C0 pin 迁移设计，先 extract 再 move，先补 schema/tests/CI，再做目录重组。** 做完这些，它才配得上“架构优秀的社区工程”；否则只是把 prototype 放进更漂亮的目录。
