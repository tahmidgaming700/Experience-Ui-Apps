"""Tests for Harmony Recovery — a from-scratch custom Android recovery.

These assert the real structure of the rebuilt recovery (not TWRP-derived),
its Material 3 Expressive UI, the OEM-style package signature lockdown, the
signed erecovery_ramdisk flash path, the Huawei device profiles and the
EarthOS/Altura ROM targets. They also check the honesty guarantees (never
booted on a device). Where the toolchains are available the tests compile the
static aarch64 recovery and prove the signature verifier accepts a validly
signed package and rejects a tampered or unsigned one.
"""

import os
import pathlib
import re
import shutil
import subprocess

try:
    import pytest
except ModuleNotFoundError:  # CI runs tests/y9kernel under `unittest discover` without pytest.
    # These are plain pytest classes that unittest does not collect, so a no-op decorator
    # shim is enough for the module to import; real coverage runs under pytest.
    class _NoopMark:
        def __getattr__(self, _name):
            def _factory(*_a, **_k):
                def _wrap(obj):
                    return obj
                return _wrap
            return _factory

    class _PytestShim:
        mark = _NoopMark()

        @staticmethod
        def fixture(*_a, **_k):
            if len(_a) == 1 and callable(_a[0]) and not _k:
                return _a[0]
            def _wrap(fn):
                return fn
            return _wrap

        @staticmethod
        def param(*values, **_k):
            return values[0] if len(values) == 1 else values

    pytest = _PytestShim()

ROOT = pathlib.Path(__file__).resolve().parents[2]
RECOVERY = ROOT / "mobile" / "harmony-recovery"
SRC = RECOVERY / "src"
TOOLS = RECOVERY / "tools"
KEYS = RECOVERY / "keys"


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
        "fstab.jkm-lx2",
        "fstab.wine",
        "README.md",
    ])
    def test_top_level_file_exists(self, name):
        assert (RECOVERY / name).is_file()

    @pytest.mark.parametrize("name", [
        "recovery_main.c",
        "framebuffer.c", "framebuffer.h",
        "font8x16.c", "font8x16.h",
        "input.c", "input.h",
        "theme.c", "theme.h",
        "ui.c", "ui.h",
        "volumes.c", "volumes.h",
        "package.c", "package.h",
        "verify.c", "verify.h",
        "flash.c", "flash.h",
        "devices.c", "devices.h",
        "sideload.c", "sideload.h",
        "snapshot.c", "snapshot.h",
        "sha256.c", "sha256.h",
    ])
    def test_source_file_exists(self, name):
        assert (SRC / name).is_file()


class TestNotTwrp:
    def test_not_derived_from_twrp(self):
        """The recovery must be original, not a TWRP fork."""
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

    def test_no_integrity_spoofing_claims(self):
        """Signature verification is of our own packages, not attestation.

        The words may appear only in a negated disclaimer line (e.g. "not Play
        Integrity / SafetyNet / attestation spoofing").
        """
        for p in SRC.glob("*.[ch]"):
            for line in read(p).lower().splitlines():
                if "safetynet" in line or "play integrity" in line:
                    assert "not" in line, f"{p.name}: non-disclaimer integrity claim"


class TestFramebuffer:
    def test_double_buffered(self):
        body = read(SRC / "framebuffer.c")
        assert "back" in body and "fb_flip" in body
        assert "mmap" in body
        assert "calloc" in body

    def test_embedded_font_is_8x16(self):
        hdr = read(SRC / "font8x16.h")
        assert "FONT_W 8" in hdr
        assert "FONT_H 16" in hdr

    def test_font_table_has_printable_ascii(self):
        body = read(SRC / "font8x16.c")
        rows = re.findall(r"\{[^}]*\}", body)
        assert len(rows) >= 95

    def test_has_rounded_rect_and_scaled_text(self):
        body = read(SRC / "framebuffer.c")
        assert "fb_rounded_rect" in body
        assert "fb_text_scaled" in body


class TestMaterial3Theme:
    def test_theme_defines_m3_color_roles(self):
        hdr = read(SRC / "theme.h")
        for role in [
            "M3_SURFACE", "M3_SURFACE_CONTAINER", "M3_ON_SURFACE",
            "M3_PRIMARY", "M3_ON_PRIMARY", "M3_PRIMARY_CONTAINER",
            "M3_SECONDARY_CONTAINER", "M3_TERTIARY", "M3_ERROR", "M3_OUTLINE",
        ]:
            assert role in hdr, f"missing M3 role {role}"

    def test_theme_has_expressive_shape_tokens(self):
        hdr = read(SRC / "theme.h")
        assert "M3_CORNER_LARGE" in hdr
        assert "expressive" in hdr.lower()

    def test_theme_provides_blend_and_elevation(self):
        assert "m3_blend" in read(SRC / "theme.c")
        assert "m3_elevation" in read(SRC / "theme.c")

    def test_ui_uses_pill_selection_and_elevation(self):
        body = read(SRC / "ui.c")
        assert "M3_PRIMARY_CONTAINER" in body
        assert "m3_elevation" in body
        # pill = fully rounded (radius == height / 2) for the selected item
        assert "item_h / 2" in body

    def test_ui_has_header_and_status_chip(self):
        body = read(SRC / "ui.c")
        assert "ui_set_status" in body
        assert "chip" in body.lower()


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

    def test_enforces_signature_before_install(self):
        body = read(SRC / "package.c")
        assert "harmony_verify_file" in body
        # the signature check must appear before the installer is forked
        idx_verify = body.index("harmony_verify_file")
        idx_exec = body.index("execv")
        assert idx_verify < idx_exec
        assert "PACKAGE_ERR_UNSIGNED" in body
        assert "PACKAGE_ERR_BAD_SIGNATURE" in body


class TestSignatureVerifier:
    def test_self_contained_no_openssl_link(self):
        body = read(SRC / "verify.c")
        assert "openssl" not in body.lower().replace("no openssl", "")
        # a real RSA verify: modexp + PKCS#1 structure check
        assert "modexp" in body
        assert "pkcs" in body.lower() or "0x01" in body

    def test_embeds_rsa_public_key(self):
        body = read(SRC / "verify.c")
        assert "HARMONY_RSA_N" in body
        assert "65537" in body

    def test_header_documents_scheme(self):
        hdr = read(SRC / "verify.h")
        assert "HARMSIG1" in hdr
        assert "harmony_verify_file" in hdr

    def test_sign_script_and_keys_present(self):
        assert (TOOLS / "sign-package.sh").is_file()
        assert os.access(TOOLS / "sign-package.sh", os.X_OK)
        assert (KEYS / "harmony_pubkey.pem").is_file()

    def test_committed_private_key_is_marked_dev_only(self):
        # If a private key is committed, it must be clearly a dev/test key.
        priv = KEYS / "harmony_signing_key.pem"
        if priv.is_file():
            warn = read(KEYS / "README.md").lower()
            assert "dev" in warn and ("test" in warn or "throwaway" in warn)
            assert "not" in warn and "production" in warn

    @pytest.mark.skipif(
        shutil.which("cc") is None or shutil.which("openssl") is None,
        reason="host cc/openssl not available",
    )
    def test_sign_then_verify_accepts_valid_rejects_tampered(self, tmp_path):
        """End-to-end: openssl-signed package verifies; tamper/unsigned fail."""
        # Build the host verifier harness from the same sources the recovery uses.
        vbin = tmp_path / "verify_main"
        r = subprocess.run(
            ["cc", "-O2", "-I", str(SRC), str(TOOLS / "verify_main.c"),
             str(SRC / "verify.c"), str(SRC / "sha256.c"), "-o", str(vbin)],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

        payload = tmp_path / "earthos.zip"
        payload.write_bytes(b"PK\x03\x04 harmony test payload " + os.urandom(1024))
        signed = tmp_path / "earthos-signed.zip"

        s = subprocess.run(
            [str(TOOLS / "sign-package.sh"), str(payload), str(signed)],
            capture_output=True, text=True)
        assert s.returncode == 0, s.stderr
        assert signed.is_file()

        # valid -> exit 0
        assert subprocess.run([str(vbin), str(signed)]).returncode == 0
        # unsigned -> nonzero
        assert subprocess.run([str(vbin), str(payload)]).returncode != 0
        # tampered payload -> nonzero
        tampered = tmp_path / "tampered.zip"
        data = bytearray(signed.read_bytes())
        data[20] ^= 0xFF
        tampered.write_bytes(data)
        assert subprocess.run([str(vbin), str(tampered)]).returncode != 0


class TestSignedFlash:
    def test_flash_allowlist_includes_erecovery_ramdisk(self):
        body = read(SRC / "flash.c")
        assert "erecovery_ramdisk" in body
        assert "flash_partition_allowed" in body

    def test_flash_requires_signature_before_write(self):
        body = read(SRC / "flash.c")
        assert "harmony_verify_file" in body
        iv = body.index("harmony_verify_file")
        iw = body.index("O_WRONLY")
        assert iv < iw, "signature must be checked before opening for write"

    def test_flash_header_notes_fastboot_cannot(self):
        hdr = read(SRC / "flash.h")
        assert "fastboot" in hdr.lower()
        assert "erecovery_ramdisk" in hdr

    def test_main_exposes_flash_menu(self):
        body = read(SRC / "recovery_main.c")
        assert "Flash signed image to partition" in body
        assert "flash_signed_image" in body or "flash_menu" in body


class TestDeviceProfiles:
    def test_profiles_include_y9_and_wine(self):
        body = read(SRC / "devices.c")
        assert "jkm-lx2" in body
        assert "Huawei Y9 2019" in body
        assert "wine" in body
        assert "Huawei Wine" in body

    def test_detects_device_from_cmdline(self):
        body = read(SRC / "devices.c")
        assert "androidboot.device" in body
        assert "/proc/cmdline" in body

    @pytest.mark.parametrize("fstab", ["fstab.jkm-lx2", "fstab.wine"])
    def test_device_fstabs_map_erecovery_ramdisk(self, fstab):
        body = read(RECOVERY / fstab)
        assert "erecovery_ramdisk" in body
        assert "by-name/boot" in body


class TestRomTargets:
    def test_rom_targets_are_earthos_and_altura(self):
        body = read(SRC / "devices.c")
        assert "EarthOS Mobile" in body
        assert "Altura OS Mobile" in body

    def test_roms_signed_by_harmony(self):
        body = read(SRC / "devices.c")
        assert "Harmony" in body


class TestSha256:
    def test_self_contained_no_openssl(self):
        body = read(SRC / "sha256.c")
        assert "openssl" not in body.lower()
        assert "0x6a09e667" in body

    def test_header_exposes_file_hash(self):
        hdr = read(SRC / "sha256.h")
        assert "sha256_file" in hdr
        assert "sha256_hex" in hdr


class TestSnapshot:
    def test_backup_uses_dd_and_gzip(self):
        body = read(SRC / "snapshot.c")
        assert "dd if=" in body
        assert "gzip" in body

    def test_restore_verifies_hash_and_protects(self):
        body = read(SRC / "snapshot.c")
        assert "snapshot_verify" in body
        assert "volume_is_protected" in body


class TestSideload:
    def test_configures_usb_gadget_and_adbd(self):
        body = read(SRC / "sideload.c")
        assert "adbd" in body
        assert "gadget" in body.lower() or "android_usb" in body


class TestBuild:
    def test_makefile_static_aarch64(self):
        body = read(RECOVERY / "Makefile")
        assert "aarch64" in body
        assert "-static" in body

    def test_makefile_builds_new_modules(self):
        body = read(RECOVERY / "Makefile")
        for mod in ["verify.c", "flash.c", "devices.c", "theme.c"]:
            assert mod in body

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


# ── Boot-time OTA command reader + updater-driven install ────────────────────

WORKFLOWS = ROOT / ".github" / "workflows"


class TestOtaCommand:
    def test_command_module_present(self):
        assert (SRC / "command.c").is_file()
        assert (SRC / "command.h").is_file()

    def test_recovery_main_applies_queued_ota(self):
        body = read(SRC / "recovery_main.c")
        assert "command_load" in body
        assert "cmd.update_package" in body
        assert "command_clear" in body  # cleared so it is not re-applied

    def test_command_module_in_makefile(self):
        assert "command.c" in read(RECOVERY / "Makefile")

    @pytest.mark.skipif(shutil.which("cc") is None, reason="host cc not available")
    def test_parser_reads_update_package(self, tmp_path):
        exe = tmp_path / "cmdtest"
        r = subprocess.run(
            ["cc", "-O2", "-I", str(SRC), str(TOOLS / "command_test.c"),
             str(SRC / "command.c"), "-o", str(exe)],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

        good = tmp_path / "command"
        good.write_text("--update_package=/external_sd/Download/EarthOS.zip\n--wipe_cache\n")
        out = subprocess.run([str(exe), str(good)], capture_output=True, text=True).stdout
        assert "has_update=1" in out
        assert "update_package=/external_sd/Download/EarthOS.zip" in out
        assert "wipe_cache=1" in out

        empty = tmp_path / "none"
        empty.write_text("# nothing here\n\n")
        out2 = subprocess.run([str(exe), str(empty)], capture_output=True, text=True).stdout
        assert "has_update=0" in out2


class TestRecoveryInit:
    def test_rinit_source_present(self):
        assert (SRC / "rinit.c").is_file()

    def test_rinit_mounts_and_execs_recovery(self):
        body = read(SRC / "rinit.c")
        assert "devtmpfs" in body and "proc" in body and "sysfs" in body
        assert "/sbin/recovery" in body
        assert "execve" in body

    def test_makefile_builds_rinit(self):
        body = read(RECOVERY / "Makefile")
        assert "rinit" in body and "$(RINIT)" in body


class TestRamdiskPack:
    def test_pack_installs_init_and_recovery_symlink(self):
        body = read(TOOLS / "pack-ramdisk.sh")
        assert "sbin/recovery" in body          # the stable exec target
        assert 'install -m 0755 "$INIT"' in body  # the rinit as /init
        assert "init.rc" in body and "recovery.fstab" in body

    @pytest.mark.skipif(
        shutil.which("aarch64-linux-gnu-gcc") is None or shutil.which("cpio") is None,
        reason="aarch64 toolchain / cpio not available")
    def test_ramdisk_contains_init_binary_and_recovery(self, tmp_path):
        subprocess.run(["make", "harmony-recovery", "rinit"], cwd=RECOVERY,
                       check=True, capture_output=True)
        out = tmp_path / "rd.cpio.gz"
        subprocess.run(
            ["bash", str(TOOLS / "pack-ramdisk.sh"),
             str(RECOVERY / "build" / "harmony-recovery"),
             str(RECOVERY / "fstab.jkm-lx2"), str(out),
             str(RECOVERY / "build" / "rinit")],
            cwd=ROOT, check=True, capture_output=True)
        listing = subprocess.run("zcat '%s' | cpio -t" % out, shell=True,
                                 capture_output=True, text=True).stdout
        assert "init" in listing
        assert "sbin/recovery" in listing
        assert "etc/recovery.fstab" in listing


class TestImageWorkflow:
    WF = WORKFLOWS / "harmony-recovery-image.yml"

    def test_workflow_exists(self):
        assert self.WF.is_file()

    def test_workflow_publishes_twrp_built_images(self):
        # Harmony Recovery is now the TWRP-from-source build (OrangeFox-style): this workflow
        # publishes the TWRP-built images under the Harmony tags rather than repacking a
        # from-scratch C ramdisk. It still fetches the stock partition table for the fit check.
        body = read(self.WF)
        assert "jkm_stock.py fetch" in body
        assert "gh release download" in body
        assert "ExperienceTWRP-jkm-lx2.img" in body
        assert "InternetRecovery-jkm-lx2.img" in body

    def test_workflow_size_checks_both_partitions(self):
        body = read(self.WF)
        assert "recovery_ramdisk" in body and "erecovery_ramdisk" in body
        assert "jkm_stock.py check" in body

    def test_workflow_uploads_to_releases(self):
        body = read(self.WF)
        assert "harmony-recovery-2.0" in body
        assert "harmony-internet-recovery-1.0" in body
        assert "harmony-recovery.img" in body and "harmony-inetrec.img" in body

    def test_workflow_is_honest_about_boot(self):
        body = read(self.WF).lower()
        assert "boot_tested=false" in body or "not boot-tested" in body


class TestTwrpSignedLockdown:
    """The Harmony signed-package lockdown re-based onto the TWRP stack.

    The verifier is the host-tested RSA-2048 engine (same source + modulus as the legacy C
    recovery); the TWRP install-gate patch is a documented, structure-only hook (boot_tested
    stays false). These checks pin the files and the modulus reuse, not an on-device install.
    """

    TWRP_JKM = ROOT / "twrp" / "device" / "huawei" / "jkm"
    HARMONY = TWRP_JKM / "harmony"
    PATCH = TWRP_JKM / "patches" / "0003-harmony-signed-lockdown.patch"

    def test_vendored_verifier_present(self):
        for name in ("verify.c", "verify.h", "sha256.c", "sha256.h", "harmony_pubkey.pem", "README.md"):
            assert (self.HARMONY / name).is_file(), name

    def test_verifier_is_same_source_and_modulus_as_c_recovery(self):
        # Byte-for-byte reuse of the host-tested verifier, so the HARMONY_RSA_N modulus matches.
        assert read(self.HARMONY / "verify.c") == read(SRC / "verify.c")
        assert read(self.HARMONY / "sha256.c") == read(SRC / "sha256.c")
        assert "HARMONY_RSA_N" in read(self.HARMONY / "verify.c")

    def test_patch_gates_zip_install_on_harmony_signature(self):
        body = read(self.PATCH)
        assert "harmony_verify_file" in body
        assert "TWinstall_zip" in body
        assert "INSTALL_CORRUPT" in body

    def test_patch_is_marked_structure_only(self):
        body = read(self.PATCH).lower()
        assert "structure-only" in body
        assert "boot_tested=false" in body

    def test_build_script_applies_lockdown_best_effort(self):
        body = read(ROOT / "scripts" / "twrp" / "build-jkm.sh")
        assert "0003-harmony-signed-lockdown.patch" in body
        # best-effort: a context mismatch warns and continues, it does not fail the build
        assert "::warning::Harmony signed-lockdown" in body
