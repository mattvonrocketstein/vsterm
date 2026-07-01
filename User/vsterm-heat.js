// Tab "heat" indicator for the vsterm-managed workbench — a RECENCY brightness on each tab: any
// terminal activity (background-process output, typing, scrolling) makes the tab fully "hot", and it
// fades back to cool SLOWLY over minutes — so at a glance you can see which panes were busy in the
// last ~5-20 minutes (brighter = more recent). A fresh burst of activity also flashes a brighter
// PULSE that fades back to the sustained level.
//
// VS Code/the extension host can't see terminal output (no stable API), so this runs in the
// workbench renderer with DOM access (like vsterm-hover.js). Per editor group (each grid quadrant)
// it watches the visible terminal and, on activity, sets the sustained heat to 1 and writes it to
// the group's active tab as the `--vsterm-heat` CSS variable; User/vsterm.css renders that as a
// theme-agnostic LUMINOSITY wash (+ the pulse). Setting a CSS variable / toggling a class never
// reloads anything, so terminals are untouched.
//
// Output detection needs xterm's DOM renderer: a `tab_heat_map` spec sets
// terminal.integrated.gpuAcceleration:"off" (see vsterm/layout.py) so output mutates observable rows.
// Self-gates on the per-spec HEAT_MARK in document.title. DOM selectors are VS Code internals.
(function () {
  if (window.__vstermHeat) return; // idempotent across re-patch / reload
  window.__vstermHeat = true;

  var GATE = "‌"; // HEAT_MARK (ZWNJ) — keep in sync with vsterm/layout.py HEAT_MARK
  var GROUP = ".editor-group-container";
  var ROWS = ".xterm-rows, .xterm-screen"; // xterm's DOM-rendered output (gpuAcceleration:"off")

  // Heat ACCUMULATES with activity ("heating up") and COOLS when idle. Heating and cooling share the
  // same cadence (a step at most once per TICK_MS) so their rates are comparable: HEAT_K (approach to
  // 1) is set slightly FASTER than the per-tick cool, so sustained activity gradually warms a tab and
  // it fades back once activity stops. A fresh burst also flashes the (separate) pulse instantly.
  var TICK_MS = 2000; // heating/cooling cadence + repaint (the only "polling"); detection is instant
  var HALF_LIFE_MS = 9 * 1000; // cooling: sustained halves every ~9s
  var COOL = Math.pow(0.5, TICK_MS / HALF_LIFE_MS); // per-tick cool multiplier (~0.857 -> -14%/tick)
  var HEAT_K = 0.2; // per-tick heating: sustained += (1-sustained)*HEAT_K — slightly > the cool rate
  var FLOOR = 0.05; // below this, snap to 0 and stop painting
  var PULSE_MIN_MS = 700; // re-arm the activity pulse at most this often per group

  var heat = new WeakMap(); // group -> sustained heat [0..1]
  var lastHeat = new WeakMap(); // group -> timestamp of last heating step (caps heating to the cadence)
  var lastPulse = new WeakMap(); // group -> timestamp of last pulse
  var timer = null;

  function now() {
    return window.performance && performance.now ? performance.now() : Date.now();
  }
  function activeTab(group) {
    return group.querySelector(".title .tabs-container > .tab.active");
  }

  // a quick bright flash on (re)activation — re-armed by toggling the class (reflow restarts it)
  function pulse(group) {
    if ((lastPulse.get(group) || 0) + PULSE_MIN_MS > now()) return;
    lastPulse.set(group, now());
    var tab = activeTab(group);
    if (!tab) return;
    tab.classList.remove("vsterm-reheat");
    void tab.offsetWidth; // force reflow so the CSS animation restarts
    tab.classList.add("vsterm-reheat");
  }

  function paintGroup(group) {
    var tab = activeTab(group);
    var h = heat.get(group) || 0;
    var tabs = group.querySelectorAll(".title .tabs-container > .tab");
    for (var j = 0; j < tabs.length; j++) {
      if (tabs[j] === tab && h > 0) tabs[j].style.setProperty("--vsterm-heat", h.toFixed(3));
      else tabs[j].style.removeProperty("--vsterm-heat"); // clear stale heat from now-inactive tabs
    }
  }

  function onActivity(group) {
    var t = now();
    // HEAT UP: add a delta toward 1, but at most once per cadence (so heating's RATE is comparable to
    // cooling's). The delta lands immediately (with the pulse) so the tab settles to baseline+delta.
    if (t - (lastHeat.get(group) || 0) >= TICK_MS) {
      var s = heat.get(group) || 0;
      heat.set(group, Math.min(1, s + (1 - s) * HEAT_K));
      lastHeat.set(group, t);
      paintGroup(group);
    }
    pulse(group); // instant flash on every burst (its own faster debounce)
    ensureLoop();
  }

  // Attach activity listeners to a group ONCE. Output + typing-echo come from row mutations (ignore
  // attribute-only mutations so the blinking cursor doesn't count); scrolling and key presses are
  // direct DOM events (captured, so they fire even over an unfocused-but-visible pane).
  function wire(group) {
    if (group.__vstermHeatWired) return;
    group.__vstermHeatWired = true;
    var target = group.querySelector(ROWS) || group;
    var mo = new MutationObserver(function (recs) {
      for (var i = 0; i < recs.length; i++) {
        if (recs[i].type !== "attributes") {
          onActivity(group);
          return;
        }
      }
    });
    mo.observe(target, { childList: true, characterData: true, subtree: true });
    group.addEventListener("wheel", function () { onActivity(group); }, { passive: true, capture: true });
    group.addEventListener("keydown", function () { onActivity(group); }, { capture: true });
  }

  function paint() {
    var groups = document.querySelectorAll(GROUP);
    var t = now();
    var anyHot = false;
    for (var i = 0; i < groups.length; i++) {
      var g = groups[i];
      wire(g); // lazily wire new groups (relayout / new terminals)
      // COOL only when this group wasn't heated within the last cadence window (so heating, applied
      // in onActivity, isn't immediately undone — net warms during activity, fades when it stops).
      if (t - (lastHeat.get(g) || 0) >= TICK_MS) {
        var h = (heat.get(g) || 0) * COOL;
        heat.set(g, h < FLOOR ? 0 : h);
      }
      if ((heat.get(g) || 0) > 0) anyHot = true;
      paintGroup(g);
    }
    if (!anyHot) {
      clearInterval(timer);
      timer = null; // idle: stop the loop entirely until the next activity
    }
  }

  function ensureLoop() {
    if (!timer) timer = setInterval(paint, TICK_MS);
  }

  function gated() {
    return document.title.indexOf(GATE) >= 0;
  }
  function start() {
    if (!gated()) {
      setTimeout(start, 1000); // title not ready / not a heat window — keep checking cheaply
      return;
    }
    document.querySelectorAll(GROUP).forEach(wire); // wire existing groups; new ones wired in paint()
  }
  start();
})();
