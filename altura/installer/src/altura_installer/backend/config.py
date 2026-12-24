"""Text of the configuration files the installer writes into the new system (pure functions)."""
from __future__ import annotations

import re

# Boot menu of installed systems (user issue: "the GRUB menu does not appear"). Written as the
# LAST drop-in (/etc/default/grub.d/zz-altura-installer.cfg: grub-mkconfig sources the drop-ins
# in glob order, after /etc/default/grub), so nothing earlier can hide the menu again.
GRUB_DROPIN = "/etc/default/grub.d/zz-altura-installer.cfg"
GRUB_THEME = "/usr/share/grub/themes/altura/theme.txt"
GRUB_SETTINGS = {
    "GRUB_DEFAULT": "0",
    "GRUB_TIMEOUT": "5",
    "GRUB_TIMEOUT_STYLE": "menu",
    "GRUB_RECORDFAIL_TIMEOUT": "5",
    "GRUB_DISABLE_OS_PROBER": "false",
    "GRUB_DISTRIBUTOR": "Altura OS",
    "GRUB_CMDLINE_LINUX_DEFAULT": "quiet splash",
    "GRUB_GFXMODE": "auto,1024x768,800x600",  # same as the image's /etc/default/grub.d/altura.cfg
    "GRUB_GFXPAYLOAD_LINUX": "keep",
}
# settings that hide or skip the menu; they are unset in the drop-in and reported by
# find_menu_hiders() when another file sets them
HIDING_VARS = ("GRUB_HIDDEN_TIMEOUT", "GRUB_HIDDEN_TIMEOUT_QUIET", "GRUB_FORCE_HIDDEN_MENU")


# Test installs only (--test-mode): GRUB also draws its menu on the first serial port, so the
# automated install test can read the menu and its countdown text ("...executed automatically
# in 5s.") from the serial log instead of guessing it from screenshots. The screen still shows the
# themed gfxterm menu (grub-mkconfig's default output terminal is gfxterm; 00_header loads the
# theme whenever gfxterm is one of the outputs).
GRUB_TEST_SERIAL = {"GRUB_TERMINAL_OUTPUT": "gfxterm serial",
                    "GRUB_SERIAL_COMMAND": "serial --unit=0 --speed=115200"}
GRUB_COUNTDOWN_TEXT = "will be executed automatically in"   # GRUB 2.12 normal/menu_text.c


def grub_dropin(theme_present: bool = True, cmdline_extra: str = "", serial_menu: bool = False) -> str:
    lines = ["# Altura OS installer: boot menu settings of this installed system.",
             "# Sourced last by grub-mkconfig (update-grub); edit and run 'sudo update-grub'.",
             "# The menu is always shown for 5 seconds, with other systems (Windows) listed."]
    for k, v in GRUB_SETTINGS.items():
        lines.append(f'{k}="{v}"')
    if theme_present:
        lines.append(f'GRUB_THEME="{GRUB_THEME}"')
    if serial_menu:
        lines.append("# test install: the menu is also shown on the serial port")
        for k, v in GRUB_TEST_SERIAL.items():
            lines.append(f'{k}="{v}"')
    if cmdline_extra:
        lines.append(f'GRUB_CMDLINE_LINUX="${{GRUB_CMDLINE_LINUX:+$GRUB_CMDLINE_LINUX }}{cmdline_extra}"')
    lines.append("unset " + " ".join(HIDING_VARS))
    return "\n".join(lines) + "\n"


_ASSIGN_RE = re.compile(r"^\s*(?:export\s+)?([A-Z_]+)=(.*)$")


def find_menu_hiders(text: str) -> list[str]:
    """Lines of a /etc/default/grub(.d) file that would hide the menu or skip the countdown."""
    bad = []
    for line in text.splitlines():
        m = _ASSIGN_RE.match(line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip().strip("\"'")
        if key in HIDING_VARS and val not in ("",):
            bad.append(line.strip())
        elif key == "GRUB_TIMEOUT_STYLE" and val in ("hidden", "countdown"):
            bad.append(line.strip())
        elif key in ("GRUB_TIMEOUT", "GRUB_RECORDFAIL_TIMEOUT") and val in ("0", "-0"):
            bad.append(line.strip())
    return bad


_OWN_BLOCK_RE = re.compile(r"^### BEGIN /etc/grub\.d/10_linux ###$(.*?)^### END /etc/grub\.d/10_linux ###$",
                           re.M | re.S)
_LINUX_RE = re.compile(r"^\s*linux\s+\S*vmlinuz\S*\s.*$", re.M)


def own_linux_lines(text: str) -> list[str]:
    """Kernel lines of THIS system's entries: those in the 10_linux block of grub.cfg.

    Entries that os-prober adds for other Linux systems (30_os-prober block) are left out:
    they may use root=/dev/sdXN or root=/dev/mapper/... and that is not ours to judge.
    A text without the 10_linux markers (hand-written or old) is checked as a whole."""
    blocks = _OWN_BLOCK_RE.findall(text)
    if not blocks:
        return _LINUX_RE.findall(text)
    return [ln for b in blocks for ln in _LINUX_RE.findall(b)]


def check_grub_cfg(text: str) -> dict:
    """Facts about a generated /boot/grub/grub.cfg: does it show a menu with a countdown?"""
    timeouts = re.findall(r"^\s*set timeout=(-?\d+)", text, re.M)
    linux = own_linux_lines(text)
    styles = re.findall(r"^\s*set timeout_style=(\w+)", text, re.M)
    return {
        "timeout": int(timeouts[-1]) if timeouts else None,
        "timeout_style": styles[-1] if styles else None,
        "theme": bool(re.search(r"^\s*set theme=.*altura", text, re.M)),
        "entries": re.findall(r"^menuentry '([^']*)'", text, re.M),
        "hidden": any(s in ("hidden", "countdown") for s in styles) or "hiddenmenu" in text,
        "root_by_uuid": bool(linux) and all("root=UUID=" in ln for ln in linux),
        "ok": bool(timeouts) and int(timeouts[-1]) == 5 and (not styles or styles[-1] == "menu"),
    }


def fstab(root_uuid: str, esp_uuid: str | None, swapfile: bool) -> str:
    lines = ["# /etc/fstab: written by the Altura OS installer. See fstab(5).",
             "# <file system>  <mount point>  <type>  <options>  <dump>  <pass>",
             f"UUID={root_uuid}  /  ext4  errors=remount-ro  0  1"]
    if esp_uuid:
        lines.append(f"UUID={esp_uuid}  /boot/efi  vfat  umask=0077  0  1")
    if swapfile:
        lines.append("/swapfile  none  swap  sw  0  0")
    return "\n".join(lines) + "\n"


def swap_size(ram_bytes: int) -> int:
    """Swap file size: min(RAM, 4 GiB), at least 1 GiB, rounded to MiB."""
    gib = 1024 ** 3
    size = min(max(ram_bytes, gib), 4 * gib)
    return size // (1024 * 1024) * 1024 * 1024


def hosts(hostname: str) -> str:
    return ("127.0.0.1\tlocalhost\n"
            f"127.0.1.1\t{hostname}\n\n"
            "# IPv6\n"
            "::1\tlocalhost ip6-localhost ip6-loopback\n"
            "ff02::1\tip6-allnodes\n"
            "ff02::2\tip6-allrouters\n")


def default_locale(locale: str) -> str:
    return f'LANG="{locale}"\n'


def locale_gen(existing: str, locale: str) -> str:
    """Enable `locale` (plus en_US.UTF-8 as a fallback) in a /etc/locale.gen text."""
    want = {locale, "en_US.UTF-8"}
    out, seen = [], set()
    for line in existing.splitlines():
        m = re.match(r"^#?\s*([^\s#]+)\s+(\S+)\s*$", line)
        if m and m.group(1) in want:
            out.append(f"{m.group(1)} {m.group(2)}")
            seen.add(m.group(1))
        else:
            out.append(line)
    for loc in sorted(want - seen):
        charset = loc.split(".", 1)[1].upper().replace("UTF8", "UTF-8") if "." in loc else "ISO-8859-1"
        out.append(f"{loc} {charset}")
    return "\n".join(out) + "\n"


def default_keyboard(layout: str, variant: str = "") -> str:
    return ("# KEYBOARD CONFIGURATION FILE (written by the Altura OS installer)\n"
            "# Consult the keyboard(5) manual page.\n"
            'XKBMODEL="pc105"\n'
            f'XKBLAYOUT="{layout}"\n'
            f'XKBVARIANT="{variant}"\n'
            'XKBOPTIONS=""\n'
            'BACKSPACE="guess"\n')


def labwc_environment(existing: str, layout: str, variant: str = "") -> str:
    """Set XKB_DEFAULT_LAYOUT/VARIANT in a labwc 'environment' file text."""
    keep = [line for line in existing.splitlines()
            if not re.match(r"^\s*XKB_DEFAULT_(LAYOUT|VARIANT)=", line)]
    while keep and not keep[-1].strip():
        keep.pop()
    keep.append("# keyboard chosen in the Altura OS installer")
    keep.append(f"XKB_DEFAULT_LAYOUT={layout}")
    if variant:
        keep.append(f"XKB_DEFAULT_VARIANT={variant}")
    return "\n".join(keep) + "\n"


def greetd_config(autologin_user: str | None) -> str:
    """greetd configuration of the installed system: the login screen, plus automatic login of
    the user once per boot when chosen in the installer."""
    text = ("# Altura OS login screen (installed systems): greetd runs gtkgreet inside the cage kiosk\n"
            "# compositor; after login it starts the Altura OS desktop session (altura-session).\n"
            "# Written by the Altura OS installer.\n"
            "[terminal]\n"
            "vt = 7\n\n"
            "[default_session]\n"
            'command = "cage -s -d -- gtkgreet -c altura-session -s /etc/greetd/altura-gtkgreet.css"\n'
            'user = "_greetd"\n')
    if autologin_user:
        text += ("\n# automatic login (chosen in the installer); after logging out the login screen\n"
                 "# is shown\n"
                 "[initial_session]\n"
                 'command = "systemd-cat --identifier=altura-session altura-session"\n'
                 f'user = "{autologin_user}"\n')
    return text


def user_groups(group_file_text: str) -> list[str]:
    """Supplementary groups for the new user that exist in the target /etc/group."""
    wanted = ["sudo", "netdev", "audio", "video", "render", "input", "plugdev", "bluetooth",
              "lpadmin", "users"]
    have = {line.split(":", 1)[0] for line in group_file_text.splitlines() if ":" in line}
    return [g for g in wanted if g in have]


# Live-only packages removed from the installed system (only those installed are purged).
LIVE_PACKAGES = ["live-boot", "live-boot-initramfs-tools", "live-tools", "live-config",
                 "live-config-systemd", "live-config-sysvinit"]

# Files that exist only for the live session or the installer; deleted in the new system.
LIVE_ONLY_FILES = [
    "/etc/sudoers.d/altura-live",
    "/etc/polkit-1/rules.d/49-altura-live.rules",
    "/etc/greetd/altura-live.toml",
    # the installer itself (this package)
    "/usr/bin/altura-installer",
    "/usr/sbin/altura-autoinstall",
    "/usr/libexec/altura/altura-install-helper",
    "/usr/libexec/altura/altura-live-installer",
    "/usr/lib/altura-installer",
    "/usr/share/applications/altura-installer.desktop",
    "/usr/share/polkit-1/actions/org.altura.installer.policy",
    "/usr/lib/systemd/system/altura-autoinstall.service",
    "/usr/lib/systemd/system/multi-user.target.wants/altura-autoinstall.service",
    "/etc/systemd/system/multi-user.target.wants/altura-autoinstall.service",
    "/usr/lib/systemd/system/altura-live-installer.service",
    "/etc/systemd/system/graphical.target.wants/altura-live-installer.service",
    "/usr/share/doc/altura-installer",
]
LIVE_ONLY_GLOBS = ["/usr/share/icons/hicolor/*/apps/altura-installer.*",
                   "/home/*/Desktop/altura-installer.desktop"]
