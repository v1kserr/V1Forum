(function () {
  "use strict";

  const chatLog = document.getElementById("chat-log");
  const chatForm = document.getElementById("chat-form");
  const statusEl = document.getElementById("chat-ws-status");
  const onlineCountEl = document.getElementById("chat-online-count");
  const onlineUsersEl = document.getElementById("chat-online-users");
  const errorEl = document.getElementById("chat-error-box");
  const toggleCodeBtn = document.getElementById("chat-toggle-code");
  const codePanel = document.getElementById("chat-code-panel");
  if (!chatLog) return;

  const currentUser = chatLog.getAttribute("data-current-user") || "";
  const isMod = chatLog.getAttribute("data-is-mod") === "1";
  const activeRoom = chatLog.getAttribute("data-chat-room") || "general";

  if (toggleCodeBtn && codePanel) {
    toggleCodeBtn.addEventListener("click", function () {
      codePanel.hidden = !codePanel.hidden;
      toggleCodeBtn.classList.toggle("btn-primary", !codePanel.hidden);
    });
  }

  function scrollToBottom() {
    chatLog.scrollTop = chatLog.scrollHeight;
  }

  function showError(msg) {
    if (!errorEl) return;
    errorEl.textContent = msg;
    errorEl.hidden = !msg;
  }

  function buildAvatar(msg) {
    const url = msg.avatar_url || "";
    if (url.indexOf("/media/") === 0 || url.indexOf("https://lh3.googleusercontent.com/") === 0) {
      const img = document.createElement("img");
      img.src = url;
      img.alt = msg.username;
      img.className = "chat-avatar-badge";
      img.referrerPolicy = "no-referrer";
      return img;
    }
    const badge = document.createElement("div");
    badge.className = "chat-avatar-badge";
    badge.textContent = (msg.username || "U").slice(0, 2).toUpperCase();
    return badge;
  }

  function renderChatItem(msg) {
    const isOwn = Boolean(currentUser && currentUser === msg.username);
    const row = document.createElement("div");
    row.className = "chat-msg" + (isOwn ? " chat-msg-own" : "");
    row.setAttribute("data-msg-id", String(msg.id));

    row.appendChild(buildAvatar(msg));

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble" + (msg.highlight_class ? " " + msg.highlight_class : "");

    const head = document.createElement("div");
    head.className = "chat-item-head";

    const left = document.createElement("div");
    left.className = "row-gap";

    const authorLink = document.createElement("a");
    authorLink.href = "/accounts/u/" + encodeURIComponent(msg.username) + "/";
    authorLink.className = "fw-600";
    authorLink.textContent = "@" + msg.username;
    left.appendChild(authorLink);

    if (msg.is_mod) {
      const modSpan = document.createElement("span");
      modSpan.className = "mod-badge";
      modSpan.textContent = "MOD";
      left.appendChild(modSpan);
    }

    if (msg.badge) {
      const badgeSpan = document.createElement("span");
      badgeSpan.className = "premium-badge";
      badgeSpan.textContent = msg.badge;
      left.appendChild(badgeSpan);
    }

    if (msg.custom_status) {
      const statusSpan = document.createElement("span");
      statusSpan.className = "custom-status-pill " + (msg.status_color_class || "status-muted");
      statusSpan.textContent = msg.custom_status;
      left.appendChild(statusSpan);
    }

    const right = document.createElement("div");
    right.className = "row-gap";

    const timeSpan = document.createElement("span");
    timeSpan.className = "mono small muted";
    timeSpan.textContent = msg.created_at;
    right.appendChild(timeSpan);

    if (isMod || isOwn) {
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-sm btn-danger";
      delBtn.textContent = "×";
      delBtn.title = "Удалить";
      delBtn.addEventListener("click", function () {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ action: "delete", message_id: msg.id }));
        }
      });
      right.appendChild(delBtn);
    } else if (currentUser) {
      const repBtn = document.createElement("button");
      repBtn.type = "button";
      repBtn.className = "btn btn-sm";
      repBtn.textContent = "⚑";
      repBtn.title = "Пожаловаться на сообщение";
      repBtn.addEventListener("click", async function () {
        const body = new URLSearchParams({
          target_type: "chat",
          target_id: String(msg.id),
          reason: "spam",
        });
        const resp = await fetch("/panel/report/", {
          method: "POST",
          headers: {
            "X-CSRFToken": window.v1GetCsrfToken(),
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
          },
          credentials: "same-origin",
          body: body.toString(),
        });
        const resData = await resp.json();
        showError(resData.message || resData.error || "Жалоба отправлена.");
      });
      right.appendChild(repBtn);
    }

    head.appendChild(left);
    head.appendChild(right);
    bubble.appendChild(head);

    if (msg.text) {
      const textDiv = document.createElement("div");
      textDiv.className = "chat-item-text";
      textDiv.textContent = msg.text;
      bubble.appendChild(textDiv);
    }

    if (msg.code_html) {
      const codeMeta = document.createElement("div");
      codeMeta.className = "mono small muted mt-6";
      codeMeta.textContent = "Код: " + (msg.code_language || "plaintext");
      bubble.appendChild(codeMeta);

      const codeBox = document.createElement("div");
      codeBox.innerHTML = msg.code_html;
      bubble.appendChild(codeBox);
    }

    row.appendChild(bubble);
    chatLog.appendChild(row);
    scrollToBottom();
  }

  chatLog.querySelectorAll("[data-ws-delete-id]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const msgId = Number(btn.getAttribute("data-ws-delete-id"));
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ action: "delete", message_id: msgId }));
      }
    });
  });

  chatLog.querySelectorAll("[data-ws-report-id]").forEach(function (btn) {
    btn.addEventListener("click", async function () {
      const msgId = btn.getAttribute("data-ws-report-id");
      const body = new URLSearchParams({
        target_type: "chat",
        target_id: String(msgId),
        reason: "spam",
      });
      const resp = await fetch("/panel/report/", {
        method: "POST",
        headers: {
          "X-CSRFToken": window.v1GetCsrfToken(),
          "Accept": "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
        },
        credentials: "same-origin",
        body: body.toString(),
      });
      const resData = await resp.json();
      showError(resData.message || resData.error || "Жалоба отправлена.");
    });
  });

  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = proto + "//" + window.location.host + "/ws/chat/" + encodeURIComponent(activeRoom) + "/";
  let socket = null;

  function connect() {
    socket = new WebSocket(wsUrl);
    socket.addEventListener("open", function () {
      if (statusEl) statusEl.textContent = "В сети";
      showError("");
    });
    socket.addEventListener("close", function () {
      if (statusEl) statusEl.textContent = "Переподключение...";
      setTimeout(connect, 2500);
    });
    socket.addEventListener("message", function (event) {
      try {
        const payload = JSON.parse(event.data);
        if (payload.type === "message" && payload.data) {
          showError("");
          renderChatItem(payload.data);
        } else if (payload.type === "delete" && payload.message_id) {
          const target = chatLog.querySelector('[data-msg-id="' + String(payload.message_id) + '"]');
          if (target) target.remove();
        } else if (payload.type === "presence") {
          if (onlineCountEl) onlineCountEl.textContent = String(payload.online_count || 0);
          if (onlineUsersEl) {
            const users = Array.isArray(payload.online_users) ? payload.online_users : [];
            onlineUsersEl.textContent = users.length ? users.map(function (u) { return "@" + u; }).join(", ") : "Только вы / анонимы";
          }
        } else if (payload.type === "error") {
          showError(payload.message || "Ошибка чата.");
        }
      } catch (_err) {
        // Ignore malformed frame
      }
    });
  }

  connect();
  scrollToBottom();

  if (chatForm) {
    chatForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (!socket || socket.readyState !== WebSocket.OPEN) {
        showError("Соединение с чатом ещё не установлено.");
        return;
      }
      const textInput = document.getElementById("chat-text-input");
      const codeInput = document.getElementById("chat-code-input");
      const langSelect = document.getElementById("chat-code-lang");

      const textVal = textInput ? textInput.value.trim() : "";
      const codeVal = codeInput ? codeInput.value : "";
      const langVal = langSelect ? langSelect.value : "plaintext";

      if (!textVal && !codeVal.trim()) {
        showError("Введите сообщение или вставьте фрагмент кода.");
        return;
      }

      socket.send(
        JSON.stringify({
          action: "message",
          text: textVal,
          code_snippet: codeVal,
          code_language: langVal,
        })
      );

      if (textInput) textInput.value = "";
      if (codeInput) codeInput.value = "";
      if (codePanel && !codePanel.hidden) {
        codePanel.hidden = true;
        if (toggleCodeBtn) toggleCodeBtn.classList.remove("btn-primary");
      }
    });
  }
})();
