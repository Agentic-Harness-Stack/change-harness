# Page audit: docs/operations/pilots/gh-aw-adoption.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed (Phase 0 advisory runbook + Phase 1 target)
Audit state: claims-extracted
Doc reader: batch3-doc-4 (Doc Reader)
Code verifier: unassigned

## Scope notes

- The page is a Chinese-language adoption runbook; quotes are reproduced verbatim.
- Phase 0 is advisory-only; Phase 1 is explicitly gated on ADR/root approval and is not current behavior.
- No code agreement is assessed; Evidence lists candidate implementation surfaces only.

## Claims

| ID | Quote / line | Claim type | Presented as | Candidate implementation surface | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|---|
| C01 | "- 状态：Phase 0 advisory only" (L3) | status | current | gh-aw adoption state | — | pending | Advisory only; no authority. |
| C02 | "- 前置：ADR/root/C0 批准前不得启用 R1、signing、quorum 或 merge authority" (L5) | authority/precondition | current | adoption gate | — | pending | Four capabilities blocked before approval. |
| C03 | "- 不在 PR-triggered workflow 放 `REVIEWER_KEY` 或任何 `CHANGE_HARNESS_*` signing key；" (L9) | permission/prohibition | current | PR-triggered workflow policy | — | pending | Named reviewer/signing key classes. |
| C04 | "- 不让 gh-aw merge/create PR/push branch；" ... "- 不让 gh-aw check-run 成为 required check；" ... "- 不让 detection 成为 authority；" (L10-L12) | permission/authority | current | gh-aw job permissions and required-check setup | — | pending | Three authority prohibitions. |
| C05 | "- 不在 signer 中 checkout/execute PR head；" ... "- 不使用 `pull_request_target`；" ... "- 不把 root/App/evidence/permit keys 放 ECS agent runner。" (L13-L15) | permission/prohibition | current | signer workflow; ECS runner | — | pending | Three placement/execution prohibitions. |
| C06 | "不要用 `gh extension install github/gh-aw` 作为 pin。使用固定 release asset + SHA-256/SBOM，并断言版本不在 blocked range。" (L21) | procedure/security | current | gh-aw install/pin path | — | pending | Pin by fixed asset plus digest/SBOM, not extension install. |
| C07 | "gh aw version" ... "# must be a fixed safe release, not main/latest" (L24-L25) | command/status | current | gh-aw version check | — | pending | Version must be fixed, not main/latest. |
| C08 | "把 `examples/gh-aw/doc-harness-reviewer.md` 放到 consumer 的：" ... ".github/workflows/doc-harness-reviewer.md" (L30-L34) | path | current | reviewer workflow source/destination | — | pending | Exact source and consumer destination paths. |
| C09 | "- `permissions: contents: read`；" ... "- `network.allowed: []`；" ... "- `strict: true`；" ... "- 无 secrets；" ... "- safe-output 只允许 upload-artifact + advisory create-check-run；" ... "- 无 merge/create PR/push/APPROVE。" (L38-L43) | permission/schema | current | reviewer workflow source invariants | — | pending | Six required source-file properties. |
| C10 | "python tools/gh_aw/check_workflow.py .github/workflows/doc-harness-reviewer.md --json" (L48) | command/path | current | `tools/gh_aw/check_workflow.py` | — | pending | Must print `ok: true`; CI should fail closed; check is not authority (L51). |
| C11 | "gh aw compile --strict --validate" ... "git diff --exit-code -- .github/workflows" (L56-L57) | command/timing | current | gh-aw compile and lock-drift check | — | pending | Compile validation followed by clean-diff assertion. |
| C12 | "- `.github/workflows/*.md`、`*.lock.yml`、`.github/aw/actions-lock.json` 都是 C0；" ... "- `gh aw upgrade` 是 root/integrator 操作；" ... "- 编译/lock 变更需要 root/C0 审批。" (L60-L62) | authority/path | current | C0 file set; upgrade path | — | pending | Three C0 classes and the root/integrator-only upgrade. |
| C13 | "Phase 0 只允许：" ... "keyless reviewer artifact；" ... "`gh-aw-review-advisory` check-run；" ... "PR comment/UX。" ... "不允许：" ... "signed attestation；" ... "quorum；" ... "permit；" ... "merge。" (L66-L77) | behavior/permission | current | Phase 0 outputs | — | pending | Three allowed outputs; four disallowed outcomes. |
| C14 | "- 新 `workflow_run` workflow，`permissions: id-token: write`，`environment: admission`；" ... "- checkout `refs/heads/main` only，`persist-credentials: false`；" ... "- 下载 reviewer artifact，校验 schema/subject/registry/lock/run；" ... "- 从 protected environment/KMS/HSM 取 per-seat key；" ... "- 生成 signed attestation artifact；" ... "- 不 merge、不 write PR、不 approve。" (L81-L86) | workflow/permission | target (Phase 1) | Phase 1 signer workflow | — | pending | Six requirements; gated on ADR/root/C0 approval. |
| C15 | "Phase 0 reviewer 可以用 ECS self-hosted runner，但必须：" ... "non-root、ephemeral；" ... "`$RUNNER_TEMP`；" ... "egress firewall enabled 或 fail closed；" ... "无 secrets/keys；" ... "`runs-on` + `runs-on-slim` 显式设置；" ... "ARC DinD / EC2 Docker；Fargate 不支持 systemd/Docker socket；Cloud Hypervisor 不适合自托管。" (L90-L96) | permission/behavior | current (Phase 0 ECS constraints) | ECS runner configuration | — | pending | Five constraints plus host-capability notes. |
| C16 | "- signer/merge/verify 继续在 main-controlled hosted/protected runner；不要放 ECS。" (L97) | authority/placement | current | signer/merge/verify runner placement | — | pending | Three workloads excluded from ECS. |

## Findings

- Not judged. C13 and C15 are Phase 0 constraints; C14 is explicitly Phase 1 target.
- Doc-internal consistency: C13 disallows "signed attestation" in Phase 0, while C14 targets a signed attestation artifact only after Phase 1 approval.
- Design/implementation conflict (if any): not assessed here.
- Target claim that is correctly not implemented: Phase 1 signer workflow (C14) is target-only.

## Proposed disposition

- `drift_type`: pending code verification
- `design_disposition`: pending
- `repair_target`: none
- `owner_decision`: no
- Next action: code verifier checks the static checker, workflow source/destination, C0 file classification, and Phase 0 output restrictions.
