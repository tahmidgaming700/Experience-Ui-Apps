#!/usr/bin/env python3
"""Optional "data not encrypted" (DFE) overlay for the Huawei Y9 2019 (JKM) PixelOS 14 build.

See docs/y9-dfe/README.md. Nothing here touches a device: it only reads and writes files in this
repository (or a path given on the command line).

  dfe.py verify             check mobile/y9-dfe/system-overlay (payload, manifest, rc allow-list)
                            and that scripts/gsi/make-erofs-system.py accepts the manifest
  dfe.py derive STOCK OUT   write the overlay fstab from the stock vendor fstab STOCK
                            (/vendor/etc/fstab.kirin710 of JKM-LGRP2-OVS 9.1.0.373, SHA-256 pinned)
  dfe.py manifest           rewrite system-overlay/manifest.json from the payload (sorted, stable)
  dfe.py check-base DIR     check an extracted GSI tree (DIR/system/...) before adding the overlay:
                            TrebleDroid's init FDE fallback, the init mounton rule, no overlay yet

The overlay fstab is the stock file with exactly one token removed:
",fileencryption=aes-256-xts:aes-256-cts" on the /data line. verify puts it back and checks the
result against the stock SHA-256, so the stock file itself does not need to be in the repository.
"""
import hashlib
import importlib.util
import json
import os
import re
import sys

sys.dont_write_bytecode = True

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
OVERLAY = os.path.join(ROOT, "mobile", "y9-dfe", "system-overlay")
MANIFEST = os.path.join(OVERLAY, "manifest.json")
MAKE_EROFS = os.path.join(ROOT, "scripts", "gsi", "make-erofs-system.py")

# /vendor/etc/fstab.kirin710 in the VENDOR item of JKM-LGRP2-OVS 9.1.0.373 (update_full_base.zip,
# SHA-256 a32c67f5... in scripts/twrp/jkm_stock.py), read from the EROFS image (label
# u:object_r:vendor_configs_file:s0, mode 0644, 0:0).
STOCK_SHA256 = "5b22740a4b87eeb38e06b282c1c019a210f1cab51faaf0a3eabee7ca3ce7dce3"
STOCK_SIZE = 2264
VENDOR_FINGERPRINT = ("kirin710/kirin710/kirin710:9/PPR1.180610.011/root202112101011:"
                      "user/release-keys")
TOKEN = b",fileencryption=aes-256-xts:aes-256-cts"
DATA_PREFIX = b"/dev/block/by-name/userdata"

RC_REL = "system/etc/init/altura-dfe.rc"
FSTAB_REL = "system/etc/altura-dfe/fstab.kirin710"
DIR_REL = "system/etc/altura-dfe"
RC_LINES = [
    "on init && property:ro.hardware=kirin710 && property:ro.vendor.build.fingerprint="
    + VENDOR_FINGERPRINT,
    "    mount none /system/etc/altura-dfe/fstab.kirin710 /vendor/etc/fstab.kirin710 bind",
]
# Flags that would bring encryption (or a format) back on any line of the overlay fstab.
FORBIDDEN_FLAGS = ("fileencryption", "forceencrypt", "forcefdeorfbe", "encryptable",
                   "metadata_encryption", "keydirectory", "formattable", "fsverity")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def fail(msg):
    sys.exit("dfe.py: " + msg)


def derive_bytes(stock):
    if sha256(stock) != STOCK_SHA256 or len(stock) != STOCK_SIZE:
        fail(f"stock fstab SHA-256 {sha256(stock)} / {len(stock)} bytes, expected {STOCK_SHA256} / {STOCK_SIZE}")
    lines = stock.split(b"\n")
    hits = [i for i, line in enumerate(lines) if TOKEN in line]
    if len(hits) != 1 or not lines[hits[0]].startswith(DATA_PREFIX) or stock.count(TOKEN) != 1:
        fail("the stock fstab does not have exactly one fileencryption flag on the /data line")
    lines[hits[0]] = lines[hits[0]].replace(TOKEN, b"")
    return b"\n".join(lines)


def restore_bytes(dfe):
    """Put the removed token back (inverse of derive_bytes)."""
    lines = dfe.split(b"\n")
    hits = [i for i, line in enumerate(lines) if line.startswith(DATA_PREFIX)]
    if len(hits) != 1:
        fail("the overlay fstab must have exactly one /data (userdata) line")
    line = lines[hits[0]]
    if not line.endswith(b" wait,check,reservedsize=20M"):
        fail("the overlay fstab /data line does not end with 'wait,check,reservedsize=20M'")
    lines[hits[0]] = line[: -len(b",reservedsize=20M")] + TOKEN + b",reservedsize=20M"
    return b"\n".join(lines)


def manifest_entries():
    def f(rel, label):
        p = os.path.join(OVERLAY, "payload", rel)
        b = open(p, "rb").read()
        return {"path": "/" + rel, "payload": "payload/" + rel, "sha256": sha256(b), "size": len(b),
                "mode": "0644", "uid": 0, "gid": 0, "selinux": label}
    return {
        "comment": ("Optional DFE overlay for the JKM PixelOS 14 build (make-erofs-system.py --add-manifest). "
                    "Not used by any workflow. See docs/y9-dfe/README.md."),
        "requires": {
            "vendor_fstab": "/vendor/etc/fstab.kirin710",
            "vendor_fstab_sha256": STOCK_SHA256,
            "vendor_fingerprint": VENDOR_FINGERPRINT,
            "gsi": "TrebleDroid-based Android 14 (init allows vendor_configs_file mounton)",
        },
        "dirs": [{"path": "/" + DIR_REL, "mode": "0755", "uid": 0, "gid": 0,
                  "selinux": "u:object_r:system_file:s0"}],
        "files": [f(RC_REL, "u:object_r:system_file:s0"),
                  f(FSTAB_REL, "u:object_r:vendor_configs_file:s0")],
    }


def rc_problems(text):
    probs = []
    body = [line for line in text.split("\n") if line.strip() and not line.lstrip().startswith("#")]
    if body != RC_LINES:
        probs.append("altura-dfe.rc must contain exactly the two allowed lines (on init ... / mount ... bind), got: %r" % body)
    for word in ("exec", "write", "rm ", "mkfs", "format", "wipe", "reboot", "setprop", "start", "dd "):
        for line in body:
            if re.search(r"(^|\s)" + re.escape(word.strip()) + r"(\s|$)", line):
                probs.append(f"altura-dfe.rc: forbidden command {word.strip()!r}")
    return probs


def fstab_problems(dfe):
    probs = []
    for n, line in enumerate(dfe.decode("ascii").split("\n"), 1):
        if line.lstrip().startswith("#"):
            continue
        for flag in FORBIDDEN_FLAGS:
            if flag in line:
                probs.append(f"overlay fstab line {n}: {flag} present")
    restored = restore_bytes(dfe)
    if sha256(restored) != STOCK_SHA256 or len(restored) != STOCK_SIZE:
        probs.append("overlay fstab + the removed token is not the stock fstab "
                     f"({sha256(restored)} / {len(restored)} bytes)")
    elif derive_bytes(restored) != dfe:
        probs.append("overlay fstab differs from derive(stock)")
    return probs


def load_make_erofs():
    spec = importlib.util.spec_from_file_location("make_erofs_system", MAKE_EROFS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cmd_verify():
    probs = []
    rc = open(os.path.join(OVERLAY, "payload", RC_REL), encoding="ascii").read()
    probs += rc_problems(rc)
    probs += fstab_problems(open(os.path.join(OVERLAY, "payload", FSTAB_REL), "rb").read())
    want = manifest_entries()
    have = json.load(open(MANIFEST))
    if have != want:
        probs.append("manifest.json is not what 'dfe.py manifest' writes (run it and review the diff)")
    payload_files = sorted(os.path.relpath(os.path.join(d, n), os.path.join(OVERLAY, "payload"))
                           for d, _s, ns in os.walk(os.path.join(OVERLAY, "payload")) for n in ns)
    if payload_files != sorted([RC_REL, FSTAB_REL]):
        probs.append(f"unexpected payload files: {payload_files}")
    if not probs and os.path.isfile(MAKE_EROFS):
        try:
            _man, adds, _p = load_make_erofs().load_additions(MANIFEST)
        except SystemExit as e:
            probs.append(f"make-erofs-system.py load_additions refused the manifest: {e}")
        else:
            got = sorted((a["path"], a["kind"], a["selinux"]) for a in adds)
            exp = sorted([("/" + DIR_REL, "d", "u:object_r:system_file:s0"),
                          ("/" + RC_REL, "f", "u:object_r:system_file:s0"),
                          ("/" + FSTAB_REL, "f", "u:object_r:vendor_configs_file:s0")])
            if got != exp:
                probs.append(f"load_additions returned {got}")
    if probs:
        for p in probs:
            print("FAIL: " + p)
        sys.exit(1)
    print("dfe overlay OK: rc allow-list, fstab = stock minus fileencryption, manifest pins, "
          "make-erofs-system.py accepts it")


# The TrebleDroid policy line that lets init bind-mount over a vendor_configs_file file
# (device_phh_treble sepolicy/vndk_detect.te; in system_ext_sepolicy.cil of both JKM GSIs).
MOUNTON_RULE = "(allow init vendor_configs_file (file (getattr mounton)))"
# Upstream fs_mgr logs this for forceencrypt=/forcefdeorfbe= and refuses the fstab; TrebleDroid's
# platform_system_core patch "FDE is dead. Fallback FDE to no encryption" removes the message.
UPSTREAM_REFUSAL = b"flag no longer supported"


def base_problems(base):
    probs = []
    cil = os.path.join(base, "system", "system_ext", "etc", "selinux", "system_ext_sepolicy.cil")
    init = os.path.join(base, "system", "bin", "init")
    try:
        text = open(cil, encoding="utf-8", errors="replace").read()
    except OSError:
        text = None
        probs.append("no system/system_ext/etc/selinux/system_ext_sepolicy.cil in the base")
    if text is not None and MOUNTON_RULE not in " ".join(text.split()):
        probs.append("the base's system_ext policy lacks " + MOUNTON_RULE)
    try:
        blob = open(init, "rb").read()
    except OSError:
        blob = None
        probs.append("no system/bin/init in the base")
    if blob is not None:
        if UPSTREAM_REFUSAL in blob:
            probs.append("system/bin/init still has upstream fs_mgr's 'flag no longer supported' (not TrebleDroid)")
        if b"forcefdeorfbe=" not in blob or b"fileencryption=" not in blob:
            probs.append("system/bin/init does not look like an Android init with fs_mgr")
    for rel in (RC_REL, DIR_REL):
        if os.path.lexists(os.path.join(base, rel)):
            probs.append(f"the base already has /{rel}")
    return probs


def main(argv):
    if not argv or argv[0] == "verify":
        cmd_verify()
    elif argv[0] == "derive" and len(argv) == 3:
        out = derive_bytes(open(argv[1], "rb").read())
        with open(argv[2], "wb") as f:
            f.write(out)
        print(f"wrote {argv[2]} ({len(out)} bytes, SHA-256 {sha256(out)})")
    elif argv[0] == "check-base" and len(argv) == 2:
        probs = base_problems(argv[1])
        for p in probs:
            print("FAIL: " + p)
        if probs:
            sys.exit(1)
        print("base OK for the DFE overlay: TrebleDroid FDE fallback in init, init mounton rule, no overlay yet")
    elif argv[0] == "manifest" and len(argv) == 1:
        with open(MANIFEST, "w") as f:
            json.dump(manifest_entries(), f, indent=2)
            f.write("\n")
        print("wrote " + os.path.relpath(MANIFEST, ROOT))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
