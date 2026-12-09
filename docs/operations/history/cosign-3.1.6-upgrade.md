# Cosign 3.1.4 → 3.1.6 security upgrade

- 状态：**Applied 2026-12-07**；待 CI canary 验证
- 日期：2026-12-07
- 发现来源：`python3 tools/upstream_watch.py --root .`
- 关联：D-21、cosign 安全升级任务（见 `docs/design/research/oss-integration-backlog.md`）

## 为什么

`upstream/pins.yaml` 固定的 `sigstore/cosign v3.1.4` 落在四个已发布 advisory 的受影响范围内（`<= 3.1.5`）：

- GHSA-m887-h3mp-ww97：旧 attestation 格式大小写不敏感，签名验证与策略执行可能看到不同 payload。
- GHSA-vv3j-mww7-7h5p：旧 attestation 格式的 RFC3161 timestamp 可能被错误地用于后加签名。
- GHSA-2x42-5f92-cm4x：本地 OCI registry 可被篡改。
- GHSA-8984-84r5-8mvx：`cosign verify` 未要求 `cosign sign` 生成的 predicate type。

修复版本：`3.1.6`。2026-12-07 之前上述 workflow 仍下载并校验 `v3.1.4`；本升级已改为 `v3.1.6`。

## 目标值

- version：`3.1.6`
- ref：`v3.1.6`
- linux-amd64 digest：`sha256:318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6`
- 校验：`cosign_checksums.txt` 已交叉确认该 SHA。

## 变更（必须同一 C0 变更）

1. `upstream/pins.yaml`：`sigstore-cosign` 的 `version`/`ref`/`digest`/`last_verified`/`expires` 更新；digest 用上面的值，`last_verified: 2026-12-07`，`expires` 建议 60 天（如 `2027-02-05`）。
2. 替换 5 处下载 URL 与 5 处 sha256 校验：
   - `.github/workflows/verdict.yml:349-350,901-902`
   - `.github/workflows/change-harness-enforce.yml:536-537,1430-1431`
   - `.github/workflows/ci.yml:252-253`
3. 重新计算并更新 `root/gates.lock` 的 `gate_workflows` digest；这一步必须由 root 用离线流程完成，agent 不单独改 C0。
4. 更新文档中的版本引用：`docs/design/history/a1-evidence.md`、`docs/design/research/upstream-adoption.md`。
5. 若 `upstream/compatibility.json` 记录 cosign 版本，改为 `3.1.6`。

## 验证

```bash
curl -fsSL -o /tmp/cosign https://github.com/sigstore/cosign/releases/download/v3.1.6/cosign-linux-amd64
echo "318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6  /tmp/cosign" | sha256sum -c -
/tmp/cosign version
make upstream-check
python3 tools/live_pins.py --root .
python3 tools/upstream_watch.py --root . --today 2026-12-07
```

再跑 ceremony-dryrun / evidence-permit canary，确认 `verify-blob`、keyless bundle、permit/report 验证路径都通过。

2026-12-07 本地 smoke：

- 用 3.1.6 验证现有 `root/trust-policy.bundle`：`Verified OK`。
- 用 `signing-config create --no-default-*` + `sign-blob` + `verify-blob --insecure-ignore-tlog=true` 跑通新签名/验证。
- `tools/live_pins.py`、`upstream_check.py`、`check_trust_policy.py`、`check_workflow_boundaries.py` 均通过。


## 回滚

恢复旧 pin/workflow digest 与 `root/gates.lock`，保留旧 cosign 二进制；重新跑 canary。由于四个 advisory 是 medium 且涉及 attestation 验证语义，回滚只应作为短期止血，并记录原因。

## 备注

`--insecure-ignore-tlog=true` 仍存在于 evidence/permit/report 路径；升级 cosign 不会自动解决 transparency 缺口；见 `docs/design/research/oss-integration-backlog.md` 的 Rekor/timestamp 任务。
