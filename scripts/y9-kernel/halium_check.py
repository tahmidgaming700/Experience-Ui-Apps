#!/usr/bin/env python3
"""Run Halium's check-kernel-config on a kernel .config and apply our allow-list.

The vendored checker (scripts/y9-kernel/check-kernel-config, Halium halium-boot
halium-9.0 @ 8656205f5fe4cd5a34cc12b9c1bf0d02945586e4) always exits 0, so its
output is parsed: every line it prints in red is a finding. A finding for an
option that is not in mobile/y9-kernel/halium-check-allow.txt fails; an allow-list
entry that the checker no longer reports gives a warning (so the list does not
go stale). The report is written to --out (halium-check.txt).

Usage:
  halium_check.py --config config-4.9.148-altura-os --out halium-check.txt
                  [--allow mobile/y9-kernel/halium-check-allow.txt] [--checker FILE]
Exit status 0 when there are no new findings, 1 otherwise.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DEFAULT_CHECKER = os.path.join(HERE, "check-kernel-config")
DEFAULT_ALLOW = os.path.join(REPO, "mobile", "y9-kernel", "halium-check-allow.txt")
UPSTREAM_SHA256 = "e02d3dec4ff0fff938ca1eced174cdb4732a78bf02e462f10326346bbad3f214"
HEADER_BEGIN = "# ---- vendored header begin"
HEADER_END = "# ---- vendored header end"
RED = "\x1b[31m"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
OPTION = re.compile(r"\bCONFIG_[A-Z0-9_]+\b")
ALLOW_LINE = re.compile(r"^(CONFIG_[A-Z0-9_]+) {2,}(\S.*)$")


def upstream_bytes(path):
    """The checker without our vendored header (what upstream ships)."""
    out, skip = [], False
    with open(path, "rb") as f:
        for line in f.read().splitlines(keepends=True):
            text = line.decode("utf-8", "replace")
            if text.startswith(HEADER_BEGIN):
                skip = True
                continue
            if skip:
                if text.startswith(HEADER_END):
                    skip = False
                continue
            out.append(line)
    return b"".join(out)


def verify_checker(path):
    got = hashlib.sha256(upstream_bytes(path)).hexdigest()
    if got != UPSTREAM_SHA256:
        raise SystemExit("ERROR: %s is not the pinned Halium checker (sha256 %s, want %s)"
                         % (path, got, UPSTREAM_SHA256))


def parse_allow(text):
    """Return {option: reason}; raise ValueError on a malformed line."""
    allow = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        m = ALLOW_LINE.match(line.rstrip())
        if not m:
            raise ValueError("allow-list line %d is not 'CONFIG_OPTION  reason': %r" % (n, line))
        if m.group(1) in allow:
            raise ValueError("allow-list line %d repeats %s" % (n, m.group(1)))
        allow[m.group(1)] = m.group(2)
    return allow


def parse_findings(output):
    """Return [(option, message)] for the lines the checker prints in red."""
    findings = []
    for raw in output.splitlines():
        if RED not in raw:
            continue
        msg = ANSI.sub("", raw).strip()
        m = OPTION.search(msg)
        if not m:
            continue  # the red summary line ("found N errors") names no option
        findings.append((m.group(0), msg))
    return findings


def compare(findings, allow):
    """Return (new findings, stale allow-list options)."""
    seen = {opt for opt, _ in findings}
    new = [(opt, msg) for opt, msg in findings if opt not in allow]
    stale = sorted(opt for opt in allow if opt not in seen)
    return new, stale


def run_checker(checker, config):
    # The checker only reads the file without -w; give it a copy all the same.
    with tempfile.TemporaryDirectory() as d:
        copy = os.path.join(d, "config")
        shutil.copyfile(config, copy)
        r = subprocess.run(["bash", checker, copy], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, check=False)
    out = r.stdout.decode("utf-8", "replace")
    if "Checking config file for Halium specific config options" not in out:
        raise SystemExit("ERROR: the Halium checker did not run:\n" + out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow", default=DEFAULT_ALLOW)
    ap.add_argument("--checker", default=DEFAULT_CHECKER)
    args = ap.parse_args(argv)

    verify_checker(args.checker)
    with open(args.allow, encoding="utf-8") as f:
        allow = parse_allow(f.read())
    output = run_checker(args.checker, args.config)
    findings = parse_findings(output)
    new, stale = compare(findings, allow)

    lines = ["Halium check-kernel-config (halium-9.0 @ 8656205f5fe4cd5a34cc12b9c1bf0d02945586e4)",
             "config: %s" % os.path.basename(args.config),
             "findings: %d (options: %d), allowed: %d, new: %d, stale allow-list entries: %d"
             % (len(findings), len({o for o, _ in findings}), len(findings) - len(new),
                len(new), len(stale)),
             ""]
    for opt, msg in findings:
        if opt in allow:
            lines.append("allowed  %s  (%s)" % (msg, allow[opt]))
        else:
            lines.append("NEW      %s" % msg)
    for opt in stale:
        lines.append("WARN     allow-list entry %s is no longer reported" % opt)
    report = "\n".join(lines) + "\n"
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report)
    print(report, end="")
    if new:
        print("halium check: FAILED (%d new finding(s); fix the config or add a reason to %s)"
              % (len(new), os.path.relpath(args.allow, REPO)))
        return 1
    print("halium check: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
