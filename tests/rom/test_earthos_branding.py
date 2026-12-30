"""Tests for EarthOS S branding, Harmony manufacturer, and security patch infrastructure."""

import json
import os
import stat
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BRANDING = REPO / "mobile" / "earthos" / "branding"
PATCHES = REPO / "mobile" / "earthos" / "security-patches"
OVERLAY = REPO / "mobile" / "earthos" / "overlay"
SCRIPTS = REPO / "scripts" / "rom"
DOCS = REPO / "docs" / "releases"
WORKFLOWS = REPO / ".github" / "workflows"


# ── build.prop ───────────────────────────────────────────────────────────────


class TestBuildProp:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.props = {}
        path = BRANDING / "build.prop"
        assert path.exists(), "build.prop missing"
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, _, val = line.partition("=")
            self.props[key] = val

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


# ── harmony_config.json ─────────────────────────────────────────────────────


class TestHarmonyConfig:
    @pytest.fixture(autouse=True)
    def _load(self):
        path = BRANDING / "harmony_config.json"
        assert path.exists(), "harmony_config.json missing"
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

    def test_features_present(self):
        feats = self.cfg["features"]
        assert feats["custom_recovery"] is True
        assert feats["kernelsu"] is True
        assert feats["dual_boot"] is True
        assert feats["ota_updates"] is True


# ── patch-tracker.json ───────────────────────────────────────────────────────


class TestPatchTracker:
    @pytest.fixture(autouse=True)
    def _load(self):
        path = PATCHES / "patch-tracker.json"
        assert path.exists(), "patch-tracker.json missing"
        self.data = json.loads(path.read_text())
        self.patches = self.data["patches"]

    def test_android_version(self):
        assert self.data["android_version"] == 13

    def test_starts_at_2022_08(self):
        assert self.patches[0]["level"] == "2022-08-01"

    def test_ends_at_2024_12(self):
        assert self.patches[-1]["level"] == "2024-12-01"

    def test_has_all_months(self):
        """Every month from 2022-08 through 2024-12 must be present."""
        expected = []
        y, m = 2022, 8
        while (y, m) <= (2024, 12):
            expected.append(f"{y:04d}-{m:02d}-01")
            m += 1
            if m > 12:
                m = 1
                y += 1
        levels = [p["level"] for p in self.patches]
        assert levels == expected, f"Missing or extra months: {set(expected) ^ set(levels)}"

    def test_no_gaps_in_sequence(self):
        levels = [p["level"] for p in self.patches]
        for i in range(1, len(levels)):
            prev = date.fromisoformat(levels[i - 1])
            curr = date.fromisoformat(levels[i])
            diff = (curr.year - prev.year) * 12 + (curr.month - prev.month)
            assert diff == 1, f"Gap between {levels[i-1]} and {levels[i]}"

    def test_all_entries_have_required_fields(self):
        for p in self.patches:
            assert "level" in p
            assert "status" in p
            assert "earthos_version" in p
            assert "date" in p

    def test_versions_increment(self):
        versions = [tuple(int(x) for x in p["earthos_version"].split(".")) for p in self.patches]
        for i in range(1, len(versions)):
            assert versions[i] >= versions[i - 1], (
                f"Version went backwards: {self.patches[i-1]['earthos_version']} -> {self.patches[i]['earthos_version']}"
            )


# ── Infrastructure files ─────────────────────────────────────────────────────


class TestInfrastructure:
    def test_build_script_exists(self):
        script = SCRIPTS / "build_earthos.sh"
        assert script.exists()

    def test_build_script_executable(self):
        script = SCRIPTS / "build_earthos.sh"
        mode = script.stat().st_mode
        assert mode & stat.S_IXUSR, "build_earthos.sh is not executable"

    def test_release_notes_exist(self):
        notes = DOCS / "earthos-s-1.0.md"
        assert notes.exists()

    def test_ci_workflow_exists(self):
        wf = WORKFLOWS / "earthos-security-patch.yml"
        assert wf.exists()

    def test_overlay_frameworks_config(self):
        cfg = OVERLAY / "frameworks" / "base" / "core" / "res" / "res" / "values" / "config.xml"
        assert cfg.exists()
        text = cfg.read_text()
        assert "Harmony" in text

    def test_overlay_settings_strings(self):
        s = OVERLAY / "packages" / "apps" / "Settings" / "res" / "values" / "strings.xml"
        assert s.exists()
        text = s.read_text()
        assert "EarthOS S" in text

    def test_security_patches_readme(self):
        readme = PATCHES / "README.md"
        assert readme.exists()
        text = readme.read_text()
        assert "EarthOS S" in text
        assert "Harmony" in text
