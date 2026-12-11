const state = {
  token: localStorage.getItem("doubao_token") || "",
  accounts: [],
  artifacts: [],
  tasks: [],
  settings: null,
  filterAccount: "",
  filterKind: "",
};

const $ = (sel) => document.querySelector(sel);

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function q(path) {
  if (!state.token) return path;
  return `${path}${path.includes("?") ? "&" : "?"}token=${encodeURIComponent(state.token)}`;
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    toast("需要本地 Token，请在右上角填写");
    $("#token").focus();
    throw new Error("unauthorized");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail ? JSON.stringify(data.detail) : `HTTP ${response.status}`);
  }
  return data;
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => (el.hidden = true), 2800);
}

function fmtTime(value) {
  if (!value) return "-";
  if (typeof value === "number") {
    return new Date(value * 1000).toLocaleString();
  }
  const normalized = String(value).replace(/([+-]\d{2})(\d{2})$/, "$1:$2");
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

function accountStatus(account) {
  const now = Date.now() / 1000;
  if (account.cooldown_until && account.cooldown_until > now) {
    return ["冷却中", "amber"];
  }
  if (account.status === "active" && account.available !== false) return ["可用", "green"];
  if (account.status === "needs_login") return ["需要登录", "amber"];
  if (account.status === "disabled") return ["已禁用", "red"];
  return [account.status || "未知", ""];
}

async function loadAccounts() {
  try {
    const data = await api("/api/accounts");
    state.accounts = data.data || [];
    renderAccounts();
  } catch (error) {
    if (error.message !== "unauthorized") console.error(error);
  }
}

function renderAccounts() {
  const root = $("#accounts");
  $("#accounts-meta").textContent = `${state.accounts.length} 个账号`;
  if (!state.accounts.length) {
    root.innerHTML = `<div class="empty"><strong>还没有账号</strong><p>点击下方按钮创建并扫码登录。</p></div>`;
  }
  root.innerHTML = state.accounts
    .map((account) => {
      const [label, color] = accountStatus(account);
      const login = account.login || { status: "idle" };
      const cooldown =
        account.cooldown_until && account.cooldown_until > Date.now() / 1000
          ? fmtTime(account.cooldown_until)
          : "-";
      const loginBadge =
        login.status === "waiting"
          ? `<span class="badge blue">等待扫码</span>`
          : login.status === "failed"
          ? `<span class="badge red">登录失败</span>`
          : "";
      return `
        <article class="card">
          <div class="card-head">
            <div class="card-title"><span class="dot ${esc(account.status)}"></span>${esc(account.name)} ${loginBadge}</div>
            <span class="badge ${color}">${esc(label)}</span>
          </div>
          <dl class="kv">
            <dt>显示名</dt><dd>${esc(account.display_name || "-")}</dd>
            <dt>最近使用</dt><dd>${account.last_used_at ? fmtTime(account.last_used_at) : "从未使用"}</dd>
            <dt>额度冷却</dt><dd>${esc(cooldown)}</dd>
            <dt>Profile</dt><dd>${esc(account.profile_dir)}</dd>
          </dl>
          <div class="card-actions">
            <button class="btn primary" data-login="${esc(account.name)}" data-login-state="${esc(login.status)}">${
              login.status === "waiting"
                ? "继续扫码"
                : account.status === "active"
                ? "重新登录"
                : "扫码登录"
            }</button>
            <button class="btn danger" data-delete-account="${esc(account.name)}">删除</button>
          </div>
        </article>`;
    })
    .join("") +
    `<button type="button" class="card add-account" id="add-account">
       <span class="plus">+</span>
       <strong>添加账号</strong>
       <small>新开一个独立 Chrome 实例，扫码登录</small>
     </button>`;
  root.querySelectorAll("[data-login]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.loginState === "waiting") {
        openLoginModal(button.dataset.login);
      } else {
        startLogin(button.dataset.login);
      }
    });
  });
  root.querySelectorAll("[data-delete-account]").forEach((button) => {
    button.addEventListener("click", () => removeAccount(button.dataset.deleteAccount));
  });
  const addButton = $("#add-account");
  if (addButton) addButton.addEventListener("click", openAddAccountModal);
}

async function removeAccount(name) {
  if (
    !confirm(`确定删除账号 "${name}"？\n会删除本地 profile 和登录状态，不影响豆包账号本身。`)
  ) {
    return;
  }
  try {
    const result = await api(
      `/api/accounts/${encodeURIComponent(name)}?delete_profile=true`,
      { method: "DELETE" }
    );
    toast(result.profile_removed ? "账号和本地 profile 已删除" : "账号已删除（profile 未删除）");
    await loadAccounts();
  } catch (error) {
    if (error.message !== "unauthorized") toast(`删除失败: ${error.message}`);
  }
}

function openAddAccountModal() {
  const existing = new Set(state.accounts.map((account) => account.name));
  let index = state.accounts.length + 1;
  let suggestion = `account-${index}`;
  while (existing.has(suggestion)) suggestion = `account-${++index}`;
  $("#modal-body").innerHTML = `
    <div class="add-modal">
      <h3>添加账号</h3>
      <p class="muted">会创建一个独立的 Chrome profile，并打开扫码登录。</p>
      <input id="new-account-name" maxlength="32" value="${esc(suggestion)}" />
      <p id="add-error" class="form-error" hidden></p>
      <div class="add-actions">
        <button class="btn primary" id="create-account">创建并扫码</button>
      </div>
    </div>`;
  $("#modal").hidden = false;
  const input = $("#new-account-name");
  input.focus();
  input.select();
  $("#create-account").addEventListener("click", createAccount);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") createAccount();
  });
}

async function createAccount() {
  const input = $("#new-account-name");
  const error = $("#add-error");
  const name = input.value.trim();
  if (!/^[A-Za-z0-9_-]{1,32}$/.test(name)) {
    error.textContent = "账号名只能包含字母、数字、下划线和中划线，最长 32 位";
    error.hidden = false;
    return;
  }
  if (state.accounts.some((account) => account.name === name)) {
    error.textContent = "账号名已存在";
    error.hidden = false;
    return;
  }
  try {
    await api(`/api/accounts/${encodeURIComponent(name)}/login`, { method: "POST" });
    openLoginModal(name);
  } catch (exc) {
    error.textContent = exc.message;
    error.hidden = false;
  }
}

async function startLogin(name) {
  try {
    await api(`/api/accounts/${encodeURIComponent(name)}/login`, { method: "POST" });
    openLoginModal(name);
  } catch (error) {
    if (error.message !== "unauthorized") toast(`登录启动失败: ${error.message}`);
  }
}

function openLoginModal(name) {
  const modal = $("#modal");
  const body = $("#modal-body");
  body.innerHTML = `
    <div class="qr-wrap">
      <h3>登录账号 ${esc(name)}</h3>
      <p class="muted">用豆包 App 扫描二维码，或在服务器屏幕上找到弹出的 Chrome 窗口。登录会中断该账号正在运行的任务。</p>
      <img id="login-qr" alt="登录二维码" onerror="this.style.display='none'" />
      <div class="qr-status" id="login-status">正在启动浏览器...</div>
    </div>`;
  modal.hidden = false;
  let timer = null;
  let lastQr = 0;

  const poll = async () => {
    try {
      const session = await api(`/api/accounts/${encodeURIComponent(name)}/login`);
      const statusEl = $("#login-status");
      if (statusEl) statusEl.textContent = session.message || session.status;
      if (session.qr && Date.now() - lastQr > 1500) {
        lastQr = Date.now();
        const img = $("#login-qr");
        if (img) {
          img.style.display = "";
          img.src = q(`/api/accounts/${encodeURIComponent(name)}/login/qr?ts=${lastQr}`);
        }
      }
      if (session.status === "succeeded") {
        clearInterval(timer);
        toast("登录成功");
        setTimeout(() => {
          modal.hidden = true;
          loadAccounts();
        }, 900);
      } else if (session.status === "failed") {
        clearInterval(timer);
        if (statusEl) statusEl.textContent = `登录失败: ${session.message}`;
      }
    } catch (error) {
      if (error.message !== "unauthorized") console.error(error);
    }
  };
  poll();
  timer = setInterval(poll, 2000);
  modal.dataset.timer = String(timer);
}

async function loadSettings() {
  try {
    state.settings = await api("/api/settings");
    $("#tabs").value = state.settings.tabs_per_account;
    $("#maxp").value = state.settings.configured_max_parallel;
    $("#remove-watermark").checked = Boolean(state.settings.remove_watermark);
    $("#settings-info").textContent =
      `当前生效：同账号 ${state.settings.tabs_per_account} 路，全局 ${state.settings.max_parallel} 路 · ` +
      `产物目录 ${state.settings.output_dir} · 模式 ${state.settings.mode}`;
  } catch (error) {
    if (error.message !== "unauthorized") console.error(error);
  }
}

async function saveSettings() {
  try {
    const tabs = Number($("#tabs").value);
    const maxp = Number($("#maxp").value);
    state.settings = await api("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({
        tabs_per_account: tabs,
        max_parallel: maxp,
        remove_watermark: $("#remove-watermark").checked,
      }),
    });
    toast("并发设置已生效");
    await loadSettings();
    await loadAccounts();
  } catch (error) {
    if (error.message !== "unauthorized") toast(`保存失败: ${error.message}`);
  }
}

function mediaUrl(taskId, filename) {
  return q(`/v1/files/${encodeURIComponent(taskId)}/${encodeURIComponent(filename)}`);
}

async function loadArtifacts() {
  try {
    const data = await api("/api/artifacts");
    state.artifacts = data.data || [];
    renderArtifacts();
  } catch (error) {
    if (error.message !== "unauthorized") console.error(error);
  }
}

function renderArtifacts() {
  const root = $("#artifacts");
  const accounts = [...new Set(state.artifacts.map((item) => item.account).filter(Boolean))].sort();
  const select = $("#filter-account");
  const current = state.filterAccount;
  if (select.dataset.options !== accounts.join("|")) {
    select.innerHTML =
      `<option value="">全部账号</option>` +
      accounts.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
    select.dataset.options = accounts.join("|");
    select.value = accounts.includes(current) ? current : "";
    state.filterAccount = select.value;
  }

  const filtered = state.artifacts.filter(
    (item) =>
      (!state.filterAccount || item.account === state.filterAccount) &&
      (!state.filterKind || item.kind === state.filterKind)
  );
  $("#artifacts-meta").textContent = `${filtered.length} / ${state.artifacts.length} 个产物`;
  $("#filter-count").textContent =
    state.filterAccount || state.filterKind
      ? `筛选：${state.filterAccount || "全部账号"} · ${state.filterKind ? (state.filterKind === "image" ? "图片" : "视频") : "全部类型"}`
      : "";
  $("#empty").hidden = filtered.length > 0;
  $("#empty").innerHTML =
    state.artifacts.length === 0
      ? `<strong>还没有产物</strong><p>用 CLI 或 HTTP 接口生成后，会出现在这里。</p>`
      : `<strong>没有符合筛选的产物</strong><p>换个账号或类型试试。</p>`;
  root.innerHTML = filtered
    .map((item) => {
      const file = item.clean_file || item.files?.[0]?.name;
      const isVideo = item.kind === "video" || /\.(mp4|mov)$/i.test(file || "");
      const media = file
        ? isVideo
          ? `<video src="${mediaUrl(item.task_id, file)}" preload="metadata" muted></video><span class="play">▶</span>`
          : `<img src="${mediaUrl(item.task_id, file)}" alt="" loading="lazy" />`
        : `<span class="muted">无媒体文件</span>`;
      const conversation = item.conversation_url
        ? `<button class="btn" data-open-conv="${esc(item.conversation_url)}">打开会话</button>`
        : "";
      const download = file
        ? `<a class="btn" href="${mediaUrl(item.task_id, file)}" download="${esc(file)}">下载</a>`
        : "";
      return `
        <article class="artifact">
          <div class="media" data-preview="${esc(item.task_id)}" data-file="${esc(file || "")}" data-kind="${esc(item.kind || "")}">${media}</div>
          <div class="artifact-body">
            <div class="prompt">${esc(item.prompt || "(无提示词)")}</div>
            <div class="meta-row">
              <span class="badge ${item.kind === "video" ? "blue" : ""}">${item.kind === "video" ? "视频" : "图片"}</span>
              ${item.watermark_removed ? '<span class="badge green">已去水印</span>' : ""}
              <span>${esc(item.account || "-")}</span>
              <span>${esc(fmtTime(item.created_at))}</span>
            </div>
            <div class="artifact-actions">
              ${download}
              ${conversation}
              <button class="btn danger" data-delete="${esc(item.task_id)}">删除</button>
            </div>
          </div>
        </article>`;
    })
    .join("");

  root.querySelectorAll("[data-preview]").forEach((node) => {
    node.addEventListener("click", () => {
      const item = state.artifacts.find((entry) => entry.task_id === node.dataset.preview);
      if (item) openPreview(item, node.dataset.file);
    });
  });
  root.querySelectorAll("[data-open-conv]").forEach((node) => {
    node.addEventListener("click", () => window.open(node.dataset.openConv, "_blank"));
  });
  root.querySelectorAll("[data-delete]").forEach((node) => {
    node.addEventListener("click", () => removeArtifact(node.dataset.delete));
  });
}

function openPreview(item, filename) {
  if (!filename) return;
  const url = mediaUrl(item.task_id, filename);
  const isVideo = item.kind === "video" || /\.(mp4|mov)$/i.test(filename);
  $("#modal-body").innerHTML = isVideo
    ? `<video class="preview" src="${url}" controls autoplay></video>`
    : `<img class="preview" src="${url}" alt="" />`;
  $("#modal").hidden = false;
}

async function removeArtifact(taskId) {
  if (!confirm("删除这个产物？本地文件会被移除，豆包会话不受影响。")) return;
  try {
    await api(`/api/artifacts/${encodeURIComponent(taskId)}`, { method: "DELETE" });
    toast("已删除");
    await loadArtifacts();
  } catch (error) {
    if (error.message !== "unauthorized") toast(`删除失败: ${error.message}`);
  }
}

async function loadTasks() {
  try {
    const data = await api("/api/tasks");
    state.tasks = data.data || [];
    renderRunning();
  } catch (error) {
    if (error.message !== "unauthorized") console.error(error);
  }
}

function renderRunning() {
  const active = state.tasks.filter((task) => ["queued", "running"].includes(task.status));
  $("#running").innerHTML = active
    .map(
      (task) => `
      <div class="run-item">
        <span class="badge ${task.status === "running" ? "blue" : ""}">${task.status === "running" ? "运行中" : "排队中"}</span>
        <span class="run-prompt">${esc(task.prompt)}</span>
        <span class="muted">${esc(task.account || "自动")}</span>
        <span class="progress">${esc(task.progress || "")}</span>
      </div>`
    )
    .join("");
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === name);
  });
  document.querySelectorAll(".tab").forEach((section) => {
    section.classList.toggle("active", section.id === `tab-${name}`);
  });
  if (name === "artifacts") {
    loadArtifacts();
    loadTasks();
  }
  if (name === "settings") loadSettings();
}

function init() {
  $("#token").value = state.token;
  $("#token").addEventListener("change", (event) => {
    state.token = event.target.value.trim();
    localStorage.setItem("doubao_token", state.token);
    loadAll();
  });
  $("#refresh").addEventListener("click", loadAll);
  $("#filter-account").addEventListener("change", (event) => {
    state.filterAccount = event.target.value;
    renderArtifacts();
  });
  $("#filter-kind").addEventListener("change", (event) => {
    state.filterKind = event.target.value;
    renderArtifacts();
  });
  $("#save-settings").addEventListener("click", saveSettings);
  $("#modal-close").addEventListener("click", () => {
    const timer = Number($("#modal").dataset.timer || 0);
    if (timer) clearInterval(timer);
    $("#modal").hidden = true;
    $("#modal-body").innerHTML = "";
  });
  $("#modal").addEventListener("click", (event) => {
    if (event.target.id === "modal") $("#modal-close").click();
  });
  document.querySelectorAll(".tab-btn").forEach((button) => {
    button.addEventListener("click", () => switchTab(button.dataset.tab));
  });

  loadAll();
  setInterval(loadAccounts, 5000);
  setInterval(loadTasks, 3000);
  setInterval(() => {
    if ($("#tab-artifacts").classList.contains("active")) loadArtifacts();
  }, 20000);
}

async function loadAll() {
  await Promise.all([loadAccounts(), loadSettings(), loadArtifacts(), loadTasks()]);
}

init();
