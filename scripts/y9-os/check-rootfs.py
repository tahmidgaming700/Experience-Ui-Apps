#!/usr/bin/env python3
"""Check an Altura OS Mobile (Y9) root filesystem tree (and optionally its images), design 5.3.

    check-rootfs.py --root <tree> [--image rootfs.img] [--home home.img]
                    [--resolution resolution.json] [--out rootfs-check.json] [--allow-missing]

Every check is recorded in the JSON output with status pass/fail/warn and a detail string.
Exit status 0 only when no check failed. Standard library only (plus dumpe2fs, e2fsck and
debugfs from e2fsprogs for the image checks). Never modifies the tree.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONF = os.path.join(REPO, "mobile", "y9-os", "rootfs")
LOCK = os.path.join(CONF, "droidian.lock")

PLACEHOLDER_VERSION = "99:0+altura1"
ROOTFS_SIZE = 6 * 1024 ** 3
HOME_SIZE = 2 * 1024 ** 3
CONTENT_LIMIT = 4_500_000_000
UID = 32011
# ext4 features Linux 4.9 cannot mount (or that we keep off for it)
FORBIDDEN_FEATURES = {"metadata_csum", "64bit", "orphan_file", "metadata_csum_seed", "ea_inode",
                      "large_dir", "casefold", "verity", "stable_inodes", "fast_commit",
                      "orphan_present"}
FORBIDDEN_TOOLS = ["mkfs.f2fs", "fsck.f2fs", "resize.f2fs", "parted", "sgdisk", "gdisk",
                   "flash-bootimage", "blkdiscard", "wipefs", "sfdisk", "fdisk", "cfdisk"]
BIN_DIRS = ["usr/sbin", "usr/bin", "sbin", "bin", "usr/local/sbin", "usr/local/bin"]
REAL_FLASHER_FILES = ["usr/sbin/flash-bootimage",
                      "etc/kernel/bootimage_postinst.d/zz-flash-bootimage"]
# Editions. The KDE Plasma Mobile shell HARD-depends on udisks2 and parted — this is an
# all-hard-Depends chain, standard KDE, not something we add for partitioning:
#     plasma-mobile/plasma-nano -> plasma-workspace -> udisks2 -> parted
# so the Plasma edition cannot exist without them. The Phosh edition never pulls them and stays
# STRICT: they remain in exclude.txt and the three checks below still FAIL for Phosh. On Plasma
# (ALTURA_EDITION=plasma) they are tolerated here and mitigated by the udisks storage-hiding rules
# already shipped in the overlay (etc/udev/rules.d/61-altura-y9-hide-internal.rules sets
# UDISKS_IGNORE=1 on internal storage; etc/polkit-1/rules.d/10-altura-y9-udisks.rules blocks the
# udisks modify/format/mount actions). The Plasma image is structure/QEMU-only (boot_tested=false).
EDITIONS = ("phosh", "plasma")
PLASMA_HARD_DEP_PACKAGES = {"udisks2", "parted"}
PLASMA_HARD_DEP_TOOLS = {"parted"}  # /sbin/parted, /usr/sbin/parted ship with the parted package
MASKS = ["etc/systemd/system/android-mount.service",
         "etc/systemd/system/phosh.service",
         "etc/systemd/system/android-service@hwcomposer.service.d/20-phosh.conf",
         "etc/systemd/system-generators/systemd-gpt-auto-generator"]
ENABLED = {
    "etc/systemd/system/sysinit.target.wants/altura-y9-store-config.service": "altura-y9-store-config.service",
    "etc/systemd/system/multi-user.target.wants/altura-y9-password.service": "altura-y9-password.service",
    "etc/systemd/system/multi-user.target.wants/altura-y9-usbnet.service": "altura-y9-usbnet.service",
    "etc/systemd/system/multi-user.target.wants/altura-y9-logs-final.service": "altura-y9-logs-final.service",
    "etc/systemd/system/multi-user.target.wants/altura-y9-boot-ok.service": "altura-y9-boot-ok.service",
    "etc/systemd/system/multi-user.target.wants/altura-boottest.service": "altura-boottest.service",
    "etc/systemd/system/multi-user.target.wants/ssh.service": "ssh.service",
    "etc/systemd/system/timers.target.wants/altura-y9-logs.timer": "altura-y9-logs.timer",
    "etc/systemd/system/graphical.target.wants/altura-mobile-session.service": "altura-mobile-session.service",
    "etc/systemd/system/lxc@android.service.requires/altura-y9-lxc-rules.service": "altura-y9-lxc-rules.service",
    "etc/systemd/system/lxc@android.service.requires/altura-y9-android-mount.service": "altura-y9-android-mount.service",
}
REQUIRED_UNITS = ["altura-y9-store-config.service", "altura-y9-password.service", "altura-safe.target",
                  "altura-y9-lxc-rules.service", "altura-y9-android-mount.service",
                  "altura-y9-usbnet.service", "altura-y9-logs.service", "altura-y9-logs.timer",
                  "altura-y9-logs-final.service", "altura-y9-boot-ok.service",
                  "altura-mobile-session.service", "altura-boottest.service"]
OS_RELEASE = {"NAME": "Altura OS Mobile", "VERSION": "1.1 (Y9, experimental)", "ID": "altura-mobile",
              "ID_LIKE": "debian", "VARIANT_ID": "y9", "VERSION_ID": "1.1",
              "HOME_URL": "https://github.com/tahmidgaming700/Experience-Ui-Apps"}
INCLUDE_LINE = "lxc.include = /etc/altura-y9/lxc-android-blockdev.conf"
AUDIT_PATTERNS = {
    "by-partlabel": re.compile(r"by-partlabel"),
    "by-name": re.compile(r"by-name"),
    "bootdevice": re.compile(r"bootdevice"),
    "mmcblk": re.compile(r"mmcblk"),
    "dev-sd": re.compile(r"/dev/sd"),
    "dd-of": re.compile(r"\bdd\b[^\n]*\bof="),
    "mkfs": re.compile(r"\bmkfs"),
    "fsck": re.compile(r"\bfsck"),
    "resize": re.compile(r"\bresize"),
    "blkdiscard": re.compile(r"blkdiscard"),
    "sgdisk": re.compile(r"sgdisk"),
    "parted": re.compile(r"\bparted\b"),
    "flash": re.compile(r"\bflash", re.IGNORECASE),
}
AUDIT_DIRS = ["usr/lib/systemd/system", "usr/lib/systemd/user", "usr/lib/systemd/system-generators",
              "lib/systemd/system", "etc/systemd", "usr/lib/udev/rules.d", "lib/udev/rules.d",
              "etc/udev/rules.d", "etc/kernel", "var/lib/dpkg/info"]
MAINT_SUFFIXES = (".preinst", ".postinst", ".prerm", ".postrm", ".config")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico", ".svg", ".tga", ".xpm"}
IMAGE_ALLOWED_UNOWNED = ["usr/share/altura/*", "usr/share/icons/hicolor/*/apps/altura.png",
                         "usr/share/icons/hicolor/scalable/apps/altura.svg"]


# ---------------------------------------------------------------- parsers (unit-tested)

def parse_lock(path=LOCK):
    """Return (settings dict, pins dict name -> (version, sha256))."""
    settings, pins = {}, {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
            if m:
                settings[m.group(1)] = m.group(2)
                continue
            m = re.match(r"^([a-z0-9][a-z0-9.+-]*)=(\S+) ([0-9a-f]{64})$", line)
            if not m:
                raise ValueError(f"droidian.lock: bad line: {line}")
            if m.group(1) in pins:
                raise ValueError(f"droidian.lock: duplicate pin {m.group(1)}")
            pins[m.group(1)] = (m.group(2), m.group(3))
    return settings, pins


def parse_list(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if line:
                out.append(line.split()[0])
    return out


def parse_dpkg_status(text):
    """Installed packages: name -> version (Status ... installed only)."""
    pkgs = {}
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line and not line[0].isspace() and ":" in line:
                k, v = line.split(":", 1)
                fields[k] = v.strip()
        if fields.get("Package") and fields.get("Status", "").endswith(" installed"):
            pkgs[fields["Package"]] = fields.get("Version", "")
    return pkgs


def parse_diversions(text):
    """dpkg diversions file: groups of 3 lines (path, diverted-to, package; ':' = local)."""
    lines = text.splitlines()
    out = {}
    for i in range(0, len(lines) - 2, 3):
        out[lines[i]] = (lines[i + 1], lines[i + 2])
    return out


def parse_unit(text):
    """Very small systemd unit parser: list of (section, key, value) in order."""
    out, section = [], None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            out.append((section, k.strip(), v.strip()))
    return out


def unit_dirs(root):
    """systemd system unit search path, highest priority first (offline view)."""
    dirs = ["etc/systemd/system", "run/systemd/system", "usr/local/lib/systemd/system",
            "usr/lib/systemd/system"]
    lib = os.path.join(root, "lib")
    if os.path.isdir(lib) and not os.path.islink(lib):
        dirs.append("lib/systemd/system")
    return [os.path.join(root, d) for d in dirs]


def is_masked_link(path):
    return os.path.islink(path) and os.readlink(path) == "/dev/null"


def effective_unit(root, name):
    """Merge the unit file and its drop-ins as systemd would (offline).

    Returns (entries, files) where entries is the merged (section, key, value) list and files
    the paths used. For template instances the template file and both drop-in dir names are used.
    A drop-in in a higher-priority dir hides a same-named one in a lower dir; a drop-in that is a
    /dev/null symlink masks it."""
    dirs = unit_dirs(root)
    names = [name]
    m = re.match(r"^([^@]+@)([^.]*)(\.[a-z]+)$", name)
    if m:
        names.append(m.group(1) + m.group(3))  # template
    main = None
    for d in dirs:
        for n in names:
            p = os.path.join(d, n)
            if os.path.lexists(p):
                main = p
                break
        if main:
            break
    files, entries = [], []
    if main and not is_masked_link(main):
        with open(main, encoding="utf-8", errors="replace") as f:
            entries.extend(parse_unit(f.read()))
        files.append(main)
    dropins = {}
    # lowest priority first so that higher-priority dirs replace same-named drop-ins
    for d in reversed(dirs):
        for n in reversed(names):  # template drop-ins first, instance ones override
            dd = os.path.join(d, n + ".d")
            if not os.path.isdir(dd):
                continue
            for fn in os.listdir(dd):
                if fn.endswith(".conf"):
                    dropins[fn] = os.path.join(dd, fn)
    for fn in sorted(dropins):
        p = dropins[fn]
        if is_masked_link(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            entries.extend(parse_unit(f.read()))
        files.append(p)
    return entries, files


def unit_values(entries, section, key):
    """List-valued setting with systemd's empty-assignment reset."""
    vals = []
    for s, k, v in entries:
        if s == section and k == key:
            if v == "":
                vals = []
            else:
                vals.extend(v.split())
    return vals


def parse_audit_allow(path):
    rules = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split(None, 2)
            if len(parts) < 3:
                raise ValueError(f"audit-allow.txt: needs <path glob> <pattern> <reason>: {line}")
            if parts[1] not in AUDIT_PATTERNS:
                raise ValueError(f"audit-allow.txt: unknown pattern {parts[1]}")
            rules.append((parts[0], parts[1], parts[2]))
    return rules


def audit_allowed(rules, path, pattern):
    for glob, pat, reason in rules:
        if pat == pattern and fnmatch.fnmatchcase(path, glob):
            return reason
    return None


def parse_os_release(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r'^([A-Z_]+)=(.*)$', line.strip())
        if m:
            v = m.group(2)
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[m.group(1)] = v
    return out


def resolve_in_root(root, rel, depth=0):
    """Follow symlinks inside a root tree (absolute targets are taken relative to root).
    Return the real path in the tree, or None when it does not exist or loops."""
    path = os.path.join(root, rel.lstrip("/"))
    if depth > 20 or not os.path.lexists(path):
        return None
    if os.path.islink(path):
        target = os.readlink(path)
        if not target.startswith("/"):
            target = os.path.join("/", os.path.dirname(rel.lstrip("/")), target)
        return resolve_in_root(root, os.path.normpath(target), depth + 1)
    return path


PHOSH_SESSION = "usr/share/gnome-session/sessions/phosh.session"
PHOSH_SESSION_FILES = ["usr/bin/gnome-session", "usr/libexec/gnome-session-binary",
                       "usr/share/glib-2.0/schemas/org.gnome.SessionManager.gschema.xml"]
SESSION_COMPONENT_DIRS = ["etc/xdg/autostart", "usr/share/applications",
                          "usr/share/gnome/autostart", "usr/share/gnome-session/autostart"]


def phosh_session_missing(root):
    """What /usr/bin/phosh-session ('gnome-session --session=phosh') needs and the tree lacks:
    the gnome-session binaries and schema, and a .desktop file for every RequiredComponent."""
    missing = [f for f in PHOSH_SESSION_FILES if resolve_in_root(root, f) is None]
    sess = resolve_in_root(root, PHOSH_SESSION)
    if sess is None:
        return missing + [PHOSH_SESSION]
    comps = []
    with open(sess, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("RequiredComponents="):
                comps = [c for c in line.split("=", 1)[1].strip().split(";") if c]
    if not comps:
        missing.append(PHOSH_SESSION + " (no RequiredComponents)")
    for c in comps:
        if not any(resolve_in_root(root, f"{d}/{c}.desktop") for d in SESSION_COMPONENT_DIRS):
            missing.append(c + ".desktop")
    return missing


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- checker

class Checker:
    def __init__(self, root, allow_missing=False, edition="phosh"):
        self.root = os.path.abspath(root)
        self.allow_missing = allow_missing
        # Unknown editions are treated as the strict Phosh default; only "plasma" relaxes anything.
        self.edition = edition if edition in EDITIONS else "phosh"
        self.plasma = self.edition == "plasma"
        self.checks = {}
        self.extra = {}

    def p(self, rel):
        return os.path.join(self.root, rel.lstrip("/"))

    def rec(self, name, ok, detail="", warn=False):
        status = "pass" if ok else ("warn" if warn else "fail")
        self.checks[name] = {"status": status, "detail": detail}

    def read(self, rel):
        with open(self.p(rel), encoding="utf-8", errors="replace") as f:
            return f.read()

    def run_all(self):
        steps = [self.c_pins, self.c_excluded, self.c_placeholder, self.c_tools, self.c_masks,
                 self.c_hwcomposer, self.c_phosh_session, self.c_divert, self.c_lxc, self.c_units,
                 self.c_generator,
                 self.c_os_release, self.c_android_image, self.c_overlay, self.c_installed_by_path,
                 self.c_user, self.c_dirs, self.c_apt, self.c_cleanup, self.c_images_unowned,
                 self.c_content_size, self.c_audit]
        for s in steps:
            try:
                s()
            except Exception as e:  # a crashing check is a failed check
                self.rec(s.__name__[2:], False, f"exception: {e!r}")

    # -- packages
    def status(self):
        if not hasattr(self, "_status"):
            self._status = parse_dpkg_status(self.read("var/lib/dpkg/status"))
        return self._status

    def c_pins(self):
        settings, pins = parse_lock()
        st = self.status()
        bad = [f"{n}: installed {st.get(n, 'none')}, pinned {v}" for n, (v, _) in pins.items()
               if st.get(n) != v]
        self.rec("pins", not bad, "; ".join(bad) or f"{len(pins)} pins match")
        self.extra["package_count"] = len(st)
        ks = os.path.join(CONF, settings["KEYRING"])
        img_key = self.p("usr/share/keyrings/altura-droidian-snapshots.gpg")
        ok = os.path.isfile(img_key) and sha256_file(img_key) == settings["KEYRING_SHA256"] == sha256_file(ks)
        self.rec("keyring", ok, "image keyring matches the lock" if ok else "keyring missing or differs")

    def c_excluded(self):
        st = self.status()
        pats = parse_list(os.path.join(CONF, "exclude.txt"))
        hits = sorted(n for n in st for pt in pats if fnmatch.fnmatchcase(n, pt))
        tolerated = []
        if self.plasma:
            # udisks2/parted are unavoidable KDE Plasma hard deps; keep failing on anything else.
            tolerated = [n for n in hits if n in PLASMA_HARD_DEP_PACKAGES]
            hits = [n for n in hits if n not in PLASMA_HARD_DEP_PACKAGES]
        detail = ", ".join(hits) or "none installed"
        if tolerated:
            detail += f"; plasma KDE hard deps tolerated: {', '.join(tolerated)}"
        self.rec("excluded_packages", not hits, detail)

    def c_placeholder(self):
        v = self.status().get("flash-bootimage")
        present = [f for f in REAL_FLASHER_FILES if os.path.lexists(self.p(f))]
        ok = v == PLACEHOLDER_VERSION and not present
        self.rec("flash_bootimage_placeholder", ok,
                 f"version {v}; real flasher files present: {present or 'none'}")

    def c_tools(self):
        found = []
        for d in BIN_DIRS:
            for t in FORBIDDEN_TOOLS:
                # parted ships with the KDE Plasma hard dep of the same name; tolerated on Plasma.
                if self.plasma and t in PLASMA_HARD_DEP_TOOLS:
                    continue
                if os.path.lexists(self.p(os.path.join(d, t))):
                    found.append(f"/{d}/{t}")
        if os.path.lexists(self.p("eng")):
            found.append("/eng")
        self.rec("no_partition_tools", not found, ", ".join(sorted(set(found))) or "none")

    # -- units
    def c_masks(self):
        bad = [m for m in MASKS if not is_masked_link(self.p(m))]
        self.rec("masks", not bad, "not masked: " + ", ".join(bad) if bad else "all masked")

    def c_hwcomposer(self):
        entries, files = effective_unit(self.root, "android-service@hwcomposer.service")
        binds = unit_values(entries, "Unit", "BindsTo")
        ok = bool(files) and "phosh.service" not in binds
        self.rec("hwcomposer_no_bindsto_phosh", ok,
                 f"BindsTo={binds}; files: {[os.path.relpath(f, self.root) for f in files]}")

    def c_phosh_session(self):
        missing = phosh_session_missing(self.root)
        self.rec("phosh_session_deps", not missing,
                 "missing: " + ", ".join(missing) if missing else "gnome-session and every phosh component present")

    def c_units(self):
        missing = [u for u in REQUIRED_UNITS if not os.path.isfile(self.p("usr/lib/systemd/system/" + u))]
        disabled = [l for l, u in ENABLED.items() if not os.path.lexists(self.p(l))]
        dt = self.p("etc/systemd/system/default.target")
        default = os.readlink(dt) if os.path.islink(dt) else None
        guard = self.p("etc/systemd/system/lxc@android.service.d/10-altura-guard.conf")
        guard_ok = os.path.isfile(guard) and \
            "ExecCondition=/usr/libexec/altura-y9/container-guard" in open(guard).read()
        ok = not missing and not disabled and default is not None and \
            default.endswith("graphical.target") and guard_ok
        self.rec("units", ok, f"missing: {missing}; not enabled: {disabled}; default.target -> {default}; "
                              f"guard drop-in: {guard_ok}")
        polkit = self.p("etc/polkit-1/rules.d/10-altura-y9-udisks.rules")
        self.rec("polkit_udisks_rule", os.path.isfile(polkit), "")
        bc = self.p("etc/polkit-1/rules.d/10-altura-y9-bootctl.rules")
        self.rec("polkit_bootctl_rule", os.path.isfile(bc) and
                 '"/usr/libexec/altura-y9/bootctl android"' in open(bc).read(),
                 "Restart into Android needs it (the phone session has no polkit agent)")
        jd = self.p("etc/systemd/journald.conf.d/50-altura-y9.conf")
        self.rec("journald_volatile", os.path.isfile(jd) and "Storage=volatile" in open(jd).read(), "")

    def c_generator(self):
        gen = self.p("usr/lib/systemd/system-generators/altura-y9-mode-generator")
        if not os.access(gen, os.X_OK):
            self.rec("generator_early_dir", False, "generator missing or not executable")
            return
        text = open(gen).read()
        static_ok = re.search(r"early=\$\{2", text) is not None
        with tempfile.TemporaryDirectory() as t:
            fake = os.path.join(t, "root")
            os.makedirs(os.path.join(fake, "run", "altura"))
            with open(os.path.join(fake, "run", "altura", "boot.env"), "w") as f:
                f.write("ALTURA_BOOT_MODE=safe\n")
            dirs = [os.path.join(t, d) for d in ("normal", "early", "late")]
            env = dict(os.environ, ALTURA_Y9_TEST_ROOT=fake)
            r = subprocess.run(["bash", gen] + dirs, env=env, capture_output=True, text=True)
            link = os.path.join(dirs[1], "default.target")
            run_ok = r.returncode == 0 and os.path.islink(link) and \
                os.readlink(link).endswith("altura-safe.target") and \
                not os.path.exists(dirs[0]) and not os.path.exists(dirs[2])
        self.rec("generator_early_dir", static_ok and run_ok,
                 f"static argv[2]: {static_ok}; safe-mode run writes only the early dir: {run_ok}")

    # -- container
    def c_divert(self):
        div = parse_diversions(self.read("var/lib/dpkg/diversions"))
        d = div.get("/usr/sbin/mount-android.sh")
        stub = self.p("usr/share/altura-y9/mount-android.sh.stub")
        cur = self.p("usr/sbin/mount-android.sh")
        stub_ok = os.path.isfile(stub) and os.path.isfile(cur) and sha256_file(stub) == sha256_file(cur)
        ok = d is not None and d[1] == ":" and stub_ok and os.path.isfile(self.p(d[0]))
        self.rec("mount_android_diverted", ok, f"diversion {d}; stub installed: {stub_ok}")

    def c_lxc(self):
        conf = self.read("var/lib/lxc/android/config").splitlines()
        rules = self.read("etc/altura-y9/lxc-android-blockdev.conf").splitlines()
        ok = INCLUDE_LINE in conf and "lxc.cgroup.devices.deny = b *:* w" in rules and \
            "lxc.include = /run/altura/lxc-blockdev-wholedisk.conf" in rules
        self.rec("lxc_include", ok, "include line and device rules present" if ok else "missing")

    def c_android_image(self):
        img = self.p("var/lib/lxc/android/android-rootfs.img")
        size = os.path.getsize(img) if os.path.isfile(img) else 0
        _, pins = parse_lock()
        v = self.status().get("android-system-gsi-28")
        ok = size > 100 * 1024 * 1024 and v == pins["android-system-gsi-28"][0]
        self.rec("android_image", ok, f"size {size}, android-system-gsi-28 {v}")
        self.extra["android_image"] = {"size": size, "version": v,
                                       "deb_sha256": pins["android-system-gsi-28"][1]}

    # -- files we install
    def c_overlay(self):
        base = os.path.join(CONF, "overlay")
        bad = []
        for d, _, names in os.walk(base):
            for n in names:
                src = os.path.join(d, n)
                rel = os.path.relpath(src, base)
                dst = self.p(rel)
                if not os.path.isfile(dst) or sha256_file(dst) != sha256_file(src):
                    bad.append(rel)
                elif (os.stat(src).st_mode & 0o111) and not (os.stat(dst).st_mode & 0o111):
                    bad.append(rel + " (not executable)")
        self.rec("overlay_installed", not bad, ", ".join(bad) or "all overlay files present and identical")

    def c_installed_by_path(self):
        pairs = [("mobile/y9-os/initramfs/lib/usbnet.sh", "usr/libexec/altura-y9/usbnet.sh"),
                 ("mobile/y9-os/qemu/boottest", "usr/libexec/altura-y9/boottest")]
        bad = []
        for src, dst in pairs:
            s, t = os.path.join(REPO, src), self.p(dst)
            if not os.path.isfile(t) or (os.path.isfile(s) and sha256_file(s) != sha256_file(t)):
                bad.append(dst)
        self.rec("usbnet_and_boottest", not bad, ", ".join(bad) or "installed",
                 warn=self.allow_missing)

    def c_user(self):
        pw = [l.split(":") for l in self.read("etc/passwd").splitlines() if l.startswith("altura:")]
        sh = [l.split(":") for l in self.read("etc/shadow").splitlines() if l.startswith(("altura:", "root:"))]
        ok_pw = bool(pw) and pw[0][2] == str(UID) and pw[0][3] == str(UID)
        locked = {s[0]: s[1].startswith("!") or s[1] in ("*", "!") for s in sh}
        groups = [l.split(":")[0] for l in self.read("etc/group").splitlines()
                  if "altura" in l.split(":")[3].split(",")]
        ok = ok_pw and locked.get("altura") and locked.get("root") and "sudo" in groups
        self.rec("user_altura", bool(ok), f"uid/gid 32011: {ok_pw}; locked: {locked}; groups: {groups}")

    def c_dirs(self):
        bad = []
        h = self.p("home/altura")
        if not os.path.isdir(h) or os.stat(h).st_uid != UID:
            bad.append("/home/altura (missing or not owned by 32011)")
        s = self.p("altura/store")
        if not os.path.isdir(s) or stat.S_IMODE(os.stat(s).st_mode) != 0o700:
            bad.append("/altura/store (missing or not 0700)")
        for d in ("var/lib/altura/android-data", "var/lib/altura/android-cache"):
            if not os.path.isdir(self.p(d)):
                bad.append("/" + d)
        self.rec("dirs", not bad, ", ".join(bad) or "present")

    def c_os_release(self):
        osr = parse_os_release(self.read("usr/lib/os-release"))
        bad = [f"{k}={osr.get(k)!r}" for k, v in OS_RELEASE.items() if osr.get(k) != v]
        link = self.p("etc/os-release")
        ok_link = os.path.islink(link) and os.readlink(link).endswith("usr/lib/os-release")
        self.rec("os_release", not bad and ok_link, "; ".join(bad) or "fields match")

    def c_apt(self):
        bad = []
        if os.path.exists(self.p("etc/apt/sources.list")):
            bad.append("/etc/apt/sources.list still present")
        lst = self.p("etc/apt/sources.list.d")
        for n in sorted(os.listdir(lst)) if os.path.isdir(lst) else []:
            text = open(os.path.join(lst, n), errors="replace").read()
            if "file:" in text or "trusted=yes" in text:
                bad.append(f"{n}: local or untrusted source")
        if not os.path.isfile(self.p("etc/apt/preferences.d/altura-y9-no-bootimage")):
            bad.append("apt preference missing")
        self.rec("apt_sources", not bad, ", ".join(bad) or "snapshot source only, preference present")

    def c_cleanup(self):
        keys = [n for n in os.listdir(self.p("etc/ssh")) if n.startswith("ssh_host_")] \
            if os.path.isdir(self.p("etc/ssh")) else []
        mid = self.p("etc/machine-id")
        mid_ok = os.path.isfile(mid) and os.path.getsize(mid) == 0
        self.rec("cleanup", not keys and mid_ok, f"ssh host keys: {keys}; machine-id empty: {mid_ok}")

    def owned_files(self):
        owned = set()
        info = self.p("var/lib/dpkg/info")
        for n in os.listdir(info):
            if n.endswith(".list"):
                with open(os.path.join(info, n), errors="replace") as f:
                    owned.update(l.rstrip("\n").lstrip("/") for l in f)
        return owned

    def c_images_unowned(self):
        owned = self.owned_files()
        bad = []
        skip = {"proc", "sys", "dev", "run", "tmp"}
        for d, dirs, names in os.walk(self.root):
            rel_d = os.path.relpath(d, self.root)
            if rel_d == ".":
                dirs[:] = [x for x in dirs if x not in skip]
            for n in names:
                if os.path.splitext(n)[1].lower() not in IMAGE_EXT:
                    continue
                rel = os.path.normpath(os.path.join(rel_d, n))
                if rel in owned or ("usr/" + rel) in owned:
                    continue
                if rel.startswith("usr/") and rel[4:] in owned:
                    continue
                if any(fnmatch.fnmatchcase(rel, g) for g in IMAGE_ALLOWED_UNOWNED):
                    continue
                bad.append(rel)
        self.rec("no_foreign_images", not bad, ", ".join(bad[:20]) or "only package files and Altura artwork")

    def c_content_size(self):
        total = 0
        skip = {"proc", "sys", "dev", "run", "tmp"}
        for d, dirs, names in os.walk(self.root):
            if os.path.relpath(d, self.root) == ".":
                dirs[:] = [x for x in dirs if x not in skip]
            for n in names:
                try:
                    total += os.lstat(os.path.join(d, n)).st_size
                except OSError:
                    pass
        self.extra["content_bytes"] = total
        self.rec("content_size", total <= CONTENT_LIMIT, f"{total} bytes (limit {CONTENT_LIMIT})")

    def c_audit(self):
        rules = parse_audit_allow(os.path.join(CONF, "audit-allow.txt"))
        if self.plasma:
            # Extra, plasma-only allowances for the on-disk files of the KDE hard deps udisks2/parted
            # (e.g. 80-udisks2.rules [mmcblk], parted's dpkg maintainer scripts). Phosh never loads it.
            extra = os.path.join(CONF, "audit-allow-plasma.txt")
            if os.path.isfile(extra):
                rules = rules + parse_audit_allow(extra)
        hits = []
        seen = set()
        for top in AUDIT_DIRS:
            base = self.p(top)
            if os.path.islink(base) or not os.path.isdir(base):
                continue
            for d, _, names in os.walk(base):
                for n in names:
                    path = os.path.join(d, n)
                    rel = "/" + os.path.relpath(path, self.root)
                    if top == "var/lib/dpkg/info" and not n.endswith(MAINT_SUFFIXES):
                        continue
                    real = os.path.realpath(path)
                    if real in seen or os.path.islink(path) or not os.path.isfile(path):
                        continue
                    seen.add(real)
                    try:
                        with open(path, encoding="utf-8", errors="replace") as f:
                            text = f.read()
                    except OSError:
                        continue
                    for name, rx in AUDIT_PATTERNS.items():
                        if rx.search(text):
                            reason = audit_allowed(rules, rel, name)
                            hits.append({"path": rel, "pattern": name, "allowed": reason is not None,
                                         "reason": reason or ""})
        self.extra["audit_hits"] = hits
        bad = [f"{h['path']} [{h['pattern']}]" for h in hits if not h["allowed"]]
        self.rec("package_audit", not bad, f"{len(hits)} hits, {len(bad)} not allowed: " + ", ".join(bad[:40]))

    # -- images
    def check_images(self, rootfs, home):
        if rootfs:
            self.c_image(rootfs, ROOTFS_SIZE, "rootfs_image")
        if home:
            self.c_image(home, HOME_SIZE, "home_image")
            r = subprocess.run(["debugfs", "-R", "stat /altura", home], capture_output=True, text=True)
            m = re.search(r"User:\s*(\d+)\s+Group:\s*(\d+)", r.stdout)
            ok = bool(m) and m.group(1) == str(UID) and m.group(2) == str(UID)
            self.rec("home_image_owner", ok, m.group(0) if m else r.stderr.strip()[:200])

    def c_image(self, path, size, name):
        st = os.stat(path)
        r = subprocess.run(["dumpe2fs", "-h", path], capture_output=True, text=True)
        feats = set()
        for line in r.stdout.splitlines():
            if line.startswith("Filesystem features:"):
                feats = set(line.split(":", 1)[1].split())
        bad = sorted(feats & FORBIDDEN_FEATURES)
        fsck = subprocess.run(["e2fsck", "-fn", path], capture_output=True, text=True)
        ok = st.st_size == size and not bad and r.returncode == 0 and fsck.returncode == 0
        self.rec(name, ok, f"size {st.st_size} (want {size}), allocated {st.st_blocks * 512}, "
                           f"forbidden features {bad}, e2fsck rc {fsck.returncode}")
        self.extra[name] = {"size": st.st_size, "allocated": st.st_blocks * 512,
                            "features": sorted(feats)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--image")
    ap.add_argument("--home")
    ap.add_argument("--resolution")
    ap.add_argument("--out")
    ap.add_argument("--allow-missing", action="store_true",
                    help="usbnet.sh/boottest missing is a warning (local development only)")
    env_ed = os.environ.get("ALTURA_EDITION", "phosh")
    ap.add_argument("--edition", choices=list(EDITIONS),
                    default=env_ed if env_ed in EDITIONS else "phosh",
                    help="shell edition (default: $ALTURA_EDITION or phosh); 'plasma' tolerates the "
                         "unavoidable KDE hard deps udisks2+parted, 'phosh' stays strict")
    a = ap.parse_args(argv)
    c = Checker(a.root, a.allow_missing, a.edition)
    c.run_all()
    c.check_images(a.image, a.home)
    resolution = {}
    if a.resolution and os.path.isfile(a.resolution):
        with open(a.resolution) as f:
            resolution = json.load(f)
    st = c.status() if os.path.isfile(c.p("var/lib/dpkg/status")) else {}
    resolution.setdefault("udisks2", st.get("udisks2", "absent"))
    resolution.setdefault("parted", st.get("parted", "absent"))
    failed = sorted(k for k, v in c.checks.items() if v["status"] == "fail")
    out = {"format": 1, "result": "fail" if failed else "pass", "failed": failed,
           "edition": c.edition, "checks": c.checks, "resolution": resolution, **c.extra}
    text = json.dumps(out, indent=1, sort_keys=True)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text + "\n")
    for k in sorted(c.checks):
        v = c.checks[k]
        print(f"check-rootfs: {v['status']:4} {k}: {v['detail'][:300]}")
    print(f"check-rootfs: result {out['result']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
