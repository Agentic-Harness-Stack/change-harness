(() => {
  "use strict";

  const pages = new Map(
    Array.from(document.querySelectorAll(".page")).map((page) => [page.id.replace("page-", ""), page])
  );
  const tabs = document.querySelectorAll(".tab[data-page]");
  const repoRows = document.querySelectorAll(".repo-row");

  function showPage(name) {
    if (!pages.has(name)) name = "overview";
    pages.forEach((page, key) => page.classList.toggle("active", key === name));
    tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.page === name));
    if (name === "operations") document.body.classList.add("remote-mode");
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  document.addEventListener("click", (event) => {
    const pageTarget = event.target.closest("[data-page]");
    if (pageTarget) {
      const repo = pageTarget.dataset.repo;
      if (repo) selectRepo(repo);
      showPage(pageTarget.dataset.page);
      return;
    }
    const filter = event.target.closest("[data-filter]");
    if (filter) {
      filterEvidence(filter.dataset.filter);
      return;
    }
    const open = event.target.closest("[data-open]");
    if (open) {
      if (open.dataset.open === "add-repo") openModal();
      if (open.dataset.open === "evidence-drawer") openDrawer();
      return;
    }
    const close = event.target.closest("[data-close]");
    if (close) {
      if (close.dataset.close === "drawer") closeDrawer();
      if (close.dataset.close === "modal") closeModal();
      return;
    }
    const mode = event.target.closest("[data-mode]");
    if (mode) {
      document.body.classList.toggle("remote-mode", mode.dataset.mode === "remote");
      document.querySelectorAll("[data-mode]").forEach((item) => item.classList.toggle("active", item === mode));
      updateContext(mode.dataset.mode);
      return;
    }
    if (event.target.closest("[data-add-seat]")) {
      addSeat();
      return;
    }
    const step = event.target.closest(".step[data-step]");
    if (step) {
      document.querySelectorAll(".step").forEach((item) => item.classList.remove("active"));
      step.classList.add("active");
      document.querySelectorAll(".step-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.dataset.stepPanel === step.dataset.step);
      });
      return;
    }
    const repo = event.target.closest(".repo-row[data-repo]");
    if (repo) selectRepo(repo.dataset.repo);
  });

  function filterEvidence(type) {
    document.querySelectorAll("[data-filter]").forEach((chip) => {
      const active = chip.dataset.filter === type;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-pressed", String(active));
    });
    let visible = 0;
    document.querySelectorAll(".evidence-row[data-evidence-type]").forEach((row) => {
      const show = type === "all" || row.dataset.evidenceType === type;
      row.hidden = !show;
      if (show) visible += 1;
    });
    document.querySelector(".evidence-empty").hidden = visible !== 0;
  }

  function selectRepo(id) {
    repoRows.forEach((row) => row.classList.toggle("active", row.dataset.repo === id));
    const name = {
      payments: "acme/payments",
      identity: "acme/identity",
      edge: "platform/edge",
    }[id] || "acme/payments";
    document.getElementById("context-title").textContent = name;
  }

  function updateContext(mode) {
    const remote = mode === "remote";
    document.getElementById("context-kicker").textContent = remote ? "Tenant · Acme" : "仓库";
    document.getElementById("context-meta").textContent = remote
      ? "operator: security@acme · 只读"
      : "本地检出 · 2 分钟前检查";
    document.getElementById("context-status").textContent = remote ? "只读模式" : "需要处理";
    document.getElementById("context-status").className = remote ? "status-pill info" : "status-pill warn";
    if (!remote) showPage("overview");
  }

  function addSeat() {
    const grid = document.getElementById("seat-grid");
    const addTile = grid.querySelector(".add-seat");
    const count = grid.querySelectorAll(".seat:not(.add-seat)").length + 1;
    const seat = document.createElement("article");
    seat.className = "seat";
    seat.innerHTML = `<div><strong>custom_reviewer_${count}</strong><span class="status-pill muted">未配置</span></div><p>负责人：未注册</p><p>公钥：未导入</p><button class="link" type="button">查看交接</button>`;
    grid.insertBefore(seat, addTile);
    document.getElementById("seat-caption").textContent = `最低 3 席，当前 ${count} 席；可按资源继续扩展。`;
  }

  function openDrawer() {
    document.getElementById("drawer-backdrop").hidden = false;
    document.getElementById("drawer").hidden = false;
    document.getElementById("drawer-body").innerHTML = `
      <p class="eyebrow">证据详情</p>
      <h2 style="font-size:20px">Required check 尚未生效</h2>
      <p>证明内容：默认分支的 required check 未包含 <code>change-harness/verdict</code>。</p>
      <h3>来源</h3><p>ruleset 检查 · 本地只读</p>
      <h3>时间</h3><p>2 分钟前 · 新鲜</p>
      <h3>状态</h3><p><span class="status-pill warn">需注意</span></p>
      <h3>修复方式</h3><p>在 GitHub ruleset 中要求 <code>change-harness/verdict</code>，然后回到接入页重新检查。</p>
      <h3>限制</h3><p>本界面只展示证据，不替代账本和 root 验证。</p>
    `;
  }

  function closeDrawer() {
    document.getElementById("drawer-backdrop").hidden = true;
    document.getElementById("drawer").hidden = true;
  }

  function openModal() {
    document.getElementById("modal-backdrop").hidden = false;
  }

  function closeModal() {
    document.getElementById("modal-backdrop").hidden = true;
  }

  document.getElementById("repo-picker").addEventListener("click", () => showPage("repos"));

  document.getElementById("add-repo-form").addEventListener("submit", (event) => {
    event.preventDefault();
    closeModal();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!document.getElementById("drawer").hidden) closeDrawer();
    if (!document.getElementById("modal-backdrop").hidden) closeModal();
  });
})();
