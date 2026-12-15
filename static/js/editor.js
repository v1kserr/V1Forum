(function () {
  "use strict";

  const textarea = document.getElementById("id_body_markdown");
  const previewEl = document.getElementById("md-preview");
  const previewUrl = previewEl ? previewEl.getAttribute("data-preview-url") : null;
  if (!textarea || !previewEl || !previewUrl) return;

  let timer = null;

  async function refreshPreview() {
    const text = textarea.value;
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

  textarea.addEventListener("input", function () {
    if (timer) clearTimeout(timer);
    timer = setTimeout(refreshPreview, 260);
  });

  refreshPreview();
})();
