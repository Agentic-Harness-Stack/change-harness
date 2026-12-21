# Page audit: docs/design/verification/keyless-signing-mode.md

Base: `2420fd8a0bd0c2a3ae38415185190f331d1ffddb`
Lifecycle: mixed
Audit state: claims-extracted
Doc reader: kilo (batch1-doc-4)
Code verifier: pending

## Claims

| ID | Quote / line | Claim type | Presented as | Evidence | Status | Drift hint |
|---|---|---|---|---|---|---|
| C1 | "状态：已实现并经真实环境验证" L3 | status | current | candidate: `src/change_harness/verification/keyless.py`, `tests/test_keyless.py` | pending | ambiguous with C35: the page also says the private POC cannot be independently reproduced |
| C2 | "ADR 0045 note: ACA/evidence envelopes must use this Sigstore bundle v0.3 and PAE convention, or an embedded DSSE envelope only when the verifier enforces its type/PAE. Do not add a second crypto verifier or a custom envelope." L7-9 | requirement/schema | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/evidence/dsse.py` | pending | - |
| C3 | "mode C 的外部签名能力优先采用 Sigstore keyless，不自建 SoftHSM + thin HTTP signer。" L12 | design/behavior | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C4 | "reviewer 身份锚定在稳定的 OIDC 工作负载身份上，签名材料是标准 Sigstore bundle。" L12 | behavior/authority | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/identity.py` | pending | - |
| C5 | "该模式已在独立测试仓库端到端跑通（签名、identity 验证、篡改拒绝、错误身份拒绝）。" L12 | status/verification | historical | candidate: none in this repo (private POC); characterization only at `tests/test_keyless.py` | pending | not independently reproducible from this repo per C35 |
| C6 | "固定密钥模式保留，作为 air-gap 或自有信任根场景的并列选项。" L14 | capability | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/custody/registry.py` | pending | - |
| C7 | "两种模式互斥，由 seat-registry 中每个 binding 的字段显式选择。" L14 | schema/behavior | current | candidate: `src/change_harness/custody/registry.py`, `scripts/check_admission_inputs.py` | pending | ambiguous: C34 says cross-mode selection within one admission is not enforced |
| C8 | "固定密钥模式把信任锚放在一把长期私钥上，密钥泄露会波及全部历史签名；keyless 模式去掉长期私钥，把信任锚放在工作负载 OIDC 身份加透明日志上。" L18 | design/behavior | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C9 | "\| 信任锚 \| 本地固定公钥，key_id=sha256(公钥) \| Fulcio 根 + OIDC identity 白名单 + Rekor \|" L24 | schema/behavior | mixed | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/custody/registry.py` | pending | - |
| C10 | "\| 私钥 \| 长期存在，需保管轮换 \| 无长期私钥，短证书约 10 分钟 \|" L25 | behavior/timing | mixed | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C11 | "\| 验证材料 \| 公钥 + raw sig \| Sigstore bundle（证书 + Rekor inclusion + 时间戳） \|" L26 | schema | mixed | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C12 | "\| 网络 \| 离线，`--insecure-ignore-tlog` \| 在线默认；可用 bundle + trusted-root 离线 \|" L27 | behavior | mixed | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C13 | "\| 注册内容 \| binding.key_id（公钥哈希） \| binding.identity（OIDC SAN URI） \|" L28 | schema | mixed | candidate: `src/change_harness/custody/registry.py`, `spec/` schemas | pending | - |
| C14 | "keyless 产物直接使用标准 Sigstore bundle。签名对象是 DSSE 的 PAE 字节，`cosign sign-blob` 对该字节做 blob 签名，bundle 的内容类型为 `messageSignature`（不是 `dsseEnvelope`）：" L34 | behavior/schema | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/evidence/dsse.py` | pending | - |
| C15 | "mediaType：`application/vnd.dev.sigstore.bundle.v0.3+json`" L36 | schema/version | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C16 | "顶层 `messageSignature`：`messageDigest` 与 `signature`（base64 原始签名）" L37 | schema | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C17 | "顶层 `verificationMaterial`：`certificate.rawBytes`、`tlogEntries`、`timestampVerificationData`" L38 | schema | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C18 | "签名覆盖 PAE，而 PAE 已包含 payloadType、payload 与两者长度，因此类型混淆、拼接攻击与 payload 篡改都被签名约束，安全语义与原生 DSSE envelope 等价。" L40 | behavior/security | current | candidate: `src/change_harness/evidence/dsse.py`, `src/change_harness/verification/keyless.py` | pending | - |
| C19 | "选择 blob-over-PAE 而非 `dsseEnvelope` 是为了复用现有注入端口（signer 输入 PAE、输出 raw signature，见 D4），不重构 DSSE 层。" L40 | design/behavior | current | candidate: `src/change_harness/evidence/dsse.py`, `src/change_harness/verification/verify.py` | pending | - |
| C20 | "Rekor 中条目的哈希是 `Hash(PAE(payloadType, payload))`，与现有 DSSE 的 PAE 口径一致。" L42 | behavior/schema | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/evidence/dsse.py` | pending | - |
| C21 | "目标运行时对齐 cosign v3.x：v3 默认产出新格式 bundle，且修复了 v2 默认路径下 Rekor 条目校验的安全缺陷（补丁版本 v2.6.2/v3.0.4）。" L44 | version/behavior | target | candidate: `src/change_harness/verification/keyless.py` (cosign invocation) | pending | - |
| C22 | "legacy bundle（顶层 `base64Signature`/`cert`）保留在线验证兼容，但 `--trusted-root` 仅支持新格式，因此离线场景必须使用新格式 bundle。" L44 | behavior/compatibility | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C23 | "`identity`：字符串，精确的 OIDC SAN URI，例如 `https://github.com/ORG/REPO/.github/workflows/REVIEW.yml@refs/heads/main`" L50-51 | schema | current | candidate: `src/change_harness/custody/registry.py`, `spec/` schemas | pending | - |
| C24 | "一个 binding 必须恰好提供 `key_id` 或 `identity` 之一，同时提供或都不提供都判失败。" L55 | schema/validation | current | candidate: `src/change_harness/custody/registry.py`, `scripts/check_admission_inputs.py` | pending | - |
| C25 | "registry 仍由 root 签名，identity 注册因此是 root 授权行为，不被 PR 动态修改。" L56 | authority | current | candidate: `scripts/root_sign_registry.py`, `src/change_harness/custody/registry.py` | pending | - |
| C26 | "验证时用证书 SAN 里的 identity 与 binding.identity 做精确匹配，不接受子串匹配。" L57 | behavior | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C27 | "keyid 取 `sha256(identity)` 的十六进制，作为该身份在 bundle 内的稳定句柄。" L63 | schema | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C28 | "真正的信任判定不依赖 keyid，而依赖证书链、Rekor 与 identity 精确匹配。keyid 仅用于日志关联和去重。" L64 | behavior/security | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C29 | "现有 dsse、registry、verify_quorum 的签名与验证均为注入式 callable，核心数据流不变。新增两个实现类，分别满足现有端口形状。" L68 | architecture | current | candidate: `src/change_harness/evidence/dsse.py`, `src/change_harness/verification/verify.py`, `src/change_harness/custody/registry.py` | pending | - |
| C30 | "在线模式：cosign 从 TUF 自动获取 Fulcio/Rekor 信任根。" L72 | behavior | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C31 | "离线模式：预置 `trusted_root.json`，用 `--trusted-root` 验证；该文件需人工或供给层定期更新，不依赖实时 TUF。" L73 | behavior | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C32 | "试点 LegacyPilot on GitHub：默认 keyless，reviewer workflow 路径受 gates.lock 摘要锁定，与 identity 精确绑定形成闭环。" L77 | behavior/authority | target | candidate: `.github/workflows/`, `root/gates.lock`, deployment config (LegacyPilot pilot) | pending | - |
| C33 | "离线/自有根：保留 key 模式。" L78 | capability | current | candidate: `src/change_harness/verification/keyless.py`, `src/change_harness/custody/registry.py` | pending | - |
| C34 | "不允许在同一 binding 混用；**一次 admission 内跨模式合并计数目前尚未强制**（`check_admission_inputs` 的 seat 选择可混用），这是待实现约束。" L79 | behavior/gap | current | candidate: `scripts/check_admission_inputs.py` | pending | - |
| C35 | "“2026-11-25 真实环境验证”是历史记录；POC 仓为私有，当前仓库无法独立复现该声明。" L80 | status/verification | historical/unknown | candidate: none in this repo (private POC) | pending | - |
| C36 | "满足 dsse 端口：输入 PAE 字节，输出 `(keyid, raw_sig)`。" L86 | design/schema | target | candidate: `src/change_harness/verification/keyless.py` | pending | pseudo-code only ("非业务实现") |
| C37 | "class KeylessSigner: ... run cosign sign-blob <pae> --bundle <bundle> [--trusted-root r] --yes ... assert bundle certificate SAN == identity ... return (sha256(identity), decode_signature(bundle))" L89-96 | design/behavior | target | candidate: `src/change_harness/verification/keyless.py` | pending | pseudo-code only; uses `assert` in the snippet |
| C38 | "满足 verify_quorum 端口：输入 Attestation，输出 bool。" L101 | design/schema | target | candidate: `src/change_harness/verification/keyless.py` | pending | pseudo-code only |
| C39 | "class KeylessVerifier: ... identity = read SAN from attestation bundle certificate ... if identity != expected_identity: return False ... run cosign verify-blob <pae> --bundle <bundle> --certificate-identity <identity> --certificate-oidc-issuer <oidc_issuer> [--trusted-root r] ... return exit_code == 0" L104-113 | design/behavior | target | candidate: `src/change_harness/verification/keyless.py` | pending | pseudo-code only |
| C40 | "def select_verifier(binding, ...): if binding.identity is not None: return KeylessVerifier(binding.identity, ...) if binding.key_id is not None: return KeyVerifier(binding.key_id, ...) raise ConfigurationError(\"binding must declare identity or key_id\")" L118-124 | design/behavior | target | candidate: `src/change_harness/custody/registry.py`, `scripts/check_admission_inputs.py` | pending | pseudo-code only |
| C41 | "dsse.create_envelope / verify_envelope：端口形状不变，替换注入实现。" L129 | architecture | current | candidate: `src/change_harness/evidence/dsse.py` | pending | - |
| C42 | "verify_quorum 的 signature_verifier：注入 KeylessVerifier。" L130 | architecture | current | candidate: `src/change_harness/verification/verify.py` | pending | - |
| C43 | "check_admission_inputs 的 registry_verifier 与 attestation verifier：按 binding 类型选择。" L131 | architecture | current | candidate: `scripts/check_admission_inputs.py` | pending | - |
| C44 | "identity.normalize_oidc_claims：已能把 GitHub OIDC 归一化为 Principal，直接复用，不新建身份模块。" L132 | behavior/path | current | candidate: `src/change_harness/identity.py` | pending | - |
| C45 | "identity 精确到 workflow 文件路径加受保护分支，必须配合 gates.lock 锁定 workflow 摘要，否则替换 workflow 即可冒用身份。" L136 | security/behavior | current | candidate: `root/gates.lock`, `.github/workflows/`, `src/change_harness/verification/keyless.py` | pending | - |
| C46 | "Rekor 公开记录 repo/workflow 名，私有仓库名称仍会出现在公开透明日志，属已知隐私代价。" L137 | security | current | candidate: external Rekor transparency log | pending | - |
| C47 | "离线 trusted-root 会过期，不更新会导致验证失败或信任陈旧根；需纳入供给层更新流程。" L138 | behavior/operations | current | candidate: `src/change_harness/verification/keyless.py`, supply-layer update process | pending | - |
| C48 | "keyless 依赖运行环境能取得 OIDC token，且网络可达 Fulcio/Rekor（离线模式除外）。" L139 | behavior/dependency | current | candidate: `src/change_harness/verification/keyless.py` | pending | - |
| C49 | "真实 reviewer workflow（`ralf003/ch-keyless-poc`，cosign v3.1.5）产出新格式 bundle，证书 SAN 精确等于 workflow identity，正例 `Verified OK`。" L143 | verification/version | historical | candidate: none in this repo (private POC) | pending | - |
| C50 | "离线验证：在无网络命名空间（`unshare -rn`，DNS 与外部连接均不可达）内，仅用 `--trusted-root trusted_root.json` 与 bundle 完成验证，结果为 True；不带 trusted-root 时因无法访问 TUF 失败，确认全程无网络。" L144 | verification/command | historical | candidate: `src/change_harness/verification/keyless.py`, `tests/test_keyless.py` | pending | - |
| C51 | "`check_admission_inputs` 加载 identity binding 的完整 evaluate 流程返回 `ok: True`；篡改 payload、错误 identity、破坏 bundle、缺失 bundle 四个负例均 fail-closed 拒绝。" L145 | verification/behavior | historical | candidate: `scripts/check_admission_inputs.py`, `tests/test_keyless.py` | pending | - |
| C52 | "实测中发现并修复一个真实缺陷：`_bundle_signature` 原路径只匹配虚构的嵌套 `base64Signature`，无法解析真实 cosign 输出的 `messageSignature.signature` 字符串；已扩展多格式提取，并在单元测试中加入真实 v3 与 legacy 格式用例。" L146 | behavior/status | historical | candidate: `src/change_harness/verification/keyless.py`, `tests/test_keyless.py` | pending | - |
| C53 | "扩展 seat-registry schema 与校验，支持 identity 与 key_id 互斥。（已完成）" L150 | status/schema | current | candidate: `src/change_harness/custody/registry.py`, `spec/` schemas | pending | - |
| C54 | "实现 KeylessSigner / KeylessVerifier 并补单元测试。（已完成）" L151 | status/capability | current | candidate: `src/change_harness/verification/keyless.py`, `tests/test_keyless.py` | pending | - |
| C55 | "在测试仓库用真实 reviewer workflow 复跑，再接入 check_admission_inputs。（已完成）" L152 | status | current | candidate: `scripts/check_admission_inputs.py`, private POC workflow | pending | - |
| C56 | "验证离线 trusted-root 路径。（已完成）" L153 | status | current | candidate: `src/change_harness/verification/keyless.py`, `tests/test_keyless.py` | pending | - |
| C57 | "在 LegacyPilot 试点切换默认 keyless。（待启动）" L154 | status | target | candidate: deployment config for LegacyPilot pilot | pending | - |

## Scope notes

- Current portions: the page opens with "状态：已实现并经真实环境验证" (L3) and D1-D5 present the bundle format, registry field, keyid convention, injection ports, and trust-root handling as the chosen/live approach.
- Target portion: D6 (L77) is a pilot target; "目标运行时对齐 cosign v3.x" (L44) is target; the component pseudocode (L82-124) is explicitly "伪代码，非业务实现" (pseudo-code, not business implementation) and must not be verified as shipped code; the final rollout item "在 LegacyPilot 试点切换默认 keyless" (L154) is target/pending.
- Historical: verification results L141-146 and the POC caveat L80 describe a 2026-11-25 run in a private POC repository (`ralf003/ch-keyless-poc`); they are not independently reproducible from this repository.
- Ambiguity: "两种模式互斥" (L14) is scoped to a single binding, while L79 states cross-mode counting within one admission is not yet enforced; the Code Verifier should treat these as separate claims.
- Ambiguity: C1 "已实现并经真实环境验证" conflicts in strength with C35 "当前仓库无法独立复现该声明"; both are recorded as presented.
