(() => {
  "use strict";

  const STATE_LABELS = {
    unconfigured: "未配置",
    in_progress: "配置中",
    protected: "保护已生效",
    attention: "需要处理",
    pending_verification: "待验证",
    "self-hosted": "维护者实例",
  };
  const STATE_HEADLINES = {
    unconfigured: "这个仓库尚未受保护",
    in_progress: "接入尚未完成，保护尚未生效",
    protected: "这个仓库受 Change Harness 保护",
    attention: "保护状态需要处理",
    pending_verification: "接入尚未完成，保护尚未生效",
    "self-hosted": "实例只读",
  };
  const PLACEHOLDER_PATTERN = /REPLACE_WITH/i;
  const EVIDENCE_FRESH_MS = 24 * 60 * 60 * 1000;
  const DETECTION_SCHEMA = "change-harness/repo-detection/v0.1";
  const AREA_LABELS = {
    overview: "概览",
    detection: "检测",
    setup: "接入",
    evidence: "证据",
    "root-approvals": "C0 审批",
    trust: "信任与权限",
    operations: "实例运维",
  };
  const SETUP_STEP_TITLES = {
    prepare: "准备",
    identity: "身份与凭据",
    root: "Root 与评审",
    verify: "验证",
  };
  const SETUP_STEP_GOALS = {
    prepare: "确认本地检出、验证命令与将生成的配置。",
    identity: "按顺序创建两个独立身份，再配置 admission 环境与 reviewer 部署；reviewer 密钥自动生成并同步。",
    root: "完成 root 签名、评审席位与评审策略。",
    verify: "启用必需检查，运行正/反验证，并生成保护快照。",
  };
  const SETUP_REVIEWER_SEATS = [
    { seat: "primary_reviewer", label: "主评审", roleLabel: "主评审" },
    { seat: "adversarial_reviewer", label: "对抗评审", roleLabel: "对抗评审" },
    { seat: "contracts_reviewer", label: "契约评审", roleLabel: "契约评审" },
  ];
  const SETUP_DUAL_SEATS = SETUP_REVIEWER_SEATS.slice(0, 2);
  const REVIEWER_RUNNER_OPTIONS = [
    ["github-actions", "GitHub Actions（推荐，cloud API）"],
    ["local", "本机 / 自托管"],
    ["remote", "远端"],
  ];
  const REVIEWER_RUNNER_LABELS = {
    "github-actions": "GitHub Actions (ubuntu-latest)",
    local: "本机 / 自托管",
    remote: "远端",
  };
  const REVIEWER_KEY_SYNC_STATUS = "自动生成并同步 reviewer 密钥";
  const REVIEWER_PROVIDER_ALIASES = {
    "vendor-managed-kilo-cloud": "kilo-cloud",
    "workbuddy-personal": "workbuddy-code-cli",
    "vendor-managed-workbuddy": "workbuddy-managed-agent",
    "workbuddy-managed": "workbuddy-managed-agent",
    workbuddy: "workbuddy-managed-agent",
    "codebuddy-code-cli": "workbuddy-code-cli",
    "codebuddy-cli": "workbuddy-code-cli",
    coze: "coze",
    "coze-agent": "coze",
  };
  const REVIEWER_PROVIDER_PRESETS = [
    {
      id: "kilo-cloud",
      adapterKind: "vendor-managed",
      label: "Kilo Cloud",
      summaryLabel: "Kilo Cloud",
      description: "Kilo Cloud：只需填写 Kilo API key。",
      execution: "http-json",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local", "remote"],
      credential: {
        key: "kilo",
        label: "Kilo API key",
        envName: "CHANGE_HARNESS_KILO_API_KEY",
      },
      credentialHelp: {
        text:
          "怎么获取：登录 Kilo 后打开 Profile → Personal access tokens → New token，" +
          "勾选 kilo-gateway:inference，复制 kilo_pat_...（或旧版 API key）粘贴到上方。",
        links: [
          ["打开 Kilo Profile", "https://app.kilo.ai/profile"],
          [
            "Kilo 认证文档",
            "https://kilo.ai/docs/getting-started/setup-authentication#kilo-gateway-api-key",
          ],
        ],
      },
      advancedFields: ["kilo_org", "kilo_model"],
      agent: "kilo-cloud-{role}",
      principal: "agent:kilo-cloud-{role}",
      vendor: "kilo",
      model_family: "vendor-managed",
      framework: "kilo-cloud",
      context: "{seat}",
    },
    {
      id: "workbuddy-code-cli",
      adapterKind: "vendor-managed",
      label: "WorkBuddy Personal (Code CLI)",
      summaryLabel: "WorkBuddy Personal (Code CLI)",
      description: "WorkBuddy Personal Code CLI：只需填写 WorkBuddy API key。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local", "remote"],
      credential: {
        key: "workbuddy",
        label: "WorkBuddy API key",
        envName: "CHANGE_HARNESS_WORKBUDDY_API_KEY",
      },
      credentialHelp: {
        text:
          "怎么获取：登录 WorkBuddy/CodeBuddy 个人资料页创建并复制 API Key（个人版通常为 ck_...），" +
          "粘贴到上方。本 Provider 默认使用中国版端点（CODEBUDDY_INTERNET_ENVIRONMENT=internal）。",
        links: [
          ["WorkBuddy 中国版 API Key", "https://copilot.tencent.com/profile/"],
          ["CodeBuddy 海外版 API Key", "https://codebuddy.ai/profile/keys"],
          ["WorkBuddy IAM 文档", "https://www.workbuddy.cn/docs/cli/iam"],
        ],
      },
      agent: "workbuddy-personal-{role}",
      principal: "agent:workbuddy-personal-{role}",
      vendor: "workbuddy",
      model_family: "vendor-managed",
      framework: "workbuddy-code-cli",
      context: "{seat}",
    },
    {
      id: "workbuddy-managed-agent",
      adapterKind: "vendor-managed",
      planProvider: false,
      label: "WorkBuddy Managed Agent",
      summaryLabel: "WorkBuddy Managed Agent",
      description: "WorkBuddy Managed Agent API：填写 WorkBuddy API key。",
      execution: "http-json",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local", "remote"],
      agent: "workbuddy-managed-{role}",
      principal: "agent:workbuddy-managed-{role}",
      vendor: "workbuddy-managed",
      model_family: "vendor-managed",
      framework: "workbuddy-managed-agents",
      context: "{seat}",
    },
    {
      id: "coze",
      adapterKind: "vendor-managed",
      label: "Coze Agent API",
      summaryLabel: "Coze Agent API",
      description: "Coze（扣子）Agent API：填写 Coze Personal Access Token 并配置 Bot ID。",
      execution: "http-json",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local"],
      credential: {
        key: "coze",
        label: "Coze API Token",
        envName: "CHANGE_HARNESS_COZE_API_KEY",
      },
      credentialHelp: {
        text:
          "怎么获取：在 TRAE 轻量版创建智能体并发布到 API 渠道，Bot ID 是智能体 URL 中的数字；" +
          "再到 API 管理 → 授权 → 个人访问令牌创建 PAT（勾选 chat、getChat、listMessage，最长 30 天）。",
        links: [
          ["打开个人访问令牌", "https://lite.trae.cn/open/oauth/pats"],
          ["PAT 文档", "https://docs-lite.trae.cn/developer_guides/pat"],
        ],
      },
      advancedFields: ["bot_id", "base_url", "user_id"],
      providerFields: ["bot_id", "base_url", "user_id"],
      agent: "coze-agent-{role}",
      principal: "agent:coze-agent-{role}",
      vendor: "bytedance",
      model_family: "coze",
      framework: "coze-agent",
      context: "{seat}",
    },
    {
      id: "local-agent",
      adapterKind: "local-agent",
      label: "本地 / 自托管 Agent 框架",
      summaryLabel: "本地 / 自托管 Agent 框架",
      description: "本机或自托管的 Agent 命令；在 Agent 内配置模型与凭据。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "local",
      allowedRunners: ["local"],
      agent: "local-agent-{role}",
      principal: "agent:local-agent-{role}",
      vendor: "local-agent",
      model_family: "agent-managed",
      framework: "local-agent",
      context: "{seat}",
    },
    {
      id: "local-agent-kilo-cli",
      adapterKind: "local-agent",
      label: "Kilo CLI（本机 Agent 模板）",
      summaryLabel: "Kilo CLI（本机）",
      description: "本机 Kilo CLI 模板；在 Kilo CLI 内配置模型与凭据。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "local",
      allowedRunners: ["local"],
      agent: "kilo-cli-{role}",
      principal: "agent:kilo-cli-{role}",
      vendor: "kilo",
      model_family: "agent-managed",
      framework: "kilo-cli",
      context: "{seat}",
    },
    {
      id: "local-agent-openclaw",
      adapterKind: "local-agent",
      label: "OpenClaw（本机 Agent 模板）",
      summaryLabel: "OpenClaw（本机）",
      description: "本机 OpenClaw 模板；在 OpenClaw 内配置模型与凭据。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "local",
      allowedRunners: ["local"],
      agent: "openclaw-{role}",
      principal: "agent:openclaw-{role}",
      vendor: "openclaw",
      model_family: "agent-managed",
      framework: "openclaw",
      context: "{seat}",
    },
    {
      id: "local-agent-hermes",
      adapterKind: "local-agent",
      label: "Hermes（本机 Agent 模板）",
      summaryLabel: "Hermes（本机）",
      description: "本机 Hermes 模板；在 Hermes 内配置模型与凭据。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "local",
      allowedRunners: ["local"],
      agent: "hermes-{role}",
      principal: "agent:hermes-{role}",
      vendor: "hermes",
      model_family: "agent-managed",
      framework: "hermes",
      context: "{seat}",
    },
    {
      id: "vendor-managed-agent",
      adapterKind: "vendor-managed",
      label: "供应商托管 Agent API（Managed Agent）",
      summaryLabel: "Managed Agent API",
      description: "供应商托管 Agent API：填写对应 API key。",
      execution: "http-json",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local", "remote"],
      agent: "vendor-agent-{role}",
      principal: "agent:vendor-agent-{role}",
      vendor: "vendor-managed",
      model_family: "vendor-managed",
      framework: "vendor-managed-agent",
      context: "{seat}",
    },
    {
      id: "raw-model-api",
      adapterKind: "raw-model",
      label: "Raw-model API（低保障 / 可选）",
      summaryLabel: "Raw-model API（可选）",
      description: "可选的低保障 raw-model API，不是 Agent 框架。",
      execution: "http-json",
      signing: "runtime",
      defaultRunner: "github-actions",
      allowedRunners: ["github-actions", "local", "remote"],
      agent: "raw-model-{role}",
      principal: "agent:raw-model-{role}",
      vendor: "raw-model",
      model_family: "raw-model",
      framework: "raw-model-api",
      context: "{seat}",
    },
    {
      id: "custom",
      adapterKind: "custom",
      label: "自定义适配器（高级）",
      summaryLabel: "自定义适配器",
      description: "高级自定义适配器；reviewer 密钥仍自动生成并同步。",
      execution: "command",
      signing: "runtime",
      defaultRunner: "local",
      allowedRunners: ["github-actions", "local", "remote"],
    },
  ];
  const REVIEWER_RUNNER_LOCATION_OPTIONS = REVIEWER_RUNNER_OPTIONS;
  const SETUP_REVIEWER_FIELDS = [
    ["owner", "负责人"],
    ["agent", "Agent"],
    ["principal", "Principal"],
    ["vendor", "供应商"],
    ["model_family", "模型族"],
    ["framework", "框架"],
    ["context", "上下文"],
  ];
  const SETUP_INDEPENDENCE_FIELDS = [
    ["vendor", "供应商"],
    ["model_family", "模型族"],
    ["framework", "框架"],
    ["context", "上下文"],
  ];
  const SETUP_REVIEWER_REQUIRED_FIELDS = new Set(["owner", "agent", "principal"]);
  const SETUP_EXECUTION_OPTIONS = [
    ["command", "命令"],
    ["http-json", "HTTP JSON"],
    ["human", "人工"],
    ["import-attestation", "导入证明"],
  ];
  const SETUP_SIGNING_OPTIONS = [
    ["runtime", "运行时签名"],
    ["external-signer", "外部签名器"],
    ["tool-held", "工具托管"],
    ["advisory", "建议（仅人工/导入证明）"],
  ];
  const SETUP_AUTOMATED_EXECUTION_OPTIONS = [
    ["command", "命令（自动评审）"],
    ["http-json", "HTTP JSON（自动评审）"],
  ];
  const SETUP_AUTOMATED_SIGNING_OPTIONS = [
    ["runtime", "运行时签名"],
    ["external-signer", "外部签名器"],
    ["tool-held", "工具托管"],
  ];
  const SETUP_ASSURANCE_OPTIONS = [
    ["triple", "triple · 3 个评审席（默认）"],
    ["dual", "dual · 2 个自动评审席（provider 可选）"],
  ];
  const REVIEWER_ASSURANCE_META = {
    triple: {
      seats: SETUP_REVIEWER_SEATS,
      executionOptions: SETUP_EXECUTION_OPTIONS,
      signingOptions: SETUP_SIGNING_OPTIONS,
      label: "triple（默认 · 3 个独立评审席）",
    },
    dual: {
      seats: SETUP_DUAL_SEATS,
      executionOptions: SETUP_AUTOMATED_EXECUTION_OPTIONS,
      signingOptions: SETUP_AUTOMATED_SIGNING_OPTIONS,
      label: "dual（2 个自动评审席 · provider 可选）",
    },
  };
  const REVIEWER_SINGLE_ASSURANCE_NOTE =
    "当前后端仅支持 triple（3 席，默认）与 dual（2 个自动评审席）；single 未受支持。" +
    "即使未来支持，single 也仅限 R1/pilot，不能用于 R2。";
  const REVIEWER_C0_DUAL_NOTE =
    "C0 在 dual 模式下受阻：C0 仍需要 3 个独立评审席与 root（3-of-3）；" +
    "dual 只有 2 个席位，不能用于 C0 或 R3。R2 最低 2 席，但这不代表 R2 或仓库保护已就绪。";
  const REVIEWER_PUBLIC_KEY_FILE_LIMIT = 64 * 1024;
  const SETUP_SECRET_PATTERNS = [
    /PRIVATE KEY/i,
    /-----BEGIN /i,
    /\bGHP_[A-Z0-9]+/i,
    /\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b/,
    /\b(?:xox[baprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b/,
    /\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+/i,
  ];
  const SETUP_RELEASE_GATE = {
    stage: "preview",
    trueRelease: false,
    gate: "pptforge-live-deployment",
  };
  const CHECK_LABELS = {
    config: "基础配置",
    apps: "两个 App",
    environment: "environment 与密钥",
    root: "Root 与签名",
    rules: "required check",
    canary_positive: "正 canary",
    canary_negative: "反 canary",
  };
  const R3_CHECK_LABELS = {
    config: "基础配置",
    config_autonomy: "配置自治等级",
    profile: "验证配置",
    required_check: "必需检查",
    authority: "Root 授权",
    authority_ceiling: "Root 风险上限",
    review_policy: "评审策略",
    seat_registry: "评审席注册表",
    standing_grant: "常设授权",
    hidden_tests: "隐藏测试",
    root_policy: "Root 策略",
    distribution: "分发",
    distribution_source: "分发来源",
    canary: "Canary 验证",
  };
  const ADOPTION_REASON_LABELS = {
    "change-harness owns the admission verdict": "change-harness 拥有准入裁决",
    "existing required check is preserved": "保留已有必需检查",
    "automation/ticket check is not a merge-quality gate": "自动化/工单检查不是合并质量门禁",
    "required check is continue-on-error in its workflow": "必需检查在其 workflow 中是 continue-on-error",
    "no workflow job or recent check produces this required check": "没有 workflow job 或最近 check 产生这个必需检查",
    "continue-on-error: keep as advisory": "continue-on-error：保留为建议",
    "active check has no matching workflow job in this tree": "活动 check 在此工作树中没有匹配的 workflow job",
    "multi-version/matrix coverage is consumer-specific": "多版本/矩阵覆盖由消费者决定",
    "active non-advisory PR check is consumer-specific": "活动的非建议 PR check 由消费者决定",
    "configured required check has no matching local workflow job; recent check-runs were not read": "已配置为必需，但本地 workflow 没有匹配的 job；未读取远程 check-run",
    "continue-on-error in the local workflow; keep as advisory (no recent check-run was read)": "本地 workflow 中为 continue-on-error：保留为建议（未读取远程 check-run）",
  };
  const state = {
    token: "",
    workspace: null,
    repos: [],
    activeId: null,
    routeSeq: 0,
    evidenceSection: null,
    expandedPhase: null,
    setupR3: null,
    setupAdoption: null,
    setupDetection: null,
    setupCiGuidance: null,
    rootApprovals: null,
    quorumStatus: null,
    repairPlanByRepo: {},
    repairErrors: {},
    repairSuccess: {},
    ciBindingByRepo: {},
    ciBindingErrors: {},
    environmentSyncAuth: {},
    environmentSyncErrors: {},
    setupStep: null,
    setupCandidateOpen: false,
    setupDraft: null,
    setupDraftRepoId: null,
    setupPreview: null,
    setupWriteResults: {},
    reviewerDraft: null,
    reviewerDraftRepoId: null,
    reviewerPreview: null,
    reviewerWriteResults: {},
    identityHandoffOpenByRepo: {},
    evidenceFilters: { type: "all", status: "all", time: "all" },
    overviewEvidence: null,
    previewToken: null,
    previewRepoId: null,
    previewBranch: null,
    lastFocus: null,
  };

  const $ = (id) => document.getElementById(id);

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value === null ? "" : String(value);
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key === "attrs") {
        for (const [name, attrValue] of Object.entries(value)) {
          node.setAttribute(name, attrValue);
        }
      } else if (key.startsWith("on") && typeof value === "function") {
        node.addEventListener(key.slice(2).toLowerCase(), value);
      } else {
        node.setAttribute(key, value);
      }
    }
    append(node, children);
    return node;
  }

  function append(node, children) {
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }

  function clear(node) {
    node.replaceChildren();
  }

  function text(value, fallback = "—") {
    return value === null || value === undefined || value === "" ? fallback : String(value);
  }

  function array(value) {
    return Array.isArray(value) ? value : [];
  }

  function stateTone(value) {
    if (value === "protected") return "ok";
    if (value === "attention") return "fail";
    if (value === "in_progress" || value === "pending_verification") return "warn";
    if (value === "self-hosted") return "info";
    return "skip";
  }

  function checkTone(value) {
    if (value === "pass") return "ok";
    if (value === "fail") return "fail";
    if (value === "skip") return "skip";
    return "skip";
  }

  function checkStatusLabel(value) {
    if (value === "pass") return "通过";
    if (value === "fail") return "失败";
    if (value === "skip") return "未验证";
    return "未知";
  }

  function stateLabel(value) {
    return STATE_LABELS[value] || "未知";
  }

  function stateHeadline(value) {
    return STATE_HEADLINES[value] || "保护状态未知";
  }

  function isPlaceholder(value) {
    return PLACEHOLDER_PATTERN.test(String(value || ""));
  }

  function classificationLabel(value) {
    const labels = {
      new: "新仓库",
      partial: "部分配置",
      shadow: "影子模式",
      enforce: "已强制",
      "self-hosted": "维护者实例",
    };
    return labels[value] || "未知";
  }

  function badge(label, tone) {
    return el("span", { class: `badge tone-${tone} status-pill ${toneKey(tone)}`, text: label });
  }

  function toneKey(tone) {
    if (tone === "fail") return "danger";
    if (tone === "skip") return "muted";
    if (["ok", "warn", "danger", "muted", "info"].includes(tone)) return tone;
    return "muted";
  }

  function statusPill(label, tone) {
    return el("span", { class: `status-pill ${toneKey(tone)}`, text: label });
  }

  function kvRows(entries) {
    const list = el("div", { class: "kv" });
    for (const [key, value] of entries) {
      if (value === null || value === undefined || value === "") continue;
      list.append(
        el("div", {}, el("span", { text: key }), value instanceof Node ? value : el("strong", { text: text(value) }))
      );
    }
    return list;
  }

  function railCard(title, nodes, { accent = false, quiet = false, action = null } = {}) {
    return el(
      "section",
      { class: `rail-card${accent ? " accent" : ""}${quiet ? " quiet" : ""}` },
      el("span", { class: "eyebrow", text: title }),
      ...nodes,
      action
    );
  }

  function currentContextRail() {
    return $("context-rail");
  }

  function clearContextRail() {
    const rail = currentContextRail();
    if (rail) clear(rail);
  }

  function mountContextRail(nodes) {
    const rail = currentContextRail();
    if (!rail) return false;
    clear(rail);
    append(rail, nodes);
    return true;
  }

  function setContextBar({ kicker, title, status, tone, meta } = {}) {
    const kickerNode = $("context-kicker");
    if (kickerNode && kicker) kickerNode.textContent = kicker;
    const titleNode = $("context-title");
    if (titleNode && title) titleNode.textContent = title;
    const statusNode = $("context-status");
    if (statusNode) {
      if (status) {
        statusNode.hidden = false;
        statusNode.textContent = status;
        statusNode.className = `status-pill ${toneKey(tone || "muted")}`;
      } else {
        statusNode.hidden = true;
        statusNode.textContent = "";
      }
    }
    const metaNode = $("context-meta");
    if (metaNode && meta !== undefined) metaNode.textContent = meta;
  }

  function updateRepoContext(repo, stateValue, lastChecked) {
    const value = stateValue || "in_progress";
    setContextBar({
      kicker: "仓库",
      title: repo?.full_name || "仓库",
      status: stateLabel(value),
      tone: stateTone(value),
      meta: `本地检出 · ${lastChecked ? `最近检查：${formatTime(lastChecked)}` : "尚未检查"}`,
    });
  }

  function hasCjk(value) {
    return /[\u4e00-\u9fff]/.test(String(value || ""));
  }

  function unsafeDiagnostic(value) {
    return /(Errno|Traceback|FileNotFoundError|No such file|OSError|\.{0,2}\/root\/|\\\\root\\\\|File ")/i.test(
      String(value || "")
    );
  }

  function diagnosticText(value, fallback) {
    const raw = value === null || value === undefined ? "" : String(value).trim();
    if (!raw) return fallback;
    if (unsafeDiagnostic(raw)) return fallback;
    const translated = apiText(raw);
    if (unsafeDiagnostic(translated)) return fallback;
    if (!hasCjk(translated) && /[A-Za-z]{3,}/.test(translated)) return fallback;
    return translated;
  }

  function readinessReason(check) {
    const raw = String(check?.reason || "").trim();
    const fallback =
      check?.status === "PASS"
        ? "该项就绪检查已通过。"
        : check?.status === "FAIL"
          ? "该项就绪检查未通过；请在终端运行诊断命令查看原因。"
          : "该项就绪检查未运行。";
    if (!raw) return fallback;
    const translated = apiText(raw);
    if (translated !== raw) return translated;
    if (hasCjk(raw)) return raw;
    return fallback;
  }

  function trustNote(item) {
    const raw = String(item?.note || "").trim();
    const translated = apiText(raw);
    if (translated !== raw) return translated;
    if (raw && hasCjk(raw)) return raw;
    if (item?.status === "present") return "元数据存在；远程校验未启用。";
    if (item?.status === "invalid") return "元数据无效或仍包含占位符。";
    if (item?.status === "absent") return "元数据缺失。";
    return "元数据状态未知。";
  }

  function stateBadge(value) {
    return statusPill(stateLabel(value), stateTone(value));
  }

  function checkBadge(value) {
    return badge(checkStatusLabel(value), checkTone(value));
  }

  function summaryBadge(value) {
    const labels = { pass: "通过", attention: "需注意", fail: "失败", skip: "未验证" };
    const tones = { pass: "ok", attention: "warn", fail: "fail", skip: "skip" };
    return badge(labels[value] || "未验证", tones[value] || "skip");
  }

  function statusWord(value) {
    const labels = { PASS: "通过", WARN: "警告", FAIL: "失败", SKIP: "未运行" };
    return labels[value] || value;
  }

  function phaseBadge(value) {
    const labels = { done: "已完成", blocked: "受阻", doing: "进行中", todo: "待开始", pending_verification: "待确认" };
    const tones = { done: "ok", blocked: "fail", doing: "warn", todo: "skip", pending_verification: "warn" };
    return badge(labels[value] || "待开始", tones[value] || "skip");
  }

  function phaseStatusText(value) {
    const labels = {
      done: "已完成",
      blocked: "受阻",
      doing: "进行中",
      todo: "待开始",
      pending_verification: "已配置，待保护检查确认",
    };
    return labels[value] || "待开始";
  }

  function phaseProgressText(phase) {
    const progress = phase?.task_progress || {};
    const total = Number(progress.total || 0);
    const done = Number(progress.done || 0);
    if (!total) return phaseStatusText(phase?.status);
    if (phase.status === "done") return `${done}/${total} 已完成`;
    const pending = Number(progress.pending_verification || 0);
    const todo = Number(progress.todo || 0);
    const blocked = Number(progress.blocked || 0);
    if (phase.status === "pending_verification") return `${done}/${total} 已完成 · ${pending} 项待确认`;
    if (phase.status === "blocked") return `${done}/${total} 已完成 · ${blocked} 项受阻`;
    if (todo === total && done === 0) return `0/${total} 待开始`;
    return `${done}/${total} 已完成`;
  }

  function taskBadge(value) {
    const labels = {
      done: "已完成",
      blocked: "受阻",
      doing: "进行中",
      needs_operator: "需操作",
      pending_verification: "已配置，待确认",
      todo: "待完成",
    };
    const tones = {
      done: "ok",
      blocked: "fail",
      doing: "warn",
      needs_operator: "warn",
      pending_verification: "warn",
      todo: "skip",
    };
    return badge(labels[value] || "待完成", tones[value] || "skip");
  }

  function formatTime(value) {
    if (!value) return "尚未检查";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString("zh-CN");
  }

  function observedTimestamp(value) {
    if (!value) return null;
    const time = new Date(value).getTime();
    return Number.isNaN(time) ? null : time;
  }

  function evidenceResult(status, observedAt) {
    if (status !== "pass") return { status, label: null, note: "" };
    const time = observedTimestamp(observedAt);
    if (time === null) {
      return {
        status: "attention",
        label: "未检查",
        note: "尚未检查：没有观测时间，不能显示为通过。",
      };
    }
    if (Date.now() - time > EVIDENCE_FRESH_MS) {
      return {
        status: "attention",
        label: "已过期",
        note: "证据已过期：最近一次观测超过 24 小时。",
      };
    }
    return { status: "pass", label: null, note: "" };
  }

  function normalizeEvidenceItem(item) {
    const result = evidenceResult(item.status, item.observed_at);
    let status = result.status;
    let statusLabel = result.label;
    let detail = result.label ? result.note : item.detail;
    const noObservation = observedTimestamp(item.observed_at) === null;
    if (
      noObservation &&
      status !== "pass" &&
      /本地\s*[:：]?\s*通过/.test(String(detail || ""))
    ) {
      status = "attention";
      statusLabel = "未检查";
      detail = "未检查：本地检查没有观测时间，不能显示为通过。";
    }
    return { ...item, status, statusLabel, detail };
  }

  function evidenceBadge(item) {
    if (item.status === "attention" && item.statusLabel) return badge(item.statusLabel, "warn");
    return summaryBadge(item.status);
  }

  function notice(title, body, tone = "info") {
    return el(
      "div",
      { class: `notice notice-${tone}`, role: tone === "danger" ? "alert" : "status" },
      el("strong", { text: title }),
      body ? el("div", { text: body }) : null
    );
  }

  function kv(entries) {
    const list = el("dl", { class: "kv" });
    for (const [key, value] of entries) {
      if (value === null || value === undefined || value === "") continue;
      list.append(el("dt", { text: key }), el("dd", {}, value instanceof Node ? value : text(value)));
    }
    return list;
  }

  function table(headers, rows) {
    const head = el("thead", {}, el("tr", {}, ...headers.map((header) => el("th", { scope: "col", text: header }))));
    const body = el(
      "tbody",
      {},
      ...rows.map((row) =>
        el("tr", {}, ...row.map((cell) => el("td", {}, cell instanceof Node ? cell : text(cell))))
      )
    );
    return el("div", { class: "table-wrap" }, el("table", {}, head, body));
  }

  function commandBlock(command) {
    const button = el("button", { class: "btn btn-ghost btn-small", type: "button" }, "复制");
    button.addEventListener("click", () => copyText(command, button));
    return el("div", { class: "command" }, el("code", { text: command }), button);
  }

  async function copyText(value, button) {
    try {
      await navigator.clipboard.writeText(value);
      toast("已复制");
      const old = button.textContent;
      button.textContent = "已复制";
      setTimeout(() => (button.textContent = old), 1200);
    } catch {
      toast("复制失败，请手动选择命令");
    }
  }

  let toastTimer = null;
  function toast(message) {
    const node = $("toast");
    node.textContent = message;
    node.classList.add("show");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove("show"), 1800);
  }

  function setFatal(title, body, { retry = true } = {}) {
    const node = $("fatal");
    node.hidden = false;
    const children = [el("h2", { text: title }), el("p", { text: body })];
    if (retry) {
      children.push(
        el("button", {
          id: "fatal-retry",
          class: "btn btn-ghost btn-small mt",
          type: "button",
          text: "重试",
          onclick: retryCurrent,
        })
      );
    }
    node.replaceChildren(...children);
    const view = $("view");
    if (view) clear(view);
    clearContextRail();
    clearLoadingIndicators();
    setContextBar({
      kicker: "服务",
      title: "本地控制台",
      status: "不可用",
      tone: "fail",
      meta: "无法读取本地服务；可重试或重新运行 ch ui",
    });
  }

  function clearFatal() {
    $("fatal").hidden = true;
    clear($("fatal"));
    const refresh = $("refresh");
    if (refresh) {
      refresh.disabled = false;
      refresh.removeAttribute("aria-disabled");
    }
  }

  function isAuthError(error) {
    return Boolean(error && error.status === 401);
  }

  function friendlyError(error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      return "本地服务没有及时响应。请确认终端中的 ch ui 仍在运行，然后重试。";
    }
    const raw = error instanceof Error ? error.message : String(error ?? "");
    if (/Failed to fetch|NetworkError|Load failed|Network request failed/i.test(raw)) {
      return "无法连接本地服务。请确认终端中的 ch ui 仍在运行，然后重试。";
    }
    if (/本地服务没有及时响应/.test(raw)) return raw;
    return diagnosticText(raw, "本地服务暂时不可用，请重试。") || "本地服务暂时不可用，请重试。";
  }

  async function retryCurrent() {
    const button = $("fatal-retry");
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在重试…";
    }
    await refreshCurrent();
  }

  function showAuthFatal(title, body, statusLabel) {
    setFatal(title, body, { retry: false });
    setContextBar({
      kicker: "会话",
      title: "本地控制台",
      status: statusLabel,
      tone: "fail",
      meta: "请重新运行 ch ui，并打开终端打印的新 URL",
    });
    renderAreaNav("help");
    mountContextRail([
      railCard(
        "重新打开控制台",
        [
          el("p", { text: "在启动控制台的终端重新运行 ch ui，并打开打印出的新 URL。" }),
          el("p", { text: "令牌只放在 URL 片段中，重启控制台后会变化。" }),
        ],
        { accent: true }
      ),
      railCard("安全边界", [el("p", { text: "控制台不读取私有材料；令牌不会写入 cookie 或查询参数。" })], {
        quiet: true,
      }),
    ]);
    const refresh = $("refresh");
    if (refresh) {
      refresh.disabled = true;
      refresh.setAttribute("aria-disabled", "true");
    }
  }

  function setFatalFromError(error, fallbackTitle) {
    if (isAuthError(error)) {
      showAuthFatal(
        "会话已失效",
        "令牌被拒绝或已过期。请重新运行 ch ui，并打开终端打印的新 URL。",
        "已失效"
      );
      return;
    }
    setFatal(fallbackTitle, friendlyError(error));
  }

  async function apiRequest(path, options = {}) {
    const controller = new AbortController();
    const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 15000;
    const { timeoutMs: _timeoutMs, ...requestOptions } = options;
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let response;
    try {
      response = await fetch(path, {
        ...requestOptions,
        headers: {
          Authorization: `Bearer ${state.token}`,
          Accept: "application/json",
          ...(requestOptions.headers || {}),
        },
        cache: "no-store",
        signal: controller.signal,
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new Error("本地服务没有及时响应");
      }
      throw error;
    } finally {
      clearTimeout(timer);
    }
    let body = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (response.status === 401) {
      try {
        sessionStorage.removeItem("ch_ui_token");
      } catch {
        /* ignore */
      }
      const error = new Error("会话令牌被拒绝，请重新运行 ch ui 并打开终端打印的 URL");
      error.status = 401;
      error.code = body?.error?.code;
      throw error;
    }
    if (!response.ok) {
      const error = new Error(body?.error?.message || `HTTP ${response.status}`);
      error.status = response.status;
      error.code = body?.error?.code;
      error.partial_write = body?.partial_write;
      error.written = body?.written;
      error.writes_repository = body?.writes_repository;
      throw error;
    }
    return body;
  }

  async function optionalApi(path) {
    try {
      return await apiRequest(path);
    } catch (error) {
      return {
        schema: "change-harness/ui-error/v0.1",
        error: { message: error instanceof Error ? error.message : String(error) },
      };
    }
  }

  function repoById(id) {
    return state.repos.find((summary) => summary.repo.repo_id === id) || null;
  }

  function renderSwitcher() {
    const select = $("repo-switcher");
    clear(select);
    if (!state.repos.length) {
      select.append(el("option", { value: "", text: "暂无仓库" }));
      select.disabled = true;
      populateRepoList();
      return;
    }
    select.disabled = false;
    for (const summary of state.repos) {
      select.append(
        el("option", {
          value: summary.repo.repo_id,
          text: `${summary.repo.full_name} · ${summary.repo.display_name} · ${stateLabel(summary.protection_display || summary.protection_state || "in_progress")}`,
        })
      );
    }
    if (state.activeId) select.value = state.activeId;
    populateRepoList();
  }

  function clearLoadingIndicators() {
    document
      .querySelectorAll("[data-loading], .loading-note, #repo-list-loading, #workspace-loading")
      .forEach((node) => {
        node.hidden = true;
        node.setAttribute("aria-hidden", "true");
      });
    document.querySelectorAll("p, span, div").forEach((node) => {
      if (node.children.length === 0 && node.textContent.trim() === "正在读取本地工作区…") {
        node.hidden = true;
      }
    });
  }

  function populateRepoList() {
    const list = $("repo-list");
    clearLoadingIndicators();
    if (!list) return;
    clear(list);
    if (!state.repos.length) {
      list.append(el("p", { class: "muted small", text: "暂无仓库" }));
      return;
    }
    for (const summary of state.repos) {
      const repo = summary.repo;
      const value = summary.protection_display || summary.protection_state || "in_progress";
      const tone = stateTone(value);
      const dot = tone === "ok" ? "ok" : tone === "fail" || tone === "warn" ? "warn" : "muted";
      const lastChecked = summary.last_checked ? formatTime(summary.last_checked) : "尚未检查";
      const statusText = `${stateLabel(value)} · ${lastChecked}`;
      const locationText = repo.display_path || repo.path;
      const isActive = repo.repo_id === state.activeId;
      const button = el(
        "button",
        {
          class: `repo-row${isActive ? " active" : ""}`,
          type: "button",
          dataset: { repoId: repo.repo_id },
          title: `${repo.full_name} · ${locationText} · ${statusText}`,
          attrs: {
            "aria-label": `${repo.full_name} ${locationText} · ${statusText}`,
            "aria-current": isActive ? "page" : null,
          },
        },
        el("span", { class: `repo-dot ${dot}`, attrs: { "aria-hidden": "true" } }),
        el(
          "span",
          {},
          el("strong", { text: repo.full_name }),
          " ",
          el("small", { text: `${locationText} · ${statusText}` })
        )
      );
      button.addEventListener("click", () => selectRepo(repo.repo_id));
      list.append(button);
    }
  }

  function ensureAreaNav() {
    const nav = $("area-nav");
    if (!nav) return;
    for (const area of ["trust", "operations"]) {
      if (nav.querySelector(`[data-area="${area}"]`)) continue;
      nav.append(el("button", { type: "button", dataset: { area }, text: AREA_LABELS[area] }));
    }
  }

  function renderAreaNav(area) {
    const nav = $("area-nav");
    if (!nav) return;
    const repoActive = Boolean(state.activeId) && area !== "repos" && area !== "help";
    nav.hidden = !repoActive;
    nav.querySelectorAll("[data-area]").forEach((button) => {
      const active = repoActive && button.dataset.area === area;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
  }

  function parseRoute() {
    const rawFull = location.hash.replace(/^#\/?/, "");
    const [raw, queryPart = ""] = rawFull.split("?");
    const query = new URLSearchParams(queryPart);
    if (!raw || raw === "repos") return { kind: "repos" };
    if (raw === "help") return { kind: "help" };
    const parts = raw.split("/");
    if (parts[0] === "r" && parts[1]) {
      const legacy = {
        home: "overview",
        status: "overview",
        admissions: "evidence",
        readiness: "evidence",
        config: "evidence",
      };
      const area = legacy[parts[2]] || parts[2] || "overview";
      return { kind: "repo", repoId: parts[1], area, step: query.get("step") };
    }
    return { kind: "repos" };
  }

  function navigate(hash) {
    if (location.hash === hash) {
      route();
      return;
    }
    location.hash = hash;
  }

  async function selectRepo(repoId) {
    if (!repoId) return;
    state.activeId = repoId;
    renderSwitcher();
    try {
      await apiRequest("/api/v1/workspace/active", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_id: repoId }),
      });
    } catch (error) {
      if (isAuthError(error)) throw error;
    }
    navigate(`#/r/${repoId}`);
  }

  function defaultHash() {
    if (state.activeId) return `#/r/${state.activeId}`;
    return "#/repos";
  }

  async function loadWorkspace() {
    const document = await apiRequest("/api/v1/workspace");
    state.workspace = document.workspace;
    state.repos = array(document.repos);
    state.activeId = document.workspace?.active_repo_id || state.repos[0]?.repo?.repo_id || null;
    renderSwitcher();
    if (!location.hash) {
      navigate(defaultHash());
      return;
    }
    await route();
  }

  function setRepoHead(repo, extra = []) {
    return el(
      "div",
      { class: "repo-head" },
      el("h2", { text: repo.full_name }),
      el("span", {
        class: "repo-meta",
        text: `本地检出：${repo.display_name}${
          repo.display_path && repo.display_path !== repo.display_name ? ` · ${repo.display_path}` : ""
        }`,
      }),
      repo.remote_url
        ? el("a", {
            class: "repo-link",
            href: repo.remote_url,
            target: "_blank",
            rel: "noopener noreferrer",
            text: repo.remote_url,
          })
        : null,
      ...extra
    );
  }

  function pageHead(kicker, title, sub) {
    return el(
      "div",
      { class: "page-head" },
      el("p", { class: "page-kicker eyebrow", text: kicker }),
      el("h1", { class: "page-title", text: title }),
      sub ? el("p", { class: "page-sub", text: sub }) : null
    );
  }

  function setShellInert(inert) {
    const header = document.querySelector("header");
    if (header) header.inert = inert;
    $("main").inert = inert;
  }

  function trapFocus(container, event) {
    if (event.key !== "Tab") return;
    const focusable = Array.from(
      container.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    ).filter((node) => node.offsetParent !== null || node === document.activeElement);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  let lastDrawerTrigger = null;
  document.addEventListener(
    "click",
    (event) => {
      const trigger = event.target && event.target.closest
        ? event.target.closest("button, a, [role='button']")
        : null;
      if (trigger && !trigger.closest("#drawer")) lastDrawerTrigger = trigger;
    },
    true
  );

  function openDrawer(title, nodes) {
    const active = document.activeElement;
    state.lastFocus =
      active && active !== document.body && !(active.closest && active.closest("#drawer"))
        ? active
        : lastDrawerTrigger;
    $("drawer-title").textContent = title;
    clear($("drawer-body"));
    append($("drawer-body"), [nodes]);
    $("drawer").hidden = false;
    $("drawer-backdrop").hidden = false;
    setShellInert(true);
    $("drawer-close").focus();
  }

  function closeDrawer() {
    $("drawer").hidden = true;
    $("drawer-backdrop").hidden = true;
    setShellInert(false);
    const returnFocus = state.lastFocus;
    if (returnFocus && returnFocus.isConnected && typeof returnFocus.focus === "function") {
      if (returnFocus.disabled) returnFocus.disabled = false;
      returnFocus.focus();
    }
    state.lastFocus = null;
    lastDrawerTrigger = null;
    state.previewToken = null;
    state.previewRepoId = null;
    state.setupPreview = null;
    state.reviewerPreview = null;
  }

  function drawerSection(title, ...children) {
    return el("section", { class: "drawer-section" }, el("h3", { text: title }), ...children);
  }

  function showCheckDetail(protection, checkId) {
    const checks = protection?.checks || {};
    const check = checks[checkId] || {};
    const snapshot = protection?.snapshot || {};
    openDrawer(
      CHECK_LABELS[checkId] || checkId,
      [
        drawerSection(
          "状态",
          kv([
            ["结果", checkBadge(check.status || "skip")],
            ["来源", check.source],
            ["时间", formatTime(check.observed_at)],
          ])
        ),
        drawerSection("说明", el("p", { text: diagnosticText(check.detail, "尚未验证") })),
        drawerSection(
          "快照",
          kv([
            ["检查时间", formatTime(snapshot.checked_at)],
            ["过期时间", formatTime(snapshot.expires_at)],
            ["digest", el("code", { text: text(snapshot.digest) })],
          ])
        ),
      ]
    );
  }

  function navigatePrimary(repoId, primary) {
    if (!primary) return;
    if (primary.target === "evidence") navigate(`#/r/${repoId}/evidence`);
    else if (primary.target === "help") navigate("#/help");
    else if (primary.target === "trust") navigate(`#/r/${repoId}/trust`);
    else if (primary.target === "operations") navigate(`#/r/${repoId}/operations`);
    else navigate(`#/r/${repoId}/setup`);
  }

  function overviewReason(document) {
    const value = document.display_state || document.state;
    if (value === "unconfigured") return "该仓库尚未接入 Change Harness。接入以影子模式开始，不会阻止合并。";
    if (value === "in_progress") return "完成当前步骤后才会生成保护结论。";
    if (value === "pending_verification") {
      return "本地配置与身份已存在；完成验证并生成新的保护快照后才会显示“保护已生效”。";
    }
    if (value === "protected") return "合并由 Change Harness 准入；当前保护快照仍然有效。";
    if (value === "attention") {
      return apiText(document.state_line) || "保护状态需要处理；请查看阻塞项或证据。";
    }
    if (value === "self-hosted") {
      return "该实例不执行消费者接入；请只读查看实例运维信息。";
    }
    return apiText(document.state_line) || "当前保护状态需要处理。";
  }

  function blockerTitle(item) {
    if (item.id === "canary") {
      return item.status === "skip" ? "最近验证尚未运行" : "最近验证未通过";
    }
    const labels = {
      required_check: "必需检查尚未生效",
      root: "信任根尚未验证",
    };
    return labels[item.id] || item.label || "待处理项";
  }

  function blockerDetail(item) {
    if (item.id === "canary" && item.status === "skip") return "尚无最近一次正向验证记录。";
    return apiText(item.detail) || "尚未验证";
  }

  function blockerSeverity(item) {
    if (item.status === "fail") return { label: "高", className: "high" };
    if (item.status === "skip") return { label: "中", className: "medium" };
    return { label: "低", className: "low" };
  }

  function basisLabel(item) {
    const labels = { canary: "最近验证", required_check: "必需检查", root: "信任根" };
    return labels[item.id] || item.label || "证据";
  }

  function overviewEvidenceItems(document, evidenceDoc) {
    if (evidenceDoc && !isErrorDocument(evidenceDoc)) return array(evidenceDoc.summary);
    const basis = array(document.basis);
    const find = (id) => basis.find((item) => item.id === id) || {};
    return [
      {
        id: "admissions",
        label: "裁决",
        status: "skip",
        detail: "证据摘要暂不可用；请打开证据页重试。",
      },
      {
        id: "readiness",
        label: "就绪",
        status: document.status?.observe_status === "PASS" ? "pass" : "attention",
        detail: "本地就绪状态已读取；远程检查在本地控制台中未运行。",
      },
      {
        id: "trust",
        label: "信任",
        status: find("root").status || "skip",
        detail: apiText(find("root").detail) || "尚未读取信任元数据。",
      },
    ];
  }

  function renderOverview(document, evidenceDoc = state.overviewEvidence) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const displayState = document.display_state || document.state;
    const isSelfHosted = displayState === "self-hosted";
    const primary = isSelfHosted
      ? { label: "查看实例运维", target: "operations", kind: "navigate" }
      : document.primary_action || {};
    const checked = isSelfHosted
      ? "只读实例；不生成仓库保护快照"
      : document.last_checked
        ? `最近检查：${formatTime(document.last_checked)}`
        : "尚未生成保护快照";
    const blockers = array(document.basis)
      .filter((item) => item.status !== "pass")
      .slice(0, 3);
    const summaryItems = overviewEvidenceItems(document, evidenceDoc).map(normalizeEvidenceItem);

    const hero = el(
      "section",
      { class: "hero status-hero" },
      el("div", { class: "status-line" }, stateBadge(displayState), el("span", { class: "muted", text: checked })),
      el("h2", { text: isSelfHosted ? "实例只读" : stateHeadline(displayState) }),
      el("p", { text: document.next_action_detail || overviewReason(document) }),
      el(
        "div",
        { class: "hero-actions actions" },
        el("button", {
          class: "btn btn-primary",
          type: "button",
          text: primary.label || "继续接入",
          onclick: () => navigatePrimary(repo.repo_id, primary),
        }),
        el("button", {
          class: "btn btn-ghost btn-secondary",
          type: "button",
          text: isSelfHosted ? "查看帮助" : "查看证据",
          onclick: () =>
            navigate(isSelfHosted ? "#/help" : `#/r/${repo.repo_id}/evidence`),
        })
      )
    );

    const readOnlyPanel = null;
    const blockerTitleText = displayState === "attention" || displayState === "protected" ? "阻塞项" : "待完成检查";
    const blockerHint =
      displayState === "attention" || displayState === "protected"
        ? "最多展示 3 条；处理阻塞项后重新检查。"
        : "完成当前接入后重新检查，阻塞项会自动减少。";

    const blockerPanel = isSelfHosted
      ? null
      : el(
          "section",
          { class: "section panel" },
          el(
            "div",
            { class: "section-head panel-head" },
            el(
              "div",
              {},
              el("h3", { text: blockerTitleText }),
              el("p", { text: blockerHint })
            )
          ),
          blockers.length
            ? el(
                "ul",
                { class: "blocker-list" },
                ...blockers.map((item) => {
                  const severity = blockerSeverity(item);
                  return el(
                    "li",
                    {},
                    el("span", { class: `severity ${severity.className}`, text: severity.label }),
                    el(
                      "div",
                      {},
                      el("strong", { text: blockerTitle(item) }),
                      el("p", { text: blockerDetail(item) })
                    ),
                    el("button", {
                      class: "btn btn-ghost btn-small",
                      type: "button",
                      text: "处理",
                      onclick: () =>
                        navigate(
                          item.id === "root"
                            ? `#/r/${repo.repo_id}/trust`
                            : `#/r/${repo.repo_id}/setup`
                        ),
                    })
                  );
                })
              )
            : displayState === "attention"
              ? notice(
                  "保护状态需要处理",
                  apiText(document.protection?.reason) || apiText(document.state_line) || "请查看证据了解原因。",
                  "warn"
                )
              : el("p", {
                  class: "muted",
                  text: displayState === "protected" ? "当前没有阻塞项。" : "完成接入后会在这里显示需要处理的检查。",
                })
        );

    const evidencePanel = isSelfHosted
      ? null
      : el(
          "section",
          { class: "section panel" },
          el(
            "div",
            { class: "section-head panel-head" },
            el("div", {}, el("h3", { text: "证据摘要" }), el("p", { text: "先看结论，再展开具体证据。" })),
            el("button", {
              class: "link",
              type: "button",
              text: "全部证据",
              onclick: () => navigate(`#/r/${repo.repo_id}/evidence`),
            })
          ),
          evidenceDoc && isErrorDocument(evidenceDoc)
            ? notice("证据摘要暂不可用", evidenceDoc?.error?.message || "请打开证据页重试。", "danger")
            : null,
          el(
            "div",
            { class: "summary-grid" },
            ...summaryItems.map((item) =>
              el(
                "article",
                { class: "summary-card" },
                evidenceBadge(item),
                el("h3", { text: item.label }),
                el("p", { text: apiText(item.detail) })
              )
            )
          )
        );

    const helpRail = railCard(
      "需要协助",
      [
        el(
          "p",
          {},
          "查看帮助与术语，或在终端运行 ",
          el("code", { text: "ch doctor" }),
          " 获取诊断。"
        ),
        el("button", { class: "link", type: "button", text: "打开帮助", onclick: () => navigate("#/help") }),
      ],
      { quiet: true }
    );
    const railNodes = isSelfHosted
      ? [
          railCard(
            "下一步",
            [
              el("h3", { text: "查看实例运维" }),
              el("p", { text: "实例级就绪与安全状态在实例运维页查看；主操作见概览顶部。" }),
            ],
            { accent: true }
          ),
          railCard("实例范围", [
            el("p", { text: "该实例不执行消费者接入，也不生成仓库保护快照。" }),
          ]),
          helpRail,
        ]
      : [
          railCard(
            primary.kind === "inspect" ? "当前阻塞" : "下一步",
            [
              el("h3", { text: primary.label || "继续接入" }),
              el("p", {
                text:
                  primary.detail ||
                  document.next_action_detail ||
                  "完成当前步骤后重新检查保护状态。",
              }),
            ],
            { accent: primary.kind !== "inspect" }
          ),
          railCard(
            "证据新鲜度",
            array(document.basis).map((item) =>
              el(
                "div",
                { class: "mini-row" },
                el("span", { text: basisLabel(item) }),
                el("strong", {
                  class: item.status === "pass" ? "ok-text" : item.status === "fail" ? "danger-text" : "warn-text",
                  text: checkStatusLabel(item.status),
                })
              )
            )
          ),
          helpRail,
        ];
    const externalRail = mountContextRail(railNodes);
    const main = el(
      "div",
      { class: "overview-main" },
      pageHead(
        "概览",
        isSelfHosted ? "实例状态" : "仓库保护状态",
        isSelfHosted ? "实例级状态与边界" : "状态、原因与下一步"
      ),
      setRepoHead(repo, isSelfHosted ? [badge("只读", "info")] : []),
      hero,
      !isSelfHosted && array(state.rootApprovals?.pending).length
        ? rootApprovalsSummary(state.rootApprovals, repo.repo_id)
        : null,
      readOnlyPanel,
      blockerPanel,
      evidencePanel
    );

    append(view, [
      el(
        "div",
        { class: "overview-grid" },
        main,
        externalRail ? null : el("aside", { class: "rail" }, ...railNodes)
      ),
    ]);
    updateRepoContext(repo, displayState, document.last_checked);
    renderAreaNav("overview");
    window.document.title = `${repo.full_name} · Change Harness`;
  }

  function detectionHeadRepo(document, fallbackRepo) {
    const repo = document?.repo || {};
    const fallback = fallbackRepo || {};
    const fullName = repo.full_name || fallback.full_name || fallback.repo_id || "仓库";
    const displayName = fallback.display_name || repo.path || repo.full_name || fullName;
    return {
      repo_id: fallback.repo_id || repo.id || repo.repo_id || "",
      full_name: fullName,
      display_name: displayName,
    };
  }

  function detectionField(value, fallback = "未检测到") {
    return value === null || value === undefined || value === "" ? fallback : String(value);
  }

  function detectionSourceLabel(value) {
    if (value === "hosted") return "托管仓库";
    if (value === "local") return "本地代码";
    return "来源未知";
  }

  function detectionVisibilityLabel(value) {
    if (value === "public") return "公开";
    if (value === "private") return "私有";
    return "未知";
  }

  function detectionDirtyLabel(value) {
    if (value === true) return "有未提交改动";
    if (value === false) return "工作区干净";
    return "未知";
  }

  function placeholderTokens(value) {
    const tokens = [];
    const raw = String(value || "");
    const pattern = /REPLACE_WITH(?:_[A-Z0-9_]+)?/gi;
    let match = pattern.exec(raw);
    while (match) {
      const token = match[0].toUpperCase();
      if (!tokens.includes(token)) tokens.push(token);
      if (tokens.length >= 4) break;
      match = pattern.exec(raw);
    }
    return tokens;
  }

  function placeholderToken(value) {
    return placeholderTokens(value)[0] || null;
  }

  function isPlaceholderApp(app) {
    if (app && typeof app === "object" && !Array.isArray(app)) {
      return ["slug", "name", "app_id", "installation_id", "role"].some(
        (key) => app[key] !== null && app[key] !== undefined && isPlaceholder(app[key])
      );
    }
    return isPlaceholder(app);
  }

  function safeConfigurationField(value) {
    if (typeof value !== "string") return "";
    const raw = value.trim();
    if (!raw || raw.length > 160 || /[\r\n\0]/.test(raw)) return "";
    if (/^(?:\/|[A-Za-z]:[\\/]|\\\\)/.test(raw)) return "";
    if (isPlaceholder(raw)) return "";
    return raw.replace(/^\.\//, "");
  }

  function templateIssueEntries(document) {
    const raw = document?.change_harness?.template_issues;
    return array(raw)
      .map((item) => {
        if (typeof item === "string" && item.trim()) return { field: "", message: item.trim() };
        if (!item || typeof item !== "object" || Array.isArray(item)) return null;
        const field = typeof item.field === "string" ? item.field.trim() : "";
        const message = typeof item.message === "string" ? item.message.trim() : "";
        if (!field && !message) return null;
        return { field, message };
      })
      .filter(Boolean);
  }

  function templateIssueArea(issue) {
    const value = `${issue?.field || ""} ${issue?.message || ""}`.toLowerCase();
    if (/trustees|reviewer|seat/.test(value)) return "trustees";
    if (/apps\.ya?ml|change_harness\.apps|\bapps?\b|adjudicator|merger|slug/.test(value)) return "apps";
    if (/authority/.test(value)) return "authority";
    if (/lightweight-policy|trust-policy|\bpolicy\b/.test(value)) return "policy";
    if (/profile|verification|\bcommand\b/.test(value)) return "profile";
    if (/\broot\b|root\//.test(value)) return "root";
    return "config";
  }

  function templateIssueLabel(issue) {
    const field = safeConfigurationField(issue?.field) || "配置文件";
    const tokens = [
      ...new Set([...placeholderTokens(issue?.message), ...placeholderTokens(issue?.field)]),
    ];
    const tokenSuffix = tokens.length ? `（${tokens.join("、")}）` : "";
    const area = templateIssueArea(issue);
    if (area === "apps") return `${field} 中的 App 条目仍是模板占位，未验证/未安装${tokenSuffix}`;
    if (area === "trustees") return `${field} 中的评审/信任人条目仍是模板占位，未验证/未安装${tokenSuffix}`;
    if (area === "policy") return `root 策略模板 ${field} 仍是模板占位，未验证/未安装${tokenSuffix}`;
    if (area === "authority") return `root 权限模板 ${field} 仍是模板占位，未验证/未安装${tokenSuffix}`;
    if (area === "root") return `root 模板 ${field} 仍是模板占位，未验证/未安装${tokenSuffix}`;
    if (area === "profile") return `验证配置模板 ${field} 仍是模板占位，未验证${tokenSuffix}`;
    return `配置模板 ${field} 仍是模板占位，未验证${tokenSuffix}`;
  }

  function templateIssuesFor(document, area) {
    return templateIssueEntries(document).filter((issue) => templateIssueArea(issue) === area);
  }

  function hasRootTemplateIssue(document) {
    return templateIssueEntries(document).some((issue) =>
      ["apps", "trustees", "policy", "authority", "root"].includes(templateIssueArea(issue))
    );
  }

  function detectionReviewerText(value, document) {
    if (document && templateIssuesFor(document, "trustees").length) {
      return "模板占位，未验证/未安装";
    }
    if (value === null || value === undefined || value === "") return "未知";
    const count = Number(value);
    if (!Number.isFinite(count) || count < 0) return "未知";
    return `${count} 个席位`;
  }

  function detectionAppsText(value, document) {
    const apps = array(value);
    if (
      apps.some(isPlaceholderApp) ||
      (document && templateIssuesFor(document, "apps").length)
    ) {
      return "模板占位，未验证/未安装";
    }
    return apps.length ? `${apps.length} 个 App` : "未发现";
  }

  function detectionRootText(changeHarness, document) {
    if (
      document &&
      (hasRootTemplateIssue(document) || array(document?.change_harness?.apps).some(isPlaceholderApp))
    ) {
      return "模板占位，未验证/未安装";
    }
    return changeHarness?.root ? "已存在（未验证）" : "未检测到";
  }

  function detectionTestCommandNode(value) {
    if (!value) return "未检测到";
    if (isPlaceholder(value)) return el("span", { class: "muted", text: "模板占位，未验证" });
    return el("code", { text: String(value) });
  }

  function detectionCheckLabel(check) {
    if (typeof check === "string" && check.trim()) return check.trim();
    if (check && typeof check === "object") {
      const value = check.name || check.label || check.id || check.check;
      if (value) return String(value);
    }
    return "CI 检查";
  }

  function detectionProtectedBranch(document) {
    const configured = document?.change_harness?.protected_branch;
    return configured || document?.default_branch || "main";
  }

  function verificationDocument(document) {
    const verification = document?.verification;
    if (!verification || typeof verification !== "object" || Array.isArray(verification)) {
      return null;
    }
    return verification;
  }

  function verificationRunner(document) {
    const runner = document?.runner;
    if (!runner || typeof runner !== "object" || Array.isArray(runner)) {
      return { status: "unbound", selector: [], reason: null };
    }
    const raw = typeof runner.status === "string" ? runner.status.trim() : "";
    const status = ["unbound", "compatible", "incompatible", "unknown"].includes(raw) ? raw : "unknown";
    return {
      status,
      selector: array(runner.selector),
      reason: typeof runner.reason === "string" && runner.reason.trim() ? runner.reason.trim() : null,
    };
  }

  function verificationSelectorText(item) {
    if (typeof item === "string" && item.trim()) return item.trim();
    if (item && typeof item === "object") {
      const value = item.name || item.label || item.selector || item.id;
      if (value) return String(value);
    }
    return null;
  }

  function verificationCommands(verification) {
    const commands = verification?.commands;
    return commands && typeof commands === "object" && !Array.isArray(commands) ? commands : {};
  }

  function verificationSourceLabel(value) {
    if (typeof value !== "string" || !value.trim()) return null;
    const normalized = value.trim().toLowerCase();
    if (["ci", "ci-matrix", "workflow", "workflows"].includes(normalized)) return "CI";
    if (["pyproject", "pyproject.toml"].includes(normalized)) return "pyproject";
    if (["config", "profile", "python-version", ".python-version"].includes(normalized)) {
      return "config";
    }
    if (["default", "默认"].includes(normalized)) return "默认";
    return null;
  }

  function verificationSources(verification) {
    const sources = verification?.sources;
    return sources && typeof sources === "object" && !Array.isArray(sources) ? sources : {};
  }

  function verificationSourceBadge(label) {
    return label ? badge(label, "skip") : null;
  }

  function verificationRuntimeNode(runtime) {
    const info = runtime && typeof runtime === "object" && !Array.isArray(runtime) ? runtime : {};
    const rawLanguage = info.language ? String(info.language).trim() : "";
    const language =
      rawLanguage && rawLanguage.toLowerCase() !== "unknown"
        ? rawLanguage.toLowerCase() === "python"
          ? "Python"
          : rawLanguage
        : "";
    const versions = array(info.versions)
      .map((item) => (item === null || item === undefined ? null : String(item).trim()))
      .filter(Boolean);
    if (language && versions.length) return `${language} · ${versions.join(", ")}`;
    if (language) return language;
    if (versions.length) return versions.join(", ");
    return el("span", { class: "muted", text: "未声明" });
  }

  function verificationCommandNode(value) {
    if (!value) return el("span", { class: "muted", text: "未检测到" });
    if (isPlaceholder(value)) {
      return el("span", { class: "verification-command-placeholder", text: "模板占位，未验证" });
    }
    return el("code", { text: String(value) });
  }

  function verificationLockfileEntries(value) {
    return array(value)
      .map((item) => {
        if (!item || typeof item !== "object" || Array.isArray(item)) return null;
        const path = item.path ? String(item.path) : "";
        const digest = item.digest ? String(item.digest) : "";
        return path || digest ? { path, digest } : null;
      })
      .filter(Boolean);
  }

  function verificationLockfilesNode(entries) {
    if (!entries.length) return el("span", { class: "muted", text: "未检测到" });
    return el(
      "div",
      { class: "chip-row" },
      ...entries.map((entry) => el("code", { text: entry.path || "路径未声明" }))
    );
  }

  function verificationMatrixEntries(value) {
    return array(value)
      .map((item) => {
        if (item && typeof item === "object" && !Array.isArray(item)) {
          const python = item.python;
          if (python === null || python === undefined || python === "") return null;
          return `Python ${String(python)}`;
        }
        if (typeof item === "string" && item.trim()) return item.trim();
        return null;
      })
      .filter(Boolean);
  }

  function verificationMatrixNode(entries) {
    if (!entries.length) return el("span", { class: "muted", text: "未检测到" });
    return el("div", { class: "chip-row" }, ...entries.map((entry) => badge(entry, "info")));
  }

  function verificationChecks(value) {
    return array(value)
      .filter(
        (check) =>
          (typeof check === "string" && check.trim()) ||
          (check && typeof check === "object" && (check.name || check.label || check.id || check.check))
      )
      .map(detectionCheckLabel);
  }

  function verificationChecksNode(checks) {
    if (!checks.length) return el("span", { class: "muted", text: "未检测到" });
    return el("div", { class: "chip-row" }, ...checks.map((check) => badge(check, "info")));
  }

  function safeSuggestionCommand(value) {
    if (typeof value !== "string") return null;
    const command = value.trim();
    if (!command || command.length > 256 || /[\r\n\0]/.test(command)) return null;
    if (isPlaceholder(command)) return null;
    if (/(?:^|\s)\/[^\s'"]+/.test(command) || /[A-Za-z]:[\\/]/.test(command)) return null;
    if (SETUP_SECRET_PATTERNS.some((pattern) => pattern.test(command))) return null;
    return command;
  }

  function suggestionCommandList(value) {
    if (Array.isArray(value)) return value.flatMap(suggestionCommandList);
    if (typeof value === "string") {
      const command = safeSuggestionCommand(value);
      return command ? [command] : [];
    }
    if (value && typeof value === "object" && typeof value.command === "string") {
      const command = safeSuggestionCommand(value.command);
      return command ? [command] : [];
    }
    return [];
  }

  function suggestionSourceList(value) {
    const sources = [];
    const add = (item) => {
      if (typeof item === "string") {
        const safe = safeConfigurationField(item);
        if (safe && !sources.includes(safe)) sources.push(safe);
        return;
      }
      if (Array.isArray(item)) {
        for (const nested of item) add(nested);
        return;
      }
      if (item && typeof item === "object") {
        for (const nested of Object.values(item)) add(nested);
      }
    };
    add(value);
    return sources.slice(0, 5);
  }

  function verificationSuggestions(verification) {
    const raw =
      verification &&
      verification.suggestions &&
      typeof verification.suggestions === "object" &&
      !Array.isArray(verification.suggestions)
        ? verification.suggestions
        : {};
    return {
      static: suggestionCommandList(raw.static),
      test: suggestionCommandList(raw.test ?? raw.tests),
      build: suggestionCommandList(raw.build),
      source: suggestionSourceList(raw.source ?? raw.sources),
    };
  }

  function configurationMissingEntries(verification) {
    return array(verification?.missing)
      .map((item) => {
        if (typeof item === "string" && item.trim()) {
          return { code: "", field: "", message: item.trim() };
        }
        if (!item || typeof item !== "object" || Array.isArray(item)) return null;
        const code = typeof item.code === "string" ? item.code.trim() : "";
        const field = typeof item.field === "string" ? item.field.trim() : "";
        const message = typeof item.message === "string" ? item.message.trim() : "";
        if (!code && !field && !message) return null;
        return { code, field, message };
      })
      .filter(Boolean);
  }

  function runnerCheckLabel(runner) {
    if (runner.status === "incompatible") {
      const reason =
        runner.reason && hasCjk(runner.reason) && !unsafeDiagnostic(runner.reason)
          ? `：${runner.reason}`
          : "";
      return `执行环境 runner 不兼容${reason}`;
    }
    if (runner.status === "unknown") return "执行环境 runner 状态未知";
    return "执行环境尚未绑定 runner";
  }

  function commandCheckLabel(kind, token) {
    const suffix = token ? `（${token}）` : "";
    if (kind === "test") return `测试命令仍为模板占位${suffix}，未验证`;
    if (kind === "static") return `静态检查命令仍为模板占位${suffix}，未验证`;
    return `构建命令仍为模板占位${suffix}，未验证`;
  }

  function configurationMissingEntryItem(entry, runner) {
    const haystack = `${entry.code} ${entry.field} ${entry.message}`.toLowerCase();
    const token = placeholderToken(entry.message) || placeholderToken(entry.field);
    const field = safeConfigurationField(entry.field);
    if (/\btests?\b|test_command|pytest/.test(haystack)) {
      if (token || /placeholder/.test(haystack)) {
        return { key: "test_placeholder", label: commandCheckLabel("test", token), placeholder: true };
      }
      return { key: "test_missing", label: "未检测到测试命令", placeholder: false };
    }
    if (/\bstatic\b|\blint\b|ruff|mypy|typecheck/.test(haystack)) {
      if (token || /placeholder/.test(haystack)) {
        return { key: "static_placeholder", label: commandCheckLabel("static", token), placeholder: true };
      }
      return { key: "static_missing", label: "未检测到静态检查命令", placeholder: false };
    }
    if (/\bbuild\b/.test(haystack)) {
      if (token || /placeholder/.test(haystack)) {
        return { key: "build_placeholder", label: commandCheckLabel("build", token), placeholder: true };
      }
      return {
        key: "build_missing",
        label: "构建命令未检测到（可选）",
        placeholder: false,
        optional: true,
      };
    }
    if (/\brunner\b|execution|environment/.test(haystack)) {
      return { key: "runner", label: runnerCheckLabel(runner), placeholder: false };
    }
    if (/root|apps|template/.test(haystack)) {
      const area = templateIssueArea({ field: entry.field, message: entry.message });
      const syntheticField =
        field ||
        (area === "apps"
          ? "root/apps.yaml"
          : area === "policy"
            ? "root/lightweight-policy.json"
            : area === "trustees"
              ? "root/trustees.yaml"
              : area === "authority"
                ? "root/authority.yaml"
                : "root");
      return {
        key: `template:${area}:${syntheticField}`,
        label: templateIssueLabel({ field: syntheticField, message: entry.message }),
        placeholder: true,
      };
    }
    if (/runtime|python|language|version/.test(haystack)) {
      return {
        key: "runtime_missing",
        label: "未检测到运行时版本（pyproject.toml / .python-version / CI 矩阵）",
        placeholder: false,
      };
    }
    if (token && /TEST/i.test(token)) {
      return { key: "test_placeholder", label: commandCheckLabel("test", token), placeholder: true };
    }
    if (token && /STATIC|LINT|MYPY/i.test(token)) {
      return { key: "static_placeholder", label: commandCheckLabel("static", token), placeholder: true };
    }
    if (token && /BUILD/i.test(token)) {
      return { key: "build_placeholder", label: commandCheckLabel("build", token), placeholder: true };
    }
    if (token) {
      return {
        key: `placeholder:${field || token}`,
        label: `配置项 ${field || "配置"} 仍为模板占位（${token}），未验证`,
        placeholder: true,
      };
    }
    if (field) {
      return { key: `missing:${field}`, label: `配置项 ${field} 未完成`, placeholder: false };
    }
    if (hasCjk(entry.message) && !unsafeDiagnostic(entry.message)) {
      return { key: `missing:${entry.code || entry.message}`, label: entry.message, placeholder: false };
    }
    return {
      key: `missing:${entry.code || "verification"}`,
      label: `配置检查项未完成${entry.code ? `（${entry.code}）` : ""}`,
      placeholder: false,
    };
  }

  function configurationCommandItems(verification) {
    const commands = verificationCommands(verification);
    const items = [];
    for (const [kind, missingKey, missingLabel] of [
      ["test", "test_missing", "未检测到测试命令"],
      ["static", "static_missing", "未检测到静态检查命令"],
    ]) {
      const value = commands[kind];
      if (isPlaceholder(value)) {
        items.push({
          key: `${kind}_placeholder`,
          label: commandCheckLabel(kind, placeholderToken(value)),
          placeholder: true,
        });
      } else if (!value) {
        items.push({ key: missingKey, label: missingLabel, placeholder: false });
      }
    }
    const build = commands.build;
    if (isPlaceholder(build)) {
      items.push({
        key: "build_placeholder",
        label: commandCheckLabel("build", placeholderToken(build)),
        placeholder: true,
      });
    } else if (!build) {
      items.push({
        key: "build_missing",
        label: "构建命令未检测到（可选）",
        placeholder: false,
        optional: true,
      });
    }
    return items;
  }

  function configurationReasonItems(verification) {
    if (!verification || verification.ready === true) return [];
    const reason = typeof verification.reason === "string" ? verification.reason.trim() : "";
    if (!reason) {
      return [
        {
          key: "readiness",
          label:
            verification.ready === false
              ? "验证要求未就绪；请查看检测说明"
              : "验证要求状态未声明；请检查运行时与命令来源",
          placeholder: false,
        },
      ];
    }
    const lower = reason.toLowerCase();
    if (lower.includes("placeholder") || lower.includes("replace_with")) return [];
    if (lower.includes("test command")) {
      return [{ key: "test_missing", label: "未检测到测试命令", placeholder: false }];
    }
    if (
      lower.includes("python version") ||
      lower.includes("runtime version") ||
      lower.includes("version not found")
    ) {
      return [
        {
          key: "runtime_missing",
          label: "未检测到运行时版本（pyproject.toml / .python-version / CI 矩阵）",
          placeholder: false,
        },
      ];
    }
    if (lower.includes("project language") || lower.includes("language")) {
      return [
        {
          key: "language_missing",
          label: "未识别项目语言，无法推断运行时与命令",
          placeholder: false,
        },
      ];
    }
    if (hasCjk(reason) && !unsafeDiagnostic(reason)) {
      return [{ key: "readiness", label: reason, placeholder: false }];
    }
    return [{ key: "readiness", label: "验证要求未就绪；请查看下方检测说明。", placeholder: false }];
  }

  function configurationCheckModel(document) {
    const verification = verificationDocument(document);
    const runner = verificationRunner(document);
    const templateIssues = templateIssueEntries(document);
    const rawItems = [];
    if (!verification) {
      rawItems.push({
        key: "verification_missing",
        label: "未读取到验证要求（缺少运行时、依赖和命令）；不会推测语言、依赖或测试命令",
        placeholder: false,
      });
    } else {
      for (const entry of configurationMissingEntries(verification)) {
        rawItems.push(configurationMissingEntryItem(entry, runner));
      }
      rawItems.push(...configurationCommandItems(verification));
      rawItems.push(...configurationReasonItems(verification));
    }
    for (const issue of templateIssues) {
      const field = safeConfigurationField(issue.field) || templateIssueArea(issue);
      rawItems.push({
        key: `template:${templateIssueArea(issue)}:${field}`,
        label: templateIssueLabel(issue),
        placeholder: true,
      });
    }
    const apps = array(document?.change_harness?.apps);
    if (apps.some(isPlaceholderApp)) {
      rawItems.push({
        key: "template:apps:root/apps.yaml",
        label: "root/apps.yaml 中的 App 条目仍是模板占位，未验证/未安装",
        placeholder: true,
      });
    }
    if (runner.status !== "compatible") {
      rawItems.push({ key: "runner", label: runnerCheckLabel(runner), placeholder: false });
    }
    const seen = new Set();
    const blocking = [];
    const optional = [];
    for (const item of rawItems) {
      if (!item || seen.has(item.key)) continue;
      seen.add(item.key);
      if (item.optional) optional.push(item);
      else blocking.push(item);
    }
    const suggestions = verificationSuggestions(verification);
    const hasSuggestions = Boolean(
      suggestions.static.length || suggestions.test.length || suggestions.build.length
    );
    const placeholderIssues = blocking.filter(
      (item) => item.placeholder || item.key.startsWith("template:")
    );
    return {
      verification,
      runner,
      templateIssues,
      blocking,
      optional,
      suggestions,
      hasSuggestions,
      placeholderIssues,
      hasPlaceholderIssues: placeholderIssues.length > 0,
    };
  }

  function verificationReasonSegments(reason) {
    const raw = typeof reason === "string" ? reason.trim() : "";
    if (!raw) return [];
    const labels = [];
    const add = (label) => {
      if (label && !labels.includes(label)) labels.push(label);
    };
    for (const segment of raw.split(/\s*;\s*/)) {
      const value = segment.trim();
      if (!value) continue;
      const lower = value.toLowerCase();
      if (lower.includes("placeholder") || lower.includes("replace_with")) {
        add("验证命令仍是模板占位");
      } else if (lower.includes("test command")) {
        add("未检测到测试命令");
      } else if (lower.includes("static command") || lower.includes("static phase")) {
        add("未检测到静态检查命令");
      } else if (lower.includes("build command")) {
        add("未检测到构建命令");
      } else if (lower.includes("language")) {
        add("未识别项目语言");
      } else if (
        lower.includes("runtime") ||
        lower.includes("python version") ||
        lower.includes("version not found")
      ) {
        add("未检测到运行时版本");
      } else if (lower.includes("ci_workflows") || lower.includes("ci workflow")) {
        add("CI 工作流要求未完成");
      } else if (hasCjk(value) && !unsafeDiagnostic(value)) {
        add(value);
      }
    }
    return labels;
  }

  function verificationReasonText(reason, fallback = "") {
    const labels = verificationReasonSegments(reason);
    return labels.length ? labels.join("；") : fallback;
  }

  function verificationReadiness(verification) {
    if (!verification || typeof verification.ready !== "boolean") {
      return { label: "要求状态未声明", tone: "skip", detail: null };
    }
    const reason =
      typeof verification.reason === "string" && verification.reason.trim()
        ? verification.reason.trim()
        : null;
    if (verification.ready) {
      return { label: "验证要求已就绪", tone: "ok", detail: verificationReasonText(reason) || null };
    }
    return {
      label: "验证要求未就绪",
      tone: "warn",
      detail: verificationReasonText(reason, reason ? "请查看检测说明" : "未提供原因"),
    };
  }

  function verificationState(document, verification, runner, configuration) {
    if (runner.status === "incompatible") return { label: "不兼容", tone: "fail" };
    if (!verification) return { label: "配置未完成", tone: "warn" };
    const commands = verificationCommands(verification);
    const model = configuration || configurationCheckModel(document);
    const nonRunnerBlocking = model.blocking.filter((item) => item.key !== "runner");
    if (
      !commands.test ||
      ["test", "static", "build"].some((kind) => isPlaceholder(commands[kind])) ||
      verification.ready !== true ||
      runner.status === "unknown" ||
      model.templateIssues.length > 0 ||
      nonRunnerBlocking.some(
        (item) =>
          item.placeholder ||
          item.key.startsWith("template:") ||
          [
            "test_placeholder",
            "static_placeholder",
            "build_placeholder",
            "test_missing",
            "static_missing",
            "runtime_missing",
            "language_missing",
          ].includes(item.key)
      )
    ) {
      return { label: "配置未完成", tone: "warn" };
    }
    return { label: "自动检测", tone: "info" };
  }

  function verificationRunnerNode(document) {
    const runner = verificationRunner(document);
    const labels = {
      unbound: "尚未绑定 runner",
      compatible: "runner 兼容",
      incompatible: "runner 不兼容",
      unknown: "runner 状态未知",
    };
    const tones = {
      unbound: "skip",
      compatible: "ok",
      incompatible: "fail",
      unknown: "warn",
    };
    const selector = runner.selector.map(verificationSelectorText).filter(Boolean);
    const reason = runner.reason || (runner.status === "incompatible" ? "未提供原因" : null);
    return el(
      "div",
      { class: "verification-runner" },
      badge(labels[runner.status], tones[runner.status]),
      selector.length
        ? el("div", { class: "chip-row" }, ...selector.map((item) => el("code", { text: item })))
        : null,
      reason ? el("span", { class: "muted small", text: reason }) : null
    );
  }

  function verificationRows(rows) {
    return el(
      "dl",
      { class: "verification-rows" },
      ...rows.map((row) =>
        el(
          "div",
          { class: "verification-row", dataset: { verificationRow: row.id } },
          el("dt", {}, el("span", { text: row.label }), verificationSourceBadge(row.source)),
          el("dd", {}, row.value)
        )
      )
    );
  }

  function verificationAdvanced(verification, runner) {
    const items = [];
    if (verification) {
      const runtime =
        verification.runtime && typeof verification.runtime === "object" && !Array.isArray(verification.runtime)
          ? verification.runtime
          : {};
      if (runtime.source) items.push(["运行时来源", String(runtime.source)]);
      for (const entry of verificationLockfileEntries(verification.lockfiles)) {
        items.push([`锁文件 ${entry.path || "路径未声明"}`, entry.digest || "digest 未声明"]);
      }
      const matrix = verificationMatrixEntries(verification.matrix);
      if (matrix.length) items.push(["CI 矩阵", matrix.join("、")]);
      const checks = verificationChecks(verification.ci_checks);
      if (checks.length) items.push(["CI 检查", checks.join("、")]);
      if (verification.reason) {
        items.push(["检测说明", verificationReasonText(verification.reason, "请查看检测结果")]);
      }
    }
    if (runner.reason) items.push(["执行环境说明", runner.reason]);
    const selector = runner.selector.map(verificationSelectorText).filter(Boolean);
    if (selector.length) items.push(["执行环境选择器", selector.join("、")]);
    if (!items.length) return null;
    return el(
      "details",
      { class: "verification-advanced" },
      el("summary", { text: "高级详情：来源与 digest" }),
      el(
        "dl",
        { class: "verification-advanced-list" },
        ...items.flatMap(([label, value]) => [
          el("dt", { text: label }),
          el("dd", { text: value }),
        ])
      )
    );
  }

  function configurationSuggestionKinds(suggestions) {
    return [
      {
        key: "static",
        label: "静态检查",
        where: "profiles/change-harness.json → phases.static.command",
        commands: array(suggestions.static),
      },
      {
        key: "test",
        label: "测试",
        where: "profiles/change-harness.json → phases.tests.command",
        commands: array(suggestions.test),
      },
      {
        key: "build",
        label: "构建（可选）",
        where: "profiles/change-harness.json → phases.build.command",
        commands: array(suggestions.build),
      },
    ];
  }

  function configurationSuggestionNodes(suggestions) {
    const kinds = configurationSuggestionKinds(suggestions).filter((kind) => kind.commands.length);
    if (!kinds.length) return null;
    return el(
      "div",
      { class: "configuration-suggestions" },
      el(
        "p",
        { class: "small" },
        el("strong", { text: "检测到的建议命令" }),
        array(suggestions.source).length
          ? el("span", { class: "muted", text: ` · 来源：${suggestions.source.join("、")}` })
          : null
      ),
      el(
        "ul",
        {},
        ...kinds.flatMap((kind) =>
          kind.commands.map((command) =>
            el(
              "li",
              {},
              el("span", { class: "muted", text: `${kind.label}：` }),
              el("code", { text: command })
            )
          )
        )
      )
    );
  }

  function configurationCheckSection(document, configuration) {
    const items = configuration.blocking;
    const optional = configuration.optional;
    const repoId =
      document?.repo?.repo_id || document?.repo?.id || state.activeId || "";
    const repairPlan = currentRepairPlan(document);
    const repairState = repairPlanState(repairPlan);
    const repairError = repoId ? state.repairErrors[repoId] || "" : "";
    const repairSuccess = repoId ? state.repairSuccess[repoId] || null : null;
    const repairNode = configurationRepairNode(
      repairPlan,
      repairState,
      repairError,
      repairSuccess
    );
    const repairButton = el("button", {
      id: "repair-config-preview",
      class: "btn btn-secondary btn-small",
      type: "button",
      text: "应用检测到的 CI 命令",
      disabled: repairState.canApply ? null : "disabled",
      attrs: {
        "aria-disabled": repairState.canApply ? "false" : "true",
        "aria-describedby": repairState.canApply
          ? null
          : "repair-config-disabled-reason",
      },
      onclick: repairState.canApply
        ? (event) => previewRepairConfig(repoId, event.currentTarget)
        : null,
    });
    const suggestionsNode = configurationSuggestionNodes(configuration.suggestions);
    const ciButton = el("button", {
      class: "btn btn-secondary btn-small",
      type: "button",
      text: "使用检测到的 CI 命令",
      disabled: configuration.hasSuggestions ? null : "disabled",
      attrs: { "aria-disabled": configuration.hasSuggestions ? "false" : "true" },
      onclick: configuration.hasSuggestions
        ? () => openCiSuggestionsDrawer(configuration)
        : null,
    });
    return el(
      "section",
      {
        class: "configuration-check",
        attrs: { "aria-labelledby": "configuration-check-title" },
        dataset: { configurationCheck: items.length ? "issues" : "clean" },
      },
      el(
        "div",
        { class: "configuration-check-head" },
        el("h5", { id: "configuration-check-title", text: "配置检查" }),
        badge(items.length ? `需要处理 ${items.length} 项` : "未发现阻塞项", items.length ? "warn" : "skip")
      ),
      items.length
        ? el(
            "ul",
            { class: "configuration-check-list" },
            ...items.map((item) =>
              el(
                "li",
                { dataset: { configurationCheckItem: item.key } },
                el("span", {
                  class: "configuration-check-mark",
                  attrs: { "aria-hidden": "true" },
                  text: "✗",
                }),
                el("span", { text: item.label })
              )
            )
          )
        : el("p", {
            class: "configuration-check-ok",
            text: "未发现模板占位或缺失项；仍需完成外部步骤后才可能受保护。",
          }),
      optional.length
        ? el(
            "div",
            { class: "configuration-check-optional" },
            el("p", { text: "可选" }),
            el(
              "ul",
              { class: "configuration-optional-list" },
              ...optional.map((item) =>
                el(
                  "li",
                  { dataset: { configurationCheckItem: item.key } },
                  el("span", {
                    class: "configuration-check-mark",
                    attrs: { "aria-hidden": "true" },
                    text: "·",
                  }),
                  el("span", { text: item.label })
                )
              )
            )
          )
        : null,
      suggestionsNode,
      suggestionsNode
        ? null
        : el("p", {
            class: "muted small configuration-suggestions-empty",
            text: "未检测到可用的 CI 建议命令；不会自动编造命令。请完成 CI 绑定与观测，或按配置检查项修改。",
          }),
      repairNode,
      el(
        "div",
        { class: "configuration-actions" },
        repairButton,
        ciButton,
        el("button", {
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "配置 CI 绑定",
          onclick: () => focusCiBindingCard(),
        }),
        el("button", {
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "重新检查",
          onclick: () => refreshCurrent(),
        })
      )
    );
  }

  function repairPlanDocument(raw) {
    const available = Boolean(
      raw &&
        typeof raw === "object" &&
        !Array.isArray(raw) &&
        raw.schema !== "change-harness/ui-error/v0.1"
    );
    if (!available) {
      return {
        available: false,
        errorCode:
          raw && raw.error && typeof raw.error.code === "string"
            ? raw.error.code
            : "",
        profile: "",
        status: "unavailable",
        confirmable: false,
        already_repaired: false,
        profile_blocked: false,
        blocked: false,
        changed: false,
        applied: false,
        writes_repository: false,
        would_write: [],
        written: [],
        changes: [],
        manual_blockers: [],
        remaining_manual_blockers: [],
        preview_token: "",
        preview_expires_at: null,
      };
    }
    const changes = array(raw.changes)
      .filter((item) => item && typeof item === "object" && !Array.isArray(item))
      .map((item) => ({
        path: typeof item.path === "string" ? item.path : "",
        field: typeof item.field === "string" ? item.field : "",
        phase: typeof item.phase === "string" ? item.phase : "",
        command_kind:
          typeof item.command_kind === "string" ? item.command_kind : "",
        placeholder:
          typeof item.placeholder === "string" ? item.placeholder : "",
        before: typeof item.before === "string" ? item.before : "",
        after: typeof item.after === "string" ? item.after : "",
        source: typeof item.source === "string" ? item.source : "",
      }))
      .filter((item) => item.field && item.after);
    const rawBlockers = Array.isArray(raw.remaining_manual_blockers)
      ? raw.remaining_manual_blockers
      : Array.isArray(raw.manual_blockers)
        ? raw.manual_blockers
        : [];
    const blockers = rawBlockers
      .filter((item) => item && typeof item === "object" && !Array.isArray(item))
      .map((item) => ({
        path: typeof item.path === "string" ? item.path : "",
        field: typeof item.field === "string" ? item.field : "",
        phase: typeof item.phase === "string" ? item.phase : "",
        code: typeof item.code === "string" ? item.code : "",
        tokens: array(item.tokens).filter(
          (token) => typeof token === "string" && token
        ),
        before: typeof item.before === "string" ? item.before : "",
        placeholder:
          typeof item.placeholder === "string" ? item.placeholder : "",
      }));
    const status = ["ready", "blocked", "no_changes", "applied"].includes(
      raw.status
    )
      ? raw.status
      : "blocked";
    return {
      available: true,
      errorCode: "",
      profile:
        typeof raw.profile === "string" && raw.profile
          ? raw.profile
          : typeof raw.profile_path === "string" && raw.profile_path
            ? raw.profile_path
            : "profiles/change-harness.json",
      status,
      confirmable: raw.confirmable === true,
      already_repaired: raw.already_repaired === true,
      profile_blocked: raw.profile_blocked === true,
      blocked: raw.blocked === true,
      changed: raw.changed === true,
      applied: raw.applied === true,
      writes_repository: raw.writes_repository === true,
      would_write: array(raw.would_write).filter(
        (item) => typeof item === "string" && item
      ),
      written: array(raw.written).filter(
        (item) => typeof item === "string" && item
      ),
      changes,
      manual_blockers: blockers,
      remaining_manual_blockers: blockers,
      preview_token:
        typeof raw.preview_token === "string" ? raw.preview_token : "",
      preview_expires_at:
        typeof raw.preview_expires_at === "string"
          ? raw.preview_expires_at
          : null,
    };
  }

  function currentRepairPlan(document) {
    const repoId =
      (document && document.repo && (document.repo.repo_id || document.repo.id)) ||
      state.activeId ||
      "";
    if (!repoId) return repairPlanDocument(null);
    return repairPlanDocument(state.repairPlanByRepo[repoId]);
  }

  function repairPlanState(plan) {
    const document = plan || repairPlanDocument(null);
    const blockers = array(document.remaining_manual_blockers);
    if (!document.available) {
      return {
        canApply: false,
        reason: document.errorCode
          ? repairErrorText({ code: document.errorCode })
          : "尚未读取验证命令修复计划；请重新检查。",
      };
    }
    if (document.confirmable === true && document.changes.length > 0) {
      return { canApply: true, reason: "" };
    }
    if (
      document.status === "no_changes" ||
      (document.already_repaired && document.changes.length === 0)
    ) {
      return {
        canApply: false,
        reason: "没有需要自动替换的模板占位验证命令。",
      };
    }
    const missingSuggestion = blockers.some(
      (item) => item.code === "missing_suggestion"
    );
    if (missingSuggestion) {
      return {
        canApply: false,
        reason:
          "未检测到已校验的 CI 建议命令；不会自动编造命令，请手动修复验证命令或先完成 CI 绑定与观测。",
      };
    }
    if (document.profile_blocked) {
      return {
        canApply: false,
        reason:
          "验证配置仍含无法自动替换的占位或疑似密钥内容；需要人工处理。",
      };
    }
    return {
      canApply: false,
      reason:
        "当前没有可自动应用的已验证 CI 命令；不会自动编造命令或修改其他文件。",
    };
  }

  function repairBlockerText(blocker) {
    if (!blocker || typeof blocker !== "object") {
      return "配置项仍需人工处理。";
    }
    const path = typeof blocker.path === "string" ? blocker.path : "";
    const field = typeof blocker.field === "string" ? blocker.field : "";
    const tokens = array(blocker.tokens).filter(
      (token) => typeof token === "string" && token
    );
    const tokenText = tokens.length
      ? `（${tokens.slice(0, 5).join("、")}${tokens.length > 5 ? "…" : ""}）`
      : "";
    if (blocker.code === "template_placeholder") {
      if (/(?:^|\/)apps\.yaml$/.test(path)) {
        return `${path || "root/apps.yaml"} 中的 App 条目仍是模板占位${tokenText}；需人工修复，自动修复不会修改该文件。`;
      }
      return `${path || "其他配置文件"} 仍包含模板占位${tokenText}；需人工修复，自动修复不会修改该文件。`;
    }
    if (blocker.code === "secret_like_content") {
      return `${path || field || "配置文件"} 含疑似密钥内容；自动修复拒绝修改，请手动检查（不会显示具体值）。`;
    }
    if (blocker.code === "missing_suggestion") {
      const kind =
        field.includes("tests") || field.includes("test")
          ? "测试"
          : field.includes("static")
            ? "静态检查"
            : field.includes("build")
              ? "构建"
              : "验证";
      return `${field || "验证命令"} 没有已校验的${kind}命令建议；不会自动编造命令，请手动修复。`;
    }
    if (blocker.code === "placeholder_only") {
      return `${field || path || "验证命令"} 不是精确占位命令；自动修复只替换精确占位，需手动编辑。`;
    }
    if (blocker.code === "manual_placeholder") {
      return `${field || path || "配置项"} 仍含模板占位${tokenText}；自动修复只替换精确的 phase 命令占位，需手动编辑。`;
    }
    return `${path || field || "配置项"} 仍需人工处理${tokenText}；自动修复不会修改它。`;
  }

  function repairErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    const labels = {
      "ui.repair.invalid_config":
        "无法读取 change-harness.yaml，自动修复不会猜测配置；请先在终端修正。",
      "ui.repair.invalid_profile":
        "验证配置档案无法读取或不是有效 JSON；请先在终端修正。",
      "ui.repair.invalid_profile_path": "验证配置档案路径无效；未写入任何文件。",
      "ui.repair.unsupported_profile":
        "自动修复只支持验证配置档案中的命令字段；不会修改 root/、App 或策略文件。",
      "ui.repair.profile_missing":
        "未找到验证配置档案；不会自动创建文件或推测验证命令。",
      "ui.repair.detection_failed":
        "仓库检测失败，无法确认可用的 CI 命令建议；未写入任何文件。",
      "ui.repair.invalid_query": "修复计划请求无效；请重新检查后重试。",
      "ui.repair.invalid_preview":
        "修复预览请求格式无效；未写入任何文件。",
      "ui.repair.invalid": "修复请求无效；未写入任何文件。",
      "ui.repair.secret_material":
        "请求被拒绝：自动修复不会接收密钥、令牌或密码输入。",
      "ui.repair.blocked":
        "验证配置仍被人工占位或疑似密钥内容阻塞；未写入任何文件。",
      "ui.repair.write_failed":
        "写入验证配置失败；未确认文件已更新，请重新检查。",
      "ui.repair.failed":
        "修复验证命令失败；未确认任何文件已写入，请重新检查。",
      "ui.action.preview_required":
        "需要先预览并取得确认令牌，再确认修复验证命令。",
      "ui.action.preview_invalid":
        "预览令牌无效、已过期或修复计划已变化；未写入任何文件，请重新预览。",
      "ui.action.unsafe_path":
        "验证配置路径无效或不安全；未写入任何文件。",
    };
    return (
      labels[code] ||
      "修复验证命令未完成；未确认任何文件已写入，请重新检查。"
    );
  }

  function configurationRepairNode(plan, repairState, errorMessage, success) {
    const document = plan || repairPlanDocument(null);
    const blockers = array(document.remaining_manual_blockers);
    const changesPreview = document.changes.length
      ? el(
          "ul",
          { class: "configuration-repair-changes" },
          ...document.changes.map((change) =>
            el(
              "li",
              { dataset: { repairField: change.field } },
              el("code", { text: change.field }),
              el("span", { class: "muted", text: " → " }),
              el("code", { text: change.after })
            )
          )
        )
      : null;
    return el(
      "div",
      {
        class: "configuration-repair",
        dataset: {
          repairState: document.available ? document.status : "unavailable",
          repairConfirmable: document.confirmable ? "true" : "false",
          repairChanges: String(document.changes.length),
        },
      },
      el(
        "div",
        { class: "configuration-repair-head" },
        el("strong", { text: "修复验证命令" }),
        el("span", {
          class: "muted small",
          text: " · 只替换验证配置档案中精确占位的 phase 命令；不修改 root/、App 或密钥",
        })
      ),
      changesPreview,
      repairState.canApply
        ? el("p", {
            class: "muted small",
            text: `将应用 ${document.changes.length} 个已校验的检测命令；先预览再确认，预览不会写入文件。`,
          })
        : el("p", {
            class: "muted small configuration-repair-reason",
            id: "repair-config-disabled-reason",
            text: repairState.reason,
          }),
      blockers.length
        ? el("p", {
            class: "muted small configuration-repair-blockers-note",
            text: `仍有 ${blockers.length} 项人工阻塞项（如 root/apps.yaml 模板占位）；修复不会修改这些文件，完成前不会启用 R2/真实保护。`,
          })
        : null,
      errorMessage
        ? el(
            "div",
            {
              class: "notice notice-danger",
              id: "repair-config-error",
              attrs: { role: "alert" },
            },
            el("strong", { text: "修复验证命令未完成" }),
            el("div", { text: errorMessage })
          )
        : null,
      success
        ? el(
            "div",
            {
              class: "notice notice-info",
              id: "repair-config-success",
              attrs: { role: "status" },
            },
            el("strong", { text: "验证命令已写入" }),
            el("div", { text: success.message })
          )
        : null
    );
  }

  function openRepairConfigPreviewDrawer(repoId, rawDocument) {
    const plan = repairPlanDocument(rawDocument);
    const profile = plan.profile || "profiles/change-harness.json";
    const changes = plan.changes;
    const blockers = plan.remaining_manual_blockers;
    const token = plan.preview_token;
    const canConfirm =
      plan.confirmable === true && Boolean(token) && changes.length > 0;
    const confirm = el("button", {
      id: "repair-config-confirm",
      class: "btn btn-primary",
      type: "button",
      text: "确认修复验证命令",
      disabled: canConfirm ? null : "disabled",
      attrs: { "aria-disabled": canConfirm ? "false" : "true" },
      onclick: canConfirm
        ? () => confirmRepairConfig(repoId, token, confirm)
        : null,
    });
    const changeNodes = changes.length
      ? changes.map((change) =>
          el(
            "article",
            {
              class: "repair-change",
              dataset: { repairField: change.field },
            },
            el(
              "div",
              { class: "repair-change-head" },
              el("strong", { text: change.field || "验证命令" }),
              el("span", {
                class: "muted small",
                text: change.phase ? ` · 阶段 ${change.phase}` : "",
              })
            ),
            el(
              "p",
              { class: "small repair-change-line" },
              el("span", { class: "muted", text: "当前：" }),
              el("code", { class: "repair-before", text: change.before })
            ),
            el(
              "p",
              { class: "small repair-change-line" },
              el("span", { class: "muted", text: "替换为：" }),
              el("code", { class: "repair-after", text: change.after })
            )
          )
        )
      : [el("p", { class: "muted small", text: "没有可应用的精确占位命令替换。" })];
    const blockerNodes = blockers.length
      ? el(
          "ul",
          { class: "repair-blockers" },
          ...blockers.map((blocker) =>
            el("li", {
              dataset: { repairBlocker: blocker.code || "manual" },
              text: repairBlockerText(blocker),
            })
          )
        )
      : el("p", {
          class: "muted small",
          text: "没有剩余人工阻塞项；仍需完成 CI 绑定与保护检查后才可能受保护。",
        });
    const wouldWrite = plan.would_write.length
      ? plan.would_write.join("、")
      : profile;
    openDrawer("预览修复验证命令", [
      notice(
        "预览不会写入任何文件",
        "确认只会替换验证配置档案中的精确占位命令字段；不会修改 root/、App、环境密钥或业务代码，也不会启用 R2/真实保护或声称保护生效。",
        "warn"
      ),
      drawerSection(
        "修复范围",
        kv([
          ["验证配置档案", el("code", { text: profile })],
          ["确认后写入", el("code", { text: wouldWrite })],
          [
            "替换字段",
            `${changes.length} 个精确占位命令（仅 phase command）`,
          ],
          ["不会修改", "root/、App、环境密钥、业务代码与保护设置"],
        ])
      ),
      drawerSection("精确替换（前 → 后）", ...changeNodes),
      drawerSection(
        "剩余人工阻塞项（不会自动修改）",
        blockers.length
          ? notice(
              "仍有剩余人工阻塞项",
              `仍有 ${blockers.length} 项人工阻塞项；完成这些项与 CI 绑定前，R2/真实保护保持关闭。`,
              "warn"
            )
          : null,
        blockerNodes
      ),
      drawerSection(
        "确认修复",
        el("p", {
          class: "small",
          text: `确认令牌只对本次预览的验证配置与替换计划有效，截止 ${formatTime(plan.preview_expires_at)}。页面不会显示或接收令牌、私钥或密码。`,
        }),
        confirm
      ),
    ]);
  }

  async function previewRepairConfig(repoId, button) {
    if (!repoId) {
      toast("无法确定当前仓库；未预览修复验证命令。");
      return;
    }
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在预览…";
    }
    try {
      const document = await apiRequest(
        `/api/v1/repos/${repoId}/actions/repair-config`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preview: true }),
        }
      );
      delete state.repairErrors[repoId];
      delete state.repairSuccess[repoId];
      const plan = repairPlanDocument(document);
      if (!plan.available || !plan.confirmable || !plan.changes.length) {
        const message =
          repairPlanState(plan).reason ||
          "当前没有可自动应用的验证命令修复；未写入任何文件。";
        state.repairErrors[repoId] = message;
        toast(message);
        await refreshCurrent();
        return;
      }
      if (!plan.preview_token) {
        const message =
          "预览未返回确认令牌，未写入任何文件；请重新检查后再预览。";
        state.repairErrors[repoId] = message;
        toast(message);
        await refreshCurrent();
        return;
      }
      openRepairConfigPreviewDrawer(repoId, document);
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览修复验证命令");
        return;
      }
      const message = repairErrorText(error);
      state.repairErrors[repoId] = message;
      toast(message);
      await refreshCurrent();
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = original;
      }
    }
  }

  async function confirmRepairConfig(repoId, token, button) {
    if (typeof token !== "string" || !token) {
      const message = "需要先预览并取得确认令牌，再确认修复验证命令。";
      state.repairErrors[repoId] = message;
      closeDrawer();
      toast(message);
      await refreshCurrent();
      return;
    }
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在应用…";
    }
    try {
      const document = await apiRequest(
        `/api/v1/repos/${repoId}/actions/repair-config`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preview: false, preview_token: token }),
        }
      );
      const plan = repairPlanDocument(document);
      const written = array(document?.written).filter(
        (item) => typeof item === "string" && item
      );
      const remaining = plan.remaining_manual_blockers.length;
      const message =
        plan.changed === false
          ? "验证配置已是最新，没有需要写入的更改；仍需完成人工阻塞项与 CI 绑定，保护尚未生效。"
          : `验证命令已写入${written.length ? ` ${written.join("、")}` : ""}；仍需处理 ${remaining} 项人工阻塞项并完成 CI 绑定，保护尚未生效。`;
      delete state.repairErrors[repoId];
      state.repairSuccess[repoId] = {
        written,
        remaining,
        changed: plan.changed !== false,
        message,
      };
      closeDrawer();
      toast(message);
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        closeDrawer();
        setFatalFromError(error, "无法确认修复验证命令");
        return;
      }
      const message = repairErrorText(error);
      state.repairErrors[repoId] = message;
      closeDrawer();
      toast(message);
      await refreshCurrent();
    }
  }

  function openCiSuggestionsDrawer(configuration) {
    const kinds = configurationSuggestionKinds(configuration.suggestions).filter(
      (kind) => kind.commands.length
    );
    const commands = kinds.flatMap((kind) => kind.commands);
    const copyAll = el("button", {
      class: "btn btn-secondary btn-small",
      type: "button",
      text: "复制全部建议命令",
    });
    copyAll.addEventListener("click", () => copyText(commands.join("\n"), copyAll));
    const placeholderWarning = configuration.hasPlaceholderIssues
      ? el(
          "div",
          { class: "notice notice-warn", attrs: { role: "note" } },
          el("strong", { text: "模板占位未解决" }),
          el("div", {
            text:
              "生成接入配置不会替换 profiles/change-harness.json 或 root/ 中的占位符；" +
              "必须先应用真实命令并解决模板占位并完成 CI 绑定，之后才会进入 R2/真实保护。",
          })
        )
      : el("p", {
          class: "muted small",
          text: "应用建议命令后，请回到本页点击“重新检查”确认状态；本页不会在本机运行测试或命令。",
        });
    openDrawer("使用检测到的 CI 命令", [
      el("p", {
        class: "small",
        text: "以下命令来自检测结果中的 CI 建议；本页不会直接写入仓库或修改业务代码。",
      }),
      array(configuration.suggestions.source).length
        ? el("p", {
            class: "small muted",
            text: `建议来源：${configuration.suggestions.source.join("、")}`,
          })
        : null,
      ...kinds.flatMap((kind) => [
        drawerSection(
          kind.label,
          el("p", { class: "small muted", text: `应用位置：${kind.where}` }),
          ...kind.commands.map((command) => commandBlock(command))
        ),
      ]),
      commands.length
        ? el("div", { class: "actions" }, copyAll)
        : el("p", { class: "muted small", text: "未检测到可用的建议命令。" }),
      placeholderWarning,
    ]);
  }

  function ciBindingDocument(raw) {
    const available = Boolean(
      raw &&
        typeof raw === "object" &&
        !Array.isArray(raw) &&
        raw.schema !== "change-harness/ui-error/v0.1"
    );
    if (!available) {
      return {
        available: false,
        repo: "",
        platform: "",
        protected_branch: "",
        status: "unavailable",
        evidence_obs: "unobserved",
        candidates: [],
        candidate_check_names: [],
        expected_check_names: [],
        observed_check_names: [],
        observed_checks: [],
        missing_check_names: [],
        binding: null,
        workflow: null,
        job: null,
        head_sha: null,
        local_head_sha: null,
        supported: false,
        binding_supported: false,
        observation_supported: false,
        support_status: "",
        live_support: "",
        capability: {},
        reason_code: "unavailable",
        network: false,
        reasons: [],
      };
    }
    const candidates = array(raw.candidates)
      .filter((item) => item && typeof item === "object" && !Array.isArray(item))
      .map((item) => ({
        workflow: typeof item.workflow === "string" ? item.workflow : "",
        job: typeof item.job === "string" ? item.job : "",
        name: typeof item.name === "string" ? item.name : "",
        check_names: array(item.check_names).filter((name) => typeof name === "string" && name),
        continue_on_error: item.continue_on_error === true,
      }))
      .filter((item) => item.workflow && item.job);
    const candidateNamesFromCandidates = [];
    for (const candidate of candidates) {
      for (const name of candidate.check_names) {
        if (!candidateNamesFromCandidates.includes(name)) candidateNamesFromCandidates.push(name);
      }
    }
    const candidate_check_names = array(raw.candidate_check_names).filter(
      (name) => typeof name === "string" && name
    );
    const binding =
      raw.binding && typeof raw.binding === "object" && !Array.isArray(raw.binding)
        ? {
            workflow: typeof raw.binding.workflow === "string" ? raw.binding.workflow : "",
            job: typeof raw.binding.job === "string" ? raw.binding.job : "",
            expected_check_names: array(raw.binding.expected_check_names).filter(
              (name) => typeof name === "string" && name
            ),
          }
        : null;
    const observedChecks = array(raw.observed_checks)
      .filter((item) => item && typeof item === "object" && !Array.isArray(item))
      .map((item) => ({
        name: typeof item.name === "string" ? item.name : "",
        conclusion: typeof item.conclusion === "string" ? item.conclusion : "",
        status: typeof item.status === "string" ? item.status : "",
        head_sha: typeof item.head_sha === "string" ? item.head_sha : "",
        app_slug: typeof item.app_slug === "string" ? item.app_slug : "",
      }))
      .filter((item) => item.name);
    const status = [
      "unbound",
      "bound",
      "awaiting_auth",
      "observed",
      "mismatch",
      "error",
    ].includes(raw.status)
      ? raw.status
      : "error";
    return {
      available: true,
      repo: typeof raw.repo === "string" ? raw.repo : "",
      platform: typeof raw.platform === "string" ? raw.platform : typeof raw.host === "string" ? raw.host : "",
      protected_branch: typeof raw.protected_branch === "string" ? raw.protected_branch : "",
      status,
      evidence_obs: typeof raw.evidence_obs === "string" ? raw.evidence_obs : "unobserved",
      candidates,
      candidate_check_names: candidate_check_names.length
        ? candidate_check_names
        : candidateNamesFromCandidates,
      expected_check_names: (() => {
        const names = array(raw.expected_check_names).filter(
          (name) => typeof name === "string" && name
        );
        return names.length ? names : binding ? binding.expected_check_names : [];
      })(),
      observed_check_names: array(raw.observed_check_names).filter(
        (name) => typeof name === "string" && name
      ),
      observed_checks: observedChecks,
      missing_check_names: array(raw.missing_check_names).filter(
        (name) => typeof name === "string" && name
      ),
      binding,
      workflow: typeof raw.workflow === "string" ? raw.workflow : binding ? binding.workflow : null,
      job: typeof raw.job === "string" ? raw.job : binding ? binding.job : null,
      head_sha: typeof raw.head_sha === "string" ? raw.head_sha : null,
      local_head_sha: typeof raw.local_head_sha === "string" ? raw.local_head_sha : null,
      supported: raw.supported === true,
      binding_supported: raw.binding_supported === true,
      observation_supported: raw.observation_supported === true,
      support_status: typeof raw.support_status === "string" ? raw.support_status : "",
      live_support: typeof raw.live_support === "string" ? raw.live_support : "",
      capability:
        raw.capability && typeof raw.capability === "object" && !Array.isArray(raw.capability)
          ? raw.capability
          : {},
      reason_code: typeof raw.reason_code === "string" ? raw.reason_code : "",
      network: raw.network === true,
      reasons: array(raw.reasons).filter((item) => typeof item === "string" && item),
    };
  }

  function ciBindingPlatformLabel(platform) {
    const value = String(platform || "").toLowerCase();
    if (value === "github" || value === "github.com") return "GitHub";
    if (value === "gitlab" || value === "gitlab.com") return "GitLab";
    if (value === "gerrit") return "Gerrit";
    return value ? "未识别平台" : "未识别平台";
  }

  function ciBindingStatusMeta(document) {
    const status = document?.status || "error";
    const table = {
      unavailable: { label: "暂不可用", tone: "skip" },
      unbound: { label: "未绑定", tone: "warn" },
      bound: { label: "已绑定，待观测", tone: "info" },
      awaiting_auth: { label: "等待 GitHub 认证", tone: "warn" },
      observed: { label: "已观测到检查成功", tone: "info" },
      mismatch: { label: "观测不匹配", tone: "fail" },
      error: { label: "观测失败", tone: "fail" },
    };
    return table[status] || { label: "状态未知", tone: "skip" };
  }

  function ciBindingHostBlocker(document) {
    const platform = String(document?.platform || "").toLowerCase();
    if (platform.includes("gitlab")) {
      return "GitLab 只提供流水线或 commit status，不是 GitHub check-run；当前环境不支持绑定观测，也不会伪造检查结果。";
    }
    if (platform.includes("gerrit")) {
      return "Gerrit 没有 check-run API；标签或评论不是 check-run，当前环境不支持绑定观测。";
    }
    return "未检测到受支持的 GitHub 仓库 remote；CI 绑定与 check-run 观测需要 GitHub 仓库。";
  }

  function ciBindingReasonText(document) {
    const code = String(document?.reason_code || "");
    const missing = array(document?.missing_check_names);
    if (document?.status === "observed") {
      return "已观测到匹配的检查运行；仅代表该 head SHA 上的检查结果，不代表分支保护或合并授权。";
    }
    if (code === "unsupported_host") return ciBindingHostBlocker(document);
    if (code === "repo_required" || code === "invalid_repository") {
      return "需要精确的 GitHub owner/name 仓库标识才能绑定或观测 CI。";
    }
    if (code === "state_invalid") {
      return "本地 CI 绑定状态无效；请检查本地状态目录后重试。";
    }
    if (code === "target_mismatch") {
      return "已保存的绑定目标与当前仓库或保护分支不一致；请重新绑定。";
    }
    if (code === "head_sha_required" || code === "invalid_head_sha") {
      return "无法读取本地 HEAD 提交 SHA；请先在仓库中创建提交。";
    }
    if (code === "auth_required") {
      return "需要后端注入只读 GitHub 凭据才能观测 check-run；页面不会要求粘贴令牌。";
    }
    if (code === "auth_rejected") {
      return "GitHub 拒绝了只读凭据或权限不足。";
    }
    if (code === "token_provider_failed") {
      return "只读 GitHub 凭据提供失败；未观测到匹配检查。";
    }
    if (code === "api_request_failed") {
      return "GitHub check-run API 请求失败；未观测到匹配检查。";
    }
    if (code === "api_http_error") {
      return "GitHub check-run API 返回错误；未观测到匹配检查。";
    }
    if (code === "api_response_invalid") {
      return "GitHub check-run API 响应无效；未观测到匹配检查。";
    }
    if (code === "observer_failed" || code === "observer_invalid") {
      return "check-run 观测器不可用或失败；未观测到匹配检查。";
    }
    if (code === "invalid_check_name" || code === "invalid_check_names" || code === "invalid_expected_app" || code === "invalid_expected_installation") {
      return "绑定目标或期望检查名无效，未观测到匹配检查。";
    }
    if (code === "evidence_mismatch") {
      if (missing.length) {
        return `缺少期望检查：${missing.join("、")}；其余检查运行不满足名称、提交、App 身份或成功结论要求。`;
      }
      return "观测到的检查运行不满足绑定的名称、提交、App 身份或成功结论要求。";
    }
    if (code === "evidence_pending") {
      return "期望检查尚未全部完成并成功；仍无观测证据。";
    }
    if (code === "evidence_not_observed") {
      return "已绑定，但尚未观测到匹配的检查运行。";
    }
    if (code === "unbound") {
      return "尚未确认 CI 绑定；候选检查仅为本地检测，不是观测证据。";
    }
    return "观测未完成；候选检查不会被当作已观测证据。";
  }

  function ciBindingAuthState(document) {
    if (!document || !document.available) {
      return {
        label: "状态未知",
        tone: "skip",
        detail: "无法读取 CI 绑定状态；不会声称已观测或已绑定。",
      };
    }
    if (!document.supported || !document.binding_supported) {
      return {
        label: "不支持",
        tone: "fail",
        detail: ciBindingHostBlocker(document),
      };
    }
    if (document.status === "awaiting_auth") {
      if (document.reason_code === "auth_rejected") {
        return {
          label: "GitHub 拒绝只读凭据",
          tone: "fail",
          detail: "只读凭据无效或权限不足；页面不会要求粘贴令牌。",
        };
      }
      return {
        label: "缺少只读凭据",
        tone: "warn",
        detail: "后端未注入只读 GitHub 凭据；可保存本地绑定，但观测会停留在等待认证。",
      };
    }
    if (document.status === "error") {
      return {
        label: "观测/传输错误",
        tone: "fail",
        detail: ciBindingReasonText(document),
      };
    }
    if (document.network === true || document.status === "observed" || document.status === "mismatch") {
      return {
        label: "只读传输已调用",
        tone: "info",
        detail: "已通过只读 GitHub check-run API 读取；这不代表分支保护或合并授权。",
      };
    }
    return {
      label: "尚未验证",
      tone: "skip",
      detail: "需要后端注入只读 GitHub 凭据才能观测 check-run；页面不读取也不要求粘贴令牌。",
    };
  }

  function ciBindingCanBind(document) {
    if (!document || !document.available) return false;
    if (!document.supported || !document.binding_supported) return false;
    if (!document.repo || !document.protected_branch) return false;
    if (["unsupported_host", "repo_required", "state_invalid"].includes(document.reason_code)) {
      return false;
    }
    return document.candidates.length > 0;
  }

  function ciBindingBlockerText(document) {
    if (!document || !document.available) {
      return "CI 绑定接口暂不可用；请确认本地控制台仍在运行后重试。";
    }
    if (!document.supported || !document.binding_supported) {
      return ciBindingHostBlocker(document);
    }
    if (["repo_required", "state_invalid", "unsupported_host"].includes(document.reason_code)) {
      return ciBindingReasonText(document);
    }
    if (document.candidates.length === 0) {
      return "未检测到可绑定的 GitHub workflow job；请先在仓库中保留或配置 CI workflow。";
    }
    return "";
  }

  function ciBindingCheckChips(names, emptyText, tone = "info") {
    const values = array(names).filter((name) => typeof name === "string" && name);
    if (!values.length) return el("span", { class: "muted", text: emptyText });
    return el(
      "div",
      { class: "chip-row" },
      ...values.map((name) => badge(name, tone))
    );
  }

  function ciBindingConclusionText(value) {
    const labels = {
      success: "成功",
      failure: "失败",
      neutral: "中性",
      cancelled: "已取消",
      skipped: "已跳过",
      timed_out: "超时",
      action_required: "需要操作",
      stale: "已过期",
      queued: "排队中",
      in_progress: "进行中",
      completed: "已完成",
    };
    return labels[String(value || "").toLowerCase()] || "状态未知";
  }

  function ciBindingObservedNode(document) {
    const checks = array(document?.observed_checks);
    const names = array(document?.observed_check_names);
    if (!checks.length && !names.length) {
      return el("span", { class: "muted", text: "尚未观测到匹配的检查运行" });
    }
    if (!checks.length) {
      return el(
        "div",
        { class: "chip-row" },
        ...names.map((name) => badge(name, "info"))
      );
    }
    return el(
      "ul",
      { class: "ci-binding-observed-list" },
      ...checks.map((check) =>
        el(
          "li",
          { dataset: { observedCheck: check.name } },
          el("strong", { text: check.name }),
          el("span", {
            class: "muted small",
            text: ` · ${ciBindingConclusionText(check.status)} · 结论：${ciBindingConclusionText(check.conclusion)}${check.app_slug ? ` · 来源 App：${check.app_slug}` : ""}`,
          })
        )
      )
    );
  }

  function ciBindingErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    const labels = {
      "ui.ci_binding.invalid": "CI 绑定请求无效；请重新检查后重试。",
      "ui.ci_binding.invalid_preview": "CI 绑定请求格式无效；请重新检查后重试。",
      "ui.ci_binding.secret_material": "请求被拒绝：页面不会提交令牌、私钥或密码。",
      "ui.ci_binding.unsupported_host": "当前托管平台不支持 GitHub check-run 绑定与观测；不会伪造结果。",
      "ui.ci_binding.no_candidates": "未检测到可绑定的 GitHub workflow job；请先配置 CI workflow。",
      "ui.ci_binding.invalid_workflow": "工作流路径无效；请从检测到的候选中重新选择。",
      "ui.ci_binding.unknown_workflow": "工作流不在检测到的候选中；本页不会猜测工作流。",
      "ui.ci_binding.ambiguous_workflow": "工作流匹配不唯一；请从候选中选择精确目标。",
      "ui.ci_binding.invalid_job": "Job 名称无效；请从检测到的候选中重新选择。",
      "ui.ci_binding.job_not_found": "未找到所选 workflow job；请重新检测并刷新候选。",
      "ui.ci_binding.selection_required": "需要选择精确的 workflow 与 job 才能预览绑定。",
      "ui.ci_binding.ambiguous_job": "多个候选 job 同名；请从候选中选择明确条目。",
      "ui.ci_binding.branch_mismatch": "绑定分支必须与受保护分支一致；本页不提供第二个分支输入。",
      "ui.ci_binding.invalid_check_names": "期望检查名必须来自检测结果中的安全精确名称，不能猜测。",
      "ui.ci_binding.repo_required": "需要精确的 GitHub owner/name 仓库标识才能绑定。",
      "ui.ci_binding.repo_mismatch": "绑定目标与应用身份不属于当前仓库；请重新检查身份。",
      "ui.ci_binding.invalid_app_identity": "App 身份缺失、占位或与仓库不匹配；请先完成身份创建与安装。",
      "ui.ci_binding.invalid": "CI 绑定请求无效；未写入本地绑定。",
      "ui.action.preview_required": "需要先预览并取得确认令牌，再确认绑定。",
      "ui.action.preview_invalid": "预览已失效或绑定目标已变化；请重新预览后再确认。",
      "ui.ci_binding.failed": "CI 绑定操作失败；请重试。",
    };
    return labels[code] || "CI 绑定操作失败，未确认写入；请重试。";
  }

  function focusCiBindingCard() {
    const card = $("ci-binding-card");
    if (!card) return;
    if (typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    const title = $("ci-binding-title");
    if (title) {
      title.setAttribute("tabindex", "-1");
      title.focus({ preventScroll: true });
    }
  }

  async function refreshCiBindingStatus(repoId) {
    delete state.ciBindingErrors[repoId];
    await refreshCurrent();
  }

  async function previewCiBinding(repoId, candidate, button) {
    if (!candidate || !candidate.workflow || !candidate.job) {
      toast("未选择有效的 CI 候选；请重新检查检测结果。");
      return;
    }
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在预览…";
    }
    try {
      const document = await apiRequest(`/api/v1/repos/${repoId}/actions/ci-binding`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: true,
          workflow: candidate.workflow,
          job: candidate.job,
        }),
      });
      delete state.ciBindingErrors[repoId];
      if (!document || typeof document.preview_token !== "string" || !document.preview_token) {
        const message = "预览未返回确认令牌，未写入本地绑定；请重试。";
        state.ciBindingErrors[repoId] = message;
        toast(message);
        await refreshCurrent();
        return;
      }
      openCiBindingPreviewDrawer(repoId, document);
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览 CI 绑定");
        return;
      }
      const message = ciBindingErrorText(error);
      state.ciBindingErrors[repoId] = message;
      toast(message);
      await refreshCurrent();
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = original;
      }
    }
  }

  async function confirmCiBinding(repoId, binding, token, workflow, job, button) {
    if (!binding || typeof token !== "string" || !token) {
      const message = "需要先预览并取得确认令牌，再确认绑定。";
      state.ciBindingErrors[repoId] = message;
      closeDrawer();
      toast(message);
      await refreshCurrent();
      return;
    }
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在确认…";
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/ci-binding`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: false,
          workflow,
          job,
          expected_check_names: array(binding.expected_check_names),
          preview_token: token,
        }),
      });
      delete state.ciBindingErrors[repoId];
      closeDrawer();
      toast("已保存本地 CI 绑定；绑定只是本地意图，不代表检查成功或分支保护生效。");
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        closeDrawer();
        setFatalFromError(error, "无法确认 CI 绑定");
        return;
      }
      const message = ciBindingErrorText(error);
      state.ciBindingErrors[repoId] = message;
      closeDrawer();
      toast(message);
      await refreshCurrent();
    }
  }

  function openCiBindingPreviewDrawer(repoId, document) {
    const binding = document.binding || {};
    const workflow = String(document.workflow || binding.workflow || "");
    const job = String(document.job || binding.job || "");
    const token = typeof document.preview_token === "string" ? document.preview_token : "";
    const expected = array(document.expected_check_names);
    const candidates = array(document.candidate_check_names);
    const previewStatus = document.status === "bound" ? "已有绑定，确认后覆盖" : "未绑定";
    const confirm = el("button", {
      id: "ci-binding-confirm",
      class: "btn btn-primary",
      type: "button",
      text: "确认绑定",
      onclick: () => confirmCiBinding(repoId, binding, token, workflow, job, confirm),
    });
    openDrawer("预览 CI 绑定", [
      notice(
        "只保存本地非 secret 绑定",
        "确认只会把精确的仓库、保护分支、workflow/job 与期望检查名保存为仓库外的本地状态；不会修改仓库、启用保护、创建 required check 或声称检查成功。",
        "warn"
      ),
      drawerSection(
        "绑定目标",
        kv([
          ["仓库", el("code", { text: String(document.repo || "未解析") })],
          ["保护分支", el("code", { text: String(document.protected_branch || "未读取") })],
          ["工作流", el("code", { text: workflow || "未提供" })],
          ["Job", el("code", { text: job || "未提供" })],
          ["本地 HEAD", el("code", { class: "ci-binding-sha", text: String(document.local_head_sha || "未读取") })],
          ["当前状态", previewStatus],
        ])
      ),
      drawerSection(
        "期望检查名",
        el("p", { class: "small muted", text: "期望检查名来自后端检测候选；确认前不会由页面推断或修改。" }),
        ciBindingCheckChips(expected, "未提供期望检查名", "info")
      ),
      drawerSection(
        "候选检查（仅本地检测，非观测证据）",
        ciBindingCheckChips(candidates, "未检测到候选检查", "skip")
      ),
      drawerSection(
        "确认绑定",
        el("p", {
          class: "small",
          text: `确认令牌只对本次预览的仓库、分支与目标有效，截止 ${formatTime(document.preview_expires_at)}。页面不会显示令牌、私钥或密码，也不会启用保护。`,
        }),
        confirm
      ),
    ]);
  }

  function ciBindingRows(entries) {
    return el(
      "dl",
      { class: "verification-rows ci-binding-rows" },
      ...entries
        .filter((entry) => entry && entry[1] !== null && entry[1] !== undefined && entry[1] !== "")
        .map(([label, value]) =>
          el(
            "div",
            { class: "verification-row" },
            el("dt", {}, el("span", { text: label })),
            el("dd", {}, value instanceof Node ? value : text(value))
          )
        )
    );
  }

  function ciBindingCard(raw, context = {}) {
    const repoId = context?.repo?.repo_id || state.activeId || "";
    const document = ciBindingDocument(raw);
    const meta = ciBindingStatusMeta(document);
    const auth = ciBindingAuthState(document);
    const blocker = ciBindingBlockerText(document);
    const canBind = ciBindingCanBind(document);
    const errorMessage = repoId ? state.ciBindingErrors[repoId] || "" : "";
    const platformLabel = ciBindingPlatformLabel(document.platform);
    const supportLabel = !document.supported
      ? "不支持"
      : document.binding_supported
        ? document.live_support === "implemented_unverified"
          ? "已实现（未在真实仓库验证）"
          : "支持绑定"
        : "仅契约，不支持绑定";
    const bindingNode = document.binding
      ? el(
          "span",
          {},
          el("code", { text: document.workflow || document.binding.workflow }),
          el("span", { class: "muted small", text: " / " }),
          el("code", { text: document.job || document.binding.job })
        )
      : el("span", { class: "muted", text: "尚未绑定" });
    const candidateSection = canBind
      ? el(
          "div",
          { class: "ci-binding-candidates" },
          el("h5", { text: "可绑定的候选工作流" }),
          el("p", {
            class: "small muted",
            text: "候选来自本地 workflow 检测，只用于选择精确目标；绑定前不会当作已观测检查。",
          }),
          el(
            "ul",
            { class: "ci-binding-candidate-list" },
            ...document.candidates.map((candidate, index) => {
              const button = el("button", {
                id: `ci-binding-preview-${index}`,
                class: "btn btn-ghost btn-small",
                type: "button",
                text: "预览绑定",
                onclick: () => previewCiBinding(repoId, candidate, button),
              });
              return el(
                "li",
                {
                  class: "ci-binding-candidate",
                  dataset: { ciWorkflow: candidate.workflow, ciJob: candidate.job },
                },
                el(
                  "div",
                  { class: "ci-binding-candidate-head" },
                  el("strong", { text: candidate.name || candidate.job }),
                  el("span", { class: "muted small" }, " ", el("code", { text: candidate.workflow }), " / ", el("code", { text: candidate.job }))
                ),
                ciBindingCheckChips(candidate.check_names, "未声明检查名", "skip"),
                button
              );
            })
          )
        )
      : null;
    const observeDisabled = !document.binding || !document.observation_supported;
    const children = [
      el(
        "div",
        { class: "verification-head ci-binding-head" },
        el("h4", { id: "ci-binding-title", text: "CI 绑定与观测" }),
        el(
          "div",
          { class: "chip-row" },
          badge(meta.label, meta.tone),
          badge(platformLabel, document.supported ? "info" : "skip")
        )
      ),
      el("p", {
        class: "ci-binding-summary",
        text: "绑定只是本地意图；只有真实匹配的 check-run 观测才算证据，不代表分支保护、R2 或合并授权。",
      }),
    ];
    if (!document.available) {
      children.push(
        notice(
          "CI 绑定暂不可用",
          ciBindingBlockerText(document),
          "warn"
        )
      );
    }
    if (errorMessage) {
      children.push(
        el(
          "div",
          { class: "notice notice-danger", id: "ci-binding-error", attrs: { role: "alert" } },
          el("strong", { text: "CI 绑定操作未完成" }),
          el("div", { text: errorMessage })
        )
      );
    }
    if (blocker) {
      children.push(notice("CI 绑定受阻", blocker, "warn"));
    } else if (document.status === "awaiting_auth" || document.status === "error") {
      children.push(
        notice(
          document.status === "awaiting_auth" ? "等待 GitHub 认证" : "CI 观测失败",
          ciBindingReasonText(document),
          document.status === "awaiting_auth" ? "warn" : "danger"
        )
      );
    }
    children.push(
      ciBindingRows([
        ["仓库", el("code", { text: document.repo || "未解析" })],
        ["保护分支", el("code", { text: document.protected_branch || "未读取" })],
        [
          "本地 HEAD",
          el("code", { class: "ci-binding-sha", text: document.local_head_sha || "尚未读取" }),
        ],
        [
          "观测 head SHA",
          el("code", { class: "ci-binding-sha", text: document.head_sha || "绑定后读取本地 HEAD" }),
        ],
        [
          "认证 / 传输",
          el(
            "div",
            { class: "ci-binding-auth" },
            badge(auth.label, auth.tone),
            el("span", { class: "muted small", text: auth.detail })
          ),
        ],
        ["平台支持", `${platformLabel} · ${supportLabel}`],
        ["候选检查（本地检测，非观测证据）", ciBindingCheckChips(document.candidate_check_names, "未检测到候选检查", "skip")],
        ["绑定目标", bindingNode],
        ["期望检查名（绑定）", ciBindingCheckChips(document.expected_check_names, "尚未绑定", "info")],
        ["已观测检查", ciBindingObservedNode(document)],
        ["缺失期望检查", document.missing_check_names.length ? ciBindingCheckChips(document.missing_check_names, "", "warn") : el("span", { class: "muted", text: "无" })],
        ["证据说明", ciBindingReasonText(document)],
      ]),
      candidateSection,
      el(
        "div",
        { class: "actions ci-binding-actions" },
        el("button", {
          id: "ci-binding-check",
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "检查状态",
          onclick: () => refreshCiBindingStatus(repoId),
        }),
        document.binding
          ? el("button", {
              id: "ci-binding-observe",
              class: "btn btn-secondary btn-small",
              type: "button",
              text: document.status === "awaiting_auth" ? "重试观测检查运行" : "观测检查运行",
              disabled: observeDisabled ? "disabled" : null,
              attrs: { "aria-disabled": observeDisabled ? "true" : "false" },
              onclick: observeDisabled ? null : () => refreshCiBindingStatus(repoId),
            })
          : null
      ),
      el("p", {
        class: "muted small ci-binding-caveat",
        text: "本页不读取、不要求粘贴令牌或私钥；若后端未注入只读 GitHub 凭据，观测会停留在等待认证，而不会声称检查成功。观测成功也不等于分支保护或 R2 已启用。",
      })
    );
    return el(
      "section",
      {
        id: "ci-binding-card",
        class: "verification-block ci-binding-card",
        attrs: { "aria-labelledby": "ci-binding-title" },
        dataset: {
          ciBindingStatus: document.status,
          ciBindingEvidence: document.evidence_obs,
          ciBindingSupported: String(document.supported),
          ciBindingCanBind: String(canBind),
        },
      },
      ...children
    );
  }

  function verificationConfigCard(document, options = {}) {
    const verification = verificationDocument(document);
    const runner = verificationRunner(document);
    const configuration = configurationCheckModel(document);
    const state = verificationState(document, verification, runner, configuration);
    const readOnlyNote = "只读取检测结果；本页不会在本机运行测试或执行验证命令。";
    const headBadges = [badge(state.label, state.tone)];
    if (document?.repo?.source === "local") headBadges.push(badge("本地未托管", "skip"));
    const head = el(
      "div",
      { class: "verification-head" },
      el("h4", { id: "verification-config-title", text: "验证配置（自动）" }),
      el("div", { class: "chip-row" }, ...headBadges)
    );
    if (!verification) {
      return el(
        "section",
        {
          class: "verification-block verification-config-card",
          attrs: { "aria-labelledby": "verification-config-title" },
          dataset: { verificationState: state.label },
        },
        head,
        el("p", {
          class: "muted small",
          text: `${readOnlyNote}要求就绪不代表仓库已受保护。`,
        }),
        configurationCheckSection(document, configuration),
        el("p", {
          class: "muted small",
          text: "未读取到验证要求；不会推测语言、依赖或测试命令。",
        }),
        el("p", {
          class: "verification-note",
          text: "未检测到测试命令。可先 R0/shadow，R2 不启用。",
        }),
        verificationRows([
          {
            id: "runner",
            label: "执行环境",
            source: runner.status === "unbound" ? "默认" : null,
            value: verificationRunnerNode(document),
          },
        ]),
        verificationAdvanced(null, runner)
      );
    }
    const runtime =
      verification.runtime && typeof verification.runtime === "object" && !Array.isArray(verification.runtime)
        ? verification.runtime
        : {};
    const commands = verificationCommands(verification);
    const entries = verificationLockfileEntries(verification.lockfiles);
    const matrix = verificationMatrixEntries(verification.matrix);
    const checks = verificationChecks(verification.ci_checks);
    const readiness = verificationReadiness(verification);
    const sources = verificationSources(verification);
    const manager = verification.dependency_manager
      ? String(verification.dependency_manager)
      : "";
    const managerKnown = manager && manager.toLowerCase() !== "unknown";
    const runtimeSource =
      verificationSourceLabel(sources.runtime) || verificationSourceLabel(runtime.source);
    const dependencySource =
      verificationSourceLabel(sources.dependency_manager) ||
      verificationSourceLabel(sources.lockfiles) ||
      (entries.length || ["uv", "poetry"].includes(manager.toLowerCase())
        ? "pyproject"
        : managerKnown
          ? "config"
          : null);
    const commandSources =
      sources.commands && typeof sources.commands === "object" && !Array.isArray(sources.commands)
        ? sources.commands
        : {};
    const ciSource =
      verificationSourceLabel(sources.ci_checks) ||
      verificationSourceLabel(sources.matrix) ||
      (matrix.length || checks.length ? "CI" : null);
    const rows = [
      { id: "runtime", label: "运行时", source: runtimeSource, value: verificationRuntimeNode(runtime) },
      {
        id: "dependency",
        label: "依赖管理",
        source: dependencySource,
        value: managerKnown ? manager : el("span", { class: "muted", text: "未检测到" }),
      },
      { id: "lockfiles", label: "锁文件", source: dependencySource, value: verificationLockfilesNode(entries) },
      {
        id: "test",
        label: "测试",
        source: verificationSourceLabel(commandSources.test),
        value: verificationCommandNode(commands.test),
      },
      {
        id: "build",
        label: "构建",
        source: verificationSourceLabel(commandSources.build),
        value: verificationCommandNode(commands.build),
      },
      {
        id: "static",
        label: "静态检查",
        source: verificationSourceLabel(commandSources.static),
        value: verificationCommandNode(commands.static),
      },
      { id: "matrix", label: "CI 矩阵", source: ciSource, value: verificationMatrixNode(matrix) },
      { id: "checks", label: "CI 检查", source: ciSource, value: verificationChecksNode(checks) },
      {
        id: "readiness",
        label: "要求状态",
        source: null,
        value: readiness.detail
          ? el(
              "div",
              { class: "verification-readiness" },
              badge(readiness.label, readiness.tone),
              el("span", { class: "muted small", text: readiness.detail })
            )
          : badge(readiness.label, readiness.tone),
      },
      {
        id: "runner",
        label: "执行环境",
        source: runner.status === "unbound" ? "默认" : null,
        value: verificationRunnerNode(document),
      },
    ];
    const testNote =
      !commands.test || isPlaceholder(commands.test)
        ? el("p", {
            class: "verification-note",
            text: "未检测到测试命令。可先 R0/shadow，R2 不启用。",
          })
        : null;
    return el(
      "section",
      {
        class: "verification-block verification-config-card",
        attrs: { "aria-labelledby": "verification-config-title" },
        dataset: { verificationState: state.label },
      },
      head,
      el("p", {
        class: "muted small",
        text: `${readOnlyNote}要求就绪不代表仓库已受保护。`,
      }),
      configurationCheckSection(document, configuration),
      verificationRows(
        options.compact
          ? rows.filter((row) =>
              ["test", "build", "static", "readiness", "runner"].includes(row.id)
            )
          : rows
      ),
      testNote,
      verificationAdvanced(verification, runner)
    );
  }

  function ciGuidanceCandidate(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return null;
    const path = typeof value.path === "string" && value.path.trim() ? value.path.trim() : null;
    return {
      id: value.id !== null && value.id !== undefined && String(value.id).trim() ? String(value.id).trim() : null,
      path,
      content: typeof value.content === "string" ? value.content : "",
      prerequisites: array(value.prerequisites).map(ciGuidanceTextItem).filter(Boolean),
      requires: array(value.requires).map(ciGuidanceTextItem).filter(Boolean),
      write_supported: value.write_supported === true,
    };
  }

  function ciGuidanceTextItem(item) {
    if (typeof item === "string" && item.trim()) return item.trim();
    if (item && typeof item === "object" && !Array.isArray(item)) {
      for (const key of ["label", "title", "name", "id", "description", "detail"]) {
        const value = item[key];
        if (value !== null && value !== undefined && String(value).trim()) return String(value).trim();
      }
    }
    return null;
  }

  function ciGuidanceActionKind(action) {
    const id = String(action?.id || "").trim().toLowerCase();
    const label = String(action?.label || "").trim();
    if (/write|apply|save/.test(id)) return "write";
    if (/preview/.test(id)) return "preview";
    if (/generate|recommend|create/.test(id)) return "generate";
    if (/external/.test(id)) return "external";
    if (/later|defer|skip|not_now/.test(id)) return "later";
    if (/生成|推荐/.test(label) && !/写入|应用/.test(label)) return "generate";
    if (/预览/.test(label) && !/写入|应用/.test(label)) return "preview";
    if (/写入|应用/.test(label)) return "write";
    if (/外部\s*CI/.test(label)) return "external";
    if (/稍后/.test(label)) return "later";
    return "other";
  }

  function ciGuidanceActions(value) {
    return array(value)
      .map((item, index) => {
        if (typeof item === "string" && item.trim()) {
          const id = item.trim();
          return { id, label: null, enabled: true, kind: ciGuidanceActionKind({ id }), endpoint: null };
        }
        if (!item || typeof item !== "object" || Array.isArray(item)) return null;
        const id =
          item.id !== null && item.id !== undefined && String(item.id).trim()
            ? String(item.id).trim()
            : `action-${index}`;
        const label =
          item.label !== null && item.label !== undefined && String(item.label).trim()
            ? String(item.label).trim()
            : null;
        const endpoint =
          typeof item.endpoint === "string" && item.endpoint.trim()
            ? item.endpoint.trim()
            : typeof item.path === "string" && item.path.trim()
              ? item.path.trim()
              : null;
        return {
          id,
          label,
          enabled: item.enabled !== false,
          kind: ciGuidanceActionKind({ id, label: label || "" }),
          endpoint,
        };
      })
      .filter(Boolean);
  }

  function ciGuidanceDocument(raw) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      return {
        available: false,
        status: "unavailable",
        platform: null,
        existing_checks: [],
        candidate: null,
        actions: [],
        reason: null,
      };
    }
    if (raw.schema === "change-harness/ui-error/v0.1" || (raw.error && !raw.status)) {
      return {
        available: false,
        status: "unavailable",
        platform: null,
        existing_checks: [],
        candidate: null,
        actions: [],
        reason: null,
      };
    }
    const rawStatus = typeof raw.status === "string" ? raw.status.trim().toLowerCase() : "";
    const status = ["existing", "missing", "unsupported"].includes(rawStatus) ? rawStatus : "unknown";
    return {
      available: true,
      schema: typeof raw.schema === "string" ? raw.schema : null,
      platform: typeof raw.platform === "string" && raw.platform.trim() ? raw.platform.trim() : null,
      status,
      existing_checks: array(raw.existing_checks),
      candidate: ciGuidanceCandidate(raw.candidate),
      actions: ciGuidanceActions(raw.actions),
      reason: typeof raw.reason === "string" && raw.reason.trim() ? raw.reason.trim() : null,
    };
  }

  function ciGuidancePlatformKey(value) {
    const normalized = String(value || "").trim().toLowerCase();
    if (!normalized) return "unknown";
    if (normalized.includes("github")) return "github";
    if (normalized.includes("gitlab")) return "gitlab";
    if (normalized.includes("gerrit")) return "gerrit";
    return normalized;
  }

  function ciGuidancePlatformLabel(value) {
    const key = ciGuidancePlatformKey(value);
    if (key === "github") return "GitHub";
    if (key === "gitlab") return "GitLab";
    if (key === "gerrit") return "Gerrit";
    if (key === "unknown") return "平台未知";
    return String(value || "").trim() || "平台未知";
  }

  function ciGuidanceHasTest(context) {
    const verification = verificationDocument(context);
    if (verification) {
      const commands = verificationCommands(verification);
      return Boolean(commands.test && String(commands.test).trim());
    }
    const fallback = context && typeof context === "object" ? context.test_command : null;
    return Boolean(fallback && String(fallback).trim());
  }

  function ciGuidanceChecksNode(checks) {
    const labels = checks.map(detectionCheckLabel).filter(Boolean);
    if (!labels.length) return el("span", { class: "muted", text: "未列出检查名称" });
    return el("div", { class: "chip-row" }, ...labels.map((label) => badge(label, "info")));
  }

  function ciGuidanceList(items, emptyText) {
    if (!items.length) return el("p", { class: "muted small", text: emptyText });
    return el(
      "ul",
      { class: "ci-guidance-list" },
      ...items.map((item) => el("li", { text: item }))
    );
  }

  function ciGuidanceActionLabel(action) {
    if (action.kind === "generate") return "生成推荐验证工作流";
    if (action.kind === "external") return "使用外部 CI";
    if (action.kind === "later") return "稍后配置";
    if (action.kind === "preview") return "预览推荐验证工作流";
    if (action.kind === "write") return action.label || "写入推荐验证工作流";
    return action.label || "继续";
  }

  function ciGuidanceWriteAction(guidance) {
    if (!guidance || !guidance.available) return null;
    return guidance.actions.find((action) => action.kind === "write" && action.enabled) || null;
  }

  function openCiExternalDrawer(guidance) {
    const platformKey = ciGuidancePlatformKey(guidance.platform);
    const platform = ciGuidancePlatformLabel(guidance.platform);
    let detail =
      "如需绑定外部 CI，请在外部 CI 中运行验证并产生可绑定的检查；本控制台不会创建、修改或写入外部 CI 配置。";
    if (platformKey === "gitlab") {
      detail =
        "绑定外部 CI 前，请在 GitLab 项目中确认流水线会产生所需检查，并在项目设置或分支保护中手动绑定；本控制台不会写入 .gitlab-ci.yml 或修改项目设置。";
    } else if (platformKey === "gerrit") {
      detail =
        "请在 Gerrit 中绑定外部 CI：在外部 CI 中运行验证并回传结果，再按组织流程绑定检查；本控制台不会生成托管工作流，也不会写入仓库。";
    } else if (platformKey === "github") {
      detail =
        "继续使用 GitHub 上的外部 CI 时，请在仓库中确认已有工作流会产生检查，并在保护设置中手动绑定；本控制台不会修改工作流或分支保护。";
    }
    openDrawer("使用外部 CI", [
      drawerSection("外部 CI", el("p", { text: `平台：${platform}。${detail}` })),
      drawerSection("不会做什么", el("p", {
        text: "不会生成或写入工作流，不会绑定检查，不会修改分支保护，也不会读取或提交令牌、私钥或密钥。",
      })),
    ]);
  }

  async function applyCiGuidanceWrite(repoId, candidate, action, button) {
    if (!candidate || candidate.write_supported !== true || !action) return;
    const endpoint =
      action.endpoint && action.endpoint.startsWith("/")
        ? action.endpoint
        : `/api/v1/repos/${repoId}/actions/ci-guidance`;
    if (button) {
      button.disabled = true;
      button.textContent = "正在写入…";
    }
    try {
      await apiRequest(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          candidate_id: candidate.id,
          path: candidate.path,
          content: candidate.content,
        }),
      });
      closeDrawer();
      toast("候选工作流已写入；仍需完成绑定与保护检查，当前不会自动修改分支保护。");
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        closeDrawer();
        setFatalFromError(error, "无法写入候选工作流");
        return;
      }
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = ciGuidanceActionLabel(action);
      }
      toast(`写入失败，未确认任何文件已写入：${error instanceof Error ? error.message : String(error)}`);
    }
  }

  function openCiCandidatePreview(repoId, candidate, guidance) {
    const content = candidate.content;
    const writeAction = ciGuidanceWriteAction(guidance);
    const canWrite = candidate.write_supported === true && Boolean(writeAction);
    const copyButton = el("button", {
      class: "btn btn-ghost btn-small",
      type: "button",
      text: "复制 YAML",
      disabled: content ? null : "disabled",
      onclick: () => copyText(content, copyButton),
    });
    const writeButton = canWrite
      ? el("button", {
          class: "btn btn-primary btn-small",
          type: "button",
          text: ciGuidanceActionLabel(writeAction),
          onclick: () => applyCiGuidanceWrite(repoId, candidate, writeAction, writeButton),
        })
      : null;
    const copyNote = canWrite
      ? null
      : el("span", {
          class: "muted small",
          text:
            candidate.write_supported === true
              ? "后端未提供写入动作，仅支持预览与复制。"
              : "仅支持预览与复制；不会写入仓库。",
        });
    openDrawer("预览推荐验证工作流", [
      notice(
        "预览不会写入任何文件",
        "此预览只展示候选工作流的路径、完整 YAML 内容、前置条件与要求；预览或复制都不会修改仓库。",
        "warn"
      ),
      drawerSection(
        "路径",
        el("p", {}, el("code", { class: "ci-candidate-path", text: candidate.path || "未提供路径" }))
      ),
      drawerSection("前置条件", ciGuidanceList(candidate.prerequisites, "无前置条件。")),
      drawerSection("要求", ciGuidanceList(candidate.requires, "无额外要求。")),
      drawerSection(
        "完整 YAML 内容",
        el(
          "div",
          { class: "ci-candidate-yaml-wrap" },
          el(
            "pre",
            { class: "ci-candidate-yaml", attrs: { tabindex: "0", "aria-label": "完整 YAML 内容" } },
            el("code", { text: content || "未提供 YAML 内容" })
          ),
          el("div", { class: "actions" }, copyButton, copyNote)
        )
      ),
      canWrite
        ? drawerSection(
            "写入",
            el("p", {
              class: "small",
              text: "后端声明支持写入此候选；写入只涉及候选工作流文件，不会修改 root、评审席位、密钥或分支保护。",
            }),
            writeButton
          )
        : null,
    ]);
  }

  function ciGuidanceActionButton(action, { repoId, guidance, candidate, testsReady, unsupported, statusNode }) {
    const disabled = action.enabled === false;
    return el("button", {
      class: `btn ${["generate", "preview"].includes(action.kind) ? "btn-primary" : "btn-ghost"} btn-small`,
      type: "button",
      text: ciGuidanceActionLabel(action),
      disabled: disabled ? "disabled" : null,
      attrs: { "aria-disabled": String(disabled), "data-ci-action": action.kind || action.id },
      onclick: () => {
        if (disabled) return;
        if (action.kind === "generate" || action.kind === "preview") {
          if (candidate && testsReady && !unsupported) {
            openCiCandidatePreview(repoId, candidate, guidance);
          } else {
            const message = testsReady
              ? "尚未收到候选工作流；不会在浏览器内生成或写入任何文件。"
              : "未检测到可用的测试命令或验证要求；不会提供假装验证的工作流。";
            statusNode.hidden = false;
            statusNode.textContent = message;
            toast(message);
          }
          return;
        }
        if (action.kind === "external") {
          openCiExternalDrawer(guidance);
          return;
        }
        if (action.kind === "later") {
          const message = "已选择稍后配置；不会生成或写入任何文件。";
          statusNode.hidden = false;
          statusNode.textContent = message;
          toast(message);
          return;
        }
        const message = "本页不会执行该动作或写入仓库。";
        statusNode.hidden = false;
        statusNode.textContent = message;
      },
    });
  }

  function ciGuidanceCard(raw, context) {
    const guidance = ciGuidanceDocument(raw);
    const statusMeta = !guidance.available
      ? { label: "暂不可用", tone: "skip" }
      : guidance.status === "existing"
        ? { label: "已有 CI", tone: "info" }
        : guidance.status === "missing"
          ? { label: "未发现 CI", tone: "warn" }
          : guidance.status === "unsupported"
            ? { label: "不支持自动生成", tone: "warn" }
            : { label: "状态未知", tone: "skip" };
    const platform = ciGuidancePlatformLabel(guidance.platform);
    const platformKey = ciGuidancePlatformKey(guidance.platform);
    const testsReady = ciGuidanceHasTest(context);
    const unsupported =
      guidance.available && (guidance.status === "unsupported" || platformKey === "gerrit");
    const existing = guidance.available && guidance.status === "existing";
    const missing = guidance.available && guidance.status === "missing";
    const candidate = guidance.candidate;
    const canPreviewCandidate = Boolean(candidate) && testsReady && !unsupported;
    const showGenerate = missing && testsReady && !unsupported;
    const repoId = context?.repo?.repo_id || context?.repo_id || state.activeId || "";
    const headBadges = [badge(statusMeta.label, statusMeta.tone)];
    if (guidance.available && guidance.platform) headBadges.push(badge(platform, "skip"));
    if (existing) {
      headBadges.push(badge("待绑定", "warn"));
      if (candidate) headBadges.push(badge("已有候选", "info"));
    }
    const head = el(
      "div",
      { class: "verification-head ci-guidance-head" },
      el("h4", { id: "ci-guidance-title", text: "CI 验证" }),
      el("div", { class: "chip-row" }, ...headBadges)
    );
    const sectionAttrs = {
      class: "verification-block ci-guidance-card",
      attrs: { "aria-labelledby": "ci-guidance-title" },
      dataset: { ciGuidanceStatus: guidance.status },
    };
    if (!guidance.available) {
      return el(
        "section",
        sectionAttrs,
        head,
        el("p", {
          class: "muted small",
          text: "CI 验证指引暂不可用；本页不会生成或写入工作流，也不会修改分支保护。",
        }),
        el("p", {
          class: "verification-note",
          text: "未读取到 CI 验证指引。可继续完成当前接入步骤，稍后重新检查。",
        })
      );
    }
    const rows = [];
    if (guidance.platform) {
      rows.push({ id: "platform", label: "平台", source: null, value: platform });
    }
    if (existing) {
      rows.push({
        id: "existing-checks",
        label: "检测到的检查",
        source: null,
        value: ciGuidanceChecksNode(guidance.existing_checks),
      });
    }
    if (candidate && testsReady && !unsupported) {
      rows.push({
        id: "candidate",
        label: "候选工作流",
        source: null,
        value: el("code", { text: candidate.path || "路径未提供" }),
      });
    }
    if (guidance.reason) {
      rows.push({
        id: "reason",
        label: "说明",
        source: null,
        value: el("span", { class: "ci-guidance-reason", text: guidance.reason }),
      });
    }
    let summary = null;
    if (existing) {
      summary = el("p", {
        class: "ci-guidance-summary",
        text: candidate
          ? "已检测到现有 CI 配置，同时存在候选工作流（待绑定/已有候选）。此处仅列出检测结果，不代表检查已运行，也不代表分支保护状态。"
          : "已检测到现有 CI 配置（待绑定）。此处仅列出检测结果，不代表检查已运行，也不代表分支保护状态。",
      });
    } else if (unsupported) {
      summary = el("p", {
        class: "verification-note",
        text: `${platformKey === "gerrit" ? "Gerrit" : platform} 不支持生成托管 CI 工作流。请绑定外部 CI 完成验证；本页不提供生成按钮，也不会写入仓库。`,
      });
    } else if (missing) {
      summary = el("p", {
        class: "ci-guidance-summary",
        text:
          candidate || showGenerate
            ? "未发现 CI。可以预览推荐验证工作流，或使用外部 CI；也可以稍后配置。"
            : "未发现 CI。可以生成推荐验证工作流、使用外部 CI，或稍后配置；后端尚未提供候选时，页面不会在浏览器内生成或写入文件。",
      });
    } else {
      summary = el("p", {
        class: "verification-note",
        text: "无法确认 CI 状态；本页不会生成或写入工作流。",
      });
    }
    const testNote = !testsReady
      ? el("p", {
          class: "verification-note",
          text: "未检测到测试命令或验证要求。可先 R0/shadow，R2 不启用。",
        })
      : null;
    const statusNode = el("p", {
      class: "ci-guidance-status muted small",
      attrs: { role: "status", "aria-live": "polite" },
      hidden: "hidden",
    });
    const backendActions = guidance.actions;
    let actions = [];
    if (existing) {
      actions = backendActions.filter(
        (action) => !["generate", "write", "preview"].includes(action.kind)
      );
      if (canPreviewCandidate) {
        actions.unshift({
          id: "preview_candidate",
          label: "预览推荐验证工作流",
          enabled: true,
          kind: "preview",
        });
      }
    } else if (missing) {
      const external =
        backendActions.find((action) => action.kind === "external") || {
          id: "use_external_ci",
          label: "使用外部 CI",
          enabled: true,
          kind: "external",
        };
      const later =
        backendActions.find((action) => action.kind === "later") || {
          id: "later",
          label: "稍后配置",
          enabled: true,
          kind: "later",
        };
      actions = [];
      if (showGenerate) {
        const generate =
          backendActions.find((action) => action.kind === "generate") || {
            id: "generate_workflow",
            label: "生成推荐验证工作流",
            enabled: true,
            kind: "generate",
          };
        actions.push(generate);
      }
      actions.push(external, later);
    } else if (unsupported) {
      const external =
        backendActions.find((action) => action.kind === "external") || {
          id: "use_external_ci",
          label: "使用外部 CI",
          enabled: true,
          kind: "external",
        };
      const later =
        backendActions.find((action) => action.kind === "later") || {
          id: "later",
          label: "稍后配置",
          enabled: true,
          kind: "later",
        };
      actions = [external, later];
    } else {
      actions = backendActions.filter((action) => action.kind !== "write");
    }
    const actionNodes = actions.map((action) =>
      ciGuidanceActionButton(action, {
        repoId,
        guidance,
        candidate,
        testsReady,
        unsupported,
        statusNode,
      })
    );
    return el(
      "section",
      sectionAttrs,
      head,
      summary,
      rows.length ? verificationRows(rows) : null,
      testNote,
      actionNodes.length ? el("div", { class: "actions ci-guidance-actions" }, ...actionNodes) : null,
      statusNode
    );
  }

  function workflowDriftNode(drift) {
    if (!drift || typeof drift !== "object") {
      return el("span", { class: "muted", text: "未检测到" });
    }
    const labels = {
      current: ["当前模板", "ok"],
      stale: ["需要升级", "warn"],
      legacy_inline: ["旧 inline 布局", "warn"],
      host: ["宿主仓库", "info"],
      absent: ["尚未生成", "skip"],
      unknown: ["未确认", "skip"],
    };
    const [label, tone] = labels[drift.state] || labels.unknown;
    const findings = array(drift.findings);
    const text = findings.length
      ? ` ${findings.length} 项漂移：${findings[0].message || findings[0].code || ""}`
      : drift.next_action && drift.next_action !== "none"
        ? ` 下一步：${drift.next_action}`
        : "";
    return el(
      "span",
      {},
      badge(label, tone),
      el("span", { class: "muted small", text })
    );
  }

  async function previewWorkflowUpgrade(repoId, button) {
    if (!repoId) {
      toast("无法确定当前仓库；未预览 Workflow 模板升级。");
      return;
    }
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在检查…";
    }
    try {
      const document = await apiRequest(
        `/api/v1/repos/${repoId}/actions/workflow-upgrade`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preview: true }),
        }
      );
      if (!document || !document.preview_token) {
        toast("未取得升级预览令牌；未写入任何文件。");
        return;
      }
      openWorkflowUpgradePreviewDrawer(repoId, document);
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览 Workflow 模板升级");
        return;
      }
      toast(error instanceof Error ? error.message : "Workflow 模板升级预览失败。");
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = original;
      }
    }
  }

  async function confirmWorkflowUpgrade(repoId, token, button) {
    if (typeof token !== "string" || !token) {
      closeDrawer();
      toast("需要先预览并取得确认令牌，再应用 Workflow 模板升级。");
      return;
    }
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在升级…";
    }
    try {
      const document = await apiRequest(
        `/api/v1/repos/${repoId}/actions/workflow-upgrade`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preview: false, preview_token: token }),
        }
      );
      const written = array(document?.written).filter((item) => typeof item === "string" && item);
      const message = document?.applied
        ? `Workflow 模板已升级${written.length ? `：${written.join("、")}` : ""}；请通过正常 PR 流程提交（受保护/C0 仓库需相应审批）。`
        : "Workflow 模板已是最新，没有需要写入的更改。";
      closeDrawer();
      toast(message);
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        closeDrawer();
        setFatalFromError(error, "无法应用 Workflow 模板升级");
        return;
      }
      toast(error instanceof Error ? error.message : "Workflow 模板升级失败。");
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = "确认升级 Workflow 模板";
      }
    }
  }

  function workflowUpgradeActionLabel(action) {
    const labels = {
      create: "新增",
      update: "更新",
      delete: "删除",
      unchanged: "不变",
    };
    return labels[action] || action || "变更";
  }

  function openWorkflowUpgradePreviewDrawer(repoId, rawDocument) {
    const document = rawDocument || {};
    const changes = array(document.changes);
    const token = typeof document.preview_token === "string" ? document.preview_token : "";
    const canConfirm = Boolean(token) && document.state === "upgrade_available" && changes.some((item) => item?.action !== "unchanged");
    const confirm = el("button", {
      id: "workflow-upgrade-confirm",
      class: "btn btn-primary",
      type: "button",
      text: "确认升级 Workflow 模板",
      disabled: canConfirm ? null : "disabled",
      attrs: { "aria-disabled": canConfirm ? "false" : "true" },
      onclick: canConfirm ? () => confirmWorkflowUpgrade(repoId, token, confirm) : null,
    });
    const changeNodes = changes.length
      ? changes.map((item) =>
          el(
            "article",
            { class: "repair-change", dataset: { workflowUpgradePath: item?.path || "" } },
            el(
              "div",
              { class: "repair-change-head" },
              el("strong", { text: item?.path || "workflow" }),
              el("span", { class: "muted small", text: ` · ${workflowUpgradeActionLabel(item?.action)}` })
            ),
            el("p", { class: "small", text: `before ${item?.before_digest || "—"}` }),
            el("p", { class: "small", text: `after ${item?.after_digest || "—"}` })
          )
        )
      : [el("p", { class: "muted small", text: "没有需要变更的 workflow 文件。" })];
    openDrawer("预览 Workflow 模板升级", [
      notice(
        "预览不会写入任何文件",
        "确认只会新增/更新生成的 thin-caller workflow，并删除已废弃的 inline/reusable workflow 文件；不会修改 profile、change-harness.yaml、root/、App、secrets 或 ruleset。",
        "warn"
      ),
      drawerSection(
        "升级范围",
        kv([
          ["模板版本", el("code", { text: document.current_template_version || "未知" })],
          ["当前状态", document.state || "unknown"],
          ["ref", el("code", { text: document.ref || "未知" })],
          ["变更数", String(document.change_count ?? changes.length)],
        ])
      ),
      drawerSection("精确变更", ...changeNodes),
      drawerSection(
        "确认升级",
        el("p", {
          class: "small",
          text: `确认令牌只对本次预览的计划有效，截止 ${formatTime(document.preview_expires_at)}。本地写入后仍需通过正常 PR 流程提交；受保护仓库或 C0 改动需相应审批。`,
        }),
        confirm
      ),
    ]);
  }

  function detectionCard(document, fallbackRepo, ciGuidance = null) {
    const repo = document?.repo || {};
    const changeHarness = document?.change_harness || {};
    const head = detectionHeadRepo(document, fallbackRepo);
    const checks = array(document?.ci_checks);
    const protectedBranch = detectionProtectedBranch(document);
    const templateIssues = templateIssueEntries(document);
    const placeholderApps = array(changeHarness.apps).some(isPlaceholderApp);
    const configuredNode = templateIssues.length || placeholderApps
      ? el(
          "span",
          {},
          badge("模板占位，未验证/未安装", "warn"),
          el("span", { class: "muted small", text: " 保护状态需另行确认" })
        )
      : changeHarness.configured
        ? el(
            "span",
            {},
            badge("已配置", "info"),
            el("span", { class: "muted small", text: " 保护状态需另行确认" })
          )
        : badge("未配置", "skip");
    const checksNode = checks.length
      ? el("div", { class: "chip-row" }, ...checks.map((check) => badge(detectionCheckLabel(check), "info")))
      : el("span", { class: "muted", text: "未检测到 CI 检查" });
    return el(
      "section",
      { class: "section panel detection-card", attrs: { "aria-labelledby": "detection-title" } },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("h3", { id: "detection-title", text: "仓库检测结果" }),
          el("p", { text: "只读取当前检出；不写入仓库，保护状态需另行确认。" })
        ),
        statusPill("检测完成", "info")
      ),
      kv([
        ["仓库", head.full_name],
        ["路径", detectionField(repo.path)],
        ["来源", detectionSourceLabel(repo.source)],
        ["托管平台", detectionField(document?.host)],
        ["可见性", detectionVisibilityLabel(document?.visibility)],
        ["默认分支", detectionField(document?.default_branch)],
        ["当前分支", detectionField(document?.current_branch)],
        ["工作区", detectionDirtyLabel(document?.dirty)],
        ["语言", detectionField(document?.language)],
        ["测试命令", detectionTestCommandNode(document?.test_command)],
        ["CI 检查", checksNode],
        ["Change Harness", configuredNode],
        ["Root", detectionRootText(changeHarness, document)],
        ["Workflow 模板", workflowDriftNode(changeHarness.workflow_drift)],
        ["评审席位", detectionReviewerText(changeHarness.reviewer_count, document)],
        ["App", detectionAppsText(changeHarness.apps, document)],
        [
          "保护分支",
          el(
            "span",
            {},
            el("code", { text: protectedBranch }),
            el("span", {
              class: "muted small",
              text: changeHarness.protected_branch ? "（只读）" : "（默认；只读）",
            })
          ),
        ],
      ]),
      verificationConfigCard(document),
      ciGuidanceCard(ciGuidance, document),
      ciBindingCard(state.ciBindingByRepo[head.repo_id] || null, document),
      el(
        "div",
        { class: "actions" },
        array(changeHarness.workflow_drift?.findings).length || ["stale", "legacy_inline"].includes(changeHarness.workflow_drift?.state)
          ? el("button", {
              id: "workflow-upgrade-preview",
              class: "btn",
              type: "button",
              text: "升级 Workflow 模板",
              onclick: (event) => previewWorkflowUpgrade(head.repo_id, event?.currentTarget),
            })
          : null,
        el("button", {
          class: "btn btn-primary",
          type: "button",
          text: "开始接入",
          onclick: () => navigate(`#/r/${head.repo_id}/setup`),
        })
      ),
      el("p", {
        class: "muted small mt",
        text: "开始接入只打开接入步骤；不会在此页写入 root、评审席位或密钥。",
      })
    );
  }

  function renderDetectionLoading(fallbackRepo) {
    const view = $("view");
    clear(view);
    const head = detectionHeadRepo(null, fallbackRepo);
    append(view, [
      pageHead("检测", "仓库检测", "添加仓库后先确认检测结果，再开始接入。"),
      setRepoHead(head),
      el(
        "section",
        {
          class: "section panel detection-card",
          attrs: { "aria-labelledby": "detection-title", "aria-busy": "true" },
        },
        el(
          "div",
          { class: "section-head panel-head" },
          el(
            "div",
            {},
            el("h3", { id: "detection-title", text: "仓库检测结果" }),
            el("p", { text: "正在读取当前检出；不会写入仓库。" })
          )
        ),
        notice("正在检测仓库", "读取仓库身份、分支、语言、测试命令、CI 检查与已有接入配置…", "info")
      ),
    ]);
    setContextBar({
      kicker: "检测",
      title: head.full_name,
      status: "检测中",
      tone: "info",
      meta: "正在读取本地检出；不会写入仓库",
    });
    renderAreaNav("detection");
    window.document.title = `${head.full_name} · 仓库检测 · Change Harness`;
  }

  function renderDetectionUnavailable(fallbackRepo, error) {
    const view = $("view");
    clear(view);
    const head = detectionHeadRepo(null, fallbackRepo);
    append(view, [
      pageHead("检测", "仓库检测", "添加仓库后先确认检测结果，再开始接入。"),
      setRepoHead(head),
      el(
        "section",
        { class: "section panel detection-card", attrs: { "aria-labelledby": "detection-title" } },
        el(
          "div",
          { class: "section-head panel-head" },
          el(
            "div",
            {},
            el("h3", { id: "detection-title", text: "仓库检测结果" }),
            el("p", { text: "检测接口不可用时，本页不会推测分支或保护状态。" })
          )
        ),
        notice(
          "检测暂不可用",
          "无法读取仓库检测结果。请确认本地控制台仍在运行，然后重试；重试不会写入仓库。",
          "danger"
        ),
        kv([
          [
            "保护分支",
            el(
              "span",
              {},
              el("code", { text: "main" }),
              el("span", { class: "muted small", text: "（默认；检测不可用时未确认）" })
            ),
          ],
        ]),
        el(
          "div",
          { class: "actions" },
          el("button", {
            class: "btn btn-primary",
            type: "button",
            text: "重试检测",
            onclick: () => route(),
          })
        ),
        el("p", { class: "muted small mt", text: friendlyError(error) }),
      ),
    ]);
    setContextBar({
      kicker: "检测",
      title: head.full_name,
      status: "检测不可用",
      tone: "warn",
      meta: "未推断保护状态；可重试",
    });
    renderAreaNav("detection");
    window.document.title = `${head.full_name} · 仓库检测 · Change Harness`;
  }

  function renderDetection(document, fallbackRepo, ciGuidance = null) {
    if (
      !document ||
      typeof document !== "object" ||
      Array.isArray(document) ||
      document.schema !== DETECTION_SCHEMA
    ) {
      renderDetectionUnavailable(fallbackRepo, new Error("检测响应不可用"));
      return;
    }
    const view = $("view");
    clear(view);
    const repo = document.repo || {};
    const head = detectionHeadRepo(document, fallbackRepo);
    const source = detectionSourceLabel(repo.source);
    append(view, [
      pageHead("检测", "仓库检测", "添加仓库后先确认检测结果，再开始接入。"),
      setRepoHead(head, [badge(source, "info")]),
      detectionCard(document, fallbackRepo, ciGuidance),
    ]);
    setContextBar({
      kicker: "检测",
      title: head.full_name,
      status: "检测完成",
      tone: "info",
      meta: `来源：${source} · 保护分支 ${detectionProtectedBranch(document)}`,
    });
    renderAreaNav("detection");
    window.document.title = `${head.full_name} · 仓库检测 · Change Harness`;
  }

  function taskAction(task, repoId, suppressScaffold = false) {
    if (task.status === "done") return badge("已完成", "ok");
    const action = task.action || {};
    if (action.kind === "none") return badge(action.label || "等待", "skip");
    if (action.kind === "docs") {
      return el("a", {
        class: "btn btn-ghost btn-small",
        href: action.docs,
        target: "_blank",
        rel: "noreferrer",
        text: action.label || "打开文档",
      });
    }
    if (action.kind === "local" && action.action === "scaffold") {
      if (suppressScaffold) return badge("等待写入", "warn");
      return el("button", {
        class: "btn btn-primary btn-small",
        type: "button",
        text: "预览并生成",
        onclick: () => previewScaffold(repoId),
      });
    }
    if (action.kind === "refresh" || action.action === "refresh") {
      return el("button", {
        class: "btn btn-ghost btn-small",
        type: "button",
        text: "重新检查",
        onclick: (event) => refreshProtection(repoId, event.currentTarget),
      });
    }
    if (action.kind === "reviewer_verify" && action.seat) {
      return el("button", {
        class: "btn btn-ghost btn-small",
        type: "button",
        text: "验证",
        onclick: (event) => verifyReviewer(repoId, action.seat, event.currentTarget),
      });
    }
    if (action.kind === "automation_pending") {
      return badge("等待自动验证", "warn");
    }
    if (action.kind === "terminal" && action.command) {
      return el(
        "div",
        {},
        commandBlock(action.command),
        el("button", {
          class: "btn btn-ghost btn-small mt",
          type: "button",
          text: "我已执行，重新检查",
          onclick: () => refreshCurrent(),
        })
      );
    }
    return null;
  }

  function renderTask(task, repoId, suppressScaffold = false) {
    return el(
      "div",
      { class: "task" },
      el(
        "div",
        { class: "task-head" },
        el("div", {}, el("div", { class: "task-title", text: task.title }), el("p", { class: "task-why", text: task.why })),
        taskBadge(task.status)
      ),
      task.detail ? el("p", { class: "task-detail", text: apiText(task.detail) }) : null,
      el("div", { class: "task-actions" }, taskAction(task, repoId, suppressScaffold))
    );
  }

  function isErrorDocument(document) {
    return !document || document.schema === "change-harness/ui-error/v0.1";
  }

  function rootApprovalStateLabel(row) {
    const labels = {
      "awaiting-root-approval": "等待 root 审批",
      "approved-awaiting-verdict": "已批准，等待 verdict",
      "head-moved": "head 已变化",
      "expired": "审批已过期",
      "stale": "审批已过期",
      "head_changed": "head 已变化",
    };
    return labels[row?.state] || "等待 root 审批";
  }

  function rootApprovalsSummary(document, repoId) {
    const pending = array(document?.pending);
    if (!pending.length) return null;
    return el(
      "section",
      {
        class: "section panel root-approvals-summary",
        id: "root-approvals-summary",
        attrs: { "data-testid": "root-approvals-summary" },
      },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("h3", { text: `有 ${pending.length} 个变更等待所有者批准` }),
          el("p", {
            text: "改动保护路径的 PR 需要所有者确认；可在 Root 审批卡片中用本机 Root 密钥签名并上传。",
          })
        ),
        badge(`${pending.length} 个待审批`, "warn")
      ),
      el(
        "div",
        { class: "inline-actions" },
        el("button", {
          class: "btn btn-secondary btn-small",
          type: "button",
          text: "打开 C0 审批监控",
          onclick: () => navigate(`#/r/${repoId}/root-approvals`),
        }),
        el("span", {
          class: "muted small",
          text: "在独立监控页查看待审批 PR 并用本机 Root 密钥完成审批。",
        })
      )
    );
  }

  function setRootApprovalFeedback(text, stateValue = "") {
    const node = document.getElementById("root-approval-feedback");
    if (!node) return;
    node.textContent = text || "";
    node.dataset.state = stateValue;
  }

  async function approveRootPr(repoId, pr, button = null) {
    const passphraseField = document.getElementById("root-approval-passphrase");
    const passphrase = passphraseField ? passphraseField.value : "";
    if (!passphrase) {
      toast("请先输入 Root 密钥口令");
      if (passphraseField) passphraseField.focus();
      return;
    }
    const original = button ? button.textContent : "";
    setRootApprovalFeedback(`正在为 PR #${pr} 签名、上传 Root 审批并触发裁决重跑，请稍候…`, "pending");
    if (button) {
      button.disabled = true;
      button.textContent = "正在签名并上传审批…";
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/root-approval/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        timeoutMs: 240000,
        body: JSON.stringify({ pr, passphrase }),
      });
      setRootApprovalFeedback(`PR #${pr} 的 Root 审批已上传，并已触发裁决重跑。`, "ok");
      toast(`PR #${pr} 的 Root 审批已上传，并已触发裁决重跑`);
      await refreshCurrent();
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      setRootApprovalFeedback(`Root 审批失败：${message}`, "bad");
      toast(`Root 审批失败：${message}`);
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  async function mergeRootPr(repoId, pr, headSha, button = null) {
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.textContent = "正在合并 PR…";
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/root-approval/merge`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        timeoutMs: 120000,
        body: JSON.stringify({ pr, head_sha: headSha }),
      });
      toast(`PR #${pr} 已合并`);
      await refreshCurrent();
    } catch (error) {
      toast(`PR #${pr} 合并失败：${error instanceof Error ? error.message : String(error)}`);
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  function rootApprovalsMonitorLink(document, repoId) {
    const pending = array(document?.pending);
    return el(
      "div",
      { class: "inline-actions" },
      el("button", {
        class: "btn btn-secondary btn-small",
        type: "button",
        text: "打开 C0 审批监控",
        onclick: () => navigate(`#/r/${repoId}/root-approvals`),
      }),
      el("span", {
        class: "muted small",
        text: pending.length
          ? `当前有 ${pending.length} 个 C0 变更等待/跟踪 Root 审批。`
          : "当前没有待审批的 C0 变更。",
      })
    );
  }

  function rootApprovalNextStep(row) {
    const rootKeyMismatch = row?.root_key_matches === false;
    const verdict = row?.verdict && typeof row.verdict === "object" ? row.verdict : null;
    const verdictConclusion = String(verdict?.conclusion || "").toLowerCase();
    const verdictPassed = verdictConclusion === "success";
    const verdictFailed = ["failure", "timed_out", "cancelled", "action_required", "startup_failure"].includes(
      verdictConclusion
    );
    const approved = row?.state === "approved-awaiting-verdict";
    if (rootKeyMismatch) {
      return (
        `当前 PR 的 Root 锚点是 ${row.head_root_key_id || "旧 Root"}，与当前仓库 Root 不一致；` +
        "不能直接用本机 Root 密钥审批。请先解决 Root 锚点问题，再将该 PR 变基到包含当前 Root 的主分支。"
      );
    }
    if (approved) {
      if (verdictPassed) return "Root 审批有效且 verdict 已通过，可以点击「合并 PR」。";
      if (verdictFailed) {
        return "verdict 未通过，当前不能合并。请按失败原因修复；Root 轮换 PR 必须由主分支当前信任的旧 Root 批准，或按新部署 Root 流程处理。";
      }
      return "Root 审批已上传，等待 verdict 重跑和 required checks 完成；稍后点击「刷新待审批」。";
    }
    if (row?.state === "head-moved") return "PR head 已变化，请核对变更后重新输入 Root 口令审批。";
    if (row?.state === "expired") return "此前 Root 审批已过期，请重新输入 Root 口令审批。";
    return `输入本机 Root 口令后，点击「用本机 Root 审批 PR #${row.pr}」。`;
  }

  function rootApprovalRow(row, repoId) {
    const c0Paths = array(row.c0_paths);
    const rootKeyMismatch = row?.root_key_matches === false;
    const verdict = row?.verdict && typeof row.verdict === "object" ? row.verdict : null;
    const verdictConclusion = String(verdict?.conclusion || "").toLowerCase();
    const verdictPassed = verdictConclusion === "success";
    const verdictFailed = ["failure", "timed_out", "cancelled", "action_required", "startup_failure"].includes(
      verdictConclusion
    );
    const approved = row?.state === "approved-awaiting-verdict";
    const canApprove = !approved && !rootKeyMismatch;
    const canMerge = approved && verdictPassed;
    const badgeLabel = rootKeyMismatch
      ? "Root 锚点不匹配"
      : verdictFailed
        ? "verdict 未通过"
        : verdictPassed && approved
          ? "verdict 已通过"
          : rootApprovalStateLabel(row);
    const badgeTone = rootKeyMismatch || verdictFailed ? "fail" : verdictPassed && approved ? "ok" : "warn";
    const verdictReasons = array(verdict?.reasons).slice(0, 5);
    return el(
      "div",
      { class: "task", dataset: { rootApprovalPr: String(row.pr || "") } },
      el(
        "div",
        { class: "task-head" },
        el(
          "div",
          {},
          el("div", { class: "task-title", text: `#${row.pr} · ${row.title || "保护路径变更"}` }),
          el("p", { class: "task-why", text: "该 PR 改动保护路径，缺少所有者审批前不会获得裁决。" })
        ),
        badge(badgeLabel, badgeTone)
      ),
      el("p", { class: "task-why", text: row.state_detail || rootApprovalStateLabel(row) }),
      verdictFailed
        ? el(
            "div",
            { class: "root-approval-verdict-failed" },
            el("p", {
              class: "root-approval-warning",
              text: `GitHub verdict 失败原因（${verdictConclusion || "unknown"}）：`,
            }),
            verdictReasons.length
              ? el("ul", { class: "check-list compact" }, ...verdictReasons.map((reason) => el("li", { text: reason })))
              : null
          )
        : null,
      verdictPassed
        ? el("p", { class: "muted small", text: "GitHub verdict 检查已通过。" })
        : approved && !verdict
          ? el("p", { class: "muted small", text: "等待 verdict 重跑结果；通过后才会显示合并按钮。" })
          : null,
      el(
        "p",
        { class: "root-approval-next-step" },
        el("strong", { text: "下一步：" }),
        rootApprovalNextStep(row)
      ),
      c0Paths.length <= 4
        ? el("p", { class: "task-detail", text: `涉及路径：${c0Paths.join("、")}` })
        : el(
            "details",
            { class: "task-detail root-approval-paths" },
            el("summary", { text: `涉及路径：${c0Paths.length} 个保护文件` }),
            el("p", { text: c0Paths.join("、") })
          ),
      el(
        "p",
        { class: "muted small" },
        `base ${String(row.base_sha || "").slice(0, 12) || "未知"} · head ${
          String(row.head_sha || "").slice(0, 12) || "未知"
        }${
          Number.isFinite(Number(row.age_seconds))
            ? ` · 已等待 ${Math.max(0, Math.floor(Number(row.age_seconds) / 3600))} 小时`
            : ""
        }`
      ),
      row.pr_url
        ? el("p", { class: "muted small" }, el("a", {
            href: row.pr_url,
            target: "_blank",
            rel: "noopener noreferrer",
            text: `打开 PR #${row.pr}`,
          }))
        : null,
      canApprove
        ? el("div", { class: "task-actions" },
            el("button", {
              id: `root-approval-approve-${row.pr}`,
              class: "btn btn-primary",
              type: "button",
              text: `用本机 Root 审批 PR #${row.pr}`,
              onclick: (event) => approveRootPr(repoId, row.pr, event.currentTarget),
            })
          )
        : rootKeyMismatch
          ? el("p", { class: "muted small", text: "当前 PR 锚点不匹配，已禁用审批按钮。" })
          : null,
      canMerge
        ? el("div", { class: "task-actions" },
            el("button", {
              id: `root-approval-merge-${row.pr}`,
              class: "btn btn-primary",
              type: "button",
              text: `合并 PR #${row.pr}`,
              onclick: (event) => mergeRootPr(repoId, row.pr, row.head_sha, event.currentTarget),
            })
          )
        : null
    );
  }

  function rootApprovalsCard(document, repoId) {
    const title = "C0 需要所有者做的事：Root 审批";
    const stateValue = String(document?.state || "unavailable");
    const pending = array(document?.pending);
    const errors = array(document?.errors);
    const passphraseInput = el("input", {
      id: "root-approval-passphrase",
      class: "input",
      type: "password",
      autocomplete: "new-password",
      spellcheck: "false",
      placeholder: "输入本机 Root 密钥口令；只用于本次审批",
    });
    const showToggle = el("input", {
      id: "root-approval-show-passphrase",
      type: "checkbox",
      onchange: (event) => {
        passphraseInput.type = event.currentTarget.checked ? "text" : "password";
      },
    });
    const badgeSpec =
      stateValue === "pending"
        ? badge(`${pending.length} 个待审批`, "warn")
        : stateValue === "empty"
          ? badge("无待审批", "ok")
          : badge("不可用", "skip");
    return el(
      "section",
      { class: "section card root-approvals-card", id: "root-approvals-card" },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: title }),
          el("p", { text: "以下变更改动保护路径；输入 Root 口令后点击按钮即可在本机 UI 中签名、上传审批并触发裁决重跑。" })
        ),
        el(
          "div",
          { class: "panel-actions" },
          badgeSpec,
          el("button", {
            id: "root-approvals-refresh",
            class: "btn btn-ghost btn-small",
            type: "button",
            text: "刷新待审批",
            onclick: () => refreshCurrent(),
          })
        )
      ),
      el("p", {
        class: "muted small",
        text:
          document?.note ||
          "Root 口令只在本次本机审批请求中使用，不写入仓库、日志或页面响应。",
      }),
      el("p", {
        id: "root-approval-feedback",
        class: "root-approval-feedback",
        attrs: { "aria-live": "polite" },
      }),
      stateValue === "pending"
        ? el(
            "div",
            { class: "form-grid" },
            [
              el(
                "label",
                { class: "field setup-field", attrs: { for: "root-approval-passphrase" } },
                el("span", { class: "field-label" }, "Root 密钥口令"),
                passphraseInput,
                el("small", { class: "muted small setup-hint", text: "口令只在本次本机审批请求中使用，不写入仓库、日志或页面响应。" })
              ),
              el(
                "label",
                { class: "checkbox-row", attrs: { for: "root-approval-show-passphrase" } },
                showToggle,
                el("span", { text: "显示口令" })
              ),
            ]
          )
        : null,
      stateValue === "blocked" || stateValue === "unavailable"
        ? notice(
            "待审批列表暂不可用",
            errors[0] || "无法读取待 root 审批的变更 PR；请确认本机 gh 已登录且 Root 布局完整。",
            "warn"
          )
        : stateValue === "empty"
          ? el("p", { class: "muted", text: "当前没有等待所有者批准的变更。" })
          : el("div", { class: "task-list" }, ...pending.map((row) => rootApprovalRow(row, repoId))),
      document?.next_action?.note
        ? el("p", { class: "muted small", text: document.next_action.note })
        : null
    );
  }

  function r3CheckLabel(value) {
    return R3_CHECK_LABELS[value] || "实例检查";
  }

  function trustKindLabel(value) {
    const labels = {
      app: "GitHub App",
      "public-key": "公钥文件",
      environment: "admission 环境",
      policy: "Root 策略",
    };
    return labels[value] || "信任元数据";
  }

  function adoptionReasonLabel(value) {
    const textValue = String(value || "");
    const label = ADOPTION_REASON_LABELS[textValue];
    if (label) return label;
    const match = textValue.match(/^not a blocking result \((.+)\)$/);
    if (match) return `不是阻塞结果（${match[1]}）`;
    return textValue;
  }

  function reviewerStateLabel(value) {
    const labels = {
      ready: "已就绪",
      identity_pending: "待公钥",
      test_pending: "待测试",
      test_failed: "测试失败",
      ready_for_root: "待 root 签名",
      registry_pending: "待 root 签名",
      canary_pending: "待 live canary",
      canary_failed: "canary 失败",
      blocked: "受阻",
    };
    return labels[value] || "未配置";
  }

  function reviewerStateTone(value) {
    if (value === "ready") return "ok";
    if (value === "test_failed" || value === "canary_failed" || value === "blocked") return "fail";
    if (value === "identity_pending") return "skip";
    return "warn";
  }

  function reviewerCard(document) {
    if (!document) return null;
    const seats = array(document.seats);
    const assurance = normalizeReviewerAssurance(document.assurance);
    const seatLabel = (seat) => reviewerSeatLabel(seat, assurance);
    return el(
      "section",
      { class: "section card" },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: "评审席位（Reviewer）" }),
          el("p", {
            text:
              "接入步骤 2 的“Reviewer 部署与席位”页面会自动生成并同步 reviewer 密钥；页面不接收私钥。",
          })
        ),
        badge(reviewerStateLabel(document.overall_state), reviewerStateTone(document.overall_state))
      ),
      document.error
        ? notice("reviewer 状态不可用", document.error, "danger")
        : null,
      !document.plan_present && !document.error
        ? notice(
            "尚未配置 Reviewer 计划",
            "请在接入步骤 2 的“Reviewer 部署与席位”页面选择 assurance、Provider 与 Runner 并预览写入；dual 与默认 triple 均在该页面完成，无需 CLI。",
            "info"
          )
        : null,
      assurance === "dual"
        ? el(
            "div",
            { class: "reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : null,
      seats.length
        ? el(
            "div",
            { class: "reviewer-grid" },
            ...seats.map((row) =>
              el(
                "div",
                { class: "reviewer-seat" },
                el(
                  "div",
                  { class: "reviewer-seat-head" },
                  el("strong", {
                    text: `${seatLabel(row.seat || "reviewer")} · ${row.seat || "reviewer"}`,
                  }),
                  badge(reviewerStateLabel(row.state), reviewerStateTone(row.state))
                ),
                el("p", { text: row.principal || "负责人未注册" }),
                el("p", {
                  class: "muted",
                  text: row.execution ? `${row.execution} · ${row.owner || "负责人未知"}` : "未规划适配器",
                }),
                el("p", { class: "muted", text: row.key_present ? "公钥已导入" : "公钥未导入" }),
                el("p", { class: "muted", text: reviewerTestFeedback(row) }),
                row.errors?.length ? el("p", { class: "muted", text: row.errors.join("; ") }) : null,
                row.next_action &&
                row.next_action !== "none" &&
                !/ch reviewer (?:add|setup)/i.test(String(row.next_action))
                  ? commandBlock(row.next_action)
                  : null
              )
            )
          )
        : null,
      el(
        "div",
        { class: "reviewer-footer" },
        el("span", {
          class: "muted",
          text: document.plan_present
            ? `评审计划：${document.plan_path}（${assurance} · ${seats.length} 席）`
            : "评审计划尚未写入；请在接入步骤 2 页面完成。",
        })
      )
    );
  }

  function r3Card(document) {
    const title = "发布就绪检查（R3）";
    if (isErrorDocument(document)) {
      return el(
        "section",
        { class: "section card" },
        el("div", { class: "section-head" }, el("div", {}, el("h3", { text: title }))),
        notice("预检不可用", document?.error?.message || "R3 预检失败", "danger")
      );
    }
    const ready = Boolean(document.ready);
    const blockers = array(document.blockers);
    return el(
      "section",
      { class: "section card" },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: title }),
          el("p", { text: "只读离线预检；签名只检查是否存在，不验证，也不代表 R3 已上线。" })
        ),
        badge(ready ? "已就绪" : "受阻", ready ? "ok" : "fail")
      ),
      ready
        ? notice(
            "没有本地阻塞项",
            "仍需独立验证 root、评审席、隐藏测试和 canary；本页不声称 R3 已上线。",
            "info"
          )
        : null,
      blockers.length
        ? el(
            "ul",
            { class: "check-list" },
            ...blockers.map((check) =>
              el(
                "li",
                {},
                el(
                  "div",
                  {},
                  el("div", { class: "task-title", text: r3CheckLabel(check.id) }),
                  check.detail
                    ? el("p", { class: "task-detail", text: diagnosticText(check.detail, "实例检查未通过；请在终端运行 ch doctor 获取诊断。") })
                    : null,
                  check.fix
                    ? el("p", { class: "task-detail", text: `修复：${diagnosticText(check.fix, "请重新检查或在终端运行 ch doctor。")}` })
                    : null
                ),
                checkBadge(check.status === "pass" ? "pass" : "fail")
              )
            )
          )
        : null
    );
  }

  function planColumn(title, items) {
    return el(
      "div",
      { class: "plan-column" },
      el("h4", { text: title }),
      items.length
        ? el(
            "ul",
            { class: "plan-list" },
            ...items.map((item) =>
              el(
                "li",
                {},
                el("div", { class: "task-title", text: item.name }),
                item.reason
                  ? el("p", { class: "task-detail", text: adoptionReasonLabel(item.reason) })
                  : null,
                item.workflow
                  ? el("p", { class: "task-detail" }, el("code", { text: item.workflow }))
                  : null
              )
            )
          )
        : el("p", { class: "muted small", text: "无" })
    );
  }

  function adoptionCard(document) {
    const title = "采纳计划";
    if (isErrorDocument(document)) {
      return el(
        "section",
        { class: "section card" },
        el("div", { class: "section-head" }, el("div", {}, el("h3", { text: title }))),
        notice("计划不可用", document?.error?.message || "采纳计划生成失败", "danger")
      );
    }
    const coverage = document.coverage || {};
    return el(
      "section",
      { class: "section card" },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: title }),
          el("p", { text: "只读计划；应用 required check 需要另行一次确认。" })
        ),
        badge("只读", "info")
      ),
      coverage.check_runs === false
        ? notice(
            "未读取远程 check-run",
            "计划只依据本地 workflow 和 change-harness.yaml；没有匹配本地 job 的已配置 required check 会列为冲突。",
            "warn"
          )
        : null,
      el(
        "div",
        { class: "plan-grid" },
        planColumn("必需", array(document.required)),
        planColumn("从必需中退役", array(document.retire_from_required)),
        planColumn("仅建议", array(document.advisory)),
        planColumn("冲突", array(document.conflicts))
      )
    );
  }

  function setupStepTitle(phase, index) {
    return SETUP_STEP_TITLES[phase.id] || phase.title || `步骤 ${index + 1}`;
  }

  function setupStepChange(phase) {
    if (phase.id === "prepare") return "确认检出与验证命令，并预览将生成的接入配置。";
    if (phase.id === "identity") return "用主机身份适配器创建两个独立身份，再交接 admission 环境与 reviewer 公钥；浏览器不接收私钥。";
    if (phase.id === "root") return "完成 root 签名、评审席位与评审策略。";
    if (phase.id === "verify") return "启用必需检查、运行正/反验证，并生成保护快照。";
    return "完成当前步骤要求的本地动作。";
  }

  function normalizeReviewerAssurance(value) {
    return value === "dual" ? "dual" : "triple";
  }

  function reviewerAssuranceMeta(assurance) {
    return REVIEWER_ASSURANCE_META[normalizeReviewerAssurance(assurance)];
  }

  function reviewerSeatDefinitions(assurance) {
    return reviewerAssuranceMeta(assurance).seats;
  }

  function mergeReviewerRowDefaults(fallback, existing) {
    const merged = { ...(fallback || {}) };
    for (const [key, value] of Object.entries(existing || {})) {
      if (value === null || value === undefined) continue;
      if (typeof value === "string" && !value.trim()) continue;
      merged[key] = value;
    }
    return merged;
  }

  function reviewerProviderCanonicalId(providerId) {
    const key = String(providerId || "").trim();
    return REVIEWER_PROVIDER_ALIASES[key] || key;
  }

  function reviewerProviderPreset(providerId) {
    const canonical = reviewerProviderCanonicalId(providerId);
    return (
      REVIEWER_PROVIDER_PRESETS.find((preset) => preset.id === canonical) || null
    );
  }

  function reviewerRoleToken(seatName) {
    const token = String(seatName || "")
      .replace(/_reviewer$/, "")
      .replace(/[^A-Za-z0-9_-]/g, "");
    return token || "reviewer";
  }

  function reviewerPresetValue(value, seatName) {
    return String(value || "")
      .replaceAll("{role}", reviewerRoleToken(seatName))
      .replaceAll("{seat}", String(seatName || ""));
  }

  function defaultReviewerProviderFor(seatName) {
    if (seatName === "primary_reviewer") return "kilo-cloud";
    if (seatName === "adversarial_reviewer") return "workbuddy-code-cli";
    return "local-agent";
  }

  function reviewerDerivedFallback(reviewer, key) {
    const role = reviewerRoleToken(reviewer?.seat);
    const values = {
      agent: `custom-flow-${role}`,
      principal: `agent:custom-flow-${role}`,
      vendor: `custom-${role}`,
      model_family: `custom-model-${role}`,
      framework: `custom-framework-${role}`,
      context: String(reviewer?.seat || "seat"),
      execution: "command",
      signing: "runtime",
    };
    return values[key] || "";
  }

  function reviewerPresetMetadataValue(preset, key, seatName) {
    const base = reviewerPresetValue(preset?.[key], seatName);
    if (!base) return "";
    if (["agent", "principal", "context", "execution", "signing"].includes(key)) {
      return base;
    }
    const role = reviewerRoleToken(seatName);
    return base.endsWith(`-${role}`) ? base : `${base}-${role}`;
  }

  function reviewerPresetValueMatches(foundValue, preset, key, seatName) {
    const actual = String(foundValue || "");
    if (!actual) return false;
    const base = reviewerPresetValue(preset?.[key], seatName);
    const unique = reviewerPresetMetadataValue(preset, key, seatName);
    return actual === base || actual === unique;
  }

  function reviewerRunnerAllowed(providerId, value) {
    const preset = reviewerProviderPreset(providerId);
    const allowed = array(preset?.allowedRunners);
    if (allowed.length) return allowed.includes(value);
    return ["github-actions", "local", "remote"].includes(value);
  }

  function normalizeReviewerRunnerValue(value) {
    const raw = String(value || "");
    return ["github-actions", "local", "remote"].includes(raw) ? raw : "";
  }

  function normalizeReviewerRunnerForProvider(providerId, value) {
    const normalized = normalizeReviewerRunnerValue(value);
    if (normalized && reviewerRunnerAllowed(providerId, normalized)) return normalized;
    const preset = reviewerProviderPreset(providerId);
    const preferred = normalizeReviewerRunnerValue(preset?.defaultRunner);
    if (preferred && reviewerRunnerAllowed(providerId, preferred)) return preferred;
    if (reviewerRunnerAllowed(providerId, "local")) return "local";
    const allowed = array(preset?.allowedRunners);
    return normalizeReviewerRunnerValue(allowed[0]) || "local";
  }

  function reviewerRunnerLabel(value) {
    const key = normalizeReviewerRunnerValue(value) || "local";
    return REVIEWER_RUNNER_LABELS[key] || REVIEWER_RUNNER_LABELS.local;
  }

  function reviewerRunnerOptionsFor(providerId) {
    return REVIEWER_RUNNER_OPTIONS.filter(([value]) =>
      reviewerRunnerAllowed(providerId, value)
    );
  }

  function reviewerCredentialPreset(providerId) {
    const preset = reviewerProviderPreset(providerId);
    const credential = preset?.credential;
    if (!credential || typeof credential !== "object") return null;
    return credential;
  }

  function reviewerCredentialLabel(providerId) {
    return reviewerCredentialPreset(providerId)?.label || "";
  }

  function reviewerProviderSummaryLabel(providerId) {
    const preset = reviewerProviderPreset(providerId);
    return preset?.summaryLabel || preset?.label || providerId || "自定义适配器";
  }

  function detectReviewerProvider(found, seatName) {
    const explicit = String(found.provider || "");
    if (explicit) {
      const explicitPreset = reviewerProviderPreset(explicit);
      if (explicitPreset) return explicitPreset.id;
    }
    for (const preset of REVIEWER_PROVIDER_PRESETS) {
      if (preset.id === "custom") continue;
      if (
        reviewerPresetValueMatches(found.vendor, preset, "vendor", seatName) &&
        reviewerPresetValueMatches(found.model_family, preset, "model_family", seatName) &&
        reviewerPresetValueMatches(found.framework, preset, "framework", seatName) &&
        String(found.execution || "") === String(preset.execution || "") &&
        String(found.signing || "") === String(preset.signing || "")
      ) {
        return preset.id;
      }
    }
    return "custom";
  }

  function applyReviewerProviderPreset(reviewer, providerId) {
    const preset = reviewerProviderPreset(providerId);
    if (!preset) {
      reviewer.provider = "custom";
      return;
    }
    const previous = reviewer.provider;
    const changed = Boolean(previous && previous !== preset.id);
    reviewer.provider = preset.id;
    if (preset.id === "custom") {
      for (const key of [
        "agent",
        "principal",
        "vendor",
        "model_family",
        "framework",
        "context",
        "execution",
        "signing",
      ]) {
        reviewer[key] = reviewerDerivedFallback(reviewer, key);
      }
      reviewer.runner_location = normalizeReviewerRunnerForProvider(
        "custom",
        changed ? preset.defaultRunner : reviewer.runner_location
      );
      if (changed) {
        reviewer.api_key = "";
        reviewer.kilo_org = "";
        reviewer.kilo_model = "";
        reviewer.credential_status = "";
        reviewer.credential_stored = false;
        reviewer.credential_stored_provider = "";
      }
      return;
    }
    for (const key of [
      "agent",
      "principal",
      "vendor",
      "model_family",
      "framework",
      "context",
      "execution",
      "signing",
    ]) {
      if (Object.prototype.hasOwnProperty.call(preset, key)) {
        reviewer[key] = reviewerPresetMetadataValue(preset, key, reviewer.seat);
      }
    }
    reviewer.runner_location = normalizeReviewerRunnerForProvider(
      preset.id,
      changed ? preset.defaultRunner : reviewer.runner_location
    );
    if (changed) {
      reviewer.api_key = "";
      reviewer.kilo_org = "";
      reviewer.kilo_model = "";
      reviewer.credential_status = "";
      reviewer.credential_stored = false;
      reviewer.credential_stored_provider = "";
    }
    if (!reviewer.api_key) reviewer.api_key = "";
  }

  function reviewerProviderOptions() {
    return REVIEWER_PROVIDER_PRESETS.map((preset) => [preset.id, preset.label]);
  }

  function markReviewerProviderCustom(reviewer, prefix, index) {
    if (!reviewer || reviewer.provider === "custom") return;
    reviewer.provider = "custom";
    const select = document.getElementById(`${prefix}-${index}-provider`);
    if (select) select.value = "custom";
  }

  function reviewerProviderField(prefix, index, reviewer, document) {
    const selected =
      reviewerProviderPreset(reviewer.provider) ||
      reviewerProviderPreset("custom") ||
      REVIEWER_PROVIDER_PRESETS[REVIEWER_PROVIDER_PRESETS.length - 1];
    return setupSelectField(
      `${prefix}-${index}-provider`,
      "Provider",
      selected.id,
      reviewerProviderOptions(),
      (value) => {
        applyReviewerProviderPreset(reviewer, value);
        renderSetup(document);
      },
      {
        hint: selected.description || "",
      }
    );
  }

  function reviewerRunnerLocationField(prefix, index, reviewer, document) {
    const providerId = reviewer.provider || "custom";
    const options = reviewerRunnerOptionsFor(providerId);
    const value = normalizeReviewerRunnerForProvider(providerId, reviewer.runner_location);
    return setupSelectField(
      `${prefix}-${index}-runner_location`,
      "Runner",
      value,
      options,
      (next) => {
        reviewer.runner_location = normalizeReviewerRunnerForProvider(providerId, next);
        if (reviewer.runner_location === "remote") {
          reviewer.public_key_keygen_status = "";
          reviewer.public_key_keygen_replace = false;
        }
        renderSetup(document);
      },
      {
        hint: "GitHub Actions（推荐，cloud API · ubuntu-latest）；本机 Agent 只能使用本机 / 自托管。",
      }
    );
  }

  function reviewerSeatRowFor(seatDef, found, assurance) {
    const meta = reviewerAssuranceMeta(assurance);
    const allowedExecution = meta.executionOptions.some(
      ([value]) => value === found.execution
    );
    const allowedSigning = meta.signingOptions.some(
      ([value]) => value === found.signing
    );
    const hasExplicitFields = [
      "agent",
      "principal",
      "vendor",
      "model_family",
      "framework",
      "context",
      "execution",
      "signing",
    ].some((key) => String(found[key] || "").trim() !== "");
    const explicitProvider = found.provider
      ? reviewerProviderPreset(String(found.provider))
      : null;
    const providerId = explicitProvider
      ? explicitProvider.id
      : hasExplicitFields
        ? detectReviewerProvider(found, seatDef.seat)
        : defaultReviewerProviderFor(seatDef.seat);
    const preset = reviewerProviderPreset(providerId);
    const presetValue = (key) =>
      preset && preset[key] ? reviewerPresetMetadataValue(preset, key, seatDef.seat) : "";
    const pick = (key) => {
      const explicit = String(found[key] || "").trim();
      if (explicit) return String(found[key]);
      const fromPreset = presetValue(key);
      if (fromPreset) return fromPreset;
      if (
        ["agent", "principal", "vendor", "model_family", "framework", "context", "execution", "signing"].includes(
          key
        )
      ) {
        return reviewerDerivedFallback({ seat: seatDef.seat }, key);
      }
      return "";
    };
    const executionCandidate = pick("execution");
    const signingCandidate = pick("signing");
    const runnerLocation = normalizeReviewerRunnerForProvider(
      providerId,
      found.runner_location
    );
    const providerConfig =
      found.provider_config && typeof found.provider_config === "object"
        ? found.provider_config
        : {};
    return {
      seat: seatDef.seat,
      provider: providerId,
      runner_location: runnerLocation,
      bot_id: String(found.bot_id ?? providerConfig.bot_id ?? ""),
      base_url: String(found.base_url ?? providerConfig.base_url ?? ""),
      user_id: String(found.user_id ?? providerConfig.user_id ?? ""),
      owner: String(found.owner || "").trim() || "reviewer-owner",
      agent: pick("agent"),
      principal: pick("principal"),
      vendor: pick("vendor"),
      model_family: pick("model_family"),
      framework: pick("framework"),
      context: pick("context"),
      execution:
        meta.executionOptions.some(([value]) => value === executionCandidate)
          ? executionCandidate
          : meta.executionOptions.some(([value]) => value === "command")
            ? "command"
            : String(meta.executionOptions[0]?.[0] || "command"),
      signing:
        meta.signingOptions.some(([value]) => value === signingCandidate)
          ? signingCandidate
          : "runtime",
      public_key: String(found.public_key || ""),
      public_key_source: String(found.public_key_source || ""),
      public_key_error: String(found.public_key_error || ""),
      public_key_keygen_status: String(found.public_key_keygen_status || ""),
      public_key_keygen_replace: false,
      api_key: String(found.api_key || ""),
      kilo_org: String(found.kilo_org || ""),
      kilo_model: String(found.kilo_model || ""),
      credential_status: String(found.credential_status || ""),
      credential_stored: false,
      credential_stored_provider: "",
    };
  }

  function reviewerCredentialStatusText(reviewer) {
    const credential = reviewerCredentialPreset(reviewer?.provider);
    if (!credential) return "";
    if (reviewer?.credential_stored) {
      return `${credential.label} 已保存（已存储到本机凭据存储，不写入计划或预览）`;
    }
    return String(reviewer?.api_key || "").trim()
      ? `${credential.label} 已填写（仅保存在本页内存，保存前不会用于预览）`
      : `需要填写 ${credential.label}`;
  }

  function syncReviewerCredentialStatus(prefix, index, reviewer) {
    const node = document.getElementById(`${prefix}-${index}-api_key-status`);
    if (node) node.textContent = reviewerCredentialStatusText(reviewer);
    const input = document.getElementById(`${prefix}-${index}-api_key`);
    if (input && input.value !== String(reviewer?.api_key || "")) {
      input.value = String(reviewer?.api_key || "");
    }
  }

  function reviewerCredentialHelpNode(providerId) {
    const preset = reviewerProviderPreset(providerId);
    const help = preset?.credentialHelp;
    if (!help || typeof help !== "object") return null;
    const links = array(help.links)
      .filter((item) => Array.isArray(item) && item[0] && item[1])
      .map(([label, href]) =>
        el("a", {
          href: String(href),
          target: "_blank",
          rel: "noopener noreferrer",
          text: String(label),
        })
      );
    if (!links.length) return String(help.text || "");
    const linkLine = [];
    links.forEach((link, index) => {
      if (index) linkLine.push(" · ");
      linkLine.push(link);
    });
    return [
      el("span", { text: String(help.text || "") }),
      " ",
      el("span", { class: "reviewer-credential-help-links" }, ...linkLine),
    ];
  }

  function reviewerCredentialField(prefix, index, reviewer, document, options = {}) {
    const credential = reviewerCredentialPreset(reviewer.provider);
    if (!credential) return null;
    const inputId = `${prefix}-${index}-api_key`;
    const statusId = `${inputId}-status`;
    return setupPasswordField(
      inputId,
      credential.label,
      reviewer.api_key,
      (value) => {
        reviewer.api_key = value;
        reviewer.credential_status = value.trim() ? "filled" : "";
        reviewer.credential_stored = false;
        reviewer.credential_stored_provider = "";
        state.reviewerPreview = null;
        syncReviewerCredentialStatus(prefix, index, reviewer);
      },
      {
        required: options.required !== false,
        secret: true,
        statusId,
        statusText: reviewerCredentialStatusText(reviewer),
        hint: "预览前会安全保存到本机凭据存储；不会写入评审计划、页面或日志。",
        help: reviewerCredentialHelpNode(reviewer.provider),
        attrs: { "data-credential-for": credential.key },
      }
    );
  }

  function reviewerCloudAdvancedFields(prefix, index, reviewer) {
    const preset = reviewerProviderPreset(reviewer.provider);
    const fields = array(preset?.advancedFields);
    if (!fields.length) return null;
    const isCoze = fields.includes("bot_id");
    const details = el(
      "details",
      { class: "reviewer-cloud-advanced" },
      el("summary", {
        text: isCoze
          ? "Coze Agent 配置（Bot ID 必填，Base URL / User ID 可选）"
          : "高级：Kilo Cloud 组织与模型（可选）",
      })
    );
    if (fields.includes("bot_id")) {
      details.append(
        setupTextField(
          `${prefix}-${index}-bot_id`,
          "Coze Bot ID（必填）",
          reviewer.bot_id || "",
          (value) => {
            reviewer.bot_id = value;
            state.reviewerPreview = null;
          },
          { required: true }
        )
      );
    }
    if (fields.includes("base_url")) {
      details.append(
        setupTextField(
          `${prefix}-${index}-base_url`,
          "Coze API Base URL（可选，默认 https://api.coze.cn）",
          reviewer.base_url || "",
          (value) => {
            reviewer.base_url = value;
            state.reviewerPreview = null;
          },
          { required: false }
        )
      );
    }
    if (fields.includes("user_id")) {
      details.append(
        setupTextField(
          `${prefix}-${index}-user_id`,
          "Coze User ID（可选，默认 change-harness-<seat>）",
          reviewer.user_id || "",
          (value) => {
            reviewer.user_id = value;
            state.reviewerPreview = null;
          },
          { required: false }
        )
      );
    }
    if (fields.includes("kilo_org")) {
      details.append(
        setupTextField(
          `${prefix}-${index}-kilo_org`,
          "Kilo 组织（可选）",
          reviewer.kilo_org || "",
          (value) => {
            reviewer.kilo_org = value;
            state.reviewerPreview = null;
          },
          { required: false }
        )
      );
    }
    if (fields.includes("kilo_model")) {
      details.append(
        setupTextField(
          `${prefix}-${index}-kilo_model`,
          "Kilo 模型（可选）",
          reviewer.kilo_model || "",
          (value) => {
            reviewer.kilo_model = value;
            state.reviewerPreview = null;
          },
          { required: false }
        )
      );
    }
    return details;
  }

  function reviewerDeploymentSummary(draft) {
    const seats = array(draft?.seats).map((reviewer) => {
      const provider = reviewer.provider || "custom";
      const runner = normalizeReviewerRunnerForProvider(provider, reviewer.runner_location);
      const credential = reviewerCredentialPreset(provider);
      return {
        seat: reviewer.seat,
        seatLabel: reviewerSeatLabel(reviewer.seat, draft?.assurance),
        providerId: provider,
        providerLabel: reviewerProviderSummaryLabel(provider),
        runner,
        runnerLabel: reviewerRunnerLabel(runner),
        credential,
      };
    });
    const runners = [];
    for (const seat of seats) {
      if (!runners.some((item) => item.runner === seat.runner)) runners.push(seat);
    }
    const inputs = [];
    for (const seat of seats) {
      if (!seat.credential) continue;
      if (!inputs.some((item) => item.key === seat.credential.key && item.label === seat.credential.label)) {
        inputs.push({ key: seat.credential.key, label: seat.credential.label });
      }
    }
    return {
      seats,
      runners,
      requiredInputs: inputs,
      hasGithubActions: seats.some((seat) => seat.runner === "github-actions"),
    };
  }

  function deploymentSummaryCard(document, draft) {
    const summary = reviewerDeploymentSummary(draft);
    const runnerText = summary.runners.length
      ? summary.runners.map((item) => item.runnerLabel).join(" + ")
      : "本机 / 自托管";
    const inputItems = summary.requiredInputs.length
      ? summary.requiredInputs.map((item) => item.label).join("、")
      : "无需 API key";
    const reviewerItems = summary.seats.map((seat) =>
      el(
        "li",
        {},
        el("strong", { text: seat.seatLabel }),
        ` · ${seat.providerLabel} · ${seat.runnerLabel}`
      )
    );
    const runnerBadge = summary.hasGithubActions
      ? el("span", { class: "deployment-summary-runner", text: "GitHub Actions (ubuntu-latest)" })
      : el("span", { class: "deployment-summary-runner", text: runnerText });
    return el(
      "section",
      {
        class: "deployment-summary",
        id: "deployment-summary",
        dataset: { deploymentSummary: "true" },
        attrs: { "aria-labelledby": "deployment-summary-title" },
      },
      el(
        "div",
        { class: "deployment-summary-head" },
        el("h4", { id: "deployment-summary-title", text: "部署摘要" }),
        badge("待预览", "info")
      ),
      el(
        "div",
        { class: "deployment-summary-row" },
        el("span", { class: "deployment-summary-label", text: "Runner" }),
        el(
          "div",
          { class: "deployment-summary-value" },
          runnerBadge,
          summary.runners.length > 1 && summary.hasGithubActions
            ? el("span", { class: "muted small", text: `（另外：${summary.runners.filter((item) => item.runner !== "github-actions").map((item) => item.runnerLabel).join("、")}）` })
            : null
        )
      ),
      el(
        "div",
        { class: "deployment-summary-row" },
        el("span", { class: "deployment-summary-label", text: "已选评审" }),
        el("ul", { class: "deployment-reviewer-list" }, ...reviewerItems)
      ),
      el(
        "div",
        { class: "deployment-summary-row" },
        el("span", { class: "deployment-summary-label", text: "需要的输入" }),
        el("div", { class: "deployment-summary-value deployment-input-list", text: inputItems })
      ),
      el(
        "div",
        { class: "deployment-summary-row" },
        el("span", { class: "deployment-summary-label", text: "Reviewer 密钥" }),
        el("div", {
          class: "deployment-summary-value",
          text: REVIEWER_KEY_SYNC_STATUS,
        })
      ),
      el("p", {
        class: "muted small deployment-summary-note",
        text: "预览只生成待确认计划，不会写入文件；不代表仓库受保护，也不代表 R2 已就绪。",
      }),
      el(
        "div",
        { class: "deployment-summary-next" },
        el("strong", { text: "下一步" }),
        "：点击下方“下一步：预览并继续”生成待确认预览，再在弹窗中点击“确认写入 Reviewer 计划与公钥”。"
      ),
      el(
        "div",
        { class: "deployment-summary-actions" },
        el("button", {
          id: "reviewer-preview",
          class: "btn btn-primary",
          type: "submit",
          text: "下一步：预览并继续",
          attrs: { "aria-label": "预览并继续" },
        })
      ),
      el("p", {
        class: "muted small deployment-summary-note",
        text: "API key 只提交到本机凭据存储，不写入评审计划、页面或日志；reviewer 密钥在预览时自动生成或复用。",
      })
    );
  }

  function reviewerRowsForAssurance(assurance, existingRows = [], defaultsRows = []) {
    return reviewerSeatDefinitions(assurance).map((seatDef) => {
      const existing =
        array(existingRows).find((row) => row && row.seat === seatDef.seat) || {};
      const fallback =
        array(defaultsRows).find((row) => row && row.seat === seatDef.seat) || {};
      return reviewerSeatRowFor(
        seatDef,
        mergeReviewerRowDefaults(fallback, existing),
        assurance
      );
    });
  }

  function reviewerSeatLabel(seatName, assurance) {
    const def = reviewerSeatDefinitions(assurance).find((seat) => seat.seat === seatName);
    return def ? def.label : seatName;
  }

  function setupDraftDefaults(document) {
    const defaults = document.plan_defaults || {};
    const configuredReviewers = array(defaults.reviewers);
    const assurance = normalizeReviewerAssurance(defaults.assurance);
    const checks = array(defaults.required_checks)
      .map((item) => String(item || "").trim())
      .filter(Boolean);
    return {
      root_principal: String(defaults.root_principal || ""),
      harness_sha: String(defaults.harness_sha || ""),
      branch: String(defaults.branch || "main"),
      branch_default: String(defaults.branch || "main"),
      profile: String(defaults.profile || "consumer-r2"),
      base_ref_check: String(defaults.base_ref_check || "base-ref"),
      test_command: String(defaults.test_command || "python -m pytest"),
      required_checks: checks.length
        ? checks
        : ["base-ref", "change-harness/verdict", "change-harness/root-approval"],
      assurance,
      reviewers: reviewerRowsForAssurance(assurance, [], configuredReviewers),
      force: false,
      confirmed: false,
    };
  }

  function setupDraftFor(document) {
    const repoId = document.repo?.repo_id || "";
    if (!state.setupDraft || state.setupDraftRepoId !== repoId) {
      state.setupDraft = setupDraftDefaults(document);
      state.setupDraftRepoId = repoId;
      state.setupPreview = null;
    }
    const draft = state.setupDraft;
    draft.assurance = normalizeReviewerAssurance(draft.assurance);
    const defs = reviewerSeatDefinitions(draft.assurance);
    if (
      !Array.isArray(draft.reviewers) ||
      draft.reviewers.length !== defs.length ||
      draft.reviewers.some((row, index) => !row || row.seat !== defs[index].seat)
    ) {
      draft.reviewers = reviewerRowsForAssurance(
        draft.assurance,
        draft.reviewers,
        array(document.plan_defaults?.reviewers)
      );
    }
    return draft;
  }

  function reviewerDraftFor(document) {
    const repoId = document?.repo?.repo_id || "";
    if (!state.reviewerDraft || state.reviewerDraftRepoId !== repoId) {
      const reviewers = document?.reviewers || {};
      const defaults = document?.plan_defaults || {};
      const assurance = normalizeReviewerAssurance(
        reviewers.assurance || defaults.assurance || "triple"
      );
      const existingRows = array(reviewers.seats).map((seat) => ({
        seat: seat.seat,
        owner: seat.owner || "",
        agent: seat.agent || "",
        principal: seat.principal || "",
        vendor: seat.vendor || "",
        model_family: seat.model_family || "",
        framework: seat.framework || "",
        context: seat.context || "",
        execution: seat.execution || "",
        signing: seat.signing || "",
        provider: seat.provider || "",
        runner_location: seat.runner_location || "",
      }));
      state.reviewerDraft = {
        assurance,
        seats: reviewerRowsForAssurance(
          assurance,
          existingRows,
          array(defaults.reviewers)
        ),
        force: false,
      };
      state.reviewerDraftRepoId = repoId;
      state.reviewerPreview = null;
    }
    const draft = state.reviewerDraft;
    draft.assurance = normalizeReviewerAssurance(draft.assurance);
    const defs = reviewerSeatDefinitions(draft.assurance);
    if (
      !Array.isArray(draft.seats) ||
      draft.seats.length !== defs.length ||
      draft.seats.some((row, index) => !row || row.seat !== defs[index].seat)
    ) {
      draft.seats = reviewerRowsForAssurance(
        draft.assurance,
        draft.seats,
        array(document?.plan_defaults?.reviewers)
      );
    }
    return draft;
  }

  const PROTECTED_BRANCH_ERROR =
    "保护分支无效：只能包含字母、数字、点、下划线、连字符和斜杠；" +
    "不能以 -、/、. 开头或以 /、. 结尾，不能包含空格、.. 或 //。";

  function normalizedDraftBranch(draft) {
    const value = String(draft.branch || "").trim();
    return value || String(draft.branch_default || "main");
  }

  function protectedBranchError(branch) {
    if (
      !branch ||
      !/^[A-Za-z0-9._/-]+$/.test(branch) ||
      branch.startsWith("-") ||
      branch.startsWith("/") ||
      branch.startsWith(".") ||
      branch.endsWith("/") ||
      branch.endsWith(".") ||
      branch.includes("..") ||
      branch.includes("//")
    ) {
      return PROTECTED_BRANCH_ERROR;
    }
    return null;
  }

  function syncSharedBranchValue(branch) {
    const shared = $("setup-branch-shared-value");
    if (shared) shared.textContent = branch || "（使用默认分支）";
  }

  function syncDefaultBranchField() {
    const draft = state.setupDraft;
    if (!draft || String(draft.branch || "").trim()) return;
    draft.branch = String(draft.branch_default || "main");
    const control = $("setup-branch");
    if (control) control.value = draft.branch;
    syncSharedBranchValue(draft.branch);
  }

  function clearPrepareBranchError() {
    const notice = $("prepare-branch-error");
    if (notice) {
      notice.hidden = true;
      notice.textContent = "";
    }
    const control = $("setup-branch");
    if (control) {
      control.removeAttribute("aria-invalid");
      const field = control.closest(".setup-field, .setup-check");
      if (field) field.classList.remove("is-invalid");
    }
    const fieldError = $("setup-branch-error");
    if (fieldError) {
      fieldError.hidden = true;
      fieldError.textContent = "";
    }
  }

  function showPrepareBranchError(message) {
    clearPrepareBranchError();
    const notice = $("prepare-branch-error");
    if (notice) {
      notice.textContent = message;
      notice.hidden = false;
    }
    applySetupValidationErrors([setupValidationError("setup-branch", message)]);
    focusFirstSetupError([setupValidationError("setup-branch", message)]);
  }

  function showSetupFormError(message) {
    const node = $("setup-form-error");
    if (!node) return;
    node.hidden = !message;
    node.textContent = message || "";
    if (message) node.focus({ preventScroll: false });
  }

  function reviewerPlanProviderFields(reviewer) {
    const provider = String(reviewer?.provider || "");
    const preset = reviewerProviderPreset(provider);
    if (!preset || preset.planProvider === false) return {};
    const runner = normalizeReviewerRunnerForProvider(
      preset.id,
      reviewer?.runner_location
    );
    if (!["github-actions", "local"].includes(runner)) return {};
    const providerConfig = {};
    for (const key of array(preset.providerFields)) {
      const value = String(reviewer?.[key] ?? "").trim();
      if (value) providerConfig[key] = value;
    }
    return {
      provider: preset.id,
      runner_location: runner,
      ...(Object.keys(providerConfig).length ? { provider_config: providerConfig } : {}),
    };
  }

  function reviewerPlanValue(reviewer, key) {
    const explicit = String(reviewer?.[key] ?? "").trim();
    if (explicit) return explicit;
    return reviewerDerivedFallback(reviewer, key);
  }

  function setupPlanFromDraft(repoFullName, draft) {
    const assurance = normalizeReviewerAssurance(draft.assurance);
    return {
      schema: "change-harness/setup-plan/v0.1",
      repo: repoFullName,
      root_principal: draft.root_principal.trim(),
      harness_sha: draft.harness_sha.trim(),
      branch: normalizedDraftBranch(draft),
      profile: draft.profile.trim(),
      base_ref_check: draft.base_ref_check.trim(),
      required_checks: draft.required_checks.map((item) => item.trim()).filter(Boolean),
      test_command: draft.test_command.trim(),
      assurance,
      reviewer_count: draft.reviewers.length,
      reviewers: draft.reviewers.map((reviewer) => ({
        seat: reviewer.seat,
        ...reviewerPlanProviderFields(reviewer),
        owner: String(reviewer.owner || "").trim(),
        agent: reviewerPlanValue(reviewer, "agent"),
        principal: reviewerPlanValue(reviewer, "principal"),
        vendor: reviewerPlanValue(reviewer, "vendor"),
        model_family: reviewerPlanValue(reviewer, "model_family"),
        framework: reviewerPlanValue(reviewer, "framework"),
        context: reviewerPlanValue(reviewer, "context"),
        execution: reviewerPlanValue(reviewer, "execution"),
        signing: reviewerPlanValue(reviewer, "signing"),
      })),
    };
  }

  function setupDraftStrings(draft) {
    const values = [
      draft.root_principal,
      draft.harness_sha,
      draft.profile,
      draft.base_ref_check,
      draft.test_command,
      ...draft.required_checks,
    ];
    for (const reviewer of draft.reviewers) {
      values.push(
        reviewer.owner,
        reviewer.agent,
        reviewer.principal,
        reviewer.vendor,
        reviewer.model_family,
        reviewer.framework,
        reviewer.context,
        reviewer.execution,
        reviewer.signing
      );
    }
    return values.map((value) => String(value || ""));
  }

  function setupHasSecret(draft) {
    return setupDraftStrings(draft).some((value) =>
      SETUP_SECRET_PATTERNS.some((pattern) => pattern.test(value))
    );
  }

  function setupValidationError(id, message) {
    return { id, message };
  }

  function reviewerSeatFieldErrors(seats, assurance, idPrefix) {
    const errors = [];
    const mode = normalizeReviewerAssurance(assurance);
    const meta = reviewerAssuranceMeta(mode);
    if (!Array.isArray(seats) || seats.length !== meta.seats.length) {
      errors.push(
        setupValidationError(
          null,
          `${mode} assurance 需要 ${meta.seats.length} 个评审席。`
        )
      );
      return errors;
    }
    seats.forEach((reviewer, index) => {
      const expectedSeat = meta.seats[index]?.seat || "";
      const seat = reviewer?.seat || expectedSeat;
      if (!reviewer || reviewer.seat !== expectedSeat) {
        errors.push(
          setupValidationError(
            null,
            `${mode} assurance 的评审席必须是 ${meta.seats
              .map((item) => item.seat)
              .join("、")}。`
          )
        );
      }
      for (const [key, label] of SETUP_REVIEWER_FIELDS) {
        if (!SETUP_REVIEWER_REQUIRED_FIELDS.has(key)) continue;
        if (!String(reviewer?.[key] || "").trim()) {
          errors.push(
            setupValidationError(
              `${idPrefix}-${index}-${key}`,
              `${seat} 的 ${label} 不能为空。`
            )
          );
        }
      }
      if (idPrefix === "reviewer-register" && reviewer?.provider === "coze") {
        if (!String(reviewer?.bot_id || "").trim()) {
          errors.push(
            setupValidationError(
              `${idPrefix}-${index}-bot_id`,
              `${seat} 的 Coze Bot ID 不能为空。`
            )
          );
        }
      }
      if (idPrefix === "reviewer-register") {
        const credential = reviewerCredentialPreset(reviewer?.provider);
        if (credential && !String(reviewer?.api_key || "").trim()) {
          errors.push(
            setupValidationError(
              `${idPrefix}-${index}-api_key`,
              `${seat} 需要填写 ${credential.label}。`
            )
          );
        }
      }
      const execAllowed = meta.executionOptions.some(
        ([value]) => value === reviewer?.execution
      );
      const signingAllowed = meta.signingOptions.some(
        ([value]) => value === reviewer?.signing
      );
      if (!execAllowed) {
        errors.push(
          setupValidationError(
            `${idPrefix}-${index}-execution`,
            mode === "dual"
              ? `${seat} 在 dual 模式下只能使用自动评审执行方式（command / http-json）。`
              : `${seat} 的执行方式无效。`
          )
        );
      }
      if (!signingAllowed) {
        errors.push(
          setupValidationError(
            `${idPrefix}-${index}-signing`,
            mode === "dual"
              ? `${seat} 在 dual 模式下只能使用自动签名方式，不能使用 advisory。`
              : `${seat} 的签名方式无效。`
          )
        );
      }
      if (
        reviewer?.signing === "advisory" &&
        !["human", "import-attestation"].includes(reviewer?.execution)
      ) {
        errors.push(
          setupValidationError(
            `${idPrefix}-${index}-signing`,
            `${seat} 的签名方式为 advisory 时，执行方式必须是人工或导入证明。`
          )
        );
      }
    });
    const seenIndependence = new Map(
      SETUP_INDEPENDENCE_FIELDS.map(([key]) => [key, new Map()])
    );
    seats.forEach((reviewer, index) => {
      for (const [key, label] of SETUP_INDEPENDENCE_FIELDS) {
        const value = String(reviewer?.[key] || "").trim();
        if (!value) continue;
        const seen = seenIndependence.get(key);
        if (seen.has(value)) {
          errors.push(
            setupValidationError(
              `${idPrefix}-${index}-${key}`,
              `${reviewer.seat} 的 ${label}“${value}”与其他席位重复；评审席的 ${label} 必须互不相同。`
            )
          );
        } else {
          seen.set(value, reviewer.seat);
        }
      }
    });
    for (const [key, label] of [
      ["agent", "Agent"],
      ["principal", "Principal"],
    ]) {
      const seen = new Map();
      seats.forEach((reviewer, index) => {
        const value = String(reviewer?.[key] || "").trim();
        if (!value) return;
        if (seen.has(value)) {
          errors.push(
            setupValidationError(
              `${idPrefix}-${index}-${key}`,
              `${reviewer.seat} 的 ${label}“${value}”与其他席位重复；每个评审席必须使用独立 ${label}。`
            )
          );
        } else {
          seen.set(value, reviewer.seat);
        }
      });
    }
    return errors;
  }

  function reviewerPublicKeyError(value) {
    const raw = String(value || "");
    if (!raw.trim()) return null;
    if (raw.length > REVIEWER_PUBLIC_KEY_FILE_LIMIT) {
      return "公钥内容过大（最多 64 KiB）。";
    }
    if (/PRIVATE/i.test(raw)) {
      return "只接受公钥：检测到私钥材料，已拒绝提交。";
    }
    if (
      /\b(?:GHP_[A-Z0-9]+|github_pat_[A-Za-z0-9_]+|gh[pousr]_[A-Za-z0-9]+|glpat-[A-Za-z0-9_-]+|xox[baprs]-[A-Za-z0-9-]+|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b/.test(
        raw
      ) ||
      /\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+/i.test(raw)
    ) {
      return "只接受公钥：检测到凭据材料，已拒绝提交。";
    }
    const stripped = raw.trim();
    if (stripped.startsWith("-----BEGIN")) {
      const lines = stripped
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);
      if (
        lines.length < 3 ||
        lines[0] !== "-----BEGIN PUBLIC KEY-----" ||
        lines[lines.length - 1] !== "-----END PUBLIC KEY-----" ||
        lines.slice(1, -1).some((line) => line.includes("-----"))
      ) {
        return "公钥必须是单个 PUBLIC KEY PEM 块。";
      }
      const body = lines.slice(1, -1).join("");
      if (!/^[A-Za-z0-9+/]+={0,2}$/.test(body)) {
        return "公钥 PEM 内容不是有效 base64。";
      }
      try {
        const binary = atob(body);
        if (binary.length < 32 || binary.charCodeAt(0) !== 0x30) {
          return "公钥不是有效的 DER 编码公钥。";
        }
      } catch {
        return "公钥 PEM 内容不是有效 base64。";
      }
      return null;
    }
    const compact = stripped.replace(/\s+/g, "");
    if (!/^[A-Za-z0-9+/]+={0,2}$/.test(compact)) {
      return "公钥必须是 PEM 或 base64 公钥。";
    }
    try {
      const binary = atob(compact);
      if (binary.length < 32 || binary.charCodeAt(0) !== 0x30) {
        return "公钥不是有效的 DER 编码公钥。";
      }
    } catch {
      return "公钥不是有效的 base64。";
    }
    return null;
  }

  function setupValidationErrors(draft) {
    const errors = [];
    if (setupHasSecret(draft)) {
      errors.push(
        setupValidationError(
          null,
          "表单包含疑似私钥、App 私钥、令牌或密码；浏览器不会提交这些内容。请删除后重试。"
        )
      );
    }
    if (!draft.root_principal.trim()) {
      errors.push(setupValidationError("setup-root-principal", "填写 root principal。"));
    }
    if (!/^[0-9a-f]{40}$/.test(draft.harness_sha.trim())) {
      errors.push(
        setupValidationError(
          "setup-harness-sha",
          "harness SHA 必须是 40 位小写十六进制提交 SHA。"
        )
      );
    }
    const branch = normalizedDraftBranch(draft);
    const branchProblem = protectedBranchError(branch);
    if (branchProblem) {
      errors.push(setupValidationError("setup-branch", branchProblem));
    }
    if (!draft.profile.trim()) {
      errors.push(setupValidationError("setup-profile", "填写验证 profile。"));
    }
    if (!draft.base_ref_check.trim()) {
      errors.push(setupValidationError("setup-base-ref", "填写 base-ref 检查名。"));
    }
    if (!draft.test_command.trim()) {
      errors.push(setupValidationError("setup-test-command", "填写测试命令。"));
    }
    const checks = draft.required_checks.map((item) => item.trim()).filter(Boolean);
    if (!checks.length) {
      errors.push(setupValidationError("setup-required-checks", "至少填写一个必需检查。"));
    }
    for (const required of ["change-harness/verdict", "change-harness/root-approval"]) {
      if (checks.length && !checks.includes(required)) {
        errors.push(
          setupValidationError(
            "setup-required-checks",
            `必需检查必须包含 ${required}。`
          )
        );
      }
    }
    errors.push(
      ...reviewerSeatFieldErrors(
        draft.reviewers,
        normalizeReviewerAssurance(draft.assurance),
        "setup-reviewer"
      )
    );
    if (!draft.confirmed) {
      errors.push(
        setupValidationError(
          "setup-confirm",
          "请先勾选确认：已核对非敏感配置，并理解预览不会写入。"
        )
      );
    }
    return errors;
  }

  function reviewerRegistrationErrors(draft) {
    const errors = [];
    if (!["triple", "dual"].includes(draft.assurance)) {
      errors.push(
        setupValidationError(
          "reviewer-assurance",
          "assurance 必须是 triple 或 dual；single 未受支持，不能用于 R2。"
        )
      );
    }
    const assurance = normalizeReviewerAssurance(draft.assurance);
    errors.push(
      ...reviewerSeatFieldErrors(draft.seats, assurance, "reviewer-register")
    );
    draft.seats.forEach((reviewer, index) => {
      const seat = reviewer?.seat || `seat-${index + 1}`;
      if (reviewer?.public_key_error) {
        errors.push(
          setupValidationError(
            `reviewer-register-${index}-public_key`,
            `${seat} 的公钥无效：${reviewer.public_key_error}`
          )
        );
        return;
      }
      const problem = reviewerPublicKeyError(reviewer?.public_key);
      if (problem) {
        errors.push(
          setupValidationError(
            `reviewer-register-${index}-public_key`,
            `${seat} 的公钥无效：${problem}`
          )
        );
      }
    });
    return errors;
  }

  function reviewerRegistrationPlan(draft) {
    const assurance = normalizeReviewerAssurance(draft.assurance);
    return {
      schema: "change-harness/reviewer-plan/v0.1",
      assurance,
      reviewer_count: draft.seats.length,
      seats: draft.seats.map((reviewer) => ({
        seat: reviewer.seat,
        ...reviewerPlanProviderFields(reviewer),
        owner: String(reviewer.owner || "").trim(),
        agent: reviewerPlanValue(reviewer, "agent"),
        principal: reviewerPlanValue(reviewer, "principal"),
        vendor: reviewerPlanValue(reviewer, "vendor"),
        model_family: reviewerPlanValue(reviewer, "model_family"),
        framework: reviewerPlanValue(reviewer, "framework"),
        context: reviewerPlanValue(reviewer, "context"),
        execution: reviewerPlanValue(reviewer, "execution"),
        signing: reviewerPlanValue(reviewer, "signing"),
      })),
    };
  }

  function reviewerPublicKeysPayload(draft) {
    return draft.seats
      .filter((reviewer) => String(reviewer.public_key || "").trim() !== "")
      .map((reviewer) => ({
        seat: reviewer.seat,
        public_key: reviewer.public_key,
      }));
  }

  function clearSetupValidationErrors() {
    document.querySelectorAll(".setup-field.is-invalid, .setup-check.is-invalid").forEach((node) => {
      node.classList.remove("is-invalid");
    });
    document.querySelectorAll(".setup-field, .setup-check").forEach((field) => {
      const control = field.querySelector("input, select, textarea");
      if (!control) return;
      control.removeAttribute("aria-invalid");
      if (control.dataset.setupDescribedby !== undefined) {
        if (control.dataset.setupDescribedby) {
          control.setAttribute("aria-describedby", control.dataset.setupDescribedby);
        } else {
          control.removeAttribute("aria-describedby");
        }
      }
    });
    document.querySelectorAll(".field-error").forEach((node) => {
      node.hidden = true;
      node.textContent = "";
    });
  }

  function setupFieldControl(id) {
    if (!id) return null;
    return document.getElementById(id);
  }

  function applySetupValidationErrors(errors) {
    for (const error of errors) {
      const control = setupFieldControl(error.id);
      if (!control) continue;
      const field = control.closest(".setup-field, .setup-check") || control.parentElement;
      if (field) field.classList.add("is-invalid");
      control.setAttribute("aria-invalid", "true");
      const errorNode = document.getElementById(`${error.id}-error`);
      if (errorNode) {
        errorNode.textContent = error.message;
        errorNode.hidden = false;
      }
      const describedBy = [control.dataset.setupDescribedby, `${error.id}-error`]
        .filter(Boolean)
        .join(" ");
      if (describedBy) control.setAttribute("aria-describedby", describedBy);
    }
  }

  function openAncestorDetails(node) {
    let details = node && node.closest ? node.closest("details") : null;
    while (details) {
      details.open = true;
      details = details.parentElement ? details.parentElement.closest("details") : null;
    }
  }

  function focusFirstSetupError(errors) {
    const first = errors.find((error) => error.id && setupFieldControl(error.id));
    if (!first) return;
    const control = setupFieldControl(first.id);
    openAncestorDetails(control);
    try {
      control.scrollIntoView({ block: "center", behavior: "smooth" });
    } catch {
      control.scrollIntoView();
    }
    control.focus({ preventScroll: true });
  }

  function showSetupValidationSummary(errors) {
    const node = $("setup-form-error");
    if (!node) return;
    const list = el(
      "ul",
      { class: "setup-error-list" },
      ...errors.map((error) => {
        const control = setupFieldControl(error.id);
        return el(
          "li",
          {},
          control
            ? el(
                "button",
                {
                  class: "link",
                  type: "button",
                  text: error.message,
                  onclick: () => {
                    openAncestorDetails(control);
                    try {
                      control.scrollIntoView({ block: "center", behavior: "smooth" });
                    } catch {
                      control.scrollIntoView();
                    }
                    control.focus({ preventScroll: true });
                  },
                }
              )
            : el("span", { text: error.message })
        );
      })
    );
    node.replaceChildren(
      el("strong", { text: `请修正以下 ${errors.length} 个问题：` }),
      list
    );
    node.hidden = false;
  }

  function setupErrorText(error, mode) {
    const code = error && error.code ? String(error.code) : "";
    const raw = error instanceof Error ? error.message : String(error || "");
    if (code === "ui.setup.invalid_branch") {
      return PROTECTED_BRANCH_ERROR;
    }
    if (code === "ui.setup.invalid") {
      if (/secret material/i.test(raw)) {
        return "接入计划被拒绝：表单包含疑似密钥或凭据。浏览器不会提交私钥、App 私钥、令牌或密码。";
      }
      const independence = raw.match(
        /reviewer plan reuses (vendor|model_family|framework|context) value ['"]?([^'";]+)['"]?; reviewer seats must be independent/
      );
      if (independence) {
        const labels = {
          vendor: "供应商",
          model_family: "模型族",
          framework: "框架",
          context: "上下文",
        };
        return (
          `接入计划被拒绝：${labels[independence[1]]}“${independence[2]}”在多个评审席重复；` +
          `评审席的 ${labels[independence[1]]} 必须互不相同。`
        );
      }
      const duplicatePrincipal = raw.match(
        /duplicate principal '?([^';]+)'? is already assigned to/
      );
      if (duplicatePrincipal) {
        return `接入计划被拒绝：Principal“${duplicatePrincipal[1]}”已被其他评审席使用；每个席位必须有独立 Principal。`;
      }
      if (/assurance|single|reviewer_count|seat_count|requires exactly|target_risk|c0|three seats/i.test(raw)) {
        return "接入计划被拒绝：assurance/评审席数量无效（triple 需要 3 席，dual 需要 2 席；single 不受支持；dual 仅支持 R2 且 C0 受阻）。";
      }
      if (/harness_sha/i.test(raw)) {
        return "接入计划被拒绝：harness SHA 必须是 40 位小写十六进制提交 SHA。";
      }
      if (/reviewers|reviewer plan|seat/i.test(raw)) {
        return "接入计划被拒绝：所选 assurance 的评审席字段或独立性配置无效。请检查后重新预览。";
      }
      if (/required_checks/i.test(raw)) {
        return "接入计划被拒绝：必需检查必须包含 change-harness/verdict 与 change-harness/root-approval。";
      }
      if (/root_principal/i.test(raw)) {
        return "接入计划被拒绝：root principal 不能为空。";
      }
      if (/unsupported keys|schema/i.test(raw)) {
        return "接入计划被拒绝：提交字段与当前版本不兼容，请刷新页面后重试。";
      }
      return "接入计划被拒绝，未写入任何文件。请检查表单后重试。";
    }
    if (code === "ui.setup.partial") {
      const files = Array.isArray(error.written)
        ? error.written.filter(Boolean).join("、")
        : "";
      return (
        "写入中断：部分候选文件可能已更新" +
        (files ? `（${files}）` : "") +
        "。请先检查或回滚这些文件，再重新预览；不要直接重试。"
      );
    }
    if (code === "ui.setup.failed") {
      if (/overwrite|--force|already exist/i.test(raw)) {
        return "写入被拒绝：已有候选文件。启用“允许覆盖（force）”后重新预览，或先在终端处理这些文件。";
      }
      return "写入失败，未写入任何文件。请检查表单或终端诊断后重试。";
    }
    if (code === "ui.action.preview_required" || code === "ui.action.preview_invalid") {
      return "预览已失效：确认令牌缺失或与当前计划不匹配，未写入任何文件。请重新预览。";
    }
    if (code === "ui.setup.plan_required") {
      return "没有可提交的接入计划；请填写表单后重新预览。";
    }
    if (code === "ui.setup.invalid_preview" || code === "ui.setup.invalid_force") {
      return "请求格式无效；请刷新页面后重试。";
    }
    if (/Failed to fetch|NetworkError|Load failed|Network request failed/i.test(raw)) {
      return mode === "write"
        ? "写入结果未知：连接中断，请刷新页面检查候选文件后再决定是否重试。"
        : "无法连接本地服务。请确认终端中的 ch ui 仍在运行，然后重试。";
    }
    return mode === "write"
      ? "写入结果未知，请刷新页面检查候选文件后再决定是否重试。"
      : "预览失败，未写入任何文件。请检查表单后重试。";
  }

  function reviewerKeygenErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    const raw = error instanceof Error ? error.message : String(error || "");
    if (code === "ui.reviewer.keygen_unavailable") {
      return "无法生成本机 reviewer 密钥：本机密钥生成依赖不可用（需要 OpenSSL 生成 ECDSA P-256 密钥）。未写入任何文件或返回私钥。";
    }
    if (code === "ui.reviewer.keygen_failed") {
      return "无法生成本机 reviewer 密钥：生成器返回无效密钥；已失败关闭，未保存或返回任何私钥。";
    }
    if (code === "ui.reviewer.key_exists") {
      return "该评审席已有公钥或本机密钥；将自动复用，不会覆盖任何内容。";
    }
    if (code === "ui.reviewer.key_duplicate") {
      return "生成的 reviewer 密钥与已有公钥重复；已拒绝覆盖，未保存任何私钥。";
    }
    if (code === "ui.reviewer.key_state_invalid") {
      return "本机 reviewer 密钥状态记录损坏或不可写；已失败关闭，未生成或覆盖任何密钥。";
    }
    if (code === "ui.reviewer.key_store_failed") {
      return "无法把 reviewer 私钥写入本机 SecretStore；未返回或写入仓库任何私钥。";
    }
    if (code === "ui.reviewer.secret_material") {
      return "本机 reviewer 密钥生成不接受私钥、口令或令牌字段；私钥只由后端生成并保存在本机 SecretStore。";
    }
    if (code === "ui.reviewer.invalid_replace") {
      return "请求格式无效：replace 必须是布尔值；请刷新页面后重试。";
    }
    if (code === "ui.reviewer.invalid") {
      if (hasCjk(raw)) return raw;
      return "评审席或请求字段无效；未生成本机 reviewer 密钥，未写入任何文件。";
    }
    return reviewerErrorText(error, "preview");
  }

  function reviewerErrorText(error, mode) {
    const code = error && error.code ? String(error.code) : "";
    const raw = error instanceof Error ? error.message : String(error || "");
    if (code === "ui.reviewer.private_key") {
      return "只接受公钥：检测到私钥材料，已拒绝提交，未写入任何文件。永远不要粘贴或上传私钥。";
    }
    if (code === "ui.reviewer.secret_material") {
      return "评审注册被拒绝：包含疑似私钥、令牌、密码或其他凭据材料，未写入任何文件。";
    }
    if (code === "ui.reviewer.invalid_public_key") {
      return "公钥无效：必须提供单个 PEM 或 base64 DER 公钥（.pub）；未写入任何文件。请检查公钥内容后重新预览。";
    }
    if (code === "ui.reviewer.invalid") {
      if (/secret material|private/i.test(raw)) {
        return "评审计划被拒绝：包含疑似密钥或凭据材料，未写入任何文件。";
      }
      const duplicatePrincipal = raw.match(
        /duplicate principal '?([^';]+)'? is already assigned to/
      );
      if (duplicatePrincipal) {
        return `评审计划被拒绝：Principal“${duplicatePrincipal[1]}”已被其他评审席使用；每个席位必须有独立 Principal。`;
      }
      if (/duplicate agent|agent '?([^';]+)'? is already assigned/i.test(raw)) {
        return "评审计划被拒绝：Agent 已被其他评审席使用；每个席位必须有独立 Agent。";
      }
      if (/reuse|independent|independence/i.test(raw)) {
        return "评审计划被拒绝：评审席的独立性字段（供应商、模型族、框架、上下文）必须互不相同。";
      }
      if (/assurance|single|reviewer_count|seat_count|requires exactly|target_risk|c0|three seats|dual/i.test(raw)) {
        return "评审计划被拒绝：assurance/评审席数量或风险配置无效（triple 需要 3 席，dual 需要 2 个自动席位；single 不受支持；dual 仅支持 R2，R3 与 C0 受阻）。";
      }
      if (/duplicate seat/i.test(raw)) {
        return "评审计划被拒绝：评审席重复或与所选 assurance 不匹配。";
      }
      if (/reviewers|reviewer plan|seat|field|required|unsupported/i.test(raw)) {
        return "评审计划被拒绝：评审席字段无效或缺少必填项。请检查后重新预览。";
      }
      return "评审计划被拒绝，未写入任何文件。请检查表单后重试。";
    }
    if (code === "ui.reviewer.partial") {
      const files = Array.isArray(error.written)
        ? error.written.filter(Boolean).join("、")
        : "";
      return (
        "写入中断：部分评审计划或公钥文件可能已更新" +
        (files ? `（${files}）` : "") +
        "。请先检查这些文件，再重新预览或决定是否重试；不要声称评审注册已完成。"
      );
    }
    if (code === "ui.reviewer.failed") {
      if (/overwrite|already exist|already in the roster|duplicate|different bytes|--force/i.test(raw)) {
        return "写入被拒绝：已有评审计划、roster 或公钥文件冲突。启用“允许覆盖（force）”后重新预览，或先处理已有文件。";
      }
      return "评审注册写入失败，未写入任何文件。请检查诊断后重试。";
    }
    if (code === "ui.reviewer.plan_required") {
      return "没有可提交的评审计划；请检查 assurance 与席位后重新预览。";
    }
    if (code === "ui.reviewer.invalid_preview" || code === "ui.reviewer.invalid_force") {
      return "请求格式无效；请刷新页面后重试。";
    }
    if (code === "ui.action.preview_required" || code === "ui.action.preview_invalid") {
      return "预览已失效：确认令牌缺失或与当前评审计划/公钥不匹配，未写入任何文件。请重新预览。";
    }
    if (/Failed to fetch|NetworkError|Load failed|Network request failed/i.test(raw)) {
      return mode === "write"
        ? "写入结果未知：连接中断，请刷新页面检查评审计划与公钥文件后再决定是否重试。"
        : "无法连接本地服务。请确认终端中的 ch ui 仍在运行，然后重试。";
    }
    return mode === "write"
      ? "写入结果未知，请刷新页面检查评审计划与公钥文件后再决定是否重试。"
      : "预览失败，未写入任何文件。请检查表单后重试。";
  }

  function setupOptionLabel(options, value) {
    const found = options.find((option) => option[0] === value);
    return found ? found[1] : String(value || "");
  }

  function setupHandoffCommands(seat) {
    if (["human", "import-attestation"].includes(seat.execution)) {
      return [
        `ch reviewer test --root . --seat ${seat.seat} ` +
          `--attestation ./reviewer-output/${seat.seat}.attestation.json ` +
          `--findings ./reviewer-output/${seat.seat}.findings.json`,
      ];
    }
    return [
      `ch reviewer test --root . --seat ${seat.seat} --command ./scripts/review-${seat.agent}.sh`,
    ];
  }

  function setupExternalActionLabel(value) {
    const labels = {
      "root key custody/public key": "Root 密钥托管与公钥交接（仅离线/终端）",
      "three reviewer public keys and runner owners": "三位评审人的公钥与 runner 负责人",
      "two reviewer public keys and runner owners": "两位评审人的公钥与 runner 负责人",
      "adjudicator/merger App installation": "安装 adjudicator/merger App（仅操作员）",
      "root signature on registry and grant": "Root 对 seat registry 与 standing grant 的离线签名",
      "ruleset apply with root C0 approval": "在 root C0 批准后应用 ruleset",
    };
    return labels[value] || String(value || "");
  }

  function releaseGateNotice() {
    return el(
      "div",
      { class: "notice notice-warn setup-release-gate", attrs: { role: "note" } },
      el("strong", {
        text: `发行状态：${SETUP_RELEASE_GATE.stage}（true_release=${SETUP_RELEASE_GATE.trueRelease}）`,
      }),
      el("div", {
        text:
          `真实发布闸门：${SETUP_RELEASE_GATE.gate}。PPTForge 尚未完成 live root/reviewer/App/ruleset 部署；` +
          "本页只生成候选文件，不会触发 live 操作，也不能声称已受保护。来源：docs/releases/status.json 预览。",
      })
    );
  }

  function setupRequiredMarker(required) {
    if (!required) return null;
    return el(
      "span",
      { class: "required-indicator", attrs: { "aria-hidden": "true" } },
      "*",
      el("span", { class: "sr-only", text: "（必填）" })
    );
  }

  function setupFieldErrorNode(errorId) {
    return el("small", {
      id: errorId,
      class: "field-error",
      attrs: { role: "alert" },
      hidden: "hidden",
    });
  }

  function setupDescribedBy(input, describedBy) {
    input.dataset.setupDescribedby = describedBy || "";
    if (describedBy) input.setAttribute("aria-describedby", describedBy);
    input.dataset.setupErrorId = input.dataset.setupErrorId || `${input.id}-error`;
  }

  function setupTextField(id, label, value, onInput, options = {}) {
    const required = options.required !== false;
    const hintId = options.hintId || (options.hint ? `${id}-hint` : "");
    const errorId = `${id}-error`;
    const input = el("input", {
      id,
      class: "input",
      type: "text",
      value: String(value ?? ""),
      autocomplete: "off",
      spellcheck: "false",
      required: required ? "required" : null,
      attrs: {
        ...(options.attrs || {}),
        "aria-required": required ? "true" : "false",
      },
      oninput: (event) => onInput(event.target.value),
    });
    setupDescribedBy(input, hintId);
    input.dataset.setupField = id;
    return el(
      "label",
      { class: "field setup-field", attrs: { for: id }, dataset: { setupFieldWrap: id } },
      el("span", { class: "field-label" }, label, setupRequiredMarker(required)),
      input,
      options.hint
        ? el("small", { id: hintId, class: "muted small setup-hint", text: options.hint })
        : null,
      setupFieldErrorNode(errorId)
    );
  }

  function setupPasswordField(id, label, value, onInput, options = {}) {
    const required = options.required !== false;
    const hintId = options.hintId || (options.hint ? `${id}-hint` : "");
    const statusId = options.statusId || "";
    const helpId = options.helpId || (options.help ? `${id}-help` : "");
    const describedBy = [hintId, statusId, helpId].filter(Boolean).join(" ");
    const errorId = `${id}-error`;
    const input = el("input", {
      id,
      class: "input",
      type: "password",
      autocomplete: "new-password",
      spellcheck: "false",
      placeholder: options.placeholder || "",
      required: required ? "required" : null,
      attrs: {
        ...(options.attrs || {}),
        "aria-required": required ? "true" : "false",
      },
      oninput: (event) => onInput(event.target.value),
    });
    input.value = String(value ?? "");
    setupDescribedBy(input, describedBy);
    input.dataset.setupField = id;
    if (options.secret === true) input.dataset.credentialInput = "true";
    return el(
      "label",
      { class: "field setup-field", attrs: { for: id }, dataset: { setupFieldWrap: id } },
      el("span", { class: "field-label" }, label, setupRequiredMarker(required)),
      input,
      options.hint
        ? el("small", { id: hintId, class: "muted small setup-hint", text: options.hint })
        : null,
      statusId
        ? el("small", {
            id: statusId,
            class: "muted small reviewer-credential-status",
            attrs: { "aria-live": "polite" },
            text: options.statusText || "",
          })
        : null,
      options.help
        ? el(
            "small",
            {
              id: helpId,
              class: "muted small setup-hint reviewer-credential-help",
            },
            options.help
          )
        : null,
      setupFieldErrorNode(errorId)
    );
  }

  function setupSelectField(id, label, value, options, onChange, config = {}) {
    const required = config.required !== false;
    const hintId = config.hintId || (config.hint ? `${id}-hint` : "");
    const errorId = `${id}-error`;
    const select = el(
      "select",
      {
        id,
        class: "select",
        required: required ? "required" : null,
        attrs: { "aria-required": required ? "true" : "false" },
        onchange: (event) => onChange(event.target.value),
      },
      ...options.map(([optionValue, optionLabel]) =>
        el("option", {
          value: optionValue,
          selected: optionValue === value ? "selected" : null,
          text: optionLabel,
        })
      )
    );
    select.dataset.setupField = id;
    select.dataset.setupDescribedby = hintId;
    select.dataset.setupErrorId = errorId;
    if (hintId) select.setAttribute("aria-describedby", hintId);
    return el(
      "label",
      { class: "field setup-field", attrs: { for: id }, dataset: { setupFieldWrap: id } },
      el("span", { class: "field-label" }, label, setupRequiredMarker(required)),
      select,
      config.hint
        ? el("small", { id: hintId, class: "muted small setup-hint", text: config.hint })
        : null,
      setupFieldErrorNode(errorId)
    );
  }

  function prepareBranchPanel(document) {
    const draft = setupDraftFor(document);
    const field = setupTextField(
      "setup-branch",
      "保护分支（base branch）",
      draft.branch,
      (value) => {
        draft.branch = value;
        clearPrepareBranchError();
        syncSharedBranchValue(value.trim() ? value.trim() : draft.branch_default);
      },
      {
        hint:
          "默认来自仓库检测或 change-harness.yaml；当前版本只保护一个分支。" +
          "脚手架写入的配置、可选候选的 ruleset 与 base-ref caller 都使用这个值。",
      }
    );
    return el(
      "section",
      {
        class: "section panel prepare-branch-panel",
        attrs: { "aria-labelledby": "prepare-branch-title" },
      },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: "保护目标" }),
          el("h3", { id: "prepare-branch-title", text: "保护分支" }),
          el("p", {
            text:
              "这是本页唯一的保护分支输入。修改后先预览；预览不会写入配置或保护任何分支。",
          })
        )
      ),
      el(
        "div",
        { id: "prepare-branch-error", class: "notice notice-danger", attrs: { role: "alert", tabindex: "-1" }, hidden: "hidden" }
      ),
      el("div", { class: "setup-form-grid" }, field)
    );
  }

  function setupFormPanel(document) {
    const draft = setupDraftFor(document);
    const repoId = document.repo.repo_id;
    const repoFullName = document.repo.full_name;
    const error = el("div", {
      id: "setup-form-error",
      class: "notice notice-danger setup-form-error",
      attrs: { role: "alert", tabindex: "-1" },
      hidden: "hidden",
    });
    const forceWarning = el("p", {
      id: "setup-force-warning",
      class: "setup-force-warning",
      attrs: { role: "note" },
      text: "覆盖模式会替换已有候选文件；只有确认这些文件可以覆盖时才继续。",
    });
    forceWarning.hidden = !draft.force;

    const assurance = normalizeReviewerAssurance(draft.assurance);
    const assuranceMeta = reviewerAssuranceMeta(assurance);
    const assuranceField = setupSelectField(
      "setup-assurance",
      "评审保障模式（assurance / 评审席数量）",
      assurance,
      SETUP_ASSURANCE_OPTIONS,
      (value) => {
        const next = normalizeReviewerAssurance(value);
        draft.assurance = next;
        draft.reviewers = reviewerRowsForAssurance(
          next,
          draft.reviewers,
          array(document.plan_defaults?.reviewers)
        );
        draft.confirmed = false;
        renderSetup(document);
      },
      {
        hint:
          `${REVIEWER_SINGLE_ASSURANCE_NOTE} 默认 triple（3 席）；选择 dual 会显示 ` +
          "2 个自动评审席（Provider/适配器可选），不会自动创建 human/import 席位。",
      }
    );

    const basics = el(
      "div",
      { class: "setup-form-grid" },
      assuranceField,
      setupTextField(
        "setup-root-principal",
        "Root principal",
        draft.root_principal,
        (value) => {
          draft.root_principal = value;
        },
        { hint: "例如 human:acme；root 私钥只在离线 ceremony 中使用。" }
      ),
      setupTextField(
        "setup-harness-sha",
        "Change Harness 发行提交 SHA（审计版本）",
        draft.harness_sha,
        (value) => {
          draft.harness_sha = value;
        },
        {
          attrs: { inputmode: "text", maxlength: "40" },
          hint:
            "填写已审计的 Change Harness 发行提交，不是目标仓库 HEAD。" +
            "40 位小写十六进制；用于固定 base-ref caller 的 workflow 版本。" +
            "示例：470e1acde88d98d232dc057356bd5a8f6381e967",
        }
      ),
      setupTextField("setup-profile", "验证 profile", draft.profile, (value) => {
        draft.profile = value;
      }),
      setupTextField("setup-base-ref", "base-ref 检查名", draft.base_ref_check, (value) => {
        draft.base_ref_check = value;
      }, {
        attrs: { readonly: "readonly", "aria-readonly": "true" },
        hint: "当前版本固定为 base-ref；修改检查名需要后续 root/规则变更。",
      }),
      setupTextField("setup-test-command", "测试命令", draft.test_command, (value) => {
        draft.test_command = value;
      }),
      setupTextField(
        "setup-required-checks",
        "必需检查（用逗号分隔）",
        draft.required_checks.join(", "),
        (value) => {
          draft.required_checks = value
            .split(",")
            .map((item) => item.trim())
            .filter(Boolean);
        },
        {
          hintId: "setup-checks-hint",
          hint: "必须包含 change-harness/verdict 和 change-harness/root-approval。",
        }
      )
    );

    const reviewerGrid = el(
      "div",
      {
        class: `setup-seat-grid${assurance === "dual" ? " is-dual" : ""}`,
        dataset: { assurance },
      },
      ...assuranceMeta.seats.map((seat, index) => {
        const reviewer = draft.reviewers[index];
        return el(
          "fieldset",
          {
            class: "setup-seat",
            dataset: { assurance, seat: seat.seat },
          },
          el("legend", { text: `${seat.label} · ${seat.seat}` }),
          assurance === "dual"
            ? el("p", {
                class: "muted small setup-seat-note",
                text: `${seat.roleLabel}：自动评审席（仅 command / http-json；不会自动创建 human 或 import 席位）。`,
              })
            : null,
          el(
            "label",
            { class: "field setup-field", attrs: { for: `setup-reviewer-${index}-seat` } },
            el("span", { text: "席位" }),
            el("input", {
              id: `setup-reviewer-${index}-seat`,
              class: "input",
              type: "text",
              value: seat.seat,
              readonly: "readonly",
              attrs: { "aria-readonly": "true" },
            })
          ),
          reviewerProviderField("setup-reviewer", index, reviewer, document),
          reviewerRunnerLocationField("setup-reviewer", index, reviewer, document),
          ...SETUP_REVIEWER_FIELDS.map(([key, label]) =>
            setupTextField(
              `setup-reviewer-${index}-${key}`,
              label,
              reviewer[key],
              (value) => {
                reviewer[key] = value;
                markReviewerProviderCustom(reviewer, "setup-reviewer", index);
              },
              { required: SETUP_REVIEWER_REQUIRED_FIELDS.has(key) }
            )
          ),
          setupSelectField(
            `setup-reviewer-${index}-execution`,
            "执行方式",
            reviewer.execution,
            assuranceMeta.executionOptions,
            (value) => {
              reviewer.execution = value;
              markReviewerProviderCustom(reviewer, "setup-reviewer", index);
            },
            { required: false }
          ),
          setupSelectField(
            `setup-reviewer-${index}-signing`,
            "签名方式",
            reviewer.signing,
            assuranceMeta.signingOptions,
            (value) => {
              reviewer.signing = value;
              markReviewerProviderCustom(reviewer, "setup-reviewer", index);
            },
            { required: false }
          )
        );
      })
    );

    const forceBox = el("input", {
      id: "setup-force",
      type: "checkbox",
      checked: draft.force ? "checked" : null,
      attrs: { "aria-required": "false" },
      onchange: (event) => {
        draft.force = event.target.checked;
        forceWarning.hidden = !draft.force;
      },
    });
    forceBox.dataset.setupDescribedby = "";
    const confirmBox = el("input", {
      id: "setup-confirm",
      type: "checkbox",
      required: "required",
      checked: draft.confirmed ? "checked" : null,
      attrs: { "aria-required": "true" },
      onchange: (event) => {
        draft.confirmed = event.target.checked;
      },
    });
    confirmBox.dataset.setupDescribedby = "";
    const submit = el("button", {
      id: "setup-preview",
      class: "btn btn-primary",
      type: "submit",
      text: "预览候选文件",
    });

    const form = el(
      "form",
      {
        class: "setup-form",
        id: "setup-plan-form",
        novalidate: "novalidate",
        attrs: { "aria-describedby": "setup-form-security" },
        onsubmit: (event) => {
          event.preventDefault();
          previewSetup(repoId, repoFullName, submit);
        },
      },
      releaseGateNotice(),
      el("p", {
        id: "setup-form-security",
        class: "muted small setup-form-security",
        text:
          "只提交非敏感计划：不要输入私钥、App 私钥、令牌或密码。根 ceremony、App 安装与 ruleset 应用仍由操作员在终端完成。",
      }),
      el(
        "p",
        { class: "muted small setup-required-note" },
        "带 ",
        el("span", { class: "required-indicator", attrs: { "aria-hidden": "true" }, text: "*" }),
        " 的字段为必填；覆盖（force）为可选。",
      ),
      el(
        "p",
        { class: "muted small setup-shared-branch" },
        "保护分支沿用上方第 1 步的“保护分支（base branch）”：",
        el("code", { id: "setup-branch-shared-value", text: normalizedDraftBranch(draft) }),
        "。本表单不再提供第二个分支输入。"
      ),
      error,
      basics,
      assurance === "dual"
        ? el(
            "div",
            { class: "setup-c0-blocked reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : el("p", { class: "muted small setup-c0-note", text: "C0 仍需要 3 个独立评审席与 root（3-of-3）；R2 最低 2 席，但这不代表 R2 或仓库保护已就绪。" }),
      el("h3", {
        class: "setup-form-subhead",
        text:
          assurance === "dual"
            ? "2 个自动评审席（Provider 可选）"
            : "3 个评审席（默认 triple）",
      }),
      el(
        "p",
        { class: "muted small setup-terms" },
        "每个席位必须独立填写供应商、模型族、框架和上下文；所选 assurance 的评审席之间这四项必须互不相同，缺少任一字段时预览会失败。",
        el("button", {
          class: "link",
          type: "button",
          text: "查看术语",
          onclick: () => navigate("#/help"),
        })
      ),
      reviewerGrid,
      el(
        "div",
        { class: "setup-form-checks" },
        el(
          "label",
          {
            class: "setup-check",
            attrs: { for: "setup-force" },
            dataset: { setupFieldWrap: "setup-force" },
          },
          forceBox,
          el(
            "span",
            {},
            el(
              "strong",
              {},
              "允许覆盖已有候选文件（force）",
              el("span", { class: "optional-indicator", text: "可选" })
            ),
            el("small", { text: "覆盖会替换已有候选文件；预览与写入都使用这个选择。" })
          )
        ),
        forceWarning,
        el(
          "label",
          {
            class: "setup-check",
            attrs: { for: "setup-confirm" },
            dataset: { setupFieldWrap: "setup-confirm" },
          },
          confirmBox,
          el(
            "span",
            {},
            el(
              "strong",
              {},
              "我已核对以上非敏感配置，并理解预览不会写入。",
              setupRequiredMarker(true)
            ),
            el("small", { text: "确认后才能生成预览令牌；写入还需要在预览中再次确认。" }),
            setupFieldErrorNode("setup-confirm-error")
          )
        )
      ),
      el(
        "div",
        { class: "setup-form-actions" },
        submit,
        el("span", {
          class: "muted small",
          text: "预览只调用后端 build_setup 校验，不写入任何文件。",
        })
      )
    );

    const candidateDetails = el(
      "details",
      {
        id: "setup-candidate-advanced",
        class: "setup-candidate-advanced",
        open: state.setupCandidateOpen ? "open" : null,
        ontoggle: (event) => {
          state.setupCandidateOpen = Boolean(event.currentTarget.open);
        },
      },
      el("summary", { text: "高级：展开可选的接入候选文件表单" }),
      form
    );
    return el(
      "section",
      {
        class: "section panel setup-form-panel",
        attrs: { "aria-labelledby": "setup-form-title" },
      },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: "可选候选生成" }),
          el("h2", { id: "setup-form-title", text: "可选：生成接入候选文件" }),
          el("p", {
            text:
              "默认折叠，避免正常接入流程出现元数据、哈希或内部字段；" +
              "只有需要生成策略、评审计划和 SETUP.md 候选文件时才展开。保护分支沿用上方步骤 1 的同一个输入。",
          })
        ),
        badge("可选", "skip")
      ),
      candidateDetails
    );
  }

  async function previewSetup(repoId, repoFullName, button) {
    const draft = state.setupDraft;
    if (!draft) return;
    syncDefaultBranchField();
    clearSetupValidationErrors();
    showSetupFormError("");
    const errors = setupValidationErrors(draft);
    if (errors.length) {
      showSetupValidationSummary(errors);
      applySetupValidationErrors(errors);
      focusFirstSetupError(errors);
      return;
    }
    const plan = setupPlanFromDraft(repoFullName, draft);
    const force = Boolean(draft.force);
    if (button) {
      button.disabled = true;
      button.textContent = "正在预览…";
    }
    try {
      const document = await apiRequest(`/api/v1/repos/${repoId}/actions/setup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: true, force, plan }),
      });
      const token = document && typeof document.preview_token === "string" ? document.preview_token : "";
      if (!token) {
        showSetupFormError("预览失败：没有收到确认令牌，未写入任何文件。请重新预览。");
        return;
      }
      state.setupPreview = {
        repoId,
        token,
        plan,
        force,
        expiresAt: document.preview_expires_at,
      };
      openSetupPreviewDrawer(document, repoId, plan, token, force);
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览接入计划");
        return;
      }
      showSetupFormError(setupErrorText(error, "preview"));
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = "预览候选文件";
      }
    }
  }

  async function applySetupWrite(repoId, token, plan, force, button) {
    const preview = state.setupPreview;
    if (
      !preview ||
      preview.repoId !== repoId ||
      preview.token !== token ||
      preview.force !== force ||
      JSON.stringify(preview.plan) !== JSON.stringify(plan)
    ) {
      state.setupPreview = null;
      closeDrawer();
      toast("预览已失效：确认令牌与当前计划不匹配，未写入任何文件。请重新预览。");
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = "正在写入…";
    }
    try {
      const written = await apiRequest(`/api/v1/repos/${repoId}/actions/setup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: false,
          force,
          plan,
          preview_token: token,
        }),
      });
      state.setupPreview = null;
      state.setupWriteResults[repoId] = {
        files: Array.isArray(written?.files) ? written.files : array(written?.written),
        plan,
        writtenAt: new Date().toISOString(),
      };
      if (state.setupDraft) {
        state.setupDraft.confirmed = false;
        state.setupDraft.force = false;
      }
      closeDrawer();
      toast("接入候选文件已写入；未执行 root、App 或 ruleset 动作。");
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        state.setupPreview = null;
        closeDrawer();
        setFatalFromError(error, "无法写入接入候选文件");
        return;
      }
      const message = setupErrorText(error, "write");
      state.setupPreview = null;
      closeDrawer();
      showSetupFormError(message);
      toast(message);
    }
  }

  function openSetupPreviewDrawer(document, repoId, plan, token, force) {
    const files = array(document.would_write);
    const policy = document.policy || {};
    const reviewers = document.reviewers || {};
    const seats = array(reviewers.seats);
    const external = array(document.external_actions);
    const warnings = array(policy.warnings);
    const assurance = normalizeReviewerAssurance(
      reviewers.assurance || document.assurance || plan.assurance || "triple"
    );
    const assuranceMeta = reviewerAssuranceMeta(assurance);
    const policyRows = [
      ["assurance / 席位数", `${assurance} · ${seats.length || assuranceMeta.seats.length} 席`],
      ["验证 profile", policy.profile],
      ["风险上限", policy.risk_ceiling],
      ["未知路径默认风险", policy.default_risk || "C0"],
      ["C0 路径", array(policy.c0).length ? `${array(policy.c0).length} 条` : null],
      ["C0 状态", assurance === "dual" ? "受阻（C0 需要 3-of-3 + root）" : "需要 3-of-3 + root"],
      ["策略提示", warnings.length ? `${warnings.length} 条；候选写入后在 SETUP.md 查看` : "无"],
    ];
    const fileSection = files.length
      ? el(
          "div",
          { class: "setup-file-list" },
          ...files.map((file) => el("p", { class: "small" }, el("code", { text: file })))
        )
      : el("p", { text: "没有需要写入的候选文件。" });
    const reviewerSections = seats.length
      ? seats.map((seat) => {
          const seatLabel = reviewerSeatLabel(seat.seat, assurance);
          const executionOptions =
            assurance === "dual"
              ? SETUP_AUTOMATED_EXECUTION_OPTIONS
              : SETUP_EXECUTION_OPTIONS;
          const signingOptions =
            assurance === "dual"
              ? SETUP_AUTOMATED_SIGNING_OPTIONS
              : SETUP_SIGNING_OPTIONS;
          return el(
            "article",
            { class: "setup-preview-seat" },
            el("h3", { text: `${seatLabel} · ${seat.seat}` }),
            kv([
              ["负责人", seat.owner],
              ["Agent", seat.agent],
              ["Principal", seat.principal],
              ["供应商", seat.vendor],
              ["模型族", seat.model_family],
              ["框架", seat.framework],
              ["上下文", seat.context],
              ["执行方式", setupOptionLabel(executionOptions, seat.execution)],
              ["签名方式", setupOptionLabel(signingOptions, seat.signing)],
            ]),
            el("p", {
              class: "muted small",
              text:
                "Reviewer 密钥会在步骤 2“Reviewer 部署与席位”页面预览时自动生成并同步；" +
                "本预览只写入评审计划，不接收私钥或 API key 值。后续测试命令：",
            }),
            ...setupHandoffCommands(seat).map((command) => commandBlock(command))
          );
        })
      : [el("p", { text: "没有读取到评审席摘要。" })];
    const externalSection = external.length
      ? el(
          "ul",
          { class: "steps" },
          ...external.map((action) =>
            el(
              "li",
              {},
              el(
                "div",
                {},
                el("strong", { text: "操作员" }),
                el("span", { text: setupExternalActionLabel(action) })
              )
            )
          )
        )
      : el("p", { text: "没有外部动作。" });
    const confirm = el("button", {
      class: "btn btn-primary",
      type: "button",
      text: force ? "确认覆盖并写入" : "确认写入",
      onclick: () => applySetupWrite(repoId, token, plan, force, confirm),
    });

    openDrawer("预览接入计划", [
      force
        ? notice(
            "启用覆盖（force）",
            "此写入会替换已有候选文件。只有确认这些文件可以覆盖时才继续。",
            "danger"
          )
        : null,
      assurance === "dual"
        ? el(
            "div",
            { class: "reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : null,
      notice(
        "候选写入不代表 R2 或保护已完成",
        "此预览写入的是候选/评审计划文件；不会执行 root、App、ruleset 或保护启用，策略中的 R2 上限不代表 R2 已就绪。",
        "info"
      ),
      drawerSection("将写入的候选文件", fileSection),
      drawerSection("策略摘要", kv(policyRows)),
      drawerSection(
        assurance === "dual"
          ? "2 个自动评审席（Provider 可选）"
          : "3 个评审席（默认 triple）",
        ...reviewerSections
      ),
      drawerSection("外部动作（不会在本页执行）", externalSection),
      drawerSection(
        "确认写入",
        el("div", {
          class: "small",
          text:
            `确认令牌只对本次预览的计划、仓库和 force 选择有效，截止 ${formatTime(document.preview_expires_at)}。` +
            "本页不会接收或提交私钥、App 私钥、令牌或密码；root ceremony、App 安装和 ruleset 应用仍需操作员完成。",
        }),
        confirm
      ),
    ]);
  }

  function setupWriteResultPanel(repoId, document) {
    const result = state.setupWriteResults[repoId];
    if (!result) return null;
    const files = array(result.files);
    const scaffoldPending = array(document?.would_write).length > 0;
    return el(
      "section",
      {
        class: "section panel setup-success-panel",
        attrs: { "aria-labelledby": "setup-success-title" },
      },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: "候选已写入" }),
          el("h2", { id: "setup-success-title", text: "候选文件已写入，保护尚未生效" }),
          el("p", {
            text:
              "写入的是候选文件；root、Reviewer 密钥、App 与 ruleset 仍需按 SETUP.md 与步骤 2 完成；保护尚未生效。",
          })
        ),
        badge("待完成外部动作", "warn")
      ),
      files.length
        ? el(
            "div",
            { class: "setup-file-list" },
            ...files.map((file) => el("p", { class: "small" }, el("code", { text: file })))
          )
        : null,
      el("h3", { class: "setup-form-subhead", text: "下一步" }),
      el(
        "ol",
        { class: "steps setup-next-actions" },
        el(
          "li",
          {},
          el(
            "div",
            {},
            el("strong", { text: "审阅并开 PR（评审交接）" }),
            el("span", {
              text: "先审阅候选文件，再提交到分支并开 PR；评审人在步骤 2 的 Reviewer 部署与席位页面确认计划，reviewer 密钥自动生成并同步，不需要在终端执行 reviewer setup/add。",
            }),
            commandBlock("git status --short")
          )
        ),
        el(
          "li",
          {},
          el(
            "div",
            {},
            el("strong", { text: "阅读 SETUP.md 交接清单" }),
            el("span", { text: "SETUP.md 列出剩余的外部动作和命令；不要复制任何私钥。" }),
            commandBlock("sed -n '1,160p' SETUP.md")
          )
        ),
        el(
          "li",
          {},
          el(
            "div",
            {},
            el("strong", { text: scaffoldPending ? "继续生成接入配置" : "接入配置已生成" }),
            el("span", {
              text: scaffoldPending
                ? "第 1 步仍有接入配置文件待生成；这与上面的候选文件不同。"
                : "第 1 步接入配置已生成；请按上方重新检查确认状态。",
            }),
            scaffoldPending
              ? el("button", {
                  class: "btn btn-ghost btn-small mt",
                  type: "button",
                  text: "预览并生成接入配置",
                  onclick: () => previewScaffold(repoId),
                })
              : null
          )
        ),
        el(
          "li",
          {},
          el(
            "div",
            {},
            el("strong", { text: "完成外部动作后重新检查" }),
            el("span", {
              text: "root ceremony、App 安装和 ruleset 应用完成后，重新读取状态；本页不会执行这些动作。",
            }),
            el("button", {
              class: "btn btn-ghost btn-small mt",
              type: "button",
              text: "重新检查状态",
              onclick: () => refreshCurrent(),
            }),
            el("button", {
              class: "link mt",
              type: "button",
              text: "查看帮助与术语",
              onclick: () => navigate("#/help"),
            })
          )
        )
      )
    );
  }

  function setupVerificationDocument(document) {
    const detection = state.setupDetection;
    if (detection && detection.schema === DETECTION_SCHEMA) return detection;
    if (document && (document.verification || document.runner)) return document;
    return null;
  }

  const IDENTITY_STATUS_LABELS = {
    missing: "未创建，未安装/未验证",
    template: "模板占位，未安装/未验证",
    registered: "已登记，未验证",
    consent_pending: "等待 GitHub 授权",
    created: "已创建，等待安装点击",
    installed: "已安装，未验证权限",
    verified: "已验证",
    error: "身份创建失败",
  };

  const IDENTITY_CAPABILITY_LABELS = {
    publish_verdict: "发布裁决",
    merge: "合并",
    write_contents: "写内容",
    read_contents: "读内容",
    read_changes: "读变更",
    read_metadata: "读元数据",
  };

  const IDENTITY_LEVEL_LABELS = {
    none: "无",
    read: "只读",
    write: "写",
  };

  function identityStatusLabel(card) {
    const status = String(card?.status || "missing");
    if (status === "template") return "模板占位，未安装/未验证";
    return IDENTITY_STATUS_LABELS[status] || "未验证";
  }

  function identityStatusTone(card) {
    const status = String(card?.status || "missing");
    if (status === "verified") return "ok";
    if (status === "error") return "fail";
    if (status === "installed") return "warn";
    if (status === "created" || status === "consent_pending") return "info";
    if (status === "registered") return "warn";
    return "skip";
  }

  function identityBlockerText(value) {
    const textValue = String(value || "");
    if (/installation requires a human click/i.test(textValue)) {
      return "GitHub 没有安装 API，需要你在浏览器点击 Install 完成安装。";
    }
    if (/permission verification requires an injected signer/i.test(textValue)) {
      return "尚未完成权限验证：需要注入 signer / installation-token inspector；当前不会声称已验证。";
    }
    if (/consent state/i.test(textValue)) {
      return "授权已失效：本地控制台可能重启过，或超过 1 小时。请关闭旧 GitHub 页面，点击“创建准入身份”重新开始；过程中不要重启控制台。";
    }
    if (/root\/apps\.yaml metadata could not be recorded/i.test(textValue)) {
      return "root/apps.yaml 未能自动记录非 secret 元数据；请检查文件权限后重试。";
    }
    return textValue;
  }

  function identityStatusExplanation(card) {
    const status = String(card?.status || "missing");
    const map = {
      missing: "还没有这个身份的记录；请从主操作开始创建。",
      template: "root/apps.yaml 仍含模板占位（REPLACE_WITH_* / 0），不会当作已安装 App。",
      registered: "本地 root/apps.yaml 有非占位登记，但没有通过身份创建回调验证；不会声称已安装或已验证。",
      consent_pending: "已生成一次性 GitHub Manifest 授权地址；请在 GitHub 页面点击创建 App。",
      created: "GitHub App 已创建；私钥等凭据只写入本地 SecretStore 引用。GitHub 没有安装 API，仍需点击 Install。",
      installed: "安装回调已收到；权限尚未验证（未注入 signer/installation-token inspector），不会显示“已验证”。",
      verified: "创建、安装与权限验证均已通过。",
      error: "身份流程未完成；请先处理下方阻塞原因，再重新创建。",
    };
    return map[status] || "身份状态未知。";
  }

  function identityPermissionText(card) {
    const grants = array(card?.permissions);
    if (!grants.length) return "由角色配置固定，不在页面内填写权限。";
    return grants
      .map(
        (grant) =>
          `${IDENTITY_CAPABILITY_LABELS[grant.capability] || grant.capability}：${
            IDENTITY_LEVEL_LABELS[grant.level] || grant.level
          }`
      )
      .join(" · ");
  }

  function identityErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    const raw = error instanceof Error ? error.message : String(error || "");
    if (code === "ui.identity.secret_material") {
      return "身份请求被拒绝：浏览器不会提交私钥、令牌或密码。";
    }
    if (code === "ui.identity.unsupported_host") {
      return "未检测到受支持的托管平台 remote（GitHub、GitLab 或 Gerrit）。";
    }
    if (code === "ui.identity.invalid_role") {
      return "身份角色无效，请刷新页面后重试。";
    }
    if (code === "ui.identity.state_invalid") {
      return "身份回调状态无效、已过期或已使用；请重新创建身份。";
    }
    if (code === "ui.identity.begin_failed") {
      return `无法开始身份创建：${raw || "请检查仓库 remote 配置。"}`;
    }
    return raw || "无法开始身份创建，请稍后重试。";
  }

  function identitySecretHint(name) {
    const text = String(name || "");
    if (text.endsWith("_APP_ID")) return "GitHub App 设置页的 App ID（数字）";
    if (text.endsWith("_INSTALLATION_ID")) return "安装后 URL 中的 Installation ID（数字）";
    if (text.endsWith("_PRIVATE_KEY")) return "GitHub 生成的 .pem 私钥文件内容";
    if (text.endsWith("_EVIDENCE_KEY") || text.endsWith("_EVIDENCE_PASSWORD")) {
      return "后续 root/证据签名步骤生成，不是 GitHub App 私钥";
    }
    if (text.endsWith("_PERMIT_KEY") || text.endsWith("_PERMIT_PASSWORD")) {
      return "后续 permit 签名步骤生成，不是 GitHub App 私钥";
    }
    return "admission environment secret";
  }

  function identityPrimaryButton(action, repoId, role, variant = "primary") {
    if (!action) return null;
    const className = `btn ${variant === "primary" ? "btn-primary" : "btn-ghost"}`;
    if (action.kind === "begin") {
      return el("button", {
        class: className,
        type: "button",
        id: `identity-${role}-create`,
        text: action.label || (role === "adjudicator" ? "创建准入身份" : "创建合并身份"),
        onclick: (event) => beginIdentity(repoId, action.role || role, event.currentTarget, action.label),
      });
    }
    if (action.kind === "external") {
      return el("a", {
        class: className,
        href: action.url,
        target: "_blank",
        rel: "noopener noreferrer",
        text: action.label || "打开外部页面",
      });
    }
    if (action.kind === "anchor") {
      return el("button", {
        class: className,
        type: "button",
        text: action.label || "继续下一步",
        onclick: () => focusIdentityCard(action.target),
      });
    }
    if (action.kind === "docs") {
      return el("a", {
        class: className,
        href: action.url,
        target: "_blank",
        rel: "noreferrer",
        text: action.label || "打开文档",
      });
    }
    return null;
  }

  function focusIdentityCard(targetId) {
    if (!targetId) return;
    const node = document.getElementById(targetId);
    if (!node) return;
    node.scrollIntoView({ block: "start", behavior: "smooth" });
    const heading = node.querySelector("h3");
    if (heading) {
      heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
    }
  }

  async function beginIdentity(repoId, role, button, label) {
    const original = label || (role === "adjudicator" ? "创建准入身份" : "创建合并身份");
    if (button) {
      button.disabled = true;
      button.textContent = "正在准备 GitHub 授权…";
    }
    const authTab = window.open("about:blank", "_blank");
    try {
      const beginDocument = await apiRequest(`/api/v1/repos/${repoId}/identity/begin`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role }),
      });
      const url =
        beginDocument && typeof beginDocument.consent_url === "string"
          ? beginDocument.consent_url
          : "";
      if (!url) {
        if (authTab) authTab.close();
        toast("身份创建未返回授权地址；请查看阻塞原因。");
        if (button && button.isConnected) {
          button.disabled = false;
          button.textContent = original;
        }
        await refreshCurrent();
        return;
      }
      if (!authTab) {
        toast("浏览器阻止了新标签页；请允许弹出窗口后重试。");
        if (button && button.isConnected) {
          button.disabled = false;
          button.textContent = original;
        }
        return;
      }
      const manifest =
        beginDocument &&
        typeof beginDocument.manifest === "object" &&
        beginDocument.manifest
          ? beginDocument.manifest
          : null;
      const manifestAction =
        beginDocument && typeof beginDocument.manifest_action === "string"
          ? beginDocument.manifest_action
          : "";
      if (manifest && manifestAction) {
        try {
          const tabDoc = authTab.document;
          tabDoc.open();
          tabDoc.write("<!doctype html><html><body></body></html>");
          tabDoc.close();
          const form = tabDoc.createElement("form");
          form.method = "POST";
          form.action = manifestAction;
          form.style.display = "none";
          const input = tabDoc.createElement("input");
          input.type = "hidden";
          input.name = "manifest";
          input.value = JSON.stringify(manifest);
          form.appendChild(input);
          tabDoc.body.appendChild(form);
          form.submit();
        } catch (_) {
          authTab.opener = null;
          authTab.location.href = url;
        }
        authTab.opener = null;
      } else {
        authTab.opener = null;
        authTab.location.href = url;
      }
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    } catch (error) {
      if (authTab) authTab.close();
      if (isAuthError(error)) {
        setFatalFromError(error, "无法开始身份创建");
        return;
      }
      toast(identityErrorText(error));
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  async function reconcileIdentity(repoId, role, button) {
    const original = button ? button.textContent : "我已安装，检查安装状态";
    if (button) {
      button.disabled = true;
      button.textContent = "正在检查 GitHub 安装状态…";
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/identity/reconcile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role }),
      });
      toast("已检查 GitHub 安装状态。");
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法检查 GitHub 安装状态");
        return;
      }
      toast(identityErrorText(error));
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  function identityCardShell({
    id,
    index,
    title,
    purpose,
    card,
    done,
    children,
    action,
    actionVariant,
    statusLabel,
    statusTone,
  }) {
    const statusText = statusLabel || (card ? identityStatusLabel(card) : done ? "已完成" : "");
    const tone = statusTone || (card ? identityStatusTone(card) : "skip");
    return el(
      "li",
      {
        class: `identity-card${done ? " is-done" : ""}`,
        id,
        dataset: { identityCard: id, status: card?.status || "done" },
        attrs: { "aria-labelledby": `${id}-title` },
      },
      el(
        "div",
        { class: "identity-card-head" },
        el("span", {
          class: "identity-step-index",
          attrs: { "aria-hidden": "true" },
          text: String(index),
        }),
        el(
          "div",
          { class: "identity-card-heading" },
          el("h3", { id: `${id}-title`, text: title }),
          el("p", { class: "identity-purpose", text: purpose })
        ),
        statusText ? badge(statusText, tone) : null
      ),
      action
        ? el(
            "div",
            { class: "identity-card-actions" },
            identityPrimaryButton(action, card?.repoId, card?.role, actionVariant)
          )
        : null,
      ...children
    );
  }

  function identityAppCard(card, index, repoId, hostContext) {
    const role = String(card.role || "app");
    const normalized = { ...card, repoId };
    const blockers = array(card.blockers).filter(
      (item) =>
        hostContext !== "unknown" ||
        !/remote|托管平台|git remote/i.test(identityBlockerText(item))
    );
    const refs = Array.isArray(card.secret_refs)
      ? card.secret_refs
      : Object.entries(card.secret_refs || {}).map(([purpose, reference]) => ({
          purpose,
          ...(reference || {}),
        }));
    const placeholderFields = array(card.placeholder_fields);
    const metadataRows = [];
    if (card.slug) metadataRows.push(["App slug", card.slug]);
    if (card.app_id) metadataRows.push(["App ID", card.app_id]);
    if (card.installation_id) metadataRows.push(["Installation ID", card.installation_id]);
    const guidance = card.guidance && typeof card.guidance === "object" ? card.guidance : null;
    const secretNames = array(card.secret_handoff?.names);
    const host = String(card.host || "unknown");
    const children = [];
    children.push(
      el("p", { class: "identity-status-line", text: identityStatusExplanation(card) })
    );
    if (card.status === "template") {
      children.push(
        notice(
          "模板占位，未安装/未验证",
          `root/apps.yaml 中的字段仍是占位：${
            placeholderFields.length ? placeholderFields.join("、") : "REPLACE_WITH_*"
          }。占位值永远不会被当作已安装 App 或已验证身份。`,
          "warn"
        )
      );
    }
    const githubGuide =
      card.github_guide && typeof card.github_guide === "object"
        ? card.github_guide
        : null;
    if (
      githubGuide &&
      !["installed", "verified"].includes(String(card.status || ""))
    ) {
      children.push(
        el(
          "div",
          { class: "identity-github-guide" },
          el("strong", { text: "下一步：按顺序在 GitHub 页面完成" }),
          el(
            "ol",
            {},
            ...array(githubGuide.steps).map((step) => el("li", { text: step }))
          )
        )
      );
    }
    if (blockers.length) {
      children.push(
        el(
          "div",
          { class: "identity-blockers", attrs: { role: "note" } },
          el("strong", { text: "阻塞原因" }),
          el(
            "ul",
            {},
            ...blockers.map((item) => el("li", { text: identityBlockerText(item) }))
          )
        )
      );
    }
    if (
      host === "github" &&
      ["created", "installed"].includes(String(card.status || ""))
    ) {
      children.push(
        el(
          "div",
          { class: "identity-card-actions identity-reconcile-actions" },
          el("button", {
            class: "btn btn-ghost btn-small",
            type: "button",
            text: "我已安装，检查安装状态",
            onclick: (event) =>
              reconcileIdentity(repoId, role, event.currentTarget),
          })
        )
      );
    }
    if (guidance) {
      const isGitlabPreflight = guidance.kind === "gitlab_contract_only";
      const providerPreflight =
        (guidance.kind === "gerrit_manual_preflight" || isGitlabPreflight) &&
        repoId
          ? (() => {
              const providerName = isGitlabPreflight ? "GitLab" : "Gerrit";
              const output = el("p", {
                class: "muted small",
                attrs: { role: "status" },
                text: "尚未运行只读预检。",
              });
              const button = el(
                "button",
                {
                  type: "button",
                  class: "btn btn-ghost identity-provider-preflight-button",
                  onclick: async () => {
                    button.disabled = true;
                    output.textContent = `正在只读探测 ${providerName}…`;
                    try {
                      const endpoint = isGitlabPreflight
                        ? "gitlab-preflight"
                        : "gerrit-preflight";
                      const document = await apiRequest(
                        `/api/v1/repos/${repoId}/${endpoint}`
                      );
                      const capabilities = document.capabilities || {};
                      const blockers = array(capabilities.blockers);
                      const warnings = array(capabilities.warnings);
                      const surface =
                        capabilities.recommended_surface || "none";
                      if (document.ok) {
                        output.textContent =
                          `只读预检完成：${surface}` +
                          (warnings.length ? `；提示：${warnings.join("；")}` : "");
                      } else {
                        const errorText =
                          document.error?.message ||
                          blockers.join("；") ||
                          "预检发现阻塞项";
                        output.textContent = `只读预检未通过：${errorText}`;
                      }
                    } catch (_error) {
                      output.textContent = `只读预检失败；请检查本地配置、凭据环境变量与网络。`;
                    } finally {
                      button.disabled = false;
                    }
                  },
                },
                `运行只读 ${providerName} 预检`
              );
              return el(
                "div",
                { class: "identity-provider-preflight" },
                button,
                output
              );
            })()
          : null;
      children.push(
        el(
          "div",
          { class: `identity-guidance guidance-${guidance.kind || "info"}` },
          el("h4", { text: guidance.title || "平台身份指南" }),
          el(
            "ol",
            {},
            ...array(guidance.steps).map((step) => el("li", { text: step }))
          ),
          array(guidance.limitations).length
            ? el(
                "div",
                { class: "identity-guidance-limits" },
                el("strong", { text: "平台限制" }),
                el(
                  "ul",
                  {},
                  ...array(guidance.limitations).map((item) =>
                    el("li", { text: item })
                  )
                )
              )
            : null,
          providerPreflight
        )
      );
    }
    if (metadataRows.length) {
      children.push(
        el(
          "div",
          { class: "identity-meta" },
          el("span", { class: "identity-meta-label", text: "非 secret 元数据" }),
          kv(metadataRows)
        )
      );
    } else if (host === "github" && card.status !== "consent_pending") {
      children.push(
        el("p", {
          class: "muted small",
          text: "尚未从回调收到非 secret 元数据；App ID 与 slug 只在 GitHub 创建回调后自动记录。",
        })
      );
    }
    children.push(
      el("p", {
        class: "identity-permissions",
        text: `固定角色权限（只读）：${identityPermissionText(card)}`,
      })
    );
    if (host === "github") {
      children.push(
        el(
          "details",
          { class: "identity-handoff" },
          el("summary", { text: "高级：本地凭据引用（无需填写）" }),
          el("strong", { text: "私钥与 admission 环境 secret 交接" }),
          el("p", {
            class: "small",
            text:
              "私钥只在 GitHub 创建/回调时写入本地 SecretStore 引用，绝不进入浏览器、页面响应或 root/apps.yaml。浏览器不会要求你粘贴私钥。",
          }),
          secretNames.length
            ? el(
                "div",
                { class: "identity-secret-list" },
                el("p", {
                  class: "small",
                  text: "两个 App 都安装完成后，在下方“admission 环境”卡片中预览并同步凭据；不需要在这里手填 secret，也不要粘贴私钥。",
                }),
                ...secretNames.map((name) =>
                  el(
                    "div",
                    { class: "identity-secret-row" },
                    el("code", { class: "identity-secret-name", text: name }),
                    el("span", { class: "muted small", text: identitySecretHint(name) })
                  )
                )
              )
            : null,
          refs.length
            ? el(
                "div",
                { class: "identity-secret-refs" },
                el("strong", { text: "本地 SecretStore 引用（仅引用，不含值）" }),
                kv(
                  refs.map((ref) => [
                    String(ref.purpose || "secret"),
                    `${ref.backend || "local"} · ${ref.name || "reference"}`,
                  ])
                )
              )
            : el("p", {
                class: "muted small",
                text: "完成 GitHub 创建回调后，这里只显示本地 SecretStore 引用，不显示任何密钥值。",
              })
        )
      );
    }
    const done = card.status === "verified";
    const actionVariant =
      card.next_action && ["begin", "external"].includes(card.next_action.kind)
        ? "primary"
        : "ghost";
    return identityCardShell({
      id: `identity-app-${role}`,
      index,
      title: card.title || (role === "adjudicator" ? "Adjudicator App" : "Merger App"),
      purpose: card.purpose || "",
      card: normalized,
      done,
      children,
      action: card.next_action,
      actionVariant,
    });
  }

  const ENVIRONMENT_APP_SECRET_PATTERN = /(_APP_ID|_INSTALLATION_ID|_APP_PRIVATE_KEY)$/;
  const ENVIRONMENT_SIGNING_SECRET_PATTERN = /_(EVIDENCE|PERMIT)_(KEY|PASSWORD)$/;

  function environmentSyncCodeText(code) {
    const key = String(code || "").replace(/^ui\./, "");
    const labels = {
      "environment.secret_material": "请求被拒绝：浏览器不会提交私钥、令牌或密码。",
      "environment.invalid": "环境同步请求无效；未写入任何内容。",
      "environment.invalid_preview": "环境同步请求格式无效；未写入任何内容。",
      "environment.branch_mismatch": "部署分支必须与受保护分支一致；本页不提供第二个分支输入。",
      "environment.preview_required": "需要先预览并取得确认令牌，再确认同步。",
      "environment.preview_invalid": "预览已过期或计划已变化；请重新预览后再确认。",
      "environment.preview_stale": "预览已过期或计划已变化；请重新预览后再确认。",
      "environment.not_authenticated": "未检测到已登录的本机 GitHub CLI；请先在终端运行 gh auth login。本页不会要求粘贴令牌。",
      "environment.transport_failed": "本机 GitHub CLI 命令失败；未确认写入任何内容。",
      "environment.repository_invalid": "当前仓库路径或仓库标识无效，无法同步 admission 环境。",
      "environment.repository_not_found": "本机 GitHub CLI 无法读取当前仓库；请确认已登录且有访问权限。",
      "environment.repository_mismatch": "当前仓库、git remote 与本机 GitHub CLI 可读仓库不一致。",
      "environment.identity_missing": "尚未完成两个 App 身份创建/安装，或 root/apps.yaml 缺失。",
      "environment.identity_placeholder": "root/apps.yaml 仍包含模板占位；请先完成两个身份创建与安装。",
      "environment.identity_mismatch": "本地身份记录与 root/apps.yaml 不一致；请重新检查身份。",
      "environment.missing_secret": "缺少必需的 App 环境密钥；确认前不会写入任何内容。",
      "environment.unsupported_host": "仅 GitHub 仓库支持 admission 环境 secret 同步。",
      "environment.name_mismatch": "环境名固定为 admission；请修正 change-harness.yaml。",
      "environment.config_invalid": "change-harness.yaml 无法加载或配置无效。",
      "environment.secret_mapping_invalid": "secret 映射无效；不会写入任何内容。",
      "environment.verification_failed": "GitHub 未确认环境或密钥写入结果；请重新检查。",
      "environment.state_failed": "无法保存本地同步审计记录。",
      "environment.failed": "环境同步失败；未确认写入任何内容。",
    };
    return labels[key] || "";
  }

  function environmentSyncErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    return environmentSyncCodeText(code) || "环境同步失败，未确认写入任何内容；请重试。";
  }

  function environmentSyncAuthFailure(error) {
    const key = String((error && error.code) || "").replace(/^ui\./, "");
    return new Set([
      "environment.not_authenticated",
      "environment.repository_not_found",
      "environment.repository_mismatch",
      "environment.repository_invalid",
    ]).has(key);
  }

  function environmentSyncMeta(sync) {
    const lastSyncState = sync?.last_sync && typeof sync.last_sync === "object"
      ? sync.last_sync.status
      : "";
    const syncState = String(
      (sync && (sync.state || sync.status || lastSyncState)) || "unknown"
    );
    const table = {
      unavailable: { label: "不可同步", tone: "skip" },
      unknown: { label: "状态未知", tone: "skip" },
      blocked: { label: "同步受阻", tone: "fail" },
      missing_secrets: { label: "缺少必需 App 密钥", tone: "warn" },
      ready: { label: "本地可用，待同步", tone: "info" },
      synced: { label: "已同步", tone: "info" },
      partial: { label: "部分同步", tone: "warn" },
    };
    return table[syncState] || { label: "状态未知", tone: "skip" };
  }

  function environmentSyncAuthState(repoId, sync) {
    if (!sync || sync.available !== true) {
      return {
        label: "仅 GitHub 支持",
        tone: "skip",
        detail: "admission 环境同步仅在 GitHub 仓库可用。",
      };
    }
    const stored = state.environmentSyncAuth[repoId] || null;
    if (stored && stored.status === "available") {
      return {
        label: "可用",
        tone: "ok",
        detail: "本机 GitHub CLI 预览检查成功；浏览器不会读取或显示令牌。",
      };
    }
    if (stored && stored.status === "unavailable") {
      return {
        label: "不可用",
        tone: "fail",
        detail: stored.detail || "未检测到已登录的本机 GitHub CLI；请先在终端运行 gh auth login。",
      };
    }
    return {
      label: "预览时检查",
      tone: "skip",
      detail: "需要本机 GitHub CLI 已登录且可访问该仓库；点击预览后由后端检查，页面不会要求粘贴令牌。",
    };
  }

  function updateEnvironmentSyncAuthNode(repoId) {
    const node = $("environment-sync-auth");
    if (!node) return;
    const stored = state.environmentSyncAuth[repoId] || null;
    if (!stored) return;
    const available = stored.status === "available";
    clear(node);
    append(node, [
      el("span", { class: "muted small", text: "本机 GitHub CLI 认证" }),
      badge(available ? "可用" : "不可用", available ? "ok" : "fail"),
      el("span", {
        class: "muted small",
        text: stored.detail || (available ? "本机 GitHub CLI 预览检查成功。" : "未检测到已登录的本机 GitHub CLI。"),
      }),
    ]);
  }

  function environmentSecretReasonText(reason) {
    const value = String(reason || "");
    if (!value) return "缺失或不可用";
    if (/placeholder/i.test(value)) return "仍是占位值；不会写入或伪造";
    if (/private-key reference/i.test(value)) return "缺少本地私钥引用";
    if (/secret store is not readable/i.test(value)) return "本地 SecretStore 不可读";
    if (/could not be read/i.test(value)) return "无法从本地 SecretStore 读取";
    if (/missing from the local secret store/i.test(value)) return "本地 SecretStore 中缺失";
    if (/secret reference/i.test(value)) return "未配置本地 secret 引用";
    if (/identity/i.test(value)) return "身份元数据无效或仍是占位";
    return "缺失或不可用";
  }

  function environmentSecretSourceText(source) {
    const value = String(source || "");
    if (value === "local-secret-store") return "本地 SecretStore";
    if (value === "missing") return "未配置";
    if (value === "root/apps.yaml") return "root/apps.yaml";
    return "本地";
  }

  function environmentSyncBlockerTexts(sync) {
    if (!sync || typeof sync !== "object") {
      return ["无法读取 admission 环境同步状态；请重试。"];
    }
    if (sync.available !== true) {
      return ["仅 GitHub 仓库支持 admission 环境 secret 同步。"];
    }
    const messages = [];
    const codeText = environmentSyncCodeText(sync.error_code);
    if (codeText) messages.push(codeText);
    const requiredMissing = array(sync.required_missing_secret_names).filter(
      (name) => typeof name === "string" && name
    );
    if (!codeText && requiredMissing.length) {
      messages.push(`缺少必需的 App 环境密钥：${requiredMissing.join("、")}。`);
    }
    if (!messages.length && array(sync.blockers).length) {
      messages.push("当前无法同步 admission 环境；请先完成身份与环境配置。");
    }
    return [...new Set(messages)];
  }

  function environmentSyncSecretRows(sync) {
    if (!sync || sync.available !== true) return [];
    const lastSyncState = sync?.last_sync && typeof sync.last_sync === "object"
      ? sync.last_sync.status
      : "";
    const syncState = String(sync.state || sync.status || lastSyncState || "unknown");
    if (["blocked", "unavailable", "unknown"].includes(syncState)) return [];
    const mapping = array(sync?.secret_mapping).filter(
      (item) => item && typeof item === "object" && typeof item.name === "string"
    );
    const names = mapping.length
      ? mapping.map((item) => item.name)
      : array(sync?.secret_names).filter((name) => typeof name === "string");
    const availableNames = new Set(
      array(sync?.available_secret_names).filter((name) => typeof name === "string")
    );
    const missingNames = new Set(
      array(sync?.missing_secret_names).filter((name) => typeof name === "string")
    );
    const lastSync = sync?.last_sync && typeof sync.last_sync === "object" ? sync.last_sync : null;
    const lastStatus = String((lastSync && lastSync.status) || "");
    const isSyncedState = ["synced", "partial"].includes(String(sync?.state || sync?.status || ""));
    const written = new Set(
      array(lastSync?.written_secret_names).filter((name) => typeof name === "string")
    );
    return names.map((name) => {
      const entry = mapping.find((item) => item.name === name) || null;
      const available =
        entry && typeof entry.available === "boolean"
          ? entry.available
          : availableNames.has(name) && !missingNames.has(name);
      const missing = !available || missingNames.has(name);
      const source = entry ? environmentSecretSourceText(entry.source) : "本地";
      const reason = entry ? environmentSecretReasonText(entry.reason) : "缺失或不可用";
      let status = "available";
      let label = "可用";
      let tone = "skip";
      let detail = `来源：${source}`;
      if (missing && ENVIRONMENT_SIGNING_SECRET_PATTERN.test(name)) {
        status = "deferred";
        label = "待后续签名步骤";
        tone = "skip";
        detail = "由 Root / 签名步骤生成并托管，当前不需要用户填写。";
      } else if (missing) {
        status = "missing";
        label = "缺失";
        tone = "warn";
        detail = `来源：${source} · 原因：${reason}`;
      } else if (isSyncedState && written.has(name)) {
        status = "synced";
        label = "已同步";
        tone = "info";
        detail = `来源：${source} · 最近一次同步已写入`;
      }
      return {
        name,
        status,
        label,
        tone,
        detail,
        hint: identitySecretHint(name),
        lastStatus: lastStatus || "unknown",
      };
    });
  }

  function environmentActionText(action) {
    const labels = {
      create: "创建 admission 环境",
      update: "更新 admission 环境设置",
      unchanged: "环境设置保持不变",
    };
    return labels[String(action || "")] || "状态未知";
  }

  function branchPolicyActionText(action) {
    const labels = {
      update: "更新部署分支策略",
      unchanged: "部署分支策略保持不变",
    };
    return labels[String(action || "")] || "状态未知";
  }

  function environmentSyncPreviewDrawer(repoId, document) {
    const mapping = array(document.secret_mapping).filter(
      (item) => item && typeof item === "object" && typeof item.name === "string"
    );
    const entryByName = new Map(mapping.map((item) => [item.name, item]));
    const available = array(document.available_secrets).filter((name) => typeof name === "string");
    const missing = array(document.missing_secrets).filter((name) => typeof name === "string");
    const policies = document.branch_policies && typeof document.branch_policies === "object"
      ? document.branch_policies
      : {};
    const add = array(policies.add).filter((name) => typeof name === "string");
    const remove = array(policies.remove).filter((item) => item !== null && item !== undefined);
    const missingRequired = missing.filter((name) => ENVIRONMENT_APP_SECRET_PATTERN.test(name));
    const signingMissing = missing.filter((name) => ENVIRONMENT_SIGNING_SECRET_PATTERN.test(name));
    const canConfirm = document.can_confirm === true && missingRequired.length === 0;
    const missingReasons = missingRequired.map((name) => {
      const entry = entryByName.get(name);
      return `${name}：${environmentSecretReasonText(entry ? entry.reason : "")}`;
    });
    const blockerTexts = [];
    if (missingRequired.length) {
      blockerTexts.push(`缺少必需的 App 环境密钥：${missingRequired.join("、")}。`);
    }
    if (!canConfirm && !blockerTexts.length) {
      blockerTexts.push("同步前置条件未满足；确认按钮已禁用，不会写入任何内容。");
    }
    const token = typeof document.preview_token === "string" ? document.preview_token : "";
    const confirm = el("button", {
      id: "environment-sync-confirm",
      class: "btn btn-primary",
      type: "button",
      text: "确认同步 admission 环境与 App 凭据",
      disabled: canConfirm ? null : "disabled",
      attrs: { "aria-disabled": canConfirm ? "false" : "true" },
      onclick: canConfirm
        ? () => confirmEnvironmentSync(repoId, token, confirm)
        : null,
    });
    openDrawer("预览 admission 环境与 App 凭据同步", [
      notice(
        "预览只读，确认后才会写入",
        "确认会写入 admission 环境与当前本地可用的映射 secret；浏览器不会看到或提交 secret 值，也不会声称 verified、protected 或 R2 已启用。",
        "warn"
      ),
      drawerSection(
        "同步计划",
        kv([
          ["仓库", el("code", { text: String(document.repository || "未解析") })],
          ["环境", el("code", { text: String(document.environment || "admission") })],
          ["部署分支", el("code", { text: String(document.deployment_branch || "未读取") })],
          ["环境动作", environmentActionText(document.environment_action)],
          ["分支策略动作", branchPolicyActionText(policies.action)],
          [
            "分支策略",
            `当前 ${array(policies.current).length} 条 · 新增 ${add.length} 条 · 移除 ${remove.length} 条`,
          ],
          ["App 凭据", `${available.filter((name) => ENVIRONMENT_APP_SECRET_PATTERN.test(name)).length} 个可同步（只涉及名称，不显示值）`],
          ["签名密钥", signingMissing.length ? `${signingMissing.length} 个待后续 Root/签名步骤生成，不会编造或手填` : "已准备"],
        ])
      ),
      drawerSection(
        "将写入的 App 凭据",
        available.length
          ? el(
              "details",
              { class: "identity-sync-details" },
              el("summary", { text: `查看 ${available.length} 个 App 凭据名称` }),
              el(
                "div",
                { class: "identity-secret-list environment-sync-preview-secrets" },
                ...available.map((name) =>
                  el("span", { class: "identity-secret-name", text: name })
                )
              )
            )
          : el("p", { class: "muted small", text: "无可用 App 凭据；不会编造或写入空值。" })
      ),
      drawerSection(
        "签名密钥",
        el("p", {
          class: "small muted",
          text: signingMissing.length
            ? `${signingMissing.length} 个签名密钥将在后续 Root / 签名阶段生成并托管；本步骤不需要用户填写，也不会编造缺失值。`
            : "签名密钥已准备；本步骤不需要用户填写或显示 secret 值。",
        })
      ),
      missingRequired.length
        ? drawerSection(
            "仍缺少的 App 凭据",
            el(
              "ul",
              { class: "environment-sync-missing-list" },
              ...missingReasons.map((line) => el("li", { class: "small", text: line }))
            )
          )
        : null,
      blockerTexts.length
        ? notice(
            "确认前仍有阻塞",
            blockerTexts.join(" "),
            "danger"
          )
        : null,
      drawerSection(
        "确认同步",
        el("p", {
          class: "small",
          text: `确认令牌只对本次预览的仓库、分支与计划有效，截止 ${formatTime(document.preview_expires_at)}。页面不会显示或接收令牌值，也不会声称分支保护或 R2 已启用。`,
        }),
        confirm
      ),
    ]);
  }

  function preserveIdentityStepRoute(repoId) {
    try {
      history.replaceState(null, "", `#/r/${repoId}/setup?step=identity`);
    } catch {
      return;
    }
  }

  async function previewEnvironmentSync(repoId, button) {
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在预览…";
    }
    try {
      const document = await apiRequest(`/api/v1/repos/${repoId}/identity/environment/sync`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: true }),
      });
      state.environmentSyncAuth[repoId] = {
        status: "available",
        detail: "本机 GitHub CLI 预览检查成功；浏览器不会读取或显示令牌。",
      };
      delete state.environmentSyncErrors[repoId];
      updateEnvironmentSyncAuthNode(repoId);
      if (!document || typeof document.preview_token !== "string" || !document.preview_token) {
        const message = "预览未返回确认令牌；未写入任何内容，请重试。";
        state.environmentSyncErrors[repoId] = message;
        toast(message);
        preserveIdentityStepRoute(repoId);
      await refreshCurrent();
        return;
      }
      environmentSyncPreviewDrawer(repoId, document);
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览环境同步");
        return;
      }
      const message = environmentSyncErrorText(error);
      state.environmentSyncErrors[repoId] = message;
      if (environmentSyncAuthFailure(error)) {
        state.environmentSyncAuth[repoId] = { status: "unavailable", detail: message };
        updateEnvironmentSyncAuthNode(repoId);
      }
      toast(message);
      preserveIdentityStepRoute(repoId);
      await refreshCurrent();
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = original;
      }
    }
  }

  async function confirmEnvironmentSync(repoId, token, button) {
    if (typeof token !== "string" || !token) {
      const message = "需要先预览并取得确认令牌，再确认同步。";
      state.environmentSyncErrors[repoId] = message;
      closeDrawer();
      toast(message);
      preserveIdentityStepRoute(repoId);
      await refreshCurrent();
      return;
    }
    if (button) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "正在同步…";
    }
    try {
      const document = await apiRequest(`/api/v1/repos/${repoId}/identity/environment/sync`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: false, preview_token: token }),
      });
      state.environmentSyncAuth[repoId] = {
        status: "available",
        detail: "本机 GitHub CLI 预览与同步检查成功；浏览器不会读取或显示令牌。",
      };
      delete state.environmentSyncErrors[repoId];
      updateEnvironmentSyncAuthNode(repoId);
      closeDrawer();
      if (document && document.status === "partial") {
        toast(
          "admission 环境与 App 凭据已同步；签名密钥待后续 Root / 签名步骤生成，不会编造，保护尚未验证。"
        );
      } else {
        toast("admission 环境与映射 secret 已同步；保护尚未验证，请重新检查保护状态。");
      }
      preserveIdentityStepRoute(repoId);
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        closeDrawer();
        setFatalFromError(error, "无法确认环境同步");
        return;
      }
      const message = environmentSyncErrorText(error);
      state.environmentSyncErrors[repoId] = message;
      if (environmentSyncAuthFailure(error)) {
        state.environmentSyncAuth[repoId] = { status: "unavailable", detail: message };
        updateEnvironmentSyncAuthNode(repoId);
      }
      closeDrawer();
      toast(message);
      preserveIdentityStepRoute(repoId);
      await refreshCurrent();
    }
  }

  function environmentSyncPanel(environment, index, repoId) {
    const env = environment || {};
    const sync = env.sync && typeof env.sync === "object" ? env.sync : {};
    const lastSyncForState = sync.last_sync && typeof sync.last_sync === "object" ? sync.last_sync : null;
    const syncState = String(sync.state || sync.status || (lastSyncForState && lastSyncForState.status) || "unknown");
    const meta = environmentSyncMeta({ ...sync, state: syncState });
    const auth = environmentSyncAuthState(repoId, sync);
    const blockers = environmentSyncBlockerTexts(sync);
    const rows = environmentSyncSecretRows(sync);
    const appAvailableCount = rows.filter(
      (item) =>
        ENVIRONMENT_APP_SECRET_PATTERN.test(item.name) &&
        ["available", "synced"].includes(item.status)
    ).length;
    const signingPendingCount = rows.filter(
      (item) =>
        ENVIRONMENT_SIGNING_SECRET_PATTERN.test(item.name) &&
        ["missing", "deferred"].includes(item.status)
    ).length;
    const lastSync = sync.last_sync && typeof sync.last_sync === "object" ? sync.last_sync : null;
    const lastStatusLabel = environmentSyncMeta({ state: lastSync ? lastSync.status : "" }).label;
    const lastSyncSucceeded =
      lastSync && ["partial", "synced"].includes(String(lastSync.status || ""));
    const errorMessage =
      repoId && !lastSyncSucceeded ? state.environmentSyncErrors[repoId] || "" : "";
    const canPreview = sync.available === true && sync.can_preview === true;
    const previewButton = el("button", {
      id: "environment-sync-preview",
      class: "btn btn-ghost btn-small",
      type: "button",
      text: "预览环境同步",
      disabled: canPreview ? null : "disabled",
      attrs: { "aria-disabled": canPreview ? "false" : "true" },
      onclick: canPreview ? () => previewEnvironmentSync(repoId, previewButton) : null,
    });
    const children = [
      el(
        "div",
        { class: "identity-sync-head" },
        el("h4", { id: `environment-sync-title-${index}`, text: "admission 环境密钥同步" }),
        badge(meta.label, meta.tone)
      ),
      el("p", {
        class: "identity-status-line",
        text:
          sync.available === true && rows.length
            ? `${["partial", "synced"].includes(syncState) ? "admission 环境已同步，" : ""}App 凭据 ${appAvailableCount}/6 已准备；签名密钥${
                signingPendingCount
                  ? ` ${signingPendingCount} 项待 Root / 签名阶段生成`
                  : "已准备"
              }。浏览器不接收或显示 secret 值。`
            : sync.available === true
              ? "尚无法读取映射 secret 状态；请先处理上方阻塞项。浏览器不接收或显示 secret 值。"
              : "仅 GitHub 仓库可显示 admission 环境映射 secret 状态；浏览器不接收或显示 secret 值。",
      }),
      el(
        "div",
        { class: "identity-sync-auth", id: "environment-sync-auth" },
        el("span", { class: "muted small", text: "本机 GitHub CLI 认证" }),
        badge(auth.label, auth.tone),
        el("span", { class: "muted small", text: auth.detail })
      ),
    ];
    if (lastSync) {
      children.push(
        el("p", {
          class: "small muted",
          text: `最近同步：${formatTime(lastSync.recorded_at)} · ${lastStatusLabel} · 不声称受保护或已验证`,
        })
      );
    }
    if (errorMessage) {
      children.push(
        el(
          "div",
          { class: "notice notice-danger", attrs: { role: "alert" } },
          el("strong", { text: "环境同步操作未完成" }),
          el("div", { text: errorMessage })
        )
      );
    }
    for (const message of blockers) {
      children.push(notice("同步前需要处理", message, "warn"));
    }
    if (rows.length) {
      children.push(
        el(
          "details",
          { class: "identity-sync-details" },
          el("summary", { text: "高级：查看凭据检查详情（无需填写）" }),
          el(
            "ul",
            { class: "identity-sync-secret-list" },
            ...rows.map((item) =>
              el(
                "li",
                {
                  class: "identity-sync-secret",
                  dataset: { secretName: item.name, secretStatus: item.status },
                },
                el(
                  "div",
                  { class: "identity-sync-secret-head" },
                  el("code", { class: "identity-secret-name", text: item.name }),
                  badge(item.label, item.tone)
                ),
                el("span", { class: "muted small", text: item.hint }),
                el("span", { class: "muted small", text: item.detail })
              )
            )
          )
        )
      );
    }
    children.push(
      el("p", {
        class: "small muted",
        text: "同步只写入 admission 环境与当前本地可用的映射 secret，不会编造缺失值，也不会声称分支保护、verified 或 R2 已启用；完成后仍需重新检查保护状态。",
      }),
      el(
        "div",
        { class: "identity-card-actions identity-sync-actions" },
        previewButton
      ),
      el("p", {
        class: "muted small",
        text: "先预览再确认；确认令牌只保存在本次页面交互中，不会显示或写入页面文本。",
      })
    );
    return el(
      "div",
      {
        class: "identity-sync-panel",
        id: `environment-sync-${index}`,
        attrs: { "aria-labelledby": `environment-sync-title-${index}` },
        dataset: { environmentSyncState: syncState },
      },
      ...children
    );
  }

  function identityEnvironmentCard(environment, index, repoId = "") {
    const env = environment || {};
    const status = String(env.status || "unverified");
    const statusLabel =
      status === "verified" ? "已验证" : status === "blocked" ? "检查失败" : "未验证";
    const tone = status === "verified" ? "ok" : status === "blocked" ? "fail" : "warn";
    const checklist = array(env.checklist);
    const secretNames = array(env.secret_names);
    const children = [
      el("p", {
        class: "identity-status-line",
        text:
          status === "verified"
            ? "保护快照中的 admission environment 检查通过；这只说明快照记录了通过结果。"
            : "尚未在保护快照中验证 admission environment；配置完成后再重新检查保护状态。本地不会声称已受保护。",
      }),
      el(
        "ul",
        { class: "identity-checklist" },
        ...checklist.map((item) =>
          el(
            "li",
            {},
            el("strong", { text: item.label || item.id }),
            el("span", {
              class: "muted small",
              text: env.verified ? "在保护快照中已检查" : "需要在 GitHub 手动确认",
            })
          )
        )
      ),
    ];
    if (status === "blocked" && env.check_detail) {
      children.push(notice("环境检查未通过", String(env.check_detail), "danger"));
    }
    children.push(environmentSyncPanel(env, index, repoId));
    if (secretNames.length) {
      children.push(
        el(
          "details",
          { class: "identity-secrets-details" },
          el("summary", { text: `查看 ${secretNames.length} 个 admission environment secret 名称` }),
          el(
            "div",
            { class: "identity-secret-list" },
            ...secretNames.map((name) =>
              el(
                "div",
                { class: "identity-secret-row" },
                el("code", { class: "identity-secret-name", text: name }),
                el("span", { class: "muted small", text: identitySecretHint(name) })
              )
            )
          )
        )
      );
    }
    children.push(
      el("p", {
        class: "small muted",
        text: "环境名固定为 admission，Deployment branch 只允许 main，管理员不能绕过；secret 值只在后端本机 SecretStore 与 GitHub 之间处理，浏览器不接收或显示 secret 值。",
      })
    );
    const done = status === "verified";
    return identityCardShell({
      id: "identity-environment",
      index,
      title: "admission 环境",
      purpose: "限制保护分支和凭据使用范围；可在本页预览并确认同步 admission 环境与映射 secret，本页只检查状态，不声称保护已生效。",
      card: { status: status === "verified" ? "verified" : "unverified", role: "environment" },
      done,
      statusLabel: done ? "已完成" : statusLabel,
      statusTone: done ? "ok" : tone,
      children,
      action: env.next_action,
      actionVariant: "ghost",
    });
  }

  function reviewerTestFeedback(seat) {
    const state = String(seat?.state || "identity_pending");
    if (state === "identity_pending") {
      return "待 reviewer 密钥：预览时会自动生成并同步；已有密钥会自动复用，无需手动替换。";
    }
    if (state === "test_pending") {
      return "公钥已注册，尚待离线测试；测试通过且 root 离线签名前不会进入 ready。";
    }
    if (state === "test_failed") {
      return "测试失败：请修正评审 wiring 后重新测试。";
    }
    if (state === "registry_pending") {
      return "测试通过；仍待 root 离线签名 registry 候选。";
    }
    if (state === "canary_pending") {
      return "root 已签名；仍待 live canary 测试。";
    }
    if (state === "canary_failed") {
      return "canary 失败：请修正 live reviewer 后重新测试。";
    }
    if (state === "blocked") {
      return array(seat?.errors).join("；") || "受阻：请解决公钥或独立性错误。";
    }
    if (state === "ready") {
      return "该席位已通过身份、测试与 canary 检查。";
    }
    return "等待状态检查。";
  }

  function reviewerWriteFeedbackNode(result) {
    if (!result) return null;
    const files = array(result.files);
    const missing = array(result.missing);
    const keys = array(result.keyIds);
    const keyText = keys.length
      ? keys
          .map((item) => `${item.seat}${item.agent ? ` (${item.agent})` : ""}: ${item.key_id}`)
          .join("；")
      : "none";
    const statusValue =
      result.status && result.status.overall_state
        ? reviewerStateLabel(result.status.overall_state)
        : "待重新检查";
    return el(
      "div",
      { class: "reviewer-write-feedback", attrs: { "aria-live": "polite" } },
      notice(
        "评审计划与 Reviewer 密钥已写入，保护尚未生效",
        `已写入：${files.length ? files.join("、") : "无"}。` +
          `已登记 Reviewer 密钥：${keyText}。` +
          (missing.length
            ? `仍缺少公钥：${missing.join("、")}。`
            : "所有计划席位均已提供公钥。") +
          `当前状态：${statusValue}；仍需每个席位测试与 root 离线签名，页面不会创建 root/App 或启用保护。`,
        missing.length ? "warn" : "info"
      )
    );
  }

  function showReviewerFormError(message) {
    const node = $("reviewer-form-error");
    if (!node) return;
    node.textContent = message || "";
    node.hidden = !message;
  }

  function showReviewerValidationSummary(errors) {
    const node = $("reviewer-form-error");
    if (!node) return;
    const list = el(
      "ul",
      { class: "setup-error-list" },
      ...errors.map((error) => {
        const control = setupFieldControl(error.id);
        return el(
          "li",
          {},
          control
            ? el("button", {
                class: "link",
                type: "button",
                text: error.message,
                onclick: () => {
                  openAncestorDetails(control);
                  try {
                    control.scrollIntoView({ block: "center", behavior: "smooth" });
                  } catch {
                    control.scrollIntoView();
                  }
                  control.focus({ preventScroll: true });
                },
              })
            : el("span", { text: error.message })
        );
      })
    );
    node.replaceChildren(
      el("strong", { text: `请修正以下 ${errors.length} 个问题：` }),
      list
    );
    node.hidden = false;
  }

  function updateReviewerKeyStatusDom(seatIndex, keyStatusText) {
    const keyNode = document.getElementById(
      `reviewer-register-${seatIndex}-key-status`
    );
    if (keyNode) keyNode.textContent = keyStatusText;
    const syncNode = document.getElementById(
      `reviewer-register-${seatIndex}-keygen-status`
    );
    if (syncNode) syncNode.textContent = REVIEWER_KEY_SYNC_STATUS;
  }

  async function ensureReviewerKeyForPreview(repoId, reviewer, seatIndex, setupDocument) {
    if (!reviewer) return;
    if (String(reviewer.public_key || "").trim()) {
      if (reviewer.public_key_keygen_status) {
        updateReviewerKeyStatusDom(seatIndex, "reviewer 密钥已生成（待预览写入）");
      }
      return;
    }
    const statusSeats = array(
      setupDocument?.identity?.reviewers?.seats || setupDocument?.reviewers?.seats
    );
    const statusSeat =
      statusSeats.find((item) => item && item.seat === reviewer.seat) || {};
    const existingKey = Boolean(
      statusSeat.key_present || statusSeat.public_key_state === "present"
    );
    if (existingKey) {
      reviewer.public_key_keygen_status = "reused";
      reviewer.public_key_error = "";
      updateReviewerKeyStatusDom(seatIndex, "已有 reviewer 密钥（自动复用）");
      return;
    }
    const runner = normalizeReviewerRunnerForProvider(
      reviewer.provider,
      reviewer.runner_location
    );
    if (runner === "remote") {
      reviewer.public_key_keygen_status = "remote";
      updateReviewerKeyStatusDom(seatIndex, "远端 runner 自动生成并同步 reviewer 密钥");
      return;
    }
    const result = await apiRequest(
      `/api/v1/repos/${repoId}/actions/reviewer-keygen`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seat: reviewer.seat, replace: false }),
      }
    );
    const publicKey =
      result && typeof result.public_key === "string" ? result.public_key : "";
    const problem = reviewerPublicKeyError(publicKey);
    if (!publicKey || problem) {
      const failure = new Error(problem || "generated reviewer public key is empty");
      failure.code = "ui.reviewer.keygen_failed";
      throw failure;
    }
    reviewer.public_key = publicKey;
    reviewer.public_key_error = "";
    reviewer.public_key_source = "keygen";
    reviewer.public_key_keygen_status = String(result.status || "generated");
    reviewer.public_key_keygen_replace = false;
    state.reviewerPreview = null;
    updateReviewerKeyStatusDom(seatIndex, "reviewer 密钥已生成（待预览写入）");
  }

  function providerCredentialErrorText(error) {
    const code = error && error.code ? String(error.code) : "";
    if (code === "ui.provider_credentials.store_unavailable") {
      return "无法保存 provider API key：本机凭据存储不可用，已停止预览，未写入任何内容。";
    }
    if (code === "ui.provider_credentials.invalid") {
      return "无法保存 provider API key：凭据格式无效，已停止预览，未写入任何内容。";
    }
    if (code === "ui.provider_credentials.unsupported") {
      return "无法保存 provider API key：当前 provider 不支持本机凭据存储，已停止预览，未写入任何内容。";
    }
    return "无法保存 provider API key：本机凭据保存失败，已停止预览，未写入任何内容。";
  }

  async function ensureProviderCredentials(repoId, draft) {
    const seats = array(draft?.seats);
    for (let seatIndex = 0; seatIndex < seats.length; seatIndex += 1) {
      const reviewer = seats[seatIndex];
      const credential = reviewerCredentialPreset(reviewer?.provider);
      if (!credential) continue;
      const preset = reviewerProviderPreset(reviewer.provider);
      const provider = preset ? preset.id : String(reviewer.provider || "");
      const apiKey = String(reviewer.api_key || "").trim();
      if (!apiKey) {
        const failure = new Error(`需要填写 ${credential.label}。`);
        failure.code = "ui.provider_credentials.invalid";
        failure.isProviderCredential = true;
        throw failure;
      }
      if (
        reviewer.credential_stored &&
        reviewer.credential_stored_provider === provider
      ) {
        syncReviewerCredentialStatus("reviewer-register", seatIndex, reviewer);
        continue;
      }
      try {
        const result = await apiRequest(
          `/api/v1/repos/${repoId}/actions/providers/credentials`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ provider, api_key: apiKey }),
          }
        );
        if (!result || result.stored !== true) {
          const failure = new Error("provider credential store did not confirm storage");
          failure.code = "ui.provider_credentials.failed";
          throw failure;
        }
        reviewer.credential_stored = true;
        reviewer.credential_stored_provider = provider;
        reviewer.credential_status = "stored";
        syncReviewerCredentialStatus("reviewer-register", seatIndex, reviewer);
      } catch (error) {
        if (isAuthError(error)) throw error;
        const failure = new Error(providerCredentialErrorText(error));
        failure.code =
          error && error.code
            ? String(error.code)
            : "ui.provider_credentials.failed";
        failure.isProviderCredential = true;
        throw failure;
      }
    }
  }

  async function previewReviewerRegistration(repoId, button, setupDocument = null) {
    const draft = state.reviewerDraft;
    if (!draft) return;
    clearSetupValidationErrors();
    showReviewerFormError("");
    const errors = reviewerRegistrationErrors(draft);
    if (errors.length) {
      showReviewerValidationSummary(errors);
      applySetupValidationErrors(errors);
      focusFirstSetupError(errors);
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = "正在保存 provider 凭据…";
    }
    try {
      await ensureProviderCredentials(repoId, draft);
      if (button) button.textContent = "正在生成并同步 reviewer 密钥…";
      for (let seatIndex = 0; seatIndex < draft.seats.length; seatIndex += 1) {
        const reviewer = draft.seats[seatIndex];
        try {
          await ensureReviewerKeyForPreview(
            repoId,
            reviewer,
            seatIndex,
            setupDocument
          );
        } catch (error) {
          if (error && error.code === "ui.reviewer.key_exists") {
            reviewer.public_key_keygen_status = "reused";
            reviewer.public_key_error = "";
            updateReviewerKeyStatusDom(seatIndex, "已有 reviewer 密钥（自动复用）");
            continue;
          }
          throw error;
        }
      }
      const plan = reviewerRegistrationPlan(draft);
      const publicKeys = reviewerPublicKeysPayload(draft);
      const force = Boolean(draft.force);
      if (button) button.textContent = "正在预览…";
      const document = await apiRequest(`/api/v1/repos/${repoId}/actions/reviewers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: true,
          force,
          plan,
          public_keys: publicKeys,
        }),
      });
      const token =
        document && typeof document.preview_token === "string"
          ? document.preview_token
          : "";
      if (!token) {
        showReviewerFormError(
          "预览失败：没有收到确认令牌，未写入任何文件。请重新预览。"
        );
        return;
      }
      state.reviewerPreview = {
        repoId,
        token,
        plan,
        publicKeys,
        force,
        expiresAt: document.preview_expires_at,
      };
      openReviewerPreviewDrawer(
        document,
        repoId,
        plan,
        publicKeys,
        token,
        force
      );
    } catch (error) {
      if (isAuthError(error)) {
        setFatalFromError(error, "无法预览 Reviewer 注册");
        return;
      }
      if (error && error.isProviderCredential) {
        showReviewerFormError(String(error.message || providerCredentialErrorText(error)));
        return;
      }
      const code = error && error.code ? String(error.code) : "";
      const message = /^ui\.reviewer\.(keygen|key_|secret_material|invalid_replace)/.test(
        code
      )
        ? reviewerKeygenErrorText(error)
        : reviewerErrorText(error, "preview");
      showReviewerFormError(message);
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = "下一步：预览并继续";
      }
    }
  }

  async function applyReviewerWrite(repoId, token, plan, publicKeys, force, button) {
    const preview = state.reviewerPreview;
    if (
      !preview ||
      preview.repoId !== repoId ||
      preview.token !== token ||
      preview.force !== force ||
      JSON.stringify(preview.plan) !== JSON.stringify(plan) ||
      JSON.stringify(preview.publicKeys) !== JSON.stringify(publicKeys)
    ) {
      state.reviewerPreview = null;
      closeDrawer();
      toast("预览已失效：确认令牌与当前评审计划/公钥不匹配，未写入任何文件。请重新预览。");
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = "正在写入…";
    }
    try {
      if (state.reviewerDraft) {
        await ensureProviderCredentials(repoId, state.reviewerDraft);
      }
      if (button) {
        button.disabled = true;
        button.textContent = "正在写入…";
      }
      const written = await apiRequest(`/api/v1/repos/${repoId}/actions/reviewers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: false,
          force,
          plan,
          public_keys: publicKeys,
          preview_token: token,
        }),
      });
      state.reviewerPreview = null;
      state.reviewerWriteResults[repoId] = {
        files: array(written?.written),
        keyIds: array(written?.public_keys),
        missing: array(written?.missing_public_keys),
        assurance: written?.assurance,
        reviewerCount: written?.reviewer_count,
        status: written?.status,
        writtenAt: new Date().toISOString(),
      };
      state.reviewerDraft = null;
      state.reviewerDraftRepoId = null;
      closeDrawer();
      toast("评审计划与公钥已写入；尚未完成测试与 root 签名，保护尚未生效。");
      try {
        history.replaceState(
          null,
          "",
          `#/r/${repoId}/setup?step=identity`
        );
      } catch {
        /* ignore */
      }
      await refreshCurrent();
    } catch (error) {
      if (isAuthError(error)) {
        state.reviewerPreview = null;
        closeDrawer();
        setFatalFromError(error, "无法写入 Reviewer 计划/公钥");
        return;
      }
      const message =
        error && error.isProviderCredential
          ? String(error.message || providerCredentialErrorText(error))
          : reviewerErrorText(error, "write");
      state.reviewerPreview = null;
      closeDrawer();
      showReviewerFormError(message);
      toast(message);
    }
  }

  function openReviewerPreviewDrawer(document, repoId, plan, publicKeys, token, force) {
    const assurance = normalizeReviewerAssurance(
      document.assurance || plan.assurance || "triple"
    );
    const seats = array(document.seats);
    const providedKeys = array(document.public_keys);
    const missing = array(document.missing_public_keys);
    const c0 = document.c0 || {};
    const status = document.status || {};
    const statusSeats = array(status.seats);
    const files = array(document.would_write);
    const fileSection = files.length
      ? el(
          "div",
          { class: "setup-file-list" },
          ...files.map((file) => el("p", { class: "small" }, el("code", { text: file })))
        )
      : el("p", { text: "没有需要写入的文件。" });
    const executionOptions =
      assurance === "dual"
        ? SETUP_AUTOMATED_EXECUTION_OPTIONS
        : SETUP_EXECUTION_OPTIONS;
    const signingOptions =
      assurance === "dual"
        ? SETUP_AUTOMATED_SIGNING_OPTIONS
        : SETUP_SIGNING_OPTIONS;
    const draftSeatsBySeat = new Map(
      array(state.reviewerDraft?.seats).map((reviewer) => [reviewer.seat, reviewer])
    );
    const seatSections = seats.length
      ? seats.map((seat) => {
          const seatLabel = reviewerSeatLabel(seat.seat, assurance);
          const key = providedKeys.find((item) => item.seat === seat.seat);
          const statusSeat = statusSeats.find((item) => item.seat === seat.seat);
          const draftSeat = draftSeatsBySeat.get(seat.seat) || {};
          const providerId = draftSeat.provider || "custom";
          const runner = normalizeReviewerRunnerForProvider(
            providerId,
            draftSeat.runner_location
          );
          const nextAction =
            statusSeat && typeof statusSeat.next_action === "string"
              ? statusSeat.next_action
              : "";
          const showTestCommand =
            nextAction &&
            !/ch reviewer (?:add|setup)/i.test(nextAction) &&
            /ch reviewer test/i.test(nextAction);
          return el(
            "article",
            { class: "setup-preview-seat reviewer-preview-seat", dataset: { seat: seat.seat } },
            el("h3", { text: `${seatLabel} · ${seat.seat}` }),
            kv([
              ["Provider", reviewerProviderSummaryLabel(providerId)],
              ["Runner", reviewerRunnerLabel(runner)],
              [
                "Reviewer 密钥",
                key
                  ? `自动生成并同步（key_id ${key.key_id}）`
                  : "仅写入评审计划，待自动生成或复用",
              ],
              ["凭据状态", reviewerCredentialStatusText(draftSeat) || "无需 API key"],
              ["当前状态", reviewerStateLabel(statusSeat?.state)],
            ]),
            showTestCommand ? commandBlock(nextAction) : null
          );
        })
      : [el("p", { text: "没有读取到评审席摘要。" })];
    const confirm = el("button", {
      id: "reviewer-confirm-write",
      class: "btn btn-primary",
      type: "button",
      text: force ? "确认覆盖并写入 Reviewer 计划与公钥" : "确认写入 Reviewer 计划与公钥",
      onclick: () =>
        applyReviewerWrite(repoId, token, plan, publicKeys, force, confirm),
    });
    openDrawer("预览 Reviewer 注册", [
      force
        ? notice(
            "启用覆盖（force）",
            "此写入会替换已有评审计划、roster 或公钥文件。只有确认可以覆盖时才继续。",
            "danger"
          )
        : null,
      assurance === "dual"
        ? el(
            "div",
            { class: "reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : null,
      notice(
        "只登记评审计划与 Reviewer 密钥，不代表保护或 R2 已完成",
        "此写入不会执行测试、root 签名、App 创建或保护启用；R2/R3/C0 仍需后续策略、root 与 canary 验证，保护尚未生效。",
        "info"
      ),
      drawerSection("将写入的文件", fileSection),
      drawerSection(
        "评审计划",
        kv([
          ["assurance / 席位数", `${assurance} · ${plan.reviewer_count} 席`],
          ["目标风险", document.target_risk],
          [
            "C0 状态",
            c0.blocked
              ? "受阻（C0 需要 3-of-3 + root）"
              : "需要 3-of-3 + root",
          ],
          ["外部动作", array(document.external_actions).join("；")],
        ])
      ),
      drawerSection(
        assurance === "dual"
          ? "2 个自动评审席（Provider 可选）"
          : "3 个评审席（默认 triple）",
        ...seatSections
      ),
      missing.length
        ? notice(
            "仍缺少公钥",
            `未提供公钥的席位：${missing.join("、")}。仍可先写入评审计划/邀请，但这些席位保持待公钥，无法通过测试。`,
            "warn"
          )
        : notice(
            "公钥校验通过",
            `${providedKeys.length} 个公钥已通过校验；只接受公钥，不包含或保存私钥。`,
            "info"
          ),
      drawerSection(
        "确认写入",
        el("div", {
          class: "small",
          text:
            `确认令牌只对本次预览的评审计划、Reviewer 密钥、仓库和 force 选择有效，截止 ${formatTime(document.preview_expires_at)}。` +
            "页面不会接收或保存私钥、不会创建 root/App，也不会启用保护或 R2。",
        }),
        confirm
      ),
    ]);
  }

  async function rootKeyAction(repoId, action, button) {
    const passphraseField = document.getElementById("root-key-passphrase");
    const confirmField = document.getElementById("root-key-confirm");
    const replaceField = document.getElementById("root-key-replace");
    const passphrase = passphraseField ? passphraseField.value : "";
    const confirmation = confirmField ? confirmField.value : "";
    const replace = Boolean(replaceField && replaceField.checked);
    if (!passphrase) {
      toast("请输入 Root 密钥口令");
      if (passphraseField) passphraseField.focus();
      return;
    }
    if (!confirmation) {
      toast("请再次输入 Root 密钥口令");
      if (confirmField) confirmField.focus();
      return;
    }
    if (passphrase !== confirmation) {
      toast("两次输入的 Root 密钥口令不一致");
      if (confirmField) confirmField.focus();
      return;
    }
    let body = { passphrase };
    let endpointAction = action;
    if (action === "generate") {
      body = { passphrase, replace };
    } else if (action === "rotate") {
      const rotateConfirmField = document.getElementById("root-key-rotate-confirm");
      if (!rotateConfirmField || !rotateConfirmField.checked) {
        toast("请先勾选确认重建/轮换当前仓库 Root 锚点");
        if (rotateConfirmField) rotateConfirmField.focus();
        return;
      }
      endpointAction = "generate";
      body = { passphrase, replace: true, replace_anchor: true, sign_registry: true };
    } else if (action === "import") {
      const fileField = document.getElementById("root-key-file");
      const file = fileField && fileField.files ? fileField.files[0] : null;
      if (!file) {
        toast("请选择要导入的 Root 密钥文件");
        return;
      }
      if (file.size > 65536) {
        toast("Root 密钥文件过大");
        return;
      }
      body = { passphrase, key_text: await file.text(), replace, sign_registry: true };
    } else if (action === "sign") {
      body = { passphrase, required_seats: 2 };
    }
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.textContent = "处理中…";
    }
    try {
      const result = await apiRequest(`/api/v1/repos/${repoId}/actions/root-key/${endpointAction}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (action === "sign") {
        toast("Root 签名完成：已更新 Seat Registry、Bundle、Quorum Policy 与 keys");
      } else if (action === "import") {
        toast(result?.signed_automatically ? "Root 密钥已导入并完成 Quorum 产物签名" : "Root 密钥已导入本机");
      } else if (action === "rotate") {
        toast(result?.notice || "已生成新 Root 密钥、重建锚点并完成 Quorum 产物签名");
      } else {
        toast(result?.warning || "Root 密钥已生成");
      }
      await refreshCurrent();
      const refreshedCard = document.getElementById("root-key-card");
      if (refreshedCard) refreshedCard.scrollIntoView({ block: "start" });
    } catch (error) {
      toast(`Root 密钥操作失败：${error instanceof Error ? error.message : String(error)}`);
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  function rootKeyCard(rootKey, repo) {
    if (!rootKey || typeof rootKey !== "object" || rootKey.available === false) {
      return null;
    }
    const repoId = repo?.repo_id || "";
    const anchor = rootKey.anchor && typeof rootKey.anchor === "object" ? rootKey.anchor : null;
    const local = rootKey.local_key && typeof rootKey.local_key === "object" ? rootKey.local_key : {};
    const artifacts = rootKey.artifacts && typeof rootKey.artifacts === "object" ? rootKey.artifacts : {};
    const match = Boolean(local.matches_anchor);
    const hasAnchor = Boolean(anchor && anchor.fingerprint);
    const statusLabel = match ? "本机 Root 密钥可用" : hasAnchor ? "待导入匹配的 Root 密钥" : "待生成 Root 密钥";
    const statusTone = match ? "ok" : "warn";
    const anchorLines = hasAnchor
      ? [
          el("li", { class: "task-detail" }, el("strong", { text: "仓库 Root 锚点" }), el("span", { text: `：${anchor.key_id || "root"} · ${anchor.fingerprint}` })),
        ]
      : [el("li", { class: "task-detail", text: "仓库尚未检测到 root/trustees.yaml 中的 Root 锚点。" })];
    const localLines = [
      el("li", {
        class: "task-detail",
        text: local.present
          ? `本机 Root 密钥：已保存（${local.source || "local"}${match ? "，与仓库锚点匹配" : "，与仓库锚点不匹配"}）`
          : "本机 Root 密钥：尚未保存",
      }),
    ];
    const artifactLine = el("li", {
      class: "task-detail",
      text:
        `签名产物：Seat Registry ${artifacts.seat_registry_signed ? "已签名" : "未签名"}；` +
        `Bundle ${artifacts.bundle_present ? "已存在" : "缺失"}；` +
        `Quorum Policy ${artifacts.quorum_policy_present ? "已存在" : "缺失"}；` +
        `keys ${array(artifacts.keys).length} 个`,
    });
    const mismatchNotice = hasAnchor && local.present && !match
      ? notice(
          "本机 Root 密钥与仓库锚点不匹配",
          "导入匹配该指纹的现有 Root 密钥；或勾选下方确认后使用“生成新 Root、启用锚点并签名”一步重建信任锚并完成签名。替换 Root 会更新 trustees、trust-policy 与 gates.lock，请按 C0/Root 流程复核。",
          "warn"
        )
      : null;
    const noAnchorNotice = !hasAnchor
      ? notice(
          "尚未建立 Root 锚点",
          "可以先生成本机 Root 密钥并安全保存口令；当前 UI 不会自动覆盖 root/trustees.yaml 与 root/trustees.public.pem，新部署/轮换仍需单独的 Root 建立步骤。",
          "warn"
        )
      : null;
    return el(
      "section",
      { class: "section card", id: "root-key-card", dataset: { rootKeyState: match ? "ready" : "needs_key" } },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: "Root 密钥与本机签名" }),
          el("p", { text: "在本机生成/导入 Root 密钥，并为当前仓库签名 Seat Registry、Bundle、Quorum Policy 与公钥目录；私钥不会写入页面、仓库或日志。" })
        ),
        badge(statusLabel, statusTone)
      ),
      el(
        "ul",
        { class: "task-details" },
        ...anchorLines,
        ...localLines,
        artifactLine
      ),
      mismatchNotice,
      noAnchorNotice,
      el(
        "div",
        { class: "form-grid" },
        (() => {
          const passphraseInput = el("input", {
            id: "root-key-passphrase",
            class: "input",
            type: "password",
            autocomplete: "new-password",
            spellcheck: "false",
            placeholder: "设置或输入 Root 私钥的保护口令（不是 API key）",
            oninput: () => syncPassphraseFields(),
          });
          const confirmInput = el("input", {
            id: "root-key-confirm",
            class: "input",
            type: "password",
            autocomplete: "new-password",
            spellcheck: "false",
            placeholder: "再输入一次，避免口令输错",
            oninput: () => syncPassphraseFields(),
          });
          const statusNode = el("small", {
            id: "root-key-passphrase-status",
            class: "muted small setup-hint",
            attrs: { "aria-live": "polite" },
          });
          const showToggle = el("input", {
            id: "root-key-show-passphrase",
            type: "checkbox",
            onchange: (event) => {
              const visible = Boolean(event.currentTarget.checked);
              passphraseInput.type = visible ? "text" : "password";
              confirmInput.type = visible ? "text" : "password";
            },
          });
          function syncPassphraseFields() {
            const first = passphraseInput.value;
            const second = confirmInput.value;
            if (!second) {
              statusNode.textContent = "";
              statusNode.dataset.state = "";
              return;
            }
            if (first === second) {
              statusNode.textContent = "两次输入一致";
              statusNode.dataset.state = "ok";
            } else {
              statusNode.textContent = "两次输入不一致";
              statusNode.dataset.state = "bad";
            }
          }
          return [
            el(
              "label",
              { class: "field setup-field", attrs: { for: "root-key-passphrase" } },
              el("span", { class: "field-label" }, "Root 密钥口令（至少 16 位）"),
              passphraseInput,
              el("small", { class: "muted small setup-hint", text: "这是你为本机 Root 私钥设置的保护口令，不是 API key；生成/轮换请使用 16 位以上并存入密码管理器。" })
            ),
            el(
              "label",
              { class: "field setup-field", attrs: { for: "root-key-confirm" } },
              el("span", { class: "field-label" }, "再次输入 Root 密钥口令"),
              confirmInput,
              statusNode,
              el("small", { class: "muted small setup-hint", text: "两次输入必须一致；口令只在本次请求中使用，不写入仓库、日志或页面响应。" })
            ),
            el(
              "label",
              { class: "checkbox-row", attrs: { for: "root-key-show-passphrase" } },
              showToggle,
              el("span", { text: "显示口令" })
            ),
          ];
        })(),
        el(
          "label",
          { class: "field setup-field", attrs: { for: "root-key-file" } },
          el("span", { class: "field-label" }, "导入已有 Root 密钥（可选）"),
          el("input", {
            id: "root-key-file",
            class: "input",
            type: "file",
            accept: ".key,.pem,application/x-pem-file,text/plain",
          }),
          el("small", { class: "muted small setup-hint", text: "选择当前仓库对应的 cosign 加密 Root 密钥文件；文件只交给本机 UI 后端校验并保存到仓库外。" })
        ),
        el(
          "label",
          { class: "checkbox-row", attrs: { for: "root-key-replace" } },
          el("input", { id: "root-key-replace", type: "checkbox" }),
          el("span", { text: "覆盖本机已有 Root 密钥" })
        ),
        hasAnchor
          ? el(
              "label",
              { class: "checkbox-row", attrs: { for: "root-key-rotate-confirm" } },
              el("input", { id: "root-key-rotate-confirm", type: "checkbox" }),
              el("span", { text: "我确认重建/轮换当前仓库 Root 锚点（更新 trustees / trust-policy / gates.lock）" })
            )
          : null,
        el("p", { class: "muted small", text: "Root 密钥保存在仓库外的本机状态目录（文件权限 0600）；请自行妥善保管口令。Root 签名会改变仓库文件，完成后请按正常 C0/Root 流程提交与复核。" })
      ),
      el(
        "div",
        { class: "task-actions" },
        el("button", {
          id: "root-key-generate",
          class: "btn btn-secondary",
          type: "button",
          text: "生成 Root 密钥",
          onclick: (event) => rootKeyAction(repoId, "generate", event.currentTarget),
        }),
        hasAnchor
          ? el("button", {
              id: "root-key-rotate",
              class: "btn btn-secondary",
              type: "button",
              text: "生成新 Root、启用锚点并签名",
              onclick: (event) => rootKeyAction(repoId, "rotate", event.currentTarget),
            })
          : null,
        el("button", {
          id: "root-key-import",
          class: "btn btn-secondary",
          type: "button",
          text: "导入 Root 密钥",
          onclick: (event) => rootKeyAction(repoId, "import", event.currentTarget),
        }),
        el("button", {
          id: "root-key-sign",
          class: "btn btn-primary",
          type: "button",
          text: "用本机 Root 签名并生成 Quorum 产物",
          disabled: rootKey.can_sign ? null : "disabled",
          onclick: (event) => rootKeyAction(repoId, "sign", event.currentTarget),
        })
      ),
      rootKey.can_sign
        ? null
        : el("p", { class: "muted small", text: "当前还不能签名：需要本机 Root 密钥与仓库 root/trustees.public.pem 指纹匹配，并存在 root/seat-registry.json 候选。" })
    );
  }

  function quorumStatusCard(document, repo) {
    if (!document || typeof document !== "object") {
      return null;
    }
    const ok = Boolean(document.ok);
    const checks = array(document.checks);
    const failures = checks.filter((item) => item?.status === "fail");
    const warnings = checks.filter((item) => item?.status === "warn");
    const nextActions = array(document.next_actions);
    const variables = document.variables && typeof document.variables === "object" ? document.variables : {};
    const missing = Object.entries(variables)
      .filter(([, row]) => row && row.status === "missing")
      .map(([name]) => name);
    const repoName = repo?.full_name || document.repository || "Agentic-Harness-Stack/change-harness";
    const rows = [...failures, ...warnings].slice(0, 8).map((item) =>
      el(
        "li",
        { class: "task-detail" },
        el("strong", { text: `${item.status === "fail" ? "阻塞" : "注意"} · ${item.name || "check"}` }),
        el("span", { text: `：${item.detail || ""}` })
      )
    );
    return el(
      "section",
      { class: "section card", id: "quorum-bootstrap-card", dataset: { quorumState: String(document.state || "unknown") } },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: "Root / Quorum Bootstrap 配置" }),
          el("p", { text: "检查当前仓库的 seat registry、root 签名、quorum policy、reviewer 公钥与所需变量；只读诊断，不签名、不写仓库。" })
        ),
        el(
          "div",
          { class: "panel-actions" },
          badge(ok ? "已就绪" : "待配置", ok ? "ok" : "warn"),
          el("button", {
            id: "quorum-status-refresh",
            class: "btn btn-ghost btn-small",
            type: "button",
            text: "刷新 Quorum 状态",
            onclick: () => refreshCurrent(),
          })
        )
      ),
      el("p", { class: "muted small", text: document.note || "本地 UI 只检查仓库文件；GitHub 变量请用 ch quorum check --github 校验。" }),
      ok
        ? notice("Quorum 配置已就绪", "文件检查通过；仍应在 GitHub 设置对应 repository variables 并用真实 R2 PR 验证 reviewer-evidence → verdict 闭环。", "ok")
        : el(
            "div",
            {},
            nextActions.length
              ? el(
                  "ul",
                  { class: "task-details" },
                  ...nextActions.slice(0, 6).map((item) => el("li", { class: "task-detail", text: `下一步：${item}` }))
                )
              : null,
            missing.length
              ? el("p", { class: "muted small", text: `未设置的变量：${missing.join("、")}` })
              : null,
            rows.length ? el("ul", { class: "task-details" }, ...rows) : null
          ),
      el(
        "div",
        { class: "task-actions" },
        commandBlock(`ch quorum check --root . --github --repo ${repoName}`)
      ),
      el("p", { class: "muted small", text: "模型凭据和 reviewer 私钥只进入本机 SecretStore / GitHub environment secrets，不会进入此页面或仓库文件；Root 签名由本机 Root 密钥卡片或外部流程完成。" })
    );
  }

  function identityReviewersCard(reviewers, index, document) {
    const data = reviewers || {};
    const repoId = document?.repo?.repo_id || "";
    const draft = reviewerDraftFor(document);
    const assurance = normalizeReviewerAssurance(draft.assurance);
    const meta = reviewerAssuranceMeta(assurance);
    const statusSeats = array(data.seats);
    const statusBySeat = new Map(statusSeats.map((seat) => [seat.seat, seat]));
    const ready =
      Boolean(data.ready) &&
      normalizeReviewerAssurance(data.assurance) === assurance &&
      Number(data.reviewer_count || statusSeats.length) === draft.seats.length;
    const planAssurance = data.assurance
      ? normalizeReviewerAssurance(data.assurance)
      : null;
    const assuranceField = setupSelectField(
      "reviewer-assurance",
      "评审保障模式（assurance / 评审席数量）",
      assurance,
      SETUP_ASSURANCE_OPTIONS,
      (value) => {
        const next = normalizeReviewerAssurance(value);
        draft.assurance = next;
        draft.seats = reviewerRowsForAssurance(
          next,
          draft.seats,
          array(document?.plan_defaults?.reviewers)
        );
        draft.force = false;
        renderSetup(document);
      },
      {
        hint:
          `${REVIEWER_SINGLE_ASSURANCE_NOTE} 默认 triple（3 席）；选择 dual 只显示 ` +
          "2 个自动评审席（Provider 可选），不会自动创建 human 或 import 席位。",
      }
    );
    const error = el("div", {
      id: "reviewer-form-error",
      class: "notice notice-danger setup-form-error",
      attrs: { role: "alert", tabindex: "-1" },
      hidden: "hidden",
    });
    const forceWarning = el("p", {
      id: "reviewer-force-warning",
      class: "setup-force-warning",
      attrs: { role: "note" },
      text: "覆盖模式会替换已有评审计划、roster 或公钥文件；只有确认可以覆盖时才继续。",
    });
    forceWarning.hidden = !draft.force;
    const seatCards = draft.seats.map((reviewer, seatIndex) => {
      const seatDef = meta.seats[seatIndex] || { seat: reviewer.seat, label: reviewer.seat };
      const statusSeat = statusBySeat.get(reviewer.seat) || {};
      const stateValue = String(statusSeat.state || "identity_pending");
      const keyPresent = Boolean(
        statusSeat.key_present || statusSeat.public_key_state === "present"
      );
      const draftKeyPresent = String(reviewer.public_key || "").trim() !== "";
      const keygenDone = ["generated", "replaced"].includes(
        String(reviewer.public_key_keygen_status || "")
      );
      const keyStatusText = keygenDone
        ? "reviewer 密钥已生成（待预览写入）"
        : draftKeyPresent
          ? "reviewer 密钥待确认写入"
          : keyPresent
            ? "已有 reviewer 密钥（自动复用）"
            : "reviewer 密钥待自动生成";
      const statusErrors = array(statusSeat.errors).filter(
        (error) => !/^missing reviewer seat/i.test(String(error || ""))
      );
      const runnerLocation = normalizeReviewerRunnerForProvider(
        reviewer.provider,
        reviewer.runner_location
      );
      const credentialField = reviewerCredentialField(
        "reviewer-register",
        seatIndex,
        reviewer,
        document
      );
      const cloudAdvanced = reviewerCloudAdvancedFields(
        "reviewer-register",
        seatIndex,
        reviewer
      );
      return el(
        "fieldset",
        {
          class: `setup-seat reviewer-registration-seat${
            assurance === "dual" ? " is-dual" : ""
          }`,
          dataset: {
            assurance,
            seat: reviewer.seat,
            provider: reviewer.provider,
            runner: runnerLocation,
          },
        },
        el("legend", { text: `${seatDef.label} · ${reviewer.seat}` }),
        assurance === "dual"
          ? el("p", {
              class: "muted small setup-seat-note",
              text: `${seatDef.roleLabel}：自动评审席（仅 command / http-json；不会自动创建 human 或 import 席位）。`,
            })
          : null,
        el(
          "div",
          { class: "setup-form-grid reviewer-seat-fields" },
          reviewerProviderField("reviewer-register", seatIndex, reviewer, document),
          reviewerRunnerLocationField("reviewer-register", seatIndex, reviewer, document),
          credentialField
        ),
        cloudAdvanced,
        el(
          "div",
          { class: "reviewer-registration-status" },
          badge(reviewerStateLabel(stateValue), reviewerStateTone(stateValue)),
          el("span", {
            id: `reviewer-register-${seatIndex}-keygen-status`,
            class: "reviewer-keygen-status small",
            attrs: { role: "status", "aria-live": "polite" },
            text: REVIEWER_KEY_SYNC_STATUS,
          }),
          el("span", {
            id: `reviewer-register-${seatIndex}-key-status`,
            class: "small muted",
            text: keyStatusText,
          }),
          statusErrors.length
            ? el("p", { class: "small", text: statusErrors.join("；") })
            : null
        )
      );
    });
    const forceBox = el("input", {
      id: "reviewer-force",
      type: "checkbox",
      checked: draft.force ? "checked" : null,
      attrs: { "aria-required": "false" },
      onchange: (event) => {
        draft.force = event.target.checked;
        forceWarning.hidden = !draft.force;
      },
    });
    forceBox.dataset.setupDescribedby = "";
    const summary = deploymentSummaryCard(document, draft);
    const form = el(
      "form",
      {
        class: "setup-form reviewer-registration-form",
        id: "reviewer-registration-form",
        novalidate: "novalidate",
        attrs: { "aria-describedby": "reviewer-form-security" },
        onsubmit: (event) => {
          event.preventDefault();
          previewReviewerRegistration(repoId, $("reviewer-preview"), document);
        },
      },
      error,
      el("p", {
        id: "reviewer-form-security",
        class: "muted small setup-form-security",
        text:
          "云 API 只需填写对应 API key（密码输入框）；各 Provider 下方有 API key 获取步骤和链接。" +
          "填写完后点击页面底部“下一步：预览并继续”，再在弹窗中确认写入。" +
          "预览前会通过本机凭据 API 安全保存到本机凭据存储，不写入评审计划、页面或日志；" +
          "reviewer 密钥在预览时自动生成或复用，私钥只保存在本机 SecretStore，不进入页面、计划或仓库。",
      }),
      el(
        "div",
        { class: "setup-form-grid reviewer-assurance-grid" },
        assuranceField
      ),
      assurance === "dual"
        ? el(
            "div",
            { class: "reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : el("p", {
            class: "muted small setup-c0-note",
            text: "C0 仍需要 3 个独立评审席与 root（3-of-3）；R2 最低 2 席，但这不代表 R2 或仓库保护已就绪。",
          }),
      el(
        "h4",
        {
          class: "setup-form-subhead",
          text:
            assurance === "dual"
              ? "2 个自动评审席（Provider 可选）"
              : "3 个评审席（默认 triple）",
        }
      ),
      el("div", {
        class: "reviewer-registration-seat-list",
        dataset: { assurance },
      }, ...seatCards),
      summary,
      el(
        "details",
        { class: "reviewer-cloud-advanced reviewer-form-advanced" },
        el("summary", { text: "高级：覆盖已有评审计划/公钥（force）" }),
        el(
          "label",
          {
            class: "setup-check",
            attrs: { for: "reviewer-force" },
            dataset: { setupFieldWrap: "reviewer-force" },
          },
          forceBox,
          el(
            "span",
            {},
            el(
              "strong",
              {},
              "允许覆盖已有评审计划/roster/公钥（force）",
              el("span", { class: "optional-indicator", text: "可选" })
            ),
            el("small", {
              text: "仅在需要替换已有评审计划、roster 条目或公钥文件时启用；覆盖前请先预览。",
            })
          )
        ),
        forceWarning
      )
    );
    const children = [
      el("p", {
        class: "identity-status-line",
        text: ready
          ? `${draft.seats.length} 个评审席均已通过身份、测试与 canary 检查。`
          : "选择各席位的 Provider 与 Runner；云 API 只需填写对应 API key。reviewer 密钥会自动生成并同步，无需额外操作。",
      }),
      el("p", { class: "identity-limitation", text: data.limitation || "" }),
      reviewerWriteFeedbackNode(state.reviewerWriteResults[repoId]),
      data.error ? notice("reviewer 状态不可用", String(data.error), "danger") : null,
      data.plan_error
        ? notice("reviewer plan 无法读取", String(data.plan_error), "warn")
        : null,
      !data.plan_present && !data.error
        ? notice(
            "尚未写入 Reviewer 评审计划",
            "填写 Provider、Runner 与所需 API key 后预览并继续；reviewer 密钥会自动生成并同步，预览只校验不写入，确认后才写入评审计划与公钥。默认 triple（3 席）；dual 为 2 个自动评审席。",
            "info"
          )
        : null,
      data.plan_present && planAssurance && planAssurance !== assurance
        ? notice(
            "将替换现有评审计划的 assurance",
            `当前评审计划为 ${planAssurance}（${
              data.reviewer_count || statusBySeat.size
            } 席）；写入 ${assurance}（${meta.seats.length} 席）需要启用 force，并确保旧 roster/公钥不会冲突。`,
            "warn"
          )
        : null,
      array(data.errors).length
        ? notice("reviewer 状态反馈", array(data.errors).join("；"), "warn")
        : null,
      form,
    ];
    const done = ready;
    const overall = data.overall_state || "identity_pending";
    return identityCardShell({
      id: "identity-reviewers",
      index,
      title: "Reviewer 部署与席位",
      purpose:
        "选择每个评审席的 Provider 与 Runner；云 API 只需填写对应 API key（密码字段），reviewer 密钥自动生成并同步。页面不接收私钥、不创建 root/App，也不代表仓库受保护或 R2 已就绪。",
      card: {
        status: ready ? "verified" : "unverified",
        role: "reviewers",
        repoId: null,
      },
      done,
      statusLabel: done ? "已完成" : reviewerStateLabel(overall),
      statusTone: done ? "ok" : reviewerStateTone(overall),
      children,
      action: data.next_action,
      actionVariant: "ghost",
    });
  }

  function identityWizard(document) {
    const identity = document && document.identity;
    if (!identity || !Array.isArray(identity.apps)) {
      return notice(
        "身份与凭据数据不可用",
        "无法读取身份向导数据；请重新检查。页面不会退回让用户手填 App ID 或私钥。",
        "danger"
      );
    }
    const cards = array(identity.apps);
    const appsReady =
      cards.length >= 2 &&
      cards.every((card) => ["installed", "verified"].includes(String(card.status || "")));
    const repoId = document?.repo?.repo_id || "";
    const savedHandoff = state.identityHandoffOpenByRepo[repoId];
    const handoffOpen = savedHandoff === undefined ? appsReady : Boolean(savedHandoff);
    const host = String(identity.host || "unknown");
    const hostNote =
      host === "github"
        ? "GitHub：使用 GitHub App 清单流程（App Manifest Flow）创建身份；GitHub 仍会要求你点击一次 Install（安装）。"
        : host === "gitlab"
        ? "GitLab：没有 GitHub App Manifest 对应流程；请按各角色卡片中的 bot/service account、token、webhook 与 protected variables 指南手动配置。"
        : host === "gerrit"
        ? "Gerrit：身份创建尚不受支持；页面只展示 service account / HTTP credentials 与 Verified/Submit 权限合同，不提供伪造的 App 或安装按钮。"
        : "当前检出未识别到 GitHub / GitLab / Gerrit remote；请先配置 git remote。";
    return el(
      "section",
      { class: "identity-wizard", attrs: { "aria-labelledby": "identity-wizard-title" } },
      el(
        "div",
        { class: "identity-wizard-head" },
        el("h2", { id: "identity-wizard-title", text: "按顺序创建身份并完成交接" }),
        el("p", {
          text: "先创建两个相互独立的身份（adjudicator 与 merger），再配置 admission 环境与 reviewer 部署（密钥自动生成并同步）。重新检查保护状态只重新读取快照，不会安装或登记身份。",
        })
      ),
      el("div", { class: "callout", attrs: { role: "note" } }, el("strong", { text: hostNote })),
      el(
        "div",
        { class: "callout", attrs: { role: "note" } },
        el("strong", { text: "本页不接收私钥；云 API key 通过密码字段提交到本机凭据存储，不写入计划或仓库。" }),
        " 也不会声称保护或 R2 已完成。",
        " adjudicator（准入 App）只写 verdict；merger（合并 App）可写内容并合并，但没有 checks:write（检查写入）；两者使用独立的 secret 引用（只保存名称，不保存密钥值）。"
      ),
      el(
        "section",
        { class: "identity-step-group", attrs: { "aria-labelledby": "identity-create-heading" } },
        el(
          "div",
          { class: "identity-group-head" },
          el("h3", { id: "identity-create-heading", text: "先创建两个独立身份" }),
          el("p", {
            class: "muted small",
            text: "两个 App 必须使用独立的主操作、权限配置与 secret 引用。",
          })
        ),
        el(
          "ol",
          { class: "identity-sequence" },
          ...cards.map((card, index) =>
            identityAppCard(card, index + 1, document.repo?.repo_id, host)
          )
        )
      ),
      el(
        "section",
        {
          class: "identity-step-group identity-handoff-group",
          attrs: { "aria-labelledby": "identity-handoff-heading" },
        },
        el(
          "div",
          { class: "identity-group-head identity-handoff-head" },
          el(
            "div",
            {},
            el("h3", { id: "identity-handoff-heading", text: "再完成环境与评审交接" }),
            el("p", {
              class: "muted small",
              id: "identity-handoff-note",
              text: handoffOpen
                ? "两个 App 已安装；继续配置 admission 环境与 reviewer 公钥。"
                : "两个 App 安装完成后再配置 admission 环境与 reviewer 公钥；此区域当前折叠。",
            })
          ),
          el("button", {
            id: "identity-handoff-toggle",
            class: "btn btn-ghost btn-small",
            type: "button",
            text: handoffOpen ? "收起环境与评审交接" : "展开环境与评审交接",
            attrs: {
              "aria-expanded": handoffOpen ? "true" : "false",
              "aria-controls": "identity-handoff-group",
            },
            onclick: () => {
              const body = window.document.getElementById("identity-handoff-group");
              const toggle = window.document.getElementById("identity-handoff-toggle");
              const note = window.document.getElementById("identity-handoff-note");
              if (!body || !toggle) return;
              const nextOpen = body.hidden;
              state.identityHandoffOpenByRepo[repoId] = nextOpen;
              body.hidden = !nextOpen;
              toggle.setAttribute("aria-expanded", String(nextOpen));
              toggle.textContent = nextOpen
                ? "收起环境与评审交接"
                : "展开环境与评审交接";
              if (note) {
                note.textContent = nextOpen
                  ? "两个 App 已安装；继续配置 admission 环境与 reviewer 公钥。"
                  : "两个 App 安装完成后再配置 admission 环境与 reviewer 公钥；此区域当前折叠。";
              }
            },
          })
        ),
        el(
          "div",
          {
            id: "identity-handoff-group",
            hidden: handoffOpen ? null : "hidden",
          },
          el(
            "ol",
            { class: "identity-sequence", attrs: { start: String(cards.length + 1) } },
            identityEnvironmentCard(identity.environment, cards.length + 1, document.repo?.repo_id),
            identityReviewersCard(identity.reviewers, cards.length + 2, document)
          )
        )
      )
    );
  }

  function setupProgressFallback(document) {
    const phases = array(document?.phases);
    const counts = { total: 0, done: 0, pending_verification: 0, needs_operator: 0, automation_pending: 0, blocked: 0, todo: 0, doing: 0 };
    const priority = { blocked: 0, doing: 1, needs_operator: 2, pending_verification: 3, todo: 4 };
    let nextStep = null;
    for (const phase of phases) {
      const incomplete = [];
      for (const task of array(phase.tasks)) {
        const status = task.status || "todo";
        counts.total += 1;
        if (status in counts) counts[status] += 1;
        else counts.todo += 1;
        if (status !== "done") incomplete.push(task);
      }
      if (incomplete.length && !nextStep) {
        const task = incomplete.slice().sort((a, b) => (priority[a.status] ?? 9) - (priority[b.status] ?? 9))[0];
        nextStep = {
          phase_id: phase.id,
          task_id: task.id,
          title: task.title,
          why: task.why,
          detail: task.detail,
          status: task.status,
          action: task.action
        };
      }
    }
    const current = phases.find((phase) => phase.status !== "done") || phases[0] || null;
    const label = counts.done === counts.total && counts.total
      ? "接入步骤已全部完成"
      : "接入尚未完成";
    const summary = `已完成 ${counts.done} / ${counts.total} 项；其中 ${counts.pending_verification} 项已配置、等待保护检查确认。`;
    return { counts, remaining: counts.total - counts.done, label, summary, current_phase: current?.id || null, next_step: nextStep };
  }

  function setupPendingVerificationNotice(document, protection, progress = null) {
    if ((protection.display_state || "") !== "pending_verification") return null;
    const counts = progress?.counts || setupProgressFallback(document).counts;
    const pending = Number(counts.pending_verification || 0);
    return notice(
      "本地配置已存在，保护状态尚未确认",
      pending > 0
        ? `已完成 ${counts.done} / ${counts.total} 项，${pending} 项已配置在本地；本地文件不等于已验证，运行保护检查后页面才会更新确认结果。`
        : `已完成 ${counts.done} / ${counts.total} 项；运行保护检查后页面才会更新为已验证或已受保护。`,
      "warn"
    );
  }

  function setupProgressPanel(document, progress, repoId, { hideNextAction = false } = {}) {
    const counts = progress?.counts || setupProgressFallback(document).counts;
    const total = Number(counts.total || 0);
    const done = Number(counts.done || 0);
    const stats = [];
    const stat = (label, value, tone) => {
      if (!value) return;
      stats.push(
        el(
          "li",
          { class: `setup-stat ${tone ? `setup-stat-${tone}` : ""}`.trim() },
          el("strong", { text: String(value) }),
          el("span", { text: label })
        )
      );
    };
    stat("已完成", done, "ok");
    stat("已配置，待保护检查", counts.pending_verification, "warn");
    stat("还需要你操作", counts.needs_operator, "warn");
    stat("等待工具自动验证", counts.automation_pending, "warn");
    stat("受阻", counts.blocked, "blocked");
    stat("待开始", counts.todo, "skip");
    if (Number(counts.doing || 0)) stat("进行中", counts.doing, "warn");

    const nextStep = progress?.next_step || setupProgressFallback(document).next_step;
    let nextAction = null;
    if (nextStep && !hideNextAction) {
      const action = nextStep.action || {};
      const nextChildren = [
        el("div", { class: "setup-next-copy" },
          el("span", { class: "eyebrow", text: nextStep.status === "blocked" ? "下一步 · 受阻" : "下一步" }),
          el("strong", { text: nextStep.title || "继续下一步" }),
          el("p", { text: nextStep.detail || nextStep.why || "" })
        )
      ];
      if ((action.kind === "refresh" || action.action === "refresh") && !document.classification?.includes?.("self-hosted")) {
        nextChildren.push(
          (() => {
            const button = el("button", { class: "btn btn-primary", type: "button", text: "运行保护检查" });
            button.addEventListener("click", () => refreshProtection(repoId, button));
            return button;
          })()
        );
      } else if (action.kind === "local" && action.action === "scaffold") {
        nextChildren.push(
          (() => {
            const button = el("button", { class: "btn btn-primary", type: "button", text: "预览并生成接入配置" });
            button.addEventListener("click", () => previewScaffold(repoId));
            return button;
          })()
        );
      } else if (action.kind === "docs" && action.docs) {
        nextChildren.push(
          el("a", {
            class: "btn btn-ghost btn-small",
            href: action.docs,
            target: "_blank",
            rel: "noreferrer",
            text: action.label || "打开说明"
          })
        );
      } else if (action.kind === "terminal" && action.command) {
        nextChildren.push(
          el("div", { class: "setup-next-terminal" },
            commandBlock(action.command),
            (() => {
              const button = el("button", { class: "btn btn-primary", type: "button", text: "我已执行，重新检查" });
              button.addEventListener("click", () => refreshCurrent());
              return button;
            })()
          )
        );
      } else if (action.kind === "reviewer_verify" && action.seat) {
        nextChildren.push(
          (() => {
            const button = el("button", { class: "btn btn-primary", type: "button", text: action.label || "运行 reviewer 验证" });
            button.addEventListener("click", () => verifyReviewer(repoId, action.seat, button));
            return button;
          })()
        );
      } else if (action.kind === "automation_pending") {
        nextChildren.push(
          el("p", { class: "muted small setup-next-note", text: action.note || "此步骤等待工具侧自动执行，无需你手工操作。" })
        );
      }
      if (
        nextStep &&
        state.reviewerVerifyError &&
        state.reviewerVerifyError.seat === (action.seat || nextStep.seat)
      ) {
        nextChildren.push(
          el("p", { class: "setup-next-error", text: `上次验证失败：${state.reviewerVerifyError.message}` })
        );
      }
      nextAction = el("div", { class: "setup-next" }, ...nextChildren);
    }

    const admission = document.code_pr_admission;
    const admissionNotice = admission
      ? notice(
          admission.label || (admission.status === "ready" ? "R1 / R2 全自动合库已实测可用" : "R1 / R2 自动合库待验证"),
          admission.detail || "",
          admission.status === "ready" ? "info" : "warn"
        )
      : null;
    return el(
      "section",
      {
        class: "section panel setup-progress",
        attrs: {
          "aria-labelledby": "setup-progress-title",
          "data-testid": "setup-progress"
        }
      },
      el(
        "div",
        { class: "setup-progress-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: "当前进度" }),
          el("h2", { id: "setup-progress-title", text: progress?.label || "接入尚未完成" }),
          el("p", { text: progress?.summary || "" })
        ),
        el(
          "div",
          { class: "setup-progress-number", attrs: { "aria-hidden": "true" } },
          el("strong", { text: `${done} / ${total}` }),
          el("span", { text: "已完成" })
        )
      ),
      el("progress", {
        class: "setup-progress-track",
        attrs: {
          role: "progressbar",
          "aria-label": "接入进度",
          "aria-valuemin": "0",
          "aria-valuemax": String(total),
          "aria-valuenow": String(done),
          "aria-valuetext": `已完成 ${done} / ${total} 项`,
          max: String(total || 1),
          value: String(done)
        }
      }),
      el("ul", { class: "setup-progress-stats" }, ...stats),
      admissionNotice
        ? el("div", { class: "setup-code-admission", attrs: { "data-testid": "code-pr-admission" } }, admissionNotice)
        : null,
      nextAction
    );
  }

  function c0ApprovalCard(document) {
    if (!document || typeof document !== "object") return null;
    const mode = String(document.mode || "");
    const state = String(document.state || "");
    const label = String(document.label || "C0 审批");
    const summary = String(document.summary || "");
    const requirements = array(document.requirements);
    const blockers = array(document.blockers);
    const stateMeta = {
      blocked: { label: "受阻", tone: "danger" },
      needs_verification: { label: "待验证", tone: "warn" },
      needs_operator: { label: "待操作", tone: "warn" },
    };
    const meta = stateMeta[state] || { label: "状态未知", tone: "skip" };
    return el(
      "section",
      { class: "section panel c0-approval-card", dataset: { mode, state } },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: "已检测" }),
          el("h3", { text: "C0 审批方式" }),
          el("p", { text: `${label}${summary ? "：" + summary : ""}` })
        ),
        badge(meta.label, meta.tone)
      ),
      requirements.length
        ? el(
            "div",
            {},
            el("p", { class: "small", text: "启用前要求：" }),
            el(
              "ul",
              { class: "steps" },
              ...requirements.map((item) => el("li", {}, el("span", { text: String(item) })))
            )
          )
        : null,
      blockers.length
        ? notice("当前阻塞", blockers.join("；"), state === "blocked" ? "danger" : "warn")
        : null
    );
  }

  function renderRootApprovalsPage(document, repoId) {
    const view = $("view");
    clear(view);
    renderAreaNav("root-approvals");
    const pending = array(document?.pending);
    const layout = document?.layout || {};
    append(view, [
      pageHead(
        "C0 审批",
        "Root 审批监控",
        "独立监控保护路径 PR 的 Root 审批、裁决与合并状态；Root 口令只在本次本机操作中使用。"
      ),
      el(
        "section",
        { class: "section panel root-approvals-monitor-summary", id: "root-approvals-monitor-summary" },
        el(
          "div",
          { class: "section-head panel-head" },
          el(
            "div",
            {},
            el("h2", { text: "监控概览" }),
            el("p", {
              class: "muted small",
              text: `仓库：${document?.repo?.full_name || state.activeId || ""} · Root 布局：${
                layout.kind || "未知"
              } / ${layout.key_id || "未知"} / epoch ${layout.epoch ?? "未知"}`,
            })
          ),
          badge(`${pending.length} 个待审批`, pending.length ? "warn" : "ok")
        ),
        el("p", {
          class: "small",
          text: "该页面只负责监控与操作 C0 Root 审批；不会修改业务代码，也不会绕过 GitHub required checks。",
        }),
      ),
      el(
        "section",
        { class: "section panel root-approvals-action-guide", id: "root-approvals-action-guide" },
        el("h3", { text: "你现在需要做什么" }),
        pending.length
          ? el(
              "ol",
              { class: "steps" },
              ...pending.map((row) =>
                el(
                  "li",
                  {},
                  el("strong", { text: `#${row.pr} ${row.title || ""}` }),
                  el("p", { text: rootApprovalNextStep(row) })
                )
              )
            )
          : el("p", { class: "muted", text: "当前没有需要处理的 C0 审批。" })
      ),
      rootApprovalsCard(document, repoId),
      el(
        "section",
        { class: "section panel" },
        el("h3", { text: "操作说明" }),
        el(
          "ol",
          { class: "steps" },
          el("li", { text: "确认 PR 的 base/head 与涉及路径是本轮预期变更。" }),
          el("li", { text: "输入本机 Root 密钥口令，点击「用本机 Root 审批 PR #xxx」；口令只用于本次签名上传，不保存。" }),
          el("li", { text: "等待 verdict 重跑与 required checks 通过；状态变为等待合并后，点击「合并 PR #xxx」。" }),
        ),
      ),
    ]);
    window.document.title = "C0 审批 · Root 审批监控 · Change Harness";
  }

  function renderSetup(document, adoption = state.setupAdoption) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const protection = document.protection || {};
    const phases = array(document.phases);
    if (!phases.length) {
      append(view, [
        pageHead("接入", "仓库接入", "按步骤查看已完成、已配置待确认和下一步；当前进度以本页统计为准。"),
        setRepoHead(repo, [stateBadge(protection.display_state || protection.state || "in_progress")]),
        notice("接入计划暂不可用", "没有读取到接入阶段；请重新检查。", "danger"),
      ]);
      renderAreaNav("setup");
      return;
    }
    const progress = document.progress || setupProgressFallback(document);
    const isSelfHostedDocument = String(document.classification || "") === "self-hosted";
    const currentPhase =
      isSelfHostedDocument && phases.some((phase) => phase.id === "identity")
        ? "identity"
        : document.current_phase ||
          phases.find((phase) => phase.status !== "done")?.id ||
          phases[0]?.id ||
          null;
    if (!state.setupStep || !phases.some((phase) => phase.id === state.setupStep)) {
      state.setupStep = currentPhase;
    }
    const selected = phases.find((phase) => phase.id === state.setupStep) || phases[0];
    const selectedIndex = Math.max(0, phases.indexOf(selected));
    const nextScaffoldTask =
      selected.id === "prepare"
        ? array(selected.tasks).find(
            (task) =>
              task.status !== "done" &&
              task.action?.kind === "local" &&
              task.action?.action === "scaffold"
          )
        : null;
    const setupConfiguration = configurationCheckModel(setupVerificationDocument(document));
    const placeholderPending = setupConfiguration.hasPlaceholderIssues;
    const nextActionPanel = nextScaffoldTask
      ? el(
          "div",
          { class: "callout next-action", attrs: { role: "note" } },
          el("strong", { text: "下一步：预览并生成接入配置" }),
          el("p", {
            text: placeholderPending
              ? "仍有模板占位或配置检查未通过：预览仍会展示将生成的接入配置，但生成不会替换占位符。必须先按上方“配置检查”处理占位并完成 CI 绑定，之后才会进入 R2/真实保护。"
              : "先确认上方保护分支和自动验证配置；预览不会写入文件，确认后才生成接入配置。" +
                "下方“可选候选生成”不是当前步骤，可以先忽略。",
          }),
          placeholderPending
            ? el("p", {
                class: "small",
                text: `仍有 ${setupConfiguration.placeholderIssues.length} 项模板占位需要先解决；当前预览仅用于确认将生成什么。`,
              })
            : null,
          el("button", {
            class: "btn btn-primary",
            type: "button",
            text: placeholderPending ? "预览并生成接入配置（仍有占位）" : "预览并生成接入配置",
            onclick: () => previewScaffold(repo.repo_id),
          })
        )
      : null;
    const currentIndex = Math.max(0, phases.findIndex((phase) => phase.id === currentPhase));
    const bodyId = `phase-body-${selectedIndex}`;

    const stepper = el(
      "aside",
      { class: "stepper", attrs: { "aria-label": "接入步骤" } },
      ...phases.map((phase, index) => {
        const isOpen = phase.id === selected.id;
        const classes = [
          "step",
          isOpen ? "active" : "",
          phase.status === "done" ? "done" : "",
          index > currentIndex && phase.status === "todo" ? "locked" : "",
        ]
          .filter(Boolean)
          .join(" ");
        const head = el(
          "button",
          {
            class: classes,
            type: "button",
            "aria-expanded": String(isOpen),
            "aria-controls": bodyId,
            dataset: { step: phase.id },
          },
          el("span", { text: String(index + 1) }),
          el(
            "div",
            {},
            el("strong", { text: setupStepTitle(phase, index) }),
            el("small", { text: phaseProgressText(phase) })
          )
        );
        head.addEventListener("click", () => {
          state.setupStep = phase.id;
          renderSetup(document, adoption);
        });
        return head;
      })
    );

    const reconcile = document.reconcile || {};
    const reconcilePanel =
      selected.id === "prepare" && (reconcile.reuse?.length || reconcile.repair?.length || reconcile.manual?.length)
        ? el(
            "section",
            { class: "section panel" },
            el(
              "div",
              { class: "section-head panel-head" },
              el(
                "div",
                {},
                el("h3", { text: "已有配置" }),
                el("p", { text: "已有仓库优先复用可复用的部分，不覆盖已有 App、密钥、root 或规则。" })
              )
            ),
            el(
              "ul",
              { class: "steps" },
              ...(reconcile.reuse || []).map((item) =>
                el("li", {}, el("div", {}, el("strong", { text: "复用" }), el("span", { text: item })))
              ),
              ...(reconcile.repair || []).map((item) =>
                el("li", {}, el("div", {}, el("strong", { text: "需修复" }), el("span", { text: item })))
              ),
              ...(reconcile.manual || []).map((item) =>
                el("li", {}, el("div", {}, el("strong", { text: "需人工" }), el("span", { text: item })))
              )
            )
          )
        : null;

    const selfHosted = String(document.classification || "") === "self-hosted";
    const setupReadOnly =
      ["self-hosted", "maintainer"].includes(String(document.classification || "")) ||
      String(protection.display_state || protection.state || "") === "self-hosted";
    const stepPanel = el(
      "section",
      { class: "panel step-panel active", id: bodyId },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("span", { class: "eyebrow", text: `步骤 ${selectedIndex + 1} / ${phases.length}` }),
          el("h2", { text: setupStepTitle(selected, selectedIndex) }),
          el("p", { text: SETUP_STEP_GOALS[selected.id] || "完成当前步骤要求的动作。" })
        ),
        phaseBadge(selected.status)
      ),
      selected.id === "identity" && !setupReadOnly
        ? el(
            "div",
            { class: "callout" },
            el("strong", { text: "页面只接收云 API key，并只提交到本机凭据存储。" }),
            " App 私钥、reviewer 私钥、Root 密钥和密码不会进入页面；需要外部授权的步骤会在“下一步”中明确标出。"
          )
        : null,
      setupReadOnly ? null : nextActionPanel,
      selected.id === "prepare" &&
      !setupReadOnly &&
      (array(document.safe_actions).includes("scaffold") ||
        array(document.safe_actions).includes("setup"))
        ? prepareBranchPanel(document)
        : null,
      selected.id === "prepare" && !setupReadOnly
        ? verificationConfigCard(setupVerificationDocument(document), { compact: true })
        : null,
      selected.id === "prepare" && !setupReadOnly
        ? el(
            "details",
            { id: "prepare-ci-advanced", class: "prepare-advanced" },
            el("summary", { text: "高级：CI 验证与绑定（可选）" }),
            ciGuidanceCard(state.setupCiGuidance, setupVerificationDocument(document)),
            ciBindingCard(state.ciBindingByRepo[repo.repo_id] || null, document)
          )
        : null,
      setupReadOnly && !(selfHosted && selected.id === "identity")
        ? el(
            "div",
            { class: "callout" },
            el("strong", { text: "维护者实例只读" }),
            " 本实例不执行消费者接入；身份创建、环境同步、CI 绑定和配置修复在维护者实例上不可用。"
          )
        : selfHosted && selected.id === "identity"
          ? el(
              "div",
              {},
              el(
                "div",
                { class: "callout" },
                el("strong", { text: "维护者实例：评审配置" }),
                " 本页开放评审席位、本机密钥、模型凭据和 Root 本机签名；Root 席位注册表与评审策略由所有者用 Root 密钥签名，环境变量与密钥通过 ch quorum check 核对。"
              ),
              rootKeyCard(document.root_key, repo),
              quorumStatusCard(state.quorumStatus, repo),
              c0ApprovalCard(document.c0_approval),
              el(
                "div",
                { class: "callout", attrs: { role: "note" } },
                el("strong", { text: "C0 审批已移至独立监控页" }),
                " 待审批 PR、Root 口令输入、审批和合并统一在「C0 审批」监控页处理。",
                rootApprovalsMonitorLink(state.rootApprovals, repo.repo_id)
              ),
              identityReviewersCard(
                document.identity?.reviewers || document.reviewers,
                1,
                document
              )
            )
          : selected.id === "identity"
          ? el("div", {}, c0ApprovalCard(document.c0_approval), identityWizard(document))
          : el(
              "div",
              {},
              selected.id === "root" && state.rootApprovals
                ? rootApprovalsCard(state.rootApprovals, repo.repo_id)
                : null,
              selected.id === "verify" && selected.status === "blocked"
                ? notice(
                    "验证阶段当前由工具侧阻塞",
                    "下面的 required check、正/反 canary 不需要你打开文档、复制命令或手工执行；工具侧完成授权和真实运行后，点击“重新检查”即可更新页面。",
                    "warn"
                  )
                : null,
              el(
                "div",
                { class: "task-list" },
                ...array(selected.tasks).map((task) =>
                  renderTask(task, repo.repo_id, Boolean(nextScaffoldTask))
                )
              )
            ),
      setupReadOnly
        ? null
        : el(
        "div",
        { class: "step-recheck" },
        el(
          "div",
          {},
          el("h3", { text: "重新检查保护状态" }),
          el("p", {
            class: "muted small",
            text: "重新读取本机状态或运行保护检查；不会安装 App，也不会登记身份。高级：也可在终端运行 ch protection refresh。",
          })
        ),
        el("button", {
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "重新检查状态",
          onclick: (event) => refreshProtection(repo.repo_id, event.currentTarget),
        }),
        el("details", { class: "advanced" },
          el("summary", { text: "高级：终端命令" }),
          commandBlock(document.refresh_command || "ch protection refresh")
        )
      ),
      selected.id === "prepare" &&
      !setupReadOnly &&
      array(document.safe_actions).includes("setup")
        ? setupFormPanel(document)
        : null,
      selected.id === "verify" && adoption ? adoptionCard(adoption) : null
    );

    append(view, [
      pageHead("接入", "仓库接入", "按步骤查看已完成、已配置待确认和下一步；当前进度以本页统计为准。"),
      setRepoHead(
        repo,
        (() => {
          const setupState = protection.display_state || protection.state || "in_progress";
          const badges = [stateBadge(setupState)];
          if (document.classification && document.classification !== setupState) {
            badges.push(badge(classificationLabel(document.classification), "skip"));
          }
          return badges;
        })()
      ),
      setupProgressPanel(document, progress, repo.repo_id, {
        hideNextAction: Boolean(nextScaffoldTask),
      }),
      setupPendingVerificationNotice(document, protection, progress),
      setupWriteResultPanel(repo.repo_id, document),
      el(
        "div",
        { class: "setup-grid" },
        stepper,
        el("div", { class: "setup-main" }, setupReadOnly ? null : reconcilePanel, stepPanel),
        mountContextRail([
          railCard("本步会改变什么", [el("p", { text: setupStepChange(selected) })]),
          railCard("不会做什么", [
            el("p", { text: "不会在浏览器接收私钥或 secret，不会修改业务代码，也不会执行合并。" }),
          ]),
          railCard(
            "需要帮助",
            [
              el("p", {}, "查看帮助与术语，或在终端运行 ", el("code", { text: "ch doctor" }), "。"),
              el("button", { class: "link", type: "button", text: "打开帮助", onclick: () => navigate("#/help") }),
            ],
            { quiet: true }
          ),
        ])
          ? null
          : el("aside", { class: "rail" }, [
              railCard("本步会改变什么", [el("p", { text: setupStepChange(selected) })]),
              railCard("不会做什么", [
                el("p", { text: "不会在浏览器接收私钥或 secret，不会修改业务代码，也不会执行合并。" }),
              ]),
              railCard(
                "需要帮助",
                [
                  el("p", {}, "查看帮助与术语，或在终端运行 ", el("code", { text: "ch doctor" }), "。"),
                  el("button", { class: "link", type: "button", text: "打开帮助", onclick: () => navigate("#/help") }),
                ],
                { quiet: true }
              ),
            ])
      ),
    ]);
    updateRepoContext(
      repo,
      protection.display_state || protection.state || "in_progress",
      protection.snapshot?.checked_at
    );
    renderAreaNav("setup");
    window.document.title = `接入 · ${repo.full_name} · Change Harness`;
  }

  async function previewScaffold(repoId) {
    const draft = state.setupDraft;
    syncDefaultBranchField();
    const branch = draft ? normalizedDraftBranch(draft) : "main";
    const branchProblem = protectedBranchError(branch);
    if (branchProblem) {
      showPrepareBranchError(branchProblem);
      return;
    }
    state.previewToken = null;
    state.previewRepoId = null;
    state.previewBranch = null;
    let document;
    try {
      document = await apiRequest(`/api/v1/repos/${repoId}/actions/scaffold`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: true, branch }),
      });
    } catch (error) {
      toast(`预览失败，未写入任何文件：${error instanceof Error ? error.message : String(error)}`);
      return;
    }
    const previewToken =
      document && typeof document.preview_token === "string" ? document.preview_token : "";
    if (!previewToken) {
      toast("预览失败：没有收到确认令牌，未写入任何文件。请重新预览。");
      return;
    }
    state.previewToken = previewToken;
    state.previewRepoId = repoId;
    state.previewBranch = branch;
    const files = array(document.would_write || document.written);
    const protectedBranch =
      typeof document.protected_branch === "string" && document.protected_branch
        ? document.protected_branch
        : branch;
    const repoName = repoById(repoId)?.repo?.full_name || "该仓库";
    const groups = [
      ["项目接入配置（影子模式，不阻断合并）", (file) => file === "change-harness.yaml"],
      ["验证配置（测试/静态检查命令）", (file) => file.startsWith("profiles/")],
      ["风险与审批策略模板", (file) => file.includes("lightweight-policy") || file.endsWith("policy.json")],
      ["App 角色模板（不会安装 App）", (file) => file.endsWith("apps.yaml")],
      ["权限与角色模板", (file) => file.endsWith("authority.yaml")],
      ["root/信任人模板（不会生成 root 密钥）", (file) => file.endsWith("trustees.yaml")],
    ];
    const groupedFiles = groups
      .map(([label, matches]) => [label, files.filter(matches)])
      .filter(([, matched]) => matched.length);
    const previewConfiguration = configurationCheckModel(setupVerificationDocument(null));
    const placeholderWarning = previewConfiguration.hasPlaceholderIssues
      ? [
          notice(
            "模板占位未解决，仍可预览将生成的配置",
            "生成接入配置不会替换 profiles/change-harness.json 或 root/ 中的占位符；必须在 R2/真实保护前按“配置检查”解决模板占位并完成 CI 绑定。",
            "warn"
          ),
          drawerSection(
            "仍待解决（占位）",
            el(
              "ul",
              { class: "configuration-check-list" },
              ...previewConfiguration.placeholderIssues.map((item) =>
                el(
                  "li",
                  {},
                  el("span", {
                    class: "configuration-check-mark",
                    attrs: { "aria-hidden": "true" },
                    text: "✗",
                  }),
                  el("span", { text: item.label })
                )
              )
            )
          ),
        ]
      : [];
    openDrawer(
      "确认接入配置",
      [
        ...placeholderWarning,
        drawerSection(
          "保护分支",
          el(
            "div",
            {},
            el("p", { class: "small", text: "后续只有合并到该分支的 PR 才经过准入检查。" }),
            el("p", {}, el("code", { text: protectedBranch }))
          )
        ),
        drawerSection(
          "将生成",
          el(
            "div",
            {},
            el("p", { class: "small", text: "只生成 PPTForge 的接入配置文件，不会修改业务代码。" }),
            ...groupedFiles.map(([label, matched]) =>
              el("p", { class: "small" }, el("strong", { text: "✓ " }), label, el("span", { class: "muted", text: `（${matched.length} 个文件）` }))
            ),
            files.length
              ? el("details", { class: "setup-files-details" },
                  el("summary", { text: `查看 ${files.length} 个文件` }),
                  el("div", { class: "mt" }, ...files.map((file) => el("p", { class: "small" }, el("code", { text: file }))))
                )
              : el("p", { text: "没有需要生成的配置。" })
          )
        ),
        drawerSection(
          "不会做",
          el("div", {},
            el("p", { class: "small", text: "✗ 不修改业务代码" }),
            el("p", { class: "small", text: "✗ 不提交或推送 GitHub" }),
            el("p", { class: "small", text: "✗ 不创建 App、root 密钥或任何密钥" }),
            el("p", { class: "small", text: "✗ 不启用分支保护，不会阻断合并" })
          )
        ),
        drawerSection(
          "后续还需要",
          el("p", { class: "small", text: "完成 CI 绑定 → 配置 reviewer → root 签名 → ruleset/canary。" })
        ),
        el("p", { class: "muted small", text: "确认只对本次预览有效；返回修改后需要重新预览。" }),
        el("div", { class: "actions" },
          el("button", {
            class: "btn btn-ghost",
            type: "button",
            text: "返回修改",
            onclick: () => closeDrawer(),
          }),
          el("button", {
            class: "btn btn-primary",
            type: "button",
            text: "确认生成接入配置",
            onclick: () => applyScaffold(repoId, previewToken, protectedBranch),
          })
        ),
      ]
    );
  }

  async function applyScaffold(repoId, previewToken, branch) {
    const token = typeof previewToken === "string" ? previewToken : "";
    const selectedBranch = typeof branch === "string" ? branch : state.previewBranch;
    if (
      !token ||
      !selectedBranch ||
      state.previewRepoId !== repoId ||
      state.previewToken !== token ||
      state.previewBranch !== selectedBranch
    ) {
      closeDrawer();
      toast("预览已失效：确认令牌或保护分支与当前计划不匹配，未写入任何文件。请重新预览。");
      return;
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/scaffold`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preview: false,
          preview_token: token,
          branch: selectedBranch,
        }),
      });
      closeDrawer();
      toast("接入配置已生成；保护尚未生效，保护分支以预览中的值为准。");
      await refreshCurrent();
    } catch (error) {
      state.previewToken = null;
      state.previewRepoId = null;
      state.previewBranch = null;
      toast(`写入失败，请重新预览并检查：${error instanceof Error ? error.message : String(error)}`);
    }
  }

  function evidenceStatus(item) {
    if (item === "pass") return "pass";
    if (item === "fail") return "fail";
    if (item === "attention" || item === "warn") return "attention";
    return "skip";
  }

  function buildEvidenceRows(document) {
    const rows = [];
    const admissions = document.admissions || {};
    for (const event of array(admissions.events)) {
      const baseDetail = `${eventLabel(event.type)}${event.pr ? ` · PR #${event.pr}` : ""}`;
      const result = evidenceResult(admissions.verified ? "pass" : "skip", event.at);
      rows.push({
        id: `admission-${event.seq}`,
        type: "adjudication",
        typeLabel: "裁决",
        title: `裁决事件 #${text(event.seq)}`,
        detail: [baseDetail, result.note].filter(Boolean).join(" "),
        source: "本地账本",
        observedAt: event.at,
        status: result.status,
        statusLabel: result.label,
        limitation: "控制台只展示账本事件，不在界面内验证哈希链或签名。",
        open: () => showAdmission(event.seq),
      });
    }
    const readiness = document.readiness || {};
    for (const check of array(readiness.checks)) {
      const baseDetail = readinessReason(check);
      const rawStatus = check.status === "PASS" ? "pass" : check.status === "FAIL" ? "fail" : "skip";
      const result = evidenceResult(rawStatus, readiness.generated_at);
      rows.push({
        id: `readiness-${check.name}`,
        type: "readiness",
        typeLabel: "就绪",
        title: checkLabel(check.name),
        detail: [baseDetail, result.note].filter(Boolean).join(" "),
        source: "就绪检查",
        observedAt: readiness.generated_at,
        status: result.status,
        statusLabel: result.label,
        limitation: "远程检查在本地控制台中为未运行（SKIP），不代表通过。",
        open: () => openReadinessDetail(check, readiness, result),
      });
    }
    const trust = document.trust || {};
    for (const item of array(trust.items)) {
      const rawStatus =
        item.status === "verified" ? "pass" : item.status === "invalid" ? "fail" : item.status === "present" ? "attention" : "skip";
      const baseDetail = trustNote(item);
      const result = evidenceResult(rawStatus, trust.generated_at);
      rows.push({
        id: `trust-${item.id}`,
        type: "trust",
        typeLabel: "信任",
        title: item.kind === "environment" ? "admission 环境密钥" : item.name,
        detail: [baseDetail, result.note].filter(Boolean).join(" "),
        source: item.source || "信任元数据",
        observedAt: trust.generated_at,
        status: result.status,
        statusLabel: result.label,
        limitation: "只展示元数据；不显示 secret、私钥或 token。",
        open: () => openTrustItemDetail(item, trust),
      });
    }
    return rows;
  }

  function openReadinessDetail(check, readiness, result) {
    openDrawer(checkLabel(check.name), [
      drawerSection(
        "状态",
        kv([
          ["结果", evidenceBadge({ status: result.status, statusLabel: result.label })],
          ["来源", "就绪检查"],
          ["时间", formatTime(readiness.generated_at)],
        ])
      ),
      drawerSection(
        "说明",
        el("p", {
          text: [readinessReason(check), result.note].filter(Boolean).join(" "),
        })
      ),
      drawerSection("限制", el("p", { text: "远程检查在本地控制台中为未运行（SKIP），不代表通过。界面不替代账本和 root 验证。" })),
    ]);
  }

  function openTrustItemDetail(item, trust) {
    const entries = [
      ["类型", trustKindLabel(item.kind)],
      ["状态", item.status === "present" ? "元数据存在" : item.status === "invalid" ? "无效" : item.status === "verified" ? "已验证" : "缺失"],
      ["来源", item.source],
      ["生成时间", formatTime(trust.generated_at)],
    ];
    if (item.fingerprint) entries.push(["文件摘要（非密钥指纹）", el("code", { text: item.fingerprint })]);
    if (item.role) entries.push(["角色", item.role]);
    if (item.key_rotated_at) entries.push(["密钥轮换", formatTime(item.key_rotated_at)]);
    openDrawer(item.name || "信任元数据", [
      drawerSection("元数据", kv(entries)),
      drawerSection("说明", el("p", { text: trustNote(item) })),
      drawerSection("限制", el("p", { text: "只展示元数据；控制台不读取或显示 secret、私钥或 token。" })),
    ]);
  }

  function withinEvidenceTime(observedAt, value) {
    if (value === "all") return true;
    if (!observedAt) return false;
    const time = new Date(observedAt).getTime();
    if (Number.isNaN(time)) return false;
    const age = Date.now() - time;
    if (value === "24h") return age <= 24 * 60 * 60 * 1000;
    if (value === "7d") return age <= 7 * 24 * 60 * 60 * 1000;
    return true;
  }

  function renderEvidence(document) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const protection = document.protection || {};
    const rows = buildEvidenceRows(document);
    const filters = state.evidenceFilters;
    const rowNodes = [];

    const typeChips = [
      ["all", "全部"],
      ["adjudication", "裁决"],
      ["readiness", "就绪"],
      ["trust", "信任"],
    ].map(([value, label]) =>
      el("button", {
        class: `chip${filters.type === value ? " active" : ""}`,
        type: "button",
        dataset: { evidenceType: value },
        text: label,
        onclick: (event) => {
          filters.type = value;
          event.currentTarget.parentElement
            .querySelectorAll("[data-evidence-type]")
            .forEach((node) => node.classList.toggle("active", node.dataset.evidenceType === value));
          applyFilters();
        },
      })
    );

    const statusSelect = el(
      "select",
      { class: "select", attrs: { "aria-label": "按证据状态筛选" } },
      ...[
        ["all", "全部状态"],
        ["verified", "已验证"],
        ["attention", "需注意"],
        ["unverified", "未验证"],
      ].map(([value, label]) => el("option", { value, text: label }))
    );
    statusSelect.value = filters.status;
    statusSelect.addEventListener("change", () => {
      filters.status = statusSelect.value;
      applyFilters();
    });

    const timeSelect = el(
      "select",
      { class: "select", attrs: { "aria-label": "按证据时间筛选" } },
      ...[
        ["all", "全部时间"],
        ["24h", "最近 24 小时"],
        ["7d", "最近 7 天"],
      ].map(([value, label]) => el("option", { value, text: label }))
    );
    timeSelect.value = filters.time;
    timeSelect.addEventListener("change", () => {
      filters.time = timeSelect.value;
      applyFilters();
    });

    const countNode = el("span", { class: "muted small", text: `共 ${rows.length} 条` });
    const emptyNode = el(
      "div",
      { class: "evidence-row evidence-empty", attrs: { role: "row" } },
      el(
        "span",
        { attrs: { role: "cell" } },
        el("strong", { text: "没有匹配的证据" }),
        el("small", { text: "调整筛选条件后重试。" })
      )
    );
    emptyNode.hidden = true;

    const tableNode = el(
      "div",
      { class: "evidence-table", attrs: { role: "table", "aria-label": "证据记录" } },
      el(
        "div",
        { class: "evidence-row head", attrs: { role: "row" } },
        el("span", { attrs: { role: "columnheader" }, text: "证据" }),
        el("span", { attrs: { role: "columnheader" }, text: "类型" }),
        el("span", { attrs: { role: "columnheader" }, text: "来源" }),
        el("span", { attrs: { role: "columnheader" }, text: "时间" }),
        el("span", { attrs: { role: "columnheader" }, text: "状态" }),
        el("span", { attrs: { role: "columnheader" }, text: "操作" })
      ),
      ...rows.map((row) => {
        const node = el(
          "div",
          {
            class: "evidence-row",
            attrs: { role: "row" },
            onclick: row.open,
          },
          el(
            "span",
            { attrs: { role: "cell" } },
            el("strong", { text: row.title }),
            el("small", { text: row.detail })
          ),
          el("span", { attrs: { role: "cell" }, text: row.typeLabel }),
          el("span", { attrs: { role: "cell" }, text: row.source }),
          el("span", { attrs: { role: "cell" }, text: formatTime(row.observedAt) }),
          el("span", { attrs: { role: "cell" } }, evidenceBadge(row)),
          el(
            "span",
            { attrs: { role: "cell" } },
            el("button", {
              class: "link",
              type: "button",
              text: "查看",
              attrs: { "aria-label": `查看 ${row.title}` },
            })
          )
        );
        rowNodes.push({ row, node });
        return node;
      }),
      emptyNode
    );

    function applyFilters() {
      let visible = 0;
      for (const entry of rowNodes) {
        const typeMatches = filters.type === "all" || entry.row.type === filters.type;
        const statusMatches =
          filters.status === "all" ||
          (filters.status === "verified" && entry.row.status === "pass") ||
          (filters.status === "attention" && (entry.row.status === "attention" || entry.row.status === "fail")) ||
          (filters.status === "unverified" && entry.row.status === "skip");
        const timeMatches = withinEvidenceTime(entry.row.observedAt, filters.time);
        const show = typeMatches && statusMatches && timeMatches;
        entry.node.hidden = !show;
        if (show) visible += 1;
      }
      emptyNode.hidden = visible !== 0;
      countNode.textContent = `显示 ${visible} / ${rows.length} 条`;
    }
    applyFilters();

    const summaryCards = array(document.summary).map(normalizeEvidenceItem).map((item) =>
      el(
        "article",
        { class: "summary-card" },
        evidenceBadge(item),
        el("h3", { text: item.label }),
        el("p", { text: apiText(item.detail) }),
        el("button", {
          class: "link",
          type: "button",
          text: "查看",
          onclick: () => showEvidenceSection(item.target),
        })
      )
    );

    const main = el(
      "div",
      { class: "evidence-main" },
      el(
        "div",
        { class: "summary-grid" },
        ...summaryCards
      ),
      el(
        "section",
        { class: "section panel" },
        el(
          "div",
          { class: "section-head panel-head" },
          el("div", {}, el("h3", { text: "证据记录" }), el("p", { text: "按类型、状态和时间筛选；打开行查看证明、来源与限制。" })),
          el("div", { class: "filters" }, ...typeChips)
        ),
        el(
          "div",
          { class: "filter-row" },
          el("div", { class: "filters" }, statusSelect, timeSelect),
          countNode
        ),
        tableNode
      )
    );

    const railNodes = [
      railCard("状态说明", [
        el("div", { class: "mini-row" }, statusPill("已验证", "ok"), el("span", { text: "有新鲜证明" })),
        el("div", { class: "mini-row" }, statusPill("需注意", "warn"), el("span", { text: "有缺口或已过期" })),
        el("div", { class: "mini-row" }, statusPill("未验证", "skip"), el("span", { text: "没有执行或不可用" })),
      ]),
      railCard(
        "边界",
        [el("p", { text: "界面展示证据，不替代账本、签名和 root 验证。" })],
        { quiet: true }
      ),
    ];

    const externalRail = mountContextRail(railNodes);
    append(view, [
      pageHead("证据", "证据与验证", "先查看摘要，再展开具体证据；没有新鲜证据就不显示绿色。"),
      setRepoHead(repo, [stateBadge(protection.display_state || protection.state || "in_progress")]),
      el(
        "div",
        { class: "evidence-grid" },
        main,
        externalRail ? null : el("aside", { class: "rail" }, ...railNodes)
      ),
    ]);
    updateRepoContext(
      repo,
      protection.display_state || protection.state || "in_progress",
      protection.snapshot?.checked_at
    );
    renderAreaNav("evidence");
    window.document.title = `证据 · ${repo.full_name} · Change Harness`;
  }

  async function showEvidenceSection(section) {
    const repoId = state.activeId;
    if (!repoId) return;
    try {
      if (section === "readiness") {
        const document = await apiRequest(`/api/v1/repos/${repoId}/readiness`);
        openDrawer(
          "就绪检查",
          [
            drawerSection(
              "状态",
              kv([
                ["本地", statusWord(document.local_status)],
                ["远程", statusWord(document.remote_status)],
              ])
            ),
            drawerSection(
              "检查项",
              ...array(document.checks).map((check) =>
                el(
                  "div",
                  { class: "task" },
                  el("div", { class: "task-head" }, el("div", { class: "task-title", text: checkLabel(check.name) }), checkBadge(check.status === "PASS" ? "pass" : check.status === "FAIL" ? "fail" : "skip")),
                  el("p", { class: "task-detail", text: readinessReason(check) })
                )
              )
            ),
          ]
        );
        return;
      }
      if (section === "trust") {
        const document = await apiRequest(`/api/v1/repos/${repoId}/trust`);
        openDrawer(
          "信任与凭据",
          [
            drawerSection("说明", el("p", { text: "只显示元数据，不显示密钥值。" })),
            drawerSection(
              "凭据",
              ...array(document.items).map((item) =>
                el(
                  "div",
                  { class: "task" },
                  el("div", { class: "task-head" }, el("div", { class: "task-title", text: item.name }), checkBadge(item.status === "present" ? "skip" : item.status === "verified" ? "pass" : "skip")),
                  el("p", { class: "task-detail", text: `${item.kind} · ${item.source}` })
                )
              )
            ),
          ]
        );
        return;
      }
      const document = await apiRequest(`/api/v1/repos/${repoId}/admissions`);
      openDrawer(
        "裁决与账本",
        [
          notice("未验证", "账本事件来自本地工作树或 ledger 分支；控制台尚未验证哈希链或签名。", "warn"),
          drawerSection(
            "最近事件",
            array(document.events).length
              ? table(
                  ["序号", "类型", "PR", "时间"],
                  array(document.events)
                    .slice()
                    .reverse()
                    .map((event) => [
                      el("button", {
                        class: "table-link",
                        type: "button",
                        text: String(event.seq ?? "—"),
                        onclick: () => showAdmission(event.seq),
                      }),
                      eventLabel(event.type),
                      text(event.pr),
                      formatTime(event.at),
                    ])
                )
              : el("p", { text: "暂无账本事件。" })
          ),
        ]
      );
    } catch (error) {
      toast(error instanceof Error ? error.message : String(error));
    }
  }

  async function showAdmission(seq) {
    const repoId = state.activeId;
    if (!repoId) return;
    try {
      const document = await apiRequest(`/api/v1/repos/${repoId}/admissions/${seq}`);
      const event = document.event || {};
      openDrawer(
        `裁决 #${event.seq ?? seq}`,
        [
          drawerSection(
            "事件",
            kv([
              ["类型", eventLabel(event.type)],
              ["PR", event.pr],
              ["许可", el("code", { text: text(event.permit_id) })],
              ["时间", formatTime(event.at)],
            ])
          ),
          drawerSection(
            "证据",
            kv([
              ["结果树", el("code", { text: text(event.result_tree_sha) })],
              ["合并提交", el("code", { text: text(event.merge_commit_sha) })],
              ["报告摘要", el("code", { text: text(event.report_digest) })],
              ["证据摘要", el("code", { text: text(event.evidence_bundle_digest) })],
            ])
          ),
          notice("未验证", "该事件尚未在界面内验证哈希链或签名。", "warn"),
        ]
      );
    } catch (error) {
      toast(error instanceof Error ? error.message : String(error));
    }
  }

  function repoNextAction(summary) {
    const value = summary.protection_display || summary.protection_state || "in_progress";
    if (value === "protected") return "查看证据";
    if (value === "attention") return "修复阻塞";
    if (value === "pending_verification") return "完成验证";
    if (value === "unconfigured") return "开始接入";
    if (value === "self-hosted") return "查看说明";
    return "继续接入";
  }

  function repoNextHash(summary) {
    const value = summary.protection_display || summary.protection_state || "in_progress";
    const repoId = summary.repo.repo_id;
    if (value === "protected") return `#/r/${repoId}/evidence`;
    if (value === "self-hosted") return "#/help";
    return `#/r/${repoId}/setup`;
  }

  function renderRepos(document) {
    const view = $("view");
    clear(view);
    const repos = array(document.repos);
    const query = el("input", {
      id: "repo-search",
      class: "input",
      type: "search",
      placeholder: "搜索仓库",
      attrs: { "aria-label": "搜索仓库" },
    });
    const statusFilter = el(
      "select",
      { class: "select", attrs: { "aria-label": "按保护状态筛选" } },
      ...[
        ["all", "全部状态"],
        ["protected", "保护已生效"],
        ["attention", "需要处理"],
        ["pending_verification", "待验证"],
        ["in_progress", "配置中"],
        ["unconfigured", "未配置"],
        ["self-hosted", "维护者实例"],
      ].map(([value, label]) => el("option", { value, text: label }))
    );
    const countNode = el("span", { class: "muted small", text: `共 ${repos.length} 个仓库` });
    const emptyNode = el(
      "div",
      { class: "repo-table-row repo-empty", attrs: { role: "row" } },
      el(
        "span",
        { attrs: { role: "cell" } },
        el("strong", { text: "没有匹配的仓库" }),
        el("small", { text: "调整搜索或状态筛选后重试。" })
      )
    );
    emptyNode.hidden = true;
    const rowNodes = [];

    const table = el(
      "div",
      { class: "repo-table", attrs: { role: "table", "aria-label": "仓库列表" } },
      el(
        "div",
        { class: "repo-table-row head", attrs: { role: "row" } },
        el("span", { attrs: { role: "columnheader" }, text: "仓库" }),
        el("span", { attrs: { role: "columnheader" }, text: "状态" }),
        el("span", { attrs: { role: "columnheader" }, text: "最近检查" }),
        el("span", { attrs: { role: "columnheader" }, text: "下一步" }),
        el("span", { attrs: { role: "columnheader" }, text: "操作" })
      ),
      ...repos.map((summary) => {
        const value = summary.protection_display || summary.protection_state || "in_progress";
        const row = el(
          "div",
          { class: "repo-table-row", attrs: { role: "row" } },
          el(
            "span",
            { attrs: { role: "cell" } },
            el("strong", { text: summary.repo.full_name }),
            el("small", { text: summary.repo.display_name })
          ),
          el("span", { attrs: { role: "cell" } }, stateBadge(value)),
          el("span", { attrs: { role: "cell" }, text: formatTime(summary.last_checked) }),
          el("span", { attrs: { role: "cell" }, text: repoNextAction(summary) }),
          el(
            "span",
            { class: "row-actions", attrs: { role: "cell" } },
            el("button", {
              class: "btn btn-ghost btn-small",
              type: "button",
              text: "打开",
              onclick: () => navigate(repoNextHash(summary)),
            }),
            el("button", {
              class: "btn btn-ghost btn-small",
              type: "button",
              text: "移除",
              onclick: () => forgetRepo(summary.repo.repo_id, summary.repo.full_name),
            })
          )
        );
        rowNodes.push({ summary, value, node: row });
        return row;
      }),
      emptyNode
    );

    function applyFilters() {
      const needle = query.value.trim().toLowerCase();
      const status = statusFilter.value;
      let visible = 0;
      for (const entry of rowNodes) {
        const name = `${entry.summary.repo.full_name} ${entry.summary.repo.display_name}`.toLowerCase();
        const matchQuery = !needle || name.includes(needle);
        const matchStatus = status === "all" || entry.value === status;
        const show = matchQuery && matchStatus;
        entry.node.hidden = !show;
        if (show) visible += 1;
      }
      emptyNode.hidden = visible !== 0;
      countNode.textContent = `显示 ${visible} / ${repos.length} 个仓库`;
    }
    query.addEventListener("input", applyFilters);
    statusFilter.addEventListener("change", applyFilters);

    append(view, [
      pageHead("仓库", "全部仓库", "选择一个仓库并查看当前需要处理的事项；切换仓库不会改变授权。"),
      el(
        "section",
        { class: "section panel" },
        el(
          "div",
          { class: "section-head panel-head" },
          el("div", {}, el("h3", { text: "仓库" }), el("p", { text: "本地模式仅显示当前工作区注册的检出。" })),
          el(
            "div",
            { class: "panel-actions" },
            el("button", { class: "btn btn-ghost btn-small", type: "button", text: "清理失效检出", onclick: pruneWorkspace }),
            el("button", { class: "btn btn-primary btn-small", type: "button", text: "添加仓库", onclick: openAddRepo })
          )
        ),
        repos.length
          ? el(
              "div",
              {},
              el("div", { class: "filter-row" }, el("div", { class: "filters" }, query, statusFilter), countNode),
              table
            )
          : el(
              "div",
              { class: "empty" },
              el("h2", { text: "暂无仓库" }),
              el("p", { text: "添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。" }),
              el("button", { class: "btn btn-primary", type: "button", text: "添加仓库", onclick: openAddRepo })
            )
      ),
    ]);
    if (repos.length) applyFilters();
    setContextBar({
      kicker: "工作区",
      title: "全部仓库",
      status: "只读",
      tone: "info",
      meta: `本地工作区 · ${repos.length} 个仓库`,
    });
    renderAreaNav("repos");
    window.document.title = "全部仓库 · Change Harness";
  }

  function openSeatHandoff(seat, repoId) {
    openDrawer(seat?.seat ? `评审席位：${seat.seat}` : "注册评审席位与公钥", [
      drawerSection(
        "在页面完成注册",
        el(
          "ol",
          { class: "steps" },
          el("li", { text: "进入接入步骤 2 的“Reviewer 部署与席位”。" }),
          el("li", { text: "选择 assurance（默认 triple 3 席；dual 为 2 个自动评审席）以及每席 Provider 与 Runner。" }),
          el("li", { text: "云 API 填写对应 API key（密码输入框）；reviewer 密钥会在预览时自动生成或复用，无需手动填写或替换公钥。" }),
          el("li", { text: "每个席位仍需测试与 root 离线签名；完成后重新检查状态。" })
        )
      ),
      drawerSection(
        "不会做什么",
        el("p", {
          text:
            "本页不会创建 root/App、不会接收私钥、不会修改评审策略；API key 仅保存在本页内存，不写入计划。",
        })
      ),
      drawerSection(
        "继续",
        el("p", { text: "打开注册页面后不会自动写入任何文件；需要先预览并确认。" }),
        el("button", {
          class: "btn btn-primary btn-small",
          type: "button",
          text: "打开 Reviewer 部署与席位",
          onclick: () => {
            closeDrawer();
            if (repoId) navigate(`#/r/${repoId}/setup?step=identity`);
            else refreshCurrent();
          },
        })
      ),
    ]);
  }

  function renderTrust(document, setupDocument) {
    const view = $("view");
    clear(view);
    const repo = document.repo || setupDocument?.repo || {};
    const reviewers = !isErrorDocument(setupDocument) ? setupDocument?.reviewers || {} : {};
    const seats = array(reviewers.seats);
    const readySeats = seats.filter((seat) => seat?.state === "ready").length;
    const overall = reviewers.overall_state;
    const assurance = normalizeReviewerAssurance(reviewers.assurance);
    const assuranceMeta = reviewerAssuranceMeta(assurance);
    const requiredSeats = Number(
      reviewers.required_seats || seats.length || assuranceMeta.seats.length
    );
    const policy = document.policy || null;
    const revocations = document.revocations || {};
    const items = array(document.items);
    const publicKeys = items.filter((item) => item.kind === "public-key");
    const apps = items.filter((item) => item.kind === "app");
    const environment = items.find((item) => item.kind === "environment");

    const seatCards = seats.map((seat) =>
      el(
        "article",
        { class: "seat", dataset: { assurance, seat: String(seat.seat || "") } },
        el(
          "div",
          {},
          el("strong", {
            text: `${reviewerSeatLabel(seat.seat, assurance)} · ${seat.seat || "reviewer"}`,
          }),
          badge(reviewerStateLabel(seat.state), reviewerStateTone(seat.state))
        ),
        el("p", { text: `负责人：${seat.owner || seat.principal || "未注册"}` }),
        el("p", {
          text: `公钥：${seat.key_present ? "已导入" : "未导入"} · 测试：${reviewerStateLabel(seat.state)}`,
        }),
        el("p", { class: "muted small", text: reviewerTestFeedback(seat) }),
        el("button", {
          class: "link",
          type: "button",
          text: "查看/注册公钥",
          onclick: () => openSeatHandoff(seat, repo.repo_id),
        })
      )
    );

    const seatsPanel = el(
      "section",
      { class: "section panel" },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("h3", { text: "评审席位（Reviewer）" }),
          el(
            "p",
            {
              text:
                assurance === "dual"
                  ? `dual：2 个自动评审席（Provider 可选），已列出 ${seats.length} 席，${readySeats} 席已就绪；R2 最低 2 席，C0 仍需要 3 席并在 dual 下受阻。Reviewer 部署在接入步骤 2 页面完成，不自动创建 human/import 席位。`
                  : `triple（默认）：3 个独立评审席，已列出 ${seats.length} 席，${readySeats} 席已就绪；R2 最低 2 席，C0 需要 3-of-3。Reviewer 部署在接入步骤 2 页面完成。`,
            }
          )
        ),
        el(
          "div",
          { class: "panel-actions" },
          overall ? badge(reviewerStateLabel(overall), reviewerStateTone(overall)) : null,
          el("button", {
            class: "btn btn-ghost btn-small",
            type: "button",
            text: "配置 Reviewer 部署",
            onclick: () => openSeatHandoff(null, repo.repo_id),
          })
        )
      ),
      assurance === "dual"
        ? el(
            "div",
            { class: "reviewer-c0-blocked" },
            notice("C0 在 dual 模式下受阻", REVIEWER_C0_DUAL_NOTE, "warn")
          )
        : null,
      seats.length < requiredSeats
        ? notice(
            "评审席位不足",
            `当前 ${seats.length} 席；${assurance} assurance 需要 ${requiredSeats} 席。请通过接入步骤 2 的 Reviewer 部署与席位页面确认计划，完成后重新检查。`,
            "warn"
          )
        : null,
      el("div", { class: "seat-grid", dataset: { assurance } }, ...seatCards),
      el(
        "div",
        { class: "panel-actions reviewer-trust-actions" },
        el("button", {
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "打开 Reviewer 公钥与席位",
          onclick: () => {
            if (repo.repo_id) navigate(`#/r/${repo.repo_id}/setup?step=identity`);
            else refreshCurrent();
          },
        })
      )
    );

    const policyEntries = policy
      ? [
          ["策略文件", policy.name],
          ["Root 指纹", policy.root_fingerprint],
          ["epoch", policy.epoch],
          ["生效时间", policy.valid_from ? formatTime(policy.valid_from) : null],
          ["失效时间", policy.valid_until ? formatTime(policy.valid_until) : null],
          ["证据摘要", policy.evidence_digest],
          ["许可摘要", policy.permit_digest],
          ["占位符", policy.placeholders ? "仍存在 REPLACE_WITH 占位符" : null],
        ]
      : [];
    const revocationEntries = [
      ["吊销 epoch", revocations.epoch],
      ["吊销数量", revocations.revoked_count],
      ["来源", revocations.source],
      ["错误", revocations.error],
    ];

    const rootPanel = el(
      "section",
      { class: "section panel" },
      el(
        "div",
        { class: "section-head panel-head" },
        el("div", {}, el("h3", { text: "Root 与信任锚" }), el("p", { text: "只展示公开元数据；签名验证与 root 变更通过终端交接完成。" }))
      ),
      policy
        ? kvRows(policyEntries)
        : notice("尚未配置 root 策略", "root/lightweight-policy.json 或 root/trust-policy.json 不存在。", "warn"),
      el(
        "div",
        { class: "subsection" },
        el("h4", { text: "吊销状态" }),
        kvRows(revocationEntries)
      ),
      el(
        "div",
        { class: "subsection" },
        el("h4", { text: "公钥文件" }),
        publicKeys.length
          ? el(
              "ul",
              { class: "check-list" },
              ...publicKeys.map((item) =>
                el(
                  "li",
                  {},
                  el(
                    "div",
                    {},
                    el("strong", { text: item.name }),
                    el("p", { text: item.fingerprint ? `文件摘要：${item.fingerprint}` : "文件缺失" })
                  ),
                  statusPill(item.status === "present" ? "存在" : "缺失", item.status === "present" ? "info" : "muted")
                )
              )
            )
          : el("p", { class: "muted small", text: "尚未发现公钥文件。" })
      )
    );

    const policyPanel = el(
      "section",
      { class: "section panel trust-boundary" },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("h3", { text: "实例级策略" }),
          el(
            "p",
            {
              text: "评审策略、席位注册表、常设授权等实例级就绪状态在实例运维查看；本页只保留仓库级信任元数据与交接入口。",
            }
          )
        ),
        el("button", {
          class: "btn btn-ghost btn-small",
          type: "button",
          text: "查看实例运维",
          onclick: () => navigate(`#/r/${repo.repo_id}/operations`),
        })
      )
    );

    const credentialItems = [
      ...apps.map((item) => {
        const placeholder = isPlaceholder(item.name) || isPlaceholder(item.app_id);
        return {
          title: item.name,
          detail: `${item.role || item.kind} · ${item.source || "root/apps.yaml"}${
            placeholder ? " · 仍需替换 REPLACE_WITH 占位符" : ""
          }`,
          status: placeholder ? "placeholder" : item.status === "present" ? "present" : "absent",
        };
      }),
      ...(environment
        ? [
            {
              title: "admission 环境密钥",
              detail: diagnosticText(environment.note, "只展示引用与状态。"),
              status: environment.status === "present" ? "present" : "unknown",
            },
          ]
        : []),
    ];
    const credentialPill = (statusValue) => {
      if (statusValue === "placeholder") return statusPill("占位符", "warn");
      if (statusValue === "present") return statusPill("存在", "ok");
      if (statusValue === "unknown") return statusPill("未验证", "muted");
      return statusPill("缺失", "muted");
    };
    const credentialsPanel = el(
      "section",
      { class: "section panel" },
      el(
        "div",
        { class: "section-head panel-head" },
        el("div", {}, el("h3", { text: "凭据与轮换" }), el("p", { text: "只展示引用、存在状态与轮换时间，不显示 secret 或私钥。" }))
      ),
      credentialItems.length
        ? el(
            "ul",
            { class: "check-list" },
            ...credentialItems.map((item) =>
              el(
                "li",
                {},
                el("div", {}, el("strong", { text: item.title }), el("p", { text: item.detail })),
                credentialPill(item.status)
              )
            )
          )
        : el("p", { class: "muted small", text: "尚未发现凭据元数据。" }),
      notice(
        "远程校验未启用",
        diagnosticText(document.coverage?.note, "远程 App 与环境密钥校验未启用；控制台不读取 token。"),
        "info"
      )
    );

    append(view, [
      pageHead("信任与权限", "仓库信任配置", "查看评审席位、Root、仓库信任元数据与凭据边界；敏感变更通过交接完成。"),
      setRepoHead(repo, [stateBadge(setupDocument?.protection?.display_state || setupDocument?.protection?.state || "in_progress")]),
      el(
        "div",
        { class: "trust-grid" },
        seatsPanel,
        rootPanel,
        policyPanel,
        credentialsPanel
      ),
    ]);
    mountContextRail([
      railCard("评审席位", [
        el("div", { class: "mini-row" }, el("span", { text: "已就绪席位" }), el("strong", { text: `${readySeats} / 3` })),
        el("div", { class: "mini-row" }, el("span", { text: "已列出席位" }), el("strong", { text: String(seats.length) })),
        el("button", { class: "link", type: "button", text: "添加席位（交接）", onclick: () => openSeatHandoff(null) }),
      ]),
      railCard("安全边界", [el("p", { text: "Root/secret 变更在终端或浏览器完成；控制台不接收私钥或 passphrase。" })], {
        quiet: true,
      }),
    ]);
    updateRepoContext(
      repo,
      setupDocument?.protection?.display_state || setupDocument?.protection?.state || "in_progress",
      setupDocument?.protection?.snapshot?.checked_at
    );
    renderAreaNav("trust");
    window.document.title = `信任与权限 · ${repo.full_name || "仓库"} · Change Harness`;
  }

  function instanceCheckList(checks) {
    return el(
      "ul",
      { class: "check-list" },
      ...checks.map((check) =>
        el(
          "li",
          {},
          el(
            "div",
            {},
            el("strong", { text: r3CheckLabel(check.id) }),
            el("p", { text: diagnosticText(check.detail, "实例检查未通过；请在终端运行 ch doctor 获取诊断。") }),
            check.fix ? el("p", { text: `修复：${diagnosticText(check.fix, "请重新检查或在终端运行 ch doctor。")}` }) : null
          ),
          checkBadge(check.status === "pass" ? "pass" : check.status === "skip" ? "skip" : "fail")
        )
      )
    );
  }

  function renderOperations(metaDocument, r3Document) {
    const view = $("view");
    clear(view);
    const meta = isErrorDocument(metaDocument) ? {} : metaDocument || {};
    const r3 = isErrorDocument(r3Document) ? null : r3Document;
    const checks = array(r3?.checks);
    const canaryChecks = checks.filter((check) => String(check.id).includes("canary"));
    const policyChecks = checks.filter((check) =>
      ["config", "config_autonomy", "profile", "required_check", "authority", "authority_ceiling", "root_policy", "distribution", "distribution_source"].includes(
        check.id
      )
    );

    const r3Panel = el(
      "section",
      { class: "section panel" },
      el(
        "div",
        { class: "section-head panel-head" },
        el(
          "div",
          {},
          el("h3", { text: "R3 激活状态" }),
          el("p", { text: "Change Harness 实例的离线就绪预检；不是用户应用的 CI/CD 或部署状态。" })
        ),
        r3 ? statusPill(r3.ready ? "已就绪" : "未就绪", r3.ready ? "ok" : "warn") : statusPill("暂不可用", "muted")
      ),
      r3
        ? el(
            "div",
            {},
            r3.live
              ? notice("R3 已声明上线", "实例报告 R3 已激活；请以实例发布记录为准。", "info")
              : notice("离线预检", "该预检不表示 R3 已上线；只读取本地实例数据，未访问网络。", "info"),
            checks.length ? instanceCheckList(checks) : el("p", { class: "muted small", text: "没有可用的检查项。" })
          )
        : notice("实例就绪信息暂不可用", "请重新检查，或在终端运行 ch doctor 获取诊断。", "danger")
    );

    const canaryPanel = canaryChecks.length
      ? el(
          "section",
          { class: "section panel" },
          el(
            "div",
            { class: "section-head panel-head" },
            el("div", {}, el("h3", { text: "Canary" }), el("p", { text: "最近一次正/反验证的实例级状态。" }))
          ),
          instanceCheckList(canaryChecks)
        )
      : null;

    const policyPanel = policyChecks.length
      ? el(
          "section",
          { class: "section panel" },
          el(
            "div",
            { class: "section-head panel-head" },
            el("div", {}, el("h3", { text: "策略与配置" }), el("p", { text: "策略版本、验证配置与分发来源的实例级状态。" }))
          ),
          instanceCheckList(policyChecks)
        )
      : null;

    const infoPanel = el(
      "section",
      { class: "section panel" },
      el(
        "div",
        { class: "section-head panel-head" },
        el("div", {}, el("h3", { text: "实例信息" }), el("p", { text: "本地控制台与实例版本、绑定和安全边界。" }))
      ),
      isErrorDocument(metaDocument)
        ? notice("实例信息暂不可用", "请重新检查，或在终端运行 ch doctor 获取诊断。", "danger")
        : kvRows([
            ["工具版本", meta.tool?.version],
            ["API 版本", meta.api?.version],
            ["本地绑定", meta.security?.bind],
            ["只读", meta.api?.read_only ? "是" : "否"],
            ["网络", meta.api?.network ? "已启用" : "关闭"],
            ["浏览器接收密钥", meta.security?.secrets_in_browser ? "是" : "否"],
            ["仓库写入", meta.security?.writes_repository === "explicit-preview" ? "仅显式预览确认" : meta.security?.writes_repository],
            ["接入配置生成", meta.capabilities?.actions ? "可用" : "不可用"],
          ])
    );

    append(view, [
      pageHead("实例运维", "Change Harness 实例", "实例级就绪与安全状态；不描述用户应用的 CI/CD 或部署。"),
      notice(
        "实例级信息",
        "本页仅适用于 Change Harness 实例本身；仓库级保护状态请查看概览与证据。",
        "info"
      ),
      el(
        "div",
        { class: "ops-grid" },
        r3Panel,
        infoPanel,
        canaryPanel,
        policyPanel
      ),
    ]);
    mountContextRail([
      railCard("实例范围", [
        el("p", { text: "R3、canary、策略与版本均为 Change Harness 实例级信息。" }),
        el("p", { class: "muted small", text: "不描述用户应用的 CI/CD、发布或回滚状态。" }),
      ]),
      railCard("边界", [el("p", { text: "本页只读；控制台不读取 token，也不触发发布或回滚。" })], {
        quiet: true,
      }),
    ]);
    setContextBar({
      kicker: "实例",
      title: "Change Harness 实例",
      status: "只读",
      tone: "info",
      meta: "实例级运维",
    });
    renderAreaNav("operations");
    window.document.title = "实例运维 · Change Harness";
  }

  async function renderHelp() {
    const view = $("view");
    clear(view);
    let meta;
    try {
      meta = await apiRequest("/api/v1/meta");
    } catch (error) {
      view.append(notice("帮助不可用", "请重新检查，或在终端运行 ch ui 重新打开控制台。", "danger"));
      return;
    }
    const docs = Object.entries(meta.docs || {}).map(([name, url]) =>
      el("a", { class: "btn btn-ghost btn-small", href: url, target: "_blank", rel: "noreferrer", text: docLabel(name) })
    );
    view.append(
      pageHead("帮助", "帮助与术语", "版本、安全边界和文档。"),
      el(
        "section",
        { class: "section" },
        kv([
          ["版本", meta.tool?.version],
          ["API", meta.api?.base],
          ["绑定", meta.security?.bind],
          ["令牌", meta.security?.token_required ? "需要；通过 URL 片段传入并保存在浏览器 sessionStorage" : "不需要"],
          ["仓库写入", "默认只读；接入配置生成需预览确认"],
          ["网络", "关闭"],
          ["保护快照", "本地观测缓存，不是签名授权；真正保护由 GitHub check/root/ledger 执行"],
        ])
      ),
      el(
        "section",
        { class: "section" },
        el("div", { class: "section-head" }, el("div", {}, el("h3", { text: "术语" }))),
        el("p", { text: "裁决、许可、账本、回执、凭据、根密钥；技术标识符和命令保留英文。" })
      ),
      el(
        "section",
        { class: "section" },
        el(
          "div",
          { class: "section-head" },
          el("div", {}, el("h3", { text: "接入表单术语" }))
        ),
        kv([
          ["Agent", "评审代理的可读标识，用于生成交接命令和公钥文件名。"],
          ["Principal", "评审席的签名主体（例如 agent:primary 或 human:name），必须唯一。"],
          ["供应商（vendor）", "评审代理或模型的提供方；各评审席必须互不相同。"],
          ["模型族（model_family）", "模型家族或版本组；各评审席必须互不相同。"],
          ["框架（framework）", "代理运行框架；各评审席必须互不相同。"],
          ["上下文（context）", "运行环境、租户或提示上下文；各评审席必须互不相同。"],
          [
            "Harness SHA",
            "已审计的 Change Harness 发行提交（40 位小写十六进制），用于固定 base-ref caller；不是目标仓库 HEAD。",
          ],
        ])
      ),
      el("section", { class: "section" }, el("div", { class: "chip-row" }, ...docs))
    );
    setContextBar({
      kicker: "帮助",
      title: "帮助与术语",
      status: null,
      meta: "版本、安全边界与文档",
    });
    renderAreaNav("help");
    window.document.title = "帮助 · Change Harness";
  }

  function checkLabel(value) {
    const labels = {
      profile: "验证配置",
      "root-instance": "Root 实例",
      "template-identity": "模板身份",
      "live-root-identity": "Root 产物身份",
      repository: "仓库",
      "environment-secrets": "环境密钥",
      "ledger-branch": "账本分支",
      "workflow-pins": "workflow 固定版本",
      cosign: "cosign 签名",
    };
    const label = labels[value];
    if (label) return label;
    const raw = String(value || "");
    return raw && !/[A-Za-z]{3,}/.test(raw) ? raw : "就绪检查";
  }

  function eventLabel(value) {
    const labels = { MERGED: "已合并", CONSUMED: "已消费", FAILED: "失败", REFUSED: "已拒绝", ALLOW: "允许", BLOCK: "阻止" };
    return labels[String(value || "").toUpperCase()] || "账本事件";
  }

  function docLabel(value) {
    const labels = {
      readme: "README",
      install: "安装",
      consumer_root: "消费者 Root",
      github_app_setup: "GitHub App 设置",
    };
    return labels[value] || value;
  }

  function apiText(value) {
    if (value === null || value === undefined) return "";
    const text = String(value);
    const labels = {
      "no self-hosted marker; treating this tree as a consumer deployment": "未标记为维护者实例；按普通仓库处理",
      "profile loads and defines static/tests phases, verify/merge cadences, and R0/R1 risks": "验证配置可加载，包含 static/tests 阶段、verify/merge 节奏和 R0/R1 风险",
      "no root/*.example.* templates found to check": "没有找到 root/*.example.* 模板可检查",
      "no live root artifacts to check": "没有可检查的 Root 产物",
      "repository is acme/demo": "仓库是 acme/demo",
      "change-harness.yaml is present": "change-harness.yaml 已存在",
      "change-harness.yaml is missing": "缺少 change-harness.yaml",
      "no protection snapshot": "尚未生成保护快照",
      "protection snapshot expired": "保护快照已过期",
      "protection snapshot is incomplete": "保护快照不完整",
      "all required checks passed": "所有必需检查通过",
      "root policy is not configured": "尚未配置 root 策略",
      "root signature bundle or public key is not configured": "尚未配置 root 签名包或公钥",
      "root policy still contains REPLACE_WITH placeholders": "root 策略仍包含 REPLACE_WITH 占位符",
      "root signature verified and document matches": "root 签名已验证且文档一致",
      "no token; remote checks were not run": "没有令牌；未运行远程检查",
      "name/value verification requires ch doctor with a read-only token; this console never reads one": "名称/值校验需要只读令牌运行 ch doctor；控制台不会读取令牌。",
      "Remote App and environment-secret verification is skipped; the console never reads a token.": "远程 App 与环境密钥校验已跳过；控制台不会读取令牌。",
      "present in the root inventory; remote verification is skipped": "存在于 Root 清单；远程校验已跳过。",
      "no root/apps.yaml; create the adjudicator and merger apps": "没有 root/apps.yaml；请创建 adjudicator 与 merger App。",
      "no lightweight-policy.json or trust-policy.json": "没有 lightweight-policy.json 或 trust-policy.json。",
      "REPLACE_WITH placeholders remain; the policy is not usable": "仍有 REPLACE_WITH 占位符；策略不可用。",
      "public policy metadata; signatures are not verified here": "公开策略元数据；此处不验证签名。",
      "file digest, not a key fingerprint": "文件摘要，不是密钥指纹。",
      "root/revocations.json is unreadable": "root/revocations.json 无法读取。",
      "identity_pending": "待公钥",
      "test_pending": "待测试",
      "registry_pending": "待 root 签名",
      "canary_pending": "待 live canary",
      "remote environment and secrets passed": "远程环境与密钥通过",
      "required check and settings are converged": "required check 与设置已收敛",
      "no canary report": "没有 canary 报告",
      "change-harness.yaml loads": "change-harness.yaml 可加载",
      "profile ceiling=R3 and R3 risk map exists": "验证配置声明 R3 上限并包含 R3 风险映射",
      "profile does not declare autonomy_ceiling R3 and an R3 risk map": "验证配置没有声明 R3 上限和 R3 风险映射",
      "change-harness/verdict is not in required_checks": "required_checks 中没有 change-harness/verdict",
      "verdict is in required_checks": "required_checks 中包含 verdict",
      "root/authority.yaml loads": "root/authority.yaml 可加载",
      "root/authority.yaml is missing": "缺少 root/authority.yaml",
      "current_risk_ceiling=R3": "当前风险上限为 R3",
      "root/seat-registry.json is missing or has the wrong schema": "缺少 root/seat-registry.json 或 schema 不正确",
      "root/standing-grants.json is missing or has the wrong schema": "缺少 root/standing-grants.json 或 schema 不正确",
      "root/hidden-tests.json is missing or invalid": "缺少 root/hidden-tests.json 或内容无效",
      "root/lightweight-policy.json is missing": "缺少 root/lightweight-policy.json",
      "no MECHANISM_TOKEN reference in workflows": "workflow 中没有 MECHANISM_TOKEN 引用",
      "no private harness source reference": "没有引用私有 harness 源码",
      "R3 canary report is missing": "缺少 R3 canary 报告",
      "positive and negative canary passed": "正/反 canary 均已通过",
      "run ch bootstrap for this repository": "运行 ch bootstrap",
      "fix change-harness.yaml": "修复 change-harness.yaml",
      "set mode: enforce and autonomy: R3 after root approval": "在 root 批准后设置 mode: enforce、autonomy: R3",
      "update the profile and have it reviewed": "更新验证配置并完成评审",
      "run the Adoption Planner apply step": "运行采纳计划的应用步骤",
      "run the consumer root scaffold": "运行消费者 root 脚手架",
      "root must raise the ceiling in a root-signed policy": "root 必须在已签名的策略中提高上限",
      "use 3 seats with 2-of-3 and explicit waivers": "使用 3 个评审席、2-of-3 和显式 waiver",
      "fix root/review-policy.json": "修复 root/review-policy.json",
      "add the three-seat 2-of-3 policy": "添加三席 2-of-3 策略",
      "generate and root-sign the three-seat registry": "生成并由 root 签名三席注册表",
      "root-sign the registry": "由 root 签名注册表",
      "root-sign a time-bounded R3 standing grant": "由 root 签名有时限的 R3 常设授权",
      "root-sign the grant": "由 root 签名授权",
      "bind the private hidden-test repo/artifact and test IDs": "绑定私有隐藏测试仓库/产物和测试 ID",
      "fill and root-sign the policy": "填写并由 root 签名策略",
      "commit the public root key only": "只提交公共 root 公钥",
      "use the public distribution Action, not a private source token": "使用公开分发 Action，不要使用私有源码令牌",
      "generate the workflow against the public Action": "按公开 Action 重新生成 workflow",
      "run R3 positive/negative/replay/hidden-test canaries": "运行 R3 正例、反例、重放和隐藏测试 canary",
      "run the R3 canaries": "运行 R3 canary",
    };
    if (labels[text]) return labels[text];
    let match = text.match(/^mode=(.+) autonomy=(.+); R3 requires enforce\/R3$/);
    if (match) return `模式=${match[1]}，自治=${match[2]}；R3 需要 enforce/R3`;
    match = text.match(/^current_risk_ceiling=(.+); R3 is not authorized$/);
    if (match) return `当前风险上限=${match[1]}；R3 未获授权`;
    match = text.match(/^当前保护未通过：(.+)。$/);
    if (match) return `当前保护未通过：${apiText(match[1])}。`;
    match = text.match(/^(\d+)\/2 App\(s\) with id and installation in root\/apps\.yaml$/);
    if (match) return `root/apps.yaml 中 ${match[1]}/2 个 App 具有 ID 与安装 ID`;
    match = text.match(/^failed checks: (.+)$/);
    if (match) return `失败检查：${match[1]}`;
    match = text.match(/^unverified checks: (.+)$/);
    if (match) return `未验证检查：${match[1]}`;
    match = text.match(/^setup checks still pending: (.+)$/);
    if (match) return `接入检查仍未完成：${match[1]}`;
    match = text.match(/^remote readiness is (.+), not PASS$/);
    if (match) return `远程就绪为 ${match[1]}，不是通过`;
    match = text.match(/^settings still need to be applied: (.+)$/);
    if (match) return `设置仍需应用：${match[1]}`;
    match = text.match(/^settings blockers: (.+)$/);
    if (match) return `设置阻塞：${match[1]}`;
    match = text.match(/^missing reviewer seat: (.+)$/);
    if (match) return `尚未注册评审席 ${match[1]}`;
    match = text.match(/^([a-z_]+)：(.*)$/);
    if (match) {
      const reviewerStates = {
        identity_pending: "待公钥",
        test_pending: "待测试",
        test_failed: "测试失败",
        registry_pending: "待 root 签名",
        canary_pending: "待 live canary",
        canary_failed: "canary 失败",
        blocked: "受阻",
      };
      if (reviewerStates[match[1]]) return `${reviewerStates[match[1]]}：${apiText(match[2])}`;
    }
    return text;
  }

  async function pruneWorkspace() {
    if (!window.confirm("只移除路径已不存在的工作区条目；不会删除任何文件。继续？")) return;
    try {
      const result = await apiRequest("/api/v1/workspace/prune", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ missing: true }),
      });
      toast(`已清理 ${array(result.removed).length} 个失效检出`);
      await loadWorkspace();
    } catch (error) {
      toast(error instanceof Error ? error.message : String(error));
    }
  }

  async function forgetRepo(repoId, name) {
    if (!window.confirm(`从工作区移除 ${name}？不会删除本地文件。`)) return;
    try {
      await apiRequest("/api/v1/workspace/forget", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_id: repoId }),
      });
      toast("已从工作区移除");
      await loadWorkspace();
    } catch (error) {
      toast(error instanceof Error ? error.message : String(error));
    }
  }

  async function refreshCurrent() {
    try {
      await loadWorkspace();
    } catch (error) {
      setFatalFromError(error, "无法读取仓库");
    }
  }

  async function refreshProtection(repoId, button = null) {
    const original = button ? button.textContent : null;
    if (button) {
      button.disabled = true;
      button.textContent = "正在运行保护检查…";
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/protection/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({})
      });
      closeDrawer();
      state.setupStep = null;
      toast("保护检查已更新");
      await refreshCurrent();
    } catch (error) {
      toast(`保护检查失败：${error instanceof Error ? error.message : String(error)}`);
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  async function verifyReviewer(repoId, seat, button = null) {
    const original = button ? button.textContent : null;
    state.reviewerVerifyError = null;
    if (button) {
      button.disabled = true;
      button.textContent = "正在调用真实 reviewer…";
    }
    try {
      const result = await apiRequest(`/api/v1/repos/${repoId}/actions/reviewers/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seat })
      });
      if (!result || result.ok !== true) {
        const details = array(result?.errors).concat(array(result?.warnings)).join("；");
        throw new Error(details || "reviewer 验证未通过");
      }
      toast("reviewer 验证已通过");
      closeDrawer();
      state.setupStep = null;
      await refreshCurrent();
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      state.reviewerVerifyError = { seat, message };
      toast(`reviewer 验证失败：${message}`);
      try {
        await refreshCurrent();
      } catch {
        if (button && button.isConnected) {
          button.disabled = false;
          button.textContent = original;
        }
      }
    }
  }

  async function route() {
    const sequence = ++state.routeSeq;
    const parsed = parseRoute();
    clearFatal();
    clearContextRail();
    try {
      if (parsed.kind === "repos") {
        const document = await apiRequest("/api/v1/workspace");
        if (sequence !== state.routeSeq) return;
        state.workspace = document.workspace;
        state.repos = array(document.repos);
        state.activeId = document.workspace?.active_repo_id || state.repos[0]?.repo?.repo_id || null;
        renderSwitcher();
        renderRepos(document);
        return;
      }
      if (parsed.kind === "help") {
        renderAreaNav("help");
        await renderHelp();
        return;
      }
      const repo = repoById(parsed.repoId);
      if (!repo) {
        navigate("#/repos");
        return;
      }
      state.activeId = parsed.repoId;
      $("repo-switcher").value = parsed.repoId;
      renderSwitcher();
      if (parsed.area === "detection") {
        const summary = repoById(parsed.repoId);
        const fallbackRepo = summary?.repo || {
          repo_id: parsed.repoId,
          full_name: parsed.repoId,
          display_name: parsed.repoId,
        };
        renderDetectionLoading(fallbackRepo);
        try {
          const [document, ciGuidance, ciBinding, repairPlan] = await Promise.all([
            apiRequest(`/api/v1/repos/${parsed.repoId}/detection`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/ci-guidance`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/ci-binding`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/repair-plan`),
          ]);
          if (sequence !== state.routeSeq) return;
          state.ciBindingByRepo[parsed.repoId] = ciBinding;
          state.repairPlanByRepo[parsed.repoId] = repairPlan;
          renderDetection(document, fallbackRepo, ciGuidance);
        } catch (error) {
          if (sequence !== state.routeSeq) return;
          if (isAuthError(error)) throw error;
          renderDetectionUnavailable(fallbackRepo, error);
        }
      } else if (parsed.area === "setup") {
        state.setupStep = ["prepare", "identity", "root", "verify"].includes(parsed.step)
          ? parsed.step
          : null;
        const [document, adoption, detection, ciGuidance, ciBinding, repairPlan, rootApprovals, quorumStatus] =
          await Promise.all([
            apiRequest(`/api/v1/repos/${parsed.repoId}/setup`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/adoption`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/detection`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/ci-guidance`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/ci-binding`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/repair-plan`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/root-approvals`),
            optionalApi(`/api/v1/repos/${parsed.repoId}/quorum-status`),
          ]);
        if (sequence !== state.routeSeq) return;
        state.setupAdoption = adoption;
        state.setupDetection =
          detection && detection.schema === DETECTION_SCHEMA ? detection : null;
        state.setupCiGuidance = ciGuidance;
        state.rootApprovals = rootApprovals;
        state.quorumStatus = quorumStatus;
        state.ciBindingByRepo[parsed.repoId] = ciBinding;
        state.repairPlanByRepo[parsed.repoId] = repairPlan;
        renderSetup(document, adoption);
      } else if (parsed.area === "root-approvals") {
        const [rootApprovals, setupDocument] = await Promise.all([
          apiRequest(`/api/v1/repos/${parsed.repoId}/root-approvals`),
          optionalApi(`/api/v1/repos/${parsed.repoId}/setup`),
        ]);
        if (sequence !== state.routeSeq) return;
        state.rootApprovals = rootApprovals;
        renderRootApprovalsPage(rootApprovals, parsed.repoId, setupDocument);
      } else if (parsed.area === "evidence") {
        const document = await apiRequest(`/api/v1/repos/${parsed.repoId}/evidence`);
        if (sequence !== state.routeSeq) return;
        renderEvidence(document);
      } else if (parsed.area === "trust") {
        const [document, setupDocument] = await Promise.all([
          apiRequest(`/api/v1/repos/${parsed.repoId}/trust`),
          optionalApi(`/api/v1/repos/${parsed.repoId}/setup`),
        ]);
        if (sequence !== state.routeSeq) return;
        renderTrust(document, setupDocument);
      } else if (parsed.area === "operations") {
        const [metaDocument, r3] = await Promise.all([
          apiRequest("/api/v1/meta"),
          optionalApi(`/api/v1/repos/${parsed.repoId}/r3`),
        ]);
        if (sequence !== state.routeSeq) return;
        renderOperations(metaDocument, r3);
      } else {
        const [document, evidenceDocument, rootApprovals] = await Promise.all([
          apiRequest(`/api/v1/repos/${parsed.repoId}/overview`),
          optionalApi(`/api/v1/repos/${parsed.repoId}/evidence`),
          optionalApi(`/api/v1/repos/${parsed.repoId}/root-approvals`),
        ]);
        if (sequence !== state.routeSeq) return;
        state.overviewEvidence = evidenceDocument;
        state.rootApprovals = rootApprovals;
        renderOverview(document, evidenceDocument);
      }
    } catch (error) {
      if (sequence !== state.routeSeq) return;
      setFatalFromError(error, "无法读取仓库");
    }
  }

  function openAddRepo() {
    state.lastFocus = document.activeElement;
    $("add-repo-dialog").hidden = false;
    $("add-repo-error").hidden = true;
    $("repo-path").value = "";
    setShellInert(true);
    setTimeout(() => $("repo-path").focus(), 0);
  }

  function closeAddRepo() {
    $("add-repo-dialog").hidden = true;
    setShellInert(false);
    if (state.lastFocus && typeof state.lastFocus.focus === "function") state.lastFocus.focus();
    state.lastFocus = null;
  }

  async function submitAddRepo(event) {
    event.preventDefault();
    const source = $("repo-path").value.trim();
    const errorNode = $("add-repo-error");
    errorNode.hidden = true;
    if (!source) {
      errorNode.textContent = "请输入 GitHub/GitLab URL 或本地绝对路径";
      errorNode.hidden = false;
      return;
    }
    const submit = event.target.querySelector("button[type=submit]");
    const originalLabel = submit.textContent;
    submit.disabled = true;
    submit.textContent = "检测中…";
    try {
      const result = await apiRequest("/api/v1/workspace/repos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source }),
      });
      closeAddRepo();
      toast("仓库已添加");
      await loadWorkspace();
      navigate(`#/r/${result.repo.repo_id}/detection`);
    } catch (error) {
      errorNode.textContent = error instanceof Error ? error.message : String(error);
      errorNode.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = originalLabel;
    }
  }

  function currentTheme() {
    return document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  }

  function initTheme() {
    let stored = null;
    try {
      stored = localStorage.getItem("ch_ui_theme");
    } catch {
      stored = null;
    }
    if (stored === "light" || stored === "dark") document.documentElement.dataset.theme = stored;
    const themeButton = $("theme");
    const syncTheme = () => {
      const dark = currentTheme() === "dark";
      themeButton.setAttribute("aria-pressed", String(dark));
      themeButton.setAttribute("title", dark ? "当前深色主题；切换到浅色主题" : "当前浅色主题；切换到深色主题");
    };
    syncTheme();
    themeButton.addEventListener("click", () => {
      const next = currentTheme() === "light" ? "dark" : "light";
      document.documentElement.dataset.theme = next;
      syncTheme();
      try {
        localStorage.setItem("ch_ui_theme", next);
      } catch {
        /* ignore */
      }
    });
  }

  function bindEvents() {
    $("repo-switcher").addEventListener("change", (event) => {
      selectRepo(event.target.value).catch(() => {});
    });
    $("add-repo").addEventListener("click", openAddRepo);
    $("add-repo-close").addEventListener("click", closeAddRepo);
    $("add-repo-cancel").addEventListener("click", closeAddRepo);
    $("add-repo-form").addEventListener("submit", submitAddRepo);
    $("add-repo-dialog").addEventListener("click", (event) => {
      if (event.target === $("add-repo-dialog")) closeAddRepo();
    });
    $("all-repos").addEventListener("click", () => navigate("#/repos"));
    $("help").addEventListener("click", () => navigate("#/help"));
    $("refresh").addEventListener("click", refreshCurrent);
    $("drawer-close").addEventListener("click", closeDrawer);
    $("drawer-backdrop").addEventListener("click", closeDrawer);
    $("drawer").addEventListener("keydown", (event) => trapFocus($("drawer"), event));
    $("add-repo-dialog").addEventListener("keydown", (event) => trapFocus($("add-repo-dialog"), event));
    const areaNav = $("area-nav");
    if (areaNav) {
      areaNav.addEventListener("click", (event) => {
        const button = event.target.closest("[data-area]");
        if (!button || !state.activeId) return;
        const area = button.dataset.area;
        const activeRepo = array(state.repos).find(
          (item) => item?.repo?.repo_id === state.activeId
        );
        const selfHosted =
          activeRepo?.setup_state === "self-hosted" || activeRepo?.tier === "self-hosted";
        if (area === "setup" && selfHosted) {
          navigate(`#/r/${state.activeId}/setup?step=identity`);
          return;
        }
        navigate(`#/r/${state.activeId}${area === "overview" ? "" : `/${area}`}`);
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (!$("add-repo-dialog").hidden) closeAddRepo();
        else if (!$("drawer").hidden) closeDrawer();
      }
    });
    document.querySelector(".skip-link").addEventListener("click", (event) => {
      event.preventDefault();
      $("main").focus();
    });
    window.addEventListener("hashchange", () => {
      closeDrawer();
      applyTokenFromLocation();
      route();
    });
  }

  function applyTokenFromLocation() {
    const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
    const fromHash = hash.get("token");
    if (!fromHash) return false;
    state.token = fromHash;
    try {
      sessionStorage.setItem("ch_ui_token", fromHash);
    } catch {
      /* ignore */
    }
    const nextRoute = hash.get("next");
    try {
      history.replaceState(
        null,
        "",
        nextRoute && nextRoute.startsWith("/r/")
          ? `${location.pathname}#${nextRoute}`
          : location.pathname
      );
    } catch {
      /* ignore */
    }
    return true;
  }

  async function init() {
    if (!applyTokenFromLocation()) {
      try {
        state.token = sessionStorage.getItem("ch_ui_token") || "";
      } catch {
        state.token = "";
      }
    }
    initTheme();
    ensureAreaNav();
    renderAreaNav("repos");
    clearLoadingIndicators();
    bindEvents();
    if (!state.token) {
      showAuthFatal(
        "缺少会话令牌",
        "请重新运行 ch ui，并打开终端打印的 URL。令牌只在 URL 片段中。",
        "缺少令牌"
      );
      return;
    }
    try {
      await loadWorkspace();
    } catch (error) {
      setFatalFromError(error, "无法读取仓库");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
