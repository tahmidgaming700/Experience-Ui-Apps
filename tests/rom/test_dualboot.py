"""Tests for the EarthOS S dual-boot installer."""

import os
import pathlib
import re
import stat

REPO = pathlib.Path(__file__).resolve().parents[2]
DUALBOOT = REPO / "mobile" / "dualboot"


class TestDualbootStructure:
    """Verify all required installer files exist."""

    def test_updater_script_exists(self):
        path = DUALBOOT / "META-INF" / "com" / "google" / "android" / "updater-script"
        assert path.is_file(), f"Missing {path}"

    def test_update_binary_exists(self):
        path = DUALBOOT / "META-INF" / "com" / "google" / "android" / "update-binary"
        assert path.is_file(), f"Missing {path}"

    def test_update_binary_is_shell_script(self):
        path = DUALBOOT / "META-INF" / "com" / "google" / "android" / "update-binary"
        first_line = path.read_text().split("\n")[0]
        assert first_line.startswith("#!"), "update-binary must start with a shebang"
        assert "sh" in first_line, "update-binary shebang must reference sh"

    def test_dualboot_menu_exists(self):
        path = DUALBOOT / "tools" / "dualboot-menu.sh"
        assert path.is_file(), f"Missing {path}"

    def test_partition_tool_exists(self):
        path = DUALBOOT / "tools" / "partition-tool.sh"
        assert path.is_file(), f"Missing {path}"

    def test_system_list_exists(self):
        path = DUALBOOT / "earthos-system.list"
        assert path.is_file(), f"Missing {path}"

    def test_readme_exists(self):
        readme = DUALBOOT / "README.txt"
        assert readme.is_file(), f"Missing {readme}"


class TestPartitionTool:
    """Verify partition-tool.sh has the required functions."""

    def setup_method(self):
        self.src = (DUALBOOT / "tools" / "partition-tool.sh").read_text()

    def test_has_detect_layout(self):
        assert "detect_layout" in self.src

    def test_has_calculate_split(self):
        assert "calculate_split" in self.src

    def test_has_resize_userdata(self):
        assert "resize_userdata" in self.src

    def test_has_create_earthos_partitions(self):
        assert "create_earthos_partitions" in self.src

    def test_has_remove_dualboot(self):
        assert "remove_dualboot" in self.src

    def test_has_find_block_device(self):
        assert "find_block_device" in self.src

    def test_handles_dynamic_partitions(self):
        assert "is_dynamic_partition" in self.src or "dynamic" in self.src.lower()


class TestDualbootMenu:
    """Verify dualboot-menu.sh has OS selection logic."""

    def setup_method(self):
        self.src = (DUALBOOT / "tools" / "dualboot-menu.sh").read_text()

    def test_has_os_selection(self):
        assert "android" in self.src.lower()
        assert "earthos" in self.src.lower()

    def test_has_volume_key_input(self):
        assert "volume" in self.src.lower() or "VOLUMEUP" in self.src

    def test_has_boot_android(self):
        assert "boot_android" in self.src

    def test_has_boot_earthos(self):
        assert "boot_earthos" in self.src

    def test_has_timeout(self):
        assert "TIMEOUT" in self.src or "timeout" in self.src


class TestNoBannedContent:
    """Ensure no banned words appear in the dual-boot files."""

    BANNED_MAKERS = [
        "huawei", "acer", "hp", "dell", "lenovo", "asus",
        "samsung", "hewlett", "packard",
    ]

    def _all_files(self):
        for root, _dirs, files in os.walk(DUALBOOT):
            for f in files:
                yield pathlib.Path(root) / f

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
