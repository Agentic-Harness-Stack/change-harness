# Keyless Signing Mode (mode C via Sigstore)

状态：设计 spec，未编码
日期：2026-11-25

## 结论

mode C 的外部签名能力优先采用 Sigstore keyless，不自建 SoftHSM + thin HTTP signer。reviewer 身份锚定在稳定的 OIDC 工作负载身份上，签名材料是标准 Sigstore bundle。该模式已在独立测试仓库端到端跑通（签名、identity 验证、篡改拒绝、错误身份拒绝）。

固定密钥模式保留，作为 air-gap 或自有信任根场景的并列选项。两种模式互斥，由 seat-registry 中每个 binding 的字段显式选择。

## 要解决的本质问题

让 attestation 的作者身份可被独立验证，不信任任何进程的自报布尔值，同时把私钥暴露面降到最低。固定密钥模式把信任锚放在一把长期私钥上，密钥泄露会波及全部历史签名；keyless 模式去掉长期私钥，把信任锚放在工作负载 OIDC 身份加透明日志上。

## 两种信任模型对比（基于现有代码事实）

| 维度 | key 模式（现有） | keyless 模式（本设计） |
|---|---|---|
| 信任锚 | 本地固定公钥，key_id=sha256(公钥) | Fulcio 根 + OIDC identity 白名单 + Rekor |
| 私钥 | 长期存在，需保管轮换 | 无长期私钥，短证书约 10 分钟 |
| 验证材料 | 公钥 + raw sig | Sigstore bundle（证书 + Rekor inclusion + 时间戳） |
| 网络 | 离线，`--insecure-ignore-tlog` | 在线默认；可用 bundle + trusted-root 离线 |
| 注册内容 | binding.key_id（公钥哈希） | binding.identity（OIDC SAN URI） |

## 设计决策

### D1 信任材料采用 Sigstore-native bundle，不自创封装

keyless 产物直接使用标准 Sigstore bundle：

- mediaType：`application/vnd.dev.sigstore.bundle.v0.3+json`
- `verificationMaterial`：certificate、tlogEntries、timestampVerificationData
- `dsseEnvelope`：标准 in-toto DSSE，单签名，payloadType 为 `application/vnd.in-toto+json`

不在标准 DSSE envelope 内塞证书，也不自定义"envelope 加外挂字段"。Rekor 中 HashedRekord 的哈希是 `Hash(PAE(payloadType, payload))`，与现有 DSSE 的 PAE 口径一致。

### D2 seat-registry 增加 identity 字段，与 key_id 互斥

现有 binding 字段扩展一个可选项：

- `identity`：字符串，精确的 OIDC SAN URI，例如
  `https://github.com/ORG/REPO/.github/workflows/REVIEW.yml@refs/heads/main`

规则：

- 一个 binding 必须恰好提供 `key_id` 或 `identity` 之一，同时提供或都不提供都判失败。
- registry 仍由 root 签名，identity 注册因此是 root 授权行为，不被 PR 动态修改。
- 验证时用证书 SAN 里的 identity 与 binding.identity 做精确匹配，不接受子串匹配。

### D3 key_id 在 keyless 下重定义为身份标识

keyless 没有固定公钥，DSSE envelope 的 keyid 不再是公钥哈希。约定：

- keyid 取 `sha256(identity)` 的十六进制，作为该身份在 bundle 内的稳定句柄。
- 真正的信任判定不依赖 keyid，而依赖证书链、Rekor 与 identity 精确匹配。keyid 仅用于日志关联和去重。

### D4 新增 KeylessSigner / KeylessVerifier，复用现有注入端口

现有 dsse、registry、verify_quorum 的签名与验证均为注入式 callable，核心数据流不变。新增两个实现类，分别满足现有端口形状。

### D5 信任根管理

- 在线模式：cosign 从 TUF 自动获取 Fulcio/Rekor 信任根。
- 离线模式：预置 `trusted_root.json`，用 `--trusted-root` 验证；该文件需人工或供给层定期更新，不依赖实时 TUF。

### D6 模式选择

- 试点 Zeren on GitHub：默认 keyless，reviewer workflow 路径受 gates.lock 摘要锁定，与 identity 精确绑定形成闭环。
- 离线/自有根：保留 key 模式。
- 不允许在同一 binding 混用，也不允许在一次 admission 内跨模式合并计数。

## 组件设计（伪代码，非业务实现）

### KeylessSigner

满足 dsse 端口：输入 PAE 字节，输出 `(keyid, raw_sig)`。

```
class KeylessSigner:
    def __init__(identity, cosign, trusted_root=None): ...
    def __call__(pae_bytes) -> (keyid, raw_sig):
        write pae_bytes to temp file
        run cosign sign-blob <pae> --bundle <bundle> [--trusted-root r] --yes
        # 不带 --key，由环境 OIDC 自动换短证书
        assert bundle certificate SAN == identity
        return (sha256(identity), decode_signature(bundle))
```

### KeylessVerifier

满足 verify_quorum 端口：输入 Attestation，输出 bool。

```
class KeylessVerifier:
    def __init__(expected_identity, oidc_issuer, cosign, trusted_root=None): ...
    def verify(attestation) -> bool:
        identity = read SAN from attestation bundle certificate
        if identity != expected_identity: return False
        run cosign verify-blob <pae> --bundle <bundle> \
            --certificate-identity <identity> \
            --certificate-oidc-issuer <oidc_issuer> \
            [--trusted-root r]
        return exit_code == 0
```

### registry 选择逻辑

```
def select_verifier(binding, ...):
    if binding.identity is not None:
        return KeylessVerifier(binding.identity, ...)
    if binding.key_id is not None:
        return KeyVerifier(binding.key_id, ...)
    raise ConfigurationError("binding must declare identity or key_id")
```

## 接入点映射（不改核心）

- dsse.create_envelope / verify_envelope：端口形状不变，替换注入实现。
- verify_quorum 的 signature_verifier：注入 KeylessVerifier。
- check_admission_inputs 的 registry_verifier 与 attestation verifier：按 binding 类型选择。
- identity.normalize_oidc_claims：已能把 GitHub OIDC 归一化为 Principal，直接复用，不新建身份模块。

## 安全边界与风险

1. identity 精确到 workflow 文件路径加受保护分支，必须配合 gates.lock 锁定 workflow 摘要，否则替换 workflow 即可冒用身份。
2. Rekor 公开记录 repo/workflow 名，私有仓库名称仍会出现在公开透明日志，属已知隐私代价。
3. 离线 trusted-root 会过期，不更新会导致验证失败或信任陈旧根；需纳入供给层更新流程。
4. keyless 依赖运行环境能取得 OIDC token，且网络可达 Fulcio/Rekor（离线模式除外）。

## 待验证项

1. KeylessSigner 在真实 reviewer workflow 中产出的 bundle 与本设计字段完全一致。
2. 离线模式用固定 trusted-root 验证 bundle，确认全程无网络请求。
3. 现有 check_admission_inputs 加载 keyless binding 的端到端行为，确认 fail-closed 负例齐全。

## 实施顺序

1. 扩展 seat-registry schema 与校验，支持 identity 与 key_id 互斥。
2. 实现 KeylessSigner / KeylessVerifier 并补单元测试。
3. 在测试仓库用真实 reviewer workflow 复跑，再接入 check_admission_inputs。
4. 验证离线 trusted-root 路径。
5. 在 Zeren 试点切换默认 keyless。
