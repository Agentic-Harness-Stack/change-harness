# CI 跳过测试的处置：`test_root_keygen_is_usable` 案例分析

Status: 待决策
Date: 2026-12-05
Affected: `tests/test_root_keygen_is_usable.py`（#565 引入）

## 现状

```python
@unittest.skipUnless(shutil.which("node"), "node is required to run the keygen")
class CeremonyKeyIsUsableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cosign = find_cosign()
        if cls.cosign is None:
            raise unittest.SkipTest("cosign is not available")
```

**CI runner 没有 cosign → 整个类跳过 → trusted-test harness 报 `skipped cases` → gate 拒绝。**

## 这个测试要防的是什么

`root_keygen.mjs` 曾经输出 stock PKCS#8 PEM。`cosign sign-blob` 只接受
`ENCRYPTED SIGSTORE PRIVATE KEY` 信封。结果：**每个按文档跑 ceremony 的部署都产不出可用密钥。**

Zeren 因此绕道用了别处的身份镜像，一周没人发现。

**这个测试是唯一直接问「ceremony 产出的密钥，产品自己的签名器能用吗」的地方。**

## 为什么不能靠 fixture 解决

三种方案的实际覆盖范围：

| 方案 | 能防 | 不能防 |
|---|---|---|
| 保持跳过（现状） | 无 | 一切 |
| 提交 golden 密钥比对格式 | 输出格式漂移 | **签名器是否接受** |
| CI 提供 cosign | 全部 | — |

**关键：原来的 bug 是「格式看着对但签名器不接受」。golden file 只能比对我记录过的字节，抓不到这一类。**

**而且 golden 本身来自 keygen 的输出——而 keygen 需要 cosign。要造 golden 就得先有 cosign。**

## 为什么不能靠「标记为 allowed skip」解决

**如果允许这个类跳过，就等于承认「CI 里不验证 ceremony 密钥可用性」。**

**那么同样的 bug 可以再发生一次，CI 依然全绿。**

**这正是 2026-12-05 教训文件里那条：一个会静默跳过的测试，比没有测试更糟。**

## 可行方向

### 方向 1：CI 提供 cosign（唯一完整方案）

```
在 trusted-test job 里安装 cosign（或复用 ceremony job 已下载的那份）
保留现有跳过条件作为本地开发的降级
```

**代价：** 改 workflow（C0 变更），需重新 pin `gate_workflows_digest`

**收益：** 真正覆盖「签名器接受」这一条

**风险：** 引入外部二进制下载依赖，需要固定版本与校验和（ceremony job 已有此模式）

### 方向 2：把「需要 cosign」变成一条显式的 CI 断言

```
在 CI 里断言 cosign 必须存在：
  没有 cosign → 直接失败，并说明「本次未验证 ceremony 密钥可用性」
取代静默跳过
```

**代价：** 小，不动 workflow 结构

**收益：** 把「没验证」变成可见的红，而不是隐藏的绿

**不收益：** 仍然没验证，只是诚实地说没验证

**这条更符合当前 gate 的语义：它报 `skipped cases` 就是在说这件事。**

### 方向 3：两者都做

**方向 2 先落地（诚实化），方向 1 排进基础设施待办（真验证）。**

## 建议

**方向 3。**

理由：方向 1 是基础设施变更，需要小禾/老登定「CI 是否允许下载外部二进制」；方向 2 是纯测试改动，可以立刻让问题可见而不扩大信任面。

**在方向 1 落地前，方向 2 保证同一类 bug 不会再静默通过。**

## 附带发现：`change-harness/verdict` 结果不稳定

同一 commit `a1fb185` 上，verdict 在 02:13 与 02:17 两次都是 failure，而在 `79d61b6` 上 success。

**差异不在代码，在于 runner 是否有 cosign。** 第 11 条理由明确写 `cosign is not available`。

**一个会随机红的检查有两个问题：**

1. 红的时候理由误导（指向测试跳过，实际是环境）
2. 不红的时候被当成「检查过了」

**它目前不是必需检查，不阻塞合并。但它的输出不该被当作证据。**
