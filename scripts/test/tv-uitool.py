#!/usr/bin/env python3
"""
Parsing and grading helpers for scripts/test/tv-runtime-smoke.sh (Android TV runtime test).

Everything here reads files the shell script pulled from the device (uiautomator dumps,
dumpsys output, logcat, the live OTA manifest) and prints one JSON object (or a plain
value) on stdout. Exit status 0 means "check passed", 1 "check failed", 2 "bad input".
Keeping the decisions here makes them testable without a device:

    tv-uitool.py focus     <ui.xml>                 focused node, resolved to its tv_* tag
    tv-uitool.py home      <ui.xml>                 Experience TV Home rendered?
    tv-uitool.py menu      <ui.xml>                 long-press menu open (Move + Hide)?
    tv-uitool.py appfocus  <before.xml> <after.xml> <package>
                                                    after a D-pad key: did focus move to another
                                                    element of <package>, with no access gate,
                                                    error or crash dialog on screen?
    tv-uitool.py firstcard <ui.xml>                 focus on the first card of the top row?
    tv-uitool.py moved     <before.json> <after.json> <key> <ui.xml>
                                                    did a D-pad key move focus as expected?
    tv-uitool.py center    <ui.xml> <resource-id|text>   "x y" of the first matching node
    tv-uitool.py text      <ui.xml>                 all text and content descriptions
    tv-uitool.py resumed   <dumpsys.txt>            "pkg/activity" of the resumed activity
    tv-uitool.py roleholders <dumpsys-role.txt> <role>
                                                    holders of <role> in `dumpsys role` output, one
                                                    per line (exit 1 if the role is not listed)
    tv-uitool.py updfocus  <ui.xml>                 D-pad focus inside the System updates pane?
    tv-uitool.py updates   <logcat.txt> <http-status> <manifest.json|-> <expected-file> <ui.xml>...
                                                    grade Settings > System updates from the dumps
                                                    of a D-pad walk through the page

The resource ids come from the TV home's Compose test tags
(Modifier.semantics { testTagsAsResourceId = true }): tv_topbar_<name>, tv_row_<name>,
tv_app_<package>, tv_menu, tv_menu_<item>, and tv_rows_end (the end-of-rows line).
"""
import json
import re
import sys
import xml.etree.ElementTree as ET

TAG_PREFIXES = ("tv_app_", "tv_topbar_")
BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


def out(obj, ok=True):
    print(json.dumps(obj, sort_keys=True))
    sys.exit(0 if ok else 1)


def load(path):
    """Parse a uiautomator dump; returns (root, parent map) or exits 2."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        out({"error": f"cannot read {path}: {e}"}, ok=False)
    # `uiautomator dump /dev/tty` style output can carry a trailing status line.
    end = data.rfind(b"</hierarchy>")
    if end < 0:
        print(json.dumps({"error": "no <hierarchy> in dump"}))
        sys.exit(2)
    try:
        root = ET.fromstring(data[: end + len(b"</hierarchy>")])
    except ET.ParseError as e:
        print(json.dumps({"error": f"unparsable dump: {e}"}))
        sys.exit(2)
    parents = {c: p for p in root.iter() for c in p}
    return root, parents


def bounds(node):
    m = BOUNDS.fullmatch(node.get("bounds") or "")
    return tuple(map(int, m.groups())) if m else (0, 0, 0, 0)


def area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def rid(node):
    return node.get("resource-id") or ""


def nodes(root):
    return [n for n in root.iter("node")]


def depth(node, parents):
    d = 0
    while node in parents:
        node = parents[node]
        d += 1
    return d


def screen_area(root):
    return max((area(bounds(n)) for n in nodes(root)), default=0)


def tagged(node, parents):
    """The tv_app_/tv_topbar_ tag of a node: its own id, else the nearest ancestor's,
    else the first descendant's (Compose may put the tag on a parent or child node)."""
    if rid(node).startswith(TAG_PREFIXES):
        return node
    p = node
    while p in parents:
        p = parents[p]
        if p.tag == "node" and rid(p).startswith(TAG_PREFIXES):
            return p
    for d in node.iter("node"):
        if rid(d).startswith(TAG_PREFIXES):
            return d
    return None


def label(node):
    texts = [n.get("text") or n.get("content-desc") or "" for n in node.iter("node")]
    return " ".join(t for t in texts if t)[:80]


def focused_info(root, parents):
    """The element that holds D-pad focus. The ComposeView host also reports focused=true,
    so prefer a focused node with a tv_* tag, then the deepest focused node."""
    focused = [n for n in nodes(root) if n.get("focused") == "true"]
    if not focused:
        return None
    best = [n for n in focused if rid(n).startswith(TAG_PREFIXES)]
    node = best[0] if best else max(focused, key=lambda n: depth(n, parents))
    tag_node = tagged(node, parents)
    b = bounds(tag_node if tag_node is not None else node)
    tag = rid(tag_node) if tag_node is not None else rid(node)
    row = row_of(root, b) if tag.startswith("tv_app_") else None
    # Identity of the focused element: its tag plus its row (the same app can sit in
    # Favourites and in its own row). Bounds only for untagged nodes, because a focused
    # card's bounds change while its focus scale animates.
    where = rid(row) if row is not None else ("" if tag else str(b))
    return {
        "tag": tag,
        "row": rid(row) if row is not None else None,
        "bounds": list(b),
        "label": label(tag_node if tag_node is not None else node),
        "key": f"{tag}@{where}",
        "package": node.get("package") or "",
        "full_window": area(bounds(node)) >= 0.8 * max(1, screen_area(root)),
    }


def row_of(root, b):
    """The tv_row_* LazyRow whose bounds contain the centre of b, or None."""
    cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
    for n in nodes(root):
        if rid(n).startswith("tv_row_"):
            r = bounds(n)
            if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]:
                return n
    return None


def cmd_focus(path):
    root, parents = load(path)
    info = focused_info(root, parents)
    if info is None:
        out({"tag": None, "key": None}, ok=False)
    out(info, ok=info["tag"].startswith(TAG_PREFIXES))


def cmd_home(path):
    root, parents = load(path)
    ids = [rid(n) for n in nodes(root)]
    rows = sorted({i[len("tv_row_"):] for i in ids if i.startswith("tv_row_")})
    apps = sorted({i[len("tv_app_"):] for i in ids if i.startswith("tv_app_")})
    topbar = sorted({i[len("tv_topbar_"):] for i in ids if i.startswith("tv_topbar_")})
    info = focused_info(root, parents)
    problems = []
    if "experience" not in rows:
        problems.append("row tv_row_experience missing")
    if not apps:
        problems.append("no tv_app_* card")
    if not any(a.startswith("com.experience.") for a in apps):
        problems.append("no Experience app card")
    if info is None or not info["tag"].startswith(TAG_PREFIXES):
        problems.append("nothing on the home screen has focus")
    out({"rows": rows, "apps": apps, "topbar": topbar, "focused": info, "problems": problems},
        ok=not problems)


def cmd_menu(path):
    root, _ = load(path)
    menu = [n for n in nodes(root) if rid(n) == "tv_menu"]
    items = sorted({rid(n)[len("tv_menu_"):] for n in nodes(root) if rid(n).startswith("tv_menu_")})
    texts = set()
    for m in menu:
        for n in m.iter("node"):
            for t in (n.get("text"), n.get("content-desc")):
                if t:
                    texts.add(t)
    has = {w: any(t == w or t.startswith(w + " ") or t.startswith(w + "\n") for t in texts) or w.lower() in items
           for w in ("Move", "Hide")}
    out({"open": bool(menu), "items": items, "move": has["Move"], "hide": has["Hide"]},
        ok=bool(menu) and has["Move"] and has["Hide"])


# Screens that mean an app is not usable, whatever has focus: the Files access gate
# (shown when All files access is missing) and the system's crash / ANR dialogs.
GATES = {
    "com.experience.files": ("All files access can't be turned on here", "Allow access to manage all files"),
}
BLOCKING = ("keeps stopping", "has stopped", "isn't responding", "isn’t responding")


def screen_texts(root):
    return [t for n in nodes(root) for t in (n.get("text"), n.get("content-desc")) if t]


def cmd_appfocus(before_path, after_path, pkg):
    """After a D-pad key inside app <pkg>: focus must be on an element (not the whole
    window) that belongs to <pkg> and differs from the element focused before the key, and
    no access gate or crash/ANR dialog may be on screen. "retry": true means the only
    problem is that focus did not move (the caller may try another direction)."""
    broot, bparents = load(before_path)
    aroot, aparents = load(after_path)
    b = focused_info(broot, bparents)
    a = focused_info(aroot, aparents)
    texts = screen_texts(aroot)
    gate = next((t for t in texts for g in GATES.get(pkg, ()) + BLOCKING if g in t), None)
    res = {"before": b and b["key"], "after": a and a["key"], "package": a and a["package"],
           "label": a and a["label"], "gate": gate, "retry": False}
    if gate:
        res["why"] = f"blocking screen: {gate!r}"
        out(res, ok=False)
    if a is None or a["full_window"]:
        res["why"] = "no element focused (only the window)"
        out(res, ok=False)
    if a["package"] != pkg:
        res["why"] = f"focused element belongs to {a['package'] or '?'}, not {pkg}"
        out(res, ok=False)
    if b is not None and a["key"] == b["key"]:
        res.update(retry=True, why="focus did not move")
        out(res, ok=False)
    res["why"] = f"focus moved to {a['label'] or a['key']}"
    out(res)


def cmd_moved(before_path, after_path, key, ui_path):
    """Focus must change, stay on a card or top-bar control and go the way of the key:
    LEFT/RIGHT stay in the row and go left/right of the card focused before; UP/DOWN
    between cards change row. DOWN may stay put only on the last row, which needs the
    home's end-of-rows marker (tv_rows_end) laid out below it, so a row that LazyColumn
    has not composed yet is not mistaken for "no row below"."""
    try:
        before = json.load(open(before_path))
        after = json.load(open(after_path))
    except (OSError, ValueError) as e:
        out({"ok": False, "why": f"bad input: {e}"}, ok=False)
    tag = after.get("tag") or ""
    btag = before.get("tag") or ""
    direction = key.rsplit("_", 1)[-1]
    if not tag.startswith(TAG_PREFIXES):
        out({"ok": False, "why": f"focus left the cards/top bar ({tag or 'nothing focused'})"}, ok=False)
    if after.get("key") != before.get("key"):
        cards = btag.startswith("tv_app_") and tag.startswith("tv_app_")
        if cards and direction in ("LEFT", "RIGHT"):
            if after.get("row") != before.get("row"):
                out({"ok": False, "why": f"{direction} moved to another row ({before.get('row')} -> {after.get('row')})"}, ok=False)
            root, _ = load(ui_path)
            old = [n for n in nodes(root) if rid(n) == btag and row_of(root, bounds(n)) is not None
                   and rid(row_of(root, bounds(n))) == after.get("row")]
            if old:
                ox, nx = bounds(old[0])[0], after["bounds"][0]
                if (direction == "RIGHT" and nx <= ox) or (direction == "LEFT" and nx >= ox):
                    out({"ok": False, "why": f"{direction} went the wrong way ({btag} x={ox} -> {tag} x={nx})"}, ok=False)
        if cards and direction in ("UP", "DOWN"):
            if after.get("row") == before.get("row"):
                out({"ok": False, "why": f"{direction} stayed in {after.get('row')}"}, ok=False)
            root, _ = load(ui_path)
            prev_row = [n for n in nodes(root) if rid(n) == before.get("row")]
            new_row = [n for n in nodes(root) if rid(n) == after.get("row")]
            if prev_row and new_row:
                py, ny = bounds(prev_row[0])[1], bounds(new_row[0])[1]
                if (direction == "DOWN" and ny <= py) or (direction == "UP" and ny >= py):
                    out({"ok": False, "why": f"{direction} went to a row on the wrong side"}, ok=False)
        if direction == "UP" and btag.startswith("tv_topbar_") and tag.startswith("tv_app_"):
            out({"ok": False, "why": "UP went from the top bar down to the cards"}, ok=False)
        if direction == "DOWN" and btag.startswith("tv_app_") and tag.startswith("tv_topbar_"):
            out({"ok": False, "why": "DOWN went from the cards up to the top bar"}, ok=False)
        out({"ok": True, "why": f"{btag} -> {tag}"})
    if direction == "DOWN" and tag.startswith("tv_app_"):
        root, _ = load(ui_path)
        b = after["bounds"]
        row = row_of(root, b)
        rb = bounds(row) if row is not None else tuple(b)
        ends = [bounds(n) for n in nodes(root) if rid(n) == "tv_rows_end" and area(bounds(n)) > 0]
        end_top = ends[0][1] if ends else None
        between = [rid(n) for n in nodes(root) if rid(n).startswith("tv_row_")
                   and bounds(n)[1] >= rb[3] and (end_top is None or bounds(n)[1] < end_top)]
        if end_top is not None and end_top >= rb[3] and not between:
            out({"ok": True, "why": f"stayed on {tag}: last row (end of rows marker below it)", "last_row": True})
        why = "rows below: " + ",".join(between) if between else "end of rows marker not on screen below it"
        out({"ok": False, "why": f"DOWN did not move from {tag} ({why})"}, ok=False)
    out({"ok": False, "why": f"focus did not move from {tag}"}, ok=False)


def cmd_firstcard(path):
    """HOME pressed on Home: focus must be on the first (leftmost) card of the top row."""
    root, parents = load(path)
    info = focused_info(root, parents)
    if info is None or not info["tag"].startswith("tv_app_"):
        out({"ok": False, "why": f"focus is on {info and info['tag'] or 'nothing'}"}, ok=False)
    rows = sorted((n for n in nodes(root) if rid(n).startswith("tv_row_")), key=lambda n: bounds(n)[1])
    if not rows:
        out({"ok": False, "why": "no tv_row_* on screen"}, ok=False)
    top = rows[0]
    # By geometry, not tree nesting: the card centre lies inside the row's bounds.
    cards = [n for n in nodes(root) if rid(n).startswith("tv_app_") and row_of(root, bounds(n)) is top]
    if not cards:
        out({"ok": False, "why": f"no card in {rid(top)}"}, ok=False)
    first = min(cards, key=lambda n: bounds(n)[0])
    ok = rid(first) == info["tag"]
    out({"ok": ok, "focused": info["tag"], "first": rid(first), "row": rid(top),
         "why": f"focus on {info['tag']}, first card of {rid(top)} is {rid(first)}"}, ok=ok)


def cmd_center(path, what):
    root, _ = load(path)
    for n in nodes(root):
        if rid(n) == what or what == (n.get("text") or "") or what == (n.get("content-desc") or ""):
            x1, y1, x2, y2 = bounds(n)
            print((x1 + x2) // 2, (y1 + y2) // 2)
            sys.exit(0)
    for n in nodes(root):
        if what in (n.get("text") or "") or what in (n.get("content-desc") or ""):
            x1, y1, x2, y2 = bounds(n)
            print((x1 + x2) // 2, (y1 + y2) // 2)
            sys.exit(0)
    sys.exit(1)


def cmd_text(path):
    root, _ = load(path)
    for n in nodes(root):
        for t in (n.get("text"), n.get("content-desc")):
            if t:
                print(t)


# In order of preference: the global resumed activity (R prints "ResumedActivity:" /
# "topResumedActivity="), a stack's mResumedActivity, then the window manager's focus.
RESUMED = [re.compile(r"(?m)^\s*(?:topResumedActivity|ResumedActivity)[:=]\s*\S*\{[^}]*?\s([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)"),
           re.compile(r"mResumedActivity[:=]\s*\S*\{[^}]*?\s([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)"),
           re.compile(r"(?:mFocusedApp|mCurrentFocus)[:=]\s*\S*\{[^}]*?\s([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)")]


def cmd_resumed(path):
    try:
        text = open(path, errors="replace").read()
    except OSError:
        sys.exit(2)
    m = next((m for rx in RESUMED for m in [rx.search(text)] if m), None)
    if not m:
        sys.exit(1)
    comp = m.group(1)
    pkg, act = comp.split("/", 1)
    if act.startswith("."):
        act = pkg + act
    print(f"{pkg}/{act}")


def parse_role_holders(text, role):
    """Holders of <role> in `dumpsys role` (Android 11: RoleUserState dumped through
    DualDumpOutputStream). A role entry looks like

        {
          name=android.app.role.HOME
          holders=com.example.home            (one holder)
        }
        {
          name=android.app.role.SMS
          holders=[                           (several holders)
            com.a
            com.b
          ]
        }

    and a role without holders has no holders line. Returns None if <role> is not listed
    (nothing to read), else the list of holders (possibly empty)."""
    lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    for i, line in enumerate(lines):
        if line != f"name={role}":
            continue
        holders = []
        j = i + 1
        while j < len(lines):
            l = lines[j]
            if l in ("}", "]") or l.startswith("name=") or l == "{":
                break
            if l == "holders=[":
                j += 1
                while j < len(lines) and lines[j] != "]":
                    if lines[j]:
                        holders.append(lines[j])
                    j += 1
            elif l.startswith("holders="):
                holders.append(l[len("holders="):])
            j += 1
        return holders
    return None


def cmd_roleholders(path, role):
    try:
        text = open(path, errors="replace").read()
    except OSError:
        sys.exit(2)
    holders = parse_role_holders(text, role)
    if holders is None:
        sys.exit(1)
    for h in holders:
        print(h)


MANIFEST_FILE = re.compile(r"experience-ui-11-[A-Za-z0-9_.-]+?\.json")
SOURCE_LOG = re.compile(r"ExperienceUpdater\s*:\s*manifest[:=]?\s+(\S+)")
# Written by Updater.check(): "result available build X (channel stable, installed N)"; N is
# ro.experience.build.number, "0" on a device that is not Experience UI.
RESULT_LOG = re.compile(r"ExperienceUpdater\s*:\s*result\s+(available|uptodate|notpublished|error)(?:\s+build\s+(\S+))?"
                        r"(?:.*?\binstalled\s+([^\s)]+))?")
# Texts that only the System updates page shows; they identify its container (the right pane
# of the TV two-pane layout; the Settings list on the left has none of them).
UPDATES_MARKERS = ("Installed", "Update source", "Update channel", "Update available", "Checking for updates…",
                   "Your system is up to date", "Couldn't check for updates", "Couldn’t check for updates",
                   "What's new", "Download size", "No build published yet")
DOWNLOAD_CONTROLS = ("Download", "Downloaded and verified", "Verifying checksum…")
NOT_EXPERIENCE = "Not running on Experience UI"


def updates_pane(root):
    """Bounds of the System updates page's container, or None when no page text is on screen.

    The scrollable node that holds one of UPDATES_MARKERS (the right pane when it scrolls);
    when the pane is not reported as scrollable (its content fits), the outermost node that
    holds the page texts but none of the Settings list's rows. Never a container identified
    by position alone: a fallback to "the rightmost scrollable" would take the Settings list
    whenever the pane does not scroll, and count focus on its rows as focus in the pane."""
    all_nodes = [n for n in nodes(root) if area(bounds(n)) > 0]
    marked = lambda n: any((m.get("text") or "") in UPDATES_MARKERS for m in n.iter("node"))
    for sc in all_nodes:
        if sc.get("scrollable") == "true" and marked(sc):
            return bounds(sc)
    markers = [n for n in all_nodes if (n.get("text") or "") in UPDATES_MARKERS]
    if not markers:
        return None
    # The Settings list: the scrollable nodes that hold no page text, and the rows (focusable
    # nodes) that end left of every page text. A container holding either is not the pane.
    lists = [bounds(n) for n in all_nodes if n.get("scrollable") == "true" and not marked(n)]
    page_left = min(bounds(n)[0] for n in markers)

    def overlaps(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    def holds_left_rows(n):
        return any(m.get("focusable") == "true" and 0 < bounds(m)[2] <= page_left for m in n.iter("node"))
    best = None
    for n in all_nodes:
        b = bounds(n)
        if not marked(n) or any(overlaps(b, l) for l in lists) or holds_left_rows(n):
            continue
        if best is None or area(b) > area(best):
            best = b
    return best


def pane_focus(root, parents):
    """{"in_pane", "key", "label"}: is D-pad focus on an element inside the updates pane?"""
    info = focused_info(root, parents)
    pane = updates_pane(root)
    res = {"in_pane": False, "key": info and info["key"], "label": info and info["label"],
           "pane": list(pane) if pane else None}
    if info is None or info["full_window"] or pane is None:
        return res
    b = info["bounds"]
    cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
    res["in_pane"] = pane[0] <= cx <= pane[2] and pane[1] <= cy <= pane[3]
    return res


def cmd_updfocus(path):
    root, parents = load(path)
    r = pane_focus(root, parents)
    out(r, ok=r["in_pane"])


def page_state(texts):
    screen = "\n".join(texts)
    if "Update available" in screen:
        return "available"
    if "up to date" in screen:
        return "uptodate"
    if "Couldn't check" in screen or "Couldn’t check" in screen:
        return "error"
    if "Checking for updates" in screen:
        return "checking"
    return "none"


def cmd_updates(ui_paths, logcat_path, http_status, manifest_path, expected):
    """Settings > System updates, graded from the uiautomator dumps of a TV user's walk
    through the page (<ui_paths>: one or more dumps; the D-pad walk of tv-runtime-smoke.sh
    enters the System updates pane and scrolls it). Only what was on screen counts:
    uiautomator dumps visible nodes only, so a result below the fold of every dump is not
    seen, as a user who does not scroll would not see it.

      pass  the source is <expected>, the live manifest (HTTP 200) parses with a published
            stable channel, D-pad focus reached the System updates pane, and the page shows
            "Update available" with a live manifest build number and a download control.
            On a device that is not Experience UI ("Not running on Experience UI", installed
            build 0) every published build is newer, so "up to date" fails there. "Up to
            date" naming the live build number passes only when the updater's logged result
            line names a non-zero installed build (on screen text alone it never passes: the
            "Not running on Experience UI" texts can be off screen).
      warn  the source is <expected> and the live manifest is 404 (not published yet),
            and the page reports exactly that
      fail  anything else (wrong source, page error, unparsable manifest, result not on
            screen, focus never in the pane, crash)
    """
    screens = []
    for path in ui_paths:
        root, parents = load(path)
        texts = [t for n in nodes(root) for t in (n.get("text"), n.get("content-desc")) if t]
        screens.append({"path": path, "texts": texts, "focus": pane_focus(root, parents),
                        "page": page_state(texts)})
    texts = [t for sc in screens for t in sc["texts"]]
    screen = "\n".join(texts)
    try:
        log = open(logcat_path, errors="replace").read()
    except OSError:
        log = ""
    sources = SOURCE_LOG.findall(log)
    source = sources[-1] if sources else None
    logged = RESULT_LOG.findall(log)
    shown = MANIFEST_FILE.findall(screen)
    source_file = source.rsplit("/", 1)[-1] if source else (shown[0] if shown else None)
    status_on = [i for i, sc in enumerate(screens) if sc["page"] in ("available", "uptodate", "error")]
    res = {"source": source, "source_file": source_file, "shown_files": sorted(set(shown)),
           "http_status": http_status, "page": page_state(texts), "screens": len(screens),
           "status_on_screens": status_on, "status_on_first_screen": bool(status_on) and status_on[0] == 0,
           "focus_in_pane": any(sc["focus"]["in_pane"] for sc in screens),
           "focus_walk": [sc["focus"]["label"] or sc["focus"]["key"] for sc in screens if sc["focus"]["in_pane"]][:12],
           "logged_result": (logged[-1][0] + (f" build {logged[-1][1]}" if logged[-1][1] else "")) if logged else None,
           "logged_installed": (logged[-1][2] or None) if logged else None}
    if source_file != expected:
        res.update(result="fail", why=f"update source is {source_file or 'not shown or logged'}, expected {expected}")
        out(res, ok=False)
    if not source:
        res["note"] = "source read from the screen (no ExperienceUpdater log line)"
    if http_status == "404":
        if res["page"] == "error" and ("no manifest published" in screen or "404" in screen):
            res.update(result="warn", why=f"{expected} not published yet (HTTP 404); the page reports it")
            out(res)
        res.update(result="fail", why=f"manifest is 404 but the page shows '{res['page']}'")
        out(res, ok=False)
    if http_status != "200":
        res.update(result="fail", why=f"live manifest HTTP {http_status}")
        out(res, ok=False)
    try:
        m = json.load(open(manifest_path))
        stable = m["channels"]["stable"]
        res["manifest"] = {"target": m.get("target"), "sdk": m.get("sdk"),
                           "build_number": stable.get("build_number"), "variant": stable.get("variant"),
                           "boot_tested": stable.get("boot_tested")}
        if not stable.get("build_number") or not stable.get("url"):
            raise KeyError("stable.build_number/url")
        published = {c.get("build_number") for c in m["channels"].values()
                     if isinstance(c, dict) and c.get("build_number") and c.get("url")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        res.update(result="fail", why=f"live manifest does not parse with a stable channel: {e}")
        out(res, ok=False)
    shown_builds = sorted(b for b in published if b in screen)
    res["shown_builds"] = shown_builds
    # "Up to date" passes only on proof of an installed Experience UI build: the updater's
    # result line names a non-zero installed build and the screen does not say "Not running
    # on Experience UI". Not seeing that text (it is in the Hub card and the Installed row,
    # either of which can be off screen) is no proof; the logged installed build is.
    installed = res["logged_installed"]
    installed_zero = NOT_EXPERIENCE in screen or installed in (None, "0")
    res["installed"] = ("0 (not Experience UI)" if NOT_EXPERIENCE in screen or installed == "0"
                        else f"Experience UI build {installed}" if installed else "unknown (no updater result line)")
    problems = []
    if res["page"] == "available" or (res["page"] == "uptodate" and not installed_zero):
        if not shown_builds:
            problems.append(f"no live manifest build number on screen (published: {', '.join(sorted(published))})")
        if res["page"] == "available" and not any(t in DOWNLOAD_CONTROLS or t.startswith("Downloading") for t in texts):
            problems.append("no download control on screen")
    elif res["page"] == "uptodate":
        if res["installed"].startswith("unknown"):
            problems.append("page says up to date, but no installed Experience UI build is logged (no "
                            f"'ExperienceUpdater: result ... installed N' line), so the live build "
                            f"{stable['build_number']} must be offered")
        else:
            problems.append("page says up to date, but this device is not Experience UI (installed build 0), "
                            f"so the live build {stable['build_number']} must be offered")
    else:
        err = next((t for t in texts if t.startswith("Couldn") or "manifest" in t.lower()), "")
        hint = ""
        if res["page"] in ("none", "checking") and res["logged_result"]:
            hint = f" (the updater logged '{res['logged_result']}': the result is not on any screen of the walk)"
        problems.append(f"page shows '{res['page']}' {err}".strip() + hint)
    if not res["focus_in_pane"]:
        problems.append("D-pad focus never reached the System updates pane")
    if problems:
        res.update(result="fail", why="; ".join(problems))
        out(res, ok=False)
    res.update(result="pass", why=f"manifest fetched and parsed ({res['page']}, build {', '.join(shown_builds)} on screen "
                                  f"{status_on[0] + 1 if status_on else '?'} of {len(screens)})")
    out(res)


def main(argv):
    cmds = {"focus": (cmd_focus, 1), "home": (cmd_home, 1), "menu": (cmd_menu, 1),
            "appfocus": (cmd_appfocus, 3), "firstcard": (cmd_firstcard, 1), "moved": (cmd_moved, 4), "center": (cmd_center, 2),
            "text": (cmd_text, 1), "resumed": (cmd_resumed, 1),
            "roleholders": (cmd_roleholders, 2), "updfocus": (cmd_updfocus, 1), "updates": (None, 5)}
    if len(argv) < 2 or argv[1] not in cmds:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    if argv[1] == "updates":
        # updates <logcat> <http-status> <manifest> <expected> <ui.xml> [<ui.xml> ...]
        if len(argv) < 7:
            print(__doc__, file=sys.stderr)
            sys.exit(2)
        cmd_updates(argv[6:], *argv[2:6])
        return
    fn, n = cmds[argv[1]]
    if len(argv) - 2 != n:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    fn(*argv[2:])


if __name__ == "__main__":
    main(sys.argv)
