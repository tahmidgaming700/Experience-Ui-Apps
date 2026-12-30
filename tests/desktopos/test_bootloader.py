"""Tests for the Harmony Boot custom UEFI bootloader."""

import configparser
import os
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
DESKTOP_BL = REPO / "desktop-os" / "bootloader"
ALTURA_BL = REPO / "altura" / "bootloader"
SRC_DIR = DESKTOP_BL / "src"

BANNED_WORDS_ALTURA = [
    "huawei", "acer", "hp ", "dell", "lenovo", "asus", "samsung",
]


def _parse_boot_cfg(path: pathlib.Path):
    """Parse a boot.cfg into (globals, entries)."""
    globals_ = {}
    entries = []
    current = None
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line == "[entry]":
            current = {}
            entries.append(current)
            continue
        if "=" in line:
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if current is not None:
                current[key] = val
            else:
                globals_[key] = val
    return globals_, entries


class TestDesktopBootloaderStructure:
    def test_source_exists(self):
        assert (SRC_DIR / "harmony_boot.c").is_file()

    def test_header_exists(self):
        assert (SRC_DIR / "config.h").is_file()

    def test_makefile_exists(self):
        assert (DESKTOP_BL / "Makefile").is_file()

    def test_boot_cfg_exists(self):
        assert (DESKTOP_BL / "boot.cfg").is_file()

    def test_readme_exists(self):
        assert (DESKTOP_BL / "README.md").is_file()


class TestDesktopBootCfg:
    @pytest.fixture()
    def parsed(self):
        return _parse_boot_cfg(DESKTOP_BL / "boot.cfg")

    def test_has_timeout(self, parsed):
        g, _ = parsed
        assert "timeout" in g
        assert int(g["timeout"]) >= 0

    def test_has_default(self, parsed):
        g, _ = parsed
        assert "default" in g

    def test_has_entries(self, parsed):
        _, entries = parsed
        assert len(entries) >= 3

    def test_all_entries_have_title(self, parsed):
        _, entries = parsed
        for i, e in enumerate(entries):
            assert "title" in e, f"entry {i} has no title"

    def test_entries_have_boot_method(self, parsed):
        _, entries = parsed
        for i, e in enumerate(entries):
            has_kernel = "kernel" in e
            has_chain = "chainload" in e
            has_action = "action" in e
            assert has_kernel or has_chain or has_action, (
                f"entry {i} ({e.get('title', '?')}) has no boot method"
            )

    def test_kernel_entries_have_initrd(self, parsed):
        _, entries = parsed
        for e in entries:
            if "kernel" in e and "action" not in e:
                assert "initrd" in e, (
                    f"kernel entry '{e.get('title')}' has no initrd"
                )

    def test_has_live_entry(self, parsed):
        _, entries = parsed
        titles = [e.get("title", "") for e in entries]
        assert any("Live" in t for t in titles)

    def test_has_install_entry(self, parsed):
        _, entries = parsed
        titles = [e.get("title", "") for e in entries]
        assert any("Install" in t for t in titles)

    def test_has_reboot_entry(self, parsed):
        _, entries = parsed
        assert any(e.get("action") == "reboot" for e in entries)

    def test_has_shutdown_entry(self, parsed):
        _, entries = parsed
        assert any(e.get("action") == "shutdown" for e in entries)


class TestDesktopBootloaderSource:
    def test_source_is_valid_c(self):
        src = (SRC_DIR / "harmony_boot.c").read_text()
        assert "efi_main" in src
        assert "EFI_STATUS" in src

    def test_has_efi_entry(self):
        src = (SRC_DIR / "harmony_boot.c").read_text()
        assert "EFIAPI efi_main" in src

    def test_has_menu_rendering(self):
        src = (SRC_DIR / "harmony_boot.c").read_text()
        assert "draw_menu" in src

    def test_has_config_parser(self):
        src = (SRC_DIR / "harmony_boot.c").read_text()
        assert "load_config" in src

    def test_has_font_data(self):
        src = (SRC_DIR / "harmony_boot.c").read_text()
        assert "FONT_DATA" in src

    def test_config_header(self):
        hdr = (SRC_DIR / "config.h").read_text()
        assert "BootConfig" in hdr
        assert "BootEntry" in hdr
        assert "MAX_ENTRIES" in hdr


class TestMakefileTargets:
    def test_has_all_target(self):
        mk = (DESKTOP_BL / "Makefile").read_text()
        assert "all:" in mk

    def test_has_clean_target(self):
        mk = (DESKTOP_BL / "Makefile").read_text()
        assert "clean:" in mk

    def test_has_install_target(self):
        mk = (DESKTOP_BL / "Makefile").read_text()
        assert "install:" in mk

    def test_has_check_target(self):
        mk = (DESKTOP_BL / "Makefile").read_text()
        assert "check:" in mk

    def test_builds_bootx64(self):
        mk = (DESKTOP_BL / "Makefile").read_text()
        assert "BOOTX64.EFI" in mk


class TestAlturaBootCfg:
    def test_altura_boot_cfg_exists(self):
        assert (ALTURA_BL / "boot.cfg").is_file()

    def test_altura_has_entries(self):
        _, entries = _parse_boot_cfg(ALTURA_BL / "boot.cfg")
        assert len(entries) >= 3

    def test_altura_has_live(self):
        _, entries = _parse_boot_cfg(ALTURA_BL / "boot.cfg")
        titles = [e.get("title", "") for e in entries]
        assert any("Live" in t for t in titles)

    def test_altura_no_banned_words(self):
        text = (ALTURA_BL / "boot.cfg").read_text().lower()
        for word in BANNED_WORDS_ALTURA:
            assert word not in text, f"banned word '{word}' in altura boot.cfg"


class TestNoBannedContent:
    def test_no_banned_words_in_bootloader_src(self):
        for f in SRC_DIR.iterdir():
            text = f.read_text().lower()
            for word in BANNED_WORDS_ALTURA:
                assert word not in text, (
                    f"banned word '{word}' in {f.name}"
                )

    def test_readme_has_boot_test_disclaimer(self):
        readme = (DESKTOP_BL / "README.md").read_text()
        assert "BOOT_TEST_RESULT" in readme
        assert "Not tested on real hardware" in readme
