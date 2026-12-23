#!/usr/bin/env python3
"""Print the manifest JSON of an Experience Desktop OS build (called by remaster.sh)."""
import argparse
import hashlib
import json
import os


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def lock(path):
    out = {}
    for ln in open(path):
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            out[k] = v
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("plan", "lock", "config", "out-dir", "name", "system-img-bytes", "system-img-sha256",
              "system-sfs-bytes", "iso-bytes", "epoch", "volid"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--sfs-comp", default="zstd")
    ap.add_argument("--install-img-deleted", action="append", default=[])
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    base = lock(a.lock)
    apps, overlay = [], []
    for f in plan["files"]:
        e = {"path": f["dst"], "bytes": os.path.getsize(f["src"]), "sha256": sha256(f["src"])}
        if f.get("module") == "overlay":
            overlay.append(e)
        else:
            apps.append(dict(e, module=f["module"], name=os.path.basename(os.path.dirname(f["dst"]))))
    iso = os.path.join(a.out_dir, a.name + ".iso")
    parts = sorted(p for p in os.listdir(a.out_dir) if p.startswith(a.name + ".iso.part"))
    m = {
        "format": 1,
        "product": "Experience Desktop OS",
        "version": a.version,
        "arch": "x86_64",
        "android": base.get("android"),
        "base": {k: base.get(k) for k in ("name", "url", "bytes", "sha256", "version", "android", "base_label",
                                           "kernel_release", "kernel_source_url", "kernel_source_ref",
                                           "kernel_source_branch", "kernelsu_source_url", "kernelsu_source_ref",
                                           "installer_source_url", "installer_source_ref", "manifest_url",
                                           "manifest_ref")},
        "base_credit": f"Based on BlissOS {base.get('version')} FOSS (Android {base.get('android')}), "
                       "an Android-x86 derivative; kernel and Android framework are the base's, unmodified.",
        "source_date_epoch": int(a.epoch),
        "iso": {"name": os.path.basename(iso), "volume_id": a.volid, "bytes": int(a.iso_bytes),
                "sha256": sha256(iso) if os.path.exists(iso) else None,
                "parts": [{"name": p, "bytes": os.path.getsize(os.path.join(a.out_dir, p)),
                           "sha256": sha256(os.path.join(a.out_dir, p))} for p in parts]},
        "system_img": {"bytes": int(a.system_img_bytes), "sha256": a.system_img_sha256,
                       "container": f"system.sfs (squashfs, {a.sfs_comp}, 1 MiB blocks)", "system_sfs_bytes": int(a.system_sfs_bytes)},
        "apps": apps,
        "overlay": overlay,
        "removed": plan["remove"],
        "replaced": [r["dst"] for r in plan["replace"]],
        "properties_added": (plan.get("prop_append") or {}).get("lines", []),
        "properties_changed": (plan.get("prop_set") or {}).get("set", {}),
        "install_img_deleted": a.install_img_deleted,
        "tested": "Only what the CI QEMU boot test reports (boot-test.json); nothing has been tested on a real PC.",
    }
    print(json.dumps(m, indent=2))


if __name__ == "__main__":
    main()
