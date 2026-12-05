# 根身份生命周期状态机

Status: 设计提案，待 ADR 化
Date: 2026-12-05
Baseline: `8868809` (2026-12-05 07:46 +0800)

## 为什么需要状态机

现有实现只回答一个问题：*这个 PR 是不是一次合法的根建立？*

它把世界分成 genesis、recovery、tampering 三种。但一个部署的根身份会经历
多个阶段，而每个阶段的**同一个操作**含义不同——同样是"提交一份新根"，在未激活
的部署里是初始化，在已激活的部署里是换根，在私钥泄露的部署里是应急撤销。

**用一套规则去判所有阶段，就会出现"某个阶段没有出口"的情况。** 今天 Zeren
撞上的正是这个：它有 `root/` 文件（不是 genesis），却签不出旧根签名（不是
recovery），于是两条路都走不通。

**状态机的意义不是"判断部署属于哪一类"，而是"每一类都有出口"。**

## 先修正三处对现状的误判

设计之前必须把"代码实际做什么"钉死，否则后面全建在错的假设上。以下三条都
经过代码核对。

### 误判一：`kind: compromised` 已被接受，但什么都没做

```
root_establishment.py:913
    if declaration.get("kind") not in ("lost-key", "compromised"):
        return "... kind must be lost-key or compromised"
```

**这是全代码库中 `compromised` 唯一被读取的地方。** 之后：

- 没有 epoch bump
- 没有 permit 吊销
- 与 `lost-key` 走完全相同的 `RECOVERY` 分支

**而 `docs/adr/0028-root-recovery.md:107-110` 写着：**

> a `compromised` recovery **revokes outstanding permits by bumping `epoch`
> in `root/gates.lock`**

**文档承诺了，代码没做。** 这比"没有路径"更危险：它让下一个审查者以为
泄露场景已经处理，从而不再检查。

**结论：泄露后的换根，今天和正常轮换是同一条代码路径，没有任何区别。**

### 误判二：激活（activation）在 recovery 路径上**是**可观测的

我先前写"完全无法观测 activated"——**这只对 genesis 成立。**

`_consistency_error()` 有一个三态 `verify_seal` 参数
（`root_establishment.py:948-959`，注释标 `#579 review`）：

```
True    a recovery - the seal 必须由 incoming 密钥真实验签
False   无密钥场景，不验
None    由 require_seal 决定（向后兼容）
```

**所以走 recovery 时，"这把新钥能签"是被密码学验证过的，不是声称。**
一条 recovery 提交本身就是该根可用性的持久证据。

**只有 genesis 路径没有这个验证**——因为它本来就无钥可验。

### 误判三：清空 `gates.lock` 不等于撤销，而是开一个后门

我先前建议"撤销 = 清空 `gates.lock` 的 root 段"。**这是错的。**

`root_establishment.py:811` 把 `base_fp` 为空当作"从未有根"，于是落入
genesis 路径——**而 genesis 不需要任何签名。** 撤销之后本该失败关闭，结果
反而开放了无签建立。

**撤销必须让 C0 变更是**失败**，不是让根消失。**

## 状态定义与判定信号

| 状态 | 判定信号 | 持久性 |
|---|---|---|
| **S0 未声明** | `anchor_of(base)` 返回 `(None, ...)`（`:269-287`） | commit |
| **S1 已声明未激活** | base 已钉根，且无任何证据表明该根签过东西 | commit |
| **S2 已激活** | 见下——分两条路径判定 | commit + ledger |
| **S3 旧根已退役** | `recovery.json` + `recovery.sig` 通过 `:899` | commit |
| **S4 私钥丢失** | 部署声明 + ledger 佐证该 key_id 无使用记录 | 声明 + ledger |
| **S5 私钥泄露** | 部署声明 | 声明 |
| **S6 已撤销** | `root/revocations.json` 有新条目且 epoch 已提升 | commit |

### S1 vs S2：判定必须在 genesis 和 recovery 分开做

```
非 genesis（base 已钉根、存在 recovery 历史）
    S2  <=>  recovery 提交通过 verify_seal=True 的验签
             即：incoming 密钥真能签 —— 这是持久证据，写进 commit

genesis（还没根）
    S1  <=>  已声明但尚无任何 C0 消费记录
    S2  <=>  ledger 中存在 root_key_id == 当前根的消费事件
```

**为什么要两套：** genesis 的第一次使用没有任何前置密码学锚点，只能靠
append-only 的 ledger。一旦 ledger 可写，之后就有了第二个锚点。

## 关键修复：ledger 增加 `root_key_id`

**作用域要说清楚：** 这一项解决的是 **genesis 首用** 的判定，以及
"这个根到底有没有被消费过"这一事实的持久化。它**不是** S2 的唯一判定依据。

### 顺序不能反

`spec/v0.1/ledger-event.schema.json:14` 是 `additionalProperties: false`。

**所以：**

```
① 先改 schema，properties 加 root_key_id: ["string","null"]，不进 required
② 再改写方 gate/github/merge_pr.mjs:434-447
   R0/R1 记 null，不是省略 —— 空值必须显式
③ check_ledger_text 不加必填校验
   旧事件（ch 50 条 / Zeren 36 条）缺字段 => 读作 null（未记录）
   ≠ "未使用"（见区分铁律）
④ prev 是整行 sha256（ledger.py:255），加字段不影响链
   LEGACY_MAX_SEQ=6 的钉前缀按行号，也不受影响
⑤ 只在新增事件全部带字段、且数量足够后，才考虑进 required
   收紧前必须用 scripts/check_ledger.py 对真实 events.jsonl 跑一遍
```

**只做 ①②③ 就停手**：此时新增字段是纯记录，不改任何准入判定，
可以独立合入并观察。

## 合法转移

### S0 → S1：声明

```
操作    提交 trustees.public.pem、trustees.yaml、policy + bundle
授权    仓库 owner（cli.py:789-822，admin/maintain 才够）
证据    无 —— 还不存在任何可签的东西
限制    仅 ESTABLISHMENT_PATHS 白名单（:77-87）
```

**这是唯一一次可以无签建立身份的操作，因为还没有身份。**

### S1 → S2：激活

```
操作    第一次通过 gate 的 C0 变更，消费一条 root approval
授权    根私钥签名
证据    root_approval 由 trustees.yaml 钉的公钥验证通过
限制    无额外限制 —— 这就是正常流程
```

**激活不是命令，是第一次真实使用。所以无法伪造：要么签得出来，要么签不出来。**

### S2 → S3：轮换（旧根可用）

```
操作    提交新 trustees + policy + recovery.json + recovery.sig
授权    旧根私钥（recovery.sig）
证据    旧根签名 + last_seen_ref 可回读 + incoming verify_seal=True
限制    新旧指纹必须不同；_outgoing_key_error 保证 incoming 不能冒充 outgoing
```

**这是现有 recovery 路径，工作正常。**

### S4 → S3：放弃重建（私钥不可用）

```
操作    提交新根 + recovery.json（kind: lost-key）
授权    ⚠️ 无旧根签名 —— 唯一弱点，必须有外部证据补偿
证据    ledger 无该 key_id 的任何消费记录
        且 last_seen_ref 之后冷却期满（建议 ≥30 天）
限制    无签名 + ledger 有该 key_id => 必须 TAMPERING，不得落 S4
```

**这不靠 `kind` 字段判断**——`kind` 是攻击者可控的。**只靠 ledger 事实。**

**当前无路径**：`classify` 在 `:812-814` 对无签名 recovery 直接判 TAMPERING。

### S5 → S6：撤销（私钥泄露）

```
操作    提交 root/revocations.json 新条目 + epoch 提升
授权    无 —— 泄露的密钥不能再当授权来源
证据    不需要签名
限制    失败关闭：撤销后所有 C0 必须拒绝，直到新根激活
```

**当前无路径，且比"无路径"更糟：`kind: compromised` 被接受后等于普通轮换**
（见误判一）。

**实现要点：**

```
① :913 的 kind 分支拆开，compromised 要求同 PR 内有 revocations.json 新条目
② :899 前加检查：compromised 时旧根签名有效也不加分，只算 S6
③ verify.py:782 对空的 root_key_id 直接拒
④ 不得复用 recovery 路径 —— :558 要求旧根签「按 base 树原样」的
   trust-policy.json，而撤销会改动它
```

### S3 / S6 → S0：重新声明

```
操作    从零开始
授权    仓库 owner
限制    历史文件（recovery.json / revocations.json）不得删除，:341-352 的删除测试守卫
```

## 非法转移（必须拒绝）

| 尝试 | 为什么必须拒绝 | 现状 |
|---|---|---|
| S2 → S1（声称未激活以绕过旧根签名） | 降级攻击；ledger 有记录就与声明矛盾 | 需实现 |
| S1 → S3（未激活就声称退役） | `recovery.json` 的 outgoing 必须等于 base 钉的指纹（`:923`） | ✅ 已挡 |
| 删 root/ 冒充 S0 | base 树仍钉着指纹，`admitted=False` | ✅ 已挡（已实测） |
| S5 → S2（泄露后继续用旧根） | 泄露密钥不得作授权来源 | ❌ **未挡** |
| 任意 establishment PR 携带 `.github/**` | 改的是判定规则本身 | ✅ 已挡 |
| 两 PR 并发声明不同根 | 后到者 `head_fp != base_fp` 且无 recovery => TAMPERING | ✅ 已挡，但报错不友好 |

## 每个状态的安全边界

**共同底线：C0 保护的属性是"决策边界不能被它约束的人改写"。**

| 状态 | 谁能改根 | 攻击者需要 |
|---|---|---|
| S0 | 仓库 owner | owner 权限（无技术捷径） |
| S1 | owner（声明）；**任何 maintain 可激活** | 见下 |
| S2 | 根私钥 | 私钥 |
| S3 | 新根私钥 + 旧根签名 | 两把同时 |
| S4 | owner + ledger 佐证 | 伪造"从未使用"需与 append-only ledger 矛盾 |
| S5 | 无（只能停用） | 无 —— 撤销不需授权 |
| S6 | 重走 S0 | 同 S0 |

**S1 的一个真实风险（不是"永久占用"）：** 声明本身不授权，但**激活不需要
owner 权限**——任何 maintain 级的人都可以用他们持有的新密钥去激活一个
未激活的根（`classify_for_actor` 只在 genesis 查 owner，`:245-260`）。

**所以"未激活"不是封条，是窗口。** 声明后应立即激活，不留空档。

## 实施顺序

```
第 1 步  ledger schema 放行 root_key_id + 写方记录（纯增量，不改判定）
第 2 步  用 root_key_id 实现 genesis 的 S1/S2 判定
第 3 步  修 compromised：真正实现 epoch bump + permit 吊销（S5→S6）
第 4 步  实现 S4 → S3（kind: lost-key + ledger 佐证 + 冷却期）
第 5 步  并发声明的错误信息点名冲突（d 条）
```

**第 3 步应当优先于第 4 步**——因为第 3 步是"文档已经承诺、代码没做"，
属于已存在的安全缺口；第 4 步只是新增能力。

## 遗留问题

1. **S4 的兜底**：ledger 若在某次灾难中丢失，部署会永久卡死。
   是否加"时间冷却 + owner 双重确认"？
2. **S5 的通告渠道**：撤销需要让所有协作者知道，仓库内文件不够。
3. **多根并存**（多签 trustee）如何映射到单根状态机？
4. **S1 的窗口期**：声明后多久应当强制激活？
