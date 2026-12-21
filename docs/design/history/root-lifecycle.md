# 根身份生命周期状态机

> Historical/design snapshot. It predates ADR 0040 and the final-state root model (ADR 0042/0044).


Status: historical design. Current code implements compromised epoch advance; ADR 0040 keeps the recovery/establishment path deferred.
Date: 2026-12-05
Body frozen at 2026-12-05; the status line records the later compromised-epoch implementation.
Baseline: `8868809` (2026-12-05 07:46 +0800)

## 为什么需要状态机

现有实现只回答一个问题：*这个 PR 是不是一次合法的根建立？*

它把世界分成 genesis、recovery、tampering 三种。但一个部署的根身份会经历
多个阶段，而每个阶段的**同一个操作**含义不同——同样是"提交一份新根"，在未激活
的部署里是初始化，在已激活的部署里是换根，在私钥泄露的部署里是应急撤销。

**用一套规则去判所有阶段，就会出现"某个阶段没有出口"的情况。** 今天 LegacyPilot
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
    只有 ledger 一个来源，而 ledger 可能读不到 —— 所以是三态，不是两态：

    S2          ledger 读到，且存在 root_key_id == 当前根 的消费事件
    S1          ledger 读到，且全表无该 key_id
    UNKNOWN     ledger 读不到（分支不存在 / 404 / 网络失败 / 事件缺字段）
```

**S1 与 UNKNOWN 必须分开，不能合并。** 这不是措辞问题：

`gate/github/merge_pr.mjs:402` 在 404 时返回 `{ events: [] }` ——「分支不存在」
和「分支存在但没有事件」在这条通路上是同一个值。把「空表」读成「未激活」，
就等于**把一次检索失败编码成一个历史事实**。而 S1 恰恰是唯一允许无旧根签名
重建的状态，所以这个误判的代价是：ledger 一丢，谁都拿不到强证据，
谁都可以说自己是 S1。

**规则：判 S1 必须同时拿到「ledger 可读」这一事实（分支存在且读到内容）。
拿不到就只能答 UNKNOWN，而 UNKNOWN 不允许走 S4 的无签重建路径。**

**为什么要两套：** genesis 的第一次使用没有任何前置密码学锚点，只能靠
append-only 的 ledger。一旦 ledger 可写，之后就有了第二个锚点。

## 关键修复：ledger 增加 `root_key_id`

**作用域要说清楚：** 这一项解决的是 **genesis 首用** 的判定，以及
"这个根到底有没有被消费过"这一事实的持久化。它**不是** S2 的唯一判定依据。

### 数据通路（已核实）

```
root-approval.json
    root_key_id                      root_approval.py:495 与 trustees 记录比对
          ↓
    permit 生成                      permit.py:build_permit
          ↓
    merge_pr.mjs 读整个 permit 文件    :337  readJson(permitPath, "permit")
          ↓
    ledger 事件
```

**这条通路是通的。** 缺的只是中段两个字段。

### 顺序不能反

`spec/admission/schemas/ledger-event.schema.json:14` 是 `additionalProperties: false`。

**所以：**

```
① 先改 schema，properties 加 root_key_id: ["string","null"]，不进 required
② 再改写方 gate/github/merge_pr.mjs:434-447
   R0/R1 记 null，不是省略 —— 空值必须显式
③ check_ledger_text 不加必填校验
   旧事件（ch 50 条 / LegacyPilot 36 条）缺字段 => 读作 null（未记录）
   ≠ "未使用"（见区分铁律）
④ prev 是整行 sha256（ledger.py:255），加字段不影响链
   LEGACY_MAX_SEQ=6 的钉前缀按行号，也不受影响
⑤ 只在新增事件全部带字段、且数量足够后，才考虑进 required
   收紧前必须用 scripts/check_ledger.py 对真实 events.jsonl 跑一遍
```

**这三步必须一起上，不能只做 schema。** 我先前的说法是"纯增量、可独立合入、
零风险"，那是在追数据通路之前写的，是错的：

```
只加 schema，不加写方   =>  新事件照样不记根，等于没做
只加写方，不加 schema   =>  additionalProperties:false 直接拒掉所有新事件
加写方，不改读方三态    =>  旧事件被读成"没用根"，比不改更糟
```

**真正的"零风险"部分只有一个：`merge-permit.schema.json` 的字段是纯存储，
没有任何代码读它，合进去不会改变任何判定。** 但它单独合入没有价值，
因为它存在的理由就是被写进 ledger。

### 存量事件回填不了 —— 这一步的边界要说清楚

对现有 86 条事件（change-harness 50 + LegacyPilot 36），**无法回填 `root_key_id`**：

```
审批产物 7 天后删除（retention-days: 7）
最早的消费事件已过去多久？远超过 7 天
=> 当时用哪个根授权的，已无任何来源可查
```

**所以回填不是"暂时没做"，是永久不可能。** 这直接决定了两件事：

1. **不能给现有事件补值。** 补任何值都是伪造历史，而 ledger 的全部价值就在于
   它不能被改写。
2. **不能把 86 条存量读作"root_key_id: null"就意味着"没用根"。** 它们只是
   "没有这个字段"，是一个第三种含义：*不可知*。

**所以读方必须是三态，不是两态：**

```
有值          root_key_id: "zeren-root-2026-12"   这个根授权了
显式 null     root_key_id: null                   这次变更不需要根（R0/R1）
字段缺失      没有这个键                            不可知 —— 这个字段诞生之前的事
```

**把"字段缺失"归入"显式 null"，就是把不可知当成事实。** 这正是今天
前三个误判的同一个毛病（把"我没看到"当成"不存在"）。

**连带后果：** 对存量事件，"这个根是否被消费过"永远只能答 UNKNOWN。
要让某个部署进入 S1（允许无签重建），只能等它在本字段存在之后第一次
真实消费 —— 那时 ledger 才第一次能开口说话。

**这不是缺陷，是诚实。** 一个今天已经存在了根的部署，本来就应该继续
用正常轮换路径（旧根签名），而不是靠"我声称从未激活"跳过它。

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
证据    ledger 可读，且全表无该 key_id 的任何消费记录（= S1，不是 UNKNOWN）
        且 last_seen_ref 之后冷却期满（建议 ≥30 天）
限制    无签名 + ledger 有该 key_id  => 必须 TAMPERING，不得落 S4
        无签名 + ledger 读不到        => 必须 UNKNOWN，同样不得落 S4
```

**判据只能是 ledger 事实，不能是部署自己的声明。** `kind` 的取值由提交者自己
写，攻击者可控，所以它**不是证据**——它只是一个声明，用来说明这次提交自认为
属于哪种情形，从而决定走哪条校验分支。**能否通过，由 ledger 事实决定。**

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
| S1 → S3（未激活就声称退役） | `recovery.json` 的 outgoing 必须等于 base 钉的指纹（`:923`） | 已挡 |
| 删 root/ 冒充 S0 | base 树仍钉着指纹，`admitted=False` | 已挡（已实测） |
| S5 → S2（泄露后继续用旧根） | 泄露密钥不得作授权来源 | **未挡** |
| 任意 establishment PR 携带 `.github/**` | 改的是判定规则本身 | 已挡 |
| 两 PR 并发声明不同根 | 后到者 `head_fp != base_fp` 且无 recovery => TAMPERING | 已挡，但报错不友好 |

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

## 外部记录承认的既有根：`believed-unused-since-last-signature`

ADR 0033 新增一个 **外部承认**（externally attested）的状态名，它不在上面的
S0-S6 里，也不应该有：它说的是“这个部署不再持有旧的根私钥，且自此没有
任何合并以旧根批准过东西”，而不是“这个根从未被使用”。

它终结在 `established`（新根已安装、已可签），并且：

* **它是外部记录的产物，不是树的产物。** 记录（`establishments/<owner>__<repo>.json`）
  在本仓库的 C0 审查下合并，从执行中的提交（`$GITHUB_ACTION_PATH`）读取它；
  提交自己的 `root/recovery.json` 只是指针，不能单方面声明这个状态。
* **它在 ledger 上是“反证”，不是“证明”。** 记录钉住采用那一刻的 ledger 形状
  （`facts_digest`）；之后任何以旧根批准的合并、或任何不记录 `root_key_id`
  的合并，都会导致拒绝。这与 `RETIREMENT_WITHOUT_KEY` 把 ledger 当证明的
  用法是互补的，不是重复。
* **之后的任何转移都需要一份新记录。** 这条路径不是长期授权：一旦
  `established`，下一次换根就是一次普通轮换（旧根签名）或一次普通 recovery。
  部署第二次要走它，就需要第二份记录、第二次 C0 审查。

因此，生命周期图里**没有**把 `believed-unused-since-last-signature` 当一个中间
状态来画：它既不是 S1/S2 那种“等 ledger 能说话”，也不是 S4 那种“ledger 证明了
未使用”。它是“人声明 + 历史不可反驳”的一组事实的完整集合，越过它就直接
回到 `established`，不留下过渡期。

## 实施顺序

```
第 1 步  ledger schema 放行 root_key_id + 写方记录（纯增量，不改判定）
第 2 步  读方区分三态（有值 / 显式 null / 字段缺失=UNKNOWN）
         存量 86 条永远落在第三态，禁止当"未使用"处理
第 3 步  修 compromised：真正实现 epoch bump + permit 吊销（S5→S6）
第 4 步  实现 S4 → S3（kind: lost-key + ledger 三态判据 + 冷却期）
第 5 步  并发声明的错误信息点名冲突（d 条）
第 6 步  声明→激活之间加一个持久激活记录，让 S2 不再永久依赖 ledger
```

**第 3 步应当优先于第 4 步**——因为第 3 步是"文档已经承诺、代码没做"，
属于已存在的安全缺口；第 4 步只是新增能力。

**第 6 步是根本解法。** 前五步都建在"ledger 可读"这个前提上，而 ledger 分支
可以被删除，404 会被当成空表（`merge_pr.mjs:402`）。只有让激活事实也进
commit，S1/S2 才不再依赖一个随时可能读不到的外部状态。

## 遗留问题

1. **S4 的兜底**：ledger 若在某次灾难中丢失，部署会永久卡死（只能答 UNKNOWN）。
   是否加"时间冷却 + owner 双重确认"？注意这个兜底本身就是新的攻击面。
2. **S5 的通告渠道**：撤销需要让所有协作者知道，仓库内文件不够。
3. **多根并存**（多签 trustee）如何映射到单根状态机？
4. **S1 的窗口期**：声明后多久应当强制激活？
5. **第 6 步的具体形式**：激活记录放在哪里才能与 ledger 同等持久？
   候选：新增 `root/activation.json` 进 commit。但它是 C0 文件，需要它自己的
   建立路径 —— 第一次写入时靠什么授权？这是循环依赖，必须单独设计。
