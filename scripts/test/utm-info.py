#!/usr/bin/env python3
"""Helper of utm-extract.sh: GPT reader and the system-info.json / summary writer.

  utm-info.py gpt HEAD.bin DISK_SIZE          partition table (from the first MiB of a disk) as JSON
  utm-info.py describe OUTDIR [--source S] [--zip-sha256 H] [--zip-size N] [--main-disk NAME]
                                              assemble system-info.json from utm-extract.sh's files
  utm-info.py summary system-info.json        Markdown tables for a report
"""
import argparse
import json
import os
import plistlib
import re
import struct
import sys
import uuid
import xml.etree.ElementTree as ET

GPT_TYPES = {"C12A7328-F81F-11D2-BA4B-00A0C93EC93B": "EFI system partition",
             "0FC63DAF-8483-4772-8E79-3D69D8477DE4": "Linux filesystem",
             "21686148-6449-6E6F-744E-656564454649": "BIOS boot partition"}


def read_gpt(path, disk_size):
    with open(path, "rb") as f:
        data = f.read()
    for sector in (512, 4096):
        head = data[sector:sector + 92]
        if head[:8] != b"EFI PART":
            continue
        entries_lba, count, entry_size = struct.unpack_from("<QII", head, 72)
        table = data[entries_lba * sector:entries_lba * sector + count * entry_size]
        parts = []
        for i in range(count):
            e = table[i * entry_size:(i + 1) * entry_size]
            if len(e) < 128 or e[:16] == b"\0" * 16:
                continue
            first, last = struct.unpack_from("<QQ", e, 32)
            type_guid = str(uuid.UUID(bytes_le=e[:16])).upper()
            parts.append({"number": i + 1, "name": e[56:128].decode("utf-16-le", "replace").split("\0", 1)[0],
                          "offset": first * sector, "size": (last - first + 1) * sector,
                          "type_guid": type_guid, "type": GPT_TYPES.get(type_guid, type_guid)})
        return {"table": "gpt", "sector_size": sector, "disk_size": disk_size,
                "disk_guid": str(uuid.UUID(bytes_le=head[56:72])).upper(), "partitions": parts}
    return {"table": "none" if not any(data) else "unknown", "disk_size": disk_size, "partitions": [],
            "note": "first MiB is all zeros (blank disk)" if not any(data) else "no GPT header"}


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def read_text(path):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def props(path):
    out = {}
    for line in (read_text(path) or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def xml_root(path):
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None


def describe(out, source, zip_sha, zip_size, main_disk):
    cfg = os.path.join(out, "config")
    info = {"source": source, "zip_sha256": zip_sha or None, "zip_size": int(zip_size) if zip_size else None,
            "bundle_files": (read_text(os.path.join(cfg, "zip-listing.txt")) or "").split("\n")[:-1]}

    try:
        with open(os.path.join(cfg, "config.plist"), "rb") as f:
            pl = plistlib.load(f)
    except Exception as e:      # a malformed plist must not stop the extraction
        pl = {}
        info["config_plist_error"] = str(e)
    system, qemu = pl.get("System", {}), pl.get("QEMU", {})
    info["utm_config"] = {
        "name": pl.get("Information", {}).get("Name"), "notes": pl.get("Information", {}).get("Notes"),
        "backend": pl.get("Backend"), "architecture": system.get("Architecture"), "machine": system.get("Target"),
        "cpu": system.get("CPU"), "cpu_count": system.get("CPUCount"), "memory_mib": system.get("MemorySize"),
        "uefi_boot": qemu.get("UEFIBoot"), "hypervisor": qemu.get("Hypervisor"), "rng_device": qemu.get("RNGDevice"),
        "tpm": qemu.get("TPMDevice"), "additional_arguments": qemu.get("AdditionalArguments"),
        "drives": [{"image": d.get("ImageName"), "interface": d.get("Interface"), "type": d.get("ImageType"),
                    "read_only": d.get("ReadOnly")} for d in pl.get("Drive", [])],
        "display": [d.get("Hardware") for d in pl.get("Display", [])],
        "network": [{"hardware": n.get("Hardware"), "mode": n.get("Mode")} for n in pl.get("Network", [])],
        "sound": [s.get("Hardware") for s in pl.get("Sound", [])],
        "serial_ports": len(pl.get("Serial", [])),
    }

    disks = []
    for name in (read_text(os.path.join(cfg, "disks.txt")) or "").split():
        qi = load_json(os.path.join(cfg, f"qemu-img-info.{name}.json"), {})
        gpt = load_json(os.path.join(cfg, f"gpt.{name}.json"), {})
        disks.append({"file": f"Data/{name}", "format": qi.get("format"), "virtual_size": qi.get("virtual-size"),
                      "file_size": qi.get("actual-size"), "partition_table": gpt.get("table"),
                      "table_note": gpt.get("note"), "partitions": gpt.get("partitions", [])})
    info["disks"] = disks
    info["main_disk"] = main_disk

    boot = load_json(os.path.join(cfg, "boot-header.json"), {})
    vboot = load_json(os.path.join(cfg, "vendor_boot-header.json"), {})
    grub = read_text(os.path.join(cfg, "grub.cfg"))
    esp = read_text(os.path.join(cfg, "esp-files.txt")) or ""
    bootconfig = read_text(os.path.join(out, "bootconfig.txt")) or ""
    cmdline = (read_text(os.path.join(out, "cmdline.txt")) or "").strip()
    androidboot = dict(re.findall(r"(androidboot\.[\w.]+)=(\"[^\"]*\"|\S+)", cmdline + "\n" + bootconfig))
    info["boot_chain"] = {
        "method": ("UEFI firmware -> EFI/BOOT/BOOTAA64.EFI (GRUB) on the EFI system partition -> grub.cfg loads "
                   "kernel + ramdisk from the Android 'boot' partition, ramdisk fragments + bootconfig from "
                   "'vendor_boot'") if grub else "no GRUB configuration found on an EFI system partition",
        "efi_system_partition": any(p["name"] == "EFI" or p["type"] == "EFI system partition"
                                    for d in disks for p in d["partitions"]),
        "esp_files": [l.strip() for l in esp.splitlines() if l.strip()][:40],
        "grub_cfg": bool(grub),
        "grub_menu_entries": re.findall(r'menuentry "([^"]+)"', grub or "")[:6] if grub else [],
        "grub_gsi_entries": re.findall(r'menuentry "(Boot GSI[^"]*)"[^\n]*\n[^\n]*\n\s*boot_android ([^\n]+)', grub or ""),
        "grub_ab_enable": (re.search(r"set ab_enable=(\w+)", grub or "") or [None, None])[1],
        "grubenv": read_text(os.path.join(cfg, "grubenv")),
        "boot_image": {k: boot.get(k) for k in ("header_version", "kernel_size", "ramdisk_size", "os_version",
                                                "os_patch_level", "cmdline")},
        "kernel_version": boot.get("kernel_version"),
        "vendor_boot_image": {k: vboot.get(k) for k in ("header_version", "page_size", "vendor_ramdisk_size",
                                                        "dtb_size", "bootconfig_size", "cmdline")},
        "vendor_ramdisk_fragments": [{k: f.get(k) for k in ("name", "type", "size")} for f in vboot.get("fragments", [])],
        "cmdline": cmdline,
        "bootconfig": [l for l in bootconfig.splitlines() if l.strip()],
        "androidboot": androidboot,
        "first_stage_fstabs": sorted(f for f in os.listdir(cfg) if re.match(r"(vendor_)?ramdisk\..*fstab", f)),
        "kernel_modules_in_ramdisk": sum(1 for l in (read_text(os.path.join(cfg, "vendor_ramdisk-files.txt")) or "").splitlines()
                                         if l.endswith(".ko")),
    }

    sup = load_json(os.path.join(cfg, "super-metadata.json"), {})
    names = [p["name"] for p in sup.get("partitions", [])]
    info["android_partitions"] = {
        "super": True, "dynamic_partitions": True,
        "super_size": (sup.get("block_devices") or [{}])[0].get("size"),
        "lp_metadata_version": sup.get("version"), "metadata_slots": (sup.get("geometry") or {}).get("metadata_slot_count"),
        "groups": [{"name": g["name"], "maximum_size": g["maximum_size"]} for g in sup.get("groups", [])],
        "logical_partitions": [{"name": p["name"], "size": p["size"], "group": p["group"], "readonly": p["readonly"],
                                "extents": len(p["extents"])} for p in sup.get("partitions", [])],
        "used_bytes": sup.get("used_bytes"),
        "free_bytes": ((sup.get("block_devices") or [{}])[0].get("size") or 0) - (sup.get("used_bytes") or 0),
        "virtual_ab": sup.get("virtual_ab"),
        "ab": bool(sup.get("slot_suffixed")) or any(p["name"].endswith(("_a", "_b")) for d in disks for p in d["partitions"]),
        "ab_evidence": "partition names carry _a/_b suffixes" if sup.get("slot_suffixed") else
                       "no _a/_b suffix on GPT or logical partitions (non-A/B); recovery is a separate partition",
        "filesystems": {lp: (read_text(os.path.join(cfg, f"{lp}.fstype")) or "").strip() or None
                        for lp in ("system", "vendor", "odm")},
    }
    if "system" in names:
        info["control_system_dev"] = f"dm-{names.index('system')}"

    vp = props(os.path.join(cfg, "vendor", "build.prop"))
    vp.update({k: v for k, v in props(os.path.join(cfg, "vendor", "default.prop")).items() if k not in vp})
    manifest = xml_root(os.path.join(cfg, "vendor", "etc", "vintf", "manifest.xml"))
    matrix = xml_root(os.path.join(cfg, "vendor", "etc", "vintf", "compatibility_matrix.xml"))
    frag_dir = os.path.join(cfg, "vendor", "etc", "vintf", "manifest")
    vendor_etc = os.path.join(cfg, "vendor", "etc")
    info["vendor"] = {
        "image": "vendor.img", "filesystem": info["android_partitions"]["filesystems"]["vendor"],
        "size": os.path.getsize(os.path.join(out, "vendor.img")) if os.path.exists(os.path.join(out, "vendor.img")) else None,
        "props": {k: vp.get(k) for k in ("ro.vendor.build.fingerprint", "ro.vendor.build.version.sdk",
                                         "ro.vendor.build.version.release", "ro.board.api_level", "ro.board.first_api_level",
                                         "ro.vendor.api_level", "ro.product.first_api_level", "ro.vndk.version",
                                         "ro.vendor.product.cpu.abilist", "ro.vendor.product.cpu.abilist32",
                                         "ro.vendor.product.cpu.abilist64", "ro.product.cpu.abilist",
                                         "ro.boot.dynamic_partitions", "ro.vendor.build.security_patch")},
        "sepolicy_version": (read_text(os.path.join(vendor_etc, "selinux", "plat_sepolicy_vers.txt")) or "").strip() or None,
        "vintf_manifest": None if manifest is None else {
            "version": manifest.get("version"), "type": manifest.get("type"), "target_level": manifest.get("target-level"),
            "sepolicy_version": manifest.findtext("sepolicy/version"),
            "hals_in_main_manifest": [h.findtext("name") for h in manifest.findall("hal")]},
        "vintf_manifest_fragments": sorted(os.listdir(frag_dir)) if os.path.isdir(frag_dir) else [],
        "compatibility_matrix": None if matrix is None else {
            "version": matrix.get("version"), "type": matrix.get("type"),
            "required_framework_hals": [{"name": h.findtext("name"), "format": h.get("format"),
                                         "versions": [v.text for v in h.findall("version")]} for h in matrix.findall("hal")],
            "vendor_ndk": matrix.findtext("vendor-ndk/version"),
            "system_sdk": [v.text for v in matrix.findall("system-sdk/version")]},
        "fstabs": sorted(f for f in os.listdir(vendor_etc) if f.startswith("fstab.")) if os.path.isdir(vendor_etc) else [],
    }
    info["vendor"]["vndk"] = (info["vendor"]["props"].get("ro.vndk.version")
                              or (info["vendor"]["compatibility_matrix"] or {}).get("vendor_ndk")
                              or "none (VNDK-less vendor)")

    sp = props(os.path.join(cfg, "system", "build.prop"))
    info["vm_system"] = {
        "props": {k: sp.get(k) for k in ("ro.build.version.release", "ro.build.version.sdk", "ro.build.version.security_patch",
                                         "ro.system.build.fingerprint", "ro.build.fingerprint", "ro.build.type",
                                         "ro.system.product.cpu.abilist", "ro.treble.enabled", "ro.lineage.version",
                                         "ro.build.display.id")},
        "system_as_root_layout": "init" in (read_text(os.path.join(cfg, "system-root-files.txt")) or "").split(),
    }
    return info


def md_table(rows, header=("Item", "Value")):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in row) + " |")
    return "\n".join(out)


def mib(n):
    return "-" if n is None else (f"{n / (1 << 30):.2f} GiB" if n >= 1 << 30 else f"{n / (1 << 20):.1f} MiB")


def summary(info):
    u, b, a, v, s = info["utm_config"], info["boot_chain"], info["android_partitions"], info["vendor"], info["vm_system"]
    rows = [
        ["Bundle", f"{info['source']}" + (f" ({info['zip_size']} bytes, sha256 {info['zip_sha256']})" if info.get("zip_sha256") else "")],
        ["UTM config", f"backend {u['backend']}, {u['architecture']} / machine {u['machine']} / CPU {u['cpu']} x{u['cpu_count']}, "
                       f"{u['memory_mib']} MiB RAM, UEFI boot {u['uefi_boot']}, hypervisor {u['hypervisor']}"],
        ["UTM devices", f"drives: {', '.join(str(d['image']) + ' (' + str(d['interface']) + ')' for d in u['drives'])}; "
                        f"display {', '.join(map(str, u['display']))}; network {', '.join(str(n['hardware']) for n in u['network'])}; "
                        f"sound {', '.join(map(str, u['sound']))}; serial ports {u['serial_ports']}"],
    ]
    for d in info["disks"]:
        parts = ", ".join(f"{p['number']}:{p['name']} {mib(p['size'])}" for p in d["partitions"]) or (d.get("table_note") or "none")
        rows.append([f"Disk {d['file']}", f"{d['format']}, virtual {mib(d['virtual_size'])}, file {mib(d['file_size'])}; "
                                          f"partition table {d['partition_table']}: {parts}"])
    rows += [
        ["Boot method", b["method"]],
        ["GRUB GSI entries", "; ".join(f"{n} -> {arg.strip()}" for n, arg in b["grub_gsi_entries"]) or "none"],
        ["Kernel", b["kernel_version"] or "-"],
        ["boot image", f"header v{b['boot_image']['header_version']}, kernel {b['boot_image']['kernel_size']} bytes, "
                       f"ramdisk {b['boot_image']['ramdisk_size']} bytes, os_version {b['boot_image']['os_version']} "
                       f"({b['boot_image']['os_patch_level']})"],
        ["vendor_boot image", f"header v{b['vendor_boot_image']['header_version']}, vendor ramdisk "
                              f"{b['vendor_boot_image']['vendor_ramdisk_size']} bytes, dtb {b['vendor_boot_image']['dtb_size']} bytes, "
                              f"bootconfig {b['vendor_boot_image']['bootconfig_size']} bytes; kernel modules in ramdisk: "
                              f"{b['kernel_modules_in_ramdisk']}"],
        ["Kernel command line", f"`{b['cmdline']}`"],
        ["bootconfig", "`" + " ".join(b["bootconfig"]) + "`"],
        ["First-stage fstab files", ", ".join(b["first_stage_fstabs"]) or "none in the ramdisks"],
        ["super", f"{mib(a['super_size'])}, LP metadata v{a['lp_metadata_version']}, {a['metadata_slots']} metadata slots, "
                  f"used {mib(a['used_bytes'])}, free {mib(a['free_bytes'])}"],
        ["Logical partitions", ", ".join(f"{p['name']} {mib(p['size'])}" for p in a["logical_partitions"])],
        ["A/B", f"{'yes' if a['ab'] else 'no'} ({a['ab_evidence']}); GRUB ab_enable={b['grub_ab_enable']}; Virtual A/B flag {a['virtual_ab']}"],
        ["Filesystems", ", ".join(f"{k} {v_}" for k, v_ in a["filesystems"].items())],
        ["VM system", f"Android {s['props']['ro.build.version.release']} (SDK {s['props']['ro.build.version.sdk']}), "
                      f"security patch {s['props']['ro.build.version.security_patch']}, {s['props']['ro.system.build.fingerprint']}"],
        ["Vendor", f"Android {v['props']['ro.vendor.build.version.release']} (SDK {v['props']['ro.vendor.build.version.sdk']}), "
                   f"ro.board.api_level {v['props']['ro.board.api_level']}, ro.product.first_api_level {v['props']['ro.product.first_api_level']}, "
                   f"ABI list {v['props']['ro.vendor.product.cpu.abilist'] or v['props']['ro.product.cpu.abilist']}"],
        ["Vendor sepolicy version", v["sepolicy_version"] or "-"],
        ["Vendor VNDK", v["vndk"]],
        ["Vendor VINTF manifest", "-" if not v["vintf_manifest"] else
         f"version {v['vintf_manifest']['version']}, target-level {v['vintf_manifest']['target_level']}, "
         f"{len(v['vintf_manifest_fragments'])} fragment files"],
        ["Vendor compatibility matrix", "-" if not v["compatibility_matrix"] else
         "requires from the framework: " + (", ".join(f"{h['name']}@{'/'.join(h['versions'])}" for h in
                                                      v["compatibility_matrix"]["required_framework_hals"]) or "nothing")
         + f"; system-sdk {', '.join(v['compatibility_matrix']['system_sdk']) or '-'}"],
        ["Vendor fstab files", ", ".join(v["fstabs"]) or "-"],
    ]
    return md_table(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("gpt")
    p.add_argument("head")
    p.add_argument("disk_size", type=int)
    p = sub.add_parser("describe")
    p.add_argument("out")
    p.add_argument("--source", default="")
    p.add_argument("--zip-sha256", default="")
    p.add_argument("--zip-size", default="")
    p.add_argument("--main-disk", default="")
    p = sub.add_parser("summary")
    p.add_argument("info")
    a = ap.parse_args()
    if a.cmd == "gpt":
        print(json.dumps(read_gpt(a.head, a.disk_size), indent=2))
    elif a.cmd == "describe":
        print(json.dumps(describe(a.out, a.source, a.zip_sha256, a.zip_size, a.main_disk), indent=2))
    else:
        with open(a.info) as f:
            print(summary(json.load(f)))


if __name__ == "__main__":
    main()
