"""Command runner for the install backend: logging, dry-run recording, progress lines."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time

LOG_PATH = "/var/log/altura-installer.log"
CHROOT_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
              "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive",
              "DEBCONF_NONINTERACTIVE_SEEN": "true", "HOME": "/root"}


class StepError(RuntimeError):
    """An install step failed; the message is shown to the user."""


class Runner:
    """Runs (or, with dry_run, only records) the commands of an installation.

    Every command and its output go to the log file. Secrets passed with `input=` are never
    logged. In dry-run mode `commands` collects one string per action ("$ argv" for commands,
    "write PATH" / "symlink" / "remove" for file actions) and nothing on the system changes."""

    def __init__(self, log_path: str | None = LOG_PATH, dry_run: bool = False,
                 emit=None, verbose: bool = False):
        self.dry_run = dry_run
        self.commands: list[str] = []
        self.emit_cb = emit
        self.verbose = verbose
        self._log = None
        if log_path and not dry_run:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            self._log = os.fdopen(fd, "a", encoding="utf-8", buffering=1)
        self.log_path = log_path

    # ---- logging / progress ---------------------------------------------------------------------
    def log(self, text: str):
        line = f"[{time.strftime('%H:%M:%S')}] {text}"
        if self._log:
            self._log.write(line + "\n")
        if self.verbose:
            print(line, file=sys.stderr)

    def emit(self, step: str, fraction: float, message: str, **extra):
        rec = {"step": step, "fraction": round(max(0.0, min(1.0, fraction)), 3), "message": message}
        rec.update(extra)
        self.log(f"progress {json.dumps(rec)}")
        if self.emit_cb:
            try:
                self.emit_cb(rec)
            except OSError as e:  # the window that reads progress went away: the install goes on
                self.log(f"progress line not delivered: {e}")

    def close(self):
        if self._log:
            self._log.close()
            self._log = None

    # ---- commands ---------------------------------------------------------------------------------
    def run(self, argv, *, input: str | None = None, check: bool = True, chroot: str | None = None,
            capture: bool = False, env: dict | None = None, timeout: float | None = None,
            secret_input: bool = False, dry_output: str = "") -> subprocess.CompletedProcess:
        argv = [str(a) for a in argv]
        full = (["chroot", chroot] + argv) if chroot else argv
        shown = " ".join(shlex.quote(a) for a in full)
        if input is not None and not secret_input:
            shown += f"  <<< {input.strip()[:200]!r}"
        elif input is not None:
            shown += "  <<< (hidden)"
        self.commands.append("$ " + shown)
        self.log("$ " + shown)
        if self.dry_run:
            return subprocess.CompletedProcess(full, 0, dry_output, "")
        run_env = dict(os.environ)
        if chroot:
            run_env = dict(CHROOT_ENV)
        if env:
            run_env.update(env)
        try:
            r = subprocess.run(full, input=input, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT if not capture else subprocess.PIPE,
                               env=run_env, timeout=timeout, check=False)
        except FileNotFoundError:
            self.log(f"  command not found: {full[0]}")
            if check:
                raise StepError(f"The program {full[0]} is missing.") from None
            return subprocess.CompletedProcess(full, 127, "", "")
        except subprocess.TimeoutExpired:
            self.log("  timed out")
            if check:
                raise StepError(f"{argv[0]} did not finish in time.") from None
            return subprocess.CompletedProcess(full, 124, "", "")
        out = (r.stdout or "")
        if out.strip():
            for line in out.rstrip().splitlines()[-200:]:
                self.log("  | " + line)
        if capture and r.stderr and r.stderr.strip():
            for line in r.stderr.rstrip().splitlines()[-50:]:
                self.log("  ! " + line)
        if r.returncode != 0:
            self.log(f"  exit status {r.returncode}")
            if check:
                last = (out.strip().splitlines() or (r.stderr or "").strip().splitlines() or [""])[-1]
                raise StepError(f"{argv[0]} failed (exit status {r.returncode}): {last[:300]}")
        return r

    def stream(self, argv, on_line, *, check: bool = True) -> int:
        """Run a long command, calling on_line(text) for each output line/progress update
        (splits on \\r too). Returns the exit status."""
        argv = [str(a) for a in argv]
        shown = " ".join(shlex.quote(a) for a in argv)
        self.commands.append("$ " + shown)
        self.log("$ " + shown)
        if self.dry_run:
            return 0
        try:
            p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 bufsize=0)
        except FileNotFoundError:
            raise StepError(f"The program {argv[0]} is missing.") from None
        buf = b""
        tail = []
        done = False
        try:
            while True:
                chunk = p.stdout.read(4096)
                if not chunk:
                    break
                buf += chunk
                while True:
                    idx = min([i for i in (buf.find(b"\n"), buf.find(b"\r")) if i >= 0], default=-1)
                    if idx < 0:
                        break
                    line, buf = buf[:idx].decode("utf-8", "replace"), buf[idx + 1:]
                    if line.strip():
                        tail.append(line)
                        tail = tail[-30:]
                        try:
                            on_line(line)
                        except OSError as e:  # e.g. the progress reader went away: keep going
                            self.log(f"  (progress line not delivered: {e})")
            done = True
        finally:
            if not done:  # an exception (or KeyboardInterrupt): stop the child before going on,
                # so cleanup does not unmount a target the copy still has open
                self.log(f"  stopping {argv[0]} after an error")
                p.terminate()
                try:
                    p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            p.stdout.close()
        rc = p.wait()
        for line in tail[-15:]:
            self.log("  | " + line)
        if rc != 0:
            self.log(f"  exit status {rc}")
            if check:
                raise StepError(f"{argv[0]} failed (exit status {rc}): {(tail or [''])[-1][:300]}")
        return rc

    # ---- files ------------------------------------------------------------------------------------
    def write_file(self, path: str, content: str, mode: int = 0o644):
        self.commands.append(f"write {path} ({oct(mode)})")
        self.log(f"write {path} ({len(content)} bytes, mode {oct(mode)})")
        if self.dry_run:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".altura-tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, path)

    def remove(self, path: str):
        """Remove a file, symlink or directory tree if it exists."""
        self.commands.append(f"remove {path}")
        if self.dry_run:
            return
        if os.path.islink(path) or os.path.isfile(path):
            os.unlink(path)
            self.log(f"removed {path}")
        elif os.path.isdir(path):
            import shutil
            shutil.rmtree(path)
            self.log(f"removed tree {path}")

    def symlink(self, target: str, path: str):
        self.commands.append(f"symlink {path} -> {target}")
        self.log(f"symlink {path} -> {target}")
        if self.dry_run:
            return
        if os.path.lexists(path):
            os.unlink(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)
