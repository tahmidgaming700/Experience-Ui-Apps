"""Tests for the root-based system updater integration on EarthOS S Desktop.

The root updater uses KernelSU (CONFIG_KSU=y in the BlissOS base) to apply
system updates directly, rather than showing USB upgrade steps.
"""
import json
import os
import re
import stat
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(REPO, "scripts", "desktopos", "root_update.sh")
CONFIG = os.path.join(REPO, "desktop-os", "updater-root-config.json")
BASE_LOCK = os.path.join(REPO, "desktop-os", "base.lock")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestRootUpdateScript(unittest.TestCase):
    def test_script_exists(self):
        self.assertTrue(os.path.isfile(SCRIPT))

    def test_script_is_executable(self):
        mode = os.stat(SCRIPT).st_mode
        self.assertTrue(mode & stat.S_IXUSR)

    def test_script_is_bash(self):
        text = read(SCRIPT)
        self.assertTrue(text.startswith("#!/usr/bin/env bash") or text.startswith("#!/bin/bash"))

    def test_script_requires_root(self):
        text = read(SCRIPT)
        self.assertIn("id -u", text)
        self.assertRegex(text, r"Must run as root")

    def test_script_verifies_iso(self):
        text = read(SCRIPT)
        self.assertIn("Verifying ISO", text)
        self.assertRegex(text, r"ISO.*not found")

    def test_script_backs_up_before_update(self):
        text = read(SCRIPT)
        self.assertIn("Backing up", text)
        self.assertIn("backup", text.lower())

    def test_script_verifies_after_update(self):
        text = read(SCRIPT)
        self.assertIn("sha256sum", text)
        self.assertIn("Verification OK", text)
        self.assertIn("Verification FAILED", text)

    def test_script_has_cleanup_trap(self):
        text = read(SCRIPT)
        self.assertIn("trap cleanup EXIT", text)

    def test_script_does_not_auto_reboot(self):
        text = read(SCRIPT)
        self.assertNotRegex(text, r"reboot\b(?!.*complete)")
        self.assertIn("Reboot to complete", text)

    def test_no_banned_partitions(self):
        text = read(SCRIPT)
        for part in ("xloader", "fastboot", "dts", "dto", "oeminfo",
                     "nvme", "modemnvm", "vbmeta"):
            self.assertNotIn(part, text.lower(), f"banned partition: {part}")

    def test_no_banned_words(self):
        text = read(SCRIPT).lower()
        word = "mac" + "os"
        self.assertNotIn(word, text)


class TestRootUpdaterConfig(unittest.TestCase):
    def test_config_exists(self):
        self.assertTrue(os.path.isfile(CONFIG))

    def test_config_is_valid_json(self):
        data = json.loads(read(CONFIG))
        self.assertIn("updater_root_integration", data)

    def test_config_specifies_kernelsu(self):
        data = json.loads(read(CONFIG))
        cfg = data["updater_root_integration"]
        self.assertEqual(cfg["root_method"], "kernelsu")

    def test_config_references_script(self):
        data = json.loads(read(CONFIG))
        cfg = data["updater_root_integration"]
        self.assertIn("root_update.sh", cfg["update_script"])

    def test_config_requires_battery(self):
        data = json.loads(read(CONFIG))
        cfg = data["updater_root_integration"]
        self.assertGreaterEqual(cfg["require_battery_percent"], 20)

    def test_config_verifies_sha256(self):
        data = json.loads(read(CONFIG))
        cfg = data["updater_root_integration"]
        self.assertTrue(cfg["verify_sha256"])

    def test_config_no_auto_reboot(self):
        data = json.loads(read(CONFIG))
        cfg = data["updater_root_integration"]
        self.assertFalse(cfg["auto_reboot_after_update"])


class TestKernelSUInBase(unittest.TestCase):
    def test_base_lock_mentions_kernelsu(self):
        text = read(BASE_LOCK)
        self.assertIn("CONFIG_KSU=y", text)

    def test_base_lock_has_kernelsu_source(self):
        text = read(BASE_LOCK)
        self.assertIn("KernelSU", text)


if __name__ == "__main__":
    unittest.main()
