#!/usr/bin/env python3
"""Static validation of an Experience UI system image (no boot involved).

Checks, and records in a JSON report:
  * image format: Android sparse or raw ext4; ext4 superblock, block size, size
  * AVB: presence of an AVB footer (hashtree) at the end of the image
  * system-as-root layout: / holds init, the system/ directory and system/build.prop
  * build properties: Android 11 / SDK 30 / arm64 ABI list, Experience identity props,
    display ID, default sounds; the security patch level is reported, never assumed
  * Experience apps installed in the right partition directories; replaced apps absent
  * permissions/sysconfig XML, boot animation, wallpapers, sounds, accent overlays

This is image validation only. It says nothing about whether the image boots on a
device; see docs/compatibility.md for boot-test evidence.

  verify-system-image.py system.img [--report report.json] [--expect-build-number N]

--base-profile pe12 checks an Experience UI 2.0 image built on the Pixel Experience 12.1 GSI
(Android 12L / SDK 32, version 2.0.0, product props in /system/product/etc/build.prop, the
PE replacement list, Pixel Launcher kept for recents, static overlays without the accent
RROs that would fight Material You, ro.experience.base=pe12 / ro.experience.su=phh and phh-su
with the pinned content, modes, owners and SELinux labels of scripts/gsi/phh-su/manifest.json).
The default (lineage18) is the 1.0.3 check set.

--base-profile pe12-pure (opt-in) checks the JKM-LX2 personal pure Pixel Experience 12.1 image
(fit-device-image.py --pure-base): Android 12L / SDK 32 with the base's own identity, NO
Experience apps, overlays, permission files, boot animation, sounds, wallpapers or ro.experience.*
properties, no phh-su, PE's own setup wizards and Google apps kept, VNDK v28 + vndk.current kept
and v29-v31 removed. With --base-image (the unmodified PE image) every path of the base must be in
the image with identical content, type, mode, owner, group and extended attributes (SELinux
label, capabilities), except the paths given with --expect-absent (the device removals), and the
image must have no path the base does not have.

--base-profile pe13-pure (opt-in) is the same check set for the JKM-LX2 personal Pixel
Experience 13 image (ponces' PE 13 slim GSI v2023.09.14, fit-device-image.py --pure-base,
scripts/gsi/devices/jkm-lx2/remove-pe13.txt): Android 13 / SDK 33, PE 13's own app names
(SettingsGoogle, SystemUIGoogle, Aperture, PrebuiltGmsCoreSc, ...), VNDK v28 + vndk.current (both
the /system/apex .apex and the /system/system_ext/apex directory) kept and v29-v32 removed.

Requires debugfs (e2fsprogs). Exit status is non-zero if any check fails.
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

SPARSE_MAGIC = 0xED26FF3A
EXT4_MAGIC = 0xEF53

PRIV_APPS = ["ExperienceLauncher", "ExperienceSettings", "ExperienceSetupWizard", "ExperienceDialer"]
APPS = ["ExperienceMessages", "ExperienceFiles", "ExperienceContacts", "ExperienceNotes", "ExperienceClock", "ExperienceCalendar",
        "ExperienceCalculator", "ExperienceGallery", "ExperienceCamera", "ExperienceConverter", "ExperienceDesktop"]
REPLACED = ["LineageSetupWizard", "Provision", "Updater", "Contacts", "DeskClock", "Etar", "ExactCalculator"]
ACCENTS = ["Indigo", "Azure", "Teal", "Verdant", "Amber", "Coral", "Rose", "Violet", "Graphite"]

# Experience UI 2.0 on Pixel Experience 12.1 (scripts/gsi/repack-gsi.py --profile pe12).
PE12 = {
    "release": "12",
    "sdk": "32",
    "version": "2.0.0",
    "display": "Experience UI 2.0",
    "build_number": r"EXP2\.0\.0\.\d{12}\.(userdebug|user|eng)",
    "prop_files": ("/system/build.prop", "/system/system_ext/etc/build.prop", "/system/product/etc/build.prop"),
    "bootanimation": "/system/product/media/bootanimation.zip",
    "replaced": ["PixelSetupWizard", "SetupWizardPrebuilt", "Provision", "CalendarGooglePrebuilt",
                 "PrebuiltDeskClockGoogle", "CalculatorGooglePrebuilt", "Camera2", "FilesPrebuilt"],
    # Kept on purpose (GApps edition policy, as in 1.x): account/phone-stack Google apps.
    "kept": ["GoogleDialer", "PrebuiltBugle", "GoogleContacts"],
    "recents": "NexusLauncherRelease",
    "static_overlays": ["ExperienceOverlayFramework", "ExperienceOverlaySystemUI", "ExperienceOverlaySettings"],
}
# phh-su as Experience UI 2.0 ships it (scripts/gsi/add-phh-su.py): the pins (paths, SHA-256,
# mode, owner, SELinux label) are read from the same manifest the installer script uses.
PHH_SU_MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gsi", "phh-su", "manifest.json")
APP_DIRS = ("/system/app", "/system/priv-app", "/system/product/app", "/system/product/priv-app",
            "/system/system_ext/app", "/system/system_ext/priv-app")


class Report:
    def __init__(self):
        self.checks = []
        self.info = {}

    def check(self, name, ok, detail=""):
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name}" + (f": {detail}" if detail else ""))
        return ok

    @property
    def ok(self):
        return all(c["ok"] for c in self.checks)


def unsparse(src, dst):
    """Convert an Android sparse image to a raw image (format v1.0)."""
    with open(src, "rb") as f, open(dst, "wb") as out:
        hdr = f.read(28)
        magic, major, minor, fhs, chs, blk, total_blks, total_chunks, _crc = struct.unpack("<IHHHHIIII", hdr)
        if magic != SPARSE_MAGIC or major != 1:
            raise ValueError("not an Android sparse image v1")
        f.seek(fhs)
        for _ in range(total_chunks):
            ctype, _res, csz, tsz = struct.unpack("<HHII", f.read(chs)[:12])
            data_len = tsz - chs
            if ctype == 0xCAC1:    # RAW
                remaining = data_len
                while remaining:
                    buf = f.read(min(remaining, 1 << 20))
                    out.write(buf)
                    remaining -= len(buf)
            elif ctype == 0xCAC2:  # FILL
                pattern = f.read(4)
                out.write(pattern * (csz * blk // 4))
            elif ctype == 0xCAC3:  # DONT_CARE
                out.seek(csz * blk, 1)
            elif ctype == 0xCAC4:  # CRC32
                f.read(data_len)
            else:
                raise ValueError(f"unknown chunk type {ctype:#x}")
        out.truncate(total_blks * blk)
    return blk, total_blks


def debugfs(image, command):
    r = subprocess.run(["debugfs", "-R", command, image], capture_output=True, text=True)
    return r.returncode, r.stdout


def exists(image, path):
    rc, out = debugfs(image, f"stat {path}")
    return rc == 0 and "Inode:" in out


def cat(image, path):
    rc, out = debugfs(image, f"cat {path}")
    return out if rc == 0 else None


def dump(image, path, dest):
    """Copy a file out of the ext4 image (debugfs dump); True if it worked."""
    rc, _ = debugfs(image, f'dump "{path}" "{dest}"')
    return rc == 0 and os.path.isfile(dest) and os.path.getsize(dest) > 0


PIXELPROPS_CLASS = b"Lcom/android/internal/util/custom/PixelPropsUtils;"


def framework_identity_hooks(image, tmp):
    """Pixel Experience bases: whether /system/framework/framework.jar carries PixelPropsUtils,
    which reports Pixel device identities to some Google apps and blocks key attestation for
    DroidGuard (SafetyNet / Play Integrity). Experience UI does not add or change it; this only
    records it so the release notes stay accurate. None if framework.jar is not readable."""
    import zipfile
    jar = os.path.join(tmp, "framework.jar")
    if not dump(image, "/system/framework/framework.jar", jar):
        return None
    try:
        with zipfile.ZipFile(jar) as z:
            dex = [z.read(n) for n in z.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
    finally:
        os.remove(jar)
    hit = [d for d in dex if PIXELPROPS_CLASS in d]
    return {"present": bool(hit),
            "keystore_attestation_hook": any(b"isCallerSafetyNet" in d for d in hit),
            "spoofed_fingerprints": sorted({m.decode() for d in hit for m in
                                            re.findall(rb"google/[a-z0-9_]+/[a-z0-9_]+:\d+/[A-Z0-9.]+/\d+:user/release-keys", d)})}


def inode_attrs(image, path):
    """(type, mode as 4 octal digits, uid, gid, SELinux label) of path, or None if missing."""
    rc, out = debugfs(image, f'stat "{path}"')
    if rc != 0 or "Inode:" not in out:
        return None
    kind = re.search(r"Type:\s+(\w+)", out)
    mode = re.search(r"Mode:\s+(\d+)", out)
    owner = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", out)
    _, ea = debugfs(image, f'ea_get "{path}" security.selinux')
    label = re.search(r'= "(.*?)(?:\\000)?"', ea)
    return (kind.group(1) if kind else "?", "%04o" % int(mode.group(1), 8) if mode else "?",
            int(owner.group(1)) if owner else -1, int(owner.group(2)) if owner else -1,
            label.group(1) if label else None)


def check_phh_su(rep, raw, tmp, manifest_path=PHH_SU_MANIFEST):
    """Experience UI 2.0 ships phh-su: every pinned file and directory must be present with
    phh's content, mode, owner and SELinux label, and su.rc must start the daemon."""
    import hashlib
    try:
        with open(manifest_path) as f:
            man = json.load(f)
    except (OSError, ValueError) as e:
        rep.check("phh-su pins readable", False, f"{manifest_path}: {e}")
        return
    for e in man["dirs"]:
        got = inode_attrs(raw, e["path"])
        want = ("directory", e["mode"], e["uid"], e["gid"], e["selinux"])
        rep.check(f"phh-su dir {e['path']} {e['mode']} {e['uid']}:{e['gid']} {e['selinux']}", got == want,
                  "missing" if got is None else ("" if got == want else f"found {got}"))
    for e in man["files"]:
        got = inode_attrs(raw, e["path"])
        want = ("regular", e["mode"], e["uid"], e["gid"], e["selinux"])
        detail = "missing" if got is None else ("" if got == want else f"found {got}")
        ok = got == want
        if got is not None:
            local = os.path.join(tmp, "phh-su-check")
            if dump(raw, e["path"], local):
                with open(local, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                os.remove(local)
            else:
                digest = None
            if digest != e["sha256"]:
                ok = False
                detail = (detail + "; " if detail else "") + "content differs from the pinned SHA-256"
        rep.check(f"phh-su {e['path']} {e['mode']} {e['uid']}:{e['gid']} {e['selinux']}", ok, detail)
    rc = cat(raw, "/system/etc/init/su.rc") or ""
    rep.check("su.rc starts the phh-su daemon", "service sudaemon /system/bin/phh-su --daemon" in rc)


def privileged_permissions(aapt2, framework_res):
    """Names of permissions whose protectionLevel has the privileged flag (0x10)."""
    out = subprocess.run([aapt2, "dump", "xmltree", framework_res, "--file", "AndroidManifest.xml"],
                         capture_output=True, text=True).stdout
    priv, name = set(), None
    for line in out.splitlines():
        m = re.search(r':name\(0x01010003\)="([^"]+)"', line)
        if m:
            name = m.group(1)
        m = re.search(r':protectionLevel\(0x01010009\)=0x([0-9a-f]+)', line)
        if m and name:
            if int(m.group(1), 16) & 0x10:
                priv.add(name)
            name = None
    return priv


def requested_permissions(aapt2, apk):
    out = subprocess.run([aapt2, "dump", "permissions", apk], capture_output=True, text=True).stdout
    pkg = re.search(r"^package: (\S+)", out, re.M)
    return (pkg.group(1) if pkg else None), set(re.findall(r"^uses-permission: name='([^']+)'", out, re.M))


def parse_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k] = v  # later definitions win, like init
    return props


# The JKM-LX2 personal pure Pixel Experience 12.1 build (--base-profile pe12-pure).
PE12_PURE = {
    # PE's own apps that must still be there (setup wizards, the Google apps 2.0 replaced, the
    # account/phone-stack apps, launcher, accessibility).
    "kept": ["PixelSetupWizard", "SetupWizardPrebuilt", "CalendarGooglePrebuilt", "PrebuiltDeskClockGoogle",
             "CalculatorGooglePrebuilt", "Camera2", "FilesPrebuilt", "Photos", "GoogleDialer", "PrebuiltBugle",
             "GoogleContacts", "Phonesky", "PrebuiltGmsCore", "NexusLauncherRelease", "Settings", "SystemUI",
             "GoogleTTS", "talkback", "SoundAmplifierPrebuilt", "LatinIMEGooglePrebuilt"],
    "vndk_kept": ["com.android.vndk.v28", "com.android.vndk.v28.apex", "com.android.vndk.current"],
    "vndk_removed": ["com.android.vndk.v29", "com.android.vndk.v29.apex", "com.android.vndk.v30",
                     "com.android.vndk.v30.apex", "com.android.vndk.v31", "com.android.vndk.v31.apex"],
    # Anything Experience UI 1.x/2.0 adds (scripts/gsi/repack-gsi.py, add-phh-su.py).
    "experience_files": ["/system/etc/permissions/privapp-permissions-experience.xml",
                         "/system/etc/default-permissions/default-permissions-experience.xml",
                         "/system/etc/sysconfig/sysconfig-experience.xml",
                         "/system/product/media/experience",
                         "/system/product/media/audio/ringtones/Experience_Horizon.ogg",
                         "/system/product/media/audio/notifications/Experience_Bloom.ogg",
                         "/system/product/media/audio/alarms/Experience_Daybreak.ogg"],
}


def debugfs_names(image, path):
    rc, out = debugfs(image, f'ls -p "{path}"')
    names = set()
    for line in out.splitlines():
        e = line.split("/")
        if line.startswith("/") and len(e) >= 6 and e[5] not in (".", ".."):
            names.add(e[5])
    return names


def inode_meta(image, paths, tmpdir):
    """{path: (uid, gid, extended-attribute lines)} for paths relative to the image root, from one
    batched debugfs "stat" run. The xattr lines are debugfs's own ("security.selinux (N) = ..."):
    SELinux label, file capabilities and any other attribute, with the value when debugfs
    prints it (it prints short values; for long ones only the length)."""
    cmds = os.path.join(tmpdir, "stat-cmds")
    with open(cmds, "w") as f:
        for p in paths:
            if '"' in p or "\n" in p:
                continue
            f.write(f'stat "/{p}"\n')
    r = subprocess.run(["debugfs", "-f", cmds, image], capture_output=True, text=True,
                       env=dict(os.environ, DEBUGFS_PAGER="__none__", PAGER="__none__"))
    meta, cur, ids, xattrs, in_xattr = {}, None, None, [], False

    def close():
        if cur is not None and ids is not None:
            meta[cur] = (ids[0], ids[1], tuple(xattrs))

    for line in r.stdout.splitlines():
        if line.startswith('debugfs: stat "/') and line.endswith('"'):
            close()
            cur, ids, xattrs, in_xattr = line[len('debugfs: stat "/'):-1], None, [], False
            continue
        m = re.match(r"User:\s+(\d+)\s+Group:\s+(\d+)", line)
        if m:
            ids = (int(m.group(1)), int(m.group(2)))
        elif line == "Extended attributes:":
            in_xattr = True
        elif in_xattr and line.startswith("  "):
            xattrs.append(line.strip())
        else:
            in_xattr = False
    close()
    return meta


# The JKM-LX2 personal Pixel Experience 13 build (--base-profile pe13-pure). Paths are absolute.
PE13_PURE = {
    "release": "13",
    "sdk": "33",
    "label": "pure Pixel Experience 13",
    "kept": ["PixelSetupWizard", "SetupWizardPrebuilt", "CalendarGooglePrebuilt", "PrebuiltDeskClockGoogle",
             "CalculatorGooglePrebuilt", "Aperture", "FilesPrebuilt", "GoogleDialer", "PrebuiltBugle",
             "GoogleContacts", "Phonesky", "PrebuiltGmsCoreSc", "GoogleServicesFramework", "NexusLauncherRelease",
             "SettingsGoogle", "SystemUIGoogle", "talkback", "LatinIMEGooglePrebuilt", "WebViewGoogle",
             "DevicePersonalizationPrebuiltPixel2020", "SafetyHubPrebuilt", "WellbeingPrebuilt", "FaceUnlockService"],
    "vndk_kept": ["/system/system_ext/apex/com.android.vndk.v28", "/system/system_ext/apex/com.android.vndk.v28.apex",
                  "/system/system_ext/apex/com.android.vndk.current", "/system/apex/com.android.vndk.current.apex"],
    "vndk_removed": [f"/system/system_ext/apex/com.android.vndk.v{v}{x}" for v in (29, 30, 31, 32) for x in ("", ".apex")],
}


def pure_profile(name):
    """The release/SDK/app/VNDK expectations of a pure Pixel Experience profile."""
    if name == "pe13-pure":
        return PE13_PURE
    apex = "/system/system_ext/apex"
    return {"release": PE12["release"], "sdk": PE12["sdk"], "label": "pure Pixel Experience 12.1",
            "kept": PE12_PURE["kept"],
            "vndk_kept": [f"{apex}/{n}" for n in PE12_PURE["vndk_kept"]],
            "vndk_removed": [f"{apex}/{n}" for n in PE12_PURE["vndk_removed"]]}


def verify_pe12_pure(a):
    """--base-profile pe12-pure / pe13-pure: returns the exit status."""
    import hashlib
    prof = pure_profile(a.base_profile)
    if shutil.which("debugfs") is None:
        return "debugfs (e2fsprogs) is required"
    rep = Report()
    rep.info["image_bytes"] = os.path.getsize(a.image)
    tmp = tempfile.mkdtemp(prefix="expverify-")
    try:
        raw = a.image
        with open(raw, "rb") as f:
            magic = struct.unpack("<I", f.read(4))[0]
            f.seek(1024)
            sb = f.read(1024)
        if magic == SPARSE_MAGIC:
            return f"{a.base_profile} expects the raw fitted image (not Android sparse)"
        rep.info["format"] = "raw"
        ext4 = struct.unpack_from("<H", sb, 56)[0] == EXT4_MAGIC
        rep.check("ext4 superblock", ext4)
        if not ext4:
            return 1
        block_size = 1024 << struct.unpack_from("<I", sb, 24)[0]
        rep.info["fs_block_size"] = block_size
        rep.info["fs_bytes"] = block_size * struct.unpack_from("<I", sb, 4)[0]
        rep.check("filesystem block size is 4096", block_size == 4096, str(block_size))
        rep.check("SAR layout: /system directory at image root", exists(raw, "/system"))
        rep.check("SAR layout: /init at image root", exists(raw, "/init"))

        props = {}
        texts = {}
        for p in PE12["prop_files"]:
            texts[p] = cat(raw, p)
            rep.check(f"readable {p}", texts[p] is not None and "=" in texts[p])
            props.update(parse_props(texts[p]))
        info = {k: props.get(k, "") for k in (
            "ro.build.version.release", "ro.build.version.sdk", "ro.build.version.security_patch",
            "ro.build.display.id", "ro.build.fingerprint", "ro.system.build.fingerprint", "ro.build.type",
            "ro.product.cpu.abilist", "ro.system.product.cpu.abilist", "ro.product.system.model",
            "ro.product.system.brand", "ro.adb.secure", "ro.debuggable", "ro.control_privapp_permissions",
            "org.pixelexperience.build_type")}
        rep.info["properties"] = info
        rep.check(f"Android {prof['release']}", info["ro.build.version.release"] == prof["release"],
                  info["ro.build.version.release"])
        rep.check(f"SDK {prof['sdk']}", info["ro.build.version.sdk"] == prof["sdk"], info["ro.build.version.sdk"])
        abilist = info["ro.system.product.cpu.abilist"] or info["ro.product.cpu.abilist"]
        rep.check("arm64 ABI first", abilist.startswith("arm64-v8a"), abilist)
        rep.check("security patch level recorded",
                  re.fullmatch(r"\d{4}-\d{2}-\d{2}", info["ro.build.version.security_patch"] or "") is not None,
                  info["ro.build.version.security_patch"])
        if a.expect_security_patch:
            rep.check("security patch level is the base's", info["ro.build.version.security_patch"] == a.expect_security_patch,
                      a.expect_security_patch)
        if a.expect_fingerprint:
            rep.check("fingerprint is the base's", info["ro.build.fingerprint"] == a.expect_fingerprint, a.expect_fingerprint)
        exp_props = sorted(k for k in props if k.startswith("ro.experience."))
        rep.check("no ro.experience.* properties", not exp_props, ", ".join(exp_props[:5]))
        rep.check("no Experience build display id", "Experience" not in info["ro.build.display.id"], info["ro.build.display.id"])
        rep.check("system brand is not Experience", info["ro.product.system.brand"] != "Experience",
                  info["ro.product.system.brand"])

        # --- no Experience UI component at all ---
        for m in PRIV_APPS + APPS:
            rep.check(f"no Experience app {m}", not any(exists(raw, f"{d}/{m}") for d in APP_DIRS))
        stray = sorted(f"{d}/{n}" for d in APP_DIRS for n in debugfs_names(raw, d) if n.lower().startswith("experience"))
        rep.check("no app directory named Experience*", not stray, ", ".join(stray[:5]))
        ov = sorted(n for n in debugfs_names(raw, "/system/product/overlay") if n.lower().startswith("experience"))
        rep.check("no Experience overlays", not ov, ", ".join(ov[:5]))
        for p in PE12_PURE["experience_files"]:
            rep.check(f"absent {p}", not exists(raw, p))
        rep.check("boot animation present (the base's own)", exists(raw, PE12["bootanimation"]))
        try:
            with open(PHH_SU_MANIFEST) as f:
                su = json.load(f)
            su_paths = [e["path"] for e in su["files"]]
        except (OSError, ValueError):
            su_paths = ["/system/bin/phh-su", "/system/xbin/su", "/system/etc/init/su.rc"]
        for p in su_paths + ["/system/bin/su"]:
            rep.check(f"no su: {p} absent", not exists(raw, p))

        # --- what PE ships and this build keeps ---
        for m in prof["kept"]:
            rep.check(f"Pixel Experience app {m} kept", any(exists(raw, f"{d}/{m}") for d in APP_DIRS))
        for n in prof["vndk_kept"]:
            rep.check(f"VNDK kept: {os.path.basename(n)}" if a.base_profile == "pe12-pure" else f"VNDK kept: {n}",
                      exists(raw, n))
        for n in prof["vndk_removed"]:
            rep.check(f"VNDK removed: {os.path.basename(n)}" if a.base_profile == "pe12-pure" else f"VNDK removed: {n}",
                      not exists(raw, n))
        for p in a.expect_present:
            rep.check(f"present {p}", exists(raw, p))
        for p in a.expect_absent:
            rep.check(f"absent {p}", not exists(raw, p))
        rep.info["control_privapp_permissions"] = info["ro.control_privapp_permissions"] or "(unset)"
        rep.info["base_identity_hooks"] = framework_identity_hooks(raw, tmp)

        # --- identical to the base, except the removals ---
        if a.base_image:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "fit_device_image", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gsi",
                                                 "fit-device-image.py"))
            fit = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fit)
            base_texts = {p: cat(a.base_image, p) for p in PE12["prop_files"]}
            for p in PE12["prop_files"]:
                rep.check(f"{p} identical to the base", texts[p] == base_texts[p])
            removed = [p.lstrip("/") for p in a.expect_absent]
            under = lambda k: any(k == r or k.startswith(r + "/") for r in removed)
            base = {k: v for k, v in fit.tree_digest_streaming(a.base_image, os.path.join(tmp, "b")).items()
                    if not under(k)}
            img = fit.tree_digest_streaming(raw, os.path.join(tmp, "i"))
            added = sorted(set(img) - set(base))
            missing = sorted(set(base) - set(img))
            changed = sorted(k for k in set(base) & set(img) if base[k] != img[k])
            rep.check("no path added to the base", not added, ", ".join(added[:10]))
            rep.check("every base path kept (except the removals)", not missing, ", ".join(missing[:10]))
            rep.check("every kept path identical to the base (content, type, mode)", not changed, ", ".join(changed[:10]))
            # Owner, group and extended attributes (SELinux label, capabilities): the unshare,
            # dedup and resize steps must not change them either.
            kept = sorted(set(base) & set(img))
            bmeta = inode_meta(a.base_image, kept, tmp)
            imeta = inode_meta(raw, kept, tmp)
            unread = sorted(k for k in kept if k not in bmeta or k not in imeta)
            meta_changed = sorted(k for k in kept if k in bmeta and k in imeta and bmeta[k] != imeta[k])
            rep.check("owner, group and extended attributes read for every kept path", not unread,
                      ", ".join(unread[:10]))
            rep.check("every kept path has the base's owner, group and extended attributes (SELinux label, "
                      "capabilities)", not meta_changed,
                      "; ".join(f"{k}: {bmeta[k]} -> {imeta[k]}" for k in meta_changed[:5]))
            labelled = sum(1 for k in kept if any(x.startswith("security.selinux ") for x in imeta.get(k, (0, 0, ()))[2]))
            rep.info["metadata_compared"] = {"paths": len(kept), "with_selinux_label": labelled}
            rep.info["compared_with_base"] = {"base_image": os.path.basename(a.base_image), "paths": len(img),
                                              "removed_paths": len(removed)}
            digest = hashlib.sha256(json.dumps(sorted(img.items())).encode()).hexdigest()
            rep.info["tree_digest_sha256"] = digest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    result = {"image": os.path.basename(a.image), "ok": rep.ok, "info": rep.info, "checks": rep.checks,
              "base_profile": a.base_profile,
              "note": f"Static image validation ({prof['label']} for the JKM-LX2); not a boot test."}
    if a.report:
        with open(a.report, "w") as f:
            json.dump(result, f, indent=2)
    failed = [c["check"] for c in rep.checks if not c["ok"]]
    print(f"\n{len(rep.checks) - len(failed)}/{len(rep.checks)} checks passed")
    return 0 if not failed else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--report")
    ap.add_argument("--expect-build-number")
    ap.add_argument("--edition", default="Vanilla", help="expected ro.experience.edition (Vanilla or GApps)")
    ap.add_argument("--profile", choices=["gsi", "device", "tv"], default="gsi",
                    help="gsi: generic arm64 image; device: a device build (any ABI, real device model); "
                         "tv: the Android TV GSI, checked by verify-tv-system-image.py")
    ap.add_argument("--expect-channel", help="expected ro.experience.release.channel")
    ap.add_argument("--expect-ota-manifest", help="expected ro.experience.updater.uri")
    ap.add_argument("--aapt2", help="aapt2 path: enables the privileged-permission allowlist check")
    ap.add_argument("--base-profile", choices=["lineage18", "pe12", "pe12-pure", "pe13-pure"], default="lineage18",
                    help="lineage18: Experience UI 1.0.3 (Android 11); pe12: Experience UI 2.0 (Pixel Experience 12.1); "
                         "pe12-pure / pe13-pure: the JKM-LX2 personal pure Pixel Experience 12.1 / 13 images")
    ap.add_argument("--expect-security-patch", help="expected ro.build.version.security_patch (the base's)")
    ap.add_argument("--expect-fingerprint", help="expected ro.build.fingerprint (the base's)")
    ap.add_argument("--expect-present", action="append", default=[], help="path that must exist (repeatable)")
    ap.add_argument("--expect-absent", action="append", default=[], help="path that must not exist (repeatable)")
    ap.add_argument("--base-image", help="pe12-pure / pe13-pure: the unmodified base image; every path must match it "
                                         "except --expect-absent (opt-in, slow: digests both images)")
    a = ap.parse_args()
    if a.base_profile in ("pe12-pure", "pe13-pure"):
        sys.exit(verify_pe12_pure(a))
    pe12 = a.base_profile == "pe12"
    if a.profile == "tv":
        # The TV image has its own app set, ABI and signing model: hand over to its verifier
        # with the same arguments (minus --profile).
        argv, skip = [], False
        for arg in sys.argv[1:]:
            if skip:
                skip = False
            elif arg == "--profile":
                skip = True
            elif not arg.startswith("--profile="):
                argv.append(arg)
        tv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify-tv-system-image.py")
        sys.exit(subprocess.call([sys.executable, "-I", tv] + argv))
    if shutil.which("debugfs") is None:
        sys.exit("debugfs (e2fsprogs) is required")

    rep = Report()
    size = os.path.getsize(a.image)
    rep.info["image_bytes"] = size
    tmp = tempfile.mkdtemp(prefix="expverify-")
    try:
        with open(a.image, "rb") as f:
            magic = struct.unpack("<I", f.read(4))[0]
        raw = a.image
        if magic == SPARSE_MAGIC:
            raw = os.path.join(tmp, "system.raw.img")
            blk, blocks = unsparse(a.image, raw)
            rep.info["format"] = "android-sparse"
            rep.check("sparse image converts to raw", True, f"{blocks} x {blk} B")
        else:
            rep.info["format"] = "raw"
        with open(raw, "rb") as f:
            f.seek(1024)
            sb = f.read(1024)
        ext4 = struct.unpack_from("<H", sb, 56)[0] == EXT4_MAGIC
        rep.check("ext4 superblock", ext4)
        if not ext4:
            raise SystemExit(1)
        block_size = 1024 << struct.unpack_from("<I", sb, 24)[0]
        blocks = struct.unpack_from("<I", sb, 4)[0]
        rep.info["fs_block_size"] = block_size
        rep.info["fs_bytes"] = block_size * blocks
        rep.check("filesystem block size is 4096", block_size == 4096, str(block_size))

        with open(raw, "rb") as f:
            f.seek(-64, os.SEEK_END)
            footer = f.read(64)
        rep.info["avb_footer"] = footer[:4] == b"AVBf"
        print(f"[INFO] AVB footer present: {rep.info['avb_footer']}")

        # --- system-as-root layout --------------------------------------------------
        rep.check("SAR layout: /system directory at image root", exists(raw, "/system"))
        rep.check("SAR layout: /init at image root", exists(raw, "/init"))
        rep.check("SAR layout: /system/build.prop", exists(raw, "/system/build.prop"))

        props = {}
        if pe12:
            # Android 12 GSIs have no /system/etc/prop.default; product/system_ext props live in
            # <partition>/etc/build.prop. Loaded in init's order (system, system_ext, product).
            for p in PE12["prop_files"]:
                text = cat(raw, p)
                rep.check(f"readable {p}", text is not None and "=" in text)
                props.update(parse_props(text))
        else:
            for p in ("/system/etc/prop.default", "/system/build.prop", "/system/product/build.prop"):
                text = cat(raw, p)
                rep.check(f"readable {p}", text is not None)
                props.update(parse_props(text))
        info = {k: props.get(k, "") for k in (
            "ro.build.version.release", "ro.build.version.sdk", "ro.build.version.security_patch",
            "ro.build.display.id", "ro.build.fingerprint", "ro.system.build.fingerprint",
            "ro.system.product.cpu.abilist", "ro.product.cpu.abilist", "ro.product.system.model", "ro.product.system.brand",
            "ro.experience.version", "ro.experience.display.version", "ro.experience.build.number",
            "ro.experience.edition", "ro.experience.base", "ro.lineage.version",
            "ro.experience.release.channel", "ro.experience.updater.uri", "ro.control_privapp_permissions",
            "ro.config.ringtone", "ro.config.notification_sound", "ro.config.alarm_alert")}
        if pe12:
            # 2.0 only (the 1.0.3 report keeps its exact property list).
            for k in ("ro.experience.base.label", "ro.experience.su"):
                info[k] = props.get(k, "")
        rep.info["properties"] = info

        if pe12:
            rep.check("Android 12", info["ro.build.version.release"] == PE12["release"], info["ro.build.version.release"])
            rep.check("SDK 32", info["ro.build.version.sdk"] == PE12["sdk"], info["ro.build.version.sdk"])
        else:
            rep.check("Android 11", info["ro.build.version.release"] == "11", info["ro.build.version.release"])
            rep.check("SDK 30", info["ro.build.version.sdk"] == "30", info["ro.build.version.sdk"])
        # Android 11 system images record the ABI list as ro.product.cpu.abilist in
        # /system/build.prop; some builds also emit the partition-qualified name.
        abilist = info["ro.system.product.cpu.abilist"] or info["ro.product.cpu.abilist"]
        if a.profile == "gsi":
            rep.check("arm64 ABI first", abilist.startswith("arm64-v8a"), abilist)
        else:
            rep.check("ARM ABI", abilist.startswith(("arm64-v8a", "armeabi-v7a")), abilist)
        rep.check("security patch level recorded", re.fullmatch(r"\d{4}-\d{2}-\d{2}", info["ro.build.version.security_patch"] or "") is not None,
                  info["ro.build.version.security_patch"])
        if a.expect_security_patch:
            rep.check("security patch level is the base's", info["ro.build.version.security_patch"] == a.expect_security_patch,
                      a.expect_security_patch)
        if a.expect_fingerprint:
            rep.check("fingerprint is the base's", info["ro.build.fingerprint"] == a.expect_fingerprint, a.expect_fingerprint)
        if pe12:
            ver, disp, bn_re = PE12["version"], PE12["display"], PE12["build_number"]
        else:
            ver, disp, bn_re = "1.0.3", "Experience UI 1.0.3", r"EXP1\.0\.3\.\d{12}\.(userdebug|user|eng)"
        rep.check(f"Experience version {ver}", info["ro.experience.version"] == ver, info["ro.experience.version"])
        rep.check("Experience display version", info["ro.experience.display.version"] == disp,
                  info["ro.experience.display.version"])
        rep.check(f"display ID starts with {disp}", info["ro.build.display.id"].startswith(disp),
                  info["ro.build.display.id"])
        bn = info["ro.experience.build.number"]
        rep.check("Experience build number", re.fullmatch(bn_re, bn) is not None, bn)
        if a.expect_build_number:
            rep.check("build number matches expected", bn == a.expect_build_number, a.expect_build_number)
        if a.profile == "gsi":
            rep.check("system model", info["ro.product.system.model"] == "Experience Device", info["ro.product.system.model"])
        # --- OTA updater wiring ------------------------------------------------------------
        uri = info["ro.experience.updater.uri"]
        rep.check("OTA manifest URL is HTTPS", uri.startswith("https://"), uri)
        if a.expect_ota_manifest:
            rep.check("OTA manifest URL matches this build", uri == a.expect_ota_manifest, uri)
        if a.expect_channel:
            rep.check(f"release channel {a.expect_channel}", info["ro.experience.release.channel"] == a.expect_channel,
                      info["ro.experience.release.channel"])
        rep.check(f"edition {a.edition}", info["ro.experience.edition"] == a.edition, info["ro.experience.edition"])
        if pe12:
            rep.check("base id pe12", info["ro.experience.base"] == "pe12", info["ro.experience.base"])
            rep.check("base label recorded", bool(info["ro.experience.base.label"]), info["ro.experience.base.label"])
            rep.check("root provider phh-su", info["ro.experience.su"] == "phh", info["ro.experience.su"])
        rep.check("default ringtone", info["ro.config.ringtone"] == "Experience_Horizon.ogg", info["ro.config.ringtone"])
        rep.check("default notification sound", info["ro.config.notification_sound"] == "Experience_Bloom.ogg",
                  info["ro.config.notification_sound"])
        rep.check("default alarm", info["ro.config.alarm_alert"] == "Experience_Daybreak.ogg", info["ro.config.alarm_alert"])

        # --- applications ---------------------------------------------------------------
        for m in PRIV_APPS:
            rep.check(f"priv-app {m}", exists(raw, f"/system/priv-app/{m}/{m}.apk"))
        for m in APPS:
            rep.check(f"app {m}", exists(raw, f"/system/app/{m}/{m}.apk"))
        for m in (PE12["replaced"] if pe12 else REPLACED):
            present = any(exists(raw, f"{d}/{m}") for d in APP_DIRS)
            rep.check(f"replaced app {m} not installed", not present)
        if pe12:
            rep.check("Pixel Launcher kept for recents",
                      exists(raw, f"/system/system_ext/priv-app/{PE12['recents']}/{PE12['recents']}.apk"))
            if a.edition == "GApps":
                for m in PE12["kept"]:
                    rep.check(f"Google app {m} kept", any(exists(raw, f"{d}/{m}") for d in APP_DIRS))
        else:
            rep.check("Launcher3/Trebuchet kept for recents",
                      any(exists(raw, f"{d}/TrebuchetQuickStep") for d in ("/system/system_ext/priv-app", "/system/product/priv-app", "/system/priv-app")))

        # --- configuration and assets ------------------------------------------------------
        for p in ("/system/etc/permissions/privapp-permissions-experience.xml",
                  "/system/etc/default-permissions/default-permissions-experience.xml",
                  "/system/etc/sysconfig/sysconfig-experience.xml",
                  PE12["bootanimation"] if pe12 else "/system/media/bootanimation.zip",
                  "/system/product/media/audio/ringtones/Experience_Horizon.ogg",
                  "/system/product/media/audio/notifications/Experience_Bloom.ogg",
                  "/system/product/media/audio/alarms/Experience_Daybreak.ogg",
                  "/system/product/media/experience/wallpapers/experience_bloom.png"):
            rep.check(f"file {p}", exists(raw, p))
        if pe12:
            # Android 12 colours come from Material You (monet): the accent RROs (category
            # accent_color) would be disabled by SystemUI's ThemeOverlayController at every
            # boot, so 2.0 ships only the static shape/radius overlays (build-overlays.py --profile pe12).
            for o in PE12["static_overlays"]:
                rep.check(f"static overlay {o}", exists(raw, f"/system/product/overlay/{o}.apk"))
            for acc in ACCENTS:
                rep.check(f"no accent overlay {acc} (Material You owns the accent)",
                          not exists(raw, f"/system/product/overlay/ExperienceAccent{acc}.apk"))
        else:
            for acc in ACCENTS:
                rep.check(f"accent overlay {acc}", exists(raw, f"/system/product/overlay/ExperienceAccent{acc}/ExperienceAccent{acc}.apk")
                          or exists(raw, f"/system/product/overlay/ExperienceAccent{acc}.apk"))
        rep.check("file /system/product/media/experience/wallpapers/experience_glass.png",
                  exists(raw, "/system/product/media/experience/wallpapers/experience_glass.png"))

        if pe12:
            check_phh_su(rep, raw, tmp)

        for p in a.expect_present:
            rep.check(f"present {p}", exists(raw, p))
        for p in a.expect_absent:
            rep.check(f"absent {p}", not exists(raw, p))

        # --- privileged permission allowlist (a gap stops Android 11 from booting when
        #     ro.control_privapp_permissions=enforce) ---------------------------------------
        rep.info["control_privapp_permissions"] = info["ro.control_privapp_permissions"] or "(unset)"
        if pe12:
            # Informational (not a check): what the base framework reports to Google apps.
            rep.info["base_identity_hooks"] = framework_identity_hooks(raw, tmp)
        if a.aapt2:
            fw = os.path.join(tmp, "framework-res.apk")
            xml = os.path.join(tmp, "privapp.xml")
            if not dump(raw, "/system/framework/framework-res.apk", fw):
                rep.check("framework-res.apk readable", False)
            elif not dump(raw, "/system/etc/permissions/privapp-permissions-experience.xml", xml):
                rep.check("privapp allowlist readable", False)
            else:
                import xml.etree.ElementTree as ET
                priv = privileged_permissions(a.aapt2, fw)
                rep.check("platform privileged permissions found", len(priv) > 50, str(len(priv)))
                allow = {p.get("package"): {q.get("name") for q in p.iter("permission")}
                         for p in ET.parse(xml).getroot().iter("privapp-permissions")}
                for m in PRIV_APPS:
                    apk = os.path.join(tmp, f"{m}.apk")
                    if not dump(raw, f"/system/priv-app/{m}/{m}.apk", apk):
                        rep.check(f"privapp allowlist {m}", False, "apk not readable")
                        continue
                    pkg, req = requested_permissions(a.aapt2, apk)
                    missing = sorted((req & priv) - allow.get(pkg, set()))
                    rep.check(f"privapp allowlist {m}", not missing,
                              ("missing " + ", ".join(missing)) if missing else f"{len(req & priv)} privileged permissions allowlisted")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    result = {"image": os.path.basename(a.image), "ok": rep.ok, "info": rep.info, "checks": rep.checks,
              "note": f"Static image validation ({a.profile} profile); not a boot test."}
    if pe12:
        result["base_profile"] = a.base_profile
    if a.report:
        with open(a.report, "w") as f:
            json.dump(result, f, indent=2)
    failed = [c["check"] for c in rep.checks if not c["ok"]]
    print(f"\n{len(rep.checks) - len(failed)}/{len(rep.checks)} checks passed")
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
