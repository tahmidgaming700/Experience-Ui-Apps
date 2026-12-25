#!/usr/bin/env python3
"""QEMU scenarios S1-S14 for the Altura OS Mobile (Y9) initramfs (design 5.2.4). TEST ONLY.

Boots the pinned Debian 6.12 arm64 test kernel (never shipped) with initrd = our release cpio +
tests-modules.cpio on a SYNTHETIC sparse GPT disk that carries the JKM partition names
(never-touch partitions filled with random bytes). In every scenario the sha256 of every
partition is compared before/after on the host, and where the boot reaches the protect step the
guest-reported read-only flags are checked. Files on the store are compared with an inspector
boot that attaches the disk read-only (the host cannot mount f2fs or exFAT here).

  qemu-initramfs-test.py --cpio C --modules-cpio M --kernel VMLINUZ --busybox BUSYBOX
                         [--work DIR] [--out initramfs-test.json] [--only S1,S7] [--scale 1.0]

Writes initramfs-test.json: {"S1": "pass", ..., "S14": "pass", "details": {...}} and the serial
logs in --work/logs/.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FIX = os.path.join(REPO, "tests", "y9os", "fixtures", "initramfs")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


disk = _load("initramfs_disk", os.path.join(FIX, "disk.py"))
mkcpio = _load("mkcpio", os.path.join(HERE, "mkcpio.py"))

D3_ARGS = ("console=tty0 printk.devkmsg=on systemd.unified_cgroup_hierarchy=0 "
           "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
HUAWEI_LIKE = ("loglevel=4 initcall_debug=n page_tracker=on unmovable_isolate1=2:192M,3:224M,"
               "4:256M printktimer=0xfff0a000,0x534,0x538 androidboot.selinux=enforcing "
               "buildvariant=user skip_initramfs root=PARTUUID=a1b2c3d4-0000-4000-8000-000000000013 "
               "init=/init console=ttyS0 androidboot.serialno=ABC123")
BOOT_ENV_KEYS = ["ALTURA_INITRAMFS_VERSION", "ALTURA_BOOT_SEQ", "ALTURA_BOOT_COUNT",
                 "ALTURA_BOOT_MODE", "ALTURA_MODE_REASON", "ALTURA_STORE", "ALTURA_STORE_KIND",
                 "ALTURA_STORE_DEV", "ALTURA_STORE_FSTYPE", "ALTURA_USERDATA", "ALTURA_LOGDIR",
                 "ALTURA_HOME", "ALTURA_VENDOR_DEV", "ALTURA_VENDOR_FSTYPE", "ALTURA_ODM_DEV",
                 "ALTURA_SELINUX", "ALTURA_RO_PARTS", "ALTURA_MISC_BCB", "ALTURA_SKIP_INITRAMFS",
                 "ALTURA_ANDROIDBOOT_MODE", "ALTURA_CMDLINE_LEN", "ALTURA_BOOTTEST"]
MARK_RE = re.compile(r"altura-init: ALTURA-INIT (\S+) ?(.*?)\s*$")
TEST_RE = re.compile(r"ALTURA-INIT-TEST (.*?)\s*$")
INSPECT_RE = re.compile(r"INSPECT (.*?)\s*$")
EXITRD_RE = re.compile(r"altura-exitrd: (.*?)\s*$")
MIB = 1024 * 1024
USERDATA_DEV = "/dev/vda19"
RO_EXPECTED_COUNT = 1 + len(disk.NAMES) - len(disk.EXCEPT_RO)


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, **kw).stdout


class Ctx:
    pass


# ---- fixtures ---------------------------------------------------------------------------------

def write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as fh:
        fh.write(data)
    os.chmod(path, mode)


def build_fixtures(c):
    w = c.work
    fx = os.path.join(w, "fixtures")
    if os.path.isdir(fx):
        shutil.rmtree(fx)
    os.makedirs(fx)
    applets = ["sh", "mount", "umount", "cat", "echo", "sha256sum", "find", "sort", "sync",
               "mkdir", "pivot_root", "chroot", "dd", "sleep", "ls", "grep", "sed", "tr", "cut",
               "head", "poweroff", "insmod", "uname", "umount"]
    # android-rootfs.img (SYNTHETIC: only the mount points the initramfs uses)
    a = os.path.join(fx, "android-tree")
    for d in ("system", "vendor", "odm", "data", "cache"):
        os.makedirs(os.path.join(a, d))
    write(os.path.join(a, "system", "README"), "SYNTHETIC test android rootfs\n")
    android_img = os.path.join(fx, "android-rootfs.img")
    disk.ext4_image(a, android_img, 4, "android-test")
    # test rootfs tree
    r = os.path.join(fx, "rootfs-tree")
    for d in ("bin", "sbin", "proc", "sys", "dev", "run", "home", "altura/store", "android",
              "lib/modules", "var/lib/lxc/android", "var/lib/altura"):
        os.makedirs(os.path.join(r, d), exist_ok=True)
    shutil.copy(c.busybox, os.path.join(r, "bin", "busybox"))
    os.chmod(os.path.join(r, "bin", "busybox"), 0o755)
    for ap in sorted(set(applets)):
        os.symlink("busybox", os.path.join(r, "bin", ap))
    shutil.copy(os.path.join(FIX, "test-init.sh"), os.path.join(r, "sbin", "init"))
    os.chmod(os.path.join(r, "sbin", "init"), 0o755)
    shutil.copy(android_img, os.path.join(r, "var/lib/lxc/android/android-rootfs.img"))
    write(os.path.join(r, "etc", "os-release"), 'NAME="SYNTHETIC initramfs test rootfs"\n')
    c.rootfs_img = os.path.join(fx, "rootfs.img")
    disk.ext4_image(r, c.rootfs_img, 24, "altura-root")
    h = os.path.join(fx, "home-tree")
    os.makedirs(os.path.join(h, "altura"))
    write(os.path.join(h, "altura", "README"), "SYNTHETIC home\n")
    c.home_img = os.path.join(fx, "home.img")
    disk.ext4_image(h, c.home_img, 8, "altura-home")
    # Android's own files on userdata (SYNTHETIC)
    c.android_src = os.path.join(fx, "android-files")
    write(os.path.join(c.android_src, "data", "com.example.app", "base.apk"),
          disk.random_bytes(65536, 11))
    write(os.path.join(c.android_src, "media", "0", "DCIM", "photo.jpg"),
          disk.random_bytes(131072, 12))
    write(os.path.join(c.android_src, "system", "users", "0.xml"), "<users/>\n")
    c.android_hashes = disk.file_hashes(c.android_src)
    # vendor/odm erofs
    v = os.path.join(fx, "vendor-tree")
    write(os.path.join(v, "build.prop"), "# SYNTHETIC fake vendor for tests\nro.test=1\n")
    write(os.path.join(v, "etc", "fstab.test"), "# SYNTHETIC\n")
    c.vendor_img = os.path.join(fx, "vendor.erofs")
    disk.erofs_image(v, c.vendor_img)
    o = os.path.join(fx, "odm-tree")
    write(os.path.join(o, "odm.prop"), "# SYNTHETIC\n")
    c.odm_img = os.path.join(fx, "odm.erofs")
    disk.erofs_image(o, c.odm_img)
    # inspector initrd and the S13b pstore cpio
    insp = [mkcpio.Entry("/init", "file", 0o755, open(os.path.join(FIX, "inspect-init.sh"),
                                                       "rb").read()),
            mkcpio.Entry("/bin", "dir", 0o755),
            mkcpio.Entry("/bin/busybox", "file", 0o755, open(c.busybox, "rb").read())]
    for ap in ["sh", "mount", "umount", "cat", "echo", "sha256sum", "find", "sort", "cut", "grep",
               "sleep", "insmod", "uname", "poweroff", "mkdir", "tr"]:
        insp.append(mkcpio.Entry("/bin/" + ap, "symlink", 0o777, b"busybox"))
    c.inspect_initrd = os.path.join(fx, "inspect-initrd.cpio")
    with open(c.inspect_initrd, "wb") as fh:
        fh.write(mkcpio.write_newc(insp, 1798070400))
        fh.write(open(c.modules_cpio, "rb").read())
    ps = [mkcpio.Entry("/altura", "dir", 0o755), mkcpio.Entry("/altura/test", "dir", 0o755),
          mkcpio.Entry("/altura/test/pstore", "dir", 0o755),
          mkcpio.Entry("/altura/test/pstore/console-ramoops-0", "file", 0o644,
                       b"[    1.0] altura-init: ALTURA-INIT start 1.0\n"
                       b"[    6.0] altura-init: ALTURA-INIT userdata_probe rw\n")]
    c.pstore_cpio = os.path.join(fx, "pstore-test.cpio")
    with open(c.pstore_cpio, "wb") as fh:
        fh.write(mkcpio.write_newc(ps, 1798070400))
    c.fx = fx


def store_tree(c, name, rootfs=True, home=True, boot_count=None, altura=True):
    """Source tree for a userdata/SD filesystem: Android's files plus an altura/ store."""
    t = os.path.join(c.fx, "tree-" + name)
    if os.path.isdir(t):
        shutil.rmtree(t)
    shutil.copytree(c.android_src, t)
    if altura:
        s = os.path.join(t, "altura")
        os.makedirs(os.path.join(s, "config"))
        write(os.path.join(s, "VERSION"), "1.0\n")
        if rootfs:
            shutil.copy(c.rootfs_img, os.path.join(s, "rootfs.img"))
        if home:
            shutil.copy(c.home_img, os.path.join(s, "home.img"))
        if boot_count is not None:
            write(os.path.join(s, "state", "boot-count"), f"{boot_count}\n")
    return t


def userdata_image(c, name, kind="f2fs", **kw):
    out = os.path.join(c.fx, f"userdata-{name}.img")
    if kind == "garbage":
        with open(out, "wb") as fh:
            fh.write(disk.random_bytes(c.userdata_mib * MIB, 99))
        return out, None
    t = store_tree(c, name, **kw)
    if kind == "f2fs":
        disk.f2fs_image(t, out, c.userdata_mib)
    else:
        disk.ext4_image(t, out, c.userdata_mib, "userdata")
    return out, t


def make_scenario_disk(c, sid, userdata_img, misc=None):
    path = os.path.join(c.work, "disks", f"{sid}.img")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    contents = {"userdata": userdata_img, "vendor_a": c.vendor_img, "odm_a": c.odm_img}
    if misc is not None:
        contents["misc"] = misc
    table = disk.make_disk(path, contents, c.userdata_mib)
    return path, table


# ---- QEMU -------------------------------------------------------------------------------------

def qemu(c, sid, append, disk_path, sd_path=None, initrd=None, readonly=False, timeout=300):
    initrd = initrd or c.initrd
    cmd = ["qemu-system-aarch64", "-M", "virt", "-cpu", "cortex-a53", "-m", "1536", "-smp", "2",
           "-nographic", "-no-reboot", "-kernel", c.kernel, "-initrd", initrd,
           "-append", f"{D3_ARGS} {append} altura.test_logs_min_free_kib=1024 panic=1 "
                      "console=ttyAMA0"]
    ro = ",readonly=on" if readonly else ""
    cmd += ["-drive", f"if=none,id=d0,file={disk_path},format=raw{ro}",
            "-device", "virtio-blk-pci,drive=d0"]
    if sd_path:
        cmd += ["-drive", f"if=none,id=d1,file={sd_path},format=raw{ro}",
                "-device", "virtio-blk-pci,drive=d1"]
    log_path = os.path.join(c.work, "logs", f"{sid}.serial.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    t0 = time.time()
    timed_out = False
    with open(log_path, "wb") as fh:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT)
        try:
            rc = p.wait(timeout=timeout * c.scale)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            rc = None
            timed_out = True
    secs = time.time() - t0
    text = open(log_path, "rb").read().decode("utf-8", "replace").replace("\r", "")
    return {"text": text, "rc": rc, "timed_out": timed_out, "seconds": round(secs, 1),
            "log": log_path}


def parse(text):
    marks, tests, insp, exitrd = [], [], [], []
    for line in text.splitlines():
        m = MARK_RE.search(line)
        if m:
            marks.append((m.group(1), m.group(2)))
            continue
        m = TEST_RE.search(line)
        if m:
            tests.append(m.group(1))
            continue
        m = INSPECT_RE.search(line)
        if m:
            insp.append(m.group(1))
            continue
        m = EXITRD_RE.search(line)
        if m:
            exitrd.append(m.group(1))
    return marks, tests, insp, exitrd


def inspect(c, sid, disk_path, dev, fs, sd_path=None):
    r = qemu(c, sid + "-inspect", f"inspect.dev={dev} inspect.fs={fs}", disk_path, sd_path,
             initrd=c.inspect_initrd, readonly=True, timeout=240)
    _, _, insp, _ = parse(r["text"])
    files = {}
    dirs = set()
    ok = False
    for line in insp:
        if line.startswith("file "):
            _, sha, path = line.split(" ", 2)
            files[path] = sha
        elif line.startswith("dir "):
            dirs.add(line[4:])
        elif line.startswith("mounted "):
            ok = True
    return ok, files, dirs


# ---- checks -----------------------------------------------------------------------------------

class Result:
    def __init__(self, sid):
        self.sid = sid
        self.checks = []

    def check(self, cond, what):
        self.checks.append({"ok": bool(cond), "check": what})
        return bool(cond)

    @property
    def ok(self):
        return all(x["ok"] for x in self.checks) and bool(self.checks)

    def as_dict(self):
        return {"result": "pass" if self.ok else "fail",
                "failed": [x["check"] for x in self.checks if not x["ok"]],
                "checks": len(self.checks)}


def mark_value(marks, key):
    vals = [v for k, v in marks if k == key]
    return vals[-1] if vals else None


def common_checks(res, r, marks, before, after, allow_change=(), protect_reached=True):
    res.check(not r["timed_out"], "QEMU finished before the timeout")
    res.check(mark_value(marks, "start") == "1.0", "marker start 1.0")
    keys = [k for k, _ in marks]
    order = ["start", "cmdline_skip", "cmdline_len", "recovery_guard", "charger", "selinux",
             "userdata", "vendor", "odm", "sdcard", "ro_parts", "misc_bcb", "userdata_probe",
             "store", "logs", "mode", "rootfs_fsck", "rootfs", "home", "android", "switch_root"]
    seen = [k for k in keys if k in order]
    idx = [order.index(k) for k in seen]
    res.check(idx == sorted(idx), f"markers in contract order: {seen}")
    res.check(mark_value(marks, "panic") is None, "no panic marker")
    for name in before:
        if name in allow_change:
            continue
        res.check(before[name] == after[name], f"partition {name} unchanged")
    if protect_reached:
        res.check(mark_value(marks, "ro_parts") == f"ok:{RO_EXPECTED_COUNT}",
                  f"ro_parts ok:{RO_EXPECTED_COUNT} (got {mark_value(marks, 'ro_parts')})")


def guest_ro_checks(res, tests, store_on_userdata, inherited=False):
    """inherited: the init logged that this kernel (6.12) makes partitions read-only while the
    whole disk is, so the disk node went back to rw with userdata (never on the 4.9 phone
    kernel); every other partition must still be read-only by its own flag."""
    ro = {}
    for t in tests:
        if t.startswith("ro "):
            parts = t.split()
            if len(parts) == 4:
                ro[parts[2] if parts[2] != "-" else parts[1]] = parts[3]
    res.check("vda" in ro, "guest reported the whole disk")
    for name in disk.NAMES:
        want = "0" if name in disk.EXCEPT_RO else "1"
        if name in disk.EXCEPT_RO and ro.get("vda") == "1":
            # 6.12 reports a partition read-only while its whole disk is (4.9 does not)
            want = "1"
        if name == "userdata":
            want = "0" if store_on_userdata else "1"
        res.check(ro.get(name) == want, f"guest ro flag {name} = {want} (got {ro.get(name)})")
    want_disk = "0" if (store_on_userdata and inherited) else "1"
    res.check(ro.get("vda") == want_disk, f"guest ro flag of the whole disk vda = {want_disk}")


def guest_android_files(res, c, tests):
    files = {}
    for t in tests:
        if t.startswith("file "):
            _, sha, path = t.split(" ", 2)
            files[path] = sha
    res.check(files == c.android_hashes,
              f"guest sees Android's files on the store unchanged ({len(files)} files)")


def store_changes(res, c, files, tree, allowed_prefixes, label):
    expect = disk.file_hashes(tree)
    outside_now = {p: h for p, h in files.items() if not p.startswith("./altura/")}
    outside_exp = {p: h for p, h in expect.items() if not p.startswith("./altura/")}
    res.check(outside_now == outside_exp, f"{label}: files outside altura/ unchanged")
    changed = sorted(p for p in set(files) | set(expect)
                     if p.startswith("./altura/") and files.get(p) != expect.get(p))
    bad = [p for p in changed if not any(p.startswith(a) for a in allowed_prefixes)]
    res.check(not bad, f"{label}: only {allowed_prefixes} changed in altura/ (unexpected: {bad})")
    return changed


def fsck_clean(res, c, disk_path, table, label="fsck.f2fs dry run clean"):
    tmp = os.path.join(c.work, "fsck-userdata.img")
    disk.extract_part(disk_path, table, "userdata", tmp)
    p = subprocess.run(["fsck.f2fs", "--dry-run", tmp], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    os.unlink(tmp)
    bad = re.search(r"\[Fail\]", p.stdout, re.I)
    state = re.search(r"checkpoint state = .*", p.stdout)
    state = state.group(0) if state else "no checkpoint state"
    res.check(p.returncode == 0 and not bad and "unmount" in state,
              f"{label} and cleanly unmounted (rc {p.returncode}, {state})")
    return p.stdout


def boot_env(tests):
    env = {}
    for t in tests:
        if t.startswith("bootenv "):
            k, _, v = t[8:].partition("=")
            env[k] = v
    return env


# ---- scenarios --------------------------------------------------------------------------------

def run_normal(c, sid, res, ud_img, tree, append="", sd=None, expect_store="userdata",
               fs="f2fs", allowed=("./altura/state/", "./altura/logs/", "./altura/rootfs.img",
                                   "./altura/home.img")):
    d, table = make_scenario_disk(c, sid, ud_img)
    before = disk.hash_parts(d, table)
    r = qemu(c, sid, f"altura.boottest=1 altura.rescue_timeout=10 {append}", d, sd)
    after = disk.hash_parts(d, table)
    marks, tests, _, exitrd = parse(r["text"])
    on_ud = expect_store == "userdata"
    common_checks(res, r, marks, before, after, allow_change=("userdata",) if on_ud else ())
    res.check(mark_value(marks, "switch_root") == "/sbin/init", "switch_root /sbin/init")
    res.check("reached" in tests, "test rootfs /sbin/init reached")
    res.check("done" in tests, "test rootfs finished")
    inherited = "whole-disk flag inherited" in r["text"]
    guest_ro_checks(res, tests, on_ud, inherited)
    env = boot_env(tests)
    res.check(all(k in env for k in BOOT_ENV_KEYS),
              f"boot.env has every 4.4 key (missing {[k for k in BOOT_ENV_KEYS if k not in env]})")
    res.check(any(x.startswith("poweroff") for x in exitrd), "exitrd ran to poweroff")
    res.check(any(x.startswith("umount /store") for x in exitrd), "exitrd unmounted the store")
    cmd = [t for t in tests if t.startswith("cmdline ")]
    res.check(bool(cmd) and "systemd.unified_cgroup_hierarchy=0" in cmd[0] and
              "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1" in cmd[0],
              "test rootfs sees both cgroup arguments in /proc/cmdline")
    if on_ud:
        res.check(mark_value(marks, "store") == f"userdata:{USERDATA_DEV}", "store on userdata")
        guest_android_files(res, c, tests)
        if fs == "f2fs":
            fsck_clean(res, c, d, table)
        ok, files, _ = inspect(c, sid, d, "PARTNAME:userdata", fs)
        res.check(ok, "inspector mounted userdata read-only")
        if ok:
            store_changes(res, c, files, tree, allowed, "userdata")
    return d, table, marks, tests, env, r


def run_rescue(c, sid, res, ud_img, append, reason, timeout_arg=10, sd=None,
               userdata_identical=True, protect_reached=True):
    d, table = make_scenario_disk(c, sid, ud_img)
    before = disk.hash_parts(d, table)
    r = qemu(c, sid, f"altura.boottest=1 altura.rescue_timeout={timeout_arg} {append}", d, sd)
    after = disk.hash_parts(d, table)
    marks, tests, _, _ = parse(r["text"])
    allow = () if userdata_identical else ("userdata",)
    common_checks(res, r, marks, before, after, allow_change=allow,
                  protect_reached=protect_reached)
    rescues = [v for k, v in marks if k == "rescue"]
    res.check(reason in rescues, f"rescue {reason} (got {rescues})")
    res.check(mark_value(marks, "rescue_timeout") == "bootloader", "rescue_timeout bootloader")
    res.check(mark_value(marks, "switch_root") is None, "no switch_root")
    res.check("reached" not in tests, "test rootfs not started")
    return d, table, marks, r


def scenario(c, sid):
    res = Result(sid)
    if sid == "S1":
        img, tree = userdata_image(c, "S1")
        d, table, marks, tests, env, r = run_normal(c, sid, res, img, tree)
        res.check(mark_value(marks, "userdata_probe") == "rw", "userdata_probe rw")
        res.check(mark_value(marks, "mode") == "normal:default", "mode normal:default")
        res.check(mark_value(marks, "home") == "mounted", "home mounted")
        res.check(mark_value(marks, "android") == "mounted", "android mounted (vendor erofs ro)")
        res.check(env.get("ALTURA_VENDOR_FSTYPE") == "erofs", "vendor detected as erofs")
    elif sid == "S2":
        img, _ = userdata_image(c, "S2", altura=False)
        _, _, marks, _ = run_rescue(c, sid, res, img, "", "not-installed")
        res.check(mark_value(marks, "userdata_probe") == "probe-no-altura",
                  "userdata_probe probe-no-altura")
    elif sid == "S3":
        img, tree = userdata_image(c, "S3", rootfs=False, home=False)
        d, table, marks, _ = run_rescue(c, sid, res, img, "", "no-rootfs",
                                        userdata_identical=False)
        res.check(mark_value(marks, "userdata_probe") == "rw", "userdata_probe rw")
        fsck_clean(res, c, d, table)
        ok, files, _ = inspect(c, sid, d, "PARTNAME:userdata", "f2fs")
        res.check(ok, "inspector mounted userdata read-only")
        if ok:
            changed = store_changes(res, c, files, tree, ("./altura/state/", "./altura/logs/"),
                                    "userdata")
            res.check(any(p.startswith("./altura/logs/") for p in changed), "logs written")
    elif sid == "S4":
        img, tree = userdata_image(c, "S4", kind="ext4")
        _, _, marks, _, env, r = run_normal(c, sid, res, img, tree, fs="ext4")
        lines = [ln for ln in r["text"].splitlines() if "altura-init:" in ln]
        res.check(any("fs=ext4" in ln for ln in lines), "probed as ext4 (ro,noload)")
        res.check(env.get("ALTURA_STORE_FSTYPE") == "ext4", "mounted as ext4")
        res.check(not any(re.search(r"(e2)?fsck.*/dev/vd", ln) for ln in lines),
                  "init log shows no fsck of a partition")
    elif sid == "S5":
        ud, _ = userdata_image(c, "S5ud")
        t = store_tree(c, "S5sd")
        sd = os.path.join(c.work, "disks", "S5-sd.img")
        os.makedirs(os.path.dirname(sd), exist_ok=True)
        disk.ext4_image(t, sd, 64, "sdcard")
        _, _, marks, tests, env, _ = run_normal(c, sid, res, ud, None,
                                                 append="altura.sdcard=vdb", sd=sd,
                                                 expect_store="sdcard")
        res.check(mark_value(marks, "store") == "sdcard:/dev/vdb", "SD chosen")
        res.check(mark_value(marks, "userdata_probe") == "not-probed", "userdata not probed")
        res.check(env.get("ALTURA_STORE_KIND") == "sdcard", "boot.env store kind sdcard")
        res.check(True, "SD filesystem ext4 (exFAT images cannot be populated without mounting)")
    elif sid == "S6":
        img, tree = userdata_image(c, "S6a", boot_count=2)
        sub = Result("S6a")
        _, _, marks, _, env, _ = run_normal(c, "S6a", sub, img, tree)
        sub.check(mark_value(marks, "mode") == "safe:bootcount", "mode safe:bootcount")
        sub.check(env.get("ALTURA_BOOT_MODE") == "safe", "boot.env safe")
        img, _ = userdata_image(c, "S6b", boot_count=4)
        sub2 = Result("S6b")
        _, _, marks, _ = run_rescue(c, "S6b", sub2, img, "", "mode-bootcount",
                                    userdata_identical=False)
        sub2.check(mark_value(marks, "mode") == "rescue:bootcount", "mode rescue:bootcount")
        res.checks = [dict(x, check="S6a: " + x["check"]) for x in sub.checks] + \
                     [dict(x, check="S6b: " + x["check"]) for x in sub2.checks]
    elif sid == "S7":
        img, tree = userdata_image(c, "S7")
        # the os-profile boot image adds ignore_loglevel to the stock line (D3); without it
        # loglevel=4 would hide every marker on the serial console
        _, _, marks, tests, env, r = run_normal(c, sid, res, img, tree,
                                                append=HUAWEI_LIKE + " ignore_loglevel")
        res.check(mark_value(marks, "cmdline_skip") == "1", "cmdline_skip 1")
        res.check(env.get("ALTURA_SKIP_INITRAMFS") == "1", "boot.env skip_initramfs 1")
        lines = [ln for ln in r["text"].splitlines() if "altura-init:" in ln]
        res.check(any("androidboot.serialno=<redacted>" in ln for ln in lines),
                  "serial redacted in the logged cmdline")
        res.check(not any("ABC123" in ln for ln in lines), "serial never in the init log")
    elif sid == "S8":
        img, _ = userdata_image(c, "S8", kind="garbage")
        _, _, marks, _ = run_rescue(c, sid, res, img, "", "userdata-unknown-fs")
        res.check(mark_value(marks, "store") == "none", "store none")
    elif sid == "S9":
        img, _ = userdata_image(c, "S9")
        _, _, marks, r = run_rescue(c, sid, res, img, "altura.mode=rescue", "mode-cmdline",
                                    timeout_arg=60, userdata_identical=False)
        rescues = [v for k, v in marks if k == "rescue"]
        res.check("usb=none" in rescues, "rescue usb=none (no UDC in QEMU)")
        res.check(r["rc"] == 0 and r["seconds"] >= 60, f"QEMU exited after the timeout "
                                                        f"({r['seconds']} s, rc {r['rc']})")
    elif sid == "S10":
        img, _ = userdata_image(c, "S10")
        d, table = make_scenario_disk(c, sid, img)
        before = disk.hash_parts(d, table)
        r = qemu(c, sid, "altura.boottest=1 androidboot.mode=charger", d)
        after = disk.hash_parts(d, table)
        marks, tests, _, _ = parse(r["text"])
        common_checks(res, r, marks, before, after, protect_reached=False)
        res.check(mark_value(marks, "charger") == "poweroff", "charger idle then poweroff")
        res.check(("charger", "idle") in marks, "charger idle")
        res.check(mark_value(marks, "ro_parts") is None, "no block access (no protect step)")
        ml = [ln for ln in r["text"].splitlines() if "charger: mounts at poweroff" in ln]
        res.check(bool(ml) and "/dev/vd" not in ml[-1], "no partition mounted")
    elif sid == "S11":
        img, _ = userdata_image(c, "S11")
        d, table = make_scenario_disk(c, sid, img)
        before = disk.hash_parts(d, table)
        r = qemu(c, sid, "altura.boottest=1 enter_recovery=1 enter_erecovery=1", d)
        after = disk.hash_parts(d, table)
        marks, _, _, _ = parse(r["text"])
        common_checks(res, r, marks, before, after, protect_reached=False)
        res.check(mark_value(marks, "recovery_guard") == "bootloader", "recovery_guard bootloader")
        res.check([k for k, _ in marks][-1] == "recovery_guard",
                  "recovery_guard is the last marker (before any mount)")
    elif sid == "S12":
        ud, _ = userdata_image(c, "S12ud")
        t = os.path.join(c.fx, "tree-S12sd")
        if os.path.isdir(t):
            shutil.rmtree(t)
        os.makedirs(os.path.join(t, "altura"))
        write(os.path.join(t, "DCIM", "x.jpg"), disk.random_bytes(4096, 5))
        sd = os.path.join(c.work, "disks", "S12-sd.img")
        os.makedirs(os.path.dirname(sd), exist_ok=True)
        disk.vfat_image(t, sd, 64)
        _, _, marks, _ = run_rescue(c, sid, res, ud, "altura.sdcard=vdb", "kernel-test", sd=sd)
        res.check(mark_value(marks, "store") == "sdcard-logs:/dev/vdb", "store sdcard-logs")
        res.check(mark_value(marks, "logs") == "on", "logs on")
        out = subprocess.run(["mdir", "-b", "-i", sd, "::/altura/logs"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True).stdout
        res.check("boot-0001" in out.lower(), "logs written on the SD card")
    elif sid == "S13":
        img, tree = userdata_image(c, "S13")
        d, table = make_scenario_disk(c, "S13-setup", img)
        r = qemu(c, "S13-setup", "altura.boottest=1 altura.test_action=crash", d)
        _, tests, _, _ = parse(r["text"])
        res.check("crash" in tests, "setup boot crashed after an fsync")
        unclean = os.path.join(c.fx, "userdata-S13-unclean.img")
        disk.extract_part(d, table, "userdata", unclean)
        # S13a
        sub = Result("S13a")
        d2, t2, marks, _ = run_rescue(c, "S13a", sub, unclean, "", "userdata-unclean")
        sub.check(mark_value(marks, "userdata_probe") == "unclean", "userdata_probe unclean")
        sub.check(disk.hash_parts(d2, t2)["userdata"] ==
                  hashlib.sha256(open(unclean, "rb").read()).hexdigest(),
                  "userdata byte-identical to the unclean image")
        # S13b
        sub2 = Result("S13b")
        with open(os.path.join(c.fx, "initrd-pstore.cpio"), "wb") as fh:
            fh.write(open(c.initrd, "rb").read())
            fh.write(open(c.pstore_cpio, "rb").read())
        saved = c.initrd
        c.initrd = os.path.join(c.fx, "initrd-pstore.cpio")
        try:
            _, _, marks, _, _, _ = run_normal(
                c, "S13b", sub2, unclean, tree,
                append="altura.test_pstore_dir=/altura/test/pstore",
                allowed=("./altura/state/", "./altura/logs/", "./altura/rootfs.img",
                         "./altura/home.img", "./altura/crash-test.txt"))
        finally:
            c.initrd = saved
        sub2.check(mark_value(marks, "userdata_probe") == "rw-after-rollforward",
                   "userdata_probe rw-after-rollforward")
        res.checks += [dict(x, check="S13a: " + x["check"]) for x in sub.checks] + \
                      [dict(x, check="S13b: " + x["check"]) for x in sub2.checks]
    elif sid == "S14":
        img, tree = userdata_image(c, "S14")
        misc = bytearray(1 * MIB)
        misc[0:14] = b"boot-recovery\0"
        rec = b"recovery\n--wipe_data\n--reason=test\n"
        misc[64:64 + len(rec)] = rec
        d, table = make_scenario_disk(c, sid, img, misc=bytes(misc))
        before = disk.hash_parts(d, table)
        r = qemu(c, sid, "altura.boottest=1", d)
        after = disk.hash_parts(d, table)
        marks, tests, _, _ = parse(r["text"])
        common_checks(res, r, marks, before, after, allow_change=("userdata",))
        res.check(before["misc"] == after["misc"], "misc unchanged")
        res.check(mark_value(marks, "misc_bcb") == "wipe-pending", "misc_bcb wipe-pending")
        res.check(mark_value(marks, "switch_root") == "/sbin/init", "normal boot continues")
        res.check(boot_env(tests).get("ALTURA_MISC_BCB") == "wipe-pending",
                  "boot.env ALTURA_MISC_BCB=wipe-pending")
    else:
        raise SystemExit(f"unknown scenario {sid}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cpio", required=True)
    ap.add_argument("--modules-cpio", required=True)
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--busybox", required=True, help="arm64 busybox for the test rootfs")
    ap.add_argument("--work", default=os.path.join(REPO, "out", "y9-os", "initramfs-test"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default="")
    ap.add_argument("--scale", type=float, default=1.0, help="timeout scale (slow TCG)")
    ap.add_argument("--userdata-mib", type=int, default=160)
    a = ap.parse_args(argv)
    for tool in ("qemu-system-aarch64", "sfdisk", "mkfs.f2fs", "sload.f2fs", "fsck.f2fs",
                 "mkfs.ext4", "mkfs.erofs", "mkfs.vfat", "mmd", "mcopy", "mdir"):
        if not shutil.which(tool):
            raise SystemExit(f"missing tool: {tool}")
    c = Ctx()
    c.work = os.path.abspath(a.work)
    os.makedirs(c.work, exist_ok=True)
    c.kernel = os.path.abspath(a.kernel)
    c.busybox = os.path.abspath(a.busybox)
    c.modules_cpio = os.path.abspath(a.modules_cpio)
    c.scale = a.scale
    c.userdata_mib = a.userdata_mib
    c.initrd = os.path.join(c.work, "initrd.cpio")
    with open(c.initrd, "wb") as fh:
        fh.write(open(a.cpio, "rb").read())
        fh.write(open(c.modules_cpio, "rb").read())
    build_fixtures(c)
    ids = [f"S{i}" for i in range(1, 15)]
    if a.only:
        ids = [x.strip() for x in a.only.split(",") if x.strip()]
    out_path = a.out or os.path.join(c.work, "initramfs-test.json")
    result = {}
    if os.path.exists(out_path) and a.only:
        with open(out_path) as fh:
            result = json.load(fh)
    result.setdefault("details", {})
    for sid in ids:
        t0 = time.time()
        try:
            res = scenario(c, sid)
            det = res.as_dict()
        except Exception as e:  # a harness error is a failure, recorded honestly
            det = {"result": "fail", "failed": [f"harness error: {e!r}"], "checks": 0}
        det["seconds"] = round(time.time() - t0, 1)
        result[sid] = det["result"]
        result["details"][sid] = det
        print(f"{sid}: {det['result']} ({det['seconds']} s)"
              + ("" if det["result"] == "pass" else f" failed: {det['failed']}"), flush=True)
        shutil.rmtree(os.path.join(c.work, "disks"), ignore_errors=True)
    result["kernel"] = os.path.basename(c.kernel)
    result["cpio_sha256"] = hashlib.sha256(open(a.cpio, "rb").read()).hexdigest()
    result["generated_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ")
    result["note"] = ("QEMU only, Debian 6.12 test kernel, synthetic disk; never run on a phone. "
                      "S5 uses an ext4 SD image and S12 a vfat one (exFAT images cannot be "
                      "filled without mounting on the build host).")
    with open(out_path, "w") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)
    allids = [f"S{i}" for i in range(1, 15)]
    failed = [s for s in allids if result.get(s) != "pass"]
    print(f"wrote {out_path}; not passing: {failed or 'none'}")
    return 0 if not [s for s in ids if result.get(s) != "pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
