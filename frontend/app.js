(() => {
  const TOKEN_KEY = "infergate_token";
  const THEME_KEY = "infergate_theme";

  const state = {
    token: localStorage.getItem(TOKEN_KEY) || "",
    user: null,
    models: [],
    sessions: [],
    activeSessionId: null,
    authMode: "login",
    busy: false,
    telemetryOpen: window.innerWidth > 900,
    telemetryTimer: null,
    modelsTimer: null,
  };

  const el = {
    authView: document.getElementById("auth-view"),
    appView: document.getElementById("app-view"),
    authForm: document.getElementById("auth-form"),
    authSubtitle: document.getElementById("auth-subtitle"),
    authUsername: document.getElementById("auth-username"),
    authPassword: document.getElementById("auth-password"),
    authError: document.getElementById("auth-error"),
    authSubmit: document.getElementById("auth-submit"),
    authSwitchText: document.getElementById("auth-switch-text"),
    authSwitchBtn: document.getElementById("auth-switch-btn"),
    sessionList: document.getElementById("session-list"),
    newChatBtn: document.getElementById("new-chat-btn"),
    currentUsername: document.getElementById("current-username"),
    logoutBtn: document.getElementById("logout-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    chatTitle: document.getElementById("chat-title"),
    renameChatBtn: document.getElementById("rename-chat-btn"),
    modelSelect: document.getElementById("model-select"),
    messagesList: document.getElementById("messages-list"),
    emptyState: document.getElementById("empty-state"),
    composerForm: document.getElementById("composer-form"),
    messageInput: document.getElementById("message-input"),
    sendBtn: document.getElementById("send-btn"),
    telemetryToggle: document.getElementById("telemetry-toggle"),
    telemetryClose: document.getElementById("telemetry-close"),
    modelsHealthList: document.getElementById("models-health-list"),
    summaryTbody: document.getElementById("summary-tbody"),
    tModel: document.getElementById("t-model"),
    tWorker: document.getElementById("t-worker"),
    tGw: document.getElementById("t-gw"),
    tInf: document.getElementById("t-inf"),
    tTok: document.getElementById("t-tok"),
    tTps: document.getElementById("t-tps"),
  };

  function applyTheme(theme) {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
      el.themeToggle.textContent = "☀";
    } else {
      document.documentElement.removeAttribute("data-theme");
      el.themeToggle.textContent = "☾";
    }
    localStorage.setItem(THEME_KEY, theme);
  }

  async function api(path, opts = {}) {
    const headers = new Headers(opts.headers || {});
    if (state.token) {
      headers.set("Authorization", `Bearer ${state.token}`);
    }
    if (opts.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const res = await fetch(path, { ...opts, headers });
    if (res.status === 401 && !path.startsWith("/api/auth/login")) {
      clearAuth();
      throw new Error("Session expired. Please sign in again.");
    }
    if (res.status === 204) {
      return null;
    }

    const text = await res.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { detail: text };
      }
    }
    if (!res.ok) {
      throw new Error((data && data.detail) || `Request failed (${res.status})`);
    }
    return data;
  }

  function clearAuth() {
    state.token = "";
    state.user = null;
    state.sessions = [];
    state.activeSessionId = null;
    localStorage.removeItem(TOKEN_KEY);
    stopPolling();
    showAuthView();
  }

  function showAuthView() {
    el.appView.hidden = true;
    el.authView.hidden = false;
    el.authError.hidden = true;
    el.authUsername.focus();
  }

  function showAppView() {
    el.authView.hidden = true;
    el.appView.hidden = false;
    el.currentUsername.textContent = state.user ? state.user.username : "";
    syncTelemetryVisibility();
    startPolling();
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    el.authError.hidden = true;
    if (mode === "register") {
      el.authSubtitle.textContent = "Create an isolated tenant account";
      el.authSubmit.textContent = "Create account";
      el.authSwitchText.textContent = "Already have an account?";
      el.authSwitchBtn.textContent = "Sign in";
    } else {
      el.authSubtitle.textContent = "Sign in to your isolated inference workspace";
      el.authSubmit.textContent = "Sign in";
      el.authSwitchText.textContent = "No account yet?";
      el.authSwitchBtn.textContent = "Create account";
    }
  }

  function renderModels() {
    const activeSession = state.sessions.find((s) => s.id === state.activeSessionId);
    const currentValue = activeSession ? activeSession.model_key : el.modelSelect.value;

    el.modelSelect.replaceChildren();
    el.modelsHealthList.replaceChildren();

    for (const model of state.models) {
      const opt = document.createElement("option");
      opt.value = model.key;
      opt.textContent = `${model.display_name} (${model.status})`;
      opt.disabled = model.status !== "ok";
      el.modelSelect.appendChild(opt);

      const li = document.createElement("li");
      li.className = "health-item";
      const nameSpan = document.createElement("span");
      nameSpan.textContent = model.key;
      const statusSpan = document.createElement("span");
      statusSpan.className = `status-pill status-${model.status}`;
      statusSpan.textContent = `● ${model.status}`;
      li.appendChild(nameSpan);
      li.appendChild(statusSpan);
      el.modelsHealthList.appendChild(li);
    }

    if (currentValue && state.models.some((m) => m.key === currentValue)) {
      el.modelSelect.value = currentValue;
    } else if (state.models.length > 0) {
      const okModel = state.models.find((m) => m.status === "ok") || state.models[0];
      el.modelSelect.value = okModel.key;
    }
  }

  function renderSessions() {
    el.sessionList.replaceChildren();
    for (const session of state.sessions) {
      const item = document.createElement("div");
      item.className = "session-item" + (session.id === state.activeSessionId ? " active" : "");

      const meta = document.createElement("div");
      meta.className = "session-meta";
      const title = document.createElement("span");
      title.className = "session-title";
      title.textContent = session.title;
      const sub = document.createElement("span");
      sub.className = "session-sub";
      sub.textContent = `${session.model_key} · ${session.message_count} msgs`;
      meta.appendChild(title);
      meta.appendChild(sub);

      const actions = document.createElement("div");
      actions.className = "session-actions";

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "session-act session-edit";
      editBtn.title = "Rename chat";
      editBtn.textContent = "✎";
      editBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        startInlineRename(title, session.id, session.title, actions);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "session-act session-del";
      delBtn.title = "Delete chat";
      delBtn.textContent = "✕";
      delBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        deleteSession(session.id);
      });

      actions.appendChild(editBtn);
      actions.appendChild(delBtn);

      item.appendChild(meta);
      item.appendChild(actions);
      item.addEventListener("click", () => selectSession(session.id));
      el.sessionList.appendChild(item);
    }
  }

  function appendMessageBubble(role, text, tagText = "") {
    if (el.emptyState && el.emptyState.parentNode === el.messagesList) {
      el.messagesList.removeChild(el.emptyState);
    }
    const row = document.createElement("div");
    row.className = `msg-row ${role}`;

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.textContent = text;
    row.appendChild(bubble);

    if (tagText) {
      const tag = document.createElement("span");
      tag.className = "msg-tag";
      tag.textContent = tagText;
      row.appendChild(tag);
    }

    el.messagesList.appendChild(row);
    el.messagesList.scrollTop = el.messagesList.scrollHeight;
    return row;
  }

  function renderMessages(messages) {
    el.messagesList.replaceChildren();
    if (!messages.length) {
      el.messagesList.appendChild(el.emptyState);
      return;
    }
    for (const m of messages) {
      const tag = m.role === "assistant" && m.model_key ? m.model_key : "";
      appendMessageBubble(m.role, m.content, tag);
    }
  }

  function updateLastTelemetry(t) {
    if (!t) return;
    el.tModel.textContent = t.model_key || "—";
    el.tWorker.textContent = t.worker_addr || "—";
    el.tGw.textContent = t.gateway_latency_ms != null ? `${t.gateway_latency_ms} ms` : "—";
    el.tInf.textContent = t.inference_ms != null ? `${t.inference_ms} ms` : "—";
    const pt = t.prompt_tokens != null ? t.prompt_tokens : "?";
    const ct = t.completion_tokens != null ? t.completion_tokens : "?";
    el.tTok.textContent = `${pt} in / ${ct} out`;
    el.tTps.textContent = t.tokens_per_sec != null ? `${t.tokens_per_sec} tok/s` : "—";
  }

  function renderTelemetrySummary(items) {
    el.summaryTbody.replaceChildren();
    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = "muted";
      td.textContent = "No requests yet";
      tr.appendChild(td);
      el.summaryTbody.appendChild(tr);
      return;
    }

    for (const item of items) {
      const tr = document.createElement("tr");
      const cells = [
        item.model_key,
        String(item.requests),
        String(item.errors),
        `${item.p95_latency_ms}ms`,
        item.avg_tokens_per_sec != null ? String(item.avg_tokens_per_sec) : "—",
      ];
      for (const value of cells) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      }
      el.summaryTbody.appendChild(tr);
    }
  }

  async function refreshModels() {
    try {
      state.models = await api("/api/models");
      renderModels();
    } catch {
      // Errors handled silently during background poll unless auth expires (401).
    }
  }

  async function refreshTelemetrySummary() {
    if (!state.telemetryOpen || !state.token) return;
    try {
      const items = await api("/api/telemetry/summary?window_minutes=5");
      renderTelemetrySummary(items);
    } catch {
      // Handled by api() on 401.
    }
  }

  async function refreshSessions() {
    state.sessions = await api("/api/sessions");
    renderSessions();
  }

  async function renameSession(sessionId, newTitle) {
    const trimmed = newTitle.trim().slice(0, 80);
    if (!trimmed) return;
    const updated = await api(`/api/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify({ title: trimmed }),
    });
    const idx = state.sessions.findIndex((s) => s.id === updated.id);
    if (idx !== -1) state.sessions[idx] = updated;
    if (state.activeSessionId === updated.id) {
      el.chatTitle.textContent = updated.title;
    }
    renderSessions();
  }

  function startInlineRename(targetEl, sessionId, currentTitle, hideSibling = null) {
    if (!sessionId || targetEl.parentNode.querySelector(".title-input")) return;

    const input = document.createElement("input");
    input.type = "text";
    input.className = "title-input";
    input.maxLength = 80;
    input.value = currentTitle;

    targetEl.hidden = true;
    if (hideSibling) hideSibling.hidden = true;
    targetEl.parentNode.insertBefore(input, targetEl);
    input.focus();
    input.select();

    let done = false;
    const finish = async (save) => {
      if (done) return;
      done = true;
      const nextTitle = input.value.trim().slice(0, 80);
      input.remove();
      targetEl.hidden = false;
      if (hideSibling) hideSibling.hidden = false;
      if (save && nextTitle && nextTitle !== currentTitle) {
        try {
          await renameSession(sessionId, nextTitle);
        } catch {
          // Keep previous title if rename request fails.
        }
      }
    };

    input.addEventListener("click", (ev) => ev.stopPropagation());
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        finish(true);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        finish(false);
      }
    });
    input.addEventListener("blur", () => finish(true));
  }

  async function selectSession(sessionId) {
    state.activeSessionId = sessionId;
    renderSessions();
    const detail = await api(`/api/sessions/${sessionId}`);
    el.chatTitle.textContent = detail.session.title;
    el.renameChatBtn.hidden = false;
    el.modelSelect.value = detail.session.model_key;
    renderMessages(detail.messages);
  }

  async function createSession(modelKey) {
    const chosen = modelKey || el.modelSelect.value || (state.models[0] && state.models[0].key) || "smol135";
    const created = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ model_key: chosen, title: null }),
    });
    await refreshSessions();
    await selectSession(created.id);
    return created;
  }

  async function deleteSession(sessionId) {
    await api(`/api/sessions/${sessionId}`, { method: "DELETE" });
    if (state.activeSessionId === sessionId) {
      state.activeSessionId = null;
      el.chatTitle.textContent = "Select or start a chat";
      el.renameChatBtn.hidden = true;
      renderMessages([]);
    }
    await refreshSessions();
    if (!state.activeSessionId && state.sessions.length > 0) {
      await selectSession(state.sessions[0].id);
    }
  }

  async function handleSend() {
    const content = el.messageInput.value.trim();
    if (!content || state.busy) return;

    state.busy = true;
    el.sendBtn.disabled = true;
    el.messageInput.value = "";

    try {
      if (!state.activeSessionId) {
        await createSession(el.modelSelect.value);
      }

      appendMessageBubble("user", content);
      const thinkingRow = appendMessageBubble("thinking", "Thinking");
      thinkingRow.querySelector(".msg-bubble").classList.add("thinking-dots");

      try {
        const res = await api(`/api/sessions/${state.activeSessionId}/messages`, {
          method: "POST",
          body: JSON.stringify({ content }),
        });
        thinkingRow.remove();
        const tag = `${res.telemetry.model_key} · ${res.telemetry.gateway_latency_ms} ms`;
        appendMessageBubble("assistant", res.assistant_message.content, tag);
        updateLastTelemetry(res.telemetry);
        await refreshSessions();
        const active = state.sessions.find((s) => s.id === state.activeSessionId);
        if (active) el.chatTitle.textContent = active.title;
        await refreshTelemetrySummary();
      } catch (err) {
        thinkingRow.remove();
        appendMessageBubble("error", err.message || "Inference failed");
      }
    } finally {
      state.busy = false;
      el.sendBtn.disabled = false;
      el.messageInput.focus();
    }
  }

  function syncTelemetryVisibility() {
    el.appView.classList.toggle("telemetry-hidden", !state.telemetryOpen);
    if (state.telemetryOpen) {
      refreshTelemetrySummary();
      if (!state.telemetryTimer) {
        state.telemetryTimer = setInterval(refreshTelemetrySummary, 5000);
      }
    } else if (state.telemetryTimer) {
      clearInterval(state.telemetryTimer);
      state.telemetryTimer = null;
    }
  }

  function startPolling() {
    if (!state.modelsTimer) {
      state.modelsTimer = setInterval(refreshModels, 10000);
    }
  }

  function stopPolling() {
    if (state.modelsTimer) {
      clearInterval(state.modelsTimer);
      state.modelsTimer = null;
    }
    if (state.telemetryTimer) {
      clearInterval(state.telemetryTimer);
      state.telemetryTimer = null;
    }
  }

  async function bootstrapApp() {
    state.user = await api("/api/me");
    showAppView();
    await Promise.all([refreshModels(), refreshSessions()]);
    if (state.sessions.length > 0) {
      await selectSession(state.sessions[0].id);
    } else {
      el.chatTitle.textContent = "New chat";
      el.renameChatBtn.hidden = true;
      renderMessages([]);
    }
    await refreshTelemetrySummary();
  }

  el.authSwitchBtn.addEventListener("click", () => {
    setAuthMode(state.authMode === "login" ? "register" : "login");
  });

  el.authForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    el.authError.hidden = true;
    el.authSubmit.disabled = true;

    const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
    try {
      const data = await api(endpoint, {
        method: "POST",
        body: JSON.stringify({
          username: el.authUsername.value.trim(),
          password: el.authPassword.value,
        }),
      });
      state.token = data.token;
      localStorage.setItem(TOKEN_KEY, data.token);
      el.authPassword.value = "";
      await bootstrapApp();
    } catch (err) {
      el.authError.textContent = err.message;
      el.authError.hidden = false;
    } finally {
      el.authSubmit.disabled = false;
    }
  });

  el.logoutBtn.addEventListener("click", async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // Clear local session regardless.
    }
    clearAuth();
  });

  el.newChatBtn.addEventListener("click", async () => {
    await createSession(el.modelSelect.value);
    el.messageInput.focus();
  });

  el.renameChatBtn.addEventListener("click", () => {
    if (!state.activeSessionId) return;
    startInlineRename(el.chatTitle, state.activeSessionId, el.chatTitle.textContent, el.renameChatBtn);
  });

  el.chatTitle.addEventListener("dblclick", () => {
    if (!state.activeSessionId) return;
    startInlineRename(el.chatTitle, state.activeSessionId, el.chatTitle.textContent, el.renameChatBtn);
  });

  el.modelSelect.addEventListener("change", async () => {
    if (!state.activeSessionId) return;
    const updated = await api(`/api/sessions/${state.activeSessionId}`, {
      method: "PATCH",
      body: JSON.stringify({ model_key: el.modelSelect.value }),
    });
    const idx = state.sessions.findIndex((s) => s.id === updated.id);
    if (idx !== -1) state.sessions[idx] = updated;
    renderSessions();
  });

  el.composerForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    handleSend();
  });

  el.messageInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      handleSend();
    }
  });

  el.telemetryToggle.addEventListener("click", () => {
    state.telemetryOpen = !state.telemetryOpen;
    syncTelemetryVisibility();
  });

  el.telemetryClose.addEventListener("click", () => {
    state.telemetryOpen = false;
    syncTelemetryVisibility();
  });

  el.themeToggle.addEventListener("click", () => {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    applyTheme(isDark ? "light" : "dark");
  });

  applyTheme(localStorage.getItem(THEME_KEY) || "light");
  setAuthMode("login");

  if (state.token) {
    bootstrapApp().catch(() => clearAuth());
  } else {
    showAuthView();
  }
})();
