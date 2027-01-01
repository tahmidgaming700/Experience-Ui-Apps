"""Tests for the JKM-LX2 Pixel Experience OTA manifest (schema 2, read by Experience Updater):

  * make-pe-manifest.py writes a valid manifest, adds a build to one channel while keeping every
    other entry, replaces the same build number and (by default) the same Android version,
    refuses an older build over a newer one, reads ro.system.build.date.utc from a build.prop,
    and rejects bad input;
  * check-pe-manifest.py applies the same rules, --expect-build-number / --channel and the
    release-asset comparison;
  * the seed ota/pixel-experience-jkm-lx2.json is valid and is what the PE 13 / PixelOS 14 release
    workflows start from while no live manifest exists (scripts/ci/pe-manifest-base.sh, which
    never starts from an empty manifest); publish-ota.sh picks the right checker;
  * the Experience Updater release workflow and its release notes keep their promises
    (pre-release, tests run, stable key from secrets or an announced one-off key, boot_tested never claimed).

Run: python3 -m unittest discover -s tests/rom
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
ROM = os.path.join(REPO, "scripts", "rom")
MAKE = os.path.join(ROM, "make-pe-manifest.py")
CHECK = os.path.join(ROM, "check-pe-manifest.py")
SEED = os.path.join(REPO, "ota", "pixel-experience-jkm-lx2.json")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "experience-updater-release.yml")
DOC = os.path.join(REPO, "docs", "releases", "experience-updater-1.1.md")
DOC_1_2 = os.path.join(REPO, "docs", "releases", "experience-updater-1.2.md")
DOC_1_3 = os.path.join(REPO, "docs", "releases", "experience-updater-1.3.md")
DOC_1_4 = os.path.join(REPO, "docs", "releases", "experience-updater-1.4.md")
DOC_1_5 = os.path.join(REPO, "docs", "releases", "experience-updater-1.5.md")
DOC_1_0 = os.path.join(REPO, "docs", "releases", "experience-updater-1.0.md")
DL = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download"


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mpm = load_module(MAKE, "make_pe_manifest")
cpm = load_module(CHECK, "check_pe_manifest")


class MakePeManifest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.zip13 = self._file("ExperienceUpdate-jkm-lx2-pe13.zip", b"pe13" * 1000)
        self.zip121 = self._file("ExperienceUpdate-jkm-lx2-pe12.1-personal.zip", b"pe121" * 1000)

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, name, data):
        p = os.path.join(self.d, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def run_make(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-I", MAKE, *args], capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0, r.stdout)
        return r

    def pe13(self, out, *extra, number="PE13.202612141200", channels="beta", ok=True):
        return self.run_make(
            "--file", self.zip13, "--url", f"{DL}/jkm-lx2-pe13/ExperienceUpdate-jkm-lx2-pe13.zip",
            "--channels", channels, "--version", "Pixel Experience 13", "--android-version", "13", "--sdk", "33",
            "--build-number", number, "--data", "keep", "--from-sdk", "32,33", "--out", out, *extra, ok=ok)

    def pe121(self, out):
        return self.run_make(
            "--file", self.zip121, "--url", f"{DL}/jkm-lx2-personal-pe12.1/ExperienceUpdate-jkm-lx2-pe12.1-personal.zip",
            "--channels", "stable,beta", "--version", "Pixel Experience 12.1", "--android-version", "12", "--sdk", "32",
            "--build-number", "EXP2.1.0.202612111755.pe", "--data", "erase", "--from-sdk", "28,30,32",
            "--system-build-date-utc", "1668678761", "--out", out)

    def test_writes_a_valid_sequence(self):
        out = os.path.join(self.d, "pe.json")
        self.pe121(out)
        bp = self._file("build.prop", b"ro.system.build.version.sdk=33\nro.system.build.date.utc=1700000000\n")
        self.pe13(out, "--base-manifest", out, "--build-prop", bp, "--extra-flash", "Step X")
        m = json.load(open(out))
        self.assertEqual(mpm.validate(m), [])
        self.assertEqual(m["schema_version"], 2)
        self.assertEqual(m["device"], "jkm-lx2")
        self.assertEqual([b["build_number"] for b in m["channels"]["stable"]], ["EXP2.1.0.202612111755.pe"])
        beta = m["channels"]["beta"]
        self.assertEqual([b["sdk"] for b in beta], [32, 33])  # sorted, 12.1 kept
        b13 = beta[1]
        self.assertEqual(b13["requires"], {"from_sdk": [32, 33]})
        self.assertEqual(b13["system_build_date_utc"], 1700000000)
        self.assertEqual(b13["extra_flash"], ["Step X"])
        self.assertIs(b13["boot_tested"], False)
        self.assertEqual(b13["data"], "keep")
        self.assertEqual(b13["date"], "2026-12-14")
        self.assertEqual(b13["size"], 4000)
        self.assertEqual(len(b13["sha256"]), 64)
        self.assertEqual(beta[0]["data"], "erase")

    def test_replaces_same_build_and_same_android_version(self):
        out = os.path.join(self.d, "pe.json")
        self.pe121(out)
        self.pe13(out, "--base-manifest", out)
        self.pe13(out, "--base-manifest", out, "--changelog", "again")
        self.pe13(out, "--base-manifest", out, number="PE13.202701020300")
        beta = json.load(open(out))["channels"]["beta"]
        self.assertEqual([b["build_number"] for b in beta], ["EXP2.1.0.202612111755.pe", "PE13.202701020300"])
        # An older build over a newer one of the same Android version is refused ...
        r = self.pe13(out, "--base-manifest", out, number="PE13.202601010000", ok=False)
        self.assertIn("newer build", r.stdout + r.stderr)
        # ... unless asked; --keep-same-sdk keeps both.
        self.pe13(out, "--base-manifest", out, "--keep-same-sdk", number="PE13.202601010000")
        self.assertEqual(len(json.load(open(out))["channels"]["beta"]), 3)

    def test_promoting_to_stable_keeps_beta(self):
        out = os.path.join(self.d, "pe.json")
        self.pe121(out)
        self.pe13(out, "--base-manifest", out)
        self.pe13(out, "--base-manifest", out, channels="stable")
        m = json.load(open(out))
        self.assertEqual([b["sdk"] for b in m["channels"]["stable"]], [32, 33])
        self.assertEqual([b["sdk"] for b in m["channels"]["beta"]], [32, 33])

    def test_rejects_bad_input(self):
        out = os.path.join(self.d, "pe.json")
        self.pe13(out, "--sdk", "32", ok=False)  # android 13 != sdk 32 (last --sdk wins)
        self.run_make("--file", self.zip13, "--url", "http://x/ExperienceUpdate-jkm-lx2-pe13.zip", "--version", "v",
                      "--android-version", "13", "--sdk", "33", "--build-number", "PE13.1", "--data", "keep",
                      "--from-sdk", "32", "--out", out, ok=False)
        self.run_make("--file", self.zip13, "--url", f"{DL}/x/other.zip", "--version", "v",
                      "--android-version", "13", "--sdk", "33", "--build-number", "PE13.1", "--data", "keep",
                      "--from-sdk", "32", "--out", out, ok=False)
        self.pe13(out, "--channels", "nightly", ok=False)
        bp = self._file("b.prop", b"ro.system.build.version.sdk=32\nro.system.build.date.utc=5\n")
        self.pe13(out, "--build-prop", bp, ok=False)  # the image says sdk 32
        self.assertFalse(os.path.exists(out))
        bad = os.path.join(self.d, "bad.json")
        with open(bad, "w") as f:
            json.dump({"schema_version": 1, "channels": {}}, f)
        self.pe13(out, "--base-manifest", bad, ok=False)
        # from_sdk must include the build's own API level (else it is never recognised as
        # installed and a later build of the same Android version is never offered).
        r = self.pe13(out, "--from-sdk", "32", ok=False)
        self.assertIn("must include the build's own --sdk 33", r.stderr)
        # --self-erasing only for a build that erases.
        self.assertIn("--self-erasing needs --data erase", self.pe13(out, "--self-erasing", ok=False).stderr)
        self.assertFalse(os.path.exists(out))

    def test_optional_requirements(self):
        out = os.path.join(self.d, "pe.json")
        self.pe13(out, "--not-from-experience-ui")
        b = json.load(open(out))["channels"]["beta"][0]
        self.assertEqual(b["requires"], {"from_sdk": [32, 33], "experience_ui": False})
        self.assertNotIn("self_erasing", b)
        self.pe121(out)
        self.assertNotIn("experience_ui", json.load(open(out))["channels"]["stable"][0]["requires"])

    def test_incremental_delta(self):
        out = os.path.join(self.d, "pe.json")
        self.pe121(out)
        bp = self._file("build.prop", b"ro.system.build.version.sdk=33\nro.system.build.date.utc=1700000000\n")
        delta_url = f"{DL}/jkm-lx2-pe13/ExperienceUpdate-jkm-lx2-pe13-delta.zip"
        inc = self._file("incremental.json", json.dumps({
            "from_system_build_date_utc": 1668678761, "from_sha256": "a" * 64, "from_size": 100,
            "to_system_build_date_utc": 1700000000, "to_sha256": "b" * 64, "to_size": 200,
            "delta_url": delta_url, "delta_size": 12345, "delta_sha256": "c" * 64,
        }).encode())
        self.pe13(out, "--base-manifest", out, "--build-prop", bp, "--incremental-json", inc)
        m = json.load(open(out))
        self.assertEqual(mpm.validate(m), [])
        b13 = next(b for b in m["channels"]["beta"] if b["sdk"] == 33)
        self.assertEqual(b13["incremental"], {
            "from_system_build_date_utc": 1668678761, "url": delta_url, "size": 12345, "sha256": "c" * 64,
        })
        # No --incremental-json -> no field (first build / no delta).
        self.pe13(out)
        self.assertNotIn("incremental", json.load(open(out))["channels"]["beta"][0])
        # A non-delta URL (wrong suffix) is refused.
        bad = self._file("bad.json", json.dumps({
            "from_system_build_date_utc": 1668678761, "delta_url": f"{DL}/x/foo.zip",
            "delta_size": 1, "delta_sha256": "c" * 64,
        }).encode())
        self.assertIn("-delta.zip", self.pe13(out, "--incremental-json", bad, ok=False).stderr)
        # A delta whose to_system_build_date_utc isn't this build's system date is refused.
        mism = self._file("mism.json", json.dumps({
            "from_system_build_date_utc": 1668678761, "to_system_build_date_utc": 1699999999,
            "delta_url": delta_url, "delta_size": 1, "delta_sha256": "c" * 64,
        }).encode())
        self.assertIn("to_system_build_date_utc", self.pe13(out, "--build-prop", bp, "--incremental-json", mism, ok=False).stderr)


class CheckPeManifest(unittest.TestCase):
    def manifest(self):
        with open(SEED) as f:
            return json.load(f)

    def test_seed_is_valid(self):
        m = self.manifest()
        self.assertEqual(mpm.validate(m), [])
        for b in m["channels"]["stable"] + m["channels"]["beta"]:
            self.assertIs(b["boot_tested"], False)
            self.assertIn("PixelPropsUtils", b["changelog"])
            self.assertIn(b["sdk"], b["requires"]["from_sdk"])
            # The personal 12.1 zip erases the phone by itself (its extra_flash says what to do
            # only if it stops), so the updater shows no second Factory data reset step.
            self.assertIs(b["self_erasing"], True)
        self.assertEqual(list(m["channels"]), ["stable", "beta"])
        r = subprocess.run([sys.executable, "-I", CHECK, SEED, "--expect-build-number", "EXP2.1.0.202612111755.pe"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_validation_rules(self):
        cases = [
            (lambda m: m.update(schema_version=1), "schema_version"),
            (lambda m: m.update(device="chagalllte"), "device"),
            (lambda m: m["channels"]["beta"][0].update(url="http://x/a.zip"), "HTTPS"),
            (lambda m: m["channels"]["beta"][0].update(url="https://x/a.img.xz"), ".zip"),
            (lambda m: m["channels"]["beta"][0].update(sha256="abc"), "sha256"),
            (lambda m: m["channels"]["beta"][0].update(data="maybe"), "data"),
            (lambda m: m["channels"]["beta"][0].update(requires={"from_sdk": []}), "from_sdk"),
            (lambda m: m["channels"]["beta"][0].update(sdk=33), "does not go with"),
            (lambda m: m["channels"]["beta"][0].update(requires={"from_sdk": [28, 30]}), "own sdk 32"),
            (lambda m: m["channels"]["beta"][0]["requires"].update(experience_ui="no"), "experience_ui"),
            (lambda m: m["channels"]["beta"][0].update(self_erasing="yes"), "self_erasing"),
            (lambda m: m["channels"]["beta"][0].update(data="keep", self_erasing=True), "self_erasing needs"),
            (lambda m: m["channels"]["beta"][0].update(size=0), "size"),
            (lambda m: m["channels"]["beta"][0].update(boot_tested="no"), "boot_tested"),
            (lambda m: m["channels"]["beta"].append(dict(m["channels"]["beta"][0])), "twice"),
            (lambda m: m["channels"].update(nightly=[]), "nightly"),
        ]
        for mutate, needle in cases:
            m = self.manifest()
            mutate(m)
            errs = cpm.check(m)
            self.assertTrue(any(needle in e for e in errs), f"{needle}: {errs}")

    def test_expect_and_release(self):
        m = self.manifest()
        self.assertEqual(cpm.check(m, "EXP2.1.0.202612111755.pe", ["beta"]), [])
        self.assertTrue(cpm.check(m, "PE13.1", ["beta"]))
        b = m["channels"]["beta"][0]
        asset = {"name": "ExperienceUpdate-jkm-lx2-pe12.1-personal.zip", "size": b["size"],
                 "digest": "sha256:" + b["sha256"], "browser_download_url": b["url"]}
        rel = {"tag_name": "jkm-lx2-personal-pe12.1", "assets": [asset]}
        self.assertEqual(cpm.check(m, b["build_number"], ["beta"], rel), [])
        self.assertTrue(any("size mismatch" in e for e in cpm.check(m, b["build_number"], ["beta"], dict(rel, assets=[dict(asset, size=1)]))))
        self.assertTrue(any("sha256 mismatch" in e for e in cpm.check(m, b["build_number"], ["beta"], dict(rel, assets=[dict(asset, digest="sha256:" + "0" * 64)]))))
        self.assertTrue(any("not an asset" in e for e in cpm.check(m, b["build_number"], ["beta"], dict(rel, assets=[]))))

    def test_release_workflows_start_from_the_live_manifest_or_the_seed(self):
        """Fails if neither the live manifest nor the seed can be the base of a publish."""
        base = open(os.path.join(REPO, "scripts", "ci", "pe-manifest-base.sh")).read()
        self.assertIn('seed="ota/$name"', base)
        self.assertIn("grep -q 'HTTP 404'", base)               # only a confirmed 404 means "no live file"
        self.assertIn("refusing to start $name from scratch", base)
        self.assertIn('m.pop("note", None)', base)
        self.assertIn("--release-json", base)                   # the seed's zips still match their releases
        self.assertTrue(os.path.isfile(SEED))
        self.assertIn("note", self.manifest())
        for wf in ("jkm-lx2-personal-pe13.yml", "jkm-lx2-personal-pixelos14.yml"):
            w = open(os.path.join(REPO, ".github", "workflows", wf)).read()
            code = "\n".join(l for l in w.splitlines() if not l.lstrip().startswith("#"))
            self.assertIn('bash scripts/ci/pe-manifest-base.sh "$OTA_MANIFEST" live', code, wf)
            self.assertIn('base=(--base-manifest "live/$OTA_MANIFEST")', code, wf)
            self.assertNotIn("base=()", code, wf)
            self.assertNotIn("gh release view ota", code, wf)  # the masked-error check is gone
            self.assertIn("live = json.load(open(live_p))", code, wf)
            self.assertIn("--not-from-experience-ui", code, wf)

    def test_base_script_on_a_stubbed_gh(self):
        """pe-manifest-base.sh: a 404 of the ota release -> the seed (without its note); any other
        error -> failure, never an empty manifest."""
        seed = self.manifest()
        b = seed["channels"]["stable"][0]
        release = {"tag_name": "jkm-lx2-personal-pe12.1", "assets": [
            {"name": b["url"].rsplit("/", 1)[1], "size": b["size"], "digest": "sha256:" + b["sha256"],
             "browser_download_url": b["url"]}]}
        with tempfile.TemporaryDirectory() as d:
            stub = os.path.join(d, "bin")
            os.makedirs(stub)
            rel = os.path.join(d, "release.json")
            for code, asset_size, want_rc in (("404", b["size"], 0), ("502", b["size"], 1), ("404", 1, 1)):
                with open(rel, "w") as f:
                    json.dump(dict(release, assets=[dict(release["assets"][0], size=asset_size)]), f)
                with open(os.path.join(stub, "gh"), "w") as f:
                    f.write(f"""#!/bin/sh
case "$*" in
  *releases/tags/ota*) echo "gh: error (HTTP {code})" >&2; exit 1 ;;
  *releases/tags/jkm-lx2-personal-pe12.1*) cat '{rel}' ;;
  *) echo "unexpected gh $*" >&2; exit 1 ;;
esac
""")
                os.chmod(os.path.join(stub, "gh"), 0o755)
                out = os.path.join(d, f"live-{code}-{asset_size}")
                env = dict(os.environ, PATH=stub + os.pathsep + os.environ["PATH"],
                           GITHUB_REPOSITORY="tahmidgaming700/Experience-Ui-Apps")
                r = subprocess.run(["bash", os.path.join(REPO, "scripts", "ci", "pe-manifest-base.sh"),
                                    "pixel-experience-jkm-lx2.json", out], cwd=REPO, env=env, capture_output=True, text=True)
                self.assertEqual(r.returncode, want_rc, r.stdout + r.stderr)
                path = os.path.join(out, "pixel-experience-jkm-lx2.json")
                if code == "404" and want_rc == 0:
                    m = json.load(open(path))
                    self.assertEqual(m, {k: v for k, v in seed.items() if k != "note"})
                    self.assertIn("base: the seed", r.stdout)
                elif code == "502":
                    self.assertFalse(os.path.exists(path))
                    self.assertIn("refusing to start", r.stdout)
                else:
                    self.assertIn("size mismatch", r.stdout)   # the seed's zip no longer matches its release

    def test_publish_ota_picks_the_checker(self):
        s = open(os.path.join(REPO, "scripts", "ci", "publish-ota.sh")).read()
        self.assertIn('[[ "$name" == pixel-experience-*.json ]] && checker=scripts/rom/check-pe-manifest.py', s)
        self.assertIn('python3 -I "$checker"', s)


class UpdaterRelease(unittest.TestCase):
    def test_workflow(self):
        w = open(WORKFLOW).read()
        self.assertIn("workflow_dispatch", w)
        self.assertRegex(w, r"default: experience-updater-1\.8\.4")
        self.assertIn('VERSION: "1.8.4"', w)
        self.assertIn(":updater:testDebugUnitTest", w)
        self.assertIn(":updater:assembleRelease", w)
        self.assertIn("ExperienceUpdater-1.8.4.apk", w)
        self.assertIn("SHA256SUMS", w)
        self.assertIn("docs/releases/experience-updater-1.8.4.md", w)
        self.assertNotIn("experience-updater-1.0", w)
        self.assertNotIn("experience-updater-1.1", w)
        self.assertNotIn("experience-updater-1.2", w)
        self.assertNotIn("experience-updater-1.3", w)
        self.assertNotIn("experience-updater-1.4", w)
        self.assertNotIn("experience-updater-1.5", w)
        self.assertNotIn("experience-updater-1.6", w)
        self.assertNotIn("experience-updater-1.7", w)
        self.assertNotIn("experience-updater-1.8.2", w)
        self.assertNotIn("experience-updater-1.8.3", w)
        # The workflow's VERSION is the APK's versionName (checked again with aapt2 on the APK).
        g = open(os.path.join(REPO, "apps", "experience-suite", "updater", "build.gradle.kts")).read()
        version = re.search(r'^  VERSION: "([^"]+)"$', w, re.M).group(1)
        self.assertIn(f'versionName = "{version}"', g)
        self.assertIn("versionCode = 13", g)
        self.assertTrue(os.path.exists(os.path.join(REPO, "docs", "releases", f"experience-updater-{version}.md")))
        # Publishing only by hand, always a pre-release, never "latest".
        self.assertRegex(w, r"if: \$\{\{ github.event_name == 'workflow_dispatch' && inputs.publish \}\}")
        self.assertIn("release-notes.md out true false", w)
        # Signing: the stable key from repository secrets; without them a one-off key that the
        # release notes announce (with its certificate) - never a key stored in the repository.
        self.assertIn("secrets.EXPERIENCE_UPDATER_KEYSTORE_B64", w)
        self.assertIn("mode=one-off", w)
        self.assertIn("uninstall Experience Updater first", w)
        self.assertIn('rm -f out/aligned.apk "$ks"', w)
        self.assertNotRegex(w, r"(?i)\.(jks|p12|keystore)\b.*(git add|upload)")
        self.assertIn("apksigner", w)

    def test_release_notes(self):
        d = open(DOC).read()
        self.assertIn("ExperienceUpdater-1.1.apk", d)
        # 1.0 was signed with a one-off key: it must be uninstalled first, whatever key signs 1.1.
        self.assertIn("Uninstall EarthOS Updater 1.0 before installing 1.1", d)
        # The notes never claim a key for 1.1: the workflow appends "Signing of this build".
        self.assertNotIn("1.0 and 1.1 are each signed with a one-off key", d)
        self.assertIn("Signing of this build", d)
        # 1.1 accepts a phone that reports only the Kirin 710, with a warning about other Kirin 710 phones,
        # labelled as the JKM-LX2 (kirin710 is the code name of the Bangladeshi / global variant).
        self.assertIn("Huawei Y9 2019 (JKM-LX2, Kirin 710)", d)
        self.assertNotIn("model not reported", d)
        self.assertIn("The device tree names another model", d)
        for phone in ("Honor 8X", "P30 lite", "Mate 20 lite", "nova 3i"):
            self.assertIn(phone, d)
        self.assertIn("microSD", d)
        # 1.0's notes stay as history.
        self.assertIn("ExperienceUpdater-1.0.apk", open(DOC_1_0).read())
        self.assertIn("PixelPropsUtils", d)
        self.assertIn("not been tested on a phone", d)
        self.assertIn("pixel-experience-jkm-lx2.json", d)
        self.assertIn("one-off key", d)
        self.assertIn("EXPERIENCE_UPDATER_KEYSTORE_B64", d)
        self.assertNotRegex(d, r"(?i)boot.tested: *true")

    def test_updater_is_not_a_rom_app(self):
        # Phone ROM images never ship the updater (it is a standalone app there); only Experience
        # Desktop OS preinstalls it (desktop-os/apps.txt, tests/desktopos/test_updater_desktop.py).
        s = open(os.path.join(REPO, "apps", "experience-suite", "settings.gradle.kts")).read()
        rom_apps = re.search(r"val experienceApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertNotIn('"updater"', rom_apps)
        self.assertNotIn('"desktopkit"', rom_apps)
        standalone = re.search(r"val experienceStandaloneApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertIn('"updater"', standalone)
        manifest = open(os.path.join(REPO, "apps", "experience-suite", "updater", "src", "main", "AndroidManifest.xml")).read()
        for perm in ("WRITE_SECURE_SETTINGS", "REBOOT", "RECOVERY", "MANAGE_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE"):
            self.assertNotIn(perm, manifest)

    def test_release_notes_1_2(self):
        d = open(DOC_1_2).read()
        self.assertIn("ExperienceUpdater-1.2.apk", d)
        self.assertIn("versionCode 3", d)
        self.assertIn("Uninstall EarthOS Updater 1.1 (or 1.0) before installing 1.2", d)
        self.assertIn("Signing of this build", d)
        # The Desktop OS mode, and that a phone is unaffected.
        self.assertIn("ro.experience.desktop.version", d)
        self.assertIn("On a phone nothing changes", d)
        self.assertIn("ExperienceUpdater-1.1.apk", open(DOC).read())  # 1.1's notes stay as history

    def test_release_notes_1_3(self):
        d = open(DOC_1_3).read()
        self.assertIn("ExperienceUpdater-1.3.apk", d)
        self.assertIn("versionCode 4", d)
        self.assertIn("Uninstall EarthOS Updater 1.2 (or earlier) before installing 1.3", d)
        self.assertIn("Signing of this build", d)
        # The new HarmonyOS-style screen uses no third-party OS logo/wordmark.
        self.assertIn("third-party operating-system logo or wordmark", d)
        # Developer-issued, offline beta enrollment; email only sent by the user's choice.
        self.assertIn("tahmidgaming700@gmail.com", d)
        self.assertIn("there is no server", d)
        self.assertIn("ID is never displayed in the app", d)
        # Staged upgrade: first PE 13 security patch.
        self.assertIn("first Pixel Experience 13 security patch", d)
        self.assertNotRegex(d, r"(?i)boot.tested: *true")
        self.assertIn("ExperienceUpdater-1.2.apk", open(DOC_1_2).read())  # 1.2's notes stay as history

    def test_release_notes_1_4(self):
        d = open(DOC_1_4).read()
        self.assertIn("ExperienceUpdater-1.4.apk", d)
        self.assertIn("versionCode 5", d)
        self.assertIn("Uninstall EarthOS Updater 1.3 (or earlier) before installing 1.4", d)
        self.assertIn("Signing of this build", d)
        # The admin gate is honestly described as a client-side convenience, not a security boundary.
        self.assertIn("Admin access", d)
        self.assertRegex(d, r"AD-XXXX-XXXX-XXXX")
        self.assertIn("not a security boundary", d)
        self.assertIn("device gate is", d)  # bypass described
        # 1.3's features are kept and still carry their honest notes.
        self.assertIn("third-party operating-system logo or wordmark", d)
        self.assertIn("first Pixel Experience 13 security patch", d)
        self.assertNotRegex(d, r"(?i)boot.tested: *true")
        self.assertIn("ExperienceUpdater-1.3.apk", open(DOC_1_3).read())  # 1.3's notes stay as history

    def test_release_notes_1_5(self):
        d = open(DOC_1_5).read()
        self.assertIn("ExperienceUpdater-1.5.apk", d)
        self.assertIn("versionCode 6", d)
        self.assertIn("Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.5", d)
        self.assertIn("Signing of this build", d)
        # The redesign uses no third-party OS logo/wordmark.
        self.assertIn("third-party operating-system logo or wordmark", d)
        # Altura OTA: both editions, honestly a guided flash that replaces Android.
        self.assertIn("Phosh", d)
        self.assertIn("Plasma Mobile", d)
        self.assertIn("guided install, not a silent over-the-air update", d)
        # Local update + reboot to recovery, and that reboot uses root not a system permission.
        self.assertIn("Local update", d)
        self.assertIn("Reboot to recovery", d)
        self.assertNotIn("WRITE_SECURE_SETTINGS", d)
        # All-paths root detection, incl. temporary root in /data/local/tmp.
        self.assertIn("/data/local/tmp", d)
        self.assertNotRegex(d, r"(?i)boot.tested: *true")
        self.assertIn("ExperienceUpdater-1.4.apk", open(DOC_1_4).read())  # 1.4's notes stay as history


if __name__ == "__main__":
    unittest.main()
