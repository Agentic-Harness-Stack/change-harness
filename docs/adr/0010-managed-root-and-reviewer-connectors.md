# ADR 0010: Managed Root Custody and Reviewer Connectors

- 状态：Withdrawn by ADR 0040 (2026-12-09); managed root/keychain is not a v0.1 product.
- 日期：2026-11-25
- 关联：ADR 0005、ADR 0006、ADR 0007、ADR 0009、`docs/design/adoption/provisioning-and-onboarding.md`、`docs/design/admission/r1-live-admission.md`

## 背景

Provisioning 的目标是“一条命令、最多两次授权、一个 recovery phrase”。但最新 proposal 同时引入：

- managed root：root key 从 recovery phrase 派生并封存在本地 keychain/TPM/encrypted file；
- KiloCodeConnector 作为默认 reviewer；
- “已有 GitHub 身份，no second key required”。

这与 ADR 0006（本地 agent 与 operator 同用户，路径/DPAPI 不是边界）以及 reviewer 需要内容签名 attestation 的事实冲突。

## 决策

### Root custody

- 默认 **managed**：自动探测 OS keychain（macOS Keychain / Windows DPAPI / Linux libsecret），一键启用 keychain 条目；TPM 是增强，不是必需。
- 同用户 OS keychain 是便利封装，不是对本地 agent 的安全边界。没有独立非 Administrator principal/VM/external signer 时，必须显式选择：
  - 带风险标注的同用户 keychain；或
  - high-assurance offline/HSM/threshold；或
  - 暂缓 onboarding。
- 不允许静默把同用户 keychain 当安全区。
- v0.1 为 1-of-1；2-of-3 是升级，不改变 admission 语义。
- root 只用于 onboarding、seat registry/trust policy、revocation/freeze、C0-critical；不进入 per-PR evidence/review/permit/merge 路径。

### Reviewer content signing

- Default connector modes：
  - **B**：agent runtime 自持/调用独立 content signer；
  - **C**：external KMS/HSM/external signer。
- **A**（工具持有 sealed key）不是默认；只能用于单个 seat 且用户显式知情。
- GitHub token、GitHub App authentication key 不是 content-signing key，不能作为 attestation。
- “No second key” 只有在 connector 已暴露独立 hosted/OIDC-fed content signer 时成立；这是事实，不是推断。
- 公开 Kilo 文档（2026-01）未提供独立 content signer 或 per-seat 公钥；Kilo connector 必须在 onboarding 中自动 provision 一把独立 B/C content-signing key，不能复用 GitHub/LLM 身份。该 key 进入 root-signed registry 前，Kilo connector 只能 advisory，R1 保持 blocked。
- Connector 只能来自 root-signed allowlist，带 digest/owner/version；不能 merge、approve 或读其他 seat key。

### R1 semantics

- R1 = **1 registered reviewer + hidden/verification**；不承诺 pairwise/strong independence。
- 一个 reviewer 无法证明 author 身份不同；author/self-review 不在信任模型内（ADR 0009）。
- R2 才要求 2 个 reviewer attestations in distinct seats（independence claimed，verified only with supporting evidence）；R3 2 + root grant。

### Provisioning experience

- North star 改为：**one command, up to two authorization consents, one recovery phrase**。
- adjudicator 和 merger 保持两个 App、两次授权 consent；不合并为单 App。

## 后果

正向：

- 默认 root 不再落在本地 agent 可读路径；
- reviewer key 不冒充 GitHub token；
- R1 语义诚实；
- 职责分离保留。

代价：

- managed 默认自动探测 OS keychain；TPM 不是必需；若只有同用户 keychain，必须显式选择风险模式或 high-assurance；
- 没有该环境时必须显式选择 offline 或风险模式；
- Kilo connector 在接口核实前不可用；
- onboarding 最多两次 App consent。

## 开放项

- Kilo 独立 content-signing key 的 per-seat/rotation/revocation 实现（公开文档未提供，需在 onboarding 中自动 provision B/C key）；
- 独立 principal/VM/external signer 在 Windows/ECS 的可执行实现；TPM 仅为可选增强；
- 2-of-3 root 的后续升级路径。
