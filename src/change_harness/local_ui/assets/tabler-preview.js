(function () {
  "use strict";

  const TOKEN_KEY = "ch_ui_token";
  const THEME_KEY = "ch_ui_theme";
  const state = { token: "", theme: "light" };

  function hashToken() {
    if (!window.location.hash) return "";
    return new URLSearchParams(window.location.hash.replace(/^#/, "")).get("token") || "";
  }

  function readToken() {
    const fromHash = hashToken();
    if (fromHash) {
      try {
        sessionStorage.setItem(TOKEN_KEY, fromHash);
      } catch {
        /* ignore */
      }
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", window.location.pathname);
      }
      return fromHash;
    }
    try {
      return sessionStorage.getItem(TOKEN_KEY) || "";
    } catch {
      return "";
    }
  }

  async function api(path) {
    const response = await fetch(path, {
      headers: {
        Authorization: `Bearer ${state.token}`,
        Accept: "application/json",
      },
      cache: "no-store",
    });
    const body = await response.json().catch(() => null);
    if (!response.ok || !body) {
      const message = body && body.error && body.error.message ? body.error.message : "本地服务没有返回有效数据";
      throw new Error(response.status === 401 ? "会话已失效，请重新运行 ch ui 并打开新 URL。" : message);
    }
    return body;
  }

  const STATE_META = {
    protected: { label: "保护已生效", tone: "ok", headline: "这个仓库受 Change Harness 保护" },
    pending_verification: { label: "待验证", tone: "warn", headline: "保护状态尚未确认" },
    in_progress: { label: "配置中", tone: "info", headline: "接入尚未完成，保护尚未生效" },
    attention: { label: "需要处理", tone: "danger", headline: "保护状态需要处理" },
    unconfigured: { label: "未配置", tone: "muted", headline: "仓库尚未接入" },
    "self-hosted": { label: "自托管", tone: "info", headline: "实例只读" },
  };

  function metaFor(value) {
    return STATE_META[value] || { label: "状态未知", tone: "muted", headline: value || "状态未知" };
  }

  function badge(label, tone) {
    const span = document.createElement("span");
    span.className = `sp-badge sp-badge-${tone || "muted"}`;
    span.textContent = label;
    return span;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function basisLabel(item) {
    if (item.id === "canary") return "最近验证演练";
    if (item.id === "required_check") return "必需检查";
    if (item.id === "root") return "Root 与信任";
    return item.label || item.id || "检查项";
  }

  function basisDetail(item) {
    if (item.id === "canary" && /canary/i.test(item.detail || "")) return "尚未完成最近一次正反验证。";
    if (item.id === "required_check") return item.detail === "尚未验证" ? "必需检查尚未生效。" : item.detail || "必需检查尚未生效。";
    return item.detail || "尚未验证。";
  }

  function statusText(status) {
    if (status === "pass") return { label: "已验证", tone: "ok" };
    if (status === "fail") return { label: "失败", tone: "danger" };
    if (status === "attention") return { label: "需注意", tone: "warn" };
    return { label: "待完成", tone: "muted" };
  }

  function themeToggle() {
    const button = document.getElementById("theme");
    const apply = () => {
      document.documentElement.setAttribute("data-bs-theme", state.theme);
      const dark = state.theme === "dark";
      button.setAttribute("aria-pressed", String(dark));
      button.textContent = dark ? "切换浅色" : "切换深色";
    };
    apply();
    button.addEventListener("click", () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      apply();
      try {
        localStorage.setItem(THEME_KEY, state.theme);
      } catch {
        /* ignore */
      }
    });
  }

  function renderError(message) {
    document.getElementById("context-status").className = "badge sp-badge sp-badge-danger";
    document.getElementById("context-status").textContent = "无法加载";
    const app = document.getElementById("app");
    app.replaceChildren();
    const card = el("section", "card sp-card mb-3");
    const body = el("div", "card-body");
    body.append(el("h1", "h3", "无法读取仓库保护状态"), el("p", "text-secondary", message));
    const retry = el("button", "btn btn-primary", "重新检查");
    retry.type = "button";
    retry.addEventListener("click", () => load());
    body.append(retry);
    card.append(body);
    app.append(card);
  }

  function navigation(repoId) {
    const nav = document.getElementById("area-nav");
    nav.replaceChildren();
    const items = [
      ["概览", `/#/r/${repoId}`],
      ["接入", `/#/r/${repoId}/setup`],
      ["证据", `/#/r/${repoId}/evidence`],
      ["信任", `/#/r/${repoId}/trust`],
      ["实例运维", `/#/r/${repoId}/operations`],
    ];
    for (const [label, href] of items) {
      const link = el("a", "", label);
      link.href = href;
      if (label === "概览") link.setAttribute("aria-current", "page");
      nav.append(link);
    }
  }

  function renderOverview(overview, evidence) {
    const repo = overview.repo || {};
    const repoId = repo.repo_id || "";
    const meta = metaFor(overview.display_state || overview.state);
    const contextStatus = document.getElementById("context-status");
    contextStatus.className = `badge sp-badge sp-badge-${meta.tone}`;
    contextStatus.textContent = meta.label;
    const checked = overview.last_checked ? `最近检查：${overview.last_checked}` : "尚未生成保护快照";
    document.getElementById("context-meta").textContent = `${repo.full_name || repo.display_name || ""} · ${checked}`;
    document.getElementById("repo-name").textContent = repo.full_name || repo.display_name || "仓库";
    document.getElementById("repo-meta").textContent = checked;
    navigation(repoId);

    const app = document.getElementById("app");
    app.replaceChildren();

    const heroCard = el("section", "card sp-card sp-hero mb-3");
    const heroBody = el("div", "card-body p-4");
    const statusLine = el("div", "d-flex flex-wrap align-items-center gap-2 mb-2");
    statusLine.append(badge(meta.label, meta.tone), el("span", "small sp-muted", checked));
    const headline = el("h1", "", meta.headline);
    const primary = overview.primary_action || {};
    const target = primary.target || "setup";
    const reason = el("p", "sp-muted mb-3", overview.next_action_detail || overview.state_line || "完成接入步骤后重新检查。");
    const actions = el("div", "d-flex flex-wrap gap-2");
    const primaryLink = el("a", "btn btn-primary", primary.label || "继续接入");
    primaryLink.href = `/#/r/${repoId}/${target === "operations" ? "operations" : target}`;
    const evidenceLink = el("a", "btn btn-outline-secondary", "查看证据");
    evidenceLink.href = `/#/r/${repoId}/evidence`;
    actions.append(primaryLink, evidenceLink);
    heroBody.append(statusLine, headline, reason, actions);
    heroCard.append(heroBody);
    app.append(heroCard);

    const row = el("div", "row row-cards");
    const summaryItems = Array.isArray(evidence && evidence.summary) ? evidence.summary : [];
    for (const item of summaryItems) {
      const col = el("div", "col-md-4");
      const card = el("div", "card sp-card h-100");
      const body = el("div", "card-body");
      const rowHead = el("div", "d-flex justify-content-between align-items-center mb-2");
      rowHead.append(el("span", "sp-summary-label", item.label || item.id));
      const tone = item.status === "pass" ? "ok" : item.status === "fail" ? "danger" : item.status === "attention" ? "warn" : "muted";
      rowHead.append(badge(statusText(item.status).label, tone));
      body.append(rowHead, el("div", "sp-summary-value", item.detail || "尚未检查"), el("p", "small sp-muted mb-0", `更新：${item.observed_at || "尚未检查"}`));
      card.append(body);
      col.append(card);
      row.append(col);
    }
    app.append(row);

    const blockers = (Array.isArray(overview.basis) ? overview.basis : []).filter((item) => item.status !== "pass").slice(0, 3);
    const contentRow = el("div", "row row-cards mt-1");
    const blockersCol = el("div", "col-lg-8");
    const blockersCard = el("section", "card sp-card");
    const blockersHeader = el("div", "card-header");
    blockersHeader.append(el("h2", "card-title", "还差什么"), badge(`${blockers.length} 项`, "muted"));
    const blockerList = el("div", "list-group list-group-flush");
    if (!blockers.length) {
      blockerList.append(el("div", "list-group-item sp-muted", "当前没有阻塞项。"));
    }
    for (const item of blockers) {
      const rowItem = el("div", "list-group-item sp-list-row");
      const copy = el("div");
      copy.append(el("strong", "", basisLabel(item)), el("div", "small sp-muted", basisDetail(item)));
      const status = statusText(item.status);
      rowItem.append(copy, badge(status.label, status.tone));
      blockerList.append(rowItem);
    }
    blockersCard.append(blockersHeader, blockerList);
    blockersCol.append(blockersCard);
    contentRow.append(blockersCol);

    const railCol = el("div", "col-lg-4");
    const railCard = el("section", "card sp-card");
    const railHeader = el("div", "card-header");
    railHeader.append(el("h2", "card-title", "检查状态"));
    const railList = el("div", "list-group list-group-flush small");
    for (const item of Array.isArray(overview.basis) ? overview.basis : []) {
      const railItem = el("div", "list-group-item sp-list-row");
      railItem.append(el("span", "", basisLabel(item)));
      const status = statusText(item.status);
      const span = el("span", "sp-muted", item.status === "pass" ? "已验证" : item.status === "fail" ? "失败" : "尚未验证");
      railItem.append(span);
      railList.append(railItem);
    }
    railCard.append(railHeader, railList);
    railCol.append(railCard);
    contentRow.append(railCol);
    app.append(contentRow);
  }

  async function load() {
    if (!state.token) {
      renderError("缺少本地会话令牌，请重新运行 ch ui 并打开终端打印的 URL。");
      return;
    }
    try {
      const workspace = await api("/api/v1/workspace");
      const repos = workspace.workspace && Array.isArray(workspace.workspace.repos) ? workspace.workspace.repos : [];
      const activeId = workspace.workspace && workspace.workspace.active_repo_id;
      const repoId = activeId || (repos[0] && repos[0].repo_id);
      if (!repoId) {
        renderError("当前工作区还没有仓库；请先在现有控制台中添加仓库。");
        return;
      }
      const [overview, evidence] = await Promise.all([
        api(`/api/v1/repos/${repoId}/overview`),
        api(`/api/v1/repos/${repoId}/evidence`).catch(() => null),
      ]);
      renderOverview(overview, evidence);
    } catch (error) {
      renderError(error instanceof Error ? error.message : String(error));
    }
  }

  state.token = readToken();
  try {
    const stored = localStorage.getItem(THEME_KEY);
    if (stored === "light" || stored === "dark") state.theme = stored;
    else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) state.theme = "dark";
  } catch {
    /* ignore */
  }
  themeToggle();
  load();
})();
