"""Build a small stand-in for the BlissOS 16.9.7 FOSS ISO and branding output (tests only).

Same layout as the real base: /kernel, /initrd.img (gzip newc cpio with the Android-x86 /init banner
function and scripts/00-ver), /install.img, /system.efs (EROFS holding an ext4 system.img whose files
carry security.selinux labels), /isolinux (real isolinux.bin, isohybrid MBR), /boot/grub/{grub.cfg,
efi.img,theme,fonts}, /efi/boot/{BOOTx64.EFI,android.cfg}, /.disk/info; BIOS + UEFI El Torito.
"""
import gzip
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import zipfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TOOLS = ("xorriso", "debugfs", "mke2fs", "e2fsck", "e2image", "mkfs.erofs", "fsck.erofs", "mksquashfs",
         "unsquashfs", "mformat", "mcopy", "mmd", "mdir", "xz")
ISOLINUX_BIN = "/usr/lib/ISOLINUX/isolinux.bin"
ISOHDPFX = "/usr/lib/ISOLINUX/isohdpfx.bin"
LABEL = "u:object_r:system_file:s0"
VENDOR_LABEL = "u:object_r:vendor_file:s0"

INIT = r'''#!/bin/busybox sh
#
# By Chih-Wei Huang <cwhuang@linux.org.tw>
# and Thorsten Glaser <tg@mirbsd.org>
#
# Modified by BlissLabs & Contributors
#
# License: GNU Public License
# We explicitely grant the right to use the scripts
# with Android-x86 project.
#

PATH=/sbin:/bin; export PATH

# ASCII art
text_art()
{
cat << "EOF"
  BLISS ART
===================================================
         Have A Truly Blissful Experience
===================================================
EOF
}

bliss_feature()
{
	if [ "$PC_MODE" -gt "0" ]; then
cat << "EOF"
# WARNING: PC_MODE will not work once Magisk or KernelSU modules are installed.
# Visit BlissOS wiki for more info & solutions
EOF
	fi
}
echo " Found at $1"
text_art
'''

INSTALLER = r'''#!/bin/busybox sh
#
# Modified by BlissLabs & Contributors
#
OS_TITLE=${OS_TITLE:-Android-x86}
BACK_TITLE="Made by Android-x86 Project, Modified by BlissLabs & Contributors"
EFI_LABEL="BlissOS"
INSTALL_LABEL="BlissOS"

install_refind()
{
	cp -R /refind/refind/refind_x64.efi efi/EFI/refind
}

install_efi()
{
		printf "\n\"Grub2 EFI Bootloader\"
\"\"\n\"rEFInd Boot Manager\" \"\"\n" >> /tmp/efioptions
		choose_efiboot "Choose EFI Boot" "Since you are using UEFI, we offer two boot options for the OS: \
rEFInd Boot Manager or Grub2 EFI Bootloader.\n\nPlease select the one you prefer, or opt for 'Skip' \
if you already have a boot solution in place."
		case "$choice" in
			*Grub2*)
				install_grub_efi $1
				;;
			*rEFInd*)
				install_refind $1
				;;
		esac
}
'''

FONTS_CUSTOMIZATION = '''<?xml version="1.0" encoding="utf-8"?>
<!-- licence header -->
<fonts-modification version="1">
    <!-- Kept -->
    <family customizationType="new-named-family" name="kept-sans">
        <font weight="400" style="normal">KeptSans-Regular.ttf</font>
    </family>
    <alias name="kept-sans-regular" to="kept-sans" weight="400" />

    <!-- Vendor -->
    <family customizationType="new-named-family" name="google-sans">
        <font weight="400" style="normal">GoogleSans-Regular.ttf
            <axis tag="wght" stylevalue="400" />
        </font>
        <font weight="400" style="italic">GoogleSans-Italic.ttf</font>
    </family>
    <alias name="google-sans-medium" to="google-sans" weight="500" />
    <family customizationType="new-named-family" name="mixed">
        <font weight="400" style="normal">KeptSans-Regular.ttf</font>
        <font weight="700" style="normal">SamsungOne-700.ttf</font>
    </family>
</fonts-modification>
'''

ANDROID_CFG = '''function add_entry {
	set title="BlissOS-16.9.7 2024-10-11 $1"
}
add_entry "$live" quiet
'''

ISOLINUX_CFG = '''default vesamenu.c32
timeout 600
menu title BlissOS-16.9.7 Live & Installation CD 2024-10-11
label livem
	menu label Live CD - ^Run BlissOS-16.9.7 without installation
	kernel /kernel
	append initrd=/initrd.img root=/dev/ram0 quiet SRC= DATA=
'''


def have_tools():
    missing = [t for t in TOOLS if not shutil.which(t)]
    for f in (ISOLINUX_BIN, ISOHDPFX):
        if not os.path.exists(f):
            missing.append(f)
    return missing


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def cpio(members):
    """gzip newc cpio from [(name, mode, data or None for dir)]."""
    out = io.BytesIO()
    ino = 1000

    def put(name, mode, data):
        nonlocal ino
        nb = name.encode() + b"\0"
        hdr = b"070701" + b"".join(b"%08x" % v for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nb), 0))
        out.write(hdr + nb + b"\0" * ((4 - (110 + len(nb)) % 4) % 4))
        out.write(data + b"\0" * ((4 - len(data) % 4) % 4))
        ino += 1

    for name, mode, data in members:
        put(name, mode, data if data is not None else b"")
    put("TRAILER!!!", 0, b"")
    return gzip.compress(out.getvalue(), mtime=0)


def png(path, w, h):
    """Minimal valid PNG (one colour)."""
    import zlib
    raw = b"".join(b"\0" + b"\x20\x40\x80" * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)


def stored_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for n, d in files:
            z.writestr(n, d)


SYSTEM_FILES = {
    "system/build.prop": (0o600, b"ro.build.version.release=13\nro.build.fingerprint=Android-x86/bliss_x86_64/x86_64:13/TQ3A.230901.001.C1/151:userdebug/test-keys\nro.control_privapp_permissions=enforce\nro.adb.secure=0\nro.debuggable=1\npersist.sys.usb.config=adb\n"),
    "system/system_ext/etc/build.prop": (0o644, b"# system_ext\npersist.sys.usb.config=adb\nro.system_ext.build.fingerprint=x\n"),
    "system/vendor/build.prop": (0o644, b"# vendor\npersist.sys.usb.config=adb\nro.adb.secure=0\nro.vendor.build.fingerprint=y\n"),
    "system/product/etc/fonts_customization.xml": (0o644, FONTS_CUSTOMIZATION.encode()),
    "system/product/fonts/KeptSans-Regular.ttf": (0o644, b"\0\1\0\0kept"),
    "system/media/bootanimation.zip": (0o644, None),
    "system/etc/permissions/platform.xml": (0o644, b"<permissions/>\n"),
    "system/system_ext/priv-app/Launcher3QuickStep/Launcher3QuickStep.apk": (0o644, b"PK\x03\x04launcher"),
    "system/system_ext/priv-app/BlissSystemUI/BlissSystemUI.apk": (0o644, b"PK\x03\x04sysui"),
    "system/system_ext/priv-app/Settings/Settings.apk": (0o644, b"PK\x03\x04settings"),
}


def build_system_img(work, img):
    root = os.path.join(work, "sysroot")
    os.makedirs(root)
    for rel, (mode, data) in SYSTEM_FILES.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if data is None:
            stored_zip(p, [("desc.txt", "1920 1080 30\n"), ("part0/00000.png", "x")])
        else:
            open(p, "wb").write(data)
        os.chmod(p, mode)
    # every path the real remove list names, so the strict "must exist" rule holds
    for ln in open(os.path.join(REPO, "desktop-os", "remove.txt")):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        p = os.path.join(root, ln.lstrip("/"))
        if ln.endswith((".ttf", ".otf")):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(b"\0\1\0\0font")
        elif ln.endswith(".xml"):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").write("<permissions/>\n")
        else:
            os.makedirs(os.path.join(p, "oat", "x86_64"), exist_ok=True)
            open(os.path.join(p, os.path.basename(p) + ".apk"), "wb").write(b"PK\x03\x04" + os.urandom(64))
            open(os.path.join(p, "oat", "x86_64", "x.odex"), "wb").write(b"odex")
    run("mke2fs", "-q", "-t", "ext4", "-O", "^has_journal,^metadata_csum,^64bit", "-b", "4096", "-I", "256",
        "-E", "root_owner=0:0", "-d", root, img, "48M")
    # owners and labels like the base (security.* xattrs cannot be set unprivileged on the host)
    lab = os.path.join(work, "label")
    open(lab, "wb").write(LABEL.encode() + b"\0")
    cmds = []
    for dp, ds, fs in os.walk(root):
        for n in ds + fs:
            rel = "/" + os.path.relpath(os.path.join(dp, n), root)
            cmds += [f"set_inode_field {rel} uid 0", f"set_inode_field {rel} gid 0",
                     f"ea_set -f {lab} {rel} security.selinux"]
    cmds.append(f"ea_set -f {lab} / security.selinux")
    vlab = os.path.join(work, "vlabel")       # a vendor file keeps its own label when edited
    open(vlab, "wb").write(VENDOR_LABEL.encode() + b"\0")
    cmds.append(f"ea_set -f {vlab} /system/vendor/build.prop security.selinux")
    script = os.path.join(work, "label.debugfs")
    open(script, "w").write("\n".join(cmds) + "\n")
    run("debugfs", "-w", "-f", script, img)
    run("e2fsck", "-fy", img) if subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode else None
    shutil.rmtree(root)


def build_base_iso(work, iso_path):
    """Return the iso path; work must be an empty directory."""
    t = os.path.join(work, "isotree")
    for d in ("isolinux", "boot/grub/theme", "boot/grub/fonts", "efi/boot", ".disk"):
        os.makedirs(os.path.join(t, d))
    open(os.path.join(t, "kernel"), "wb").write(b"\x7fMOCK-KERNEL" + b"\0" * 4096)
    open(os.path.join(t, "initrd.img"), "wb").write(cpio([
        ("bin", 0o40755, None), ("scripts", 0o40755, None),
        ("init", 0o100750, INIT.encode()), ("scripts/00-ver", 0o100644, b"VER=2024-10-11\nOS_TITLE=BlissOS-16.9.7\n"),
        ("bin/busybox", 0o100755, b"\x7fELF-busybox")]))
    open(os.path.join(t, "install.img"), "wb").write(cpio([
        ("scripts", 0o40755, None), ("grub2", 0o40755, None), ("grub2/efi", 0o40755, None),
        ("grub2/efi/boot", 0o40755, None),
        ("scripts/1-install", 0o100644, INSTALLER.encode()),
        ("grub2/efi/boot/android.cfg", 0o100644, ANDROID_CFG.encode()),
        ("refind", 0o40755, None), ("refind/refind", 0o40755, None), ("refind/refind/icons", 0o40755, None),
        ("refind/refind/icons/os_mac.png", 0o100644, b"\x89PNG-vendor"),
        ("refind/refind/refind_x64.efi", 0o100644, b"MZ-refind"),
        ("bin", 0o40755, None), ("bin/sgdisk", 0o100755, b"\x7fELF-sgdisk")]))
    efs = os.path.join(work, "efsroot")
    os.makedirs(efs)
    build_system_img(work, os.path.join(efs, "system.img"))
    open(os.path.join(efs, "system_image_info.txt"), "w").write("fs_type=ext4\n")
    run("mkfs.erofs", "-zlz4", os.path.join(t, "system.efs"), efs)
    shutil.rmtree(efs)
    shutil.copy(ISOLINUX_BIN, os.path.join(t, "isolinux", "isolinux.bin"))
    open(os.path.join(t, "isolinux", "vesamenu.c32"), "wb").write(b"c32")
    open(os.path.join(t, "isolinux", "isolinux.cfg"), "w").write(ISOLINUX_CFG)
    png(os.path.join(t, "isolinux", "android-x86.png"), 64, 48)
    png(os.path.join(t, "isolinux", "android-x86_480p.png"), 64, 48)
    open(os.path.join(t, "boot/grub/grub.cfg"), "w").write("set timeout=30\nsource /efi/boot/android.cfg\n")
    open(os.path.join(t, "boot/grub/theme/theme.txt"), "w").write("# base theme\n")
    png(os.path.join(t, "boot/grub/theme/icons-ubuntu.png"), 8, 8)
    open(os.path.join(t, "boot/grub/fonts/dejavu_14.pf2"), "wb").write(b"PFF2")
    open(os.path.join(t, "efi/boot/android.cfg"), "w").write(ANDROID_CFG)
    open(os.path.join(t, "efi/boot/BOOTx64.EFI"), "wb").write(b"MZ-shim")
    open(os.path.join(t, ".disk/info"), "w").write("Android-x86")
    efi = os.path.join(t, "boot/grub/efi.img")
    run("mformat", "-C", "-f", "1440", "-i", efi, "::")
    run("mmd", "-i", efi, "::/efi", "::/efi/boot")
    run("mcopy", "-i", efi, os.path.join(t, "efi/boot/BOOTx64.EFI"), "::/efi/boot/BOOTx64.EFI")
    run("xorriso", "-as", "mkisofs", "-o", iso_path, "-V", "BlissOS-16.9.7 (x86_64)", "-R", "-J",
        "-isohybrid-mbr", ISOHDPFX, "-c", "isolinux/boot.cat", "-b", "isolinux/isolinux.bin", "-no-emul-boot",
        "-boot-load-size", "4", "-boot-info-table", "-eltorito-alt-boot", "-e", "boot/grub/efi.img",
        "-no-emul-boot", "-isohybrid-gpt-basdat", t)
    shutil.rmtree(t)
    return iso_path


def write_lock(path, iso):
    h = hashlib.sha256(open(iso, "rb").read()).hexdigest()
    with open(path, "w") as f:
        f.write("format=1\nname=mock-bliss.iso\nurl=https://example.invalid/mock-bliss.iso\n"
                f"bytes={os.path.getsize(iso)}\nsha256={h}\nversion=16.9.7\nandroid=13\n"
                "base_label=BlissOS-16.9.7-foss-20241011\nkernel_release=6.1.112-gloria-xanmod1\n"
                "kernel_source_url=https://github.com/android-generic/kernel_common\n"
                "kernel_source_ref=874e123a2f570d0a99a976cfda74c25600fe2c14\nkernel_source_branch=hm/gloria\n")
        # the other source pins as the real lock has them
        for ln in open(os.path.join(REPO, "desktop-os", "base.lock")):
            if ln.startswith(("kernelsu_source_", "installer_source_", "manifest_")):
                f.write(ln)


def build_branding(out):
    os.makedirs(os.path.join(out, "grub", "theme"))
    os.makedirs(os.path.join(out, "isolinux"))
    os.makedirs(os.path.join(out, "media"))
    open(os.path.join(out, "grub/theme/theme.txt"), "w").write('title-text: ""\ndesktop-color: "#101828"\n')
    png(os.path.join(out, "grub/theme/background.png"), 32, 24)
    png(os.path.join(out, "isolinux/android-x86.png"), 64, 48)
    png(os.path.join(out, "isolinux/android-x86_480p.png"), 64, 48)
    stored_zip(os.path.join(out, "media/bootanimation.zip"),
               [("desc.txt", "1920 1080 30\np 0 0 part0\n"), ("part0/00000.png", "experience-frame")])
    v = open(os.path.join(REPO, "desktop-os", "VERSION")).read().strip()
    open(os.path.join(out, "banner.txt"), "w").write(f"  EXPERIENCE DESKTOP OS {v}\n  (mock banner)\n")
    open(os.path.join(out, "info.txt"), "w").write(f"Experience Desktop OS {v} x86_64\n")


def build_config(dst):
    """Copy desktop-os/ and make sure the shell's allow-list exists (the shell work may not be merged yet)."""
    shutil.copytree(os.path.join(REPO, "desktop-os"), dst)
    pp = os.path.join(dst, "overlay/system/etc/permissions/privapp-permissions-com.experience.desktopos.xml")
    if not os.path.exists(pp):
        os.makedirs(os.path.dirname(pp), exist_ok=True)
        open(pp, "w").write('<permissions>\n  <privapp-permissions package="com.experience.desktopos">\n'
                            '  </privapp-permissions>\n</permissions>\n')
    sc = os.path.join(dst, "overlay/system/etc/sysconfig/mock-experience-desktopos.xml")
    os.makedirs(os.path.dirname(sc), exist_ok=True)
    open(sc, "w").write("<config/>\n")
    return dst


def build_apks(dst, config):
    os.makedirs(dst)
    names = []
    for ln in open(os.path.join(config, "apps.txt")):
        ln = ln.split("#", 1)[0].strip()
        if ln:
            name = ln.split()[2]
            stored_zip(os.path.join(dst, name + ".apk"), [("AndroidManifest.xml", name), ("classes.dex", "dex")])
            names.append(name)
    return names


def apps(config):
    rows = []
    for ln in open(os.path.join(config, "apps.txt")):
        ln = ln.split("#", 1)[0].strip()
        if ln:
            rows.append(ln.split())
    return rows


if __name__ == "__main__":
    import sys
    w = sys.argv[1]
    os.makedirs(w, exist_ok=True)
    build_base_iso(os.path.join(w), os.path.join(w, "base.iso"))
    print(json.dumps({"iso": os.path.join(w, "base.iso")}))
