// Live CSS hot-swap for the vsterm-managed workbench — restyle on edit, NO window reload.
//
// vsterm injects User/vsterm.css by inlining it into workbench.html (see bin/managed-code), which
// the renderer only reads on a full document load. Picking up an edit used to mean reloading the
// window — and a reload tears down the terminal shells on any spec with
// terminal.integrated.enablePersistentSessions:false (every non-persist spec). So editing CSS
// restarted your shells.
//
// Instead, this runs in the workbench renderer and applies CSS LIVE: it fetches the same-origin
// `./vsterm.css` (served next to workbench.html by `managed-code patch`, alongside this script) and,
// when the bytes change, swaps the text of a <style> element it owns. No reloadWindow, so terminals
// and their running programs are never disturbed. The extension's file-watcher (registerCssWatcher)
// just re-runs `managed-code patch` on save to refresh that served copy; this picks it up on the next
// poll. The manual `reload-css` signal still does a full reload (the escape hatch for JS edits).
//
// CSP note: the workbench CSP is `connect-src 'self'` + `style-src 'self' 'unsafe-inline'`, so both
// the same-origin fetch and the runtime <style> are allowed (the same constraints vsterm-hover.js
// already lives under). The DOM is a VS Code internal that may shift between versions.
(function () {
  if (window.__vstermLiveCss) return; // idempotent across re-patch / reload
  window.__vstermLiveCss = true;

  var LIVE_ID = "vsterm-live-css"; // the <style> we own (appended last => wins the cascade)
  var BASE_ID = "vsterm-css"; // the inline baseline managed-code injects for first paint
  var POLL_MS = 1000; // CSS file only — a few-KB same-origin read; never touches terminals
  var last = null;

  function apply(text) {
    var el = document.getElementById(LIVE_ID);
    if (!el) {
      el = document.createElement("style");
      el.id = LIVE_ID;
      (document.head || document.documentElement).appendChild(el);
    }
    if (el.textContent !== text) el.textContent = text;
    var base = document.getElementById(BASE_ID); // drop the now-redundant baseline once we're live
    if (base && base.parentNode) base.parentNode.removeChild(base);
  }

  function poll() {
    fetch("./vsterm.css?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) {
        return r.ok ? r.text() : null;
      })
      .then(function (text) {
        if (text != null && text !== last) {
          last = text;
          apply(text); // only repaints when the bytes actually changed -> no flicker
        }
      })
      .catch(function () {
        /* transient (mid-write/missing) -> baseline stays; try again next tick */
      });
  }

  poll(); // apply current CSS immediately, then watch for edits
  setInterval(poll, POLL_MS);
})();
