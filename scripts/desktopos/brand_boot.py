#!/usr/bin/env python3
"""Rebrand the base's initrd and installer scripts for Experience Desktop OS (text only).

  brand_boot.py init      IN OUT --banner banner.txt   initrd /init: the BlissOS ASCII art and tagline in
                                                       text_art() become our banner; the GPL header, the
                                                       credits and all logic stay as they are
  brand_boot.py ver       IN OUT [--version V]         initrd /scripts/00-ver: OS_TITLE and VER
  brand_boot.py installer IN OUT [--version V]         install.img /scripts/1-install: EFI and volume labels;
                                                       the UEFI boot loader choice offers GRUB only (rEFInd,
                                                       whose icons are other vendors' logos, is deleted from
                                                       install.img by remaster.sh)
  brand_boot.py grubtmpl  ANDROID_CFG OUT              install.img /grub2/efi/boot/android.cfg: the template
                                                       the installer copies to an installed system, made from
                                                       our live menu (desktop-os/boot/android.cfg), without
                                                       the live menu's entry for an installed system (on an
                                                       installed system it would start its own GRUB again)
Each command fails if the text it expects is not in the input (the base changed). The version is
--version (remaster.sh passes desktop-os/VERSION of its configuration), else desktop-os/VERSION.
VER also names the installed system's folder (android-<VER>), which the installer's upgrade finds.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import version as product_version  # noqa: E402

OS_TITLE = "Experience Desktop OS"
EFI_LABEL = "ExperienceDesktop"


def fail(msg):
    raise SystemExit(f"brand_boot: {msg}")


def sub_once(pattern, repl, text, what, flags=0):
    new, n = re.subn(pattern, repl, text, count=1, flags=flags)
    if n != 1:
        fail(f"expected text not found: {what}")
    return new


def brand_init(text, banner):
    if "\nEOF\n" in "\n" + banner + "\n" or "EOF" in banner.split("\n"):
        fail("banner must not contain a line 'EOF'")
    banner = banner.rstrip("\n")
    # text_art() { cat << "EOF" ... EOF }  ->  same function, our banner
    text = sub_once(r'(text_art\(\)\n\{\ncat << "EOF"\n)(.*?)(\nEOF\n\})',
                    lambda m: m.group(1) + banner + m.group(3), text, "text_art() heredoc", re.S)
    if "Blissful" in text:
        fail("BlissOS tagline still present")
    # informational lines that would read as if this were BlissOS: name the upstream honestly
    text = text.replace("# Visit BlissOS wiki for more info & solutions",
                        "# See the BlissOS (upstream base) wiki for more info & solutions")
    if "# Modified by BlissLabs & Contributors" not in text or "License: GNU Public License" not in text:
        fail("GPL header/credits missing")
    text = text.replace("# Modified by BlissLabs & Contributors\n",
                        "# Modified by BlissLabs & Contributors\n"
                        "# Banner changed for Experience Desktop OS (scripts/desktopos/brand_boot.py)\n", 1)
    return text


def brand_ver(text, os_ver=None):
    os_ver = product_version.check(os_ver) if os_ver else product_version.read()
    text = sub_once(r"^VER=.*$", f"VER={os_ver}", text, "VER=", re.M)
    text = sub_once(r"^OS_TITLE=.*$", f'OS_TITLE="{OS_TITLE}"', text, "OS_TITLE=", re.M)
    return text


def brand_installer(text, os_ver=None):
    os_ver = product_version.check(os_ver) if os_ver else product_version.read()
    text = sub_once(r'^EFI_LABEL="[^"]*"$', f'EFI_LABEL="{EFI_LABEL}"', text, "EFI_LABEL", re.M)
    text = sub_once(r'^INSTALL_LABEL="[^"]*"$', f'INSTALL_LABEL="{EFI_LABEL}"', text, "INSTALL_LABEL", re.M)
    text = sub_once(r'^BACK_TITLE="([^"]*)"$',
                    lambda m: f'BACK_TITLE="{OS_TITLE} {os_ver} installer - {m.group(1)}"', text, "BACK_TITLE", re.M)
    # UEFI: offer GRUB only. install_refind() stays in the script but can no longer be chosen.
    text = sub_once(r'(?m)^(\t+)printf "\\n\\"Grub2 EFI Bootloader\\"\n\\"\\"\\n\\"rEFInd Boot Manager\\" \\"\\"\\n" >> /tmp/efioptions\n'
                    r'\t+choose_efiboot "Choose EFI Boot" "[^"]*"\n',
                    lambda m: (m.group(1) + 'printf "\\n\\"Grub2 EFI Bootloader\\"\n\\"\\"\\n" >> /tmp/efioptions\n'
                               + m.group(1) + 'choose_efiboot "Choose EFI Boot" "Since you are using UEFI, the OS is '
                               'started by the Grub2 EFI Bootloader.\\n\\nSelect it, or opt for \'Skip\' \\\n'
                               'if you already have a boot solution in place."\n'),
                    text, "UEFI boot loader choice (GRUB or rEFInd)")
    if re.search(r'rEFInd Boot Manager\\" [^\n]*>> /tmp/efioptions', text):
        fail("rEFInd is still offered")
    return text


def grub_template(live_cfg):
    t = live_cfg
    t = sub_once(r"linux \$kd/kernel root=/dev/ram0 \$src \$@", "linux $kd/kernel CMDLINE $src $@", t, "linux line")
    t = sub_once(r'set title="Experience Desktop OS [0-9]+(?:\.[0-9]+){1,3} \$1"', 'set title="OS_TITLE VER $1"', t, "title line")
    # the live menu's entry for an installed system (and its comment) would chainload itself here
    t = sub_once(r'\n(?:#[^\n]*\n)*add_os_if_exists /EFI/ExperienceDesktop/\$\{grub\}\.efi "[^"]*" os\n', "\n", t,
                 "installed-system entry")
    # the installer substitutes the first VER/OS_TITLE/CMDLINE of each line; keep them out of comments
    for i, ln in enumerate(t.splitlines()):
        if ln.lstrip().startswith("#") and re.search(r"VER|OS_TITLE|CMDLINE", ln) and "WINDOWS_BIOS_ENTRY" not in ln:
            fail(f"template comment line {i + 1} contains an installer placeholder word")
    return t


def main(argv):
    if len(argv) < 3:
        fail(__doc__)
    cmd, src, dst = argv[0], argv[1], argv[2]
    ver = None
    if cmd in ("ver", "installer") and len(argv) > 3:
        if len(argv) != 5 or argv[3] != "--version":
            fail(f"usage: {cmd} IN OUT [--version V]")
        ver = argv[4]
    text = open(src, encoding="utf-8", errors="surrogateescape").read()
    if cmd == "init":
        if argv[3:5] != ["--banner", argv[4] if len(argv) > 4 else ""] or len(argv) != 5:
            fail("usage: init IN OUT --banner FILE")
        out = brand_init(text, open(argv[4], encoding="utf-8").read())
    elif cmd == "ver":
        out = brand_ver(text, ver)
    elif cmd == "installer":
        out = brand_installer(text, ver)
    elif cmd == "grubtmpl":
        out = grub_template(text)
    else:
        fail(f"unknown command {cmd}")
    with open(dst, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(out)


if __name__ == "__main__":
    main(sys.argv[1:])
