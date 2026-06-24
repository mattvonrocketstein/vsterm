// Focus-follows-mouse for VS Code editor groups — a REUSABLE drop-in.
//
// VS Code has no extension API to focus the editor group / terminal UNDER the cursor (extensions
// run in the extension host with no pointer or DOM access). So this runs in the workbench renderer:
// on hover it focuses the inner textarea of the `.editor-group-container` under the pointer, which
// makes that group active. Works for code editors as well as terminals.
//
// ── REUSE (standalone) ───────────────────────────────────────────────────────────────────────
// Drop this into any "Custom CSS and JS" loader (or APC Customize UI / Monkey Patch). It MUST be
// loaded as an EXTERNAL, same-origin <script> — the workbench CSP (`script-src 'self'`) blocks
// inline scripts. Set `GATE = ""` below for always-on focus-follows-mouse in every window. The DOM
// selectors (`.editor-group-container`, the xterm/monaco `textarea`) are VS Code internals and may
// shift between versions.
//
// ── IN VSTERM ────────────────────────────────────────────────────────────────────────────────
// bin/managed-code injects this into the managed workbench.html alongside User/vsterm.css. GATE is
// the zero-width marker vsterm/layout.py embeds in window.title for `focus_on_hover: true` specs,
// so it stays per-spec. Edit this file then relaunch (or `bin/signal <spec> reload-css`).
(function () {
  if (window.__focusOnHover) return; // idempotent across re-patch / window reload
  window.__focusOnHover = true;

  // CONFIG
  //   GATE = ""        -> always on (focus-follows-mouse for EVERY window) — use this for reuse
  //   GATE = "\u200b"  -> only when window.title contains this marker (vsterm's per-spec gate;
  //                       keep in sync with vsterm/layout.py FOCUS_HOVER_MARK)
  var GATE = "\u200b";
  var GROUP_SELECTOR = ".editor-group-container";

  document.addEventListener(
    "mousemove",
    function (e) {
      if (GATE && document.title.indexOf(GATE) < 0) return; // gate: no-op unless enabled for this window
      if (e.buttons) return; // don't steal focus mid drag/select
      var t = e.target;
      var grp = t && t.closest ? t.closest(GROUP_SELECTOR) : null;
      if (!grp || grp.classList.contains("active")) return; // none, or already focused
      var ta = grp.querySelector("textarea"); // xterm-helper-textarea (terminal) or .inputarea (editor)
      if (ta) {
        try {
          ta.focus({ preventScroll: true });
        } catch (_) {}
      }
    },
    true
  );
})();
