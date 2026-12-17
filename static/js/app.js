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
})();
