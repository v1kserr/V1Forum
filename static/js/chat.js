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
  const loadOlderBtn = document.getElementById("chat-load-older");
  const historyBar = document.getElementById("chat-history-bar");
  const replyBar = document.getElementById("chat-reply-bar");
  const replyLabel = document.getElementById("chat-reply-label");
  const replyCancel = document.getElementById("chat-reply-cancel");
  if (!chatLog) return;

  const currentUser = chatLog.getAttribute("data-current-user") || "";
  const isMod = chatLog.getAttribute("data-is-mod") === "1";
  const activeRoom = chatLog.getAttribute("data-chat-room") || "general";
  const historyUrl = chatLog.getAttribute("data-history-url") || "/chat/history/";
  let activeReplyId = null;

  function setReplyTarget(id, username, previewText) {
    activeReplyId = id ? Number(id) : null;
    if (!replyBar || !replyLabel) return;
    if (!activeReplyId) {
      replyBar.hidden = true;
      replyLabel.textContent = "";
      return;
    }
    replyLabel.textContent = "Ответ @" + username + ": " + previewText;
    replyBar.hidden = false;
    const textInput = document.getElementById("chat-text-input");
    if (textInput) textInput.focus();
  }

  if (replyCancel) {
    replyCancel.addEventListener("click", function () {
      setReplyTarget(null, "", "");
    });
  }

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

  function renderChatItem(msg, opts) {
    const prepend = Boolean(opts && opts.prepend);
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

    if (currentUser) {
      const repMsgBtn = document.createElement("button");
      repMsgBtn.type = "button";
      repMsgBtn.className = "btn btn-sm";
      repMsgBtn.textContent = "↩";
      repMsgBtn.title = "Ответить";
      repMsgBtn.addEventListener("click", function () {
        setReplyTarget(msg.id, msg.username, (msg.text || "[Фрагмент кода]").slice(0, 70));
      });
      right.appendChild(repMsgBtn);
    }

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

    if (msg.reply_to && msg.reply_to.username) {
      const replyBox = document.createElement("div");
      replyBox.className = "chat-reply-preview";
      const replyUser = document.createElement("span");
      replyUser.className = "mono small fw-600";
      replyUser.textContent = "@" + msg.reply_to.username + ": ";
      const replyTxt = document.createElement("span");
      replyTxt.className = "small muted";
      replyTxt.textContent = msg.reply_to.excerpt || "";
      replyBox.appendChild(replyUser);
      replyBox.appendChild(replyTxt);
      bubble.appendChild(replyBox);
    }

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
    if (prepend) {
      if (historyBar && historyBar.parentNode === chatLog) {
        historyBar.insertAdjacentElement("afterend", row);
      } else {
        chatLog.prepend(row);
      }
    } else {
      chatLog.appendChild(row);
      scrollToBottom();
    }
  }

  chatLog.querySelectorAll("[data-reply-id]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      setReplyTarget(
        btn.getAttribute("data-reply-id"),
        btn.getAttribute("data-reply-user") || "",
        btn.getAttribute("data-reply-text") || ""
      );
    });
  });

  if (loadOlderBtn) {
    loadOlderBtn.addEventListener("click", async function () {
      const firstMsg = chatLog.querySelector("[data-msg-id]");
      const beforeId = firstMsg ? firstMsg.getAttribute("data-msg-id") : "0";
      loadOlderBtn.disabled = true;
      try {
        const resp = await fetch(
          historyUrl + "?room=" + encodeURIComponent(activeRoom) + "&before_id=" + encodeURIComponent(beforeId),
          { headers: { "Accept": "application/json" }, credentials: "same-origin" }
        );
        if (!resp.ok) return;
        const data = await resp.json();
        const prevHeight = chatLog.scrollHeight;
        const items = Array.isArray(data.messages) ? data.messages : [];
        for (let i = items.length - 1; i >= 0; i -= 1) {
          if (!chatLog.querySelector('[data-msg-id="' + String(items[i].id) + '"]')) {
            renderChatItem(items[i], { prepend: true });
          }
        }
        chatLog.scrollTop = chatLog.scrollHeight - prevHeight;
        if (!data.has_more && historyBar) {
          historyBar.remove();
        }
      } finally {
        loadOlderBtn.disabled = false;
      }
    });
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
          reply_to_id: activeReplyId,
        })
      );

      if (textInput) textInput.value = "";
      if (codeInput) codeInput.value = "";
      setReplyTarget(null, "", "");
      if (codePanel && !codePanel.hidden) {
        codePanel.hidden = true;
        if (toggleCodeBtn) toggleCodeBtn.classList.remove("btn-primary");
      }
    });
  }
})();
