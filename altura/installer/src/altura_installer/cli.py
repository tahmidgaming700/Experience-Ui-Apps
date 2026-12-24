"""Command-line entry points of the installer backend.

altura-install-helper (root, via pkexec; polkit action org.altura.installer.install):
    --probe                       print the probe JSON
    --install PLANFILE            install; JSON progress lines on stdout; plan file is deleted
    --install PLANFILE --dry-run  print the commands it would run (nothing is changed)
    --install PLANFILE --confirm-stdin
                                  after the fresh disk check, print {"step": "confirm"} and wait
                                  for one line on stdin before the disk is touched: "go" goes on,
                                  anything else or end of input cancels (nothing is changed).
                                  This is the installer window's Cancel button: the window runs
                                  unprivileged and cannot signal the root helper.

altura-autoinstall (root, non-interactive):
    --plan FILE --yes             install from a plan file (progress lines as above)
    --from-cmdline                only if the kernel command line has altura.autoinstall=1:
                                  erase the first usable disk with a fixed test plan, report to
                                  the serial port ("ALTURA-INSTALL ..."), then power off

Options for tests (both programs): --probe-file FILE (use a saved probe), --source-squashfs F,
--source-dir D, --firmware uefi|bios, --include-loop, --esp-mode mount|mtools, --target DIR,
--log FILE, --test-mode (installed system runs the boot test reporter), --keep-plan.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from . import probe as probe_mod
from .backend import config, safety
from .backend.install import Installer
from .backend.layout import LayoutError
from .backend.runner import LOG_PATH, Runner
from .plan import MIN_DISK_BYTES, Keyboard, Plan, PlanError, User, load_plan

SERIAL = "/dev/ttyS0"
TEST_PLAN = {"user": ("Altura Tester", "tester", "altura-test"), "hostname": "altura-test"}


def _common(ap):
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--probe-file")
    ap.add_argument("--source-squashfs")
    ap.add_argument("--source-dir")
    ap.add_argument("--firmware", choices=("uefi", "bios"))
    ap.add_argument("--include-loop", action="store_true")
    ap.add_argument("--esp-mode", choices=("mount", "mtools"), default="mount")
    ap.add_argument("--target", default="/mnt/altura-target")
    ap.add_argument("--log", default=LOG_PATH)
    ap.add_argument("--test-mode", action="store_true")
    ap.add_argument("--keep-plan", action="store_true")
    ap.add_argument("--efivars", choices=("auto", "yes", "no"), default="auto")
    ap.add_argument("--verbose", action="store_true")


CONFIRM_STEP = "confirm"
CANCELLED_MESSAGE = "The installation was cancelled. Nothing on your disks was changed."
_stdout_lost = False


def print_json(rec):
    """Write one progress line. If the reader went away (the installer window crashed or the
    user logged out) the install goes on: it is only logged, and later lines are dropped.
    Stopping mid-copy would leave an erased disk with half a system on it."""
    global _stdout_lost
    if _stdout_lost:
        return
    try:
        sys.stdout.write(json.dumps(rec) + "\n")
        sys.stdout.flush()
    except OSError:  # BrokenPipeError, EIO
        _stdout_lost = True
        try:  # keep later writes (and the flush at exit) from raising again
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except (OSError, ValueError):
            pass


def wait_for_go(emit, stream) -> bool:
    """The --confirm-stdin gate: announce that the disk is about to be changed and wait for the
    window's answer. True only for an explicit "go"; "cancel", anything else, end of input or a
    read error cancels."""
    emit({"step": CONFIRM_STEP, "fraction": 0.0,
          "message": "Checked the disks; waiting for the go-ahead before changing them"})
    try:
        answer = stream.readline()
    except (OSError, ValueError):
        return False
    return answer.strip() == "go"


def get_probe(args) -> dict:
    if args.probe_file:
        with open(args.probe_file, encoding="utf-8") as f:
            res = json.load(f)
    else:
        res = probe_mod.probe(include_loop=args.include_loop)
    if args.firmware:
        res["firmware"] = args.firmware
    return res


def read_swaps() -> set[str]:
    try:
        with open("/proc/swaps", encoding="ascii") as f:
            return safety.active_swaps(f.read())
    except OSError:
        return set()


def run_install(plan: Plan, args, emit=print_json, serial=None, confirm_stream=None) -> int:
    """Check the plan against a fresh probe and install. Returns the exit status."""
    def fail(msg):
        rec = {"step": "error", "message": msg, "log": args.log}
        emit(rec)
        if serial:
            serial(rec)
        return 1

    if not args.dry_run and os.geteuid() != 0:
        return fail("The installer backend must run as root.")
    try:
        pr = get_probe(args)
        layout = safety.check(plan, pr, target=args.target,
                              swaps=set() if args.dry_run else read_swaps(),
                              zoneinfo_dir=None if args.dry_run else "/usr/share/zoneinfo")
    except (LayoutError, OSError, ValueError) as e:
        return fail(str(e))
    source = None
    if args.source_squashfs:
        source = ("squashfs", args.source_squashfs)
    elif args.source_dir:
        source = ("dir", args.source_dir)

    def both(rec):
        emit(rec)
        if serial:
            serial(rec)

    runner = Runner(log_path=None if args.dry_run else args.log, dry_run=args.dry_run,
                    emit=None if args.dry_run else both, verbose=args.verbose)
    runner.log(f"plan: {json.dumps(plan.redacted(), sort_keys=True)}")
    runner.log(f"firmware: {pr['firmware']}  layout: {layout}")
    efivars = {"auto": None, "yes": True, "no": False}[args.efivars]
    if args.dry_run and efivars is None:
        efivars = False
    inst = Installer(plan, layout, runner, ram_bytes=pr.get("ram_bytes") or 0,
                     source=source or (("squashfs", "/run/live/medium/live/filesystem.squashfs")
                                       if args.dry_run else None),
                     target=args.target, esp_mode=args.esp_mode, test_mode=args.test_mode,
                     have_efivars=efivars)
    if getattr(args, "confirm_stdin", False):
        if not wait_for_go(emit, confirm_stream if confirm_stream is not None else sys.stdin):
            runner.log("cancelled by the user before the disk was changed")
            runner.close()
            return fail(CANCELLED_MESSAGE)
        runner.log("go-ahead received")
    ok = inst.run()
    if args.dry_run:
        for c in runner.commands:
            print(c)
    runner.close()
    return 0 if ok else 1


def load_plan_arg(path: str, keep: bool, owner_uid: int | None = None,
                  allowed_dirs: tuple[str, ...] | None = None) -> Plan:
    return load_plan(path, delete=not keep, owner_uid=owner_uid, allowed_dirs=allowed_dirs)


# options meant for tests and development; refused when the helper was started through pkexec
# (a fake --probe-file would skip every disk safety check, --log/--target write as root elsewhere)
_TEST_OPTION_DEFAULTS = {"probe_file": None, "source_squashfs": None, "source_dir": None,
                         "firmware": None, "include_loop": False, "esp_mode": "mount",
                         "target": "/mnt/altura-target", "log": LOG_PATH, "test_mode": False,
                         "keep_plan": False, "efivars": "auto"}


def pkexec_uid(env=None) -> int | None:
    """The uid of the user who ran pkexec, or None when not started through pkexec."""
    val = (os.environ if env is None else env).get("PKEXEC_UID")
    if val is None:
        return None
    try:
        return int(val)
    except ValueError:
        return -1  # set but not a number: treat as pkexec with an unknown user (refuses plan files)


def refused_test_options(args) -> list[str]:
    return ["--" + k.replace("_", "-") for k, default in _TEST_OPTION_DEFAULTS.items()
            if getattr(args, k, default) != default]


# ---- altura-install-helper ----------------------------------------------------------------------
def helper_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="altura-install-helper",
                                 description="Altura OS installer backend (runs as root).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", action="store_true", help="print disks/firmware as JSON")
    g.add_argument("--install", metavar="PLANFILE", help="install according to PLANFILE")
    _common(ap)
    ap.add_argument("--confirm-stdin", action="store_true",
                    help="wait for 'go' on stdin before changing the disk (Cancel button)")
    args = ap.parse_args(argv)
    uid = pkexec_uid()
    if uid is not None:
        bad = refused_test_options(args)
        if bad:
            msg = f"These options are for tests and are refused through pkexec: {' '.join(bad)}"
            if args.probe:
                print(msg, file=sys.stderr)
            else:
                print_json({"step": "error", "message": msg, "log": LOG_PATH})
            return 2
    if args.probe:
        print(json.dumps(get_probe(args), indent=1))
        return 0
    owner, dirs = (uid, ("/tmp", f"/run/user/{uid}")) if uid is not None else (None, None)
    try:
        plan = load_plan_arg(args.install, args.keep_plan or args.dry_run, owner, dirs)
    except PlanError as e:
        print_json({"step": "error", "message": str(e), "log": args.log})
        return 1
    return run_install(plan, args)


# ---- altura-autoinstall ---------------------------------------------------------------------------
def serial_writer(dev: str):
    """Returns a function that writes 'ALTURA-INSTALL <step> <fraction>' lines to the serial port."""
    def write(rec):
        step = rec.get("step")
        if step == "error":
            line = f"ALTURA-INSTALL error {' '.join(str(rec.get('message', '')).split())[:300]}"
        elif step == "done":
            line = "ALTURA-INSTALL done ok"
        else:
            line = f"ALTURA-INSTALL {step} {rec.get('fraction', 0):.3f}"
        try:
            with open(dev, "a", encoding="utf-8") as f:
                f.write("\n" + line + "\n")
        except OSError:
            pass
        print(line, file=sys.stderr, flush=True)
    return write


def kernel_cmdline(path="/proc/cmdline") -> list[str]:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().split()
    except OSError:
        return []


def cmdline_value(args: list[str], key: str) -> str | None:
    for a in args:
        if a == key:
            return ""
        if a.startswith(key + "="):
            return a.split("=", 1)[1]
    return None


def choose_test_disk(pr: dict, wanted: str | None = None) -> str | None:
    """The disk the automated install erases: the one named on the command line, else the first
    usable (non-live, unmounted, >= minimum) non-removable disk, else the first usable one."""
    usable = probe_mod.usable_disks(pr)
    if wanted:
        return wanted if any(d["path"] == wanted for d in usable) else None
    fixed = [d for d in usable if not d["removable"]]
    pick = (fixed or usable)
    return sorted(pick, key=lambda d: d["path"])[0]["path"] if pick else None


def choose_test_region(pr: dict, wanted: str | None = None) -> tuple[str, int] | None:
    """(disk, region start) of the largest usable free region (mode free_space test)."""
    best = None
    for d in pr.get("disks", []):
        if d["is_live_medium"] or d.get("mountpoints") or (wanted and d["path"] != wanted):
            continue
        for r in probe_mod.usable_free_regions(d, pr.get("min_disk_bytes", MIN_DISK_BYTES)):
            if best is None or r["size_bytes"] > best[2]:
                best = (d["path"], r["start_bytes"], r["size_bytes"])
    return (best[0], best[1]) if best else None


def test_plan(disk: str, mode: str = "erase", region_start: int | None = None) -> Plan:
    full, user, pw = TEST_PLAN["user"]
    return Plan(mode=mode, disk=disk, free_region_start_bytes=region_start,
                locale="en_US.UTF-8", keyboard=Keyboard("us", ""),
                timezone="Etc/UTC", user=User(full, user, pw, autologin=True),
                hostname=TEST_PLAN["hostname"], swap="file")


def report_grub(serial, target_cfg_text: str):
    facts = config.check_grub_cfg(target_cfg_text)
    lines = [f"ALTURA-INSTALL grub timeout={facts['timeout']} style={facts['timeout_style']} "
             f"theme={'yes' if facts['theme'] else 'no'} entries={len(facts['entries'])} "
             f"ok={'yes' if facts['ok'] else 'no'}"]
    for e in facts["entries"][:8]:
        lines.append(f"ALTURA-INSTALL grub_entry {e}")
    for ln in target_cfg_text.splitlines():
        s = ln.strip()
        if s.startswith(("set timeout", "set theme", "set default")):
            lines.append(f"ALTURA-INSTALL grubcfg {s}")
    for ln in lines:
        serial({"raw": ln})
    return facts


def autoinstall_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="altura-autoinstall",
                                 description="Non-interactive Altura OS installation.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", metavar="FILE")
    g.add_argument("--from-cmdline", action="store_true",
                   help="automated test install (needs altura.autoinstall=1 on the kernel command line)")
    ap.add_argument("--yes", action="store_true", help="really erase/format disks")
    ap.add_argument("--serial", default=None, help="also write ALTURA-INSTALL lines to this device")
    ap.add_argument("--no-poweroff", action="store_true")
    _common(ap)
    args = ap.parse_args(argv)
    if not args.yes and not args.dry_run and not args.from_cmdline:
        print("altura-autoinstall: this erases/formats disks; add --yes to confirm", file=sys.stderr)
        return 2

    if args.from_cmdline:
        cmd = kernel_cmdline()
        if cmdline_value(cmd, "altura.autoinstall") != "1":
            print("altura-autoinstall: altura.autoinstall=1 not on the kernel command line; nothing to do")
            return 0
        args.test_mode = True
        sdev = args.serial or SERIAL
        raw = serial_writer(sdev)

        def serial(rec):
            if "raw" in rec:
                try:
                    with open(sdev, "a", encoding="utf-8") as f:
                        f.write("\n" + rec["raw"] + "\n")
                except OSError:
                    pass
                print(rec["raw"], file=sys.stderr, flush=True)
            else:
                raw(rec)
        serial({"raw": "ALTURA-INSTALL start"})
        subprocess.run(["udevadm", "settle", "--timeout=60"], check=False)
        try:
            pr = get_probe(args)
        except (OSError, ValueError) as e:
            serial({"step": "error", "message": f"probe failed: {e}"})
            return 1
        serial({"raw": f"ALTURA-INSTALL firmware {pr['firmware']}"})
        mode = cmdline_value(cmd, "altura.autoinstall.mode") or "erase"
        wanted = cmdline_value(cmd, "altura.autoinstall.disk")
        plan = None
        if mode == "free_space":
            found = choose_test_region(pr, wanted)
            if found:
                plan = test_plan(found[0], "free_space", found[1])
        elif mode == "erase":
            disk = choose_test_disk(pr, wanted)
            if disk:
                plan = test_plan(disk)
        if plan is None:
            serial({"step": "error", "message": f"no usable disk/free space of at least "
                                                f"{MIN_DISK_BYTES} bytes for mode {mode}"})
            rc = 1
        else:
            serial({"raw": f"ALTURA-INSTALL disk {plan.disk} mode {plan.mode}"})
            args.probe_file = None
            rc = run_install(plan, args, emit=print_json, serial=serial)
            if rc == 0:
                cfg = ""
                try:
                    root = subprocess.run(["blkid", "-L", "altura"], stdout=subprocess.PIPE,
                                          text=True, check=False).stdout.strip()
                    subprocess.run(["mount", "-o", "ro", root or probe_mod.partition_path(plan.disk, 2),
                                    args.target], check=True)
                    with open(os.path.join(args.target, "boot/grub/grub.cfg"), encoding="utf-8") as f:
                        cfg = f.read()
                except (OSError, subprocess.CalledProcessError) as e:
                    serial({"raw": f"ALTURA-INSTALL grub unreadable {e}"})
                finally:
                    subprocess.run(["umount", args.target], check=False)
                if cfg:
                    report_grub(serial, cfg)
            serial({"raw": f"ALTURA-INSTALL finished {'ok' if rc == 0 else 'fail'}"})
        if not args.no_poweroff and cmdline_value(cmd, "altura.autoinstall.nopoweroff") is None:
            subprocess.run(["sync"], check=False)
            subprocess.run(["systemctl", "--no-block", "poweroff"], check=False)
        return rc

    try:
        plan = load_plan_arg(args.plan, args.keep_plan or args.dry_run)
    except PlanError as e:
        print_json({"step": "error", "message": str(e), "log": args.log})
        return 1
    serial = serial_writer(args.serial) if args.serial else None
    return run_install(plan, args, serial=serial)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(helper_main())
