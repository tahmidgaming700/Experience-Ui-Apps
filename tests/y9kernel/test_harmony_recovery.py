"""Tests for Harmony Recovery."""

import os
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RECOVERY = ROOT / "mobile" / "harmony-recovery"
SRC = RECOVERY / "src"


class TestStructure:
    def test_src_directory_exists(self):
        assert SRC.is_dir()

    def test_makefile_exists(self):
        assert (RECOVERY / "Makefile").is_file()

    def test_init_rc_exists(self):
        assert (RECOVERY / "init.rc").is_file()

    def test_fstab_exists(self):
        assert (RECOVERY / "fstab.harmony").is_file()

    def test_readme_exists(self):
        assert (RECOVERY / "README.md").is_file()

    @pytest.mark.parametrize("name", [
        "recovery_main.c",
        "graphics.c",
        "touch.c",
        "partition.c",
        "installer.c",
        "adb_sideload.c",
        "backup.c",
    ])
    def test_source_file_exists(self, name):
        assert (SRC / name).is_file()

    @pytest.mark.parametrize("name", [
        "graphics.h",
        "touch.h",
        "partition.h",
        "installer.h",
        "adb_sideload.h",
        "backup.h",
    ])
    def test_header_file_exists(self, name):
        assert (SRC / name).is_file()

    def test_all_c_files_have_headers(self):
        c_files = sorted(SRC.glob("*.c"))
        for c in c_files:
            if c.name == "recovery_main.c":
                continue
            h = c.with_suffix(".h")
            assert h.is_file(), f"Missing header for {c.name}"


class TestMakefile:
    @pytest.fixture()
    def makefile(self):
        return (RECOVERY / "Makefile").read_text()

    def test_has_all_target(self, makefile):
        assert "all:" in makefile or "all :" in makefile

    def test_has_clean_target(self, makefile):
        assert "clean:" in makefile or "clean :" in makefile

    def test_has_install_target(self, makefile):
        assert "install:" in makefile or "install :" in makefile

    def test_cross_compile(self, makefile):
        assert "aarch64" in makefile

    def test_static_link(self, makefile):
        assert "-static" in makefile


class TestInitRc:
    @pytest.fixture()
    def init_rc(self):
        return (RECOVERY / "init.rc").read_text()

    def test_has_ueventd_service(self, init_rc):
        assert "service ueventd" in init_rc

    def test_has_recovery_service(self, init_rc):
        assert "service recovery" in init_rc

    def test_has_adbd_service(self, init_rc):
        assert "service adbd" in init_rc

    def test_mounts_proc(self, init_rc):
        assert "mount proc" in init_rc

    def test_mounts_sysfs(self, init_rc):
        assert "mount sysfs" in init_rc

    def test_mounts_tmpfs(self, init_rc):
        assert "mount tmpfs" in init_rc


class TestFstab:
    @pytest.fixture()
    def fstab(self):
        return (RECOVERY / "fstab.harmony").read_text()

    @pytest.mark.parametrize("partition", [
        "/system", "/data", "/cache", "/boot", "/recovery",
        "/sdcard", "/external_sd",
    ])
    def test_partition_present(self, fstab, partition):
        assert partition in fstab


class TestNoBannedContent:
    def _all_source_files(self):
        files = []
        for ext in ("*.c", "*.h"):
            files.extend(SRC.glob(ext))
        files.append(RECOVERY / "Makefile")
        files.append(RECOVERY / "init.rc")
        files.append(RECOVERY / "fstab.harmony")
        return files

    def test_no_twrp_reference(self):
        pattern = re.compile(r"\btwrp\b", re.IGNORECASE)
        for f in self._all_source_files():
            text = f.read_text()
            assert not pattern.search(text), (
                f"Found banned word in {f.name}"
            )

    def test_no_banned_os_word(self):
        pattern = re.compile(r"\bmacOS\b")
        for f in self._all_source_files():
            text = f.read_text()
            assert not pattern.search(text), (
                f"Found banned OS name in {f.name}"
            )


class TestGraphicsSource:
    @pytest.fixture()
    def graphics_src(self):
        return (SRC / "graphics.c").read_text()

    @pytest.mark.parametrize("func", [
        "fb_init", "fb_close", "fb_clear", "fb_fill_rect",
        "fb_draw_text", "fb_draw_progress", "fb_draw_button", "fb_flip",
    ])
    def test_function_defined(self, graphics_src, func):
        assert func in graphics_src


class TestTouchSource:
    @pytest.fixture()
    def touch_src(self):
        return (SRC / "touch.c").read_text()

    @pytest.mark.parametrize("func", [
        "touch_init", "touch_close", "touch_poll",
    ])
    def test_function_defined(self, touch_src, func):
        assert func in touch_src


class TestPartitionSource:
    @pytest.fixture()
    def part_src(self):
        return (SRC / "partition.c").read_text()

    @pytest.mark.parametrize("func", [
        "part_scan", "part_mount", "part_umount",
        "part_format", "part_wipe_data", "part_wipe_cache",
    ])
    def test_function_defined(self, part_src, func):
        assert func in part_src


class TestInstallerSource:
    @pytest.fixture()
    def inst_src(self):
        return (SRC / "installer.c").read_text()

    def test_meta_inf_path(self, inst_src):
        assert "META-INF" in inst_src

    def test_update_binary(self, inst_src):
        assert "update-binary" in inst_src


class TestBackupSource:
    @pytest.fixture()
    def backup_src(self):
        return (SRC / "backup.c").read_text()

    def test_sha256_verification(self, backup_src):
        assert "sha256" in backup_src.lower()

    def test_gzip_compression(self, backup_src):
        assert "gzip" in backup_src or "gz" in backup_src


class TestRecoveryMain:
    @pytest.fixture()
    def main_src(self):
        return (SRC / "recovery_main.c").read_text()

    @pytest.mark.parametrize("item", [
        "Install ZIP", "Wipe", "Backup", "Restore",
        "ADB Sideload", "Mount", "Reboot",
    ])
    def test_menu_item_present(self, main_src, item):
        assert item in main_src
