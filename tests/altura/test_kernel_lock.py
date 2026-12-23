"""Offline checks for the Altura OS kernel inputs (altura/kernel, scripts/altura/kernel).

  python3 -m unittest discover -s tests/altura -p 'test_kernel*.py' -v

Checks the kernel.lock format and pins, that the config fragments ask for every
option the rest of the system depends on, that the in-repo Debian base config
matches its pinned sha256, that check-config.py accepts/rejects configs
correctly, and that the shell scripts pass "bash -n" and shellcheck.
No network access and no kernel build. shellcheck is skipped when not installed
unless ALTURA_STRICT=1 (CI), which turns the skip into a failure.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
KDIR = os.path.join(REPO, "altura", "kernel")
LOCK = os.path.join(KDIR, "kernel.lock")
FRAG_DIR = os.path.join(KDIR, "config")
SCRIPTS = os.path.join(REPO, "scripts", "altura", "kernel")
BUILD_SH = os.path.join(SCRIPTS, "build.sh")
SMOKE_SH = os.path.join(SCRIPTS, "smoke-test.sh")
CHECK_PY = os.path.join(SCRIPTS, "check-config.py")
STRICT = os.environ.get("ALTURA_STRICT") == "1"

REQUIRED_KEYS = [
    "version", "url", "sha256", "debian_config_source",
    "series", "moniker", "released", "sha256sums_url", "sha256sums_signer",
    "tar_sign_url", "tar_signer", "localversion", "pkgversion",
    "debian_config_url", "debian_config_deb_sha256", "debian_config_member",
    "debian_config_file", "debian_config_sha256", "base_dropped_allowlist",
]

# Options other components rely on (integration contract), value as it must
# appear in the final .config; None = must not be enabled.
REQUIRED_OPTIONS = {
    "CONFIG_ANDROID_BINDER_IPC": "y",
    "CONFIG_ANDROID_BINDERFS": "y",
    "CONFIG_ANDROID_BINDER_DEVICES": '""',
    "CONFIG_ACPI_BGRT": "y",
    "CONFIG_DMI": "y",
    "CONFIG_DMIID": "y",
    "CONFIG_DMI_SYSFS": "y",
    "CONFIG_EFI": "y",
    "CONFIG_EFI_STUB": "y",
    "CONFIG_SYSFB_SIMPLEFB": "y",
    "CONFIG_DRM": "y",
    "CONFIG_DRM_SIMPLEDRM": "y",
    "CONFIG_FB_EFI": "y",
    "CONFIG_DRM_I915": "m",
    "CONFIG_DRM_AMDGPU": "m",
    "CONFIG_DRM_NOUVEAU": "m",
    "CONFIG_DRM_VIRTIO_GPU": "m",
    "CONFIG_SQUASHFS": "y",
    "CONFIG_OVERLAY_FS": "y",
    "CONFIG_LOCALVERSION": '"-altura"',
    "CONFIG_DEBUG_INFO_NONE": "y",
    "CONFIG_DEBUG_INFO": None,
    "CONFIG_DEBUG_INFO_BTF": None,
    "CONFIG_MODULE_SIG_FORCE": None,
    "CONFIG_SYSTEM_TRUSTED_KEYS": '""',
    "CONFIG_IWLWIFI": "m",
    "CONFIG_E1000E": "m",
    "CONFIG_BLK_DEV_NVME": "m",
    "CONFIG_SATA_AHCI": "m",
    "CONFIG_USB_XHCI_HCD": "m",
    # lost once with a 6.12 base config (review finding); pinned since
    "CONFIG_HYPERV": "y",
    "CONFIG_HYPERV_STORAGE": "m",
    "CONFIG_HYPERV_NET": "m",
    "CONFIG_DRM_HYPERV": "m",
    "CONFIG_NETFILTER_XTABLES_LEGACY": "y",
    "CONFIG_IWLMLD": "m",
    "CONFIG_INTEL_THC_HID": "m",
    "CONFIG_NTSYNC": "m",
    "CONFIG_X86_X32_ABI": None,
}

SET_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")
UNSET_RE = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")


def read_lock():
    data = {}
    with open(LOCK, encoding="utf-8") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise AssertionError(f"kernel.lock line {number} is not key=value: {line!r}")
            key, value = line.split("=", 1)
            if key in data:
                raise AssertionError(f"kernel.lock key {key} appears twice")
            data[key] = value
    return data


def fragments():
    return sorted(
        os.path.join(FRAG_DIR, name) for name in os.listdir(FRAG_DIR) if name.endswith(".fragment")
    )


def parse_fragment(path):
    result = {}
    with open(path, encoding="utf-8") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\n")
            match = SET_RE.match(line)
            if match:
                symbol, value = match.groups()
            else:
                match = UNSET_RE.match(line)
                if match:
                    symbol, value = match.group(1), None
                elif line.strip() == "" or line.startswith("#"):
                    continue
                else:
                    raise AssertionError(f"{path}:{number}: not a Kconfig line: {line!r}")
            if symbol in result:
                raise AssertionError(f"{path}:{number}: {symbol} repeated")
            result[symbol] = value
    return result


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class KernelLockTest(unittest.TestCase):
    def setUp(self):
        self.lock = read_lock()

    def test_required_keys(self):
        for key in REQUIRED_KEYS:
            self.assertIn(key, self.lock, f"kernel.lock lacks {key}")
            self.assertTrue(self.lock[key], f"kernel.lock {key} is empty")
            self.assertNotIn(" ", self.lock[key], f"kernel.lock {key} contains a space")

    def test_version_and_url(self):
        version = self.lock["version"]
        self.assertRegex(version, r"^6\.18\.\d+$")
        self.assertTrue(version.startswith(self.lock["series"] + "."))
        self.assertEqual(self.lock["moniker"], "longterm")
        self.assertRegex(self.lock["released"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(
            self.lock["url"], f"https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-{version}.tar.xz"
        )
        self.assertEqual(
            self.lock["tar_sign_url"], f"https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-{version}.tar.sign"
        )
        self.assertEqual(self.lock["sha256sums_url"], "https://cdn.kernel.org/pub/linux/kernel/v6.x/sha256sums.asc")
        self.assertEqual(self.lock["localversion"], "-altura")
        self.assertRegex(self.lock["pkgversion"], r"^" + re.escape(version) + r"-altura\d+$")

    def test_hashes_and_fingerprints(self):
        for key in ("sha256", "debian_config_deb_sha256", "debian_config_sha256"):
            self.assertRegex(self.lock[key], r"^[0-9a-f]{64}$", key)
        for key in ("sha256sums_signer", "tar_signer"):
            self.assertRegex(self.lock[key], r"^[0-9A-F]{40}$", key)

    def test_debian_config_source(self):
        lock = self.lock
        match = re.match(r"^linux-image-(\S+)-amd64(-unsigned)?=(\S+)$", lock["debian_config_source"])
        self.assertIsNotNone(match, "debian_config_source must be <package>=<version>")
        abi, _unsigned, debver = match.groups()
        self.assertIn("+deb13", abi, "base config must come from a Debian 13 (trixie) kernel")
        self.assertTrue(abi.startswith(self.lock["series"] + "."), "base config must be Debian's config for the same series")
        url = lock["debian_config_url"]
        self.assertTrue(
            url.startswith("https://snapshot.debian.org/archive/") or url.startswith("https://deb.debian.org/"), url
        )
        self.assertTrue(url.replace("%2B", "+").endswith(f"_{debver}_amd64.deb"), url)
        self.assertEqual(lock["debian_config_member"], f"./boot/config-{abi}-amd64")
        self.assertEqual(lock["debian_config_file"], f"altura/kernel/base/config-{abi}-amd64")

    def test_base_config_matches_pin(self):
        path = os.path.join(REPO, self.lock["debian_config_file"])
        self.assertTrue(os.path.isfile(path), path)
        self.assertEqual(sha256_file(path), self.lock["debian_config_sha256"])


class AllowListTest(unittest.TestCase):
    def test_allowlist_is_well_formed_and_needed(self):
        path = os.path.join(REPO, read_lock()["base_dropped_allowlist"])
        self.assertTrue(path.startswith(FRAG_DIR + os.sep) and not path.endswith(".fragment"), path)
        base = {}
        with open(os.path.join(REPO, read_lock()["debian_config_file"]), encoding="utf-8") as handle:
            for raw in handle:
                match = SET_RE.match(raw.rstrip("\n"))
                if match:
                    base[match.group(1)] = match.group(2)
        frag = {}
        for fragment in fragments():
            frag.update(parse_fragment(fragment))
        with open(path, encoding="utf-8") as handle:
            for number, raw in enumerate(handle, 1):
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                symbol, sep, reason = line.partition("#")
                symbol = symbol.strip()
                self.assertTrue(sep and reason.strip(), f"line {number}: a reason is required")
                self.assertRegex(symbol, r"^CONFIG_[A-Z0-9_]+\*?$")
                self.assertNotIn(symbol, frag, f"{symbol} is set by a fragment; no allow-list line needed")
                if symbol.endswith("*"):
                    continue
                # every exact entry must name an option the base config really enables
                self.assertIn(base.get(symbol), ("y", "m"), f"line {number}: {symbol} is not enabled in the base")


class FragmentTest(unittest.TestCase):
    def setUp(self):
        self.paths = fragments()
        self.merged = {}
        for path in self.paths:
            for symbol, value in parse_fragment(path).items():
                self.assertNotIn(symbol, self.merged, f"{symbol} set in two fragments")
                self.merged[symbol] = value

    def test_has_fragments(self):
        self.assertIn(os.path.join(FRAG_DIR, "altura.fragment"), self.paths)

    def test_required_options(self):
        for symbol, value in REQUIRED_OPTIONS.items():
            self.assertIn(symbol, self.merged, f"no fragment sets {symbol}")
            self.assertEqual(self.merged[symbol], value, symbol)

    def test_no_module_signing_key_from_debian(self):
        # Debian's certs are not in the pristine tree; a reference to them breaks the build.
        for path in self.paths:
            with open(path, encoding="utf-8") as handle:
                self.assertNotIn("debian/certs", handle.read())


class CheckConfigTest(unittest.TestCase):
    def run_check(self, config_text, fragment_text):
        with tempfile.TemporaryDirectory() as tmp:
            config = os.path.join(tmp, ".config")
            fragment = os.path.join(tmp, "x.fragment")
            with open(config, "w", encoding="utf-8") as handle:
                handle.write(config_text)
            with open(fragment, "w", encoding="utf-8") as handle:
                handle.write(fragment_text)
            return subprocess.run(
                [sys.executable, "-I", CHECK_PY, config, fragment], capture_output=True, text=True
            )

    def test_accepts_matching_config(self):
        result = self.run_check(
            "CONFIG_A=y\nCONFIG_B=\"x\"\n# CONFIG_C is not set\n",
            "CONFIG_A=y\nCONFIG_B=\"x\"\n# CONFIG_C is not set\n# CONFIG_D is not set\n",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_module_instead_of_builtin(self):
        result = self.run_check("CONFIG_A=m\n", "CONFIG_A=y\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_A", result.stderr)

    def test_rejects_missing_and_enabled(self):
        result = self.run_check("CONFIG_C=y\n", "CONFIG_A=y\n# CONFIG_C is not set\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("2 required option", result.stderr)

    def run_coverage(self, base_text, config_text, allow_text, fragment_text=""):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, text in (("base", base_text), (".config", config_text), ("allow", allow_text),
                               ("x.fragment", fragment_text)):
                paths.append(os.path.join(tmp, name))
                with open(paths[-1], "w", encoding="utf-8") as handle:
                    handle.write(text)
            base, config, allow, fragment = paths
            return subprocess.run([sys.executable, "-I", CHECK_PY, "--base-coverage", config, base, allow, fragment],
                                  capture_output=True, text=True)

    def test_base_coverage_catches_silently_dropped_options(self):
        base = "CONFIG_HYPERV=m\nCONFIG_E1000E=m\nCONFIG_A=y\n# CONFIG_B is not set\nCONFIG_NAME=\"x\"\n"
        # what happened with the 6.12 base: HYPERV became a bool, olddefconfig dropped it
        result = self.run_coverage(base, "CONFIG_E1000E=y\nCONFIG_A=y\n", "")
        self.assertEqual(result.returncode, 1)
        self.assertIn("LOST CONFIG_HYPERV=m", result.stderr)
        self.assertNotIn("CONFIG_E1000E", result.stderr)  # m -> y is still enabled
        self.assertNotIn("CONFIG_B", result.stderr)
        # allow-listed with a reason, or set explicitly by a fragment: accepted
        result = self.run_coverage(base, "CONFIG_E1000E=m\nCONFIG_A=y\n", "CONFIG_HYPERV # reason\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_coverage(base, "CONFIG_E1000E=m\n", "CONFIG_HY* # prefix\n", "# CONFIG_A is not set\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        # an allow-list line without a reason is a usage error
        result = self.run_coverage(base, "CONFIG_E1000E=m\nCONFIG_A=y\n", "CONFIG_HYPERV\n")
        self.assertEqual(result.returncode, 2)

    def test_real_fragments_parse(self):
        # Every fragment line must be understood by the checker (same regexes).
        for path in fragments():
            self.assertTrue(parse_fragment(path))


class ScriptTest(unittest.TestCase):
    SCRIPTS = (BUILD_SH, SMOKE_SH)

    def test_executable(self):
        for path in self.SCRIPTS + (CHECK_PY,):
            self.assertTrue(os.access(path, os.X_OK), f"{path} is not executable")

    def test_bash_syntax(self):
        for path in self.SCRIPTS:
            result = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_shellcheck(self):
        if shutil.which("shellcheck") is None:
            if STRICT:
                self.fail("shellcheck is not installed")
            self.skipTest("shellcheck not installed")
        result = subprocess.run(["shellcheck", *self.SCRIPTS], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_build_sh_reads_existing_lock_keys(self):
        with open(BUILD_SH, encoding="utf-8") as handle:
            text = handle.read()
        lock = read_lock()
        for key in re.findall(r"lock_get ([a-z0-9_]+)", text):
            self.assertIn(key, lock, f"build.sh reads {key}, which kernel.lock lacks")
        self.assertIn("bindeb-pkg", text)
        self.assertIn("check-config.py", text)
        self.assertIn("--base-coverage", text)
        self.assertIn("ALTURA_KERNEL_CONFIG_ONLY", text)
        self.assertIn("ALTURA_KERNEL_CACHE", text)

    def test_usage_error_without_outdir(self):
        result = subprocess.run(["bash", BUILD_SH], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage", result.stderr)


if __name__ == "__main__":
    unittest.main()
