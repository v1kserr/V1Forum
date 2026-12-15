(function () {
  "use strict";

  const titleInput = document.getElementById("id_title");
  const tagsInput = document.getElementById("id_tags_input");
  const textarea = document.getElementById("id_body_markdown");
  const previewEl = document.getElementById("md-preview");
  const previewUrl = previewEl ? previewEl.getAttribute("data-preview-url") : null;
  const statsEl = document.getElementById("editor-stats");
  const draftStatusEl = document.getElementById("draft-status");
  const clearDraftBtn = document.getElementById("clear-draft-btn");
  const isEdit = previewEl ? previewEl.getAttribute("data-is-edit") === "1" : false;
  if (!textarea || !previewEl || !previewUrl) return;

  const DRAFT_KEY = "v1forum_new_post_draft_v1";
  let timer = null;

  function updateStats() {
    if (!statsEl) return;
    const text = textarea.value || "";
    const chars = text.length;
    const words = text.trim() ? text.trim().split(/\s+/).length : 0;
    const mins = Math.max(1, Math.ceil(words / 180));
    statsEl.textContent = words + " слов · " + chars + " симв. · ~" + mins + " мин чтения";
  }

  function saveDraft() {
    if (isEdit) return;
    try {
      localStorage.setItem(
        DRAFT_KEY,
        JSON.stringify({
          title: titleInput ? titleInput.value : "",
          tags: tagsInput ? tagsInput.value : "",
          body: textarea.value || "",
        })
      );
      if (draftStatusEl) draftStatusEl.textContent = "Черновик сохранён";
    } catch (_e) {
      // Ignore storage quota errors
    }
  }

  function restoreDraft() {
    if (isEdit) return;
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (titleInput && !titleInput.value && saved.title) titleInput.value = saved.title;
      if (tagsInput && !tagsInput.value && saved.tags) tagsInput.value = saved.tags;
      if (!textarea.value && saved.body) {
        textarea.value = saved.body;
        if (draftStatusEl) draftStatusEl.textContent = "Восстановлен черновик";
      }
    } catch (_e) {
      // Ignore malformed draft
    }
  }

  async function refreshPreview() {
    const text = textarea.value;
    updateStats();
    if (!text.trim()) {
      previewEl.textContent = "Предпросмотр появится по мере ввода...";
      return;
    }
    try {
      const resp = await fetch(previewUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": window.v1GetCsrfToken(),
        },
        credentials: "same-origin",
        body: JSON.stringify({ markdown: text }),
      });
      if (!resp.ok) return;
      const data = await resp.json();
      // Server returns strictly nh3-sanitized HTML
      previewEl.innerHTML = data.html || "";
    } catch (_err) {
      // Ignore transient network errors while typing
    }
  }

  function scheduleUpdate() {
    updateStats();
    saveDraft();
    if (timer) clearTimeout(timer);
    timer = setTimeout(refreshPreview, 240);
  }

  function insertWrapped(before, after, placeholder) {
    const start = textarea.selectionStart || 0;
    const end = textarea.selectionEnd || 0;
    const selected = textarea.value.slice(start, end) || placeholder;
    const replacement = before + selected + after;
    textarea.setRangeText(replacement, start, end, "select");
    textarea.focus();
    scheduleUpdate();
  }

  function insertAtLineStart(prefix, placeholder) {
    const start = textarea.selectionStart || 0;
    const end = textarea.selectionEnd || 0;
    const val = textarea.value;
    const selected = val.slice(start, end) || placeholder;
    const needsNewline = start > 0 && val[start - 1] !== "\n" ? "\n" : "";
    const insertion = needsNewline + prefix + selected;
    textarea.setRangeText(insertion, start, end, "end");
    textarea.focus();
    scheduleUpdate();
  }

  // Toolbar formatting buttons
  document.querySelectorAll("[data-md-action]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const action = btn.getAttribute("data-md-action");
      if (action === "h2") insertAtLineStart("## ", "Заголовок раздела");
      else if (action === "h3") insertAtLineStart("### ", "Подзаголовок");
      else if (action === "bold") insertWrapped("**", "**", "жирный текст");
      else if (action === "italic") insertWrapped("*", "*", "курсив");
      else if (action === "inline_code") insertWrapped("`", "`", "code");
      else if (action === "ul") insertAtLineStart("- ", "Пункт списка");
      else if (action === "ol") insertAtLineStart("1. ", "Первый пункт");
      else if (action === "quote") insertAtLineStart("> ", "Цитата или примечание");
      else if (action === "link") insertWrapped("[", "](https://example.com)", "текст ссылки");
      else if (action === "hr") insertAtLineStart("\n---\n", "");
      else if (action === "table") {
        insertAtLineStart(
          "| Параметр | Значение |\n| --- | --- |\n| Элемент | Описание |\n",
          ""
        );
      } else if (action === "code_block") {
        const langSel = document.getElementById("toolbar-code-lang");
        const lang = langSel ? langSel.value : "python";
        insertAtLineStart("```" + lang + "\n", "# ваш код здесь\n```\n");
      }
    });
  });

  // Insert full snippet from Tools tab
  document.querySelectorAll("[data-md-snippet]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const snippet = btn.getAttribute("data-md-snippet") || "";
      insertAtLineStart(snippet + "\n", "");
      const editorTabBtn = document.getElementById("tab-btn-editor");
      if (editorTabBtn) editorTabBtn.click();
    });
  });

  // Editor Tabs (Editor+Preview vs Tools/Cheatsheet)
  const tabBtns = document.querySelectorAll("[data-editor-tab]");
  const tabPanes = document.querySelectorAll("[data-editor-pane]");
  tabBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      const target = btn.getAttribute("data-editor-tab");
      tabBtns.forEach(function (b) {
        b.classList.toggle("btn-primary", b.getAttribute("data-editor-tab") === target);
      });
      tabPanes.forEach(function (p) {
        p.hidden = p.getAttribute("data-editor-pane") !== target;
      });
    });
  });

  // Clear draft & clear on submit
  if (clearDraftBtn) {
    clearDraftBtn.addEventListener("click", function () {
      localStorage.removeItem(DRAFT_KEY);
      if (!isEdit) {
        if (titleInput) titleInput.value = "";
        if (tagsInput) tagsInput.value = "";
        textarea.value = "";
        if (draftStatusEl) draftStatusEl.textContent = "Черновик очищен";
        refreshPreview();
      }
    });
  }

  const postForm = document.getElementById("post-editor-form");
  if (postForm && !isEdit) {
    postForm.addEventListener("submit", function () {
      localStorage.removeItem(DRAFT_KEY);
    });
  }

  if (titleInput) titleInput.addEventListener("input", saveDraft);
  if (tagsInput) tagsInput.addEventListener("input", saveDraft);
  textarea.addEventListener("input", scheduleUpdate);

  restoreDraft();
  refreshPreview();
})();
