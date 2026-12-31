"""Tests for mobile/y9-kernel/flash-erecovery.sh safety checks."""
import os
import subprocess
import tempfile
import textwrap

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

SCRIPT = os.path.join(
    os.path.dirname(__file__), os.pardir, os.pardir,
    "mobile", "y9-kernel", "flash-erecovery.sh",
)
SCRIPT = os.path.normpath(SCRIPT)


def test_script_exists():
    assert os.path.isfile(SCRIPT)


def test_shellcheck():
    r = subprocess.run(
        ["shellcheck", "-s", "bash", "-S", "warning", SCRIPT],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.skipif(os.getuid() == 0, reason="cannot test root-guard while running as root")
def test_requires_root():
    """Running as non-root must fail with a clear message."""
    r = subprocess.run(
        ["bash", SCRIPT, "/dev/null"],
        capture_output=True, text=True,
        env={**os.environ, "PATH": os.environ["PATH"]},
    )
    assert r.returncode != 0
    assert "root" in r.stderr.lower() or "root" in r.stdout.lower()


def test_root_guard_exists_in_script():
    """Script must check for uid 0."""
    with open(SCRIPT) as f:
        text = f.read()
    assert "id -u" in text
    assert "root" in text.lower()


def test_requires_image_arg():
    """Running with no arguments must print usage."""
    r = subprocess.run(
        ["bash", SCRIPT],
        capture_output=True, text=True,
    )
    assert r.returncode != 0
    assert "usage" in r.stderr.lower() or "Usage" in r.stderr


def test_rejects_missing_image():
    r = subprocess.run(
        ["bash", SCRIPT, "/nonexistent/image.img"],
        capture_output=True, text=True,
    )
    assert r.returncode != 0
    assert "not found" in r.stderr.lower()


def test_no_banned_partitions_in_script():
    """Script must only touch erecovery_ramdisk, never xloader/vbmeta/etc."""
    with open(SCRIPT) as f:
        text = f.read()
    banned = [
        "xloader", "fastboot", "dts", "dto", "oeminfo",
        "nvme", "modemnvm", "vbmeta",
    ]
    for name in banned:
        hits = [
            line for line in text.splitlines()
            if name in line.lower() and not line.lstrip().startswith("#")
        ]
        assert not hits, f"Script references banned partition '{name}': {hits}"


def test_script_targets_erecovery_ramdisk_only():
    with open(SCRIPT) as f:
        text = f.read()
    assert 'PARTITION_NAME="erecovery_ramdisk"' in text


def test_backup_before_flash():
    """Script must back up the partition before writing (unless --no-backup)."""
    with open(SCRIPT) as f:
        text = f.read()
    assert "BACKUP" in text
    assert "--no-backup" in text
    lines = text.splitlines()
    backup_line = next(
        (i for i, l in enumerate(lines)
         if "dd if=" in l and "BLOCK_DEV" in l and "BACKUP" in l),
        None,
    )
    flash_line = next(
        (i for i, l in enumerate(lines)
         if "dd if=" in l and "IMAGE" in l and "BLOCK_DEV" in l),
        None,
    )
    assert backup_line is not None, "No backup dd command found"
    assert flash_line is not None, "No flash dd command found"
    assert backup_line < flash_line, "Backup must come before flash"


def test_verify_after_flash():
    """Script must read back and verify sha256 after dd."""
    with open(SCRIPT) as f:
        text = f.read()
    assert "VERIFY" in text or "verify" in text.lower()
    assert "sha256sum" in text
    assert "VERIFY FAILED" in text


def test_size_guard():
    """Script must refuse if image is larger than partition."""
    with open(SCRIPT) as f:
        text = f.read()
    assert "LARGER" in text or "larger" in text


def test_battery_check():
    with open(SCRIPT) as f:
        text = f.read()
    assert "battery" in text.lower()
    assert "30" in text
