(function () {
  "use strict";

  const body = document.body;
  const canvas = document.getElementById("winter-snow-canvas");
  if (!body || !canvas) return;

  const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const guestPref = localStorage.getItem("v1_snow");
  const serverEnabled = body.getAttribute("data-snow") === "1";
  const isAuth = body.getAttribute("data-auth") === "1";

  let enabled = isAuth ? serverEnabled : (guestPref === null ? true : guestPref === "1");
  const toggleBtn = document.getElementById("guest-snow-toggle");

  function updateToggleText() {
    if (toggleBtn) {
      toggleBtn.textContent = enabled ? "Снег: ВКЛ" : "Снег: ВЫКЛ";
    }
  }

  updateToggleText();

  if (toggleBtn) {
    toggleBtn.addEventListener("click", function () {
      enabled = !enabled;
      localStorage.setItem("v1_snow", enabled ? "1" : "0");
      updateToggleText();
      if (!enabled) {
        const ctx = canvas.getContext("2d");
        if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
    });
  }

  if (prefersReduced) return;

  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  let width = 0;
  let height = 0;
  const flakes = [];
  const FLAKE_COUNT = 34;

  function resize() {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
  }

  function initFlakes() {
    flakes.length = 0;
    for (let i = 0; i < FLAKE_COUNT; i++) {
      flakes.push({
        x: Math.random() * width,
        y: Math.random() * height,
        size: Math.random() < 0.7 ? 1.5 : 2,
        vy: 0.25 + Math.random() * 0.45,
        vx: (Math.random() - 0.5) * 0.2,
        alpha: 0.12 + Math.random() * 0.18,
      });
    }
  }

  function step() {
    ctx.clearRect(0, 0, width, height);
    const isLight = body.getAttribute("data-theme") === "light";
    if (enabled) {
      for (let i = 0; i < flakes.length; i++) {
        const f = flakes[i];
        f.y += f.vy;
        f.x += f.vx;
        if (f.y > height) {
          f.y = -2;
          f.x = Math.random() * width;
        }
        if (f.x < 0) f.x = width;
        if (f.x > width) f.x = 0;
        ctx.fillStyle = isLight
          ? "rgba(59, 91, 124, " + (f.alpha + 0.08).toFixed(2) + ")"
          : "rgba(228, 230, 235, " + f.alpha.toFixed(2) + ")";
        ctx.fillRect(Math.round(f.x), Math.round(f.y), f.size, f.size);
      }
    }
    window.requestAnimationFrame(step);
  }

  resize();
  initFlakes();
  window.addEventListener("resize", resize);
  window.requestAnimationFrame(step);
})();
