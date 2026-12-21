# 无密钥根的退役：设计

> Historical/design snapshot. Not current enforcement; see ADR 0037/0040.


Status: historical design; classification code exists in `src/change_harness/root/root_establishment.py`, but v0.1 does not grant this recovery path (ADR 0040).
Date: 2026-12-05
Related: #299 (LegacyPilot), #590 (lifecycle doc), #594 (compromised), #595 (evidence tool). ADR 0031 supersedes the LegacyPilot premise; the path remains deferred/quarantined.

## 问题

一个部署声明了根，但从未生成私钥。现在要换根：

```
classify()  →  recovery 路径要求 root/recovery.sig
            →  旧根私钥不存在，永远签不出来
            →  tampering
            →  无解
```

**LegacyPilot 就是这个情形。** `zeren-root-2026-11` 的 `trustees.yaml` 写着
`key_custody: same-user-encrypted-file`，但那把私钥从未生成（#299 自述「本仓库
第一次真正的 ceremony」在 2026-12-04，晚于 2026-11-26 的根声明）。

## 关键的架构事实（已核实）

**换根本身不需要根签名。** `verify.py:635-639` 写明：

> A root establishment is the one C0 class whose approval cannot be a root
> signature: it is the change that installs the key. It is admitted by the
> classifier instead - an owner actor, the establishment path allowlist, both trees
> present, and a declaration when a root is being retired.

**所以不存在循环依赖。** 问题是分类器内部有一条规则假设「旧根总能签名」。

## 不是新增例外，是补一个缺失的形态

现有的三个形态：

| 形态 | 条件 | 判定 |
|---|---|---|
| genesis | base 无根 | GENESIS，owner 授权 |
| recovery | base 有根，head 不同，**有旧根签名** | RECOVERY |
| tampering | 其余 | TAMPERING |

**缺的第四个：**

| 形态 | 条件 | 判定 |
|---|---|---|
| **retirement-without-key** | base 有根，head 不同，**无旧根签名**，且声明 `kind: lost-key` | 需 owner 授权 + 留痕 |

## 安全论证

**问题：这和「攻击者偷了旧密钥后换根」怎么区分？**

**答：区分不了，也不该指望区分。**

**所以这条路径的安全性只能来自两件事：**

```
① owner 权限
   攻击者要拿到仓库 owner 权限才能走这条路
   这和 genesis 的门槛完全相同

② 不可否认的留痕
   每次走这条路都写进 ledger，永久可查
   "某年某月某日，owner X 声明根 Y 的密钥已不可用，换成 Z"
```

**结论：这条路径在安全等级上等于 genesis，不是降级。**

**因为 genesis 装新根时也没有任何签名可验，靠的也是 owner 权限。**

## 但 ① 不是自动成立的 —— 必须改两处

**`classify_for_actor():279-280` 现在只对 GENESIS 查 owner：**

```python
if verdict.kind != GENESIS:
    return EstablishmentVerdict(**verdict.as_kwargs())   # 直接返回，不查 owner
```

**它的 docstring:265-273 解释了为什么这样安全：**

> "properties of the trees" is only enough for a recovery because the trees carry a
> signature by the outgoing root... A recovery is admitted on the old root's
> signature, never on a login.

**所以：无签名的 recovery 既没有签名、又不查 owner，就等于没有任何授权依据。**

**必须两处一起改：**

```
① classify()        识别出 RETIREMENT_WITHOUT_KEY 这个类别
                    但不自己放行（它没有 actor 信息）

② classify_for_actor()  对这个类别，像 GENESIS 一样查 owner
                        查不到或为假 → OWNER_NOT_ESTABLISHED
```

**只改 ① 不改 ②，就是开后门。这条必须写进实现清单。**

## 与 genesis 的唯一实质差别

**genesis 的位置没有既有保护可丢；退役的位置有一根「声称存在但签不出来」的根。**

**所以退役必须额外记录：**

- 旧根的指纹
- 旧根从未签署任何东西的证据（可用 #595 的取证工具产出）
- owner 的明确声明

**这些不改变判定逻辑，只增加审计事实。**

## 实现位置

```
root_establishment.py
  _declaration_signature_error 的调用处
  → 现在：缺 sig 直接返回错误
  → 改为：缺 sig 时，若 kind == lost-key，返回 RETIREMENT_WITHOUT_KEY
          （不是放行，是标记类别，等 actor 检查）

  classify_for_actor
  → 现在：只有 GENESIS 查 owner
  → 改为：GENESIS 和 RETIREMENT_WITHOUT_KEY 都查 owner
```

**判定条件（全部满足）：**

```
1. declaration.kind == "lost-key"
2. base 钉了根，head 钉了不同的根
3. root/recovery.sig 不存在
4. declaration.policy_digest == base 树策略的摘要   ← 已有检查
5. declaration.signature_digest == 自身 commitment 的摘要   ← 已有检查
6. actor 是 owner                              ← 已有机制
7. declaration.reason 非空                     ← 已有检查
```

**第 1-3 条是新条件，4-7 已经存在。**

## 必须拒绝的情形

| 情形 | 为什么 |
|---|---|
| kind 不是 lost-key（比如 compromised） | compromised 意味着泄漏，那有更严的要求（#594 已实施） |
| 有 recovery.sig 但验不过 | 有签名却验不过 = 篡改，不是丢弃 |
| base 没有根 | 那是 genesis，不是退役 |
| head 和 base 同根 | 没有换根 |
| actor 不是 owner | 和 genesis 同级门槛 |
| policy_digest 不匹配 | 声明没绑定到被退役的策略 |

## 留痕

**不需要新文件。** 走这条路径时：

```
ledger 事件本来就记为 MERGED，带 permit_id
#591 之后还会带 root_key_id（对这条路径是 null，因为没有根参与）
```

**额外在 permit 里记录（`permit.establishment` 已有字段）：**

```json
"establishment": {
  "kind": "retirement-without-key",
  "outgoing_fingerprint": "11:c9:...",
  "incoming_fingerprint": "a9:9e:...",
  "reason": "<declaration.reason>",
  "owner": "<actor>"
}
```

**这是 metadata，不改判定，但让事后审计能回答「谁在什么时候做了这个决定」。**

## 不做的事

```
× 不改 ESTABLISHMENT_PATHS 白名单
× 不加新签名机制
× 不引入 activation.json 这类可伪造的文件
× 不让 classify() 读 consumer 的 ledger
× 不把「从未激活」做成自动判定
```

## 验证计划

```
① 变异测试：去掉 classify_for_actor 里的 owner 检查
   → 测试必须红（无 owner 也能换根 = 后门）
② 变异测试：允许 compromised 走这条路 → 测试必须红
③ 变异测试：有 recovery.sig 也走这条路 → 测试必须红
④ 真实数据：#299 的两棵树 + owner 授权 → RETIREMENT_WITHOUT_KEY，admitted
⑤ 反例：owner 为 None / authority 返回 None → OWNER_NOT_ESTABLISHED
⑥ 反例：kind 改成 compromised → 必须拒绝
⑦ 反例：有 recovery.sig 但验不过 → 必须仍是 TAMPERING
```

## 对 LegacyPilot 的适用

**实现并合入后，LegacyPilot 走的是：**

```
#299（补完 recovery.json）
  → classify 判定为 retirement-without-key
  → owner 权限通过
  → gate 放行
  → 正常合并，全程不关保护
```

**这才是「按规范做」的正确形态。**
