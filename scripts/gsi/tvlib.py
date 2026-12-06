"""Shared helpers for the Experience UI Android TV GSI (repack-tv-gsi.py, verify-tv-system-image.py).

Loaded with importlib by path (the scripts run under python3 -I, so the script directory
is not on sys.path). Nothing here modifies an image.

All conclusions about how Android 11 treats the image (priority clamping, permission
grants) follow the AOSP R sources as cited below; none of it has been observed on a
booted TV device.
"""
import os
import re
import struct
import subprocess
import zipfile

VERSION = "1.0.1"
VARIANT = "tv-a64_bgN"
OTA_MANIFEST_URL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-tv.json"

# The supplied base: lineage-arm32_binder64-ab-gapps-14.0-20250716.img.xz (LineageOS 18.1,
# Android TV, phh a64_bgN). Its framework-res.apk / platform signer ("CN = platform"):
BASE_PLATFORM_CERT = "ad7ba21909fd318ea54ff222c7e6824c4580f50f8fc64a50c08d19e501e4e3a7"
BASE_SHA256 = "fdfd9b59aed3941206ce6767b841e5fae3e5af580350c9d31fead300543f37c2"
BASE_BYTES = 477985172
# The public AOSP test platform certificate the phone GSI uses. Never valid for TV.
AOSP_TEST_PLATFORM_CERT = "c8a2e9bccf597c2fb6dc66bee293fc13f2fc47ec77bc6b2b0d52c11f51192ab8"

# Gradle module -> (APK/module name, package)
TV_MODULES = {
    "tvlauncher": ("ExperienceTvLauncher", "com.experience.tvlauncher"),
    "settings": ("ExperienceSettings", "com.experience.settings"),
    "files": ("ExperienceFiles", "com.experience.files"),
    "gallery": ("ExperienceGallery", "com.experience.gallery"),
    "notes": ("ExperienceNotes", "com.experience.notes"),
    "clock": ("ExperienceClock", "com.experience.clock"),
    "calculator": ("ExperienceCalculator", "com.experience.calculator"),
    "converter": ("ExperienceConverter", "com.experience.converter"),
    "calendar": ("ExperienceCalendar", "com.experience.calendar"),
}
PACKAGES = {apk: pkg for apk, pkg in TV_MODULES.values()}
PRIV_APPS = ["ExperienceTvLauncher", "ExperienceSettings"]
APPS = ["ExperienceFiles", "ExperienceGallery", "ExperienceNotes", "ExperienceClock",
        "ExperienceCalculator", "ExperienceConverter", "ExperienceCalendar"]
# Removed from the base: both stock launchers (they tie at HOME priority 2, which would
# leave no default home) and the LineageOS updater if a base ships it.
REMOVED = [
    "/system/priv-app/TVLauncherNoGMS",
    "/system/product/priv-app/TvSampleLeanbackLauncher",
    "/system/product/priv-app/Updater",
    "/system/system_ext/priv-app/Updater",
]
REQUIRED_REMOVALS = REMOVED[:2]   # must exist in the supplied base

HOME_ACTIVITY = "com.experience.tvlauncher/com.experience.tvlauncher.HomeActivity"
UPDATES_ACTIVITY = "com.experience.tvlauncher/com.experience.tvlauncher.SystemUpdatesActivity"
SYSTEM_UPDATE_ACTION = "android.settings.SYSTEM_UPDATE_SETTINGS"
# HOME activities that run before the launcher (setup flow) or are the platform fallback;
# they are excluded when deciding which launcher is the default after setup.
SETUP_HOME_PACKAGES = {"org.lineageos.setupwizard", "com.google.android.tungsten.setupwraith",
                       "com.android.tv.provision"}
FALLBACK_HOME = {"com.android.tv.settings/com.android.tv.settings.system.FallbackHome",
                 "com.android.settings/com.android.settings.FallbackHome"}

OVERLAYS = ["ExperienceOverlayFramework"] + [f"ExperienceAccent{a}" for a in
            ("Indigo", "Azure", "Teal", "Verdant", "Amber", "Coral", "Rose", "Violet", "Graphite")]

# Signature-level permissions an Experience app requests that our (non-platform) key
# cannot get on this base, with the reason that is acceptable. Anything else of that
# kind fails the repack.
TOLERATED_UNGRANTED = {
    "com.experience.settings": {
        "android.permission.DEVICE_POWER":
            "battery saver also works with POWER_SAVER (privileged, allowlisted); the Battery page is hidden on TV",
    },
}

APP_DIRS = ["/system/app", "/system/priv-app", "/system/product/app", "/system/product/priv-app",
            "/system/system_ext/app", "/system/system_ext/priv-app"]
PRIV_DIRS = ("/system/priv-app/", "/system/product/priv-app/", "/system/system_ext/priv-app/")

ANDROID_NS = "http://schemas.android.com/apk/res/android:"


# --------------------------------------------------------------------------------------
# Manifest parsing (aapt2 dump xmltree)
# --------------------------------------------------------------------------------------

class Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag):
        self.tag, self.attrs, self.children = tag, {}, []

    def iter(self, tag=None):
        for c in self.children:
            if tag is None or c.tag == tag:
                yield c
            yield from c.iter(tag)

    def get(self, name, default=None):
        return self.attrs.get(name, default)


_E = re.compile(r"^(\s*)E: (\S+)")
_A = re.compile(r"^(\s*)A: (?:http://schemas\.android\.com/apk/res/android:)?([\w:.-]+?)(?:\(0x[0-9a-f]+\))?=(.*)$")


def _value(raw):
    raw = raw.strip()
    m = re.match(r'^"(.*)" \(Raw: ', raw) or re.match(r'^"(.*)"$', raw)
    if m:
        return m.group(1)
    if raw in ("true", "false"):
        return raw == "true"
    m = re.match(r"^\(type 0x[0-9a-f]+\)0x([0-9a-f]+)$", raw)
    if m:
        v = int(m.group(1), 16)
        return v - (1 << 32) if v & 0x80000000 else v
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"0x[0-9a-f]+", raw):
        return int(raw, 16)
    return raw  # resource reference (@0x...) or anything else: kept as text


def parse_xmltree(text):
    root = Node("#root")
    stack = [(-1, root)]
    for line in text.splitlines():
        m = _E.match(line)
        if m:
            ind = len(m.group(1))
            while stack[-1][0] >= ind:
                stack.pop()
            node = Node(m.group(2))
            stack[-1][1].children.append(node)
            stack.append((ind, node))
            continue
        m = _A.match(line)
        if m and len(stack) > 1:
            stack[-1][1].attrs[m.group(2)] = _value(m.group(3))
    return root


def xmltree(aapt2, apk):
    r = subprocess.run([aapt2, "dump", "xmltree", apk, "--file", "AndroidManifest.xml"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"aapt2 cannot read the manifest of {apk}: {r.stderr.strip()[:300]}")
    return parse_xmltree(r.stdout)


def full_name(pkg, name):
    if not isinstance(name, str):
        return str(name)
    if name.startswith("."):
        return pkg + name
    if "." not in name:
        return f"{pkg}.{name}"
    return name


def manifest_info(aapt2, apk):
    root = xmltree(aapt2, apk)
    man = next(root.iter("manifest"), None)
    if man is None:
        raise RuntimeError(f"{apk}: no <manifest>")
    pkg = man.get("package")
    app = next(man.iter("application"), None)
    app_enabled = app.get("enabled", True) if app is not None else True
    info = {
        "package": pkg,
        "sharedUserId": man.get("sharedUserId"),
        "uses_permissions": sorted({n.get("name") for t in ("uses-permission", "uses-permission-sdk-23")
                                    for n in man.iter(t) if n.get("name")}),
        "permissions_defined": {n.get("name"): n.get("protectionLevel", 0) for n in man.iter("permission")
                                if n.get("name")},
        "app_enabled": app_enabled,
        "extract_native_libs": app.get("extractNativeLibs", True) if app is not None else True,
        "components": [],
    }
    if app is None:
        return info
    for kind in ("activity", "activity-alias", "service", "receiver", "provider"):
        for c in app.iter(kind):
            name = full_name(pkg, c.get("name"))
            filters = []
            for f in c.iter("intent-filter"):
                filters.append({
                    "priority": f.get("priority", 0) if isinstance(f.get("priority", 0), int) else 0,
                    "actions": sorted(a.get("name") for a in f.iter("action") if a.get("name")),
                    "categories": sorted(a.get("name") for a in f.iter("category") if a.get("name")),
                })
            info["components"].append({
                "kind": kind, "name": name,
                "target": full_name(pkg, c.get("targetActivity")) if kind == "activity-alias" else None,
                "enabled": c.get("enabled", True), "exported": c.get("exported"),
                "permission": c.get("permission"), "filters": filters,
            })
    return info


# --------------------------------------------------------------------------------------
# Permissions
# --------------------------------------------------------------------------------------

PRIVILEGED, DEVELOPMENT, APPOP, PRE23, PREINSTALLED = 0x10, 0x20, 0x40, 0x80, 0x400


def grant_class(level, privileged_app):
    """How Android 11 treats a requested permission of protectionLevel `level` for a
    system app NOT signed with the platform key (PermissionManagerService R,
    grantSignaturePermission): 'normal', 'runtime', 'privileged' (needs the priv-app
    allowlist), 'preinstalled' (granted to system apps), 'appop' (user grants it),
    'development' (adb only) or 'denied'."""
    base, flags = level & 0xF, level & ~0xF
    if base == 0:
        return "normal"
    if base == 1:
        return "runtime"
    if base == 3:  # signatureOrSystem == signature|privileged
        flags |= PRIVILEGED
    if flags & PRIVILEGED and privileged_app:
        return "privileged"
    if flags & PREINSTALLED:
        return "preinstalled"
    if flags & APPOP:
        return "appop"
    if flags & DEVELOPMENT:
        return "development"
    return "denied"


def permission_report(info, platform_levels, privileged_app):
    """Classify every permission an APK requests against the image's platform."""
    out = {}
    for p in info["uses_permissions"]:
        if p in info["permissions_defined"]:
            out[p] = "own"           # defined by the app itself (signature of its own key)
        elif p in platform_levels:
            out[p] = grant_class(platform_levels[p], privileged_app)
        else:
            out[p] = "undefined"     # not defined by the platform: Android ignores the request
    return out


def check_app_manifest(module, info, platform_levels, privileged_app):
    """Errors that must stop a TV repack: system shared UID, or a signature permission
    our key cannot hold that is not explicitly tolerated."""
    errors = []
    suid = info.get("sharedUserId")
    if suid and str(suid).startswith("android.uid."):
        errors.append(f"{module} declares sharedUserId {suid}: it needs the platform key, which this base does not share")
    if PACKAGES.get(module) and info["package"] != PACKAGES[module]:
        errors.append(f"{module}.apk has package {info['package']}, expected {PACKAGES[module]}")
    rep = permission_report(info, platform_levels, privileged_app)
    tolerated = TOLERATED_UNGRANTED.get(info["package"], {})
    for p, cls in sorted(rep.items()):
        if cls == "denied" and p not in tolerated:
            what = "signature-only" if privileged_app else "signature/privileged (app is not in priv-app)"
            errors.append(f"{module} requests {p} ({what}); our key cannot hold it on this base")
    return errors, rep


# --------------------------------------------------------------------------------------
# Intent resolution as PackageManager R sets it up for system apps
# --------------------------------------------------------------------------------------

def effective_priority(priority, privileged_app):
    """PackageManagerService.adjustPriority (R): a non-privileged app can never declare a
    priority above 0; privileged system apps keep theirs for non-protected actions
    (HOME and SYSTEM_UPDATE_SETTINGS are not protected)."""
    if priority > 0 and not privileged_app:
        return 0
    return priority


def handlers(apps, action, category=None):
    """[(priority, component, apk_path, enabled_note)] of enabled activities handling action
    (+category) across `apps` = [(apk_path, privileged, manifest_info)]."""
    out = []
    for path, privileged, info in apps:
        if info["app_enabled"] is False:
            continue
        for c in info["components"]:
            if c["kind"] not in ("activity", "activity-alias") or c["enabled"] is False:
                continue
            for f in c["filters"]:
                if action not in f["actions"]:
                    continue
                if category and category not in f["categories"]:
                    continue
                note = "enabled" if c["enabled"] is True else f"enabled={c['enabled']}"
                out.append((effective_priority(f["priority"], privileged), f"{info['package']}/{c['name']}", path, note))
    return sorted(out, key=lambda t: (-t[0], t[1]))


def default_home(apps):
    """(winner or None, ranked candidates) for HOME after setup: highest-priority enabled
    HOME activity excluding the setup wizards and the Settings fallback; None on a tie
    (HomeRoleBehavior has no fallback holder then)."""
    cands = [h for h in handlers(apps, "android.intent.action.MAIN", "android.intent.category.HOME")
             if h[1] not in FALLBACK_HOME and h[1].split("/")[0] not in SETUP_HOME_PACKAGES]
    if not cands:
        return None, cands
    top = [c for c in cands if c[0] == cands[0][0]]
    return (top[0][1] if len(top) == 1 else None), cands


def top_handler(apps, action):
    cands = handlers(apps, action, "android.intent.category.DEFAULT")
    if not cands:
        return None, cands
    top = [c for c in cands if c[0] == cands[0][0]]
    return (top[0][1] if len(top) == 1 else None), cands


# --------------------------------------------------------------------------------------
# Native libraries
# --------------------------------------------------------------------------------------

def native_libs(apk):
    """{'abis': [...], 'problems': [...]} for lib/<abi>/*.so entries: armeabi-v7a must be
    present when any ABI is, and every .so stored uncompressed at a 4 KiB-aligned offset
    (so it loads straight from the APK with extractNativeLibs=false)."""
    abis, problems = set(), []
    with open(apk, "rb") as raw, zipfile.ZipFile(apk) as z:
        for zi in z.infolist():
            m = re.match(r"^lib/([^/]+)/[^/]+\.so$", zi.filename)
            if not m:
                continue
            abis.add(m.group(1))
            if zi.compress_type != zipfile.ZIP_STORED:
                problems.append(f"{zi.filename} is compressed")
                continue
            raw.seek(zi.header_offset)
            hdr = raw.read(30)
            n, e = struct.unpack("<HH", hdr[26:30])
            off = zi.header_offset + 30 + n + e
            if off % 4096:
                problems.append(f"{zi.filename} not page-aligned (offset {off})")
    if abis and "armeabi-v7a" not in abis:
        problems.append("no armeabi-v7a libraries (the base is 32-bit only): " + ",".join(sorted(abis)))
    return {"abis": sorted(abis), "problems": problems}


def parse_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k] = v
    return props


def debugfs_cat(image, path):
    r = subprocess.run(["debugfs", "-R", f'cat "{path}"', image], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def image_props(image):
    """Merged properties in init's load order for a system-as-root GSI (later wins)."""
    props = {}
    for p in ("/system/etc/prop.default", "/system/build.prop", "/system/system_ext/build.prop",
              "/system/product/build.prop"):
        props.update(parse_props(debugfs_cat(image, p)))
    return props


def rdump_apps(image, dest):
    """Copy the app directories (and framework-res.apk) out of the image into dest; returns
    [(image_path, local_path, privileged)] for every .apk found."""
    os.makedirs(dest, exist_ok=True)
    found = []
    for d in APP_DIRS:
        local = os.path.join(dest, d.strip("/").replace("/", "_"))
        os.makedirs(local, exist_ok=True)
        subprocess.run(["debugfs", "-R", f'rdump "{d}" "{local}"', image], capture_output=True, text=True)
        top = os.path.join(local, os.path.basename(d))
        for root, _dirs, files in os.walk(top):
            for f in files:
                if f.endswith(".apk"):
                    lp = os.path.join(root, f)
                    ip = d + "/" + os.path.relpath(lp, top)
                    found.append((ip, lp, ip.startswith(PRIV_DIRS)))
    fw = os.path.join(dest, "framework-res.apk")
    subprocess.run(["debugfs", "-R", f'dump /system/framework/framework-res.apk "{fw}"', image], capture_output=True)
    if os.path.isfile(fw):
        found.append(("/system/framework/framework-res.apk", fw, True))
    return sorted(found)
