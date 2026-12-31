(function () {
  "use strict";

  const TOKEN_KEY = "ch_ui_token";
  const THEME_KEY = "ch_ui_theme";
  const setupMode = window.location.pathname.endsWith("/setup");
  const evidenceMode = window.location.pathname.endsWith("/evidence");
  const trustMode = window.location.pathname.endsWith("/trust") || window.location.pathname.endsWith("/settings");
  const isV2 = window.location.pathname === "/v2" || window.location.pathname.startsWith("/v2/");
  const BASE_PATH = isV2 ? "/v2" : "/preview/tabler";
  const state = { token: "", theme: "light", preview: null };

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

  async function api(path, options = {}) {
    const init = {
      method: options.method || "GET",
      headers: {
        Authorization: `Bearer ${state.token}`,
        Accept: "application/json",
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      cache: "no-store",
    };
    if (options.body !== undefined) init.body = JSON.stringify(options.body);
    const response = await fetch(path, init);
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

  let toastTimer = null;

  function toast(message) {
    const node = document.getElementById("toast");
    if (!node) return;
    node.textContent = message;
    node.hidden = false;
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      node.hidden = true;
    }, 5000);
  }

  function closeDialog() {
    const dialog = document.getElementById("app-dialog");
    if (dialog && dialog.open) dialog.close();
    if (dialog) dialog.removeAttribute("aria-labelledby");
  }

  function openDialog(title, buildBody, actions) {
    const dialog = document.getElementById("app-dialog");
    if (!dialog || typeof dialog.showModal !== "function") {
      toast("当前浏览器不支持对话框，请升级浏览器后重试。");
      return;
    }
    if (dialog.open) dialog.close();
    dialog.replaceChildren();
    const body = el("div", "sp-dialog-body");
    const head = el("div", "sp-dialog-head");
    const heading = el("h2", "", title);
    heading.id = "app-dialog-title";
    const close = el("button", "btn btn-sm btn-outline-secondary", "关闭");
    close.type = "button";
    close.setAttribute("aria-label", "关闭对话框");
    close.addEventListener("click", closeDialog);
    head.append(heading, close);
    body.append(head);
    buildBody(body);
    const actionRow = el("div", "sp-dialog-actions");
    for (const action of actions) actionRow.append(action);
    body.append(actionRow);
    dialog.append(body);
    dialog.setAttribute("aria-labelledby", "app-dialog-title");
    dialog.showModal();
  }

  function summaryDetail(item) {
    const detail = String(item && item.detail ? item.detail : "");
    const id = String(item && item.id ? item.id : "");
    if (item.status !== "pass") {
      const events = detail.match(/^(\d+)\s*条账本事件/);
      if (events && events[1] === "0") return "尚无裁决记录";
      if (!events && /尚未在界面内验证/.test(detail)) return "尚无裁决记录";
    }
    if (id === "readiness" && detail === "本地：通过 / 远程：未运行") {
      return "本地通过，远程尚未运行";
    }
    return detail || "尚未检查";
  }

  function basisLabel(item) {
    if (item.id === "canary") return "最近验证演练";
    if (item.id === "required_check") return "必需检查";
    if (item.id === "root") return "信任根";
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
    const isTrustRoute = trustMode && window.location.pathname.endsWith("/trust");
    const settingsPath = isV2 && isTrustRoute ? `${BASE_PATH}/trust` : `${BASE_PATH}${isV2 ? "/settings" : "/trust"}`;
    const items = [
      ["概览", BASE_PATH],
      ["接入", `${BASE_PATH}/setup`],
      ["证据", `${BASE_PATH}/evidence`],
      [isV2 ? "设置" : "信任", settingsPath],
      ["实例运维", `/#/r/${repoId}/operations`],
    ];
    const activeLabel = setupMode ? "接入" : evidenceMode ? "证据" : trustMode ? (isV2 ? "设置" : "信任") : "概览";
    for (const [label, href] of items) {
      const link = el("a", "", label);
      link.href = href;
      if (label === activeLabel) link.setAttribute("aria-current", "page");
      nav.append(link);
    }
  }

  function pendingRootApprovals(document) {
    if (!document || !Array.isArray(document.pending)) return [];
    return document.pending;
  }

  function rootApprovalSummaryCard(rootApprovals) {
    const pending = pendingRootApprovals(rootApprovals);
    if (!pending.length) return null;
    const card = el("section", "card sp-card mb-3");
    const head = el("div", "card-header");
    head.append(el("h2", "card-title", `有 ${pending.length} 个变更等待所有者批准`), badge(`${pending.length} 个待审批`, "warn"));
    const body = el("div", "card-body");
    body.append(el("p", "small sp-muted mb-3", "改动保护路径的 PR 需要所有者确认；签名与上传只在终端完成，页面不会批准或上传。"));
    const link = el("a", "btn btn-outline-secondary btn-sm", "查看 Root 审批步骤");
    link.href = `${BASE_PATH}/setup#root-approvals`;
    body.append(link);
    card.append(head, body);
    return card;
  }

  function rootApprovalDetailCard(rootApprovals) {
    if (!rootApprovals) return null;
    const pending = pendingRootApprovals(rootApprovals);
    if (!pending.length) return null;
    const card = el("section", "card sp-card mb-3");
    card.id = "root-approvals-card";
    const head = el("div", "card-header");
    const refresh = el("button", "btn btn-outline-secondary btn-sm", "刷新状态");
    refresh.type = "button";
    refresh.id = "refresh-root-approvals";
    refresh.addEventListener("click", async () => {
      refresh.disabled = true;
      try {
        if (await load()) toast("已刷新待审批状态");
      } finally {
        refresh.disabled = false;
      }
    });
    const headActions = el("div", "d-flex align-items-center gap-2");
    headActions.append(badge(`${pending.length} 个待审批`, "warn"), refresh);
    head.append(el("h2", "card-title", "等待所有者批准的变更"), headActions);
    const body = el("div", "card-body");
    body.append(el("p", "small sp-muted", "以下 PR 改动保护路径；缺少所有者批准前不会获得裁决。"));
    card.append(head);
    const list = el("div", "list-group list-group-flush");
    for (const item of pending) {
      const row = el("div", "list-group-item");
      row.append(el("strong", "d-block", `#${item.pr} · ${item.title || "保护路径变更"}`));
      const paths = Array.isArray(item.c0_paths) ? item.c0_paths : [];
      if (paths.length) row.append(el("p", "small sp-muted mb-1", `涉及路径：${paths.join("、")}`));
      const command = item.approve_command || `ch root approve ${item.pr}`;
      const code = el("code", "d-block p-2 rounded mb-2", command);
      const status = el("span", "small sp-muted ms-2");
      status.setAttribute("aria-live", "polite");
      const copy = el("button", "btn btn-outline-secondary btn-sm", "复制命令");
      copy.type = "button";
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(command);
          status.textContent = "已复制，请在终端运行";
        } catch {
          status.textContent = "复制失败，请手动选择命令";
        }
      });
      const rowActions = el("div", "d-flex align-items-center gap-2");
      rowActions.append(copy, status);
      row.append(code, rowActions);
      list.append(row);
    }
    card.append(list);
    return card;
  }

  function renderOverview(overview, evidence, rootApprovals = null) {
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
    primaryLink.href =
      target === "operations" ? `/#/r/${repoId}/operations` : `${BASE_PATH}/${target}`;
    const evidenceLink = el("a", "btn btn-outline-secondary", "查看证据");
    evidenceLink.href = `${BASE_PATH}/evidence`;
    actions.append(primaryLink, evidenceLink);
    heroBody.append(statusLine, headline, reason, actions);
    heroCard.append(heroBody);
    app.append(heroCard);
    const approvalSummary = rootApprovalSummaryCard(rootApprovals);
    if (approvalSummary) app.append(approvalSummary);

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
      body.append(rowHead, el("div", "sp-summary-value", summaryDetail(item)), el("p", "small sp-muted mb-0", `更新：${item.observed_at || "尚未检查"}`));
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

    const events = evidence && evidence.admissions && Array.isArray(evidence.admissions.events)
      ? evidence.admissions.events
      : [];
    const activityCard = el("section", "card sp-card mt-1");
    activityCard.id = "overview-activity";
    const activityHead = el("div", "card-header");
    activityHead.append(el("h2", "card-title", "最近活动"));
    const activityBody = el("div", "card-body");
    if (!events.length) {
      activityBody.append(el("p", "small sp-muted mb-0", "尚无批准、失败或重试记录。"));
    } else {
      const list = el("div", "list-group list-group-flush");
      events.slice(-3).forEach((event) => {
        const row = el("div", "list-group-item sp-list-row");
        row.append(
          el("span", "", event.pr ? `PR #${event.pr} · 裁决事件 #${event.seq}` : `裁决事件 #${event.seq}`),
          el("span", "small sp-muted", event.at || "")
        );
        list.append(row);
      });
      activityBody.append(list);
    }
    activityCard.append(activityHead, activityBody);
    app.append(activityCard);
  }

  const TASK_STATUS = {
    done: { label: "已完成", tone: "ok" },
    doing: { label: "进行中", tone: "info" },
    needs_operator: { label: "需要你操作", tone: "warn" },
    pending_verification: { label: "待自动验证", tone: "warn" },
    blocked: { label: "受阻", tone: "danger" },
    todo: { label: "待开始", tone: "muted" },
  };

  const APP_STATUS = {
    missing: { label: "未创建", tone: "muted" },
    created: { label: "已创建", tone: "ok" },
    registered: { label: "已登记", tone: "info" },
    installed: { label: "已安装", tone: "ok" },
    verified: { label: "已验证", tone: "ok" },
    template: { label: "模板", tone: "muted" },
    error: { label: "需要处理", tone: "danger" },
    consent_pending: { label: "待授权", tone: "warn" },
  };

  const C0_STATE = {
    blocked: { label: "受阻", tone: "danger" },
    needs_verification: { label: "待验证", tone: "warn" },
    needs_operator: { label: "待操作", tone: "warn" },
  };

  function taskStatus(status) {
    return TASK_STATUS[status] || { label: "待开始", tone: "muted" };
  }

  function appStatus(status) {
    return APP_STATUS[status] || { label: status || "未知", tone: "muted" };
  }

  function c0State(status) {
    return C0_STATE[status] || { label: "状态未知", tone: "muted" };
  }

  function c0Summary(c0) {
    if (c0.mode === "single-owner") {
      return "仓库所有者需要在 Agent 凭据之外确认；Agent 必须使用独立 GitHub 身份，不能与所有者共用审批凭据。";
    }
    if (c0.mode === "multi-custodian") {
      return "需要达到阈值的 Root 签名与独立安全席位复核。";
    }
    return c0.summary || "尚未读取审批配置。";
  }

  async function applyScaffold(repoId, preview) {
    const current = state.preview;
    if (
      !preview ||
      !current ||
      preview.repoId !== repoId ||
      preview.repoId !== current.repoId ||
      preview.token !== current.token ||
      preview.branch !== current.branch
    ) {
      closeDialog();
      toast("预览已失效，请重新预览后再确认。");
      return;
    }
    try {
      await api(`/api/v1/repos/${repoId}/actions/scaffold`, {
        method: "POST",
        body: {
          preview: false,
          preview_token: preview.token,
          branch: preview.branch,
        },
      });
      state.preview = null;
      closeDialog();
      toast("接入配置已生成；保护尚未生效，请继续后续步骤。");
      await load();
    } catch (error) {
      state.preview = null;
      closeDialog();
      toast(`写入失败，请重新预览并检查：${error instanceof Error ? error.message : String(error)}`);
    }
  }

  async function refreshProtection(repoId, button) {
    const original = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.textContent = "正在运行保护检查…";
    }
    try {
      await api(`/api/v1/repos/${repoId}/actions/protection/refresh`, {
        method: "POST",
        body: {},
      });
      toast("保护检查已更新");
      await load();
    } catch (error) {
      toast(`保护检查失败：${error instanceof Error ? error.message : String(error)}`);
    } finally {
      if (button && button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  function setupPreparePanel(setup, repoId) {
    const defaults = setup.plan_defaults || {};
    const card = el("section", "card sp-card mb-3");
    card.id = "setup-prepare-panel";
    const head = el("div", "card-header");
    head.append(el("h2", "card-title", "准备接入配置"), badge("当前步骤", "info"));
    const body = el("div", "card-body");
    body.append(
      el("p", "small sp-muted", "确认保护分支并预览将生成的配置文件；确认前不会写入任何文件。")
    );
    const field = el("div", "sp-field");
    const label = el("label", "", "保护分支");
    label.htmlFor = "setup-branch";
    const hint = el("span", "sp-field-hint", "后续只有合并到该分支的 PR 会经过准入检查。");
    hint.id = "setup-branch-hint";
    const input = el("input", "");
    input.id = "setup-branch";
    input.type = "text";
    input.value = defaults.branch || "main";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("aria-describedby", "setup-branch-hint");
    field.append(label, input, hint);
    const actions = el("div", "sp-setup-actions");
    const previewButton = el("button", "btn btn-primary", "预览将生成的配置");
    previewButton.type = "button";
    previewButton.id = "preview-scaffold";
    const status = el("span", "small sp-muted");
    status.setAttribute("aria-live", "polite");
    actions.append(previewButton, status);
    body.append(field, actions);
    card.append(head, body);

    previewButton.addEventListener("click", async () => {
      const branch = input.value.trim();
      if (!branch) {
        status.textContent = "请填写保护分支。";
        input.focus();
        return;
      }
      previewButton.disabled = true;
      status.textContent = "正在生成只读预览…";
      try {
        const previewDocument = await api(`/api/v1/repos/${repoId}/actions/scaffold`, {
          method: "POST",
          body: { preview: true, branch },
        });
        const token = typeof previewDocument.preview_token === "string" ? previewDocument.preview_token : "";
        if (!token) throw new Error("预览没有返回确认令牌，未写入任何文件，请重试。");
        const preview = { repoId, token, branch };
        state.preview = preview;
        const files = Array.isArray(previewDocument.would_write)
          ? previewDocument.would_write
          : Array.isArray(previewDocument.written)
            ? previewDocument.written
            : [];
        openDialog(
          "确认接入配置",
          (dialogBody) => {
            dialogBody.append(
              el("p", "", "保护分支"),
              el("p", "mb-2", branch),
              el("h3", "h6", "将生成"),
              el("p", "small sp-muted", "只生成接入配置文件，不会修改业务代码。")
            );
            if (files.length) {
              const ul = el("ul", "sp-file-list");
              files.forEach((file) => {
                const li = el("li");
                li.append(el("code", "", file));
                ul.append(li);
              });
              dialogBody.append(ul);
            } else {
              dialogBody.append(el("p", "small sp-muted", "没有需要生成的文件。"));
            }
            dialogBody.append(
              el("p", "small sp-muted", "不会修改业务代码、不会提交或推送 GitHub、不会创建 App/root 密钥、不会启用分支保护。")
            );
            dialogBody.append(el("p", "small sp-muted", "确认只对本次预览有效；返回修改后需要重新预览。"));
          },
          [
            (() => {
              const back = el("button", "btn btn-outline-secondary", "返回修改");
              back.type = "button";
              back.addEventListener("click", closeDialog);
              return back;
            })(),
            (() => {
              const confirm = el("button", "btn btn-primary", "确认生成接入配置");
              confirm.type = "button";
              confirm.id = "confirm-scaffold";
              confirm.addEventListener("click", () => {
                confirm.disabled = true;
                confirm.textContent = "正在生成…";
                applyScaffold(repoId, preview);
              });
              return confirm;
            })(),
          ]
        );
        status.textContent = "";
      } catch (error) {
        status.textContent = `预览失败，未写入任何文件：${error instanceof Error ? error.message : String(error)}`;
      } finally {
        previewButton.disabled = false;
      }
    });
    return card;
  }

  function rootApprovalsSettingsCard(rootApprovals) {
    const detail = rootApprovalDetailCard(rootApprovals);
    if (detail) return detail;
    const card = el("section", "card sp-card mb-3");
    card.id = "root-approvals-card";
    const head = el("div", "card-header");
    const refresh = el("button", "btn btn-outline-secondary btn-sm", "刷新状态");
    refresh.type = "button";
    refresh.addEventListener("click", async () => {
      refresh.disabled = true;
      try {
        if (await load()) toast("已刷新待审批状态");
      } finally {
        refresh.disabled = false;
      }
    });
    const headActions = el("div", "d-flex align-items-center gap-2");
    headActions.append(badge("0 个待审批", "muted"), refresh);
    head.append(el("h2", "card-title", "待所有者批准"), headActions);
    const body = el("div", "card-body");
    const state = String(rootApprovals && rootApprovals.state ? rootApprovals.state : "unavailable");
    body.append(
      el(
        "p",
        "small sp-muted mb-0",
        state === "empty"
          ? "当前没有等待所有者批准的变更。"
          : "待审批列表暂不可用；请确认本机 gh 已登录且 Root 布局完整。"
      )
    );
    card.append(head, body);
    return card;
  }

  function renderSetup(overview, setup, rootApprovals = null) {
    const repo = overview.repo || setup.repo || {};
    const repoId = repo.repo_id || "";
    const displayState = overview.display_state || setup.protection?.display_state || "in_progress";
    const meta = metaFor(displayState);
    const contextStatus = document.getElementById("context-status");
    contextStatus.className = `badge sp-badge sp-badge-${meta.tone}`;
    contextStatus.textContent = meta.label;
    const checked = overview.last_checked ? `最近检查：${overview.last_checked}` : "尚未生成保护快照";
    document.getElementById("context-meta").textContent = `${repo.full_name || repo.display_name || ""} · ${checked}`;
    document.getElementById("repo-name").textContent = repo.full_name || repo.display_name || "仓库";
    document.getElementById("repo-meta").textContent = checked;
    navigation(repoId);
    document.title = "接入 · Change Harness";

    const app = document.getElementById("app");
    app.replaceChildren();
    const progress = setup.progress || {};
    const counts = progress.counts || {};
    const total = Number(counts.total || 0);
    const done = Number(counts.done || 0);
    const percent = total > 0 ? Math.round((done / total) * 100) : 0;

    const heroCard = el("section", "card sp-card sp-hero mb-3");
    const heroBody = el("div", "card-body p-4");
    const statusLine = el("div", "d-flex flex-wrap align-items-center gap-2 mb-2");
    statusLine.append(badge("接入尚未完成", "info"), el("span", "small sp-muted", checked));
    heroBody.append(statusLine, el("h1", "", progress.label || "接入尚未完成"));
    heroBody.append(el("p", "sp-muted", progress.summary || "完成以下步骤后，仓库才会进入受保护状态。"));
    const bar = el("div", "sp-progress");
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-label", "接入完成度");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", String(total));
    bar.setAttribute("aria-valuenow", String(done));
    const barFill = el("span");
    barFill.style.width = `${percent}%`;
    bar.append(barFill);
    heroBody.append(bar);
    const next = progress.next_step || {};
    const actions = el("div", "d-flex flex-wrap align-items-center gap-2");
    const nextLink = el("a", "btn btn-primary", `继续接入：${next.title || "下一步"}`);
    nextLink.href =
      window.location.pathname === `${BASE_PATH}/setup`
        ? `/#/r/${encodeURIComponent(repoId)}/setup`
        : `${BASE_PATH}/setup`;
    actions.append(nextLink);
    if (isV2) {
      const checkButton = el("button", "btn btn-outline-secondary", "运行保护检查");
      checkButton.type = "button";
      checkButton.id = "refresh-protection";
      checkButton.addEventListener("click", () => refreshProtection(repoId, checkButton));
      actions.append(checkButton);
    }
    actions.append(el("span", "small sp-muted", next.detail || "在完整接入页完成当前步骤。"));
    heroBody.append(actions);
    heroCard.append(heroBody);
    app.append(heroCard);

    const phases = Array.isArray(setup.phases) ? setup.phases : [];
    const stepper = el("ol", "sp-stepper");
    stepper.setAttribute("aria-label", "接入步骤");
    phases.forEach((phase, index) => {
      const item = el("li", "sp-step");
      if (phase.id === setup.current_phase) item.setAttribute("aria-current", "step");
      const st = taskStatus(phase.status === "doing" ? "doing" : phase.status);
      item.append(el("strong", "", `${index + 1}. ${phase.title || phase.id}`), el("small", "", st.label));
      stepper.append(item);
    });
    app.append(stepper);

    const row = el("div", "row row-cards");
    const phaseCol = el("div", "col-lg-7");
    const currentPhase = phases.find((phase) => phase.id === setup.current_phase) || phases[0] || { tasks: [] };
    if (isV2 && setup.current_phase === "prepare") {
      phaseCol.append(setupPreparePanel(setup, repoId));
    }
    const phaseCard = el("section", "card sp-card");
    const phaseHead = el("div", "card-header");
    phaseHead.append(el("h2", "card-title", `本步：${currentPhase.title || "准备"}`));
    const tasks = Array.isArray(currentPhase.tasks) ? currentPhase.tasks : [];
    const phaseBody = el("div", "list-group list-group-flush");
    for (const task of tasks) {
      const st = taskStatus(task.status);
      const rowItem = el("div", "list-group-item sp-list-row");
      const copy = el("div");
      copy.append(el("strong", "", task.title || task.id));
      if (task.status !== "done" && task.why) copy.append(el("div", "small sp-muted", task.why));
      rowItem.append(copy, badge(st.label, st.tone));
      phaseBody.append(rowItem);
    }
    phaseCard.append(phaseHead, phaseBody);
    phaseCol.append(phaseCard);
    row.append(phaseCol);

    const sideCol = el("div", "col-lg-5");
    const identity = setup.identity || {};
    const apps = Array.isArray(identity.apps) ? identity.apps : [];
    const identityCard = el("section", "card sp-card mb-3");
    const identityHead = el("div", "card-header");
    identityHead.append(el("h2", "card-title", "身份与凭据"));
    const identityList = el("div", "list-group list-group-flush");
    if (!apps.length) identityList.append(el("div", "list-group-item sp-muted", "尚未读取到身份配置。"));
    for (const appItem of apps) {
      const st = appStatus(appItem.status);
      const rowItem = el("div", "list-group-item sp-list-row");
      const copy = el("div");
      copy.append(el("span", "d-block", appItem.title || appItem.role));
      const action = appItem.next_action;
      const actionTarget = action ? safeActionUrl(action.url) : null;
      if (actionTarget) {
        const link = el("a", "small", action.label || "查看身份接入说明");
        link.href = actionTarget.href;
        if (actionTarget.external) {
          link.target = "_blank";
          link.rel = "noreferrer";
        }
        copy.append(link);
      }
      rowItem.append(copy, badge(st.label, st.tone));
      identityList.append(rowItem);
    }
    identityCard.append(identityHead);
    if (String(identity.host || "unknown") === "unknown" && apps.length) {
      identityCard.append(
        el(
          "p",
          "small sp-muted px-3 pt-3 mb-0 sp-identity-warning",
          "当前检出未识别到托管平台；请先为当前仓库配置 git remote，再创建准入与合并 App。"
        )
      );
    }
    identityCard.append(identityList);
    sideCol.append(identityCard);

    const c0 = setup.c0_approval || null;
    if (c0) {
      const c0Card = el("section", "card sp-card mb-3");
      const c0Head = el("div", "card-header");
      const c0Meta = c0State(c0.state);
      c0Head.append(el("h2", "card-title", "审批方式"), badge(c0Meta.label, c0Meta.tone));
      const c0Body = el("div", "card-body");
      c0Body.append(el("strong", "d-block mb-1", c0.label || "审批方式"), el("p", "small sp-muted", c0Summary(c0)));
      const reqs = Array.isArray(c0.requirements) ? c0.requirements : [];
      const blockers = Array.isArray(c0.blockers) ? c0.blockers : [];
      if (reqs.length || blockers.length) {
        const details = el("details");
        details.append(el("summary", "small", "查看启用要求与当前阻塞"));
        if (reqs.length) {
          details.append(el("p", "small sp-muted mt-2 mb-1", "启用前要求"));
          const ul = el("ul", "small sp-muted mb-1");
          reqs.forEach((item) => ul.append(el("li", "", item)));
          details.append(ul);
        }
        if (blockers.length) {
          details.append(el("p", "small sp-muted mt-2 mb-1", "当前阻塞"));
          const ul = el("ul", "small sp-muted mb-0");
          blockers.forEach((item) => ul.append(el("li", "", item)));
          details.append(ul);
        }
        c0Body.append(details);
      }
      c0Card.append(c0Head, c0Body);
      sideCol.append(c0Card);
    }

    const admission = setup.code_pr_admission;
    if (admission) {
      const ready = admission.status === "ready";
      const noticeCard = el("section", "card sp-card mb-3");
      const noticeBody = el("div", "card-body");
      noticeBody.append(
        el("strong", "d-block mb-1", ready ? "自动合库演练已通过" : "自动合库演练尚未完成"),
        el("p", "small sp-muted mb-0", ready ? "该实例已通过自动合库演练，可在实例运维中查看记录。" : "这不影响当前仓库接入；完成接入后可在实例运维中查看演练状态。")
      );
      noticeCard.append(noticeBody);
      sideCol.append(noticeCard);
    }

    const approvalsCard = rootApprovalDetailCard(rootApprovals);
    if (approvalsCard) sideCol.append(approvalsCard);

    const fullCard = el("section", "card sp-card");
    const fullBody = el("div", "card-body");
    fullBody.append(
      el("p", "small sp-muted mb-2", "这是 Tabler 迁移原型，完整编辑、预览确认与重新检查仍在现有控制台。"),
      (() => {
        const link = el("a", "btn btn-outline-secondary btn-sm", "打开完整接入页");
        link.href = isV2 ? `/#/r/${repoId}/setup` : `/#/r/${repoId}/setup`;
        return link;
      })()
    );
    fullCard.append(fullBody);
    sideCol.append(fullCard);

    row.append(sideCol);
    app.append(row);
    if (approvalsCard && window.location.hash === "#root-approvals") {
      approvalsCard.scrollIntoView({ block: "start" });
    }
  }

  const CHECK_NAMES = {
    profile: "验证配置",
    "root-instance": "信任根状态",
    "template-identity": "身份模板",
    "live-root-identity": "Root 产物",
    repository: "仓库",
    "environment-secrets": "环境密钥",
    "ledger-branch": "审计账本",
    "workflow-pins": "CI 固定版本",
    cosign: "发布签名",
  };

  const TRUST_TITLES = {
    "app:inventory": "GitHub App",
    "root:policy": "信任根策略",
  };

  function checkName(check) {
    return CHECK_NAMES[check.name] || check.name || "检查项";
  }

  function checkBadge(status) {
    const value = String(status || "").toUpperCase();
    if (value === "PASS") return badge("通过", "ok");
    if (value === "FAIL") return badge("失败", "danger");
    if (value === "WARN") return badge("需注意", "warn");
    return badge("已跳过", "muted");
  }

  function trustTitle(item) {
    if (TRUST_TITLES[item.id]) return TRUST_TITLES[item.id];
    const id = String(item.id || "");
    const name = String(item.name || "").toLowerCase();
    if (id.startsWith("pubkey:") || name.includes("trusted-evidence")) return "证据验证公钥";
    if (name.includes("trusted-permit")) return "许可验证公钥";
    if (name.includes("trustees")) return "Root 托管人公钥";
    if (item.kind === "app" || name.includes("github apps")) return "GitHub App";
    if (id.includes("secret") || name.includes("secret") || name.includes("环境")) return "环境密钥";
    if (name.includes("policy")) return "信任根策略";
    return "信任材料";
  }

  function trustStatusText(status) {
    if (status === "present" || status === "verified") return "已就绪";
    if (status === "blocked" || status === "danger") return "受阻";
    if (status === "attention") return "需注意";
    if (status) return "未就绪";
    return "未知";
  }

  function trustBadge(status) {
    if (status === "present" || status === "verified") return badge("已就绪", "ok");
    if (status === "blocked" || status === "danger") return badge("受阻", "danger");
    if (status === "attention") return badge("需注意", "warn");
    if (status) return badge("未就绪", "muted");
    return badge("未知", "muted");
  }

  function safeActionUrl(value) {
    const raw = String(value || "").trim();
    if (!raw || /[\\\u0000-\u001f\u007f]/.test(raw) || raw.startsWith("//") || raw.includes("\\")) {
      return null;
    }
    let parsed;
    try {
      parsed = new URL(raw, window.location.origin);
    } catch {
      return null;
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (/^https?:\/\//i.test(raw)) return { href: parsed.href, external: true };
    if (raw.startsWith("/") || raw.startsWith("#/")) return { href: raw, external: false };
    return null;
  }

  function showTrustItemDetail(item) {
    openDialog(
      trustTitle(item),
      (body) => {
        body.append(
          el("p", "", "状态"),
          el("p", "mb-2", trustStatusText(item.status)),
          el("p", "", "来源"),
          el("p", "mb-2", item.source || "未提供"),
          el("p", "", "说明"),
          el("p", "small sp-muted mb-0", item.note || "只展示元数据；控制台不读取或显示 secret、私钥或 token。")
        );
      },
      [
        (() => {
          const close = el("button", "btn btn-primary", "关闭");
          close.type = "button";
          close.addEventListener("click", closeDialog);
          return close;
        })(),
      ]
    );
  }

  function trustDetailButton(item) {
    const button = el("button", "btn btn-outline-secondary btn-sm", "查看");
    button.type = "button";
    button.setAttribute("aria-label", `查看 ${trustTitle(item)} 详情`);
    button.addEventListener("click", () => showTrustItemDetail(item));
    return button;
  }

  function renderEvidence(overview, evidence) {
    const repo = overview.repo || evidence.repo || {};
    const repoId = repo.repo_id || "";
    const meta = metaFor(overview.display_state || overview.state || "in_progress");
    const contextStatus = document.getElementById("context-status");
    contextStatus.className = `badge sp-badge sp-badge-${meta.tone}`;
    contextStatus.textContent = meta.label;
    const checked = overview.last_checked ? `最近检查：${overview.last_checked}` : "尚未生成保护快照";
    document.getElementById("context-meta").textContent = `${repo.full_name || repo.display_name || ""} · ${checked}`;
    document.getElementById("repo-name").textContent = repo.full_name || repo.display_name || "仓库";
    document.getElementById("repo-meta").textContent = checked;
    navigation(repoId);
    document.title = "证据与验证 · Change Harness";

    const app = document.getElementById("app");
    app.replaceChildren();

    const headCard = el("section", "card sp-card mb-3");
    const headBody = el("div", "card-body p-4");
    headBody.append(
      el("h1", "h3 mb-1", "证据与验证"),
      el("p", "sp-muted mb-0", "查看支持保护结论的新鲜证据与当前缺口；原始来源保留在明细中。")
    );
    headCard.append(headBody);
    app.append(headCard);

    const summaryItems = Array.isArray(evidence.summary) ? evidence.summary : [];
    const summaryRow = el("div", "row row-cards mb-3");
    for (const item of summaryItems) {
      const col = el("div", "col-md-4");
      const card = el("div", "card sp-card h-100");
      const body = el("div", "card-body");
      const rowHead = el("div", "d-flex justify-content-between align-items-center mb-2");
      rowHead.append(el("span", "sp-summary-label", item.label || item.id));
      const tone = item.status === "pass" ? "ok" : item.status === "fail" ? "danger" : item.status === "attention" ? "warn" : "muted";
      rowHead.append(badge(statusText(item.status).label, tone));
      body.append(rowHead, el("div", "sp-summary-value", summaryDetail(item)), el("p", "small sp-muted mb-0", `更新：${item.observed_at || "尚未检查"}`));
      card.append(body);
      col.append(card);
      summaryRow.append(col);
    }
    app.append(summaryRow);

    const row = el("div", "row row-cards");
    const left = el("div", "col-lg-7");
    const readiness = evidence.readiness || {};
    const readinessCard = el("section", "card sp-card mb-3");
    const readinessHead = el("div", "card-header");
    const counts = readiness.counts || {};
    readinessHead.append(
      el("h2", "card-title", "就绪检查"),
      badge(`${Number(counts.pass || 0)} 通过`, "ok")
    );
    const readinessList = el("div", "list-group list-group-flush");
    const checks = Array.isArray(readiness.checks) ? readiness.checks : [];
    if (!checks.length) readinessList.append(el("div", "list-group-item sp-muted", "尚未读取就绪检查。"));
    for (const check of checks) {
      const rowItem = el("div", "list-group-item sp-list-row");
      const copy = el("div");
      copy.append(el("strong", "", checkName(check)));
      if (check.reason) {
        const details = el("details");
        details.append(el("summary", "small sp-muted", "查看检查依据"), el("p", "small sp-muted mt-1 mb-0", check.reason));
        copy.append(details);
      }
      rowItem.append(copy, checkBadge(check.status));
      readinessList.append(rowItem);
    }
    readinessCard.append(readinessHead, readinessList);
    left.append(readinessCard);

    const admissionsCard = el("section", "card sp-card mb-3");
    const admissionsHead = el("div", "card-header");
    admissionsHead.append(el("h2", "card-title", "最近裁决"));
    const admissionsBody = el("div", "card-body");
    const admissions = evidence.admissions || {};
    const events = Array.isArray(admissions.events) ? admissions.events : [];
    admissionsBody.append(
      el("p", "small sp-muted mb-0", events.length ? `已记录 ${events.length} 条裁决事件。` : "尚无可展示的裁决事件；完成接入后再查看。")
    );
    admissionsCard.append(admissionsHead, admissionsBody);
    left.append(admissionsCard);
    row.append(left);

    const right = el("div", "col-lg-5");
    const trust = evidence.trust || {};
    const items = Array.isArray(trust.items) ? trust.items : [];
    const trustCard = el("section", "card sp-card mb-3");
    const trustHead = el("div", "card-header");
    trustHead.append(el("h2", "card-title", "信任材料"), badge(`${items.length} 项`, "muted"));
    const tableWrap = el("div", "table-responsive");
    const table = el("table", "table table-vcenter card-table");
    table.innerHTML = '<thead><tr><th scope="col">材料</th><th scope="col">状态</th><th scope="col">来源</th><th scope="col">详情</th></tr></thead>';
    const tbody = el("tbody");
    if (!items.length) {
      const emptyRow = el("tr");
      const td = el("td", "sp-muted", "尚未读取信任材料。");
      td.colSpan = 4;
      emptyRow.append(td);
      tbody.append(emptyRow);
    }
    for (const item of items) {
      const tr = el("tr");
      const statusCell = el("td");
      statusCell.append(trustBadge(item.status));
      const sourceCell = el("td");
      sourceCell.append(el("code", "small", item.source || "—"));
      const detailCell = el("td");
      detailCell.append(trustDetailButton(item));
      tr.append(el("td", "", trustTitle(item)), statusCell, sourceCell, detailCell);
      tbody.append(tr);
    }
    table.append(tbody);
    tableWrap.append(table);
    trustCard.append(trustHead, tableWrap);
    right.append(trustCard);
    row.append(right);
    app.append(row);
  }

  function seatLabel(seat) {
    return String(seat.label || seat.seat || "评审席")
      .replace(/\s*reviewer/gi, "评审")
      .replace(/\s+/g, " ")
      .trim();
  }

  function seatBadge(seat) {
    if (seat.valid || seat.state === "ready") return badge("已就绪", "ok");
    if (seat.state === "error" || seat.state === "invalid") return badge("需要处理", "danger");
    if (seat.present) return badge("待验证", "warn");
    return badge("待配置", "muted");
  }

  function renderTrust(overview, trust, setup, rootApprovals = null) {
    const repo = overview.repo || trust.repo || {};
    const repoId = repo.repo_id || "";
    const meta = metaFor(overview.display_state || overview.state || "in_progress");
    const contextStatus = document.getElementById("context-status");
    contextStatus.className = `badge sp-badge sp-badge-${meta.tone}`;
    contextStatus.textContent = meta.label;
    const checked = overview.last_checked ? `最近检查：${overview.last_checked}` : "尚未生成保护快照";
    document.getElementById("context-meta").textContent = `${repo.full_name || repo.display_name || ""} · ${checked}`;
    document.getElementById("repo-name").textContent = repo.full_name || repo.display_name || "仓库";
    document.getElementById("repo-meta").textContent = checked;
    navigation(repoId);
    document.title = `${isV2 ? "设置" : "信任与评审"} · Change Harness`;

    const app = document.getElementById("app");
    app.replaceChildren();
    const headCard = el("section", "card sp-card mb-3");
    const headBody = el("div", "card-body p-4");
    headBody.append(
      el("h1", "h3 mb-1", isV2 ? "设置" : "信任与评审"),
      el(
        "p",
        "sp-muted mb-0",
        isV2
          ? "身份、评审席位、所有者批准与信任材料；高级模式与诊断放在折叠说明中。"
          : "评审席位、信任材料与保护前提；高级保障模式放在折叠说明中。"
      )
    );
    headCard.append(headBody);
    app.append(headCard);

    const row = el("div", "row row-cards");
    const left = el("div", "col-lg-7");
    const approvalsCard = isV2
      ? rootApprovalsSettingsCard(rootApprovals)
      : rootApprovalDetailCard(rootApprovals);
    if (approvalsCard) left.append(approvalsCard);
    const reviewers = setup.reviewers || {};
    const seats = Array.isArray(reviewers.seats) ? reviewers.seats : [];
    const readySeats = seats.filter((seat) => seat.valid || seat.state === "ready").length;
    const assurance = reviewers.assurance === "dual" ? "dual" : "triple";
    const reviewCard = el("section", "card sp-card mb-3");
    const reviewHead = el("div", "card-header");
    reviewHead.append(
      el("h2", "card-title", "评审席位"),
      badge(`${seats.length} 席`, seats.length ? "warn" : "muted")
    );
    const reviewBody = el("div", "card-body pb-0");
    reviewBody.append(
      el(
        "p",
        "small sp-muted",
        assurance === "dual"
          ? `当前为双席评审：已列出 ${seats.length} 席，${readySeats} 席已就绪。双席模式会阻止需要三席确认的审批。`
          : `三席评审：已列出 ${seats.length} 席，${readySeats} 席已就绪。席位在“接入 → 身份与凭据”中配置。`
      )
    );
    const adv = el("details");
    adv.append(
      el("summary", "small sp-muted", "高级：保障模式说明"),
      el(
        "p",
        "small sp-muted mt-2 mb-0",
        assurance === "dual"
          ? "双席模式提供两个自动评审席；需要三席确认的审批在双席下受阻。"
          : "默认三席评审（triple）：三个独立评审席，需要三席全体确认的审批才能继续。"
      )
    );
    reviewBody.append(adv);
    const seatList = el("div", "list-group list-group-flush");
    if (!seats.length) seatList.append(el("div", "list-group-item sp-muted", "尚未读取评审席位。"));
    for (const seat of seats) {
      const rowItem = el("div", "list-group-item sp-list-row");
      const copy = el("div");
      copy.append(el("strong", "", seatLabel(seat)));
      if (seat.key_present) copy.append(el("div", "small sp-muted", "评审密钥已生成"));
      rowItem.append(copy, seatBadge(seat));
      seatList.append(rowItem);
    }
    reviewCard.append(reviewHead, reviewBody, seatList);
    left.append(reviewCard);

    const trustItems = Array.isArray(trust.items) ? trust.items : [];
    const trustCard = el("section", "card sp-card");
    const trustHead = el("div", "card-header");
    trustHead.append(el("h2", "card-title", "Root 与信任材料"), badge(`${trustItems.length} 项`, "muted"));
    const tableWrap = el("div", "table-responsive");
    const table = el("table", "table table-vcenter card-table");
    table.innerHTML = '<thead><tr><th scope="col">材料</th><th scope="col">状态</th><th scope="col">来源</th><th scope="col">详情</th></tr></thead>';
    const tbody = el("tbody");
    if (!trustItems.length) {
      const emptyRow = el("tr");
      const td = el("td", "sp-muted", "尚未读取信任材料。");
      td.colSpan = 4;
      emptyRow.append(td);
      tbody.append(emptyRow);
    }
    for (const item of trustItems) {
      const tr = el("tr");
      const statusCell = el("td");
      statusCell.append(trustBadge(item.status));
      const sourceCell = el("td");
      sourceCell.append(el("code", "small", item.source || "—"));
      const detailCell = el("td");
      detailCell.append(trustDetailButton(item));
      tr.append(el("td", "", trustTitle(item)), statusCell, sourceCell, detailCell);
      tbody.append(tr);
    }
    table.append(tbody);
    tableWrap.append(table);
    trustCard.append(trustHead, tableWrap);
    left.append(trustCard);
    row.append(left);

    const side = el("div", "col-lg-5");
    const helpCard = el("section", "card sp-card");
    const helpBody = el("div", "card-body");
    helpBody.append(
      el("h2", "h5", "在哪里配置"),
      el("p", "small sp-muted", "评审席位与密钥在“接入 → 身份与凭据”配置；Root 签名与策略由所有者在本机终端完成。"),
      (() => {
        const link = el("a", "btn btn-primary btn-sm", "打开完整接入页");
        link.href = `/#/r/${repoId}/setup`;
        return link;
      })()
    );
    helpCard.append(helpBody);
    side.append(helpCard);
    row.append(side);
    app.append(row);
  }

  async function load() {
    if (!state.token) {
      renderError("缺少本地会话令牌，请重新运行 ch ui 并打开终端打印的 URL。");
      return false;
    }
    try {
      const workspace = await api("/api/v1/workspace");
      const repos = workspace.workspace && Array.isArray(workspace.workspace.repos) ? workspace.workspace.repos : [];
      const activeId = workspace.workspace && workspace.workspace.active_repo_id;
      const repoId = activeId || (repos[0] && repos[0].repo_id);
      if (!repoId) {
        renderError("当前工作区还没有仓库；请先在现有控制台中添加仓库。");
        return false;
      }
      if (setupMode) {
        const [overview, setup, rootApprovals] = await Promise.all([
          api(`/api/v1/repos/${repoId}/overview`),
          api(`/api/v1/repos/${repoId}/setup`),
          api(`/api/v1/repos/${repoId}/root-approvals`).catch(() => null),
        ]);
        renderSetup(overview, setup, rootApprovals);
        return true;
      }
      if (evidenceMode) {
        const [overview, evidence] = await Promise.all([
          api(`/api/v1/repos/${repoId}/overview`),
          api(`/api/v1/repos/${repoId}/evidence`),
        ]);
        renderEvidence(overview, evidence);
        return true;
      }
      if (trustMode) {
        const [overview, trust, setup, rootApprovals] = await Promise.all([
          api(`/api/v1/repos/${repoId}/overview`),
          api(`/api/v1/repos/${repoId}/trust`),
          api(`/api/v1/repos/${repoId}/setup`),
          api(`/api/v1/repos/${repoId}/root-approvals`).catch(() => null),
        ]);
        renderTrust(overview, trust, setup, rootApprovals);
        return true;
      }
      const [overview, evidence, rootApprovals] = await Promise.all([
        api(`/api/v1/repos/${repoId}/overview`),
        api(`/api/v1/repos/${repoId}/evidence`).catch(() => null),
        api(`/api/v1/repos/${repoId}/root-approvals`).catch(() => null),
      ]);
      renderOverview(overview, evidence, rootApprovals);
      return true;
    } catch (error) {
      renderError(error instanceof Error ? error.message : String(error));
      return false;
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
  const refreshButton = document.getElementById("refresh");
  if (refreshButton) {
    refreshButton.addEventListener("click", async () => {
      refreshButton.disabled = true;
      refreshButton.textContent = "刷新中…";
      try {
        if (await load()) toast("已刷新当前状态");
      } finally {
        refreshButton.disabled = false;
        refreshButton.textContent = "刷新";
      }
    });
  }
  load();
})();
