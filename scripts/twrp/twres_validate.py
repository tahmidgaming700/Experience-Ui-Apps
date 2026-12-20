#!/usr/bin/env python3
"""Static checks of a TWRP theme (twres/) - there is no TWRP emulator, so this is what we can prove.

  twres_validate.py THEME [--base BASE] [--report REPORT.json]

THEME / BASE: a recovery image (boot header v0, gzip newc ramdisk) or a directory that
contains twres/ (or is one). With --base, the theme is also diffed against the original.

Checks (rules follow TeamWin android_bootable_recovery android-11, gui/pages.cpp,
gui/resources.cpp, gui/action.cpp, gui/animation.cpp):
  * every XML file parses; ui.xml includes resolve;
  * every object type inside pages/templates is one TWRP knows;
  * every page referenced by <action function="page"|"overlay"|"flash"> exists, also for
    %variable% targets (all values the theme ever "set"s for that variable are checked);
  * every action function (also %tw_action%-style indirections) is a real GUIAction;
  * every font/image/animation/style/template reference resolves; image files exist and are
    PNGs; animation frames are <filename>001.png.. contiguous (TWRP stops at the first gap) and
    the same size;
  * stock-style theme variables (stock_*, tw_stock_*) used anywhere are defined;
  * Internet Recovery theme (when it carries the "inetrec_frame" template): the home page and
    its inetrec_* pages lead to every promised TWRP page (Classic TWRP, restore, backup, wipe,
    advanced wipe, Format Data, mount, terminal, copy log, the reboot list and rebootcheck),
    restarts only go through TWRP's rebootcheck page, and every such page handles Back;
  * with --base: original pages/templates/styles/resources/variables are unchanged except the
    ones this skin deliberately changes (main2 replaced, its old content kept as twrp_main,
    action_page extended); every page reachable from the start pages in the base theme is
    still reachable.
Exit status 1 if any error.
"""
import gzip
import importlib.util
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))

OBJECT_TYPES = {"background", "object", "text", "image", "fill", "action", "console", "terminal", "button",
                "checkbox", "fileselector", "animation", "progressbar", "slider", "slidervalue", "listbox",
                "keyboard", "input", "partitionlist", "patternpassword", "textbox", "template"}
# GUIAction function table (gui/action.cpp, android-11)
ACTIONS = {"reboot", "home", "key", "page", "reload", "readBackup", "set", "clear", "mount", "unmount", "umount",
           "restoredefaultsettings", "copylog", "compute", "addsubtract", "setguitimezone", "overlay", "queuezip",
           "cancelzip", "queueclear", "sleep", "sleepcounter", "appenddatetobackupname", "generatebackupname",
           "checkpartitionlist", "getpartitiondetails", "screenshot", "setbrightness", "fileexists",
           "killterminal", "checkbackupname", "adbsideloadcancel", "fixsu", "startmtp", "stopmtp",
           "cancelbackup", "checkpartitionlifetimewrites", "mountsystemtoggle", "setlanguage", "checkforapp",
           "togglebacklight", "enableadb", "enablefastboot", "changeterminal", "unmapsuperdevices", "flash",
           "wipe", "refreshsizes", "nandroid", "fixcontexts", "fixpermissions", "dd", "partitionsd", "cmd",
           "terminalcommand", "reinjecttwrp", "decrypt", "adbsideload", "openrecoveryscript", "installsu",
           "decrypt_backup", "repair", "resize", "changefilesystem", "flashimage", "twcmd", "setbootslot",
           "installapp", "uninstalltwrpsystemapp", "repackimage", "reflashtwrp", "fixabrecoverybootloop",
           "applycustomtwrpfolder", "editfile", "mergesnapshots",
           # added by twrp/inetrec/patches/0003 and 0004 (Internet Recovery image only)
           "exportvar", "importvar", "runapp"}
# Pages TWRP's C++ code opens directly (twrp.cpp, gui/gui.cpp, openrecoveryscript.cpp, action.cpp)
CODE_PAGES = {"main", "decrypt", "fastboot", "system_readonly", "action_page", "singleaction_page",
              "terminalcommand", "lock"}
# Values the C++ code sets for page-holding variables
CODE_SET = {"tw_back": {"main"}, "tw_clear_destination": {"main2"}}
# Deliberate changes made by scripts/twrp/stock_style.py
DELIBERATE_CHANGED = {"main2", "action_page"}
IMAGE_ATTRS = {("image", "resource"), ("icon", "selected"), ("icon", "unselected"), ("icon", "folder"),
               ("icon", "file"), ("resource", "empty"), ("resource", "full"), ("resource", "base"),
               ("resource", "used"), ("resource", "touch"), ("resource", "handle"), ("keylabel", "resource"),
               ("image", "checked"), ("image", "unchecked"), ("background", "resource"), ("header", "icon")}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_twres(src):
    """-> {relative path under twres/: bytes}"""
    if os.path.isdir(src):
        root = os.path.join(src, "twres") if os.path.isdir(os.path.join(src, "twres")) else src
        out = {}
        for d, _dirs, files in os.walk(root):
            for f in files:
                p = os.path.join(d, f)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, root).replace(os.sep, "/")] = fh.read()
        return out
    ss = _load("stock_style")
    _o, _h, _rd, entries = ss.read_image(src)
    return {e[1].decode()[6:]: e[2] for e in entries
            if e[1].startswith(b"twres/") and (e[0][1] & 0o170000) == 0o100000}


def png_size(b):
    if b[:8] != b"\x89PNG\r\n\x1a\n" or b[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", b[16:24])


class Theme:
    def __init__(self, files):
        self.files = files
        self.errors, self.notes = [], []
        self.docs = {}
        for name in ("ui.xml", "splash.xml"):
            self.docs[name] = self._parse(name)
        ui = self.docs["ui.xml"]
        if ui is not None:
            for x in ui.iter("xmlfile"):
                self.docs[x.get("name")] = self._parse(x.get("name"))
        self.pages, self.templates, self.styles = {}, {}, {}
        self.fonts, self.images, self.anims, self.variables = {}, {}, {}, {}
        for fname, doc in self.docs.items():
            if doc is None:
                continue
            scope = "splash" if fname == "splash.xml" else "main"
            for p in doc.iter("page"):
                self.pages.setdefault(scope, {})[p.get("name")] = p
            for t in doc.iter("template"):
                if t.get("name") and self._parent_is(doc, t, "templates"):
                    self.templates[t.get("name")] = t
            for s in doc.iter("style"):
                self.styles[s.get("name")] = s
            for r in doc.iter("resources"):
                for c in r:
                    d = {"font": self.fonts, "image": self.images, "animation": self.anims}.get(c.tag)
                    if d is not None:
                        d.setdefault(scope, {})[c.get("name")] = c
            for v in doc.iter("variable"):
                self.variables.setdefault(scope, {})[v.get("name")] = v.get("value")

    @staticmethod
    def _parent_is(doc, node, tag):
        for par in doc.iter(tag):
            if node in list(par):
                return True
        return False

    def _parse(self, name):
        if name not in self.files:
            self.errors.append(f"missing theme file {name}")
            return None
        try:
            root = ET.fromstring(self.files[name])
            self.notes.append(f"parsed {name}")
            return root
        except ET.ParseError as e:
            self.errors.append(f"{name}: XML parse error: {e}")
            return None


def set_values(theme):
    """var -> set of literal values assigned via <action function="set">var=value</action>."""
    vals = {k: set(v) for k, v in CODE_SET.items()}
    for doc in theme.docs.values():
        if doc is None:
            continue
        for a in doc.iter("action"):
            if a.get("function") == "set" and a.text and "=" in a.text:
                k, v = a.text.split("=", 1)
                vals.setdefault(k.strip(), set()).add(v.strip())
    return vals


def page_targets(node, vals):
    """All page names an element tree can switch to (page/overlay/flash actions)."""
    out = set()
    for a in node.iter("action"):
        f, arg = a.get("function"), (a.text or "").strip()
        if f not in ("page", "overlay", "flash") or not arg:
            continue
        m = re.fullmatch(r"%([A-Za-z0-9_.]+)%", arg)
        if m:
            out |= {v for v in vals.get(m.group(1), set()) if v and "%" not in v}
        elif "%" not in arg:
            out.add(arg)
    return out


def expand(node, theme, depth=0):
    """Page/template node -> list of nodes including expanded templates (for reachability)."""
    nodes = [node]
    if depth > 10:
        return nodes
    for t in node.iter("template"):
        if t is not node and t.get("name") in theme.templates:
            nodes += expand(theme.templates[t.get("name")], theme, depth + 1)
    return nodes


def reachable(theme, vals):
    pages = theme.pages.get("main", {})
    seen, todo = set(), [p for p in CODE_PAGES if p in pages]
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for n in expand(pages[p], theme):
            for t in page_targets(n, vals):
                if t in pages and t not in seen:
                    todo.append(t)
    return seen


def check(theme):
    E, N = theme.errors, theme.notes
    vals = set_values(theme)
    main_pages = theme.pages.get("main", {})
    # object types
    for scope, pages in theme.pages.items():
        for name, p in pages.items():
            for c in p:
                if c.tag not in OBJECT_TYPES:
                    E.append(f"page {name}: unknown object type <{c.tag}>")
    for name, t in theme.templates.items():
        for c in t:
            if c.tag not in OBJECT_TYPES:
                E.append(f"template {name}: unknown object type <{c.tag}>")
    # actions + page targets
    for fname, doc in theme.docs.items():
        if doc is None:
            continue
        scope = "splash" if fname == "splash.xml" else "main"
        pages = theme.pages.get(scope, {})
        for a in doc.iter("action"):
            f = a.get("function")
            if f is None:
                continue
            m = re.fullmatch(r"%([A-Za-z0-9_.]+)%", f)
            funcs = {v for v in vals.get(m.group(1), set()) if v} if m else {f}
            for fn in funcs:
                if fn not in ACTIONS:
                    E.append(f"{fname}: unknown action function {fn!r}" + (f" (via {f})" if m else ""))
            arg = (a.text or "").strip()
            if f in ("page", "overlay", "flash") and arg:
                mm = re.fullmatch(r"%([A-Za-z0-9_.]+)%", arg)
                if mm:
                    cands = {v for v in vals.get(mm.group(1), set()) if v and "%" not in v}
                    if not cands:
                        E.append(f"{fname}: {f} target {arg} has no known value")
                    for v in cands:
                        if v not in pages:
                            E.append(f"{fname}: {f} target {arg} can be {v!r}, which is not a page")
                elif "%" not in arg and arg not in pages:
                    E.append(f"{fname}: {f} target page {arg!r} does not exist")
    # resources: fonts / images / animations
    for scope in ("main", "splash"):
        for name, r in theme.fonts.get(scope, {}).items():
            if "fonts/" + r.get("filename", "") not in theme.files:
                E.append(f"font {name}: fonts/{r.get('filename')} missing")
        for name, r in theme.images.get(scope, {}).items():
            fn = r.get("filename", "")
            fn = fn if "." in fn else fn + ".png"
            b = theme.files.get("images/" + fn)
            if b is None:
                E.append(f"image {name}: images/{fn} missing")
            elif fn.endswith(".png") and png_size(b) is None:
                E.append(f"image {name}: images/{fn} is not a PNG")
        for name, r in theme.anims.get(scope, {}).items():
            base, n, sizes = r.get("filename", ""), 0, set()
            while ("images/%s%03d.png" % (base, n + 1)) in theme.files:
                sizes.add(png_size(theme.files["images/%s%03d.png" % (base, n + 1)]))
                n += 1
            extra = sorted(k for k in theme.files if re.fullmatch(r"images/%s(\d+)\.png" % re.escape(base), k)
                           and int(re.search(r"(\d+)\.png$", k).group(1)) > n)
            if n == 0:
                E.append(f"animation {name}: no frames images/{base}001.png..")
            if extra:
                E.append(f"animation {name}: frames after a gap are ignored by TWRP: {extra[:3]}")
            if None in sizes or len(sizes) > 1:
                E.append(f"animation {name}: frames are not all PNGs of one size ({sizes})")
            if n:
                N.append(f"animation {name}: {n} frames {base}001..{base}{n:03d}.png, size {sorted(sizes)[0]}")
    # references
    for fname, doc in theme.docs.items():
        if doc is None:
            continue
        scope = "splash" if fname == "splash.xml" else "main"
        fonts, images, anims = (theme.fonts.get(scope, {}), theme.images.get(scope, {}), theme.anims.get(scope, {}))
        parent = {c: p for p in doc.iter() for c in p}
        for el in doc.iter():
            if el.tag == "font" and el.get("resource") and el.get("resource") not in fonts:
                E.append(f"{fname}: font {el.get('resource')!r} not defined")
            for tag, attr in IMAGE_ATTRS:
                if el.tag == tag and el.get(attr) and not (tag == "image" and attr == "resource" and el.get(attr) == ""):
                    if el.get(attr) not in images and not el.get(attr).startswith("%"):
                        E.append(f"{fname}: <{tag} {attr}={el.get(attr)!r}> image not defined")
            if el.tag == "resource" and el.get("name"):
                ptag = parent.get(el).tag if el in parent else ""
                if ptag == "animation" and el.get("name") not in anims:
                    E.append(f"{fname}: animation resource {el.get('name')!r} not defined")
            if el.get("style") and el.get("style") not in theme.styles:
                E.append(f"{fname}: style {el.get('style')!r} not defined")
            if el.tag == "template" and el in parent and parent[el].tag != "templates":
                if el.get("name") not in theme.templates:
                    E.append(f"{fname}: template {el.get('name')!r} not defined")
    # stock-style variables must be defined
    defined = set(theme.variables.get("main", {}))
    used = set()
    for fname in theme.docs:
        if fname == "splash.xml":
            continue
        used |= set(re.findall(r"%((?:tw_)?stock_[A-Za-z0-9_]+)%", theme.files.get(fname, b"").decode("utf-8", "replace")))
    for v in sorted(used - defined):
        E.append(f"variable %{v}% used but not defined in <variables>")
    stock_contract(theme)
    inetrec_contract(theme, vals)
    N.append(f"{len(main_pages)} pages, {len(theme.templates)} templates, {len(theme.styles)} styles, "
             f"{sum(len(v) for v in theme.images.values())} images, {sum(len(v) for v in theme.anims.values())} "
             f"animations, {sum(len(v) for v in theme.fonts.values())} fonts")
    return vals


MAIN_ROWS = ["Reboot system now", "Apply update from SD card", "Apply update from ADB", "Factory data reset",
             "Advanced options"]
ADVANCED_ROWS = ["Install (TWRP)", "Wipe", "Backup", "Restore", "Mount", "File manager", "Terminal", "Settings",
                 "Advanced (TWRP)", "View recovery logs", "Reboot to bootloader (fastboot)", "Reboot recovery",
                 "Power off", "About"]


# Pages the Internet Recovery home (main2 and its inetrec_* pages) must lead to directly.
INETREC_PROMISED = {"twrp_main", "restore", "backup", "wipe", "advancedwipe", "formatdata", "mount",
                    "terminalcommand", "copylog", "reboot", "rebootcheck", "inetrec_kernel", "inetrec_step",
                    "inetrec_builds", "inetrec_wifi_list", "inetrec_confirm_erase", "inetrec_install",
                    "inetrec_web", "inetrec_videos", "inetrec_help"}


def inetrec_contract(theme, vals):
    """Behaviour promised by the Internet Recovery "Recovery Utilities" pages (inetrec.xml)."""
    E, N = theme.errors, theme.notes
    if "inetrec_frame" not in theme.templates:
        return
    pages = theme.pages.get("main", {})
    own = {n for n in pages if n == "main2" or n.startswith("inetrec_")}
    seen, todo, direct = set(), ["main2"], set()
    while todo:
        p = todo.pop()
        if p in seen or p not in pages:
            continue
        seen.add(p)
        for n in expand(pages[p], theme):
            for t in page_targets(n, vals):
                direct.add(t)
                if t in own:
                    todo.append(t)
    missing = sorted(INETREC_PROMISED - direct)
    if missing:
        E.append(f"Internet Recovery: the home page does not lead to {missing}")
    else:
        N.append(f"Internet Recovery: home leads to {len(INETREC_PROMISED)} promised pages "
                 f"({', '.join(sorted(INETREC_PROMISED))})")
    for name in sorted(own):
        p = pages[name]
        if any(a.get("function") == "reboot" for a in p.iter("action")):
            E.append(f"{name}: restarts directly; use TWRP's rebootcheck page")
        if any(a.get("function") in ("wipe", "flash") and name not in INETREC_THREADED_PAGES for a in p.iter("action")):
            E.append(f"{name}: starts a wipe or flash outside the step/install pages")
        if any(a.get("function") == "runapp" and name not in INETREC_APP_PAGES for a in p.iter("action")):
            E.append(f"{name}: starts a Recovery App outside the Web browser, Videos and Help topic pages")
        has_back = any(t.get("key") == "back" for n in expand(p, theme) for t in n.iter("touch"))
        if not has_back and name not in INETREC_BUSY_PAGES:
            E.append(f"{name}: no Back key action")
    reached = sorted(own - seen)
    if reached:
        E.append(f"Internet Recovery pages not reachable from the home page: {reached}")
    N.append(f"Internet Recovery: {len(own)} pages, all reachable from the home page, restarts via rebootcheck")


# Internet Recovery pages that may hold a threaded wipe/flash (see inetrec.xml threading rule).
INETREC_THREADED_PAGES = {"inetrec_step", "inetrec_downloaded", "inetrec_install"}
# Pages shown while TWRP is busy (step console, install, Format Data): no Back while they run.
INETREC_BUSY_PAGES = {"inetrec_run", "inetrec_installing", "inetrec_formatting"}
# Pages that may start a Recovery App with runapp (patches/0004).
INETREC_APP_PAGES = {"inetrec_web", "inetrec_web_go", "inetrec_videos", "inetrec_help_topic"}


def stock_contract(theme):
    """The behaviour promised for the stock-style skin (only when the theme carries it)."""
    E, N = theme.errors, theme.notes
    pages = theme.pages.get("main", {})
    if "stock_header" not in theme.templates:
        return
    def rows(p):
        return [li.get("name") for lb in pages[p].iter("listbox") for li in lb.iter("listitem")] if p in pages else []
    if rows("main2") != MAIN_ROWS:
        E.append(f"main2 rows are {rows('main2')}, expected {MAIN_ROWS}")
    else:
        N.append("main list rows: " + " | ".join(MAIN_ROWS))
    missing = [r for r in ADVANCED_ROWS if r not in rows("stock_advanced")]
    if missing:
        E.append(f"stock_advanced lacks {missing}")
    else:
        N.append(f"Advanced options rows: {len(rows('stock_advanced'))} ({', '.join(rows('stock_advanced'))})")
    adv = pages.get("stock_advanced")
    boot = [a for a in (adv.iter("action") if adv is not None else []) if a.text == "tw_reboot_param=bootloader"]
    if not boot:
        E.append("Advanced options: no reboot to bootloader (fastboot) row")
    for name, p in pages.items():
        if not (name.startswith("stock_") or name == "main2"):
            continue
        for a in p.iter("action"):
            if a.get("function") == "wipe" and (a.text or "").strip() in ("data", "/data", "factory"):
                E.append(f"{name}: uses TWRP 'wipe data' (refused on encrypted FBE by patches/0002); use DATAMEDIA")
        for im in p.iter("image"):
            if im.get("resource") in ("logo", "splashlogo"):
                E.append(f"{name}: shows the Experience logo")
    reset = pages.get("stock_reset_run")
    args = [(a.get("function"), (a.text or "").strip()) for a in (reset.iter("action") if reset is not None else [])]
    if ("wipe", "DATAMEDIA") not in args or ("wipe", "/cache") not in args:
        E.append("Factory data reset does not run Format Data (wipe DATAMEDIA) + wipe /cache")
    else:
        N.append("Factory data reset = TWRP Format Data (wipe DATAMEDIA) then wipe /cache")
    ap = pages.get("action_page")
    ors_anim = [a for a in (ap.iter("animation") if ap is not None else [])
                if any(r.get("name") == "stock_dots" for r in a.iter("resource"))
                and any(c.get("var1") == "tw_action" and c.get("var2") == "openrecoveryscript" for c in a.iter("condition"))]
    if not ors_anim:
        E.append("action_page has no dots animation for OpenRecoveryScript runs")
    else:
        N.append("action_page: dots animation drawn while tw_action == openrecoveryscript")
    for pn in ("stock_install_run", "stock_sideload", "stock_reset_run"):
        if pn in pages and not any(r.get("name") == "stock_dots" for r in pages[pn].iter("resource")):
            E.append(f"{pn}: no dots animation")
    confirm_rows_clear_of_openers(theme, pages)
    sp = theme.pages.get("splash", {}).get("splash")
    if sp is not None and list(sp.iter("image")):
        E.append("splash still draws images (expected plain black)")


# Destructive confirmation rows and the pages that open them. TWRP picks a list row when the
# finger lifts and has no debounce across a page change, so a "Yes" row must not lie under any
# touch row of the opening page (a double tap would confirm by itself).
CONFIRM_OPENERS = {"stock_reset_confirm": ("main2",), "stock_sdcard_confirm": ("stock_sdcard",)}


def confirm_rows_clear_of_openers(theme, pages):
    E, N = theme.errors, theme.notes
    var = theme.variables.get("main", {})

    def num(v):
        v = (v or "").strip()
        m = re.fullmatch(r"%([A-Za-z0-9_]+)%", v)
        if m:
            v = var.get(m.group(1), "")
        return int(v) if re.fullmatch(r"\d+", v or "") else None

    for confirm, openers in CONFIRM_OPENERS.items():
        if confirm not in pages:
            continue
        yes_top = []
        for lb in pages[confirm].iter("listbox"):
            if any((li.get("name") or "").startswith("Yes") for li in lb.iter("listitem")):
                pl = lb.find("placement")
                yes_top.append(num(pl.get("y")) if pl is not None else None)
        if not yes_top or None in yes_top:
            E.append(f"{confirm}: no 'Yes' row with a numeric position")
            continue
        bottom = 0
        for op in openers:
            if op not in pages:
                E.append(f"{confirm}: opening page {op} missing")
                continue
            for el in pages[op].iter():
                if el.tag in ("listbox", "fileselector", "button", "slider"):
                    pl = el.find("placement")
                    y, h = (num(pl.get("y")), num(pl.get("h"))) if pl is not None else (None, None)
                    if y is None or h is None:
                        E.append(f"{confirm}: cannot place <{el.tag}> of {op}")
                        continue
                    bottom = max(bottom, y + h)
        if min(yes_top) < bottom:
            E.append(f"{confirm}: 'Yes' row at y {min(yes_top)} lies under a touch area of "
                     f"{'/'.join(openers)} (ends at y {bottom}); a double tap would confirm")
        else:
            N.append(f"{confirm}: 'Yes' row at y {min(yes_top)}, below every touch area of "
                     f"{'/'.join(openers)} (ends at y {bottom})")


def canon(el):
    el = ET.fromstring(ET.tostring(el))
    for e in el.iter():
        e.text = (e.text or "").strip() or None
        e.tail = None
    return ET.tostring(el, encoding="unicode")


def diff(base, new):
    E, N = new.errors, new.notes
    rep = {}
    bp, np_ = base.pages.get("main", {}), new.pages.get("main", {})
    removed = sorted(set(bp) - set(np_))
    changed = sorted(p for p in set(bp) & set(np_) if canon(bp[p]) != canon(np_[p]))
    added = sorted(set(np_) - set(bp))
    rep.update(pages_removed=removed, pages_changed=changed, pages_added=added)
    for p in removed:
        E.append(f"original page {p} removed")
    for p in changed:
        (N if p in DELIBERATE_CHANGED else E).append(
            f"original page {p} changed" + (" (deliberate)" if p in DELIBERATE_CHANGED else " (NOT expected)"))
    if "main2" in bp:
        if "twrp_main" not in np_:
            E.append("original main2 not kept as twrp_main")
        else:
            a = canon(bp["main2"]).replace('name="main2"', 'name="twrp_main"', 1)
            if a != canon(np_["twrp_main"]):
                E.append("twrp_main is not identical to the original main2")
            else:
                N.append("twrp_main is identical to the original main2 (renamed only)")
    for p in added:
        # stock_*: stock-style skin; inetrec_*: Internet Recovery (scripts/inetrec/pack_inetrec.py)
        if not (p.startswith(("stock_", "inetrec_")) or p in ("twrp_main", "main2")):
            E.append(f"unexpected new page {p}")
    if "action_page" in changed:
        old = [canon(c) for c in bp["action_page"]]
        newc = [canon(c) for c in np_["action_page"]]
        kept = [c for c in old if c in newc]
        rep["action_page"] = dict(original_objects=len(old), kept_verbatim=len(kept),
                                  replaced=[c[:160] for c in old if c not in newc],
                                  added_objects=len([c for c in newc if c not in old]))
        if len(old) - len(kept) > 1:
            E.append(f"action_page: {len(old) - len(kept)} original objects changed (only the completion action may)")
    for kind in ("templates", "styles"):
        b, n = getattr(base, kind), getattr(new, kind)
        for name in b:
            if name not in n:
                E.append(f"original {kind[:-1]} {name} removed")
            elif canon(b[name]) != canon(n[name]):
                E.append(f"original {kind[:-1]} {name} changed")
        rep[kind + "_added"] = sorted(set(n) - set(b))
    for kind in ("fonts", "images", "anims"):
        b, n = getattr(base, kind).get("main", {}), getattr(new, kind).get("main", {})
        for name in b:
            if name not in n or canon(b[name]) != canon(n[name]):
                E.append(f"original {kind} resource {name} removed or changed")
        rep[kind + "_added"] = sorted(set(n) - set(b))
    bv, nv = base.variables.get("main", {}), new.variables.get("main", {})
    for k, v in bv.items():
        if nv.get(k) != v:
            E.append(f"original variable {k} changed ({v!r} -> {nv.get(k)!r})")
    rep["variables_added"] = sorted(set(nv) - set(bv))
    for f, b in base.files.items():
        if f not in new.files:
            E.append(f"file {f} removed")
        elif new.files[f] != b and f not in ("ui.xml", "portrait.xml", "splash.xml"):
            E.append(f"file {f} changed")
    rep["files_added"] = sorted(set(new.files) - set(base.files))
    rb, rn = reachable(base, set_values(base)), reachable(new, set_values(new))
    lost = sorted(rb - rn)
    for p in lost:
        E.append(f"page {p} was reachable in the original theme but is not any more")
    rep["reachable_original"], rep["reachable_new"] = len(rb), len(rn)
    rep["unreachable_in_both"] = sorted(set(bp) - rb)
    N.append(f"reachability: {len(rb)} pages reachable originally, {len(rn)} now, none lost" if not lost
             else f"reachability: {len(lost)} pages lost")
    return rep


def run(theme_src, base_src=None):
    new = Theme(load_twres(theme_src))
    check(new)
    rep = {}
    if base_src:
        base = Theme(load_twres(base_src))
        check(base)
        pre = set(base.errors)
        if pre:
            # upstream TWRP theme issues (e.g. HTC Dumlock actions that android-11 no longer has)
            new.notes += [f"pre-existing in the original theme, not introduced here: {e}" for e in sorted(pre)]
            new.errors = [e for e in new.errors if e not in pre]
        rep = diff(base, new)
    return new, rep


def main(argv):
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    base = argv[argv.index("--base") + 1] if "--base" in argv else None
    report = argv[argv.index("--report") + 1] if "--report" in argv else None
    theme, rep = run(argv[0], base)
    out = dict(theme=os.path.basename(argv[0]), base=os.path.basename(base) if base else None,
               errors=theme.errors, notes=theme.notes, diff=rep)
    if report:
        with open(report, "w") as f:
            json.dump(out, f, indent=2)
    for n in theme.notes:
        print("ok: " + n)
    if rep:
        print(f"diff: pages changed {rep['pages_changed']}, added {len(rep['pages_added'])} "
              f"({', '.join(rep['pages_added'])}), removed {rep['pages_removed']}")
    for e in theme.errors:
        print("FAIL: " + e)
    print(f"{len(theme.errors)} errors")
    sys.exit(1 if theme.errors else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
