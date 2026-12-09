# 2026-12-08 Overnight Readiness

> Historical point-in-time record; not current authority. See ADR 0040/0041-0044.


- 日期：2026-12-08（CST）
- 基线：`7b93270`（`214aa7a` + independent-review fixes，已 commit）
- 范围：OSS 引入收口、CI 安全基线、OPA shadow/bundle 准备、`merge_group` exact-tree、R0 preview 可推广性评估
- 关联：`docs/design/research/oss-integration-backlog.md`、`docs/reviews/archive/0002-open-source-integration-review.md`

> 这是一次工作区观测报告，不是 release approval。签名 evidence、permit 消费和 required verdict 仍然是合并的必要条件。

## 1. 结论

**R0 candidate after independent-review fixes; not yet promoted. R1+ remains blocked.**

- OSS P0 inventory gaps：**0**（只表示 pin/manifest/conformance 清单完整，不等于 production proof）。
- 上游注册表：**15 个 pin**（2 production + 13 experimental）。
- Workflow pin findings：**0**；`upstream_watch`：**0 findings**。
- 全量测试：clean commit `b90f071` **3439 OK（8 skipped）**；pre-commit working tree **3493 OK**。
- Independent review found must-fix issues; the follow-up working-tree fixes address the code-owned ones. Push/CI and root/R1 remain. 
- 详见 §2.2 和 §7。

## 2.2 Independent review findings (2026-12-08)

Three read-only sub-agent reviews were run against `214aa7a`: security/correctness
(BLOCK), architecture/necessity (component hardening, not promotion-ready), and
adopter experience (needs fixes).

**Fixed in `b90f071`**

- `merge_group` now checks out the trusted queue base, not the candidate tree,
  and fetches the candidate commit as data; the checker can no longer be
  replaced by the PR.
- `review-security` no longer receives `id-token`/`attestations` write; SBOM
  attestation moved to a push-only `attest-sbom` job.
- `supply_chain_audit.py` fails closed on missing OSV results/groups/severity and
  on a missing/malformed license policy.
- OPA shadow now compares against the Python authority, not just the static
  corpus.
- `merge_group_check.py` prefers `git merge-tree --write-tree` (ort semantics)
  with the old read-tree path only as a fallback.
- cosign manifest/runbook and upstream-watch failure behavior are aligned.
- admission inputs now use the PR base (`$BASE`), matching trusted_evidence;
  the old `HEAD^` binding could fail normal multi-commit PRs.

**Still open (must-fix before promotion)**

- Gate classification still puts `.github/**`, `scripts/**`, `policies/**` in R2
  while the design says C0; this invalidates the pinned-gate claim.
- Admission base is fixed in `7b93270`; still needs CI/canary proof.
- README/pilot/adopter path needs product fixes; counts/claims must be updated.
- Pin commit/digest verification remains manual; `gates.lock.gate.commit` is
  stale; `integration_readiness` treats a textual repo match as pinned.

## 2. 已可推广的能力（candidate）

| 能力 | 证据 |
|---|---|
| R0-only preview 的准入/证据/permit/ledger 路径 | 全量测试通过；`docs/operations/start/pilot.md` |
| cosign 安全升级 | `v3.1.6`，commit/digest pin；现有 trust-policy bundle 验证通过 |
| Action SHA pin + 回归 guard | `integration_readiness.py --fail-on-workflow`；4 个 mutable action 已修 |
| CI 静态/安全审查 | actionlint 1.7.12、gitleaks 8.30.1、zizmor 1.33.1 binary（advisory）、Regal 0.43.0、Conftest 0.71.1 |
| SBOM/CVE/许可证 | Syft 1.57.2 + OSV 2.7.1；high/critical gate；SBOM `purl` license policy |
| OPA shadow | `policy.rego` 50/50 parity；OPA tests 9/9；CI bundle build + bundle parity |
| `merge_group` exact-tree | new workflow + `scripts/merge_group_check.py`；conflict/stale/tree mismatch fail-closed |
| 上游更新吸收 | weekly `upstream-watch.yml` + `tools/upstream_watch.py` |
| 私有仓库 posture | weekly Scorecard 2.6.0，`publish_results: false`，SARIF artifact |
| Review connector scaffold | OCR advisory connector + JSON/SARIF conformance；不改变 authority |
| Runner egress audit | harden-runner deferred：org Actions allowlist 导致 `ci` startup_failure，PR 未接线 |
| Test report interop | CTRF 0.3.0 validate + JUnit conversion；JUnit 仍是 gate baseline |
| Dependency updates | Existing Dependabot weekly config covers pip and GitHub Actions；SHA bumps need version comments/pin review |
| Transparency clarity | `docs/design/verification/transparency-modes.md` + `tools/verify_sigstore_bundle.py` explicit offline/online; online not enabled |

## 2.1 R1 registry/attestation machinery proof

`python3 scripts/ops/r1/r1_e2e.py` was run with ephemeral keys and exited **0**:

- positive: two independent seats accepted, registry signature verified, authority set bound;
- no private material in the registry or attestations;
- negative cases rejected: unsigned registry, wrong key id, duplicate seat, self-review, stale head, duplicate principal.

This proves the in-tree R1 registry/attestation/quorum machinery. The live R1
still requires root-signed production keys/registry; see §3.

## 3. 明确阻塞（需要 root / 外部计划）

1. **OPA authority 切换**
   - 已具备：bundle build/sign/verify 工具、bundle parity、signed-bundle 计划。
   - 阻塞：root 持有签名 key；需要 root 生成/保管 signed OPA bundle，并完成 rollback canary。当前 Python classifier 仍是 authority。

2. **R1 live reviewer quorum**
   - 已有：seat registry schema/loader、attestation/quorum 代码、`r1_doctor.py`、reviewer independence 检查。
   - 阻塞：没有 root-signed `root/seat-registry.json` 和 per-agent keys；`r1_doctor.py` 会 fail-closed。R1 不能声称可用。

3. **GitHub artifact attestation**
   - 已准备 `actions/attest-build-provenance` v4.2.2 pin/manifest，但 **未接入 PR CI**：private Team 仓库可用性未确认，PR CI 因 `ci` startup failure 已移除该 job。
   - 状态：P2 deferred；cosign 仍是签名路径。

4. **dependency-review**
   - 当前 org Team + 仓库 `code_security: disabled`；private Team repo 需要 GitHub Code Security。
   - 状态：P2 defer，不参与 P0。

5. **Grype**
   - OSV 已是主扫描器；Grype 仅在需要容器/OS 镜像覆盖时启用。
   - 状态：P2 defer。

6. **Sigstore transparency**
   - evidence/permit/report 仍使用 `--insecure-ignore-tlog=true`；在线 Rekor inclusion 和长期 timestamp 未启用。
   - 这是 offline/受限环境的明确选择，不是完成态。

7. **`merge_group` required check / auto-revert**
   - exact-tree workflow 已存在；还需要在 ruleset 把 `exact-tree` 设为 required，并实现合并后 regression/auto-revert。

8. **zizmor blocking**（详见 `docs/operations/history/zizmor-triage.md`）
   - 本机已构建 zizmor 1.33.1 并审计：29 个 high/medium/low findings，其中 template-injection、github-app、github-env、workflow_run 触发等需要 workflow 信任边界重构。
   - 当前保持 advisory；不能在未处理 findings 前声称 blocking。

## 4. 已验证命令

本地单命令 promotion gate：`make promotion-check`（readiness/pins/trust/workflows/docs/plan）；CI 的 `promotion-check` job 运行同一 target。说明见 [`docs/operations/gate/promotion-checklist.md`](../../operations/gate/promotion-checklist.md)。

```bash
python3 tools/integration_readiness.py --root . --json          # 0 P0 gaps
python3 tools/live_pins.py --root .                             # OK
python3 upstream/upstream_check.py                              # ok, 4 expected git-pin digest warnings
PYTHONPATH=src python3 scripts/check_trust_policy.py ...        # OK
python3 scripts/check_workflow_boundaries.py --root .           # PASS (11 workflows)
actionlint ...                                                  # 0
gitleaks dir . --config .gitleaks.toml                          # no leaks
python3 tools/opa_shadow.py --opa <opa>                          # 50/50
opa test policies/parity                                        # 9/9
python3 scripts/ops/opa_bundle.py build ... + opa_shadow --bundle ...  # 50/50 bundle parity
regal lint policies/parity                                      # 0
conftest test spec/admission/conformance/policy/conftest/{c0,r0}.json ...        # C0 deny, R0 allow
python3 tools/supply_chain_audit.py ...                         # 0 blocking CVE/license
python3 -m unittest discover -s tests                           # clean commit: 3434 OK; pre-commit tree: 3487 OK
```

全量测试需要现代 `git`（`init -b`）和 `jq`；本机使用临时 `git 2.56.1` / `jq 1.8.2` 环境。CI 的 `ubuntu-latest` 具备这些工具。

## 5. 推荐下一步

Root 操作步骤已整理在 [`docs/operations/root/root-handoff.md`](../../operations/root/root-handoff.md)。

1. Root 在离线环境签署 OPA bundle 和 `root/seat-registry.json`，然后跑 R1 canary/rollback。
2. 在 merge-queue ruleset 中把 `exact-tree` 设为 required；实现 post-merge regression/auto-revert。
3. 确认 private repo attestation 可用性后设置 `ENABLE_ATTESTATIONS=true`。
4. 按 `docs/operations/gate/merge-group.md` 与 `docs/design/research/oss-integration-backlog.md` 推进 P1。
5. 先 triage zizmor 的 29 个 findings，再讨论 blocking；不要直接关闭所有规则。

## 6. Pre-final audit (2026-12-08 03:07 CST)

| Check | Result |
|---|---|
| `make promotion-check` | EXIT 0 |
| `integration_readiness` | P0 gaps 0; workflow findings 0 |
| `upstream_watch` | 15 pins; 0 findings |
| actionlint | EXIT 0 |
| gitleaks | EXIT 0 (no leaks) |
| OPA shadow | 50/50 |
| OPA tests | 9/9 |
| Regal | EXIT 0 |
| Conftest | C0 deny (EXIT 1, expected), R0 allow (EXIT 0) |
| supply-chain audit | 0 CVE/license blocking findings |
| targeted unittest | 194 OK (latest targeted run) |
| full unittest | clean commit 3439 OK, 8 skipped；pre-commit tree 3493 OK |

Known expected warnings: `upstream_check` reports 6 non-production `kind: git` pins without an
artifact digest; these are format/action references, not artifact binaries.

## 7. Final status (2026-12-08 04:37 CST)

**Status: R0 candidate; not promoted. Root/R1 and CI/remote blockers remain.**

Achieved:

- OSS P0 gaps 0; 15 pins; workflow findings 0; `upstream_watch` 0 findings.
- Clean commit `b90f071` full suite **3439 OK (8 skipped)**; pre-commit tree **3493 OK**; `make promotion-check` EXIT 0.
- cosign 3.1.6; actionlint/gitleaks; harden-runner deferred (org Actions allowlist); OPA shadow 50/50 + tests 9/9 + bundle build/parity; Regal/Conftest; Syft/OSV SBOM+CVE+license; Scorecard; merge_group exact-tree; CTRF; in-toto Statement CLI; transparency-mode verifier; existing Dependabot config.

Blocked (no unblocked implementation remains):

1. Root-signed OPA bundle + authority switch/rollback.
2. Root-signed `root/seat-registry.json` + per-agent keys for live R1 quorum.
3. Online Sigstore transparency/Rekor inclusion + timestamp.
4. Ruleset required-check for `exact-tree` and merge-queue auto-revert.
5. Private-repo GitHub attestation/dependency-review plan decisions.
6. zizmor blocking requires the C0 workflow-hardening triage.
7. Grype remains P2 (OSV is primary).

Waiting longer does not create root keys or change external plan decisions; the
30-minute loop is stopped here to avoid status-only churn. See
[`docs/operations/root/root-handoff.md`](../../operations/root/root-handoff.md) for the
root actions that unblock items 1–2.
