"""Pure logic behind Altura OS Settings: parsers, argv builders, validators. No GTK imports here.

Every external command goes through a Runner, so tests can replace it with a fake.
"""
import os
import subprocess


class Result:
    __slots__ = ("rc", "out", "err")

    def __init__(self, rc, out="", err=""):
        self.rc, self.out, self.err = rc, out, err

    @property
    def ok(self):
        return self.rc == 0

    def __repr__(self):
        return f"Result({self.rc!r}, {self.out[:40]!r}, {self.err[:40]!r})"


def child_env(env=None):
    """Environment for programs we start: without the shell's gtk4-layer-shell LD_PRELOAD."""
    env = dict(os.environ if env is None else env)
    marker = env.pop("ALTURA_LAYER_SHELL_PRELOADED", None)
    if marker and env.get("LD_PRELOAD"):
        rest = [p for p in env["LD_PRELOAD"].split(":") if p and p != marker]
        if rest:
            env["LD_PRELOAD"] = ":".join(rest)
        else:
            env.pop("LD_PRELOAD")
    return env


class Runner:
    """Runs argv lists (never a shell). Replace with a fake in tests."""

    def run(self, argv, input_text=None, timeout=60, env=None):
        try:
            p = subprocess.run(list(argv), input=input_text, capture_output=True, text=True, timeout=timeout,
                               env=child_env(env), stdin=None if input_text is not None else subprocess.DEVNULL)
        except FileNotFoundError:
            return Result(127, "", f"{argv[0]}: not installed")
        except subprocess.TimeoutExpired:
            return Result(124, "", f"{argv[0]}: timed out")
        except OSError as exc:
            return Result(126, "", f"{argv[0]}: {exc}")
        return Result(p.returncode, p.stdout or "", p.stderr or "")

    def stream(self, argv, on_line, timeout=3600, env=None):
        """Run argv, calling on_line(text) for every output line (stdout+stderr). Returns Result."""
        try:
            p = subprocess.Popen(list(argv), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 stdin=subprocess.DEVNULL, env=child_env(env), bufsize=1)
        except OSError as exc:
            return Result(127, "", f"{argv[0]}: {exc}")
        lines = []
        for line in p.stdout:
            line = line.rstrip("\n")
            lines.append(line)
            on_line(line)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            rc = 124
        return Result(rc, "\n".join(lines), "")

    def spawn(self, argv, env=None):
        """Start a program detached from us. Returns True if it started."""
        try:
            subprocess.Popen(list(argv), env=child_env(env), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError:
            return False


DEFAULT = Runner()


def read_text(path, limit=1 << 20, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return default


def home(env=None):
    env = os.environ if env is None else env
    return env.get("HOME") or os.path.expanduser("~")


def config_home(env=None):
    env = os.environ if env is None else env
    return env.get("XDG_CONFIG_HOME") or os.path.join(home(env), ".config")
