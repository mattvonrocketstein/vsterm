"""`vsterm organize` (alias: cascade) — stack every open vsterm window into a tidy cascade.

Each running spec owns several X windows; we grab only the editor "(Workspace)" window, and only
when its `--user-data-dir` names a known vsterm sandbox — so we never move your editor, a browser,
or some other app. The windows are then diagonally cascaded (same size, stepped down-right) and
raised front-to-back so every title bar peeks out.

There's no portable "cascade the windows" verb a window manager exposes, so we stay WM-agnostic and
drive it with `xdotool` (move/size/activate) — the same tool screenshots + focus-on-hover already
rely on. One snag: a tiling/snapping WM (GNOME's Mutter especially) leaves windows in an EWMH
maximized/half-tiled state and snaps them back the instant `xdotool` moves them. This `xdotool` build
can't toggle `_NET_WM_STATE`, so when `wmctrl` is present we use it to clear that state first; without
it, maximized windows may refuse to move (we warn and carry on).

X11 only. Logs verbosely and degrades gracefully: a missing tool, an unreadable window, or a failed
move is a warning, not a crash. Python home of `vsterm organize`.
"""
import os
import re
import shutil
import subprocess
import sys
import time

from vsterm import paths
from vsterm.console import console, get_logger

log = get_logger("vsterm.organize")


def _run(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True)


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


# --- discovery --------------------------------------------------------------------------
def _sandbox_index():
    """{ udd-string -> spec-name } for every existing vsterm sandbox (new + legacy locations)."""
    return {str(path): name for name, path in paths.sandboxes()}


def _window_geometry(wid):
    """(x, y, w, h) of a window via `xdotool getwindowgeometry --shell`. None on failure. On this
    class of (reparenting) WM the X/Y reported here round-trips with `windowmove` — same coords in,
    same coords out — so we can read an anchor and re-apply it without a frame-offset correction."""
    g = {}
    for line in (_run(["xdotool", "getwindowgeometry", "--shell", wid]).stdout or "").splitlines():
        k, _, v = line.partition("=")
        if v.strip().lstrip("-").isdigit():
            g[k.strip()] = int(v)
    try:
        return g["X"], g["Y"], g["WIDTH"], g["HEIGHT"]
    except KeyError:
        return None


def _discover():
    """Find the X display our vsterm windows are actually on, and the windows there. The caller's
    env DISPLAY can be WRONG — the VS Code extension host spawns us with `:0` (or unset) while the
    windows live on `:1` — so we probe each candidate display (env first, then every /tmp/.X11-unix
    socket) and pick the first that has vsterm windows, leaving os.environ["DISPLAY"] set to it so
    every later xdotool/xrandr/wmctrl call targets the right server. Returns (display, windows)."""
    cands = []
    if os.environ.get("DISPLAY"):
        cands.append(os.environ["DISPLAY"])
    try:
        for s in sorted(os.listdir("/tmp/.X11-unix")):
            if s.startswith("X") and s[1:].isdigit() and f":{s[1:]}" not in cands:
                cands.append(f":{s[1:]}")
    except OSError:
        pass
    cands = cands or [":0"]
    for d in cands:
        os.environ["DISPLAY"] = d
        wins = _vsterm_windows()
        if wins:
            log.debug("using DISPLAY=%s (%d candidate(s) probed)", d, len(cands))
            return d, wins
    os.environ["DISPLAY"] = cands[0]  # none had our windows — keep the first, return empty
    return cands[0], []


def _vsterm_windows():
    """Discover the editor window of every RUNNING vsterm spec.

    Mirrors screenshot.py's identification: enumerate class-`code` windows, read each one's
    `--user-data-dir` from /proc/<pid>/cmdline, and keep it only when that dir is one of OUR
    sandboxes. Among a spec's windows prefer the titled "(Workspace)" editor window. Returns a list
    of (name, wid, title, geom), one per spec, in stable spec-name order; geom is (x,y,w,h) or None."""
    by_udd = _sandbox_index()
    chosen = {}      # udd -> (wid, title)  — the editor window we'll move
    fallback = {}    # udd -> wid           — first matching window if no "(Workspace)" seen
    wids = (_run(["xdotool", "search", "--class", "code"]).stdout or "").split()
    log.debug("found %d candidate 'code' window(s)", len(wids))
    for w in wids:
        pid = _run(["xdotool", "getwindowpid", w]).stdout.strip()
        if not pid:
            continue
        try:
            # Electron joins argv with spaces; the trailing space keeps `.vsterm.r2` from
            # matching `.vsterm.r2x` (same guard screenshot.py uses).
            cmdline = " " + open(f"/proc/{pid}/cmdline").read().replace("\0", " ") + " "
        except OSError:
            continue
        udd = next((u for u in by_udd if f" --user-data-dir={u} " in cmdline), None)
        if not udd:
            continue
        title = _run(["xdotool", "getwindowname", w]).stdout.strip()
        if title.endswith("(Workspace)"):
            chosen[udd] = (w, title)
        else:
            fallback.setdefault(udd, w)
    out = []
    for udd, name in sorted(by_udd.items(), key=lambda kv: kv[1]):
        if udd in chosen:
            wid, title = chosen[udd]
        elif udd in fallback:
            wid, title = fallback[udd], "(untitled)"
        else:
            continue
        out.append((name, wid, title, _window_geometry(wid)))
    return out


# --- geometry ---------------------------------------------------------------------------
MIN_VISIBLE = 220  # px of a cascaded window's top-left that must stay on its monitor (title bar/tabs)

# Geometry token from an `xrandr` connected-output line, e.g. `1440x2560+2560+0`.
_XRANDR_GEOM = re.compile(r"\bconnected\b.*?\s(\d+)x(\d+)\+(-?\d+)\+(-?\d+)")


def _display_geometry():
    """(width, height) of the X display, via `xdotool getdisplaygeometry`. None on failure.
    NOTE: this is the PRIMARY monitor only — for multi-head bounds use _monitors()."""
    out = _run(["xdotool", "getdisplaygeometry"]).stdout.split()
    try:
        return int(out[0]), int(out[1])
    except (IndexError, ValueError):
        return None


def _monitors():
    """Connected monitor rects [(x, y, w, h)] parsed from `xrandr`, so the cascade can be bounded by
    the actual screen the anchor lives on (not the whole multi-head desktop, nor just the primary).
    Falls back to a single rect at the origin from `getdisplaygeometry` when xrandr is absent/unparsed."""
    rects = []
    if shutil.which("xrandr"):
        for line in (_run(["xrandr"]).stdout or "").splitlines():
            m = _XRANDR_GEOM.search(line)
            if m:
                w, h, x, y = (int(g) for g in m.groups())
                rects.append((x, y, w, h))
    if not rects:
        g = _display_geometry()
        if g:
            rects.append((0, 0, g[0], g[1]))
    return rects


def _monitor_for(rect, monitors):
    """Pick the monitor a window sits on: the one containing its center, else most-overlapping, else
    the first. `rect` is (x, y, w, h). Returns a monitor rect, or None when we have no monitor info."""
    if not monitors:
        return None
    x, y, w, h = rect
    cx, cy = x + w // 2, y + h // 2
    for mx, my, mw, mh in monitors:
        if mx <= cx < mx + mw and my <= cy < my + mh:
            return (mx, my, mw, mh)

    def overlap(m):
        mx, my, mw, mh = m
        ox = max(0, min(x + w, mx + mw) - max(x, mx))
        oy = max(0, min(y + h, my + mh) - max(y, my))
        return ox * oy

    return max(monitors, key=overlap)


def _cascade_slots(n, monitor, origin, size, step):
    """Compute n (x, y, w, h) cascade slots, all sharing `size`, marching down-right by `step` from
    `origin` (the anchor window's current top-left — so slot 0 is a no-op for it: minimal motion).

    `run` is how many steps fit before a window's TOP-LEFT would leave its monitor (we let the body
    clip the right/bottom edge — a normal cascade, with each title bar still reachable). Past `run`
    the diagonal wraps back to the origin, so any count of windows still lands on-screen."""
    mx, my, mw, mh = monitor
    ox, oy = origin
    run_x = (mx + mw - MIN_VISIBLE - ox) // step  # steps until the top-left nears the right edge
    run_y = (my + mh - MIN_VISIBLE - oy) // step  # … and the bottom edge
    run = max(1, min(run_x, run_y))
    slots = [(ox + (i % run) * step, oy + (i % run) * step, *size) for i in range(n)]
    return slots, run


# --- the operation ----------------------------------------------------------------------
def _have_wmctrl():
    return shutil.which("wmctrl") is not None


def _wm_state(wid):
    """The window's _NET_WM_STATE atoms (lowercased string) via `xprop`, or None if we can't read
    them (xprop missing / call failed). A floating window reports "not found" (no maximized flags)."""
    if shutil.which("xprop") is None:
        return None
    r = _run(["xprop", "-id", "0x%x" % int(wid), "_NET_WM_STATE"])
    return (r.stdout or "").lower() if r.returncode == 0 else None


def _unmaximize(wid):
    """Clear EWMH maximized/snapped/FULLSCREEN state so a tiling/snapping WM (GNOME's Mutter et al.)
    won't snap the window back — and, crucially, so a window that filled the monitor (which Mutter
    promotes to _NET_WM_STATE_FULLSCREEN) can be resized SMALLER again (e.g. `place full` -> `place
    center`). Fullscreen windows ignore windowsize until the flag is cleared. Uses wmctrl (this xdotool
    build can't toggle _NET_WM_STATE); returns False when wmctrl isn't installed. wmctrl `-b` takes at
    most two props, so fullscreen is a second call.

    Fast path: if we can read the window state and it's ALREADY floating (no maximized/fullscreen flag),
    we skip both the wmctrl removes and the 120ms settle sleep entirely — that sleep only matters when a
    flag was actually cleared. The common float->float nudge (quadrant to quadrant) pays nothing. When
    state is unreadable (xprop absent) we conservatively assume it might be maximized and do the full
    clear+settle, preserving the old always-safe behavior."""
    if not _have_wmctrl():
        return False
    state = _wm_state(wid)
    if state is not None and "maximized" not in state and "fullscreen" not in state:
        return True  # already floating — nothing to clear, no need to let geometry settle
    wid_hex = "0x%x" % int(wid)
    _run(["wmctrl", "-i", "-r", wid_hex, "-b", "remove,maximized_vert,maximized_horz"])
    _run(["wmctrl", "-i", "-r", wid_hex, "-b", "remove,fullscreen"])
    time.sleep(0.12)  # let the WM settle the restored geometry before we size/move
    return True


def _move_window(wid, x, y, w, h):
    """Best-effort size+move of one window. Returns True on apparent success. We first clear any
    maximized/snapped state (else a tiling WM ignores the move), then size, then move."""
    ok = True
    _unmaximize(wid)
    r = _run(["xdotool", "windowsize", wid, str(w), str(h)])
    if r.returncode != 0:
        ok = False
        log.warning("  windowsize %s failed: %s", wid, (r.stderr or "").strip())
    r = _run(["xdotool", "windowmove", wid, str(x), str(y)])
    if r.returncode != 0:
        ok = False
        log.warning("  windowmove %s failed: %s", wid, (r.stderr or "").strip())
    return ok


def organize(step=48, size_frac=None, dry_run=False):
    if shutil.which("xdotool") is None:
        return _say("bad", "organize: xdotool not installed — window organizing is X11/xdotool only") or 1

    if _have_wmctrl():
        log.info("un-maximize support: wmctrl present (clears EWMH maximized/snapped state before moving)")
    else:
        _say("warn", "organize: wmctrl not found — maximized/snapped windows (e.g. GNOME half-tiles) may "
                     "refuse to move; install wmctrl for reliable placement")

    display, windows = _discover()  # picks the X display the windows are really on (env may be wrong)
    if not windows:
        return _say("warn", f"organize: no running vsterm windows to organize (probed display {display})") or 0
    log.info("organizing %d vsterm window(s): %s", len(windows), ", ".join(n for n, _, _, _ in windows))

    monitors = _monitors()
    log.info("monitors: %s", ", ".join(f"{w}x{h}+{x}+{y}" for x, y, w, h in monitors) or "(unknown)")

    # Anchor on the BIGGEST window: keep its current position+size and start the cascade there, so
    # the largest window stays put (minimal motion) and the rest tuck in behind it down-right. We
    # cascade in descending-size order so each step's window is no larger than the one it overlaps.
    placed = [w for w in windows if w[3]]  # need geometry to anchor/size
    if not placed:
        return _say("bad", "organize: couldn't read any window geometry — nothing to anchor on") or 1
    placed.sort(key=lambda w: w[3][2] * w[3][3], reverse=True)
    anchor = placed[0]
    ax, ay, aw, ah = anchor[3]

    # Bound the cascade to the monitor the anchor lives on (multi-head safe), so it doesn't march
    # across a monitor gap. Fall back to the full virtual desktop if we couldn't read monitors.
    mon = _monitor_for(anchor[3], monitors)
    if mon is None:
        g = _display_geometry() or (ax + aw, ay + ah)
        mon = (0, 0, g[0], g[1])
    log.info("anchor: %s (biggest) at %dx%d+%d+%d on monitor %dx%d+%d+%d — held in place",
             anchor[0], aw, ah, ax, ay, mon[2], mon[3], mon[0], mon[1])

    if size_frac is not None:  # explicit override: size every window to a % of the anchor's monitor
        aw, ah = max(320, int(mon[2] * size_frac)), max(240, int(mon[3] * size_frac))

    slots, run = _cascade_slots(len(placed), mon, (ax, ay), (aw, ah), step)
    log.info("cascade: step=%dpx size=%dx%d (%d window(s) per diagonal, then wrap)", step, aw, ah, run)

    moved = 0
    # Front-to-back stacking: position+raise in order, so the LAST (smallest) window ends up on top
    # and the bigger ones peek out behind it — the classic cascade look, anchored at the big window.
    for (name, wid, title, cur), (x, y, w, h) in zip(placed, slots):
        log.info("  %-12s wid=%s -> %dx%d+%d+%d  (%s)", name, wid, w, h, x, y, title)
        if dry_run:
            continue
        if cur == (x, y, w, h):  # the anchor: already exactly here — don't even nudge it
            moved += 1
        elif _move_window(wid, x, y, w, h):
            moved += 1
        _run(["xdotool", "windowactivate", wid])  # raise to maintain cascade stacking order

    if dry_run:
        return _say("info", f"organize: dry-run — would cascade {len(placed)} window(s)") or 0
    _say("good", f"organize: cascaded {moved}/{len(placed)} window(s)")
    return 0 if moved else 1


# --- place: snap ONE window to a region of its monitor -----------------------------------
# Fractions (x, y, w, h) of the window's monitor rect. Keys mirror the box-align-* tabler icons the
# WINDOW menu / window_Grid show — a full 3x3: four corner quadrants, top/bottom full-width halves,
# left/right full-height halves, and `full` = the whole monitor (the grid's centre "maximize" cell).
REGIONS = {
    "top-left": (0.0, 0.0, 0.5, 0.5),
    "top": (0.0, 0.0, 1.0, 0.5),
    "top-right": (0.5, 0.0, 0.5, 0.5),
    "left": (0.0, 0.0, 0.5, 1.0),
    "full": (0.0, 0.0, 1.0, 1.0),
    "right": (0.5, 0.0, 0.5, 1.0),
    "bottom-left": (0.0, 0.5, 0.5, 0.5),
    "bottom": (0.0, 0.5, 1.0, 0.5),
    "bottom-right": (0.5, 0.5, 0.5, 0.5),
    # quarter-size (half w x half h), centred — the window_Grid centre cell toggles `center` <-> `full`.
    "center": (0.25, 0.25, 0.5, 0.5),
}


def place(spec, region, dry_run=False):
    """Snap the running window of `spec` to a `region` of the monitor it currently lives on. Reuses
    organize's discovery (right window per spec, correct DISPLAY) and move (unmaximize + size + move)."""
    if shutil.which("xdotool") is None:
        return _say("bad", "place: xdotool not installed — window placement is X11/xdotool only") or 1
    if region not in REGIONS:
        return _say("bad", f"place: unknown region {region!r} — choose: {', '.join(REGIONS)}") or 2

    display, windows = _discover()
    win = next((w for w in windows if w[0] == spec), None)
    if win is None:
        return _say("warn", f"place: no running window for spec {spec!r} (probed display {display})") or 0
    name, wid, title, cur = win

    mon = _monitor_for(cur, _monitors()) if cur else None
    if mon is None:
        g = _display_geometry() or (1920, 1080)
        mon = (0, 0, g[0], g[1])
    mx, my, mw, mh = mon
    fx, fy, fw, fh = REGIONS[region]
    x, y, w, h = mx + int(fx * mw), my + int(fy * mh), int(fw * mw), int(fh * mh)
    # DEBUG (not INFO): this diagnostic geometry line would otherwise emit a log record on every
    # place, which builds the rich handler (~60ms). The final summary below carries the geometry too,
    # so demoting keeps the UI hot path from importing rich. Interactive `-v`/debug users still see it.
    log.debug("place %s (%s) -> %s = %dx%d+%d+%d on monitor %dx%d+%d+%d",
              spec, title, region, w, h, x, y, mw, mh, mx, my)

    if dry_run:
        return _say("info", f"place: dry-run — would put {spec!r} {region} at {w}x{h}+{x}+{y}") or 0
    if _move_window(wid, x, y, w, h):
        _run(["xdotool", "windowactivate", wid])  # raise it to the front after snapping
        # When piped (the extension's execFile — no TTY, so rich would strip color anyway) print the
        # summary plainly so the success path never imports rich. Interactive users get the colored line.
        msg = f"place: {spec} -> {region} ({w}x{h}+{x}+{y})"
        if sys.stdout.isatty():
            _say("good", msg)
        else:
            print(msg)
        return 0
    return _say("bad", f"place: couldn't move {spec!r}") or 1


def place_main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    pos = [a for a in argv if not a.startswith("-")]
    dry_run = "--dry-run" in argv
    if argv[:1] in (["-h"], ["--help"]) or len(pos) != 2:
        print("usage: vsterm place <spec> <region> [--dry-run]\n"
              "  snap a running window to a region of its monitor (X11/xdotool)\n"
              f"  region: {', '.join(REGIONS)}")
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    return place(pos[0], pos[1], dry_run=dry_run)


# --- dashboard: "explode" all windows to quarter-size corners -----------------------------
# The four corners a quarter-size (half w x half h) window snaps to, as top-left fractions of its
# monitor. First four windows tile the screen 2x2 with NO overlap; extras cascade inward per corner.
_DASH_CORNERS = [(0.0, 0.0), (0.5, 0.5), (0.5, 0.0), (0.0, 0.5)]  # TL, BR, TR, BL — diagonal-first so few windows spread maximally
_DASH_STEP = 40  # px each extra window in a corner is nudged toward the centre (minimal overlap)


def dashboard(dry_run=False):
    """Dashboard view: resize EVERY vsterm window to quarter size (half x half of its monitor) and
    explode them toward the four corners with minimal overlap. The first four windows on a monitor tile
    it 2x2 (no overlap, full coverage); a 5th+ window in a corner cascades inward by `_DASH_STEP`."""
    if shutil.which("xdotool") is None:
        return _say("bad", "dashboard: xdotool not installed — X11/xdotool only") or 1
    display, windows = _discover()
    if not windows:
        return _say("warn", f"dashboard: no running vsterm windows (probed display {display})") or 0
    placed = [w for w in windows if w[3]]
    if not placed:
        return _say("bad", "dashboard: couldn't read any window geometry") or 1
    placed.sort(key=lambda w: w[0])  # by spec name -> deterministic corner assignment across re-runs
    monitors = _monitors()
    log.info("dashboard: exploding %d window(s) to quarter-size corners", len(placed))

    # Group windows by the monitor they live on, so EACH monitor's windows tile ITS four corners
    # (rather than cycling corners globally across monitors).
    by_mon = {}
    for wobj in placed:
        m = _monitor_for(wobj[3], monitors)
        if m is None:
            g = _display_geometry() or (wobj[3][0] + wobj[3][2], wobj[3][1] + wobj[3][3])
            m = (0, 0, g[0], g[1])
        by_mon.setdefault(m, []).append(wobj)

    moved = 0
    for mon, wins in by_mon.items():
        mx, my, mw, mh = mon
        w, h = mw // 2, mh // 2
        for i, (name, wid, title, cur) in enumerate(wins):
            ci = i % 4
            fx, fy = _DASH_CORNERS[ci]
            x, y = mx + int(fx * mw), my + int(fy * mh)
            stack = i // 4  # 5th+ window in this monitor: cascade inward from its corner (minimal overlap)
            if stack:
                x += _DASH_STEP * stack * (1 if fx == 0.0 else -1)
                y += _DASH_STEP * stack * (1 if fy == 0.0 else -1)
            log.info("  %-12s wid=%s -> quarter %dx%d+%d+%d  (%s)", name, wid, w, h, x, y, title)
            if dry_run:
                continue
            if _move_window(wid, x, y, w, h):
                moved += 1
            _run(["xdotool", "windowactivate", wid])  # raise so stacking follows corner order

    if dry_run:
        return _say("info", f"dashboard: dry-run — would explode {len(placed)} window(s) to corners") or 0
    _say("good", f"dashboard: exploded {moved}/{len(placed)} window(s) to quarter-size corners")
    return 0 if moved else 1


def dashboard_main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        print("usage: vsterm dashboard [--dry-run]\n"
              "  resize every vsterm window to quarter size and explode them toward the screen corners")
        return 0
    return dashboard(dry_run="--dry-run" in argv)


# --- CLI --------------------------------------------------------------------------------
def _usage():
    print("usage: vsterm organize [--step N] [--size PCT] [--dry-run]   (alias: cascade)\n"
          "  stack all open vsterm windows into a tidy diagonal cascade (X11/xdotool),\n"
          "  anchored at the biggest window's current spot so it barely moves\n"
          "  --step N     pixels each window is offset down-right (default 48)\n"
          "  --size PCT   force window size to a % of the screen (default: match the biggest window)\n"
          "  --dry-run    log the plan without moving anything")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        return _usage() or 0
    step, size_frac, dry_run = 48, None, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--dry-run":
            dry_run = True
        elif a in ("--step", "--size") and i + 1 < len(argv):
            i += 1
            try:
                val = int(argv[i])
            except ValueError:
                _say("bad", f"organize: {a} expects an integer, got {argv[i]!r}")
                return 2
            if a == "--step":
                step = max(1, val)
            else:
                size_frac = min(0.98, max(0.1, val / 100.0))
        else:
            _say("bad", f"organize: unknown argument {a!r}")
            _usage()
            return 2
        i += 1
    return organize(step=step, size_frac=size_frac, dry_run=dry_run)


if __name__ == "__main__":
    sys.exit(main())
