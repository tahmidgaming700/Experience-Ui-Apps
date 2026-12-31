"""Tests for EarthOS S branding, the Harmony manufacturer identity, and the
monthly security-patch infrastructure.

Rebuilt from scratch alongside the EarthOS component. Asserts the real files
under mobile/earthos (excluding su-integration, which has its own tests).
"""

import json
import stat
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
EARTHOS = REPO / "mobile" / "earthos"
BRANDING = EARTHOS / "branding"
PATCHES = EARTHOS / "security-patches"
OVERLAY = EARTHOS / "overlay"
SCRIPTS = REPO / "scripts" / "rom"
DOCS = REPO / "docs" / "releases"
WORKFLOWS = REPO / ".github" / "workflows"


def _props(path: Path) -> dict:
    out = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, val = line.partition("=")
        out[key] = val
    return out


# ── build.prop ────────────────────────────────────────────────────────────


class TestBuildProp:
    @pytest.fixture(autouse=True)
    def _load(self):
        path = BRANDING / "build.prop"
        assert path.exists(), "branding/build.prop missing"
        self.props = _props(path)

    def test_manufacturer_is_harmony(self):
        assert self.props["ro.product.manufacturer"] == "Harmony"

    def test_brand_is_harmony(self):
        assert self.props["ro.product.brand"] == "harmony"

    def test_model_is_earthos_s(self):
        assert self.props["ro.product.model"] == "EarthOS S"

    def test_device_codename(self):
        assert self.props["ro.product.device"] == "earthos"

    def test_android_13(self):
        assert self.props["ro.build.version.release"] == "13"
        assert self.props["ro.build.version.sdk"] == "33"

    def test_security_patch_is_lowest_android_13(self):
        assert self.props["ro.build.version.security_patch"] == "2022-08-01"

    def test_earthos_variant(self):
        assert self.props["ro.earthos.variant"] == "S"

    def test_harmony_codename(self):
        assert self.props["ro.harmony.codename"] == "Genesis"

    def test_boot_tested_false(self):
        """Honesty: the ROM is never claimed as device-tested."""
        assert self.props["ro.earthos.boot_tested"] == "false"

    def test_build_type_compile_only(self):
        assert self.props["ro.earthos.build_type"] == "compile-only"


# ── harmony_config.json ───────────────────────────────────────────────────


class TestHarmonyConfig:
    @pytest.fixture(autouse=True)
    def _load(self):
        path = BRANDING / "harmony_config.json"
        assert path.exists(), "branding/harmony_config.json missing"
        self.cfg = json.loads(path.read_text())

    def test_valid_json(self):
        assert isinstance(self.cfg, dict)

    def test_manufacturer(self):
        assert self.cfg["manufacturer"] == "Harmony"

    def test_brand(self):
        assert self.cfg["brand"] == "EarthOS"

    def test_variant(self):
        assert self.cfg["variant"] == "S"

    def test_base_android(self):
        assert self.cfg["base_android"] == 13

    def test_base_rom_is_pixelos(self):
        assert self.cfg["base_rom"] == "PixelOS"

    def test_boot_tested_false(self):
        assert self.cfg["boot_tested"] is False

    def test_features_present(self):
        feats = self.cfg["features"]
        assert feats["custom_recovery"] is True
        assert feats["kernelsu"] is True
        assert feats["dual_boot"] is True
        assert feats["ota_updates"] is True
        assert feats["monthly_security_patches"] is True

    def test_recovery_is_twrp_based(self):
        # Harmony Recovery is now a TWRP-based (OrangeFox-style) fork, re-skinned/re-branded.
        assert self.cfg["recovery"]["name"] == "Harmony Recovery"
        assert self.cfg["recovery"]["based_on_twrp"] is True


# ── patch-tracker.json ─────────────────────────────────────────────────────


class TestPatchTracker:
    @pytest.fixture(autouse=True)
    def _load(self):
        path = PATCHES / "patch-tracker.json"
        assert path.exists(), "security-patches/patch-tracker.json missing"
        self.data = json.loads(path.read_text())
        self.patches = self.data["patches"]

    def test_android_version(self):
        assert self.data["android_version"] == 13

    def test_boot_tested_false(self):
        assert self.data["boot_tested"] is False

    def test_patch_count_matches(self):
        assert self.data["patch_count"] == len(self.patches)

    def test_starts_at_2022_08(self):
        assert self.patches[0]["level"] == "2022-08-01"

    def test_ends_at_2024_12(self):
        assert self.patches[-1]["level"] == "2024-12-01"

    def test_has_all_months(self):
        expected = []
        y, m = 2022, 8
        while (y, m) <= (2024, 12):
            expected.append(f"{y:04d}-{m:02d}-01")
            m += 1
            if m > 12:
                m, y = 1, y + 1
        assert [p["level"] for p in self.patches] == expected

    def test_no_gaps_in_sequence(self):
        levels = [p["level"] for p in self.patches]
        for i in range(1, len(levels)):
            prev = date.fromisoformat(levels[i - 1])
            curr = date.fromisoformat(levels[i])
            diff = (curr.year - prev.year) * 12 + (curr.month - prev.month)
            assert diff == 1, f"Gap between {levels[i-1]} and {levels[i]}"

    def test_all_entries_have_required_fields(self):
        for p in self.patches:
            assert {"level", "status", "earthos_version", "date"} <= set(p)

    def test_versions_increment(self):
        versions = [tuple(int(x) for x in p["earthos_version"].split(".")) for p in self.patches]
        for i in range(1, len(versions)):
            assert versions[i] >= versions[i - 1]


# ── Infrastructure ─────────────────────────────────────────────────────────


class TestInfrastructure:
    def test_build_script_exists_and_executable(self):
        script = SCRIPTS / "build_earthos.sh"
        assert script.exists()
        assert script.stat().st_mode & stat.S_IXUSR, "build_earthos.sh not executable"

    def test_build_script_accepts_patch_level_and_out(self):
        text = (SCRIPTS / "build_earthos.sh").read_text()
        assert "--patch-level" in text
        assert "--out" in text

    def test_release_notes_exist(self):
        assert (DOCS / "earthos-s-1.0.md").exists()

    def test_ci_workflow_exists(self):
        assert (WORKFLOWS / "earthos-security-patch.yml").exists()

    def test_overlay_frameworks_config(self):
        cfg = OVERLAY / "frameworks" / "base" / "core" / "res" / "res" / "values" / "config.xml"
        assert cfg.exists()
        assert "Harmony" in cfg.read_text()

    def test_overlay_settings_strings(self):
        s = OVERLAY / "packages" / "apps" / "Settings" / "res" / "values" / "strings.xml"
        assert s.exists()
        assert "EarthOS S" in s.read_text()

    def test_security_patches_readme(self):
        text = (PATCHES / "README.md").read_text()
        assert "EarthOS S" in text
        assert "Harmony" in text


# ── Honesty guardrails ─────────────────────────────────────────────────────


class TestHonesty:
    def test_no_integrity_spoofing_language(self):
        """No file under branding/security-patches should claim to spoof
        integrity/attestation."""
        banned = ("play integrity spoof", "fingerprint spoof", "basicintegrity",
                  "ctsprofile", "bypass attestation")
        for sub in ("branding", "security-patches"):
            for p in (EARTHOS / sub).rglob("*"):
                if p.is_file():
                    low = p.read_text(errors="ignore").lower()
                    for term in banned:
                        assert term not in low, f"{p} contains '{term}'"
