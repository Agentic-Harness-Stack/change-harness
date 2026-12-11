# gh-aw Adoption Runbook

- 状态：Phase 0 advisory only
- 关联：`docs/design/hosts/gh-aw-integration.md`、`docs/adr/0008-gh-aw-agent-execution-adoption.md`
- 前置：ADR/root/C0 批准前不得启用 R1、signing、quorum 或 merge authority

## 不允许的事

- 不在 PR-triggered workflow 放 `REVIEWER_KEY` 或任何 `CHANGE_HARNESS_*` signing key；
- 不让 gh-aw merge/create PR/push branch；
- 不让 gh-aw check-run 成为 required check；
- 不让 detection 成为 authority；
- 不在 signer 中 checkout/execute PR head；
- 不使用 `pull_request_target`；
- 不把 root/App/evidence/permit keys 放 ECS agent runner。

## Phase 0：keyless advisory reviewer

### 1. 安装固定版本

不要用 `gh extension install github/gh-aw` 作为 pin。使用固定 release asset + SHA-256/SBOM，并断言版本不在 blocked range。

```bash
gh aw version
# must be a fixed safe release, not main/latest
```

### 2. 源文件

把 `examples/gh-aw/doc-harness-reviewer.md` 放到 consumer 的：

```text
.github/workflows/doc-harness-reviewer.md
```

源文件必须保持：

- `permissions: contents: read`；
- `network.allowed: []`；
- `strict: true`；
- 无 secrets；
- safe-output 只允许 upload-artifact + advisory create-check-run；
- 无 merge/create PR/push/APPROVE。

### 3. 静态门禁

```bash
python tools/gh_aw/check_workflow.py .github/workflows/doc-harness-reviewer.md --json
```

必须 `ok: true`。CI 应 fail closed；该检查不是 authority，只是 Phase 0 guard。

### 4. 编译与 lock drift

```bash
gh aw compile --strict --validate
git diff --exit-code -- .github/workflows
```

- `.github/workflows/*.md`、`*.lock.yml` 是 C0；`.github/aw/actions-lock.json` 是 R2 元数据；
- `gh aw upgrade` 是 root/integrator 操作；
- 编译/lock 变更需要 root/C0 审批。

### 5. 运行结果

Phase 0 只允许：

- keyless reviewer artifact；
- `gh-aw-review-advisory` check-run；
- PR comment/UX。

不允许：

- signed attestation；
- quorum；
- permit；
- merge。

## Phase 1：main-controlled signer（ADR 后）

- 新 `workflow_run` workflow，`permissions: id-token: write`，`environment: admission`；
- checkout `refs/heads/main` only，`persist-credentials: false`；
- 下载 reviewer artifact，校验 schema/subject/registry/lock/run；
- 从 protected environment/KMS/HSM 取 per-seat key；
- 生成 signed attestation artifact；
- 不 merge、不 write PR、不 approve。

## ECS

- Phase 0 reviewer 可以用 ECS self-hosted runner，但必须：
  - non-root、ephemeral；
  - `$RUNNER_TEMP`；
  - egress firewall enabled 或 fail closed；
  - 无 secrets/keys；
  - `runs-on` + `runs-on-slim` 显式设置；
  - ARC DinD / EC2 Docker；Fargate 不支持 systemd/Docker socket；Cloud Hypervisor 不适合自托管。
- signer/merge/verify 继续在 main-controlled hosted/protected runner；不要放 ECS。

## 验收

- [ ] static checker ok；
- [ ] compile/lock drift clean；
- [ ] agent job 无 secrets/write；
- [ ] advisory check 不是 required；
- [ ] 无 merge/PR write；
- [ ] Phase 0 不影响 R1/quorum；
- [ ] ADR/root 批准后才进入 Phase 1。
