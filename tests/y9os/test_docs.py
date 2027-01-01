"""Required content of the Altura OS Mobile (Y9) docs and release notes (design 5.7, 7.1-7.4).

    python3 -m unittest discover -s tests/y9os -p 'test_docs.py' -v
"""
import os
import re
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DOCS = os.path.join(REPO, "docs", "y9-os")
sys.dont_write_bytecode = True

with open(os.path.join(REPO, "mobile", "y9-os", "VERSION")) as _f:
    VERSION = _f.read().strip()
NOTES = os.path.join(REPO, "docs", "releases", f"altura-os-y9-{VERSION}.md")

DOC_FILES = ["README.md", "INSTALL.md", "SWITCH.md", "REMOVE.md", "REPORTING.md", "ARCHITECTURE.md",
             "REPORT-TEMPLATE.txt"]
KNOWN_KERNELS = {
    "stock": "67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7",
    "iceows-pm": "9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb",
    "iceows": "06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238",
    "altura-1.0": "3dca29b2d7c08d68c70c5943b52afd80613dec4fd09c598128f55188e1924a56",
}
# every InternetRecovery-jkm-lx2.img published under the tag jkm-lx2-internet-recovery
# (size in bytes, sha256), from the publish jobs of .github/workflows/jkm-lx2-internet-recovery.yml
INTERNET_RECOVERY = [
    (24168448, "d3dba9e9cd88e27e360dd8b2f8560976c36722a79b305fa9fdab54e72e500647"),
    (24172544, "f719868ab63a08103b3c8f74a2500758eb27519003660df7f74b6ef5c4df2551"),
    (24393728, "07b7c660f3d72003383c77b148e226ab6c542c299afd4418d86fedab415040ad"),
    (24399872, "4c83d6348983b3da95a9da76f3fc840f9c4e66bfe2c92d28b63630f0f6cb43e6"),
    (24408064, "89342ac79736bc846eeb524b6a99f52b203b440e40a91787afacd691446342f9"),
    (24436736, "c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2"),
]
NEVER_TOUCH_LIST = ["xloader", "fastboot", "dts", "dto", "oeminfo", "nvme", "modemnvm", "modem",
                    "secure_storage", "vbmeta", "system", "vendor", "odm", "product", "cust", "cache",
                    "recovery_ramdisk", "recovery_vendor", "erecovery_", "userdata"]
STOCK_ERECOVERY = ("If a stock eRecovery screen appears, choose nothing. Hold Power to turn the "
                   "phone off, then hold Volume Down and plug in USB for fastboot.")
CLAIM9 = ("Linux mounts the data partition read-write at each Altura boot, so filesystem metadata "
          "is written.")
CLAIMS = [  # design 7.1, written exactly (claims 5-8 are generated into BOOT_TEST_RESULT)
    "Built by GitHub Actions from pinned inputs: kernel source Iceows/android_kernel_huawei_kirin710-9 "
    "@ 259fed3e43b6edada452e43cf008da7c86160277, AOSP GCC 4.9 @ "
    "a9b70fc1b59747d1334677e539b2ef4c752a59a1, Debian snapshot 20261222T000000Z (startup code), and "
    "Droidian's rolling package snapshot 101.20261023 (system; a Debian-based snapshot with "
    "base-files 13.8 and glibc 2.43), verified with key F5E431F127AFEA50AB6C37037AC7CFDDA43098E0.",
    "The kernel image header uses the same load addresses as the stock JKM-LX2 kernel.",
    "Do not resize the partition.",
    "Halium's kernel config checker passes except the listed options; each one has a reason",
    "SELinux is switched off by the startup code when Altura OS Mobile starts. Altura OS Mobile 1.1 "
    "has no mandatory access control. The kernel is not meant to run Android.",
    "The installer writes only the kernel partition, files in /data/altura and backup files on the "
    "microSD card (Download/ExperienceUpdates/: kernel backups, and home.img when you remove Altura "
    "OS; the PC script also puts a temporary copy of the zips in "
    "Download/ExperienceUpdates/altura-pc and deletes it afterwards), and backs up the "
    "whole kernel partition first (checked by static checks and sandbox tests, not on a phone). It "
    "never formats or wipes anything. Android's own files are not opened. Linux mounts the data "
    "partition read-write at each Altura boot, so filesystem metadata is written.",
    "Removal and switching steps are documented; they are untested on a phone.",
]
ASSETS = [
    "AlturaOS-Mobile-Y9-1.1-install.zip", "AlturaOS-Mobile-Y9-1.1-rootfs-part1..N.zip",
    "AlturaOS-Mobile-Y9-1.1-to-android.zip", "AlturaOS-Mobile-Y9-1.1-to-altura.zip",
    "AlturaOS-Mobile-Y9-1.1-remove.zip", "AlturaOS-Mobile-Y9-1.1-kernel.img", "altura-y9-pc.sh",
    "AlturaOS-Mobile-Y9-1.1-initramfs.cpio", "config-4.9.148-altura-os", "kernel-build.json",
    "halium-check.txt", "rootfs-packages.txt", "build-info.json", "qemu-results.json",
    "qemu-altura-phone.png", "qemu-phosh.png", "qemu-logs.zip", "altura-y9-os-1.1-changes.tar.gz",
    "android_kernel_huawei_kirin710-9-259fed3e", "initramfs-sources.tar", "rootfs-sources-partK.tar",
    "SOURCES.txt", "SHA256SUMS",
]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def flat(text):
    """Whitespace and markdown emphasis normalised, for sentence checks across line breaks."""
    text = re.sub(r"[*`]", "", text)
    text = text.replace("> ", " ")
    return re.sub(r"\s+", " ", text)


class DocFiles(unittest.TestCase):
    def test_all_present(self):
        for name in DOC_FILES:
            self.assertTrue(os.path.isfile(os.path.join(DOCS, name)), name)
        self.assertTrue(os.path.isfile(NOTES))

    def test_every_page_says_not_tested(self):
        for name in ("README.md", "INSTALL.md", "SWITCH.md", "REMOVE.md", "ARCHITECTURE.md"):
            self.assertIn("Not tested on any phone", read(os.path.join(DOCS, name)), name)

    def test_readme_links_every_page(self):
        text = read(os.path.join(DOCS, "README.md"))
        for name in DOC_FILES:
            if name != "README.md":
                self.assertIn(f"({name})", text, name)


class Install(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(os.path.join(DOCS, "INSTALL.md"))
        cls.flat = flat(cls.text)

    def test_step0_facts(self):
        self.assertIn("altura-y9-pc.sh facts", self.text)
        self.assertRegex(self.flat, r"stock.*Internet Recovery is not required")
        self.assertRegex(self.flat, r"pending wipe in misc.*stop")

    def test_internet_recovery_optional(self):
        # Internet Recovery is no longer required: the install works from the normal Harmony
        # Recovery, and the page must say so instead of demanding Internet Recovery / an
        # erecovery_ramdisk flash.
        self.assertIn("Internet Recovery (optional)", self.text)
        self.assertIn("Internet Recovery is not required", self.flat)
        self.assertIn("install from the normal Harmony Recovery", self.flat)
        self.assertIn("jkm-lx2-internet-recovery", self.text)  # still named as the optional route
        self.assertNotIn("Internet Recovery first", self.text)
        self.assertNotIn("fastboot flash erecovery_ramdisk", self.text)
        self.assertNotRegex(self.flat, r"installer.{0,40}refuses unless")

    def test_kernel_backup_to_pc_mandatory(self):
        self.assertRegex(self.flat, r"(?i)mandatory[^.]*: copy the kernel backup to your PC")
        self.assertIn("25,165,824", self.text)

    def test_known_good_kernels(self):
        for kind, sha in KNOWN_KERNELS.items():
            self.assertIn(sha, self.text, kind)
            self.assertIn(kind, self.text)

    def test_battery_and_sha256(self):
        self.assertIn("50 %", self.text)
        self.assertIn("sha256sum -c SHA256SUMS", self.text)

    def test_never_touch_list(self):
        never = self.text[self.text.index("## Never do this"):]
        never = never[:never.index("\n## ", 5)]
        for name in NEVER_TOUCH_LIST:
            self.assertIn(name, never)
        self.assertIn("fastboot erase", never)
        self.assertIn("Never repartition or resize `kernel`", never)
        self.assertIn("25,165,824", never)

    def test_stock_erecovery_warning(self):
        self.assertIn(STOCK_ERECOVERY, self.flat)

    def test_recognise_kernel(self):
        self.assertRegex(self.flat, r"uname -r.*4\.9\.148-altura-os")

    def test_go_back(self):
        for s in ("/data/altura/to-android.zip", "RESTORE.txt", "fastboot flash kernel",
                  "Internet Recovery", "Restart into Android"):
            self.assertIn(s, self.text)

    def test_claim9_wording(self):
        self.assertIn(CLAIM9, self.flat)

    def test_password_and_telnet(self):
        self.assertRegex(self.flat, r"(?i)initial password")
        self.assertIn("config/initial-password", self.text)
        self.assertRegex(self.flat, r"unauthenticated root telnet shell on the USB network only")

    def test_pending_wipe(self):
        self.assertIn("## A pending recovery wipe", self.text)
        self.assertIn("clear-bcb --yes", self.text)
        self.assertIn("Never enter recovery while a wipe is pending", self.text)
        self.assertIn("--wipe_data", self.text)

    def test_staged_plan(self):
        staged = self.text[self.text.index("## Staged first use"):]
        for s in ("Facts", "Kernel-only test, no install, userdata untouched", "microSD",
                  "fastboot flash kernel AlturaOS-Mobile-Y9-1.1-kernel.img", "rescue mode",
                  "172.16.42.1", "<sd>/altura/logs/boot-0001/", "15 minutes", "reboot bootloader",
                  "Full install with the zip", "Rename" if "Rename" in staged else "rename",
                  "logs written → USB ssh → screen output → touch", "Switch to Android and back",
                  "Remove"):
            self.assertIn(s, staged, s)
        # step 1 uses the SD card before anything touches userdata
        self.assertLess(staged.index("microSD"), staged.index("Full install"))


class OtherPages(unittest.TestCase):
    def test_switch(self):
        text = flat(read(os.path.join(DOCS, "SWITCH.md")))
        for s in ("bootctl android", "to-android.zip", "to-altura.zip", "fastboot flash kernel",
                  "25,165,824", "unknown kernel in the partition"):
            self.assertIn(s, text)
        self.assertIn(STOCK_ERECOVERY, text)

    def test_remove(self):
        text = flat(read(os.path.join(DOCS, "REMOVE.md")))
        for s in ("never wipes", "keeps your kernel backups", "refuses and removes nothing",
                  "home.img", "backup/", "kernels/android.img"):
            self.assertIn(s, text)

    def test_reporting(self):
        text = read(os.path.join(DOCS, "REPORTING.md"))
        for s in ("REPORT-TEMPLATE.txt", "Redact", "facts", "altura-y9-pc.sh logs", "pstore",
                  "console-ramoops", "IMEI", "serial"):
            self.assertIn(s, text)
        tmpl = read(os.path.join(DOCS, "REPORT-TEMPLATE.txt"))
        self.assertIn("Step reached", tmpl)
        self.assertIn("Redact", tmpl)

    def test_architecture(self):
        text = read(os.path.join(DOCS, "ARCHITECTURE.md"))
        for d in range(1, 11):
            self.assertIn(f"### D{d}.", text)
        for s in range(1, 10):
            self.assertIn(f"### 4.{s} ", text)
        self.assertNotRegex(text, r"(?i)scratch|research-[a-z]+\.md|critic-")


class SafetyReviewWording(unittest.TestCase):
    """Doc statements that the safety review found wrong or over-claimed."""

    def pages(self):
        names = ["INSTALL.md", "SWITCH.md", "REMOVE.md", "ARCHITECTURE.md"]
        out = {n: read(os.path.join(DOCS, n)) for n in names}
        out["release notes"] = read(NOTES)
        out["RESTORE.txt"] = read(os.path.join(REPO, "mobile", "y9-os", "installer", "RESTORE.txt"))
        out["README-remove.txt"] = read(os.path.join(REPO, "mobile", "y9-os", "installer",
                                                     "README-remove.txt"))
        return out

    def test_no_settings_entry_for_restart_into_android(self):
        # only the power menu loads boot targets (flyouts.PowerMenu); no Settings page has it
        for name, text in self.pages().items():
            self.assertNotRegex(flat(text), r"Settings or (the )?power menu", name)

    def test_pc_zip_commands_name_the_folder(self):
        usage = read(os.path.join(REPO, "mobile", "y9-os", "pc", "altura-y9-pc.sh"))
        for cmd in ("to-android", "to-altura", "remove"):
            self.assertIn(f"altura-y9-pc.sh {cmd} <dir>", usage)
        for name, text in self.pages().items():
            for m in re.finditer(r"bash altura-y9-pc\.sh (install|to-android|to-altura|remove)\b([^`\n]*)", text):
                self.assertRegex(m.group(2), r"^ <", f"{name}: {m.group(0)}")

    def test_boot_failure_thresholds(self):
        store = read(os.path.join(REPO, "mobile", "y9-os", "initramfs", "lib", "store.sh"))
        self.assertIn('if [ "$BOOT_COUNT" -ge 4 ]; then\n\t\tBOOT_MODE=rescue', store)
        self.assertIn('elif [ "$BOOT_COUNT" -ge 2 ]; then\n\t\tBOOT_MODE=safe', store)
        text = flat(read(os.path.join(DOCS, "INSTALL.md")))
        self.assertIn("After one failed boot the next boot is a safe boot", text)
        self.assertIn("after three failed boots in a row the phone goes to rescue mode", text)
        self.assertIn("/data/altura/state/boot-count", text)
        self.assertNotIn("fails twice in a row", text)

    def test_twrp_on_altura_kernel_not_stated_as_fact(self):
        for name, text in self.pages().items():
            f = flat(text)
            self.assertNotIn("TWRP works with the Altura OS kernel", f, name)
            self.assertNotIn("TWRP still works", f, name)
            self.assertNotIn("TWRP keeps working", f, name)
        self.assertIn("nobody has tried it on a phone", flat(self.pages()["RESTORE.txt"]))

    def test_remove_readme_matches_the_code(self):
        self.assertNotIn("Backups of other kernels are always kept",
                         flat(self.pages()["README-remove.txt"]))
        ub = read(os.path.join(REPO, "mobile", "y9-os", "installer", "update-binary"))
        self.assertIn("kernel-altura-os-*) ;;", ub)  # Altura OS kernel backups go with the kit
        self.assertIn("with the backups of the Altura OS kernel", flat(self.pages()["README-remove.txt"]))


class ReleaseNotes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(NOTES)
        cls.flat = flat(cls.text)

    def test_single_placeholder(self):
        lines = [l.strip() for l in self.text.splitlines()]
        self.assertEqual(lines.count("> BOOT_TEST_RESULT"), 1)
        self.assertEqual(sum("BOOT_TEST_RESULT" in l for l in lines), 1)

    def test_title(self):
        first = self.text.splitlines()[0]
        self.assertEqual(first, f"# Altura OS Mobile for Huawei Y9 2019 {VERSION} "
                                "(experimental, not tested on a phone)")

    def test_claims_exact(self):
        for c in CLAIMS:
            self.assertIn(c, self.flat, c[:60])

    def test_asset_table(self):
        for a in ASSETS:
            self.assertIn(a, self.text, a)
        nr = flat(self.text[self.text.index("Not released"):])
        for a in ("plan-B recovery_ramdisk image", "tests-modules.cpio", "Image-4.9-qemu"):
            self.assertIn(a, nr[:300])

    def test_no_dfe_zip_described(self):
        """1.0 has no disable-encryption zip; the notes say so, why, and warn about Format Data."""
        self.assertNotIn("scripts/y9-dfe/build.sh", self.text)
        sect = flat(self.text[self.text.index("## Android's data encryption stays on"):])[:2200]
        self.assertIn("This release has no zip that turns off Android's data encryption", sect)
        self.assertIn("use the microSD card", sect)
        self.assertIn("docs/y9-dfe/README.md", sect)
        self.assertIn("Format Data in TWRP, which erases everything on the phone's internal storage", sect)
        self.assertIn("back up first", sect)
        self.assertIn("never tested on a phone", sect)
        nr = flat(self.text[self.text.index("Not released"):])[:400]
        self.assertIn("turns off Android's data encryption", nr)

    def test_must_not_claims(self):
        low = self.flat.lower()
        for bad in ("your data is safe", "daily driver", "daily-driver", "stable release",
                    "selinux enforcing", "play integrity", "certified", "endorsed by",
                    "debian 13 based", "based on debian 13", "desktop parity", "boots on the",
                    "works on the", "was booted on", "has been booted"):
            self.assertNotIn(bad, low, bad)
        # every "tested on ... phone" is negated
        for m in re.finditer(r"tested on (a|any|the|your) (phone|y9)", low):
            before = low[max(0, m.start() - 12):m.start()]
            self.assertRegex(before, r"(not|un|never|nobody)\s*$|not $", low[m.start() - 30:m.end()])
        self.assertIn("uses packages from Droidian's repository", self.flat)
        self.assertIn("not a barrier against a determined attacker", self.flat)

    def test_no_hardware_claimed(self):
        sect = flat(self.text[self.text.index("## What is not known"):])[:600]
        for hw in ("display", "touch", "GPU", "Wi-Fi", "Bluetooth", "audio", "calls", "SMS",
                   "camera", "GPS", "fingerprint", "sensors", "charging", "suspend"):
            self.assertIn(hw, sect)


class TopReadme(unittest.TestCase):
    def test_section(self):
        text = read(os.path.join(REPO, "README.md"))
        i = text.index("## Altura OS Mobile for Huawei Y9 2019")
        sect = text[i:text.index("\n## ", i + 5)]
        self.assertIn(f"releases/tag/altura-os-y9-{VERSION}", sect)
        self.assertIn("Not tested on any phone", sect)
        self.assertIn("docs/y9-os/INSTALL.md", sect)
        self.assertEqual(text.count("## Altura OS Mobile for Huawei Y9 2019"), 1)


if __name__ == "__main__":
    unittest.main()
