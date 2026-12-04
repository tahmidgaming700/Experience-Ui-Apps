"""Tests for scripts/rom/check-lineage-compat.py and schemas/lineage-updater-v1.schema.json.

Offline: uses a saved official LineageOS API response (fixtures/lineage-api-v1-sample.json,
fetched from https://download.lineageos.org/api/v1/sunfish/nightly/abc) and synthetic
Experience UI manifests. Needs the 'jsonschema' package.
Run: python3 -m unittest discover -s tests/rom
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SCRIPT = os.path.join(REPO, "scripts", "rom", "check-lineage-compat.py")
SCHEMA = os.path.join(REPO, "schemas", "lineage-updater-v1.schema.json")
FIXTURE = os.path.join(HERE, "fixtures", "lineage-api-v1-sample.json")

spec = importlib.util.spec_from_file_location("check_lineage_compat", SCRIPT)
clc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clc)

SHA = "ab" * 32


def manifest(target, version="9.8.7", stamp="202612021535"):
    if target == "gsi":
        name, variant = f"ExperienceUI-{version}-arm64_bgS.img.xz", "arm64_bgS"
        tag = f"experience-ui-{version}"
    else:
        name, variant = f"ExperienceUI-{version}-chagalllte.zip", "chagalllte"
        tag = f"experience-ui-{version}-chagalllte"
    chan = {
        "version": version,
        "build_number": f"EXP{version}.{stamp}.userdebug",
        "display": f"Experience UI {version}",
        "date": "2026-12-02",
        "variant": variant,
        "url": f"https://github.com/example/repo/releases/download/{tag}/{name}",
        "size": 123456789,
        "sha256": SHA,
        "boot_tested": False,
    }
    return {"schema_version": 1, "product": "Experience UI", "android_version": "11", "sdk": 30,
            "target": target, "channels": {"stable": chan, "beta": dict(chan)}}


def load_schema():
    with open(SCHEMA, encoding="utf-8") as f:
        return json.load(f)


def run(target, m, **kw):
    return clc.evaluate(m, target, load_schema(), dict(clc.BASES[target]), **kw)


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()
        with open(FIXTURE, encoding="utf-8") as f:
            self.sample = json.load(f)

    def test_schema_is_valid_draft_2020_12_and_says_reconstructed(self):
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertIn("reconstructed", self.schema["description"])
        self.assertIn("lineage-18.1", self.schema["description"])

    def test_official_sample_validates_with_zero_errors(self):
        self.assertTrue(1 <= len(self.sample["response"]) <= 3)
        self.assertEqual(clc.schema_errors(self.schema, self.sample), [])

    def test_empty_response_is_valid(self):
        self.assertEqual(clc.schema_errors(self.schema, {"response": []}), [])

    def test_each_missing_field_is_an_error(self):
        for key in ("datetime", "filename", "id", "romtype", "size", "url", "version"):
            doc = copy.deepcopy(self.sample)
            del doc["response"][0][key]
            errors = clc.schema_errors(self.schema, doc)
            self.assertTrue(any(key in e for e in errors), (key, errors))

    def test_wrong_types_and_missing_response(self):
        doc = copy.deepcopy(self.sample)
        doc["response"][0]["datetime"] = "1796274562"
        self.assertTrue(clc.schema_errors(self.schema, doc))
        doc = copy.deepcopy(self.sample)
        doc["response"][0]["version"] = 24.0
        self.assertTrue(clc.schema_errors(self.schema, doc))
        self.assertTrue(clc.schema_errors(self.schema, {}))
        self.assertTrue(clc.schema_errors(self.schema, {"response": {}}))

    def test_stricter_rules(self):
        for key, bad in (("url", "http://example.org/a.zip"), ("filename", "dir/a.zip"),
                         ("filename", "dir\\a.zip"), ("size", 0), ("id", "")):
            doc = copy.deepcopy(self.sample)
            doc["response"][0][key] = bad
            self.assertTrue(clc.schema_errors(self.schema, doc), (key, bad))

    def test_zip_extension_is_not_required_by_the_schema(self):
        doc = copy.deepcopy(self.sample)
        doc["response"][0]["filename"] = "ExperienceUI-1.0.1-arm64_bgS.img.xz"
        self.assertEqual(clc.schema_errors(self.schema, doc), [])


class DeriveTest(unittest.TestCase):
    def test_datetime_conversion(self):
        self.assertEqual(clc.build_number_to_epoch("EXP1.0.0.202612021535.userdebug"),
                         (1796225700, "1.0.0", "userdebug"))
        self.assertEqual(clc.build_number_to_epoch("EXP1.0.1.197001010000.user")[0], 0)
        self.assertEqual(clc.build_number_to_epoch("EXP2.10.202402291200.eng")[0], 1709208000)

    def test_bad_build_numbers(self):
        for bad in ("", None, "1.0.0.202612021535.userdebug", "EXP1.0.0.2026120215.userdebug",
                    "EXP1.0.0.202613021535.userdebug", "EXP1.0.0.202602301535.userdebug",
                    "EXP1.0.0.202612022460.userdebug"):
            with self.assertRaises(clc.CheckError, msg=repr(bad)):
                clc.build_number_to_epoch(bad)

    def test_derive_gsi(self):
        doc, info = clc.derive(manifest("gsi"))
        self.assertEqual(doc, {"response": [{
            "datetime": 1796225700,
            "filename": "ExperienceUI-9.8.7-arm64_bgS.img.xz",
            "url": "https://github.com/example/repo/releases/download/experience-ui-9.8.7/ExperienceUI-9.8.7-arm64_bgS.img.xz",
            "id": SHA, "romtype": "UNOFFICIAL", "size": 123456789, "version": "18.1"}]})
        self.assertEqual(info["experience_version"], "9.8.7")
        self.assertEqual(info["manifest_target"], "gsi")

    def test_derive_chagalllte_and_options(self):
        doc, _ = clc.derive(manifest("chagalllte"), romtype="nightly", lineage_version="19.1")
        e = doc["response"][0]
        self.assertEqual(e["filename"], "ExperienceUI-9.8.7-chagalllte.zip")
        self.assertEqual((e["romtype"], e["version"]), ("nightly", "19.1"))

    def test_derive_uses_requested_channel(self):
        m = manifest("gsi")
        m["channels"]["beta"]["build_number"] = "EXP9.8.8.202612031200.userdebug"
        self.assertEqual(clc.derive(m, channel="beta")[0]["response"][0]["datetime"], 1796299200)
        with self.assertRaises(clc.CheckError):
            clc.derive(m, channel="nightly")


class RulesTest(unittest.TestCase):
    BASE = {"build_date_utc": 1000, "lineage_build_version": "18.1", "releasetype": "UNOFFICIAL"}

    def upd(self, **kw):
        return dict({"datetime": 2000, "version": "18.1", "romtype": "unofficial"}, **kw)

    def test_is_compatible(self):
        self.assertTrue(clc.is_compatible(self.upd(), self.BASE)[0])               # romtype ignores case
        self.assertTrue(clc.is_compatible(self.upd(version="19.1"), self.BASE)[0])  # newer version is listed
        self.assertFalse(clc.is_compatible(self.upd(version="17.1"), self.BASE)[0])
        self.assertFalse(clc.is_compatible(self.upd(datetime=1000), self.BASE)[0])  # equal is rejected
        self.assertFalse(clc.is_compatible(self.upd(datetime=999), self.BASE)[0])
        self.assertTrue(clc.is_compatible(self.upd(datetime=999), self.BASE, allow_downgrading=True)[0])
        self.assertFalse(clc.is_compatible(self.upd(romtype="nightly"), self.BASE)[0])

    def test_can_install(self):
        self.assertTrue(clc.can_install(self.upd(), self.BASE)[0])
        self.assertFalse(clc.can_install(self.upd(version="19.1"), self.BASE)[0])   # listed but not installable
        self.assertFalse(clc.can_install(self.upd(datetime=1000), self.BASE)[0])
        self.assertTrue(clc.can_install(self.upd(datetime=1), self.BASE, allow_downgrading=True)[0])

    def test_java_compare_to(self):
        self.assertEqual(clc.java_compare_to("18.1", "18.1"), 0)
        self.assertLess(clc.java_compare_to("17.1", "18.1"), 0)
        self.assertGreater(clc.java_compare_to("9.0", "18.1"), 0)  # string order, as in the Java source


class EvaluateTest(unittest.TestCase):
    def test_gsi_passes_with_artifact_limitation_reported(self):
        report, derived = run("gsi", manifest("gsi"))
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["results"], {"schema_valid": True, "listed_by_updater": True,
                                             "installable_by_updater": False, "raw_manifest_schema_valid": False})
        self.assertIn("by design", report["details"]["installable_reason"])
        self.assertEqual(report["details"]["experience_version"], "9.8.7")
        self.assertEqual(derived["response"][0]["version"], "18.1")
        self.assertTrue(any("not an end-to-end updater test" in n for n in report["notes"]))

    def test_chagalllte_passes(self):
        report, _ = run("chagalllte", manifest("chagalllte"))
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["results"], {"schema_valid": True, "listed_by_updater": True,
                                             "installable_by_updater": True, "raw_manifest_schema_valid": False})
        self.assertIn("NOT examined", report["details"]["installable_reason"])

    def test_chagalllte_with_image_artifact_fails(self):
        m = manifest("chagalllte")
        m["channels"]["stable"]["url"] = m["channels"]["stable"]["url"][:-4] + ".img.xz"
        report, _ = run("chagalllte", m)
        self.assertFalse(report["ok"])
        self.assertFalse(report["results"]["installable_by_updater"])

    def test_missing_field_fails_schema(self):
        for key in ("url", "size", "sha256"):
            m = manifest("chagalllte")
            del m["channels"]["stable"][key]
            report, _ = run("chagalllte", m)
            self.assertFalse(report["results"]["schema_valid"], key)
            self.assertFalse(report["ok"], key)

    def test_http_url_and_zero_size_fail_schema(self):
        for key, bad in (("url", "http://example.org/ExperienceUI-9.8.7-chagalllte.zip"), ("size", 0)):
            m = manifest("chagalllte")
            m["channels"]["stable"][key] = bad
            report, _ = run("chagalllte", m)
            self.assertFalse(report["results"]["schema_valid"], key)
            self.assertFalse(report["ok"], key)

    def test_older_than_base_is_not_listed(self):
        for target in ("gsi", "chagalllte"):
            report, _ = run(target, manifest(target, stamp="202201010000"))
            self.assertTrue(report["results"]["schema_valid"])
            self.assertFalse(report["results"]["listed_by_updater"])
            self.assertFalse(report["results"]["installable_by_updater"])
            self.assertFalse(report["ok"])

    def test_wrong_romtype_is_not_listed(self):
        report, _ = run("chagalllte", manifest("chagalllte"), romtype="nightly")
        self.assertTrue(report["results"]["schema_valid"])
        self.assertFalse(report["results"]["listed_by_updater"])
        self.assertFalse(report["ok"])

    def test_newer_lineage_version_is_listed_but_not_installable(self):
        report, _ = run("chagalllte", manifest("chagalllte"), lineage_version="19.1")
        self.assertTrue(report["results"]["listed_by_updater"])
        self.assertFalse(report["results"]["installable_by_updater"])
        self.assertFalse(report["ok"])

    def test_target_mismatch_and_bad_build_number_fail(self):
        self.assertFalse(run("gsi", manifest("chagalllte"))[0]["ok"])
        m = manifest("gsi")
        m["channels"]["stable"]["build_number"] = "nonsense"
        report, derived = run("gsi", m)
        self.assertFalse(report["ok"])
        self.assertIsNone(derived)

    def test_base_defaults(self):
        self.assertEqual(clc.BASES["chagalllte"]["build_date_utc"], 1672374710)
        self.assertEqual(clc.BASES["gsi"]["build_date_utc"], 1705829670)
        for b in clc.BASES.values():
            self.assertEqual((b["lineage_build_version"], b["releasetype"]), ("18.1", "UNOFFICIAL"))


class CliTest(unittest.TestCase):
    def cli(self, target, m, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "manifest.json")
            if m is not None:
                with open(src, "w") as f:
                    json.dump(m, f)
            out, rep = os.path.join(tmp, "o", "derived.json"), os.path.join(tmp, "r", "report.json")
            p = subprocess.run([sys.executable, "-I", SCRIPT, "--manifest", src, "--target", target,
                                "--out", out, "--report", rep, *extra], capture_output=True, text=True)
            derived = clc.load(out) if os.path.exists(out) else None
            report = clc.load(rep) if os.path.exists(rep) else None
            return p, derived, report

    def test_exit_0_and_files(self):
        for target in ("gsi", "chagalllte"):
            p, derived, report = self.cli(target, manifest(target))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("PASS", p.stdout)
            self.assertEqual(clc.schema_errors(load_schema(), derived), [])
            self.assertTrue(report["ok"])
            self.assertEqual(report["target"], target)

    def test_exit_1_on_failed_expectation(self):
        p, _, report = self.cli("chagalllte", manifest("chagalllte", stamp="202201010000"))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("FAIL", p.stdout)
        self.assertFalse(report["ok"])
        p, _, _ = self.cli("gsi", manifest("gsi"), "--romtype", "nightly")
        self.assertEqual(p.returncode, 1)
        p, _, _ = self.cli("gsi", manifest("gsi"), "--base-build-date-utc", "1900000000")
        self.assertEqual(p.returncode, 1)

    def test_exit_2_on_unreadable_manifest(self):
        p, derived, report = self.cli("gsi", None)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIsNone(report)


if __name__ == "__main__":
    unittest.main()
