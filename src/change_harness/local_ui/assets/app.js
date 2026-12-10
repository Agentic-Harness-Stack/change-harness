(() => {
  "use strict";

  const STATE_LABELS = {
    unconfigured: "未接入",
    in_progress: "接入中",
    protected: "已受保护",
    attention: "需处理",
    pending_verification: "待验证",
    "self-hosted": "部署实例",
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
    required_check: "required check",
    authority: "Root 授权",
    authority_ceiling: "Root 风险上限",
    review_policy: "评审策略",
    seat_registry: "评审席注册表",
    standing_grant: "常设授权",
    hidden_tests: "隐藏测试",
    root_policy: "Root 策略",
    distribution: "分发",
    distribution_source: "分发来源",
    canary: "canary",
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
    previewToken: null,
    previewRepoId: null,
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

  function classificationLabel(value) {
    const labels = {
      new: "新仓库",
      partial: "部分配置",
      shadow: "影子模式",
      enforce: "已强制",
      "self-hosted": "部署实例",
    };
    return labels[value] || "未知";
  }

  function badge(label, tone) {
    return el("span", { class: `badge tone-${tone}`, text: label });
  }

  function stateBadge(value) {
    return el("span", { class: `state-badge tone-${stateTone(value)}`, text: stateLabel(value) });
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
    const labels = { done: "已完成", blocked: "受阻", doing: "进行中", todo: "待开始", pending_verification: "待验证" };
    const tones = { done: "ok", blocked: "fail", doing: "warn", todo: "skip", pending_verification: "warn" };
    return badge(labels[value] || "待开始", tones[value] || "skip");
  }

  function taskBadge(value) {
    const labels = {
      done: "已完成",
      blocked: "受阻",
      doing: "进行中",
      needs_operator: "需操作",
      todo: "待完成",
    };
    const tones = { done: "ok", blocked: "fail", doing: "warn", needs_operator: "warn", todo: "skip" };
    return badge(labels[value] || "待完成", tones[value] || "skip");
  }

  function formatTime(value) {
    if (!value) return "尚未检查";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString("zh-CN");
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

  function setFatal(title, body) {
    const node = $("fatal");
    node.hidden = false;
    node.replaceChildren(el("h2", { text: title }), el("p", { text: body }));
  }

  function clearFatal() {
    $("fatal").hidden = true;
    clear($("fatal"));
  }

  async function apiRequest(path, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    let response;
    try {
      response = await fetch(path, {
        ...options,
        headers: {
          Authorization: `Bearer ${state.token}`,
          Accept: "application/json",
          ...(options.headers || {}),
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
      throw new Error("会话令牌被拒绝，请重新运行 ch ui 并打开终端打印的 URL");
    }
    if (!response.ok) {
      throw new Error(body?.error?.message || `HTTP ${response.status}`);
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
      select.append(el("option", { value: "", text: "还没有仓库" }));
      select.disabled = true;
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
  }

  function renderAreaNav(area) {
    const nav = $("area-nav");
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
    const raw = location.hash.replace(/^#\/?/, "");
    if (!raw || raw === "repos") return { kind: "repos" };
    if (raw === "help") return { kind: "help" };
    const parts = raw.split("/");
    if (parts[0] === "r" && parts[1]) {
      const legacy = {
        home: "overview",
        status: "overview",
        admissions: "evidence",
        readiness: "evidence",
        trust: "evidence",
        config: "evidence",
      };
      const area = legacy[parts[2]] || parts[2] || "overview";
      return { kind: "repo", repoId: parts[1], area };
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
      el("span", { class: "repo-meta", text: `本地检出：${repo.display_name}` }),
      ...extra
    );
  }

  function pageHead(kicker, title, sub) {
    return el(
      "div",
      {},
      el("p", { class: "page-kicker", text: kicker }),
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

  function openDrawer(title, nodes) {
    state.lastFocus = document.activeElement;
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
    if (state.lastFocus && typeof state.lastFocus.focus === "function") state.lastFocus.focus();
    state.lastFocus = null;
    state.previewToken = null;
    state.previewRepoId = null;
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
        drawerSection("说明", el("p", { text: apiText(check.detail) || "尚未验证" })),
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

  function renderOverview(document) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const protection = document.protection || {};
    const primary = document.primary_action || {};
    const checked = document.last_checked ? `最近检查：${formatTime(document.last_checked)}` : "尚未生成保护快照";

    view.append(
      pageHead("概览", "仓库状态", checked),
      setRepoHead(repo),
      el(
        "section",
        { class: "hero" },
        el("h2", { text: stateLabel(document.display_state || document.state) }),
        el("p", { text: apiText(document.state_line) }),
        el(
          "div",
          { class: "hero-actions" },
          el("button", {
            class: "btn btn-primary",
            type: "button",
            text: primary.label || "继续接入",
            onclick: () => {
              if (primary.target === "evidence") navigate(`#/r/${repo.repo_id}/evidence`);
              else if (primary.target === "help") navigate("#/help");
              else navigate(`#/r/${repo.repo_id}/setup`);
            },
          }),
          el("button", {
            class: "btn btn-ghost",
            type: "button",
            text: "查看证据",
            onclick: () => navigate(`#/r/${repo.repo_id}/evidence`),
          })
        )
      ),
      el(
        "section",
        { class: "section" },
        el("div", { class: "section-head" }, el("div", {}, el("h3", { text: "接下来" }), el("p", { text: "只做当前这一步，其他步骤完成后会折叠。" }))),
        el(
          "ol",
          { class: "steps" },
          ...array(document.steps).map((step) =>
            el("li", {}, el("div", {}, el("strong", { text: step.title }), el("span", { text: step.detail })))
          )
        )
      ),
      el(
        "section",
        { class: "section" },
        el(
          "div",
          { class: "section-head" },
          el("div", {}, el("h3", { text: "保护依据" }), el("p", { text: "只有快照全部通过且未过期，才算已受保护。" }))
        ),
        el(
          "ul",
          { class: "basis" },
          ...array(document.basis).map((item) =>
            el(
              "li",
              {},
              el("div", {}, el("div", { class: "basis-title", text: item.label }), el("div", { class: "basis-detail", text: apiText(item.detail) })),
              checkBadge(item.status),
              el("button", {
                class: "btn btn-ghost btn-small",
                type: "button",
                text: "查看",
                onclick: () => showCheckDetail(protection, item.id),
              })
            )
          )
        )
      )
    );
    renderAreaNav("overview");
    window.document.title = `${repo.full_name} · Change Harness`;
  }

  function taskAction(task, repoId) {
    if (task.status === "done") return badge("已完成", "ok");
    const action = task.action || {};
    if (action.kind === "none") return badge("已完成", "ok");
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
      return el("button", {
        class: "btn btn-primary btn-small",
        type: "button",
        text: "预览并写入",
        onclick: () => previewScaffold(repoId),
      });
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

  function renderTask(task, repoId) {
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
      el("div", { class: "task-actions" }, taskAction(task, repoId))
    );
  }

  function isErrorDocument(document) {
    return !document || document.schema === "change-harness/ui-error/v0.1";
  }

  function r3CheckLabel(value) {
    return R3_CHECK_LABELS[value] || value;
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
    return el(
      "section",
      { class: "section card" },
      el(
        "div",
        { class: "section-head" },
        el(
          "div",
          {},
          el("h3", { text: "Reviewer 三席" }),
          el("p", { text: "只读状态；公钥导入、测试和 root 签名都在终端完成。页面不接收私钥或 token。" })
        ),
        badge(reviewerStateLabel(document.overall_state), reviewerStateTone(document.overall_state))
      ),
      document.error
        ? notice("reviewer 状态不可用", document.error, "danger")
        : null,
      !document.plan_present && !document.error
        ? notice(
            "还没有 reviewer plan",
            "先运行：ch reviewer setup --plan reviewer-plan.json；再按每个 seat 的交接命令导入 .pub。",
            "info"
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
                  el("strong", { text: row.seat || "reviewer" }),
                  badge(reviewerStateLabel(row.state), reviewerStateTone(row.state))
                ),
                el("p", { text: row.principal || "未注册 principal" }),
                el("p", {
                  class: "muted",
                  text: row.execution ? `${row.execution} · ${row.owner || "owner?"}` : "未规划 adapter",
                }),
                el("p", { class: "muted", text: row.key_present ? "公钥已导入" : "公钥未导入" }),
                row.errors?.length ? el("p", { class: "muted", text: row.errors.join("; ") }) : null,
                row.next_action && row.next_action !== "none"
                  ? commandBlock(row.next_action)
                  : null
              )
            )
          )
        : null,
      el(
        "div",
        { class: "reviewer-footer" },
        commandBlock("ch reviewer status --json"),
        document.plan_present
          ? el("span", { class: "muted", text: `plan: ${document.plan_path}` })
          : null
      )
    );
  }

  function r3Card(document) {
    const title = "R3 就绪";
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
                    ? el("p", { class: "task-detail", text: apiText(check.detail) })
                    : null,
                  check.fix
                    ? el("p", { class: "task-detail", text: `修复：${apiText(check.fix)}` })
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

  function renderSetup(document, r3 = state.setupR3, adoption = state.setupAdoption) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const protection = document.protection || {};
    const phases = array(document.phases);
    const currentPhase = document.current_phase;
    let expanded = state.expandedPhase || currentPhase || phases[0]?.id;

    const phaseNodes = phases.map((phase, index) => {
      const isOpen = phase.id === expanded;
      const bodyId = `phase-body-${index}`;
      const body = el(
        "div",
        { class: "phase-body", id: bodyId },
        ...array(phase.tasks).map((task) => renderTask(task, repo.repo_id))
      );
      const head = el(
        "button",
        {
          class: "phase-head",
          type: "button",
          "aria-expanded": String(isOpen),
          "aria-controls": bodyId,
        },
        el("span", { class: "phase-index", text: String(index + 1) }),
        el("h3", { text: phase.title }),
        el("span", { class: "phase-state" }, phaseBadge(phase.status))
      );
      head.addEventListener("click", () => {
        state.expandedPhase = expanded === phase.id ? null : phase.id;
        renderSetup(document);
      });
      return el("section", { class: "phase" }, head, isOpen ? body : null);
    });

    append(view, [
      pageHead("接入", "接入这个仓库", "一次只展开当前阶段；敏感操作只在终端执行。"),
      setRepoHead(repo, [
        stateBadge(protection.display_state || protection.state || "in_progress"),
        badge(classificationLabel(document.classification), "skip"),
      ]),
      notice(
        "安全边界",
        "本页可以预览并写入本地脚手架；App 安装、密钥、root 和 canary 需要操作员在终端或浏览器完成；浏览器不接收密钥。",
        "info"
      ),
      protection.display_state === "pending_verification"
        ? notice(
            "本地配置已存在",
            "App、root 或配置已经存在，但还没有有效的保护快照。优先运行 ch protection refresh；不要重复安装。",
            "warn"
          )
        : null,
      document.reconcile && (document.reconcile.reuse?.length || document.reconcile.repair?.length || document.reconcile.manual?.length)
        ? el(
            "section",
            { class: "section" },
            el("div", { class: "section-head" }, el("div", {}, el("h3", { text: "已有配置" }), el("p", { text: "老仓库先复用能复用的，不覆盖已有 App、密钥、root 或规则。" }))),
            el(
              "ul",
              { class: "steps" },
              ...(document.reconcile.reuse || []).map((item) => el("li", {}, el("div", {}, el("strong", { text: "复用" }), el("span", { text: item })))),
              ...(document.reconcile.repair || []).map((item) => el("li", {}, el("div", {}, el("strong", { text: "需修复" }), el("span", { text: item })))),
              ...(document.reconcile.manual || []).map((item) => el("li", {}, el("div", {}, el("strong", { text: "需人工" }), el("span", { text: item }))))
            )
          )
        : null,
      el(
        "section",
        { class: "section" },
        el("div", { class: "section-head" }, el("div", {}, el("h3", { text: "四阶段" }), el("p", { text: "已完成的阶段折叠；当前阶段默认展开。" }))),
        ...phaseNodes
      ),
      reviewerCard(document.reviewers),
      r3Card(r3),
      adoptionCard(adoption),
    ]);
    renderAreaNav("setup");
    window.document.title = `接入 · ${repo.full_name} · Change Harness`;
  }

  async function previewScaffold(repoId) {
    state.previewToken = null;
    state.previewRepoId = null;
    let document;
    try {
      document = await apiRequest(`/api/v1/repos/${repoId}/actions/scaffold`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: true }),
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
    const files = array(document.would_write || document.written);
    openDrawer(
      "预览写入",
      [
        drawerSection(
          "将写入",
          files.length
            ? el("div", {}, ...files.map((file) => el("p", { class: "small" }, el("code", { text: file }))))
            : el("p", { text: "没有需要写入的文件。" })
        ),
        drawerSection(
          "不会做",
          el("p", { text: "不会创建 App、不会上传密钥、不会生成 root 密钥、不会修改 GitHub 设置。" })
        ),
        drawerSection(
          "确认",
          el("p", {
            class: "small",
            text: `确认令牌只对这次预览的写入有效，截止 ${formatTime(document.preview_expires_at)}。`,
          })
        ),
        el("button", {
          class: "btn btn-primary",
          type: "button",
          text: "确认写入",
          onclick: () => applyScaffold(repoId, previewToken),
        }),
      ]
    );
  }

  async function applyScaffold(repoId, previewToken) {
    const token = typeof previewToken === "string" ? previewToken : "";
    if (!token || state.previewRepoId !== repoId || state.previewToken !== token) {
      closeDrawer();
      toast("预览已失效：缺少有效的确认令牌，未写入任何文件。请重新预览。");
      return;
    }
    try {
      await apiRequest(`/api/v1/repos/${repoId}/actions/scaffold`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview: false, preview_token: token }),
      });
      closeDrawer();
      toast("本地脚手架已写入");
      await refreshCurrent();
    } catch (error) {
      state.previewToken = null;
      state.previewRepoId = null;
      toast(`写入失败，请重新预览并检查：${error instanceof Error ? error.message : String(error)}`);
    }
  }

  function renderEvidenceSummary(document) {
    const view = $("view");
    clear(view);
    const repo = document.repo;
    const protection = document.protection || {};
    view.append(
      pageHead("证据", "能不能信", "先看三条摘要，再决定查看哪一块。"),
      setRepoHead(repo, [stateBadge(protection.display_state || protection.state || "in_progress")]),
      el(
        "section",
        { class: "section" },
        el(
          "ul",
          { class: "evidence-summary" },
          ...array(document.summary).map((item) =>
            el(
              "li",
              {},
              el("div", {}, el("h3", { text: item.label }), el("div", { class: "basis-detail", text: item.detail })),
              summaryBadge(item.status),
              el("button", {
                class: "btn btn-ghost btn-small",
                type: "button",
                text: "查看",
                onclick: () => showEvidenceSection(item.target),
              })
            )
          )
        )
      )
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
                  el("p", { class: "task-detail", text: apiText(check.reason) })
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
              : el("p", { text: "还没有账本事件。" })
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

  function renderRepos(document) {
    const view = $("view");
    clear(view);
    const repos = array(document.repos);
    view.append(
      pageHead("工作区", "全部仓库", "选择一个仓库；切换仓库不会改变授权。"),
      el(
        "div",
        { class: "hero-actions" },
        el("button", { class: "btn btn-ghost btn-small", type: "button", text: "清理失效检出", onclick: pruneWorkspace }),
        el("button", { class: "btn btn-primary btn-small", type: "button", text: "添加仓库", onclick: openAddRepo })
      ),
      repos.length
        ? table(
            ["仓库", "本地检出", "状态", "最近检查", "告警", "操作"],
            repos.map((summary) => [
              el("button", {
                class: "table-link",
                type: "button",
                text: summary.repo.full_name,
                onclick: () => navigate(`#/r/${summary.repo.repo_id}`),
              }),
              el("code", { text: summary.repo.display_name }),
              stateBadge(summary.protection_display || summary.protection_state || "in_progress"),
              formatTime(summary.last_checked),
              String(array(summary.warnings).length + (summary.error ? 1 : 0)),
              el("button", {
                class: "btn btn-ghost btn-small",
                type: "button",
                text: "移除",
                onclick: () => forgetRepo(summary.repo.repo_id, summary.repo.full_name),
              }),
            ])
          )
        : el(
            "div",
            { class: "empty" },
            el("h2", { text: "还没有仓库" }),
            el("p", { text: "添加一个本地检出开始。只写本地工作区注册表，不创建 App、密钥或 root。" }),
            el("button", { class: "btn btn-primary", type: "button", text: "添加仓库", onclick: openAddRepo })
          )
    );
    renderAreaNav("repos");
    window.document.title = "全部仓库 · Change Harness";
  }

  async function renderHelp() {
    const view = $("view");
    clear(view);
    let meta;
    try {
      meta = await apiRequest("/api/v1/meta");
    } catch (error) {
      view.append(notice("帮助不可用", error instanceof Error ? error.message : String(error), "danger"));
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
          ["仓库写入", "默认只读；安全的本地脚手架需预览确认"],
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
      el("section", { class: "section" }, el("div", { class: "chip-row" }, ...docs))
    );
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
      "workflow-pins": "workflow pin",
      cosign: "cosign",
    };
    return labels[value] || value;
  }

  function eventLabel(value) {
    const labels = { MERGED: "已合并", CONSUMED: "已消费", FAILED: "失败", REFUSED: "已拒绝", ALLOW: "允许", BLOCK: "阻止" };
    return labels[String(value || "").toUpperCase()] || value;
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
      "no self-hosted marker; treating this tree as a consumer deployment": "没有 self-hosted 标记；按消费者部署处理",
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
      setFatal("无法读取仓库", error instanceof Error ? error.message : String(error));
    }
  }

  async function route() {
    const sequence = ++state.routeSeq;
    const parsed = parseRoute();
    clearFatal();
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
      if (parsed.area === "setup") {
        state.expandedPhase = null;
        const document = await apiRequest(`/api/v1/repos/${parsed.repoId}/setup`);
        const [r3, adoption] = await Promise.all([
          optionalApi(`/api/v1/repos/${parsed.repoId}/r3`),
          optionalApi(`/api/v1/repos/${parsed.repoId}/adoption`),
        ]);
        if (sequence !== state.routeSeq) return;
        state.setupR3 = r3;
        state.setupAdoption = adoption;
        renderSetup(document, r3, adoption);
      } else if (parsed.area === "evidence") {
        const document = await apiRequest(`/api/v1/repos/${parsed.repoId}/evidence`);
        if (sequence !== state.routeSeq) return;
        renderEvidenceSummary(document);
      } else {
        const document = await apiRequest(`/api/v1/repos/${parsed.repoId}/overview`);
        if (sequence !== state.routeSeq) return;
        renderOverview(document);
      }
    } catch (error) {
      if (sequence !== state.routeSeq) return;
      setFatal("无法读取仓库", error instanceof Error ? error.message : String(error));
    }
  }

  function openAddRepo() {
    state.lastFocus = document.activeElement;
    $("add-repo-dialog").hidden = false;
    $("add-repo-error").hidden = true;
    $("repo-path").value = "";
    $("repo-name").value = "";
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
    const path = $("repo-path").value.trim();
    const fullName = $("repo-name").value.trim();
    const errorNode = $("add-repo-error");
    errorNode.hidden = true;
    if (!path) {
      errorNode.textContent = "请输入本地路径";
      errorNode.hidden = false;
      return;
    }
    const submit = event.target.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      const result = await apiRequest("/api/v1/workspace/repos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path, full_name: fullName || undefined }),
      });
      closeAddRepo();
      toast("仓库已添加");
      await loadWorkspace();
      navigate(`#/r/${result.repo.repo_id}`);
    } catch (error) {
      errorNode.textContent = error instanceof Error ? error.message : String(error);
      errorNode.hidden = false;
    } finally {
      submit.disabled = false;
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
      const label = dark ? "切换到浅色主题" : "切换到深色主题";
      themeButton.setAttribute("aria-label", label);
      themeButton.setAttribute("title", label);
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
      const id = event.target.value;
      if (!id) return;
      state.activeId = id;
      apiRequest("/api/v1/workspace/active", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_id: id }),
      }).catch(() => {});
      navigate(`#/r/${id}`);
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
    document.querySelectorAll("[data-area]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!state.activeId) return;
        navigate(`#/r/${state.activeId}${button.dataset.area === "overview" ? "" : `/${button.dataset.area}`}`);
      });
    });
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
      route();
    });
  }

  async function init() {
    const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
    const fromHash = hash.get("token");
    if (fromHash) {
      state.token = fromHash;
      try {
        sessionStorage.setItem("ch_ui_token", fromHash);
      } catch {
        /* ignore */
      }
      try {
        history.replaceState(null, "", location.pathname);
      } catch {
        /* ignore */
      }
    } else {
      try {
        state.token = sessionStorage.getItem("ch_ui_token") || "";
      } catch {
        state.token = "";
      }
    }
    initTheme();
    bindEvents();
    if (!state.token) {
      setFatal("缺少会话令牌", "请重新运行 ch ui，并打开终端打印的 URL。令牌只在 URL 片段中。");
      return;
    }
    try {
      await loadWorkspace();
    } catch (error) {
      setFatal("无法读取仓库", error instanceof Error ? error.message : String(error));
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
