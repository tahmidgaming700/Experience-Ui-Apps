"""Tests for the Harmony Recovery bundled userspace.

The recovery C code shells out to dd/gzip/unzip/mount/mkfs.* and runs the shell
for update-binary. A ramdisk with only the recovery binary would fail
"command not found", so the image bundles a real aarch64 userspace built by
tools/build-userspace.sh and wired in by tools/pack-ramdisk.sh. These tests
assert that wiring (and the honest "adbd is not bundled" statement), and
functionally pack a ramdisk with a stub toolsdir to prove the layout.
"""

import os
import pathlib
import stat
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
REC = ROOT / "mobile" / "harmony-recovery"
BUILD_US = REC / "tools" / "build-userspace.sh"
PACK = REC / "tools" / "pack-ramdisk.sh"
WF = ROOT / ".github" / "workflows" / "harmony-recovery-image.yml"


def test_build_userspace_script_exists_and_is_executable_shell():
    assert BUILD_US.exists(), "tools/build-userspace.sh missing"
    text = BUILD_US.read_text()
    assert text.startswith("#!/bin/sh") or text.startswith("#!/usr/bin/env")
    # builds the real tools from Alpine's signed repo, not faked
    for pkg in ("busybox-static", "e2fsprogs", "f2fs-tools"):
        assert pkg in text, f"build-userspace.sh should install {pkg}"
    # ext4 + f2fs makers and the musl loader closure
    assert "mke2fs" in text and "mkfs.f2fs" in text
    assert "ld-musl" in text
    assert "tools.json" in text  # provenance with sha256s


def test_build_userspace_is_honest_about_adbd():
    text = BUILD_US.read_text().lower()
    assert "adbd" in text and "not bundled" in text, \
        "build-userspace.sh must state adbd is not bundled, not fake it"


def test_build_userspace_is_honest_about_boot_tested():
    assert "boot_tested=false" in BUILD_US.read_text()


def _run_pack_with_stub_tools(tmp):
    tools = pathlib.Path(tmp) / "tools"
    (tools / "sbin").mkdir(parents=True)
    (tools / "lib").mkdir()
    (tools / "busybox").write_bytes(b"\x7fELF-busybox-stub")
    (tools / "sbin" / "mke2fs").write_bytes(b"mke2fs-stub")
    (tools / "sbin" / "mkfs.f2fs").write_bytes(b"mkfs.f2fs-stub")
    os.symlink("mke2fs", tools / "sbin" / "mkfs.ext4")
    (tools / "lib" / "ld-musl-aarch64.so.1").write_bytes(b"ld-stub")
    (tools / "lib" / "libext2fs.so.2").write_bytes(b"lib-stub")
    (tools / "tools.json").write_text('{"ok":1}')

    binpath = pathlib.Path(tmp) / "harmony-recovery"
    binpath.write_bytes(b"recovery-stub")
    initpath = pathlib.Path(tmp) / "rinit"
    initpath.write_bytes(b"rinit-stub")
    out = pathlib.Path(tmp) / "ramdisk.cpio.gz"

    subprocess.run(
        ["bash", str(PACK), str(binpath), str(REC / "fstab.jkm-lx2"),
         str(out), str(initpath), str(tools)],
        cwd=ROOT, check=True, capture_output=True,
    )
    listing = subprocess.run(
        "zcat '%s' | cpio -t --quiet" % out,
        shell=True, cwd=ROOT, capture_output=True, text=True,
    ).stdout.splitlines()
    return {ln.lstrip("./") for ln in listing}


def test_pack_ramdisk_bundles_userspace():
    with tempfile.TemporaryDirectory() as tmp:
        entries = _run_pack_with_stub_tools(tmp)
    # the shell that C system() execs — the keystone
    assert "bin/sh" in entries, "/bin/sh (busybox) missing — system() would fail"
    assert "sbin/busybox" in entries
    # applets the recovery actually calls
    for applet in ("dd", "gzip", "gunzip", "unzip", "mount", "umount",
                   "mkfs.vfat", "blkid", "sync", "reboot", "poweroff"):
        assert f"sbin/{applet}" in entries, f"busybox applet sbin/{applet} missing"
    # ext4 / f2fs makers + loader closure
    assert "sbin/mke2fs" in entries
    assert "sbin/mkfs.ext4" in entries
    assert "sbin/mkfs.f2fs" in entries
    assert "lib/ld-musl-aarch64.so.1" in entries
    # still the complete rootfs
    assert "init" in entries and "sbin/recovery" in entries
    assert "etc/recovery.fstab" in entries


def test_pack_ramdisk_minimal_still_works_without_tools():
    # Back-compat: no toolsdir -> minimal rootfs, no crash.
    with tempfile.TemporaryDirectory() as tmp:
        binpath = pathlib.Path(tmp) / "harmony-recovery"
        binpath.write_bytes(b"stub")
        out = pathlib.Path(tmp) / "r.cpio.gz"
        subprocess.run(
            ["bash", str(PACK), str(binpath), str(REC / "fstab.jkm-lx2"), str(out)],
            cwd=ROOT, check=True, capture_output=True,
        )
        assert out.exists() and out.stat().st_size > 0


def test_userspace_tooling_present_for_legacy_engine():
    # Harmony Recovery is now TWRP-based; harmony-recovery-image.yml publishes the TWRP-built
    # images (ExperienceTWRP / InternetRecovery) and no longer builds/packs the from-scratch C
    # ramdisk. The userspace build + pack-ramdisk tooling is retained for the legacy C engine.
    assert BUILD_US.exists() and PACK.exists()
    wf = WF.read_text()
    assert "ExperienceTWRP-jkm-lx2.img" in wf and "InternetRecovery-jkm-lx2.img" in wf
    assert "build-userspace.sh" not in wf and "pack-ramdisk.sh" not in wf
