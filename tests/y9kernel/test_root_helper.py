"""Tests for mobile/y9-root-helper safety checks."""
import os
import subprocess

try:
    import pytest
except ModuleNotFoundError:  # CI runs tests/y9kernel under `unittest discover` without pytest.
    # These are plain pytest classes that unittest does not collect, so a no-op decorator
    # shim is enough for the module to import; real coverage runs under pytest.
    class _NoopMark:
        def __getattr__(self, _name):
            def _factory(*_a, **_k):
                def _wrap(obj):
                    return obj
                return _wrap
            return _factory

    class _PytestShim:
        mark = _NoopMark()

        @staticmethod
        def fixture(*_a, **_k):
            if len(_a) == 1 and callable(_a[0]) and not _k:
                return _a[0]
            def _wrap(fn):
                return fn
            return _wrap

        @staticmethod
        def param(*values, **_k):
            return values[0] if len(values) == 1 else values

    pytest = _PytestShim()

ROOT_HELPER = os.path.normpath(os.path.join(
    os.path.dirname(__file__), os.pardir, os.pardir,
    "mobile", "y9-root-helper",
))
SRC = os.path.join(ROOT_HELPER, "src")
BIN = os.path.join(ROOT_HELPER, "bin")


def test_directory_exists():
    assert os.path.isdir(ROOT_HELPER)
    assert os.path.isdir(SRC)


def test_binaries_exist():
    for name in ("binder_uaf", "dirtycow", "ptrace_race"):
        path = os.path.join(BIN, name)
        assert os.path.isfile(path), f"Missing binary: {name}"


def test_binaries_are_aarch64():
    for name in ("binder_uaf", "dirtycow", "ptrace_race"):
        path = os.path.join(BIN, name)
        r = subprocess.run(["file", path], capture_output=True, text=True)
        assert "aarch64" in r.stdout.lower(), f"{name} is not aarch64"
        assert "statically linked" in r.stdout.lower(), f"{name} is not static"


def test_scripts_exist():
    for name in ("probe.sh", "run-all.sh", "payload.sh", "build.sh"):
        path = os.path.join(ROOT_HELPER, name)
        assert os.path.isfile(path), f"Missing script: {name}"


def test_no_banned_partitions_in_payload():
    with open(os.path.join(ROOT_HELPER, "payload.sh")) as f:
        text = f.read()
    banned = ["xloader", "fastboot", "dts", "dto", "oeminfo", "nvme",
              "modemnvm", "vbmeta"]
    for name in banned:
        hits = [l for l in text.splitlines()
                if name in l.lower() and not l.lstrip().startswith("#")]
        assert not hits, f"payload.sh references banned partition '{name}'"


def test_payload_targets_erecovery_only():
    with open(os.path.join(ROOT_HELPER, "payload.sh")) as f:
        text = f.read()
    assert "erecovery_ramdisk" in text


def test_payload_backs_up_before_flash():
    with open(os.path.join(ROOT_HELPER, "payload.sh")) as f:
        lines = text = f.readlines()
    backup_line = next(
        (i for i, l in enumerate(lines)
         if "dd if=" in l and "PART" in l and "BACKUP" in l.upper()), None)
    flash_line = next(
        (i for i, l in enumerate(lines)
         if "dd if=" in l and "IMAGE" in l and "PART" in l), None)
    assert backup_line is not None, "No backup dd"
    assert flash_line is not None, "No flash dd"
    assert backup_line < flash_line, "Backup must precede flash"


def test_no_banned_partitions_in_exploits():
    banned = ["xloader", "fastboot", "dts", "dto", "oeminfo", "nvme",
              "modemnvm", "vbmeta"]
    for src_name in os.listdir(SRC):
        if not src_name.endswith(".c"):
            continue
        with open(os.path.join(SRC, src_name)) as f:
            text = f.read()
        for name in banned:
            hits = [l for l in text.splitlines()
                    if name in l.lower()
                    and not l.lstrip().startswith("//")
                    and not l.lstrip().startswith("*")]
            assert not hits, f"{src_name} references banned partition '{name}'"


def test_probe_is_read_only():
    """probe.sh must never write to block devices or modify partitions."""
    with open(os.path.join(ROOT_HELPER, "probe.sh")) as f:
        text = f.read()
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if "of=/dev/null" not in stripped:
            assert "dd if=" not in stripped or "of=/dev" not in stripped, \
                f"probe.sh writes to a device: {line}"
        assert "mkfs" not in stripped, f"probe.sh formats: {line}"


def test_readme_exists():
    path = os.path.join(ROOT_HELPER, "README.txt")
    assert os.path.isfile(path)
    with open(path) as f:
        text = f.read()
    assert "NOT TESTED ON A PHONE" in text
