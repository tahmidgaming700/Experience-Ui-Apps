#!/usr/bin/env python3
"""Static validation of an Experience UI Android TV GSI system image (no boot involved).

The TV counterpart of verify-system-image.py (whose image helpers it reuses), for images
made by scripts/gsi/repack-tv-gsi.py from the LineageOS 18.1 TV GSI (arm32 binder64):

  * image: raw or Android sparse ext4, 4 KiB blocks, ext4 features within the base's set
    (shared_blocks allowed: the repack re-deduplicates), e2fsck -fn clean
  * system-as-root layout; Android 11 / SDK 30; ro.build.characteristics=tv; armeabi-v7a
    first in the ABI list
  * Experience identity: version, build number, channel, edition, variant=tv, TV OTA
    manifest URL, display ID, model, default notification/alarm sounds
  * the 2 priv-apps and 7 apps installed, the stock launchers removed, permission and
    sysconfig XML (hidden-API allowlist), boot animation, sounds, framework + accent overlays
  * with --aapt2 (needs build-tools; apksigner is taken from the same directory):
      - default home: of every enabled HOME activity in the image's app directories, with
        priorities clamped the way PackageManager R clamps them for non-privileged apps,
        and the setup wizards (LineageSetupWizard, SetupWraith, TvProvision) and the
        Settings FallbackHome excluded, the single highest one is Experience TV Home
      - System update: the single highest-priority DEFAULT handler of
        android.settings.SYSTEM_UPDATE_SETTINGS is the Experience trampoline
      - every privileged permission a priv-app requests is allowlisted
      - our APKs: signed with the TV app key (not the platform key), no system shared UID,
        native libraries include armeabi-v7a, stored uncompressed and page-aligned
      - framework-res is still signed by the base's platform key

This is image validation only: it says nothing about whether the image boots, and how
Android resolves HOME at runtime is inferred from the AOSP R sources, not observed.

  verify-tv-system-image.py system.img [--report verification.json] [--aapt2 PATH]
      [--expect-build-number N] [--expect-channel stable] [--expect-ota-manifest URL]
      [--expect-app-cert SHA256]
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vsi = load("experience_verify_system_image", os.path.join(HERE, "verify-system-image.py"))
tvlib = load("experience_tvlib", os.path.join(REPO, "scripts", "gsi", "tvlib.py"))

FILES = [
    "/system/etc/permissions/privapp-permissions-experience-tv.xml",
    "/system/etc/default-permissions/default-permissions-experience-tv.xml",
    "/system/etc/sysconfig/sysconfig-experience-tv.xml",
    "/system/media/bootanimation.zip",
    "/system/product/media/audio/notifications/Experience_Bloom.ogg",
    "/system/product/media/audio/alarms/Experience_Daybreak.ogg",
]


def apk_cert(apksigner, apk):
    r = subprocess.run([apksigner, "verify", "--print-certs", apk], capture_output=True, text=True)
    d = set(re.findall(r"^(?:Signer #1|V[\d.]+ Signer):? certificate SHA-256 digest: ([0-9a-f]{64})$", r.stdout, re.M))
    return d.pop() if r.returncode == 0 and len(d) == 1 else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--report")
    ap.add_argument("--expect-build-number")
    ap.add_argument("--expect-channel")
    ap.add_argument("--expect-ota-manifest", default=tvlib.OTA_MANIFEST_URL)
    ap.add_argument("--expect-app-cert", help="SHA-256 of the TV app signing certificate")
    ap.add_argument("--edition", default="GApps")
    ap.add_argument("--aapt2", help="enables the manifest, permission and signer checks")
    ap.add_argument("--apksigner", help="default: apksigner next to --aapt2")
    ap.add_argument("--allow-other-base", action="store_true", help="do not require the known TV platform signer")
    ap.add_argument("--workdir", help="scratch directory (default: next to the image; needs ~1.5 GB)")
    a = ap.parse_args()
    for tool in ("debugfs", "dumpe2fs", "e2fsck"):
        if shutil.which(tool) is None:
            sys.exit(f"{tool} (e2fsprogs) is required")

    rep = vsi.Report()
    rep.info["image_bytes"] = os.path.getsize(a.image)
    rep.info["image_mib"] = round(os.path.getsize(a.image) / 2**20)
    tmp = tempfile.mkdtemp(prefix="exptvverify-", dir=a.workdir or os.path.dirname(os.path.abspath(a.image)))
    try:
        with open(a.image, "rb") as f:
            magic = struct.unpack("<I", f.read(4))[0]
        raw = a.image
        if magic == vsi.SPARSE_MAGIC:
            raw = os.path.join(tmp, "system.raw.img")
            blk, blocks = vsi.unsparse(a.image, raw)
            rep.info["format"] = "android-sparse"
            rep.check("sparse image converts to raw", True, f"{blocks} x {blk} B")
        else:
            rep.info["format"] = "raw"
        with open(raw, "rb") as f:
            f.seek(1024)
            sb = f.read(1024)
        if not rep.check("ext4 superblock", struct.unpack_from("<H", sb, 56)[0] == vsi.EXT4_MAGIC):
            raise SystemExit(1)
        block_size = 1024 << struct.unpack_from("<I", sb, 24)[0]
        rep.info["fs_bytes"] = block_size * struct.unpack_from("<I", sb, 4)[0]
        rep.check("filesystem block size is 4096", block_size == 4096, str(block_size))
        hdr = subprocess.run(["dumpe2fs", "-h", raw], capture_output=True, text=True).stdout
        feats = (re.search(r"Filesystem features:(.*)", hdr) or re.search("(.*)", "")).group(1).split()
        rep.info["fs_features"] = feats
        # The base's own feature set; shared_blocks is the base's (and our re-applied) block
        # deduplication. No journal or metadata_csum: old TV kernels mount the base as is.
        base_feats = {"ext_attr", "dir_index", "filetype", "extent", "sparse_super", "large_file",
                      "huge_file", "uninit_bg", "dir_nlink", "extra_isize", "shared_blocks"}
        rep.check("ext4 features within the base's set (no journal, no metadata_csum)",
                  bool(feats) and set(feats) <= base_feats, " ".join(feats))
        rep.info["deduplicated"] = "shared_blocks" in feats
        fsck = subprocess.run(["e2fsck", "-fn", raw], capture_output=True, text=True)
        rep.check("e2fsck -fn clean", fsck.returncode == 0, f"exit {fsck.returncode}")
        with open(raw, "rb") as f:
            f.seek(-64, os.SEEK_END)
            rep.info["avb_footer"] = f.read(4) == b"AVBf"

        # --- layout and properties ---------------------------------------------------------
        rep.check("SAR layout: /system directory at image root", vsi.exists(raw, "/system"))
        rep.check("SAR layout: /init at image root", vsi.exists(raw, "/init"))
        rep.check("SAR layout: /system/build.prop", vsi.exists(raw, "/system/build.prop"))
        props = tvlib.image_props(raw)
        keys = ("ro.build.version.release", "ro.build.version.sdk", "ro.build.version.security_patch",
                "ro.build.characteristics", "ro.build.display.id", "ro.system.product.cpu.abilist",
                "ro.product.cpu.abilist", "ro.product.cpu.abilist64", "ro.product.system.model",
                "ro.product.system.name", "ro.lineage.version", "ro.control_privapp_permissions",
                "ro.experience.version", "ro.experience.display.version", "ro.experience.build.number",
                "ro.experience.edition", "ro.experience.variant", "ro.experience.base", "ro.experience.gsi",
                "ro.experience.repack", "ro.experience.release.channel", "ro.experience.updater.uri",
                "ro.config.notification_sound", "ro.config.alarm_alert")
        info = {k: props.get(k, "") for k in keys}
        rep.info["properties"] = info
        rep.check("Android 11", info["ro.build.version.release"] == "11", info["ro.build.version.release"])
        rep.check("SDK 30", info["ro.build.version.sdk"] == "30", info["ro.build.version.sdk"])
        rep.check("Android TV build (ro.build.characteristics=tv)", info["ro.build.characteristics"] == "tv",
                  info["ro.build.characteristics"])
        abilist = info["ro.system.product.cpu.abilist"] or info["ro.product.cpu.abilist"]
        rep.check("armeabi-v7a ABI first", abilist.startswith("armeabi-v7a"), abilist)
        rep.check("security patch level recorded",
                  re.fullmatch(r"\d{4}-\d{2}-\d{2}", info["ro.build.version.security_patch"]) is not None,
                  info["ro.build.version.security_patch"])
        rep.check("Experience version 1.0.1", info["ro.experience.version"] == "1.0.1", info["ro.experience.version"])
        rep.check("Experience display version", info["ro.experience.display.version"] == "Experience UI 1.0.1",
                  info["ro.experience.display.version"])
        rep.check("display ID starts with Experience UI 1.0.1 TV",
                  info["ro.build.display.id"].startswith("Experience UI 1.0.1 TV"), info["ro.build.display.id"])
        bn = info["ro.experience.build.number"]
        rep.check("Experience build number", re.fullmatch(r"EXP1\.0\.1\.\d{12}\.(userdebug|user|eng)", bn) is not None, bn)
        if a.expect_build_number:
            rep.check("build number matches expected", bn == a.expect_build_number, a.expect_build_number)
        rep.check("variant tv", info["ro.experience.variant"] == "tv", info["ro.experience.variant"])
        rep.check(f"edition {a.edition}", info["ro.experience.edition"] == a.edition, info["ro.experience.edition"])
        rep.check("GSI repack markers", info["ro.experience.gsi"] == "1" and info["ro.experience.repack"] == "1")
        rep.check("system model Experience TV", info["ro.product.system.model"] == "Experience TV",
                  info["ro.product.system.model"])
        uri = info["ro.experience.updater.uri"]
        rep.check("OTA manifest URL is HTTPS", uri.startswith("https://"), uri)
        rep.check("OTA manifest URL is the TV manifest", uri == a.expect_ota_manifest, uri)
        if a.expect_channel:
            rep.check(f"release channel {a.expect_channel}", info["ro.experience.release.channel"] == a.expect_channel,
                      info["ro.experience.release.channel"])
        rep.check("default notification sound", info["ro.config.notification_sound"] == "Experience_Bloom.ogg",
                  info["ro.config.notification_sound"])
        rep.check("default alarm", info["ro.config.alarm_alert"] == "Experience_Daybreak.ogg", info["ro.config.alarm_alert"])

        # --- apps and files ------------------------------------------------------------------
        for m in tvlib.PRIV_APPS:
            rep.check(f"priv-app {m}", vsi.exists(raw, f"/system/priv-app/{m}/{m}.apk"))
        for m in tvlib.APPS:
            rep.check(f"app {m}", vsi.exists(raw, f"/system/app/{m}/{m}.apk"))
        for p in tvlib.REQUIRED_REMOVALS:
            rep.check(f"stock launcher removed: {p}", not vsi.exists(raw, p))
        for p in FILES:
            rep.check(f"file {p}", vsi.exists(raw, p))
        for o in tvlib.OVERLAYS:
            rep.check(f"overlay {o}", vsi.exists(raw, f"/system/product/overlay/{o}.apk"))
        sysconfig = vsi.cat(raw, "/system/etc/sysconfig/sysconfig-experience-tv.xml") or ""
        try:
            hidden = {e.get("package") for e in ET.fromstring(sysconfig).iter("hidden-api-whitelisted-app")}
        except ET.ParseError:
            hidden = set()
        rep.check("hidden-API allowlist for Experience Settings and TV Home",
                  {"com.experience.settings", "com.experience.tvlauncher"} <= hidden, ", ".join(sorted(hidden)))
        ba = os.path.join(tmp, "bootanimation.zip")
        if vsi.dump(raw, "/system/media/bootanimation.zip", ba):
            with zipfile.ZipFile(ba) as z:
                desc = z.read("desc.txt").decode(errors="replace").splitlines()[0].split()
                stored = all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
            rep.info["bootanimation"] = " ".join(desc)
            rep.check("boot animation is 16:9 and stored", stored and len(desc) == 3
                      and int(desc[0]) * 9 == int(desc[1]) * 16, " ".join(desc))

        rep.info["control_privapp_permissions"] = info["ro.control_privapp_permissions"] or "(unset)"
        if a.aapt2:
            apksigner = a.apksigner or os.path.join(os.path.dirname(a.aapt2), "apksigner")
            apps_dir = os.path.join(tmp, "apps")
            found = tvlib.rdump_apps(raw, apps_dir)
            # The base has 82 APKs in its app directories (APEX-internal and overlay APKs declare
            # no HOME or System update activities and are not scanned).
            rep.check("APKs found in the app directories", len(found) > 50, str(len(found)))
            parsed, unreadable = [], []
            for ip, lp, priv in found:
                try:
                    parsed.append((ip, priv, tvlib.manifest_info(a.aapt2, lp)))
                except RuntimeError:
                    unreadable.append(ip)
            rep.info["apks_parsed"] = len(parsed)
            rep.info["apks_unreadable"] = unreadable

            winner, cands = tvlib.default_home(parsed)
            rep.info["home_candidates"] = [{"priority": c[0], "component": c[1], "apk": c[2], "enabled": c[3]}
                                           for c in cands]
            rep.check("default home after setup is Experience TV Home (unique highest HOME priority)",
                      winner == tvlib.HOME_ACTIVITY,
                      f"winner {winner}; " + ", ".join(f"{c[1].split('/')[0]}={c[0]}" for c in cands[:4]))
            all_home = tvlib.handlers(parsed, "android.intent.action.MAIN", "android.intent.category.HOME")
            ours = [c for c in all_home if c[1] == tvlib.HOME_ACTIVITY]
            setup = [c for c in all_home if c[1].split("/")[0] in tvlib.SETUP_HOME_PACKAGES]
            rep.check("setup wizards still outrank TV Home (first-boot setup runs first)",
                      bool(ours) and all(s[0] > ours[0][0] for s in setup),
                      ", ".join(f"{s[1].split('/')[0]}={s[0]}" for s in setup))
            top, ucands = tvlib.top_handler(parsed, tvlib.SYSTEM_UPDATE_ACTION)
            rep.info["system_update_handlers"] = [{"priority": c[0], "component": c[1], "apk": c[2]} for c in ucands]
            rep.check("System update opens the Experience updater (unique highest handler)",
                      top == tvlib.UPDATES_ACTIVITY,
                      f"top {top}; " + ", ".join(f"{c[1]}={c[0]}" for c in ucands[:3]))

            fr = os.path.join(apps_dir, "framework-res.apk")
            platform_cert = apk_cert(apksigner, fr) if os.path.isfile(fr) else None
            rep.info["platform_certificate_sha256"] = platform_cert
            if not a.allow_other_base:
                rep.check("framework-res signed by the base platform key", platform_cert == tvlib.BASE_PLATFORM_CERT,
                          str(platform_cert))
            levels = next((i["permissions_defined"] for ip, _p, i in parsed
                           if ip == "/system/framework/framework-res.apk"), {})
            rep.check("platform permissions found", len(levels) > 300, str(len(levels)))
            allow_xml = vsi.cat(raw, "/system/etc/permissions/privapp-permissions-experience-tv.xml") or "<permissions/>"
            try:
                allow = {p.get("package"): {q.get("name") for q in p.iter("permission")}
                         for p in ET.fromstring(allow_xml).iter("privapp-permissions")}
            except ET.ParseError:
                allow = {}
            by_path = {ip: (priv, i) for ip, priv, i in parsed}
            local = {ip: lp for ip, lp, _ in found}
            for m in tvlib.PRIV_APPS + tvlib.APPS:
                ip = f"/system/{'priv-app' if m in tvlib.PRIV_APPS else 'app'}/{m}/{m}.apk"
                if ip not in by_path:
                    rep.check(f"{m} manifest readable", False)
                    continue
                priv, i = by_path[ip]
                errs, perms = tvlib.check_app_manifest(m, i, levels, priv)
                rep.check(f"{m}: no system shared UID, no platform-only permission", not errs, "; ".join(errs))
                cert = apk_cert(apksigner, local[ip])
                if a.expect_app_cert:
                    rep.check(f"{m}: signed with the TV app key", cert == a.expect_app_cert.lower(), str(cert))
                rep.check(f"{m}: not signed with the platform key", cert is not None and cert != platform_cert)
                nl = tvlib.native_libs(local[ip])
                rep.check(f"{m}: native libraries usable on armeabi-v7a", not nl["problems"],
                          "; ".join(nl["problems"]) or (",".join(nl["abis"]) or "none"))
                if priv:
                    need = {p for p, c in perms.items() if c == "privileged"}
                    missing = sorted(need - allow.get(i["package"], set()))
                    rep.check(f"privapp allowlist {m}", not missing,
                              ("missing " + ", ".join(missing)) if missing else f"{len(need)} privileged permissions allowlisted")
                ungranted = sorted(p for p, c in perms.items() if c == "denied")
                if ungranted:
                    rep.info.setdefault("ungranted_signature_permissions", {})[m] = ungranted
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    result = {"image": os.path.basename(a.image), "ok": rep.ok, "info": rep.info, "checks": rep.checks,
              "note": "Static image validation (tv profile); not a boot test. HOME and System update "
                      "resolution are derived from the image's manifests and the AOSP R rules, not observed on a device."}
    if a.report:
        with open(a.report, "w") as f:
            json.dump(result, f, indent=2)
    failed = [c["check"] for c in rep.checks if not c["ok"]]
    print(f"\n{len(rep.checks) - len(failed)}/{len(rep.checks)} checks passed (static; not a boot test)")
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
