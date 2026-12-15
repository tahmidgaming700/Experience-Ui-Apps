#!/usr/bin/env python3
"""Stock-Android-style skin for the released ExperienceTWRP (JKM-LX2) recovery image.

  stock_style.py build IN.img OUT.img [--report REPORT.json] [--twres-out DIR]
  stock_style.py frames OUT_DIR          write only the animation frames (for previews)

What it does (theme only; standard library only, no Pillow needed):
  * rewrites twres/ui.xml, twres/portrait.xml and twres/splash.xml in the ramdisk and ADDS new
    PNG files under twres/images/ (stock_dots001..NNN.png animation frames, a thin progress
    bar, a transparent list indent); every other ramdisk entry keeps its name, mode, owner,
    mtime and bytes (binaries, init, sepolicy, fstab, licences are never touched);
  * the boot header is reused (bootimg_v0.py recomputes only ramdisk_size and the id).

Theme changes (TWRP GUI semantics: TeamWin android_bootable_recovery android-11, gui/):
  * TWRP's home page "main2" becomes an AOSP-recovery-style list (Reboot system now, Apply
    update from SD card, Apply update from ADB, Factory data reset, Advanced options). Every
    page that sent the user "home" (key home -> main -> clear_vars -> main2) now lands there.
  * The original "main2" is kept byte-for-byte as page "twrp_main" (Advanced options > Classic
    TWRP menu); all other original TWRP pages are unchanged and reachable from Advanced options.
  * "action_page" (the page TWRP uses for OpenRecoveryScript, i.e. installs started from
    Experience Settings and scripted Format Data) gets a full-screen overlay, drawn only while
    tw_action == openrecoveryscript: four dots in Google-style colours orbiting and pulsing,
    "Installing system update..." / "Erasing..." and a thin progress bar. Its completion action
    is split so a finished/failed script returns to the new main list (the TWRP default for a
    script that did not reboot is the home page anyway).
  * splash.xml: plain black splash with a one-line text (no logo).
"""
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

# The release image this was written and validated against (twrp-jkm-lx2 /
# ExperienceTWRP-jkm-lx2.img). Other builds of the same TWRP theme are accepted as long as
# every anchor below is found; a different input only produces a warning.
KNOWN_INPUT_SHA256 = "d5784d562e001e79dd484a0a3d5f783d1ecbdd940d2eb0839fd2e38538d7967b"
# recovery_ramdisk partition size on JKM-LX1/LX2/LX3 (EMUI 9.1 GPT, ptable.img of the official
# JKM-LGRP2-OVS 9.1.0.373 package; same number as in ExperienceTWRP-jkm-lx2-checks.json).
RECOVERY_RAMDISK_BYTES = 33554432

FRAMES = 48                 # animation frames (looped; TWRP plays at most ~15 frames/s)
FRAME_SIZE = 360            # px, square, opaque black background
THEME_FILES = ("twres/ui.xml", "twres/portrait.xml", "twres/splash.xml")

# AOSP recovery colours (bootable/recovery screen_ui.cpp SetColor): INFO, HEADER, MENU /
# MENU_SEL_BG, MENU_SEL_FG, LOG. Dot colours: Google-style blue, red, yellow, green.
AOSP = dict(bg="#000000", info="#F9C200", header="#F70006", menu="#006A9D",
            menu_sel_bg="#006A9D", menu_sel_fg="#FFFFFF", log="#C4C4C4", text="#FFFFFF")
DOTS = [(0x42, 0x85, 0xF4), (0xEA, 0x43, 0x35), (0xFB, 0xBC, 0x05), (0x34, 0xA8, 0x53)]
PROGRESS = dict(w=600, h=8, empty=(0x3C, 0x40, 0x43), fill=(0x42, 0x85, 0xF4))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bootimg = _load("bootimg_v0")


def die(msg):
    raise SystemExit("error: " + msg)


# ------------------------------------------------------------------ cpio (newc)

def parse_cpio(data):
    """-> list of [fields(13 ints), name(bytes), body(bytes)] in archive order (incl. trailer)."""
    out, p = [], 0
    while True:
        h = data[p:p + 110]
        if h[:6] != b"070701":
            die(f"unsupported cpio entry at {p}: {h[:6]!r}")
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        nsize, fsize = f[11], f[6]
        name = data[p + 110:p + 110 + nsize - 1]
        p = (p + 110 + nsize + 3) & ~3
        body = data[p:p + fsize]
        p = (p + fsize + 3) & ~3
        out.append([f, name, body])
        if name == b"TRAILER!!!":
            return out


def write_cpio(entries):
    b = io.BytesIO()
    for f, name, body in entries:
        f = list(f)
        f[6] = len(body)
        f[11] = len(name) + 1
        b.write(b"070701" + b"".join(b"%08X" % v for v in f) + name + b"\0")
        b.write(b"\0" * ((4 - b.tell() % 4) % 4))
        b.write(body)
        b.write(b"\0" * ((4 - b.tell() % 4) % 4))
    return b.getvalue()


def add_files(entries, files, after_prefix=b"twres/images/"):
    """Insert new regular files (name -> bytes) after the last entry starting with after_prefix.

    New entries copy mode/owner/mtime from an existing twres file (0644 root:root), get fresh
    inode numbers above every existing one and nlink 1. Existing names are refused."""
    names = {e[1] for e in entries}
    tmpl = next((e[0] for e in entries if e[1] == b"twres/ui.xml"), None)
    if tmpl is None:
        die("no twres/ui.xml entry to copy file metadata from")
    if (tmpl[1] & 0o170000) != 0o100000:
        die("twres/ui.xml is not a regular file")
    ino = max(e[0][0] for e in entries)
    pos = max(i for i, e in enumerate(entries) if e[1].startswith(after_prefix)) + 1
    new = []
    for name, body in sorted(files.items()):
        bname = name.encode()
        if bname in names:
            die(f"refusing to add {name}: already in the ramdisk")
        ino += 1
        f = list(tmpl)
        f[0], f[1], f[4] = ino, 0o100644, 1
        new.append([f, bname, body])
    entries[pos:pos] = new
    trailer = entries[-1]
    if trailer[1] != b"TRAILER!!!":
        die("cpio trailer missing")
    return entries


# ------------------------------------------------------------------ PNG (stdlib)

def png(width, height, rows, alpha=False):
    """rows: list of bytes objects (RGB or RGBA, width*3|4 each) -> PNG bytes (deterministic)."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ct = 6 if alpha else 2
    raw = b"".join(b"\0" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, ct, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return struct.unpack(">II", data[16:24])


def solid_png(w, h, rgb):
    row = bytes(rgb) * w
    return png(w, h, [row] * h)


def dots_frame(i, n=FRAMES, size=FRAME_SIZE):
    """One frame of the 'Installing system update' animation: four dots (blue, red, yellow,
    green clockwise from the top) orbiting the centre while the ring breathes and each dot
    pulses with a quarter-cycle phase shift. Periodic in i, so the loop is seamless.
    Drawn analytically with distance-based anti-aliasing on an opaque black square."""
    t = i / n
    c = (size - 1) / 2.0
    rot = 2 * math.pi * t - 0.18 * math.sin(4 * math.pi * t)     # slight ease, still periodic
    ring = 78 + 22 * math.cos(4 * math.pi * t)                       # 56..100 px
    buf = bytearray(size * size * 3)
    for k, col in enumerate(DOTS):
        a = rot - math.pi / 2 + k * math.pi / 2
        cx, cy = c + ring * math.cos(a), c + ring * math.sin(a)
        r = 24 + 5 * math.sin(4 * math.pi * t + k * math.pi / 2)       # 19..29 px
        x0, x1 = max(0, int(cx - r - 2)), min(size - 1, int(cx + r + 2))
        y0, y1 = max(0, int(cy - r - 2)), min(size - 1, int(cy + r + 2))
        for y in range(y0, y1 + 1):
            dy = y - cy
            base = y * size * 3
            for x in range(x0, x1 + 1):
                cov = r + 0.5 - math.hypot(x - cx, dy)
                if cov <= 0:
                    continue
                cov = 1.0 if cov >= 1 else cov
                o = base + x * 3
                for ch in range(3):
                    v = buf[o + ch] + int(col[ch] * cov + 0.5)
                    buf[o + ch] = 255 if v > 255 else v
    rows = [bytes(buf[y * size * 3:(y + 1) * size * 3]) for y in range(size)]
    return png(size, size, rows)


def asset_files():
    """twres/images/... -> PNG bytes for every file this skin adds."""
    files = {f"twres/images/stock_dots{i + 1:03d}.png": dots_frame(i) for i in range(FRAMES)}
    files["twres/images/stock_progress_empty.png"] = solid_png(PROGRESS["w"], PROGRESS["h"], PROGRESS["empty"])
    files["twres/images/stock_progress_fill.png"] = solid_png(PROGRESS["w"], PROGRESS["h"], PROGRESS["fill"])
    # transparent 36x1 "icon": TWRP lists draw text right of the icon column, so this gives the
    # AOSP left indent while the highlight bar still spans the full width.
    files["twres/images/stock_pad.png"] = png(36, 1, [b"\0\0\0\0" * 36], alpha=True)
    return files


# ------------------------------------------------------------------ theme XML

def esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


UI_RESOURCES = """
		<!-- stock-style skin (scripts/twrp/stock_style.py) -->
		<font name="stock_info" filename="RobotoCondensed-Regular.ttf" size="40"/>
		<font name="stock_menu" filename="RobotoCondensed-Regular.ttf" size="46"/>
		<font name="stock_busy" filename="RobotoCondensed-Regular.ttf" size="46"/>
		<font name="stock_log" filename="DroidSansMono.ttf" size="26"/>
		<image name="stock_pad" filename="stock_pad" retainaspect="1"/>
		<image name="stock_progress_empty" filename="stock_progress_empty" retainaspect="1"/>
		<image name="stock_progress_full" filename="stock_progress_fill" retainaspect="1"/>
		<animation name="stock_dots" filename="stock_dots" retainaspect="1"/>
"""

UI_VARIABLES = f"""
		<!-- stock-style skin (scripts/twrp/stock_style.py); AOSP recovery colours -->
		<variable name="stock_bg" value="{AOSP['bg']}"/>
		<variable name="stock_info_color" value="{AOSP['info']}"/>
		<variable name="stock_header_color" value="{AOSP['header']}"/>
		<variable name="stock_menu_color" value="{AOSP['menu']}"/>
		<variable name="stock_menu_sel_bg" value="{AOSP['menu_sel_bg']}"/>
		<variable name="stock_menu_sel_fg" value="{AOSP['menu_sel_fg']}"/>
		<variable name="stock_log_color" value="{AOSP['log']}"/>
		<variable name="stock_text_color" value="{AOSP['text']}"/>
		<variable name="stock_x" value="40"/>
		<variable name="stock_line1_y" value="64"/>
		<variable name="stock_line2_y" value="122"/>
		<variable name="stock_line3_y" value="180"/>
		<variable name="stock_line4_y" value="238"/>
		<variable name="stock_rule_y" value="306"/>
		<variable name="stock_rule_h" value="3"/>
		<variable name="stock_list_y" value="318"/>
		<variable name="stock_item_spacing" value="56"/>
		<variable name="stock_msg_y" value="330"/>
		<variable name="stock_anim_y" value="860"/>
		<variable name="stock_busy_text_y" value="1060"/>
		<variable name="stock_progress_x" value="240"/>
		<variable name="stock_progress_y" value="1150"/>
		<variable name="tw_stock_mode" value=""/>
		<variable name="tw_stock_launch" value="0"/>
		<variable name="tw_stock_done" value="0"/>
		<variable name="tw_stock_fail" value="0"/>
		<variable name="tw_stock_status" value="0"/>
		<variable name="tw_stock_cancelled" value="0"/>
		<variable name="tw_stock_back" value="main"/>
		<variable name="tw_stock_zip_dir" value="/external_sd"/>
"""


def text(x, y, body, color="%stock_info_color%", font="stock_info", placement=None, conds=()):
    pl = f' placement="{placement}"' if placement is not None else ""
    return (f'\t\t\t<text color="{color}">\n{cond_xml(conds, 4)}'
            f'\t\t\t\t<font resource="{font}"/>\n'
            f'\t\t\t\t<placement x="{x}" y="{y}"{pl}/>\n'
            f'\t\t\t\t<text>{esc(body)}</text>\n\t\t\t</text>\n')


def cond_xml(conds, ind):
    """conds: iterable of (var1, op, var2)."""
    tabs = "\t" * ind
    conds = list(conds)
    if not conds:
        return ""
    def one(c, t):
        v1, op, v2 = c
        o = "" if op == "=" else f' op="{esc(op)}"'
        return f'{t}<condition var1="{v1}"{o} var2="{esc(v2)}"/>\n'
    if len(conds) == 1:
        return one(conds[0], tabs)
    return f"{tabs}<conditions>\n" + "".join(one(c, tabs + "\t") for c in conds) + f"{tabs}</conditions>\n"


def actions_xml(acts, ind):
    """acts: list of (function, arg)."""
    t = "\t" * ind
    if len(acts) == 1:
        f, a = acts[0]
        return f'{t}<action function="{f}">{esc(a)}</action>\n' if a else f'{t}<action function="{f}"/>\n'
    body = "".join((f'{t}\t<action function="{f}">{esc(a)}</action>\n' if a else f'{t}\t<action function="{f}"/>\n')
                   for f, a in acts)
    return f"{t}<actions>\n{body}{t}</actions>\n"


def listbox(y, h, items, x=0, w="%screen_width%", conds=()):
    """items: list of (label, actions, conds)."""
    out = (f'\t\t\t<listbox style="stock_list">\n{cond_xml(conds, 4)}'
           f'\t\t\t\t<placement x="{x}" y="{y}" w="{w}" h="{h}"/>\n')
    for label, acts, conds in items:
        out += f'\t\t\t\t<listitem name="{esc(label)}">\n{cond_xml(conds, 5)}{actions_xml(acts, 5)}\t\t\t\t</listitem>\n'
    return out + "\t\t\t</listbox>\n"


def page_action(acts, conds=(), key=None):
    k = f'\t\t\t\t<touch key="{key}"/>\n' if key else ""
    return f"\t\t\t<action>\n{k}{cond_xml(conds, 4)}{actions_xml(acts, 4)}\t\t\t</action>\n"


def fill(x, y, w, h, color, conds=()):
    return (f'\t\t\t<fill color="{color}">\n{cond_xml(conds, 4)}'
            f'\t\t\t\t<placement x="{x}" y="{y}" w="{w}" h="{h}"/>\n\t\t\t</fill>\n')


def console(y, h, conds=()):
    return (f'\t\t\t<console style="stock_console">\n{cond_xml(conds, 4)}'
            f'\t\t\t\t<placement x="%stock_x%" y="{y}" w="1000" h="{h}"/>\n\t\t\t</console>\n')


GO_HOME = [("page", "main")]
# Reboot rows reuse TWRP's own routines: rebootcheck asks for a swipe confirmation only when
# no OS is installed ("No OS Installed! Are you sure..."), as TWRP's Reboot page does.
def reboot_acts(param, back):
    return [("set", f"tw_back={back}"), ("set", "tw_action=reboot"), ("set", f"tw_action_param={param}"),
            ("set", f"tw_reboot_param={param}"), ("set", "tw_has_action2=0"),
            ("set", "tw_text1={@no_os1=No OS Installed! Are you}"),
            ("set", "tw_text2={@no_osrb=sure you wish to reboot?}" if param != "poweroff"
             else "tw_text2={@no_ospo=sure you wish to power off?}"),
            ("set", "tw_action_text1={@rebooting=Rebooting...}" if param != "poweroff"
             else "tw_action_text1={@turning_off=Turning Off...}"),
            ("set", "tw_complete_text1={@rebooting=Rebooting...}" if param != "poweroff"
             else "tw_complete_text1={@turning_off=Turning Off...}"),
            ("set", "tw_slider_text={@swipe_reboot=Swipe to Reboot}" if param != "poweroff"
             else "tw_slider_text={@swipe_power_off=Swipe to Power Off}"),
            ("page", "rebootcheck")]


# tw_reboot_param is what TWRP's rebootcheck reboots to when an OS is installed; set it here too,
# or a value left by an Advanced reboot row (bootloader, recovery, poweroff) would be used.
REBOOT_SYSTEM = [("set", "tw_back=main2"), ("set", "tw_reboot_param=system"), ("page", "reboot_system_routine")]

# Destructive confirmations ("Yes - erase all data", "Yes - install") sit in their own list,
# low on the screen (theme y CONFIRM_YES_Y), below every touch row of the page that opened them
# (the main list ends at ~y 880, the SD card picker and its Back row at y 1450). TWRP picks a
# list row when the finger lifts and has no debounce across a page change, so a double tap on
# "Factory data reset" or on a zip would otherwise land on "Yes". twres_validate.py checks this.
CONFIRM_YES_Y = 1560
SDCARD_LIST_H = 900          # SD card picker: y 400-1300
SDCARD_BACK_Y = 1320         # its Back row: y 1320-1450

UI_TEMPLATES = """
		<!-- stock-style skin (scripts/twrp/stock_style.py) -->
		<template name="stock_keys">
			<action>
				<touch key="power"/>
				<action function="togglebacklight"/>
			</action>

			<action>
				<touch key="power+voldown"/>
				<action function="screenshot"/>
			</action>
		</template>

		<template name="stock_header">
			<background color="%stock_bg%"/>
""" + text("%stock_x%", "%stock_line1_y%", "Android Recovery") \
    + text("%stock_x%", "%stock_line2_y%", "Huawei Y9 2019 (JKM)") \
    + text("%stock_x%", "%stock_line3_y%", "TWRP %tw_version%") \
    + text("%stock_x%", "%stock_line4_y%", "Tap an option to select it.") \
    + fill(0, "%stock_rule_y%", "%screen_width%", "%stock_rule_h%", "%stock_menu_color%") + """
			<template name="stock_keys"/>
		</template>
"""

PORTRAIT_STYLES = """
		<!-- stock-style skin (scripts/twrp/stock_style.py) -->
		<style name="stock_list">
			<highlight color="%stock_menu_sel_bg%"/>
			<separator color="%stock_bg%" height="0"/>
			<icon selected="stock_pad" unselected="stock_pad"/>
			<background color="%stock_bg%"/>
			<font resource="stock_menu" spacing="%stock_item_spacing%" color="%stock_menu_color%" highlightcolor="%stock_menu_sel_fg%"/>
		</style>

		<style name="stock_files">
			<highlight color="%stock_menu_sel_bg%"/>
			<header background="%stock_bg%" textcolor="%stock_info_color%" separatorcolor="%stock_menu_color%" separatorheight="3"/>
			<separator color="%stock_bg%" height="0"/>
			<icon folder="folder" file="file"/>
			<background color="%stock_bg%"/>
			<font resource="stock_menu" spacing="40" color="%stock_menu_color%" highlightcolor="%stock_menu_sel_fg%"/>
		</style>

		<style name="stock_console">
			<color foreground="%stock_log_color%" background="%stock_bg%" scroll="%stock_bg%"/>
			<font resource="stock_log"/>
		</style>
"""


def busy_block(text_rows, extra=(), progress_conds=(), overlay=False):
    """The 'Installing system update...' block: dots animation, one status line chosen by
    conditions, thin progress bar. text_rows: list of (label, conds)."""
    extra = list(extra)
    out = ""
    if overlay:
        out += fill(0, 0, "%screen_width%", "%screen_height%", "%stock_bg%", extra)
    out += (f'\t\t\t<animation>\n{cond_xml(extra, 4)}'
            f'\t\t\t\t<placement x="%center_x%" y="%stock_anim_y%" placement="4"/>\n'
            f'\t\t\t\t<resource name="stock_dots"/>\n'
            f'\t\t\t\t<speed fps="30" render="2"/>\n'
            f'\t\t\t\t<loop frame="1"/>\n\t\t\t</animation>\n')
    for label, conds in text_rows:
        out += text("%center_x%", "%stock_busy_text_y%", label, "%stock_text_color%", "stock_busy", 5,
                    extra + list(conds))
    out += (f'\t\t\t<progressbar>\n{cond_xml(extra + [("ui_progress", ">", "0")] + list(progress_conds), 4)}'
            f'\t\t\t\t<placement x="%stock_progress_x%" y="%stock_progress_y%"/>\n'
            f'\t\t\t\t<resource empty="stock_progress_empty" full="stock_progress_full"/>\n'
            f'\t\t\t\t<data name="ui_progress"/>\n\t\t\t</progressbar>\n')
    return out


# TWRP conditions with an empty var2 test emptiness: op "=" means "var1 is NOT empty" and
# op "!=" means "var1 IS empty" (gui/object.cpp isConditionTrue).
def IS_EMPTY(var):
    return (var, "!=", "")


def NOT_EMPTY(var):
    return (var, "=", "")


INSTALLING = "Installing system update..."
ERASING = "Erasing..."


def page(name, body, header=True):
    head = ('\t\t\t<template name="stock_header"/>\n\n' if header
            else '\t\t\t<background color="%stock_bg%"/>\n\n')
    return f'\t\t<page name="{name}">\n{head}{body}\t\t</page>\n\n'


def stock_pages():
    P = []
    # Shown on the main list after an OpenRecoveryScript failed (TWRP returns to the home page
    # when a script does not reboot). tw_stock_mode stays empty until one of this skin's own
    # flows runs, so the line disappears once the user starts something else.
    ORS_FAILED = [("tw_action", "=", "openrecoveryscript"), ("tw_operation_status", "!=", "0"),
                  ("tw_busy", "=", "0"), IS_EMPTY("tw_stock_mode")]
    # ---- main list (replaces TWRP's home page "main2"; original kept as "twrp_main")
    P.append(page("main2",
        # 5 rows of ~128 px (font 60 px + spacing 68 px on the 2340 px screen) = ~525 theme px
        listbox("%stock_list_y%", 560, [
            ("Reboot system now", REBOOT_SYSTEM, ()),
            ("Apply update from SD card", [("set", "tw_stock_zip_dir=/external_sd"), ("page", "stock_sdcard_prep")], ()),
            ("Apply update from ADB", [("set", "tw_stock_mode=sideload"),
                                       ("set", "tw_operation_state=0"), ("set", "ui_progress=0"),
                                       ("set", "tw_has_cancel=1"), ("set", "tw_stock_cancelled=0"),
                                       ("set", "tw_stock_launch=1"), ("page", "stock_sideload")], ()),
            ("Factory data reset", [("page", "stock_reset_confirm")], ()),
            ("Advanced options", [("page", "stock_advanced")], ()),
        ])
        + fill(0, 886, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        # An OpenRecoveryScript (e.g. an update started from Experience Settings) that failed
        # comes back here (TWRP returns to the home page when a script does not reboot).
        + text("%stock_x%", 910, "Installation failed.", "%stock_header_color%", "stock_info", None,
               ORS_FAILED)
        + text("%stock_x%", 966, "See Advanced options > View recovery logs.", "%stock_log_color%", "stock_info", None,
               ORS_FAILED)
        + page_action(GO_HOME, key="home") + page_action(GO_HOME, key="back")))

    # ---- Apply update from SD card
    P.append(page("stock_sdcard_prep", page_action([("mount", "/external_sd"), ("page", "stock_sdcard")]), header=False))
    sd = [("mounted", "=", "/external_sd")]
    nosd = [("mounted", "!=", "/external_sd")]
    P.append(page("stock_sdcard",
        text("%stock_x%", "%stock_msg_y%", "Choose a package to install:", "%stock_info_color%", "stock_info", None, sd)
        + f'\t\t\t<fileselector style="stock_files">\n{cond_xml(sd, 4)}'
          f'\t\t\t\t<placement x="0" y="400" w="%screen_width%" h="{SDCARD_LIST_H}"/>\n'
          f'\t\t\t\t<text>%tw_stock_zip_dir%</text>\n'
          f'\t\t\t\t<filter extn=".zip;.ZIP" folders="1" files="1"/>\n'
          f'\t\t\t\t<path name="tw_stock_zip_dir" default="/external_sd"/>\n'
          f'\t\t\t\t<data name="tw_filename"/>\n'
          f'\t\t\t\t<selection name="tw_file"/>\n\t\t\t</fileselector>\n'
        + text("%stock_x%", "%stock_msg_y%", "No microSD card found.", "%stock_header_color%", "stock_info", None, nosd)
        + text("%stock_x%", 390, "Insert one with the update zip, or use", "%stock_log_color%", "stock_info", None, nosd)
        + text("%stock_x%", 450, "Apply update from ADB.", "%stock_log_color%", "stock_info", None, nosd)
        + listbox(SDCARD_BACK_Y, 130, [("Back", GO_HOME, ())])
        + page_action([("page", "stock_sdcard_confirm")], [("tw_filename", "modified", "")])
        + page_action(GO_HOME, key="home") + page_action(GO_HOME, key="back")))
    P.append(page("stock_sdcard_confirm",
        text("%stock_x%", "%stock_msg_y%", "Install this package?", "%stock_info_color%")
        + text("%stock_x%", 390, "%tw_file%", "%stock_text_color%")
        + text("%stock_x%", 450, "from %tw_stock_zip_dir%", "%stock_log_color%")
        + fill(0, 530, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        + listbox(542, 130, [("No", [("page", "stock_sdcard")], ())])
        + listbox(CONFIRM_YES_Y, 130, [
            ("Yes - install", [("set", "tw_stock_mode=install"),
                               ("set", "tw_operation_state=0"), ("set", "ui_progress=0"),
                               ("set", "tw_stock_launch=1"), ("page", "stock_install_run")], ()),
        ])
        + page_action([("page", "stock_sdcard")], key="back") + page_action(GO_HOME, key="home")))
    P.append(page("stock_install_run",
        busy_block([(INSTALLING, ())])
        + page_action([("set", "tw_stock_launch=0"), ("queueclear", ""), ("queuezip", ""),
                       ("flash", "stock_install_run")], [("tw_stock_launch", "=", "1")])
        + page_action([("set", "tw_stock_status=tw_operation_status"), ("page", "stock_result")],
                      [("tw_operation_state", "=", "1")])
        + '\t\t\t<template name="stock_keys"/>\n', header=False))

    # ---- Apply update from ADB (TWRP adbsideload; the zip is installed inside the sideload)
    waiting = [("ui_progress", "<", "1"), ("tw_busy", "=", "1")]
    P.append(page("stock_sideload",
        text("%stock_x%", "%stock_msg_y%", "Now send the package you want to apply", "%stock_log_color%", "stock_info", None, waiting)
        + text("%stock_x%", 390, 'to the device with "adb sideload <filename>"...', "%stock_log_color%", "stock_info", None, waiting)
        + listbox(470, 130, [("Cancel", [("set", "tw_stock_cancelled=1"), ("adbsideloadcancel", "")],
                              [("tw_has_cancel", "=", "1")])], conds=waiting)
        + console(640, 1200, waiting)
        + busy_block([(INSTALLING, ())], extra=[("ui_progress", ">", "0")], overlay=True)
        + page_action([("set", "tw_stock_launch=0"), ("adbsideload", "")], [("tw_stock_launch", "=", "1")])
        + page_action([("set", "tw_stock_status=tw_operation_status"), ("page", "stock_result")],
                      [("tw_operation_state", "=", "1"), ("tw_stock_cancelled", "=", "0")])
        + page_action(GO_HOME, [("tw_operation_state", "=", "1"), ("tw_stock_cancelled", "=", "1")])))

    # ---- Factory data reset = TWRP Format Data (the FBE-safe wipe) + wipe /cache
    P.append(page("stock_reset_confirm",
        text("%stock_x%", "%stock_msg_y%", "Wipe all user data?", "%stock_header_color%")
        + text("%stock_x%", 390, "This erases internal storage, apps and accounts.", "%stock_header_color%")
        + text("%stock_x%", 450, "The microSD card is kept.", "%stock_info_color%")
        + text("%stock_x%", 510, "THIS CAN NOT BE UNDONE!", "%stock_header_color%")
        + fill(0, 590, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        + listbox(602, 130, [("No", GO_HOME, ())])
        + listbox(CONFIRM_YES_Y, 130, [
            ("Yes - erase all data", [("set", "tw_stock_mode=reset"),
                                      ("set", "tw_stock_done=0"), ("set", "tw_stock_fail=0"),
                                      ("set", "ui_progress=0"), ("set", "tw_stock_launch=1"),
                                      ("page", "stock_reset_run")], ()),
        ])
        + page_action(GO_HOME, key="back") + page_action(GO_HOME, key="home")))
    P.append(page("stock_reset_run",
        busy_block([(ERASING, ())], progress_conds=[("tw_stock_mode", "!=", "reset")])
        + page_action([("set", "tw_stock_launch=0"),
                       ("wipe", "DATAMEDIA"), ("compute", "tw_stock_fail+%tw_operation_status%"),
                       ("wipe", "/cache"), ("compute", "tw_stock_fail+%tw_operation_status%"),
                       ("set", "tw_stock_done=1")], [("tw_stock_launch", "=", "1")])
        + page_action([("set", "tw_stock_done=0"), ("set", "tw_stock_status=tw_stock_fail"),
                       ("page", "stock_result")], [("tw_stock_done", "=", "1")])
        + '\t\t\t<template name="stock_keys"/>\n', header=False))

    # ---- result
    ok, bad = [("tw_stock_status", "=", "0")], [("tw_stock_status", "!=", "0")]
    reset, upd = [("tw_stock_mode", "=", "reset")], [("tw_stock_mode", "!=", "reset")]
    P.append(page("stock_result",
        text("%stock_x%", "%stock_msg_y%", "Update complete.", "%stock_info_color%", "stock_info", None, ok + upd)
        + text("%stock_x%", "%stock_msg_y%", "Installation failed.", "%stock_header_color%", "stock_info", None, bad + upd)
        + text("%stock_x%", "%stock_msg_y%", "Data wipe complete.", "%stock_info_color%", "stock_info", None, ok + reset)
        + text("%stock_x%", "%stock_msg_y%", "Data wipe failed.", "%stock_header_color%", "stock_info", None, bad + reset)
        + fill(0, 410, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        + listbox(422, 450, [
            ("Reboot system now", REBOOT_SYSTEM, ()),
            # e.g. after the personal update zip ends with its deliberate "restart did not happen"
            # error: the erase is scheduled and only a restart into recovery runs it.
            ("Reboot recovery", reboot_acts("recovery", "stock_result"), ()),
            ("View recovery logs", [("set", "tw_stock_back=stock_result"), ("page", "stock_logs")], ()),
            ("Back", GO_HOME, ()),
        ])
        + console(890, 980)
        + page_action(GO_HOME, key="back") + page_action(GO_HOME, key="home")))

    # ---- Advanced options: everything else TWRP offers, unchanged underneath
    adv = "stock_advanced"
    P.append(page(adv,
        listbox("%stock_list_y%", 1570, [
            ("Install (TWRP)", [("queueclear", ""), ("set", "tw_selectimage=0"), ("page", "install")], ()),
            ("Wipe", [("page", "wipe")], ()),
            ("Backup", [("page", "backup")], ()),
            ("Restore", [("page", "restore")], ()),
            ("Mount", [("page", "mount")], ()),
            ("File manager", [("page", "filemanagerlist")], ()),
            ("Terminal", [("page", "terminalcommand")], ()),
            ("Settings", [("page", "settings")], ()),
            ("Advanced (TWRP)", [("page", "advanced")], ()),
            ("View recovery logs", [("set", f"tw_stock_back={adv}"), ("page", "stock_logs")], ()),
            ("Reboot to bootloader (fastboot)", reboot_acts("bootloader", adv), ()),
            ("Reboot recovery", reboot_acts("recovery", adv), ()),
            ("Power off", reboot_acts("poweroff", adv), ()),
            ("More reboot options", [("page", "reboot")], ()),
            ("Classic TWRP menu", [("page", "twrp_main")], ()),
            ("About", [("page", "stock_about")], ()),
            ("Back", GO_HOME, ()),
        ])
        + page_action(GO_HOME, key="back") + page_action(GO_HOME, key="home")))

    P.append(page("stock_logs",
        console("%stock_msg_y%", 1400)
        + fill(0, 1750, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        + listbox(1762, 130, [("Back", [("page", "%tw_stock_back%")], ())])
        + page_action([("page", "%tw_stock_back%")], key="back") + page_action(GO_HOME, key="home")))

    about = [
        ("Unofficial Experience build of TWRP", "%stock_info_color%"),
        ("Version %tw_version%", "%stock_log_color%"),
        ("", None),
        ("TWRP - Team Win Recovery Project, by TeamWin", "%stock_log_color%"),
        ("(twrp.me). Free software under the GNU GPL v3;", "%stock_log_color%"),
        ("licence texts are in /licenses in this recovery.", "%stock_log_color%"),
        ("Source: TeamWin android_bootable_recovery", "%stock_log_color%"),
        ("(android-11) and the device tree + this theme in", "%stock_log_color%"),
        ("github.com/tahmidgaming700/Experience-Ui-Apps", "%stock_log_color%"),
        ("", None),
        ("Stock-Android-style theme. This is not an", "%stock_log_color%"),
        ("official Android, Google, Huawei or TeamWin", "%stock_log_color%"),
        ("recovery. Not tested on a phone.", "%stock_log_color%"),
    ]
    body = "".join(text("%stock_x%", 330 + 60 * i, s, c) for i, (s, c) in enumerate(about) if s)
    P.append(page("stock_about",
        body + fill(0, 1150, "%screen_width%", "%stock_rule_h%", "%stock_menu_color%")
        + listbox(1162, 130, [("Back", [("page", adv)], ())])
        + page_action([("page", adv)], key="back") + page_action(GO_HOME, key="home")))
    return "".join(P)


# OpenRecoveryScript overlay on TWRP's action_page (see module docstring).
ORS = [("tw_action", "=", "openrecoveryscript")]
ORS_OVERLAY = "\n\t\t\t<!-- stock-style skin: OpenRecoveryScript progress screen -->\n" + busy_block([
    (INSTALLING, [("tw_action_text2", "=", "Installing Zip")]),
    (INSTALLING, [("tw_action_text2", "=", "{@sideload=ADB Sideload}")]),
    (ERASING, [IS_EMPTY("tw_action_text2")]),
    ("Please wait...", [NOT_EMPTY("tw_action_text2"), ("tw_action_text2", "!=", "Installing Zip"),
                        ("tw_action_text2", "!=", "{@sideload=ADB Sideload}")]),
], extra=ORS, overlay=True)

ACTION_PAGE_DONE_OLD = """			<action>
				<condition var1="tw_operation_state" var2="1"/>
				<actions>
					<action function="page">action_complete</action>
				</actions>
			</action>
"""
ACTION_PAGE_DONE_NEW = """			<action>
				<conditions>
					<condition var1="tw_operation_state" var2="1"/>
					<condition var1="tw_action" op="!=" var2="openrecoveryscript"/>
				</conditions>
				<actions>
					<action function="page">action_complete</action>
				</actions>
			</action>

			<action>
				<conditions>
					<condition var1="tw_operation_state" var2="1"/>
					<condition var1="tw_action" var2="openrecoveryscript"/>
				</conditions>
				<actions>
					<action function="page">main</action>
				</actions>
			</action>
"""

SPLASH = """<?xml version="1.0"?>
<recovery>
	<details>
		<resolution width="1080" height="1920"/>
		<author>TeamWin</author>
		<title>TWRP</title>
		<description>splash screen (stock-style skin: plain black, no logo)</description>
		<themeversion>5</themeversion>
	</details>

	<resources>
		<font name="font_s" filename="RobotoCondensed-Regular.ttf" size="34"/>
	</resources>

	<variables>
		<variable name="screen_width" value="1080"/>
		<variable name="screen_height" value="1920"/>
	</variables>

	<pages>
		<page name="splash">
			<background color="#000000"/>

			<text color="#5F6368">
				<font resource="font_s"/>
				<placement x="540" y="1800" placement="5"/>
				<text>TWRP %tw_version%</text>
			</text>
		</page>
	</pages>
</recovery>
"""


def insert_before_last(s, anchor, block, what):
    i = s.rfind(anchor)
    if i < 0:
        die(f"anchor {anchor!r} not found in {what}")
    return s[:i] + block + s[i:]


def page_span(s, name):
    m = re.search(r'\t\t<page name="%s">\n' % re.escape(name), s)
    if not m:
        die(f"page {name} not found")
    end = s.index("\t\t</page>\n", m.end()) + len("\t\t</page>\n")
    return m.start(), end


def transform_theme(ui, portrait, splash):
    """Pure function: original theme XML strings -> new ones (raises SystemExit on a missing anchor)."""
    del splash  # replaced wholesale
    for need in ('<page name="main2">', '<page name="action_page">', "</pages>", "</styles>"):
        if need not in portrait:
            die(f"portrait.xml: {need} not found (unexpected TWRP theme)")
    for need in ("</resources>", "</variables>", "</templates>", '<xmlfile name="portrait.xml"/>'):
        if need not in ui:
            die(f"ui.xml: {need} not found (unexpected TWRP theme)")
    if "stock_header" in ui or "twrp_main" in portrait:
        die("theme already carries the stock-style skin")
    ui = insert_before_last(ui, "\t</resources>", UI_RESOURCES, "ui.xml")
    ui = insert_before_last(ui, "\t</variables>", UI_VARIABLES, "ui.xml")
    ui = insert_before_last(ui, "\t</templates>", UI_TEMPLATES, "ui.xml")

    # keep TWRP's home page verbatim under a new name
    if portrait.count('<page name="main2">') != 1:
        die("portrait.xml: expected exactly one main2 page")
    portrait = portrait.replace('<page name="main2">', '<page name="twrp_main">', 1)
    # action_page: split the completion action, add the ORS overlay at the end of the page
    a, b = page_span(portrait, "action_page")
    ap = portrait[a:b]
    if ap.count(ACTION_PAGE_DONE_OLD) != 1:
        die("action_page: completion action not found verbatim")
    ap = ap.replace(ACTION_PAGE_DONE_OLD, ACTION_PAGE_DONE_NEW, 1)
    ap = ap[:ap.rindex("\t\t</page>\n")] + ORS_OVERLAY + "\t\t</page>\n"
    portrait = portrait[:a] + ap + portrait[b:]
    portrait = insert_before_last(portrait, "\t</styles>", PORTRAIT_STYLES, "portrait.xml")
    portrait = insert_before_last(portrait, "\t</pages>",
                                  "\n\t\t<!-- stock-style skin (scripts/twrp/stock_style.py) -->\n" + stock_pages(),
                                  "portrait.xml")
    return ui, portrait, SPLASH


# ------------------------------------------------------------------ image level

def read_image(path):
    with open(path, "rb") as f:
        orig = f.read()
    h = bootimg.parse(orig)
    _k, rd, _s, _end = bootimg.layout(orig, h)
    if rd[:2] != b"\x1f\x8b":
        die("expected a gzip ramdisk")
    return orig, h, rd, parse_cpio(gzip.decompress(rd))


def build(src, dst, report=None, twres_out=None):
    orig, h, rd, entries = read_image(src)
    sha_in = hashlib.sha256(orig).hexdigest()
    warnings = []
    if sha_in != KNOWN_INPUT_SHA256:
        warnings.append(f"input sha256 {sha_in} is not the image this skin was validated against "
                        f"({KNOWN_INPUT_SHA256}); continuing because every anchor matched")
    by = {e[1].decode(): e for e in entries}
    for n in THEME_FILES:
        if n not in by or (by[n][0][1] & 0o170000) != 0o100000:
            die(f"{n} missing from the ramdisk")
    rec = by.get("system/bin/recovery", [None, None, b""])[2]
    if b"3.7.0_11" not in rec:
        die("system/bin/recovery is not TWRP 3.7.0_11 (this skin targets that GUI)")
    old = {n: by[n][2].decode("utf-8") for n in THEME_FILES}
    ui, portrait, splash = transform_theme(old["twres/ui.xml"], old["twres/portrait.xml"], old["twres/splash.xml"])
    new = {"twres/ui.xml": ui, "twres/portrait.xml": portrait, "twres/splash.xml": splash}
    for n, s in new.items():
        by[n][2] = s.encode("utf-8")
    assets = asset_files()
    add_files(entries, {k: v for k, v in assets.items()})
    new_rd = gzip.compress(write_cpio(entries), compresslevel=9, mtime=0)
    out = bootimg.build(orig, new_rd)
    if len(out) > RECOVERY_RAMDISK_BYTES:
        die(f"output {len(out)} bytes does not fit recovery_ramdisk ({RECOVERY_RAMDISK_BYTES})")
    with open(dst, "wb") as f:
        f.write(out)
    if twres_out:
        for e in entries:
            n = e[1].decode()
            if n.startswith("twres/") and (e[0][1] & 0o170000) == 0o100000:
                p = os.path.join(twres_out, n)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(e[2])
    rep = dict(input=os.path.basename(src), input_sha256=sha_in, output=os.path.basename(dst),
               output_bytes=len(out), output_sha256=hashlib.sha256(out).hexdigest(),
               ramdisk_bytes_in=len(rd), ramdisk_bytes_out=len(new_rd),
               recovery_ramdisk_partition_bytes=RECOVERY_RAMDISK_BYTES,
               spare_bytes=RECOVERY_RAMDISK_BYTES - len(out),
               changed=sorted(new), added=sorted(assets), animation_frames=FRAMES, warnings=warnings)
    if report:
        with open(report, "w") as f:
            json.dump(rep, f, indent=2)
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    print(f"wrote {dst}: {len(out)} bytes, sha256 {rep['output_sha256']} "
          f"({rep['spare_bytes']} bytes spare in recovery_ramdisk)")
    print(f"theme files rewritten: {', '.join(sorted(new))}; files added: {len(assets)}")
    return rep


def compare_images(src, dst):
    """Static proof that only theme files changed: -> list of problems (empty = fine)."""
    _o, h1, _r, e1 = read_image(src)
    _n, h2, _r2, e2 = read_image(dst)
    probs = []
    for k in ("page", "ksz", "ssz"):
        if h1[k] != h2[k]:
            probs.append(f"header {k} differs")
    f1, f2 = h1["fields"], h2["fields"]
    for i, nm in ((2, "kernel_addr"), (4, "ramdisk_addr"), (6, "second_addr"), (7, "tags_addr"),
                  (8, "page_size"), (9, "header_version"), (10, "os_version"), (11, "name"), (12, "cmdline"),
                  (14, "extra_cmdline")):
        if f1[i] != f2[i]:
            probs.append(f"header field {nm} differs")
    a = {e[1]: e for e in e1}
    b = {e[1]: e for e in e2}
    allowed_changed = {n.encode() for n in THEME_FILES}
    for n, e in a.items():
        if n not in b:
            probs.append(f"removed: {n.decode()}")
            continue
        f, g = list(e[0]), list(b[n][0])
        f[6] = g[6] = 0   # size may differ for changed theme files
        if f != g:
            probs.append(f"metadata changed: {n.decode()}")
        if e[2] != b[n][2] and n not in allowed_changed:
            probs.append(f"content changed: {n.decode()}")
    for n in b:
        if n not in a and not re.fullmatch(rb"twres/images/stock_[a-z_]*\d*\.png", n):
            probs.append(f"unexpected new entry: {n.decode()}")
        elif n not in a and ((b[n][0][1] != 0o100644) or b[n][0][2] or b[n][0][3]):
            probs.append(f"new entry not 0644 root:root: {n.decode()}")
    return probs


def main(argv):
    if len(argv) >= 3 and argv[0] == "build":
        rest = argv[3:]
        report = rest[rest.index("--report") + 1] if "--report" in rest else None
        twres_out = rest[rest.index("--twres-out") + 1] if "--twres-out" in rest else None
        build(argv[1], argv[2], report, twres_out)
        probs = compare_images(argv[1], argv[2])
        if probs:
            die("image comparison failed:\n  " + "\n  ".join(probs))
        print("image comparison: only twres/ui.xml, twres/portrait.xml, twres/splash.xml changed; "
              "only twres/images/stock_*.png added; header layout unchanged")
        return
    if len(argv) == 2 and argv[0] == "frames":
        os.makedirs(argv[1], exist_ok=True)
        for n, data in asset_files().items():
            with open(os.path.join(argv[1], os.path.basename(n)), "wb") as f:
                f.write(data)
        return
    if len(argv) == 3 and argv[0] == "compare":
        probs = compare_images(argv[1], argv[2])
        print("\n".join(probs) or "ok")
        sys.exit(1 if probs else 0)
    sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
