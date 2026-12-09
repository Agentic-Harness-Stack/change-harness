# ADR 0008: Adopt gh-aw as GitHub Agent Execution Substrate

- 状态：Proposed
- 日期：2026-11-25
- 关联：`docs/design/hosts/gh-aw-integration.md`、`docs/design/research/upstream-adoption.md`、`docs/design/admission/role-contract.md`、`docs/design/architecture/runtime-contract.md`

## 背景

doc-harness 要实现 human-out-of-loop 的 GitHub 变更推进。change-harness 已经负责 admission、evidence、permit、ledger、quorum 和 merge authority，但自研 agent sandbox、多 engine adapter、safe outputs、workflow compiler 和 action pin 会重复建设，并扩大攻击面。

`github/gh-aw`（MIT）提供：

- Markdown/frontmatter → GitHub Actions `.lock.yml` 编译；
- read-only agent job、sandbox、network allowlist；
- safe-outputs 写边界；
- threat detection；
- Copilot/Claude/Codex/Gemini/Pi engines；
- custom safe-output jobs/scripts/actions；
- self-hosted runner 规范。

## 决策

**Adopt gh-aw as the GitHub agent-execution substrate; do not replace change-harness admission.**

- gh-aw 只运行 reviewer/agent 流程，产出 keyless structured artifact；
- change-harness 在 main-controlled signer 中校验并签 attestation；
- change-harness 继续持有 policy/evidence/quorum/permit/exact tree/ledger/required check/merge；
- gh-aw 的 merge、APPROVE、check-run、detection 不是 authority；
- 签名 key 不在 PR-triggered workflow；
- attestation signer 不 checkout/execute PR head。

## 影响

- 新增长期 GitHub agent execution plane；
- 新增 C0 资产：`.github/workflows/*.md`、`*.lock.yml`、`.github/aw/**`、actions-lock、`upstream/pins.yaml`；
- 改变 `upstream-adoption.md` 中 gh-aw 的 post-v0.1/M5 定位；
- R1 仍受 `docs/operations/r1/r1-readiness.md` 的 blockers 约束，本 ADR 不是恢复 R1 的捷径。

## 前置条件

1. 本 ADR 经 root/C0 批准；
2. `upstream/pins.yaml` 加入完整、非占位 pin（MIT、commit、digest、SBOM、owner、expiry、compatibility、conformance、fallback/exit）；
3. `gh-aw` 安全版本 >= 首个不受 advisory 影响的版本，且不在 blocked range；
4. main-controlled signer + protected environment/KMS/HSM；
5. workflow static scanner + lock drift + negative tests；
6. Phase 0 advisory shadow，无 merge authority；
7. R1 readiness 完成前不启用 R1 enforce。

## 后果

正向：

- 复用成熟 sandbox/safe outputs/engine/compiler；
- 减少自研重复；
- 统一 GitHub agent 写边界；
- reviewer artifact 可进入 change-harness quorum。

负向/风险：

- gh-aw 实验性、有 security advisory；
- GitHub-only；
- generated lock C0 增加审批面；
- custom safe-output 与 signer 是新的特权边界；
- 需要持续 pin/upgrade/advisory 监控。

## 多角色评审

- Architect：AGREE WITH CHANGES（签名移出 PR workflow；拆分 port）
- Security/Code Reviewer：BLOCK as written（PR job key/subject/raw output）
- QA Verifier：CONDITIONAL（safe-output wiring、lock/conformance/negative）
- Repo Guardian：BLOCK/REQUEST CHANGES（upstream scope/C0/ADR/pin）

v2 设计已收敛；提交 root 审批前仍需重新评审。
