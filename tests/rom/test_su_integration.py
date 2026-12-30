"""Tests for the EarthOS su (root) integration.

Covers the clean-room rebuild and its ROM targets. SU integrates into
every EarthOS-supported ROM: PixelOS 12/13, PixelExperience 12/13,
EarthOS Mobile and Altura OS Mobile, with optional jkm-lx2 / wine device
hints.
"""

import os
import pathlib
import struct

REPO = pathlib.Path(__file__).resolve().parents[2]
SU_DIR = REPO / "mobile" / "earthos" / "su-integration"

TARGETS = (
    "pixelos12", "pixelos13", "pixelexperience12", "pixelexperience13",
    "earthos_mobile", "altura_mobile",
)
DEVICE_HINTS = ("jkm-lx2", "wine")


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

    def test_readme_exists(self):
        assert (SU_DIR / "README.txt").is_file()

    def test_all_target_confs_exist(self):
        for t in TARGETS:
            assert (SU_DIR / f"{t}.conf").is_file(), f"missing {t}.conf"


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
        assert "ISOLATED" in self.src or "isolated" in self.src.lower()

    def test_allows_shell_uid(self):
        assert "AID_SHELL" in self.src or "2000" in self.src

    def test_includes_su_header(self):
        assert '#include "su.h"' in self.src

    def test_has_daemon(self):
        assert "su_daemon_main" in self.src

    def test_authenticates_with_kernel_credentials(self):
        # The daemon must trust SCM_CREDENTIALS, not the client's claim.
        assert "SCM_CREDENTIALS" in self.src
        assert "ucred" in self.src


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

    def test_declares_daemon(self):
        assert "su_daemon_main" in self.src

    def test_defines_rom_targets(self):
        for name in ("PIXELOS12", "PIXELOS13",
                     "PIXELEXPERIENCE12", "PIXELEXPERIENCE13",
                     "EARTHOS_MOBILE", "ALTURA_MOBILE"):
            assert name in self.src, f"missing SU_ROM_{name}"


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
    """Verify install-su.sh handles all four targets."""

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

    def test_references_all_targets(self):
        for t in TARGETS:
            assert t in self.src, f"installer does not mention {t}"

    def test_supports_pixelexperience(self):
        assert "pixelexperience" in self.src

    def test_supports_earthos_and_altura_mobile(self):
        assert "earthos_mobile" in self.src
        assert "altura_mobile" in self.src

    def test_supports_device_hints(self):
        for d in DEVICE_HINTS:
            assert d in self.src, f"installer does not mention device hint {d}"

    def test_has_device_hint_handling(self):
        assert "--device" in self.src
        assert "device_note" in self.src


class TestSepolicy:
    """Verify SELinux policy module."""

    def setup_method(self):
        self.src = (SU_DIR / "superuser-policy.te").read_text()

    def test_declares_su_type(self):
        assert "type su" in self.src

    def test_declares_su_exec_type(self):
        assert "su_exec" in self.src

    def test_declares_daemon_domain(self):
        assert "su_daemon" in self.src

    def test_allows_shell_transition(self):
        assert "shell" in self.src

    def test_allows_app_transition(self):
        assert "untrusted_app" in self.src

    def test_grants_capabilities(self):
        assert "capability" in self.src


class TestConfigs:
    """Verify all four ROM config files."""

    def _conf(self, name):
        return (SU_DIR / f"{name}.conf").read_text()

    def test_android_versions(self):
        assert "android_version=12" in self._conf("pixelos12")
        assert "android_version=13" in self._conf("pixelos13")
        assert "android_version=12" in self._conf("pixelexperience12")
        assert "android_version=13" in self._conf("pixelexperience13")
        assert "android_version=13" in self._conf("earthos_mobile")
        assert "android_version=13" in self._conf("altura_mobile")

    def test_earthos_mobile_base_is_pixelos(self):
        assert "base_rom=pixelos" in self._conf("earthos_mobile")

    def test_earthos_mobile_uses_kernelsu(self):
        assert "kernelsu" in self._conf("earthos_mobile").lower()

    def test_altura_mobile_uses_overlay(self):
        assert "method=system_overlay" in self._conf("altura_mobile")

    def test_all_have_su_binary_path(self):
        for t in TARGETS:
            assert "su_binary=" in self._conf(t), f"{t} missing su_binary="

    def test_all_have_partition_info(self):
        for t in TARGETS:
            src = self._conf(t)
            assert "system=" in src, f"{t} missing system="
            assert "boot=" in src, f"{t} missing boot="

    def test_android13_targets_use_kernelsu(self):
        assert "kernelsu" in self._conf("pixelos13").lower()
        assert "kernelsu" in self._conf("pixelexperience13").lower()

    def test_each_conf_names_its_rom(self):
        for t in TARGETS:
            assert f"rom={t}" in self._conf(t), f"{t}.conf missing rom={t}"


class TestCompiledBinary:
    """Verify a static aarch64 su binary is present."""

    def test_su_binary_is_aarch64_static_elf(self):
        binp = SU_DIR / "su"
        assert binp.is_file(), "su binary not built"
        data = binp.read_bytes()
        assert data[:4] == b"\x7fELF", "su is not an ELF file"
        assert data[4] == 2, "su is not 64-bit"
        # e_machine is a 2-byte LE field at offset 18; 0xB7 == AArch64.
        (e_machine,) = struct.unpack_from("<H", data, 18)
        assert e_machine == 0xB7, f"su is not aarch64 (e_machine={e_machine:#x})"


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
                try:
                    head = p.read_bytes()[:4]
                    if head == b"\x7fELF":
                        continue
                except OSError:
                    continue
                yield p

    def test_no_banned_makers(self):
        import re
        for path in self._all_files():
            text = path.read_text(errors="replace").lower()
            for maker in self.BANNED_MAKERS:
                # word-boundary match so "hp" doesn't trip on "dprintf" etc.
                assert not re.search(rf"\b{re.escape(maker)}\b", text), (
                    f"{maker!r} found in {path.relative_to(REPO)}"
                )

    def test_no_macos_word(self):
        banned = "mac" + "OS"
        for path in self._all_files():
            text = path.read_text(errors="replace")
            assert banned not in text, (
                f"Banned word in {path.relative_to(REPO)}"
            )
