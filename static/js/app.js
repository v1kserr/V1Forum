(function () {
  "use strict";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  window.v1GetCsrfToken = getCsrfToken;

  // Mobile nav toggle
  const navToggle = document.getElementById("mobile-nav-toggle");
  const navLinks = document.getElementById("main-nav-links");
  if (navToggle && navLinks) {
    navToggle.addEventListener("click", function () {
      navLinks.classList.toggle("open");
    });
  }

  // Confirm actions with data-confirm
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    const msg = form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) {
      event.preventDefault();
    }
  });

  // Like button handler
  const likeBtn = document.getElementById("post-like-btn");
  if (likeBtn) {
    likeBtn.addEventListener("click", async function () {
      const url = likeBtn.getAttribute("data-like-url");
      if (!url) return;
      likeBtn.disabled = true;
      try {
        const resp = await fetch(url, {
          method: "POST",
          headers: {
            "X-CSRFToken": getCsrfToken(),
            "Accept": "application/json",
          },
          credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok) {
          alert(data.error || "Ошибка при оценке статьи.");
          return;
        }
        const countEl = document.getElementById("post-like-count");
        const labelEl = document.getElementById("post-like-label");
        if (countEl) countEl.textContent = String(data.likes_count);
        if (labelEl) labelEl.textContent = data.liked ? "Лайк поставлен" : "Нравится";
        likeBtn.classList.toggle("btn-primary", Boolean(data.liked));
      } catch (_err) {
        alert("Сетевая ошибка.");
      } finally {
        likeBtn.disabled = false;
      }
    });
  }

  // Bookmark button handler
  const bookmarkBtn = document.getElementById("post-bookmark-btn");
  if (bookmarkBtn) {
    bookmarkBtn.addEventListener("click", async function () {
      const url = bookmarkBtn.getAttribute("data-bookmark-url");
      if (!url) return;
      bookmarkBtn.disabled = true;
      try {
        const resp = await fetch(url, {
          method: "POST",
          headers: {
            "X-CSRFToken": getCsrfToken(),
            "Accept": "application/json",
          },
          credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok) {
          alert(data.error || "Ошибка при сохранении закладки.");
          return;
        }
        const labelEl = document.getElementById("post-bookmark-label");
        if (labelEl) labelEl.textContent = data.bookmarked ? "В закладках" : "В закладки";
        bookmarkBtn.classList.toggle("btn-primary", Boolean(data.bookmarked));
      } catch (_err) {
        alert("Сетевая ошибка.");
      } finally {
        bookmarkBtn.disabled = false;
      }
    });
  }

  // Threaded comment reply handler
  const parentInput = document.getElementById("comment-parent-id");
  const replyBanner = document.getElementById("reply-target-banner");
  const replyNameEl = document.getElementById("reply-target-name");
  const replyCancelBtn = document.getElementById("reply-cancel-btn");
  const commentBox = document.getElementById("id_body_markdown");

  if (parentInput && replyBanner && replyNameEl) {
    document.querySelectorAll("[data-reply-id]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const cid = btn.getAttribute("data-reply-id") || "";
        const author = btn.getAttribute("data-reply-author") || "";
        parentInput.value = cid;
        replyNameEl.textContent = "@" + author;
        replyBanner.hidden = false;
        if (commentBox) {
          commentBox.focus();
          commentBox.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    });

    if (replyCancelBtn) {
      replyCancelBtn.addEventListener("click", function () {
        parentInput.value = "";
        replyBanner.hidden = true;
      });
    }
  }

  // 1-click Copy button on code blocks
  document.querySelectorAll(".codehilite").forEach(function (block) {
    if (block.querySelector(".copy-code-btn")) return;
    const pre = block.querySelector("pre");
    if (!pre || !navigator.clipboard) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm copy-code-btn";
    btn.textContent = "Копировать";
    btn.addEventListener("click", async function () {
      try {
        await navigator.clipboard.writeText(pre.textContent || "");
        btn.textContent = "Скопировано ✓";
        setTimeout(function () {
          btn.textContent = "Копировать";
        }, 1600);
      } catch (_err) {
        btn.textContent = "Ошибка";
      }
    });
    block.appendChild(btn);
  });

  // Settings page tabs
  const settingTabBtns = document.querySelectorAll("[data-settings-tab]");
  const settingPanes = document.querySelectorAll("[data-settings-pane]");
  if (settingTabBtns.length && settingPanes.length) {
    function activateSettingsTab(target) {
      settingTabBtns.forEach(function (b) {
        b.classList.toggle("btn-primary", b.getAttribute("data-settings-tab") === target);
      });
      settingPanes.forEach(function (p) {
        p.hidden = p.getAttribute("data-settings-pane") !== target;
      });
    }

    settingTabBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const target = btn.getAttribute("data-settings-tab");
        if (!target) return;
        activateSettingsTab(target);
        if (window.history && window.history.replaceState) {
          window.history.replaceState(null, "", "?tab=" + encodeURIComponent(target));
        }
      });
    });

    // Support URL hash shortcuts like #recommendations
    const rawHash = window.location.hash ? window.location.hash.replace("#", "") : "";
    if (rawHash) {
      const matchingBtn = document.querySelector('[data-settings-tab="' + rawHash + '"]');
      if (matchingBtn) activateSettingsTab(rawHash);
    }
  }

  // Inline report box toggles
  document.querySelectorAll("[data-report-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const targetId = btn.getAttribute("data-report-toggle");
      const box = targetId ? document.getElementById(targetId) : null;
      if (box) box.hidden = !box.hidden;
    });
  });

  // Ctrl+K / Cmd+K Quick Search Palette
  const cmdkBackdrop = document.getElementById("cmdk-backdrop");
  const cmdkOpenBtn = document.getElementById("cmdk-open-btn");
  const cmdkCloseBtn = document.getElementById("cmdk-close-btn");
  const cmdkInput = document.getElementById("cmdk-input");
  const cmdkResults = document.getElementById("cmdk-results");
  let cmdkTimer = null;

  function openCmdk() {
    if (!cmdkBackdrop) return;
    cmdkBackdrop.hidden = false;
    if (cmdkInput) {
      cmdkInput.focus();
      cmdkInput.select();
    }
  }

  function closeCmdk() {
    if (cmdkBackdrop) cmdkBackdrop.hidden = true;
  }

  function renderCmdkResults(data) {
    if (!cmdkResults) return;
    cmdkResults.innerHTML = "";
    const posts = data.posts || [];
    const tags = data.tags || [];
    const users = data.users || [];

    if (!posts.length && !tags.length && !users.length) {
      const empty = document.createElement("div");
      empty.className = "muted small";
      empty.textContent = data.query ? "Ничего не найдено." : "Введите запрос для поиска по статьям, тегам и участникам...";
      cmdkResults.appendChild(empty);
      return;
    }

    if (posts.length) {
      const h = document.createElement("div");
      h.className = "cmdk-group-title";
      h.textContent = "Статьи";
      cmdkResults.appendChild(h);
      posts.forEach(function (p) {
        const a = document.createElement("a");
        a.href = p.url;
        a.className = "cmdk-item";
        const left = document.createElement("span");
        left.textContent = p.title;
        const right = document.createElement("span");
        right.className = "mono small muted";
        right.textContent = "@" + p.author;
        a.appendChild(left);
        a.appendChild(right);
        cmdkResults.appendChild(a);
      });
    }

    if (tags.length) {
      const h = document.createElement("div");
      h.className = "cmdk-group-title";
      h.textContent = "Теги";
      cmdkResults.appendChild(h);
      tags.forEach(function (t) {
        const a = document.createElement("a");
        a.href = "/posts/?tag=" + encodeURIComponent(t.slug);
        a.className = "cmdk-item";
        const left = document.createElement("span");
        left.className = "mono";
        left.textContent = "#" + t.name;
        const right = document.createElement("span");
        right.className = "mono small muted";
        right.textContent = String(t.count) + " ст.";
        a.appendChild(left);
        a.appendChild(right);
        cmdkResults.appendChild(a);
      });
    }

    if (users.length) {
      const h = document.createElement("div");
      h.className = "cmdk-group-title";
      h.textContent = "Участники";
      cmdkResults.appendChild(h);
      users.forEach(function (u) {
        const a = document.createElement("a");
        a.href = "/accounts/u/" + encodeURIComponent(u.username) + "/";
        a.className = "cmdk-item";
        const left = document.createElement("span");
        left.textContent = u.display_name + " (@" + u.username + ")";
        const right = document.createElement("span");
        right.className = "mono small muted";
        right.textContent = u.badge || "Профиль →";
        a.appendChild(left);
        a.appendChild(right);
        cmdkResults.appendChild(a);
      });
    }
  }

  if (cmdkOpenBtn) cmdkOpenBtn.addEventListener("click", openCmdk);
  if (cmdkCloseBtn) cmdkCloseBtn.addEventListener("click", closeCmdk);
  if (cmdkBackdrop) {
    cmdkBackdrop.addEventListener("click", function (e) {
      if (e.target === cmdkBackdrop) closeCmdk();
    });
  }

  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (cmdkBackdrop && !cmdkBackdrop.hidden) closeCmdk();
      else openCmdk();
    } else if (e.key === "Escape" && cmdkBackdrop && !cmdkBackdrop.hidden) {
      closeCmdk();
    }
  });

  if (cmdkInput) {
    cmdkInput.addEventListener("input", function () {
      if (cmdkTimer) clearTimeout(cmdkTimer);
      cmdkTimer = setTimeout(async function () {
        const q = cmdkInput.value.trim();
        if (!q) {
          renderCmdkResults({ query: "", posts: [], tags: [], users: [] });
          return;
        }
        try {
          const resp = await fetch("/api/search/?q=" + encodeURIComponent(q), {
            headers: { "Accept": "application/json" },
            credentials: "same-origin",
          });
          if (!resp.ok) return;
          const data = await resp.json();
          renderCmdkResults(data);
        } catch (_err) {
          // Ignore transient fetch errors
        }
      }, 200);
    });
  }

  const prose = document.getElementById("article-prose");
  const progressBar = document.getElementById("reading-progress");
  if (prose && progressBar) {
    const updateProgress = function () {
      const rect = prose.getBoundingClientRect();
      const total = Math.max(1, prose.offsetHeight - window.innerHeight * 0.65);
      const passed = Math.max(0, window.innerHeight * 0.25 - rect.top);
      const pct = Math.min(100, Math.max(0, Math.round((passed / total) * 100)));
      progressBar.value = pct;
    };
    window.addEventListener("scroll", updateProgress, { passive: true });
    window.addEventListener("resize", updateProgress, { passive: true });
    updateProgress();
  }

  const tocBox = document.getElementById("article-toc");
  const tocCard = document.getElementById("article-toc-card");
  if (prose) {
    const headings = prose.querySelectorAll("h1, h2, h3");
    headings.forEach(function (h, idx) {
      if (!h.id) {
        h.id = "sec-" + (idx + 1);
      }
      const titleText = (h.textContent || "").trim();
      if (tocBox && tocCard && headings.length >= 2) {
        const a = document.createElement("a");
        a.href = "#" + h.id;
        a.textContent = titleText;
        if (h.tagName === "H3") {
          a.className = "toc-h3";
        }
        tocBox.appendChild(a);
      }
      const anchor = document.createElement("a");
      anchor.href = "#" + h.id;
      anchor.className = "heading-anchor";
      anchor.textContent = "#";
      anchor.title = "Ссылка на раздел";
      h.appendChild(anchor);
    });
    if (tocCard) {
      tocCard.hidden = headings.length < 2;
    }

    prose.querySelectorAll(".codehilite").forEach(function (box) {
      const codeEl = box.querySelector("pre");
      if (!codeEl) return;
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "btn btn-sm code-copy-btn";
      copyBtn.textContent = "Копировать";
      copyBtn.addEventListener("click", async function () {
        const raw = codeEl.textContent || "";
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(raw);
          }
          copyBtn.textContent = "Скопировано ✓";
          setTimeout(function () {
            copyBtn.textContent = "Копировать";
          }, 1500);
        } catch (_err) {
          copyBtn.textContent = "Ошибка";
        }
      });
      box.appendChild(copyBtn);
    });
  }

  const notifBadge = document.getElementById("nav-notif-badge");
  if (notifBadge && document.body.getAttribute("data-auth") === "1") {
    setInterval(async function () {
      if (document.hidden) return;
      try {
        const resp = await fetch("/notifications/unread-count/", {
          headers: { "Accept": "application/json" },
          credentials: "same-origin",
        });
        if (!resp.ok) return;
        const data = await resp.json();
        const cnt = Number(data.unread_count || 0);
        notifBadge.textContent = String(cnt);
        notifBadge.hidden = cnt <= 0;
      } catch (_err) {
        // Ignore transient poll errors
      }
    }, 30000);
  }
})();
