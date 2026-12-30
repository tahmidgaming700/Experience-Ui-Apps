"""Tests for Harmony Recovery — a from-scratch custom Android recovery.

These assert the real structure of the rebuilt recovery (not TWRP-derived),
check the safety guarantees in source, and confirm the build is honest about
never having been booted on a device. If the aarch64 cross toolchain is
available the test also compiles the recovery and verifies the output is a
static aarch64 ELF.
"""

import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RECOVERY = ROOT / "mobile" / "harmony-recovery"
SRC = RECOVERY / "src"


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


class TestStructure:
    def test_recovery_dir_exists(self):
        assert RECOVERY.is_dir()

    def test_src_directory_exists(self):
        assert SRC.is_dir()

    @pytest.mark.parametrize("name", [
        "Makefile",
        "init.rc",
        "fstab.harmony",
        "README.md",
    ])
    def test_top_level_file_exists(self, name):
        assert (RECOVERY / name).is_file()

    @pytest.mark.parametrize("name", [
        "recovery_main.c",
        "framebuffer.c", "framebuffer.h",
        "font8x16.c", "font8x16.h",
        "input.c", "input.h",
        "ui.c", "ui.h",
        "volumes.c", "volumes.h",
        "package.c", "package.h",
        "sideload.c", "sideload.h",
        "snapshot.c", "snapshot.h",
        "sha256.c", "sha256.h",
    ])
    def test_source_file_exists(self, name):
        assert (SRC / name).is_file()


class TestNotTwrp:
    def test_not_derived_from_twrp(self):
        """The recovery must be original, not a TWRP fork.

        A disclaimer line that says it is *not* TWRP is allowed; any other
        mention (an include, a library, a borrowed symbol) is not.
        """
        for p in SRC.glob("*.c"):
            for line in read(p).lower().splitlines():
                if "twrp" in line:
                    assert "not" in line, f"{p.name}: non-disclaimer TWRP use"
                assert "teamwin" not in line, f"{p.name} references TeamWin"
                assert "#include" not in line or "twrp" not in line

    def test_readme_declares_from_scratch(self):
        body = read(RECOVERY / "README.md").lower()
        assert "not twrp" in body or "not** twrp" in body
        assert "from scratch" in body


class TestHonesty:
    def test_readme_says_not_boot_tested(self):
        body = read(RECOVERY / "README.md").lower()
        assert "compile-only" in body
        assert "never been booted" in body or "not" in body and "boot" in body

    def test_main_header_marks_compile_only(self):
        body = read(SRC / "recovery_main.c").lower()
        assert "compile-only" in body
        assert "never been booted" in body or "never booted" in body

    def test_no_false_device_test_claim(self):
        for p in SRC.glob("*.c"):
            body = read(p).lower()
            assert "tested on device" not in body
            assert "boot_tested = true" not in body
            assert "boot tested: true" not in body


class TestFramebuffer:
    def test_double_buffered(self):
        body = read(SRC / "framebuffer.c")
        assert "back" in body and "fb_flip" in body
        # a back buffer distinct from the mmapped device memory
        assert "mmap" in body
        assert "calloc" in body

    def test_embedded_font_is_8x16(self):
        hdr = read(SRC / "font8x16.h")
        assert "FONT_W 8" in hdr
        assert "FONT_H 16" in hdr

    def test_font_table_has_printable_ascii(self):
        body = read(SRC / "font8x16.c")
        rows = re.findall(r"\{[^}]*\}", body)
        # 0x20..0x7e inclusive = 95 glyphs
        assert len(rows) >= 95


class TestInput:
    def test_reads_evdev_multitouch(self):
        body = read(SRC / "input.c")
        assert "/dev/input" in body
        assert "ABS_MT_POSITION_X" in body
        assert "ABS_MT_TRACKING_ID" in body

    def test_supports_key_navigation(self):
        body = read(SRC / "input.c")
        assert "KEY_VOLUMEUP" in body
        assert "KEY_VOLUMEDOWN" in body


class TestVolumes:
    def test_resolves_by_name(self):
        body = read(SRC / "volumes.c")
        assert "by-name" in body
        assert "readlink" in body

    def test_supports_ext4_f2fs_vfat(self):
        body = read(SRC / "volumes.c")
        assert "mkfs.ext4" in body
        assert "mkfs.f2fs" in body
        assert "mkfs.vfat" in body

    @pytest.mark.parametrize("label", [
        "xloader", "fastboot", "oeminfo", "vbmeta", "erecovery", "modemnvm",
    ])
    def test_protects_critical_partitions(self, label):
        body = read(SRC / "volumes.c")
        assert label in body, f"{label} not in the protected list"

    def test_format_refuses_protected(self):
        body = read(SRC / "volumes.c")
        assert "volume_is_protected" in body
        # format must consult the protection check before wiping
        fmt = body[body.index("int volume_format"):]
        assert "is_protected" in fmt[:400]


class TestPackageInstaller:
    def test_runs_update_binary_over_pipe(self):
        body = read(SRC / "package.c")
        assert "META-INF/com/google/android/update-binary" in body
        assert "pipe" in body
        assert "execv" in body

    def test_forwards_ui_print_and_progress(self):
        body = read(SRC / "package.c")
        assert "ui_print" in body
        assert "set_progress" in body

    def test_verifies_sha256(self):
        body = read(SRC / "package.c")
        assert "sha256" in body.lower()


class TestSideload:
    def test_configures_usb_gadget_and_adbd(self):
        body = read(SRC / "sideload.c")
        assert "adbd" in body
        assert "gadget" in body.lower() or "android_usb" in body


class TestSnapshot:
    def test_backup_uses_dd_and_gzip(self):
        body = read(SRC / "snapshot.c")
        assert "dd if=" in body
        assert "gzip" in body

    def test_restore_verifies_hash_and_protects(self):
        body = read(SRC / "snapshot.c")
        assert "snapshot_verify" in body
        assert "volume_is_protected" in body


class TestSha256:
    def test_self_contained_no_openssl(self):
        body = read(SRC / "sha256.c")
        assert "openssl" not in body.lower()
        assert "0x6a09e667" in body  # SHA-256 init constant

    def test_header_exposes_file_hash(self):
        hdr = read(SRC / "sha256.h")
        assert "sha256_file" in hdr
        assert "sha256_hex" in hdr


class TestBuild:
    def test_makefile_static_aarch64(self):
        body = read(RECOVERY / "Makefile")
        assert "aarch64" in body
        assert "-static" in body

    @pytest.mark.skipif(
        shutil.which("aarch64-linux-gnu-gcc") is None,
        reason="aarch64 cross toolchain not installed",
    )
    def test_compiles_to_static_aarch64_elf(self, tmp_path):
        subprocess.run(["make", "clean"], cwd=RECOVERY, check=True,
                       capture_output=True)
        r = subprocess.run(["make"], cwd=RECOVERY, capture_output=True,
                           text=True)
        assert r.returncode == 0, r.stderr
        binary = RECOVERY / "build" / "harmony-recovery"
        assert binary.is_file()
        out = subprocess.run(["file", str(binary)], capture_output=True,
                             text=True).stdout
        assert "ELF 64-bit" in out
        assert "aarch64" in out
        assert "statically linked" in out
