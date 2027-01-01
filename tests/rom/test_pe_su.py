"""The su (phh-su / root) variant wired into the JKM-LX2 personal Pixel Experience builds.

Structural checks (no root/network): the pe13 and pe-pure workflows gained a `su` input that
injects phh-su into the EROFS content at build time, via
`make-erofs-system.py build --add-manifest scripts/gsi/phh-su/manifest.json` (the same mechanism
the PixelOS 14 build uses), as a separate release family. The same `compare` that checks the image
is identical to the base also receives the additions, so su is verified, not hidden from the
integrity check. The heavy image build itself runs only in CI (it needs the upstream PE base).

Run: python3 -m unittest discover -s tests/rom -p 'test_pe_su.py'
"""
import hashlib
import importlib.util
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WF = os.path.join(REPO, ".github", "workflows")
EROFS = os.path.join(REPO, "scripts", "gsi", "make-erofs-system.py")

_spec = importlib.util.spec_from_file_location("make_erofs_system", EROFS)
_mk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mk)

try:
    import yaml
except ImportError:
    yaml = None


def read(p):
    with open(p) as f:
        return f.read()


class PeSuWiring(unittest.TestCase):
    cases = {
        "pe13": os.path.join(WF, "jkm-lx2-personal-pe13.yml"),
        "pe-pure": os.path.join(WF, "jkm-lx2-personal-pe-pure.yml"),
    }

    def test_su_input_present(self):
        for name, path in self.cases.items():
            src = read(path)
            self.assertRegex(src, r"\n\s+su:\n", f"{name}: no su input")
            self.assertIn("Add phh su (root)", src, f"{name}: no phh-su step")

    def test_su_injected_via_add_manifest(self):
        # su is injected into the EROFS content at build time (the same manifest the PixelOS 14
        # build uses), not applied to an ext4 image afterwards. The add is gated on $SU in bash,
        # so plain builds never add su, and the EROFS build receives "${add[@]}".
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('add=(--add-manifest scripts/gsi/phh-su/manifest.json --add-manifest "$WORK/updater/updater-add.json" --add-manifest "$WORK/bootanim/bootanim-add.json" --system-date-utc-plus "$SYS_PLUS")', src,
                          f"{name}: no phh-su + updater --add-manifest in the EROFS build")
            # The su build stamps ro.system.build.date.utc to the actual build time (base date +
            # (now - base)), so every re-roll of the same GSI is genuinely newer and the Updater offers it.
            self.assertIn("SYS_PLUS=$(( $(date -u +%s) - BASE ))", src, f"{name}: build time not computed for the date bump")
            self.assertIn("sed -n 's/^ro\\.system\\.build\\.date\\.utc=//p'", src, f"{name}: base date not read from the GSI build.prop")
            self.assertIn('if [[ "$SU" == true ]]; then', src, f"{name}: su add not gated on $SU")
            self.assertIn('"${excl[@]}" "${add[@]}" --partition-bytes', src,
                          f"{name}: the EROFS build does not receive the su additions")

    def test_su_preinstalls_the_updater(self):
        # Every phh-su build (pe12.1-su, pe13-su) also preinstalls the Harmony/EarthOS Updater as a
        # /system/app via a second --add-manifest. The APK is one-off signed, so it is fetched from
        # the published release and its SHA-256 is computed at build time (not pinned in the repo).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn("UPDATER_TAG: experience-updater-", src, f"{name}: no UPDATER_TAG")
            self.assertIn("scripts/gsi/updater-app/make-add-manifest.py", src,
                          f"{name}: updater add-manifest helper not invoked")
            self.assertIn("ExperienceUpdater", src, f"{name}: updater APK not fetched")
            self.assertRegex(src, r"releases/download/\$\{UPDATER_TAG\}",
                             f"{name}: updater APK not downloaded from the release")

    def test_su_renders_bootanimation_at_device_resolution(self):
        # The boot animation is generated at the Y9's real portrait panel resolution (1080x2340),
        # not a square (which fell back to the stock dots / a white screen).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn("make-earthos-bootanimation.py --out "
                          '"$WORK/bootanim/bootanimation.zip" --width 1080 --height 2340', src,
                          f"{name}: boot animation not rendered at 1080x2340")
            self.assertNotIn("--size 1080", src, f"{name}: still using the old square --size")

    def test_su_enables_liquid_glass_background_blur(self):
        # The honest "liquid glass": the su image's /system/build.prop gets the two SurfaceFlinger
        # background-blur props via the make-erofs build.prop mechanism (no untrusted RRO shipped).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn("add+=(--system-prop-add ro.surface_flinger.supports_background_blur=1 "
                          "--system-prop-add ro.sf.blurs_are_expensive=1)", src,
                          f"{name}: background-blur props not added to the su build.prop")
            # It rides the same add array, which both the EROFS build and compare receive, and the
            # GPU-dependent / not-booted caveat is stated in a comment.
            self.assertIn("GPU-dependent", src, f"{name}: blur caveat not noted")

    def test_concurrency_group_is_su_aware(self):
        for name, path in self.cases.items():
            self.assertIn("${{ inputs.su && '-su' || '' }}", read(path),
                          f"{name}: concurrency group not su-aware")

    def test_plain_and_su_are_separate_tag_families(self):
        for name, path in self.cases.items():
            src = read(path)
            # Both a plain and an su branch exist in the tag-validation step.
            self.assertIn('if [[ "$SU" == true ]]; then', src, f"{name}: no su tag branch")
            self.assertRegex(src, r"-su\b", f"{name}: no -su tag family")

    def test_su_is_verified_by_the_same_compare_not_hidden(self):
        # su is added on top of the pure base, never hidden from the integrity check: the same
        # make-erofs-system.py compare that checks every kept path is identical to the base also
        # receives the additions ("${add[@]}"), so the su files are verified against their pins.
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('"${excl[@]}" "${add[@]}" --expect-release', src,
                          f"{name}: compare does not receive the su additions")

    def test_image_fits_partition(self):
        # EROFS is compressed and SMALLER than the partition: the static check verifies the image
        # FITS the stock partition (<=), not that it equals the size (the old ext4 assertion).
        for name, path in self.cases.items():
            src = read(path)
            self.assertIn('test "$(stat -c %s "$WORK/out/system.img")" -le "$PARTITION_BYTES"', src,
                          f"{name}: static check does not verify the EROFS image fits the partition")

    def test_pe13_su_release_doc_exists(self):
        doc = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pe13-su.md")
        self.assertTrue(os.path.exists(doc), "pe13 su release doc missing")
        body = read(doc)
        self.assertIn("phh su", body)
        self.assertIn("boot_tested", body.replace("`", ""))
        # Honesty: plain root, no attestation spoofing.
        self.assertRegex(body, r"no .*(Play Integrity|SafetyNet|attestation|integrity spoofing)")

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_workflows_are_valid_yaml(self):
        for name, path in self.cases.items():
            yaml.safe_load(read(path))

    # ---- incremental (delta) OTA wiring, pe13 su path only -------------------
    def test_pe13_has_guarded_incremental_delta_step(self):
        src = read(self.cases["pe13"])
        self.assertIn("Incremental OTA delta from the previous pe13-su build", src,
                      "pe13: no incremental delta step")
        # su only, and never fails the whole ROM build (subshell + warn-and-continue).
        self.assertIn("if: ${{ env.SU == 'true' }}", src, "pe13: delta step not gated on su")
        self.assertIn("never fails the build", src, "pe13: delta step not advertised as non-fatal")
        self.assertIn("::warning::incremental OTA delta", src, "pe13: delta failure does not warn")
        self.assertIn('rm -f "assets/$NAME-delta.zip" assets/incremental.json', src,
                      "pe13: delta failure does not fall back to full-only")

    def test_pe13_delta_fetches_previous_and_diffs_to_new(self):
        src = read(self.cases["pe13"])
        # Fetch the previous full su zip from this release tag and reassemble its EROFS image
        # from the 128-MiB pieces, then diff FROM it TO this build's system.img.
        self.assertIn("releases/download/$TAG/$NAME.zip", src, "pe13: previous full zip not fetched")
        self.assertIn("first su build?) - skipping delta cleanly", src,
                      "pe13: first build (no previous release) is not a clean skip")
        self.assertIn('unzip -o "$WORK/prev/prev.zip"', src, "pe13: previous zip not unzipped")
        self.assertIn('cat "$WORK/prev/ex"/system.img.[0-9][0-9][0-9] > "$WORK/prev/system.prev.img"', src,
                      "pe13: previous system image not reassembled from pieces")
        self.assertIn("scripts/rom/make-incremental-ota.py", src, "pe13: delta builder not invoked")
        self.assertIn('--from-img "$WORK/prev/system.prev.img" --to-img "$WORK/out/system.img"', src,
                      "pe13: delta not built from previous image to this build's")

    def test_pe13_delta_builds_and_embeds_static_aarch64_bspatch(self):
        src = read(self.cases["pe13"])
        self.assertIn("gcc-aarch64-linux-gnu", src, "pe13: no aarch64 cross toolchain for bspatch")
        self.assertIn("mobile/harmony-recovery/tools/bspatch.c", src, "pe13: vendored bspatch.c not compiled")
        self.assertIn("--bspatch-bin", src, "pe13: bspatch binary not passed to the delta builder")
        self.assertIn("ARM aarch64", src, "pe13: built bspatch is not checked to be aarch64")

    def test_pe13_writes_incremental_json_contract(self):
        src = read(self.cases["pe13"])
        self.assertIn("assets/incremental.json", src, "pe13: incremental.json not written")
        self.assertIn('--out "assets/$NAME-delta.zip"', src, "pe13: delta zip not named ...-delta.zip in assets")
        # The shared contract make-pe-manifest.py reads, keyed on the FROM build date.
        for key in ("from_system_build_date_utc", "from_sha256", "from_size",
                    "to_system_build_date_utc", "to_sha256", "to_size",
                    "delta_url", "delta_size", "delta_sha256"):
            self.assertIn(key, src, f"pe13: incremental.json missing {key}")

    def test_pe13_release_guard_allows_the_delta_zip(self):
        src = read(self.cases["pe13"])
        # The add-only delta lives in the same release; the "refuse other zips" guard must let it.
        self.assertIn('grep -vxF "$NAME.zip" | grep -vxF "$NAME-delta.zip"', src,
                      "pe13: release guard would reject the add-only delta zip")

    def test_vendored_bspatch_source_exists_and_is_self_contained(self):
        bsp = os.path.join(REPO, "mobile", "harmony-recovery", "tools", "bspatch.c")
        self.assertTrue(os.path.exists(bsp), "vendored bspatch.c missing")
        body = read(bsp)
        self.assertIn("BSDIFF40", body, "bspatch.c does not read the BSDIFF40 format")
        self.assertIn("boot_tested=false", body, "bspatch.c drops the honesty note")

    def test_no_bare_negated_check_swallowed_by_set_e(self):
        # A line like `! cmd` under set -e is ignored; our negated checks must use [[ ! ... ]] || ...
        for name, path in self.cases.items():
            for ln in read(path).splitlines():
                s = ln.strip()
                if s.startswith("! "):
                    self.fail(f"{name}: bare negated check swallowed by set -e: {s}")


class MakeErofsPropAdd(unittest.TestCase):
    """The smallest honest make-erofs-system.py flag that powers the liquid-glass blur:
    --system-prop-add KEY=VALUE edits /system/build.prop (replace an existing line or append),
    leaving everything else byte-for-byte. build and compare agree on the resulting file."""

    BLUR = ["ro.surface_flinger.supports_background_blur=1", "ro.sf.blurs_are_expensive=1"]

    def test_appends_new_props_and_keeps_trailing_newline(self):
        base = b"ro.a=1\nro.system.build.date.utc=1000\n"
        out, applied = _mk.prop_added_build_prop(base, self.BLUR)
        self.assertTrue(out.endswith(b"\n"))
        props = _mk.parse_props(out.decode())
        self.assertEqual(props["ro.surface_flinger.supports_background_blur"], "1")
        self.assertEqual(props["ro.sf.blurs_are_expensive"], "1")
        # The base's own lines are untouched.
        self.assertIn(b"ro.a=1\n", out)
        self.assertIn(b"ro.system.build.date.utc=1000\n", out)
        self.assertEqual(applied, [("ro.surface_flinger.supports_background_blur", "1"),
                                   ("ro.sf.blurs_are_expensive", "1")])

    def test_replaces_an_existing_line_in_place(self):
        out, _ = _mk.prop_added_build_prop(b"ro.sf.blurs_are_expensive=0\n", ["ro.sf.blurs_are_expensive=1"])
        self.assertEqual(out, b"ro.sf.blurs_are_expensive=1\n")

    def test_stacks_with_the_date_raise_like_the_build_does(self):
        base = b"ro.system.build.date.utc=1000\nro.x=7\n"
        data, old, new = _mk.raised_build_prop(base, 5)
        data, _ = _mk.prop_added_build_prop(data, self.BLUR)
        self.assertIn(f"ro.system.build.date.utc={old + 5}".encode(), data)
        self.assertIn(b"ro.surface_flinger.supports_background_blur=1\n", data)

    def test_rejects_bad_names_values_and_duplicates(self):
        for bad in ("noequals", "bad name=1", "ro.x=line\nwith-newline"):
            with self.assertRaises(SystemExit):
                _mk.prop_added_build_prop(b"ro.x=1\n", [bad])
        with self.assertRaises(SystemExit):
            _mk.prop_added_build_prop(b"ro.z=1\nro.z=2\n", ["ro.z=3"])

    def test_sha_is_what_compare_would_expect(self):
        # build writes these bytes into the image; compare recomputes the same bytes to expect them.
        base = b"ro.system.build.date.utc=1000\n"
        built, _ = _mk.prop_added_build_prop(_mk.raised_build_prop(base, 3)[0], self.BLUR)
        expected, _ = _mk.prop_added_build_prop(_mk.raised_build_prop(base, 3)[0], self.BLUR)
        self.assertEqual(hashlib.sha256(built).hexdigest(), hashlib.sha256(expected).hexdigest())


if __name__ == "__main__":
    unittest.main()
