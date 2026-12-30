"""Tests for the EarthOS S SU (root) integration."""

import os
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]
SU_DIR = REPO / "mobile" / "earthos" / "su-integration"


class TestSuStructure:
    """Verify all required SU integration files exist."""

    def test_install_script_exists(self):
        assert (SU_DIR / "install-su.sh").is_file()

    def test_su_source_exists(self):
        assert (SU_DIR / "su.c").is_file()

    def test_su_header_exists(self):
        assert (SU_DIR / "su.h").is_file()

    def test_makefile_exists(self):
        assert (SU_DIR / "Makefile").is_file()

    def test_sepolicy_exists(self):
        assert (SU_DIR / "superuser-policy.te").is_file()

    def test_pixelos12_conf_exists(self):
        assert (SU_DIR / "pixelos12.conf").is_file()

    def test_pixelos13_conf_exists(self):
        assert (SU_DIR / "pixelos13.conf").is_file()

    def test_readme_exists(self):
        assert (SU_DIR / "README.txt").is_file()


class TestSuSource:
    """Verify su.c has required security features."""

    def setup_method(self):
        self.src = (SU_DIR / "su.c").read_text()

    def test_has_uid_checking(self):
        assert "caller_uid" in self.src or "getuid" in self.src

    def test_has_access_control(self):
        assert "su_check_access" in self.src or "SU_ALLOW" in self.src

    def test_has_logging(self):
        assert "su_log_access" in self.src or "SU_LOG_PATH" in self.src

    def test_has_setuid_call(self):
        assert "setuid" in self.src

    def test_has_setgid_call(self):
        assert "setgid" in self.src

    def test_has_shell_exec(self):
        assert "execl" in self.src or "execve" in self.src

    def test_denies_isolated_processes(self):
        assert "AID_ISOLATED" in self.src or "isolated" in self.src.lower()

    def test_allows_shell_uid(self):
        assert "AID_SHELL" in self.src or "2000" in self.src

    def test_includes_su_header(self):
        assert '#include "su.h"' in self.src


class TestSuHeader:
    """Verify su.h defines necessary constants."""

    def setup_method(self):
        self.src = (SU_DIR / "su.h").read_text()

    def test_defines_su_version(self):
        assert "SU_VERSION" in self.src

    def test_defines_log_path(self):
        assert "SU_LOG_PATH" in self.src

    def test_defines_aid_constants(self):
        assert "AID_ROOT" in self.src
        assert "AID_SHELL" in self.src

    def test_defines_su_request_struct(self):
        assert "su_request" in self.src

    def test_declares_check_access(self):
        assert "su_check_access" in self.src


class TestMakefile:
    """Verify Makefile targets aarch64."""

    def setup_method(self):
        self.src = (SU_DIR / "Makefile").read_text()

    def test_has_aarch64_target(self):
        assert "aarch64" in self.src

    def test_has_static_flag(self):
        assert "-static" in self.src or "STATIC" in self.src

    def test_has_install_target(self):
        assert "install:" in self.src

    def test_has_check_target(self):
        assert "check:" in self.src


class TestInstallScript:
    """Verify install-su.sh handles both PixelOS versions."""

    def setup_method(self):
        self.src = (SU_DIR / "install-su.sh").read_text()

    def test_handles_android_12(self):
        assert "12" in self.src

    def test_handles_android_13(self):
        assert "13" in self.src

    def test_has_version_detection(self):
        assert "detect_version" in self.src or "ro.build.version" in self.src

    def test_installs_su_binary(self):
        assert "install_su_binary" in self.src

    def test_installs_sepolicy(self):
        assert "install_sepolicy" in self.src or "superuser-policy" in self.src

    def test_patches_build_prop(self):
        assert "build.prop" in self.src or "patch_build_prop" in self.src

    def test_has_rollback_or_remount(self):
        assert "remount" in self.src

    def test_references_config_files(self):
        assert "pixelos12.conf" in self.src or "pixelos13.conf" in self.src


class TestSepolicy:
    """Verify SELinux policy module."""

    def setup_method(self):
        self.src = (SU_DIR / "superuser-policy.te").read_text()

    def test_declares_su_type(self):
        assert "type su" in self.src

    def test_declares_su_exec_type(self):
        assert "su_exec" in self.src

    def test_allows_shell_transition(self):
        assert "shell" in self.src

    def test_allows_app_transition(self):
        assert "untrusted_app" in self.src

    def test_grants_capabilities(self):
        assert "capability" in self.src


class TestConfigs:
    """Verify PixelOS config files."""

    def test_pixelos12_has_android_version(self):
        src = (SU_DIR / "pixelos12.conf").read_text()
        assert "android_version=12" in src

    def test_pixelos13_has_android_version(self):
        src = (SU_DIR / "pixelos13.conf").read_text()
        assert "android_version=13" in src

    def test_pixelos12_has_su_paths(self):
        src = (SU_DIR / "pixelos12.conf").read_text()
        assert "su_binary=" in src

    def test_pixelos13_has_kernelsu_section(self):
        src = (SU_DIR / "pixelos13.conf").read_text()
        assert "kernelsu" in src.lower()

    def test_configs_have_partition_info(self):
        for name in ("pixelos12.conf", "pixelos13.conf"):
            src = (SU_DIR / name).read_text()
            assert "system=" in src
            assert "boot=" in src


class TestNoBannedContent:
    """Ensure no banned words appear in SU integration files."""

    BANNED_MAKERS = [
        "huawei", "acer", "hp", "dell", "lenovo", "asus",
        "samsung", "hewlett", "packard",
    ]

    SKIP_EXTENSIONS = {".o", ".so", ".bin", ".apk", ".img", ".pyc"}

    def _all_files(self):
        for root, _dirs, files in os.walk(SU_DIR):
            for f in files:
                p = pathlib.Path(root) / f
                if p.suffix in self.SKIP_EXTENSIONS:
                    continue
                # skip ELF binaries (compiled su)
                try:
                    head = p.read_bytes()[:4]
                    if head == b"\x7fELF":
                        continue
                except OSError:
                    continue
                yield p

    def test_no_banned_makers(self):
        for path in self._all_files():
            text = path.read_text(errors="replace").lower()
            for maker in self.BANNED_MAKERS:
                assert maker not in text, (
                    f"{maker!r} found in {path.relative_to(REPO)}"
                )

    def test_no_macos_word(self):
        banned = "mac" + "OS"
        for path in self._all_files():
            text = path.read_text(errors="replace")
            assert banned not in text, (
                f"Banned word in {path.relative_to(REPO)}"
            )
