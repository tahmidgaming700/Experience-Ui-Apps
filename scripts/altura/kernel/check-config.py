#!/usr/bin/env python3
"""Check that a kernel .config contains every line of the given config fragments.

Usage: check-config.py <.config> <fragment> [<fragment> ...]
       check-config.py --base-coverage <.config> <base config> <allow-list> <fragment> [...]

"CONFIG_X=value" lines must appear exactly in the .config. "# CONFIG_X is not
set" lines mean CONFIG_X must not be enabled (either the same comment or no
line at all, which is how Kconfig records hidden symbols that are off).
Exit status 0 when everything matches, 1 with a list of mismatches otherwise,
2 on usage errors.

--base-coverage: every option that is enabled (=y or =m) in the base config
(Debian's) must still be enabled in the .config, unless a fragment sets that
option explicitly or the allow-list names it. Allow-list lines are
"CONFIG_X # reason"; "CONFIG_PREFIX_*" matches every symbol with that prefix.
A reason is required for each line. This catches options that "make
olddefconfig" silently dropped (renamed or retyped symbols, new dependencies).
"""
import re
import sys

SET_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")
UNSET_RE = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")


def parse(path):
    """Return {symbol: value or None (not set)} for the lines in a config file."""
    result = {}
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.rstrip("\n")
            match = SET_RE.match(line)
            if match:
                result[match.group(1)] = match.group(2)
                continue
            match = UNSET_RE.match(line)
            if match:
                result[match.group(1)] = None
    return result


def check(config_path, fragment_paths):
    config = parse(config_path)
    problems = []
    for fragment in fragment_paths:
        for symbol, wanted in parse(fragment).items():
            actual = config.get(symbol)
            if wanted is None:
                if actual is not None:
                    problems.append(f"{fragment}: {symbol} must be unset, .config has {symbol}={actual}")
            elif actual != wanted:
                shown = "not set" if actual is None else f"{symbol}={actual}"
                problems.append(f"{fragment}: wanted {symbol}={wanted}, .config has {shown}")
    return problems


def parse_allowlist(path):
    """Return (exact symbols, prefixes) from an allow-list; raise ValueError on a bad line."""
    exact, prefixes = set(), []
    with open(path, encoding="utf-8") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            symbol, sep, reason = line.partition("#")
            symbol = symbol.strip()
            if not sep or not reason.strip() or not re.match(r"^CONFIG_[A-Za-z0-9_]+\*?$", symbol):
                raise ValueError(f"{path}:{number}: expected 'CONFIG_X # reason', got {line!r}")
            if symbol.endswith("*"):
                prefixes.append(symbol[:-1])
            else:
                exact.add(symbol)
    return exact, prefixes


def base_coverage(config_path, base_path, allow_path, fragment_paths):
    config = parse(config_path)
    base = parse(base_path)
    exact, prefixes = parse_allowlist(allow_path)
    explicit = set()
    for fragment in fragment_paths:
        explicit.update(parse(fragment))
    problems = []
    for symbol, value in base.items():
        if value not in ("y", "m") or config.get(symbol) in ("y", "m"):
            continue
        if symbol in explicit or symbol in exact or any(symbol.startswith(p) for p in prefixes):
            continue
        shown = "not set" if config.get(symbol) is None else f"{symbol}={config[symbol]}"
        problems.append(f"{symbol}={value} in {base_path} but {shown} in {config_path}")
    return problems


def main_base_coverage(args):
    if len(args) < 4:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        problems = base_coverage(args[0], args[1], args[2], args[3:])
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    for problem in problems:
        print("LOST " + problem, file=sys.stderr)
    if problems:
        print(f"{len(problems)} option(s) enabled in the base config were dropped; fix the fragments or add "
              f"them with a reason to {args[2]}", file=sys.stderr)
        return 1
    print("every option enabled in the base config is still enabled (or allow-listed / set by a fragment)")
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "--base-coverage":
        return main_base_coverage(argv[2:])
    if len(argv) < 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    problems = check(argv[1], argv[2:])
    for problem in problems:
        print("MISSING " + problem, file=sys.stderr)
    if problems:
        print(f"{len(problems)} required option(s) did not end up in {argv[1]}", file=sys.stderr)
        return 1
    count = sum(len(parse(f)) for f in argv[2:])
    print(f"all {count} required options are set as requested")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
