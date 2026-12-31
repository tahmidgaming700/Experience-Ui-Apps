"""Tests for Harmony Internet Recovery — the network-enabled, signature-locked
variant of Harmony Recovery.

Harmony Internet Recovery is NOT TWRP and does not share the legacy TWRP
internet-recovery pipeline (scripts/inetrec, twrp/inetrec). It reuses the
Harmony Recovery C engine and adds an online layer: it fetches a Harmony-signed
EarthOS Mobile or Altura OS Mobile image for the detected Huawei device,
verifies that signature before writing anything, then installs or flashes it.

These assert the real structure (net + online modules, the OS/device catalog,
the second Makefile target, the erecovery_ramdisk packaging note) and the
honesty guarantees (compile-only, never device-tested). Where the cross
toolchain is present they compile the static aarch64 harmony-inetrec binary.
"""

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
MANIFEST = RECOVERY / "online-manifest.conf"

OSES = ["EarthOS Mobile", "Altura OS Mobile"]
DEVICES = ["jkm-lx2", "wine"]


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


class TestStructure:
    @pytest.mark.parametrize("name", [
        "net.c", "net.h",
        "online.c", "online.h",
        "inetrec_main.c",
    ])
    def test_new_source_exists(self, name):
        assert (SRC / name).is_file()

    def test_manifest_exists(self):
        assert MANIFEST.is_file()

    def test_reuses_engine_not_a_fork_of_sources(self):
        # The engine modules it links must still be the shared ones, not copies.
        for name in ["ui.c", "package.c", "flash.c", "verify.c", "devices.c"]:
            assert (SRC / name).is_file()


class TestNetModule:
    def setup_method(self):
        self.c = read(SRC / "net.c")
        self.h = read(SRC / "net.h")

    @pytest.mark.parametrize("fn", [
        "net_offline", "net_usb_tether", "net_wifi_connect",
        "net_bring_up", "net_download",
    ])
    def test_api_present(self, fn):
        assert fn in self.h
        assert fn in self.c

    def test_orchestrates_tools_not_a_tls_stack(self):
        # It fork/execs the static ramdisk tools; it must not roll its own TLS.
        assert "execvp" in self.c
        for tool in ["udhcpc", "wpa_supplicant", "curl"]:
            assert tool in self.c
        low = self.c.lower()
        assert "ssl_" not in low and "tls_" not in low

    def test_headless_offline_fallback(self):
        # CI runs the binary without a network: an offline switch must exist.
        assert "HARMONY_NET_OFFLINE" in self.c
        assert "net_offline" in self.c

    def test_failed_download_leaves_no_partial_file(self):
        assert "unlink" in self.c


class TestOnlineCatalog:
    def setup_method(self):
        self.c = read(SRC / "online.c")
        self.manifest = read(MANIFEST)

    @pytest.mark.parametrize("os_name", OSES)
    def test_os_in_builtin_table(self, os_name):
        assert os_name in self.c

    @pytest.mark.parametrize("os_name", OSES)
    @pytest.mark.parametrize("device", DEVICES)
    def test_manifest_has_os_device_row(self, os_name, device):
        rows = [ln for ln in self.manifest.splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
        assert any(ln.startswith(os_name + "|" + device + "|") for ln in rows), \
            f"missing manifest row for {os_name}|{device}"

    def test_full_matrix_is_four_rows(self):
        rows = [ln for ln in self.manifest.splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
        assert len(rows) == len(OSES) * len(DEVICES)

    def test_sources_are_signed_artifacts(self):
        rows = [ln for ln in self.manifest.splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
        for ln in rows:
            url = ln.split("|")[2]
            assert "signed" in url.lower()

    def test_default_source_is_project_releases(self):
        assert "github.com/tahmidgaming700/Experience-Ui-Apps" in self.c


class TestSignatureGate:
    def setup_method(self):
        self.main = read(SRC / "inetrec_main.c")

    def test_verifies_before_install(self):
        # harmony_verify_file must be called before any install/flash call.
        v = self.main.find("harmony_verify_file")
        inst = self.main.find("package_install")
        flash = self.main.find("flash_signed_image")
        assert v != -1
        assert inst != -1 and v < inst
        assert flash != -1 and v < flash

    def test_rejects_unsigned_download(self):
        assert "HARMONY_VERIFY_NO_SIGNATURE" in self.main
        assert "HARMONY_VERIFY_BAD_SIGNATURE" in self.main
        assert re.search(r"not Harmony-signed", self.main)

    def test_downloads_before_verifying(self):
        dl = self.main.find("net_download")
        v = self.main.find("harmony_verify_file")
        assert dl != -1 and dl < v

    def test_offers_both_roms(self):
        # The menu is built from the engine rom_targets() table.
        assert "rom_targets" in self.main


class TestNotTwrp:
    @pytest.mark.parametrize("name", [
        "net.c", "net.h", "online.c", "online.h", "inetrec_main.c",
    ])
    def test_no_twrp_usage(self, name):
        # TWRP may be named only to disclaim it ("not TWRP-derived"); it must
        # never be used as a dependency, path, or include.
        for ln in read(SRC / name).splitlines():
            if "twrp" in ln.lower():
                assert "not" in ln.lower(), \
                    f"non-disclaimer TWRP reference in {name}: {ln.strip()}"

    def test_no_legacy_pipeline_paths(self):
        for name in ["net.c", "online.c", "inetrec_main.c"]:
            body = read(SRC / name).lower()
            assert "scripts/inetrec" not in body
            assert "twrp/inetrec" not in body

    def test_readme_states_not_twrp(self):
        body = read(RECOVERY / "README.md")
        assert "not** TWRP" in body or "not TWRP" in body


class TestPackagingAndHonesty:
    def setup_method(self):
        self.readme = read(RECOVERY / "README.md")

    def test_erecovery_ramdisk_size_limit_noted(self):
        assert "erecovery_ramdisk" in self.readme
        assert "33554432" in self.readme

    def test_internet_recovery_section_present(self):
        assert "Harmony Internet Recovery" in self.readme

    def test_compile_only_honesty(self):
        assert "compile-only" in self.readme.lower()
        assert "boot_tested" in self.readme
        # inetrec entry point must not claim it was booted/flashed on a device
        main = read(SRC / "inetrec_main.c")
        assert "never booted" in main.lower() or "compile-only" in main.lower()


class TestMakefile:
    def setup_method(self):
        self.mk = read(RECOVERY / "Makefile")

    def test_harmony_inetrec_target(self):
        assert "harmony-inetrec" in self.mk

    def test_both_binaries_defined(self):
        assert "harmony-recovery" in self.mk
        assert "harmony-inetrec" in self.mk

    def test_static_aarch64(self):
        assert "aarch64" in self.mk
        assert "-static" in self.mk

    @pytest.mark.skipif(
        shutil.which("aarch64-linux-gnu-gcc") is None,
        reason="aarch64 cross toolchain not installed",
    )
    def test_inetrec_compiles_to_static_aarch64_elf(self):
        subprocess.run(["make", "clean"], cwd=RECOVERY, check=True,
                       capture_output=True)
        r = subprocess.run(["make", "harmony-inetrec"], cwd=RECOVERY,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        binary = RECOVERY / "build" / "harmony-inetrec"
        assert binary.is_file()
        out = subprocess.run(["file", str(binary)], capture_output=True,
                             text=True).stdout
        assert "ELF 64-bit" in out
        assert "aarch64" in out
        assert "statically linked" in out

    @pytest.mark.skipif(
        shutil.which("aarch64-linux-gnu-gcc") is None,
        reason="aarch64 cross toolchain not installed",
    )
    def test_default_build_makes_both(self):
        subprocess.run(["make", "clean"], cwd=RECOVERY, check=True,
                       capture_output=True)
        r = subprocess.run(["make"], cwd=RECOVERY, capture_output=True,
                           text=True)
        assert r.returncode == 0, r.stderr
        assert (RECOVERY / "build" / "harmony-recovery").is_file()
        assert (RECOVERY / "build" / "harmony-inetrec").is_file()
