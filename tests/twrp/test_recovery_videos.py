#!/usr/bin/env python3
"""Internet Recovery, Videos (phase 3): the video player rvplay, the launcher's media/probe/mixer
apps, the engine steps video_get / videos_remove and "app videos", the theme pages and the
Recovery Apps bundle v2 build. Nothing here runs on a phone.

Optional, for a PC with the pinned sources built:
  RVPLAY=/path/to/rvplay                    a native rvplay (twrp/inetrec/apps/rvplay/build-rvplay.sh)
  RECOVERY_APPS_BUNDLE_V2=/path/recovery-apps-v2-<sha12>.tar.xz   a bundle made by build-apps.sh
"""
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
INETREC = os.path.join(REPO, "twrp", "inetrec")
APPS = os.path.join(INETREC, "apps")
FBKIT = os.path.join(APPS, "fbkit")
RVDIR = os.path.join(APPS, "rvplay")
ENGINE = os.path.join(INETREC, "ramdisk", "inetrec", "bin", "inetrec")
MIXER_FILE = os.path.join(INETREC, "ramdisk", "inetrec", "etc", "mixer-jkm.txt")
THEME = os.path.join(INETREC, "theme", "inetrec.xml")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-recovery-apps.yml")
BUILD_APPS = os.path.join(REPO, "scripts", "inetrec", "build-apps.sh")
BUILD_RV = os.path.join(RVDIR, "build-rvplay.sh")
CLIP = os.path.join(HERE, "fixtures", "rvplay", "bars-vp9-opus.webm")
PREFIX = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/"
BUSYBOX = shutil.which("busybox")
JQ = shutil.which("jq")
CC = shutil.which("gcc") or shutil.which("cc")
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
RVPLAY = os.environ.get("RVPLAY", "")
NOPLAYER = "Update the recovery: the video player is not in this download yet."
NOTE = ("Direct video links and files on your microSD card. Video-site pages do not play. "
        "Sound is usually not available in recovery.")


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pack = load(os.path.join(REPO, "scripts", "inetrec", "pack_inetrec.py"), "pack_inetrec_videos")
tv = load(os.path.join(REPO, "scripts", "twrp", "twres_validate.py"), "twres_validate_videos")
# the browser tests' fixtures (a module object only: its test classes are not collected again here)
apps_t = load(os.path.join(HERE, "test_recovery_apps.py"), "recovery_apps_fixtures")


# ------------------------------------------------------------------ sources and build

class PlayerSource(unittest.TestCase):
    def test_ffmpeg_is_an_offline_lgpl_decoder_build(self):
        src = slurp(BUILD_RV)
        conf = re.search(r'FFMPEG_CONFIGURE="(.*?)"\n', src, re.S).group(1).replace("\\\n", " ")
        flags = conf.split()
        for need in ("--disable-everything", "--disable-network", "--disable-autodetect", "--disable-programs",
                     "--enable-small", "--enable-swscale", "--enable-swresample", "--disable-avdevice",
                     "--disable-avfilter"):
            self.assertIn(need, flags)
        for bad in ("--enable-gpl", "--enable-nonfree", "--enable-version3", "--enable-network"):
            self.assertNotIn(bad, flags)
        self.assertNotIn("--enable-protocol", conf)
        opts = dict(f.split("=", 1) for f in flags if "=" in f)
        self.assertEqual(set(opts["--enable-demuxer"].split(",")), {"mov", "matroska", "mp3", "ogg", "wav"})
        dec = set(opts["--enable-decoder"].split(","))
        self.assertTrue({"h264", "vp9", "vp8", "aac", "opus", "mp3float", "vorbis"} <= dec)
        self.assertFalse({"hevc", "av1", "mpeg4"} & dec)          # HEVC dropped (patent pool)
        self.assertTrue(all(d.startswith("pcm_") for d in dec - {"h264", "vp9", "vp8", "aac", "opus", "mp3float", "vorbis"}))
        # the licence is checked from configure's own output, and kept for the relink files
        self.assertIn("^License: LGPL version 2.1 or later", src)
        self.assertIn("RELINK.txt", src)
        # the recorded configure line is the whole configuration: no flags from the environment,
        # and the relink steps name the patch
        self.assertIn('CFLAGS="" CPPFLAGS="" LDFLAGS="" \\\n      "$FF/configure"', src)
        self.assertIn("CFLAGS= CPPFLAGS= LDFLAGS= configure --prefix=<prefix>", src)
        relink = src[src.index('cat > "$R/RELINK.txt"'):]
        self.assertIn("apply\n   twrp/inetrec/apps/rvplay/ffmpeg-h264-without-hevc.patch first", relink)
        # the player opens no sound device itself: tinyalsa's open() is renamed
        self.assertIn('"$OBJCOPY" --redefine-sym "$opens=rva_dev_open" "$R/tinyalsa-pcm_hw.o"', src)
        # the one FFmpeg patch only adds an object file to the H.264 build
        patch = slurp(os.path.join(RVDIR, "ffmpeg-h264-without-hevc.patch"))
        changed = [x for x in patch.splitlines() if x[:1] in ("+", "-") and not x.startswith(("+++", "---"))]
        self.assertEqual(len(changed), 2, changed)
        self.assertEqual(changed[0].replace("-", "+", 1) + " aom_film_grain.o", changed[1])

    def test_bundle_v2_pins_and_gates(self):
        src = slurp(BUILD_APPS)
        self.assertIn("\nBUNDLE_VERSION=2\n", src)
        self.assertIn("\nMAX_XZ=12582912 ", src)
        self.assertIn("FFMPEG_V=7.1.1\n", src)
        self.assertIn("FFMPEG_SHA=733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1\n", src)
        self.assertIn("TINYALSA_V=2.0.0\n", src)
        self.assertIn("TINYALSA_SHA=573ae0b2d3480851c1d2a12503ead2beea27f92d44ed47b74b553ba947994ef1\n", src)
        self.assertIn('fetch "ffmpeg-$FFMPEG_V.tar.xz" "$FFMPEG_URL" "$FFMPEG_SHA"', src)
        self.assertIn('fetch "tinyalsa-$TINYALSA_V.tar.gz" "$TINYALSA_URL" "$TINYALSA_SHA"', src)
        self.assertIn('build-rvplay.sh" ', src)
        self.assertRegex(src, r'"\$W/rv" "\$W/rvplay" static\n')
        # licences in the bundle, checked by the gate
        for lic in ("LGPL-2.1", "ffmpeg-LICENSE", "ffmpeg-configure", "tinyalsa-NOTICE"):
            self.assertRegex(src, rf"\b{lic}\b.*; do|\b{lic} ")
        self.assertIn('cp "$W/b/ffmpeg-$FFMPEG_V/COPYING.LGPLv2.1" "$L/LGPL-2.1.txt"', src)
        self.assertIn('cp "$W/b/tinyalsa-$TINYALSA_V/NOTICE" "$L/tinyalsa-NOTICE.txt"', src)
        # the corresponding source: upstream tarballs (all of $W/src), the relink files, the clip
        self.assertIn('cp -R "$W/rv/relink" "$W/srcpkg/$ID-sources/experience-ui-apps/relink"', src)
        self.assertIn("tests/twrp/fixtures/rvplay", src)
        # the gate probes and decodes every committed clip on a fake framebuffer, checks colours
        self.assertIn('"$S/bin/rvplay" --selftest "$FIX/$clip" --at 1.0', src)
        self.assertIn('[ "$got" = "HLL LHL LLH HHH LLL LLL" ]', src)
        table = src[src.index("<<'CLIPS'\n") + 10:src.index("\nCLIPS\n")].splitlines()
        clips = sorted(x.split("|")[0] for x in table)
        self.assertEqual(clips, sorted(n for n in os.listdir(os.path.dirname(CLIP)) if not n.startswith(".")))
        for row in table:
            self.assertEqual(len(row.split("|")), 5, row)
        # exactly the promised demuxers/decoders in the built binary, no HEVC
        self.assertIn("--enable-decoder=h264,vp9,vp8,aac,opus,mp3float,vorbis,pcm_s16le,", src)
        self.assertIn("grep -Eqi -- 'hevc|h265'", src)
        # the player and launcher tests run on the built rvplay as root; a skip fails the build
        self.assertIn("python3 -m unittest -v test_recovery_videos.PlayerBinary test_recovery_videos.Launcher", src)
        self.assertIn("grep -q 'skipped'", src)
        self.assertIn("licence LGPL version 2.1 or later", src)
        self.assertIn("for b in netsurf-fb rapp-run fbprobe rvplay; do", src)

    def test_workflow_builds_and_checks_v2_add_only(self):
        wf = slurp(WORKFLOW)
        v = re.search(r'\n  APPS_VERSION: "(\d+)"\n', wf).group(1)
        self.assertEqual(v, re.search(r"\nBUNDLE_VERSION=(\d+)\n", slurp(BUILD_APPS)).group(1))
        self.assertNotIn("recovery-apps-v1-", wf)
        self.assertIn('"recovery-apps-v$APPS_VERSION"-*', wf)
        for f in ("root/bin/rvplay", "root/licenses/LGPL-2.1.txt", "root/licenses/ffmpeg-LICENSE.txt",
                  "root/licenses/ffmpeg-configure.txt", "root/licenses/tinyalsa-NOTICE.txt"):
            self.assertIn(f, wf)
        for f in ("upstream/ffmpeg-7.1.1.tar.xz", "upstream/tinyalsa-2.0.0.tar.gz", "experience-ui-apps/relink/RELINK.txt"):
            self.assertIn(f, wf)
        self.assertIn("-p 'test_recovery_videos.py'", wf)
        self.assertIn("bash scripts/ci/publish-assets-addonly.sh", wf)

    def test_no_guessed_mixer_route_is_shipped(self):
        # sound needs a mixer file with the phone's exact control names; none is known yet
        self.assertFalse(os.path.exists(MIXER_FILE), "a mixer file needs the exact names from a hardware report")
        engine = slurp(ENGINE)
        self.assertIn('MIXER="$R/etc/mixer-jkm.txt"', engine)
        rr = slurp(os.path.join(FBKIT, "rapp-run.c"))
        self.assertIn('#define RAPP_MIXER "/inetrec/etc/mixer-jkm.txt"', rr)
        au = slurp(os.path.join(RVDIR, "rvaudio.c")) + slurp(os.path.join(RVDIR, "rvaudio.h"))
        self.assertIn("RVA_HARD_CAP 70", au)

    def test_branding_and_licence_headers(self):
        for name in ("rvplay.c", "rvdraw.c", "rvdraw.h", "rvaudio.c", "rvaudio.h", "rvfont-gen.c"):
            text = slurp(os.path.join(RVDIR, name))
            self.assertIn("SPDX-License-Identifier: MIT", text.splitlines()[0] + text.splitlines()[1], name)
        for p in [os.path.join(RVDIR, n) for n in os.listdir(RVDIR)] + [THEME, ENGINE, BUILD_APPS, WORKFLOW,
                                                                        os.path.join(FBKIT, "rapp-run.c")]:
            if p.endswith((".c", ".h", ".sh", ".patch", ".xml", ".yml")) or p == ENGINE:
                self.assertEqual(pack.branding_problems(slurp(p)), [], p)


# ------------------------------------------------------------------ the launcher: videos, probe, mixer

STUB_APP = """#!/bin/sh
PATH=/usr/bin:/bin
{ echo "ids $(id -u) $(id -g) $(id -G)"
  grep -E '^Groups' /proc/self/status
  grep -E 'Max processes' /proc/self/limits
  ls /proc/self/fd | sort -n | tr '\\n' ' '; echo
  for fd in $(ls /proc/$$/fd | sort -n); do
    [ "$fd" -ge 3 ] 2>/dev/null && [ "$fd" -lt 100 ] || continue
    printf 'fd %s %s flags %s\\n' "$fd" "$(readlink /proc/$$/fd/$fd)" "$(sed -n 's/^flags:[[:space:]]*//p' /proc/$$/fdinfo/$fd)"
  done
  env | grep '^RAPP_' | sort
  echo "args $*"
  [ "$1" = --probe-fd ] && echo "stdin $(head -c 20 <&0)"; } > "$REPORT"
exit 0
"""


@unittest.skipUnless(CC, "no C compiler")
class Launcher(unittest.TestCase):
    """rapp-run built with test paths; bin/rvplay is a script that reports what it got."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rapp-run-v-")
        os.chmod(self.d, 0o755)
        d = self.d
        self.root, self.home, self.inp = d + "/root", d + "/home", d + "/input"
        self.ram, self.sd, self.mixer = d + "/tmp/inetrec/media", d + "/sd/InternetRecovery/media", d + "/etc/mixer.txt"
        self.snd = d + "/snd"
        for p in (self.root + "/bin", self.inp, self.ram, self.sd, d + "/etc", self.snd):
            os.makedirs(p)
        for p in (self.root, self.root + "/bin", d + "/tmp", d + "/tmp/inetrec", self.ram, d + "/sd",
                  d + "/sd/InternetRecovery", self.sd, d + "/etc"):
            os.chmod(p, 0o755)
        with open(d + "/fb", "wb") as f:
            f.write(b"\0" * 4096)
        open(self.inp + "/event0", "w").close()
        self.exe = d + "/rapp-run"
        defs = [f'-DRAPP_ROOT="{self.root}"', f'-DRAPP_HOME="{self.home}"', f'-DRAPP_FB_DEV1="{d}/fb"',
                f'-DRAPP_FB_DEV2="{d}/nofb"', f'-DRAPP_INPUT_DIR="{self.inp}"', "-DRAPP_ACCEPT_NON_EVDEV",
                f'-DRAPP_MEMINFO="{d}/meminfo"', f'-DRAPP_MEDIA_RAM="{self.ram}"', f'-DRAPP_MEDIA_SD="{self.sd}"',
                f'-DRAPP_MIXER="{self.mixer}"', f'-DRAPP_SND_DIR="{self.snd}"']
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror"] + defs + ["-o", self.exe, os.path.join(FBKIT, "rapp-run.c")],
                       check=True, capture_output=True)
        self.report = d + "/report"
        p = self.root + "/bin/rvplay"
        with open(p, "w") as f:
            f.write(STUB_APP.replace("$REPORT", self.report))
        os.chmod(p, 0o755)
        if IS_ROOT:
            os.makedirs(self.home)
            os.chown(self.home, 10000, 10000)
            os.chmod(self.home, 0o700)
            os.chmod(d, 0o755)
            # the report is written by uid 10000
            open(self.report, "w").close()
            os.chown(self.report, 10000, 10000)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_rr(self, *args, stdin=None):
        return subprocess.run([self.exe] + list(args), capture_output=True, text=True, timeout=30, stdin=stdin,
                              env={"PATH": "/usr/bin:/bin"})

    def media(self, where, name, data=b"x"):
        p = os.path.join(where, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_options_are_fixed_words_per_app(self):
        for args in (("browser", "--sd"), ("browser", "--audio"), ("videos", "--sd", "--sd"), ("videos", "--sd=1"),
                     ("probe", "--audio"), ("probe", "--refresh=pan"), ("mixer", "--sd"), ("videos", "--check"),
                     ("mixer", "--check", "--check"), ("mixer", "--apply", "--restore"), ("mixer", "--audio"),
                     ("videos", "--apply"), ("videos", "--restore"), ("probe", "--restore"), ("videos", "/etc/passwd")):
            self.assertEqual(self.run_rr(*args).returncode, 64, args)

    @unittest.skipUnless(IS_ROOT, "needs root (the launcher only runs as root)")
    def test_videos_gets_read_only_media_fds_and_no_groups(self):
        self.media(self.ram, "b-download.webm", b"RAM1")
        self.media(self.ram, "a-download.mp4", b"RAM0")
        self.media(self.ram, "notes.txt")                       # not media: not counted
        self.media(self.ram, "bad name!.mkv")                   # media, refused name: skipped
        self.media(self.ram, "-rf.mp4")
        self.media(self.ram, ".hidden.mp4")                     # hidden: not counted
        os.symlink("/etc/shadow", os.path.join(self.ram, "link.mp4"))   # a symlink is never followed
        os.mkfifo(os.path.join(self.ram, "fifo.webm"))
        os.mkdir(os.path.join(self.ram, "dir.mkv"))
        self.media(self.sd, "Guide.webm", b"SD0")
        r = self.run_rr("videos")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("ids 10000 10000 10000\n", rep)            # no inet, no audio group
        self.assertRegex(rep, r"Groups:\s*\n")
        self.assertRegex(rep, r"Max processes\s+24\s+24")
        self.assertIn("args --player\n", rep)
        self.assertIn("RAPP_MEDIA_NAMES=m:a-download.mp4/m:b-download.webm\n", rep)
        self.assertIn("RAPP_MEDIA_FDS=5,6\n", rep)               # fb 3, input 4, then the media
        self.assertIn("RAPP_MEDIA_SKIPPED=5\n", rep)
        self.assertIn("RAPP_FB_FD=3\n", rep)
        self.assertIn("RAPP_INPUT_FDS=4\n", rep)
        fds = {fd: path for fd, path, _flags in re.findall(r"^fd (\d+) (\S+) flags (\d+)$", rep, re.M)}
        self.assertEqual(fds["5"], os.path.join(self.ram, "a-download.mp4"))
        self.assertEqual(fds["6"], os.path.join(self.ram, "b-download.webm"))
        for fd in ("5", "6"):
            flags = int(re.search(rf"^fd {fd} \S+ flags (\d+)$", rep, re.M).group(1), 8)
            self.assertEqual(flags & 0o3, os.O_RDONLY)
        self.assertNotIn("/etc/shadow", rep)
        self.assertNotIn("Guide.webm", rep)                      # the card only with --sd
        r = self.run_rr("videos", "--sd")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("RAPP_MEDIA_NAMES=m:a-download.mp4/m:b-download.webm/s:Guide.webm\n", rep)
        self.assertIn("RAPP_MEDIA_FDS=5,6,7\n", rep)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_media_folder_behind_a_symlink_is_not_read(self):
        shutil.rmtree(self.sd)
        os.symlink(self.ram, self.sd)
        self.media(self.ram, "x.webm")
        r = self.run_rr("videos", "--sd")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("RAPP_MEDIA_NAMES=m:x.webm\n", slurp(self.report))

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_at_most_40_media_files(self):
        for i in range(45):
            self.media(self.ram, f"v{i:02d}.webm")
        r = self.run_rr("videos")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        names = re.search(r"^RAPP_MEDIA_NAMES=(.*)$", rep, re.M).group(1).split("/")
        self.assertEqual(len(names), 40)
        self.assertIn("RAPP_MEDIA_SKIPPED=5\n", rep)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_audio_hands_over_only_the_playback_device_and_no_group(self):
        r = self.run_rr("videos", "--audio")
        self.assertEqual(r.returncode, 70, r.stderr)              # no mixer file: not started
        with open(self.mixer, "w") as f:
            f.write("card=0\ndevice=2\nvolume_cap=50\nset Speaker Switch=1\n")
        os.chmod(self.mixer, 0o644)
        # no such playback device: the player starts muted
        r = self.run_rr("videos", "--audio")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no sound", r.stderr)
        rep = slurp(self.report)
        self.assertIn("args --player\n", rep)
        self.assertNotIn("RAPP_PCM_FD", rep)
        # a plain file or a symlink in its place is not a sound device
        open(self.snd + "/pcmC0D2p", "w").close()
        self.run_rr("videos", "--audio")
        self.assertNotIn("RAPP_PCM_FD", slurp(self.report))
        os.remove(self.snd + "/pcmC0D2p")
        os.symlink("/dev/null", self.snd + "/pcmC0D2p")
        self.run_rr("videos", "--audio")
        self.assertNotIn("RAPP_PCM_FD", slurp(self.report))
        os.remove(self.snd + "/pcmC0D2p")
        # the device of the file's card= and device=: opened by root, handed over as one fd
        os.mknod(self.snd + "/pcmC0D2p", 0o600 | stat.S_IFCHR, os.makedev(1, 3))   # root-only
        os.mknod(self.snd + "/controlC0", 0o600 | stat.S_IFCHR, os.makedev(1, 3))
        r = self.run_rr("videos", "--audio")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("ids 10000 10000 10000\n", rep)           # no audio group: no mixer access
        self.assertRegex(rep, r"Groups:\s*\n")
        self.assertIn(f"args --player --audio {self.mixer}\n", rep)
        self.assertIn("RAPP_PCM_FD=5\n", rep)                   # fb 3, input 4, then the device
        fds = {fd: (path, int(flags, 8)) for fd, path, flags in re.findall(r"^fd (\d+) (\S+) flags (\d+)$", rep, re.M)}
        self.assertEqual(fds["5"][0], self.snd + "/pcmC0D2p")
        self.assertEqual(fds["5"][1] & 0o3, os.O_RDWR)
        self.assertTrue(fds["5"][1] & os.O_NONBLOCK)
        self.assertNotIn("controlC0", rep)                        # never the mixer device
        os.chmod(self.mixer, 0o666)                              # writable by others: refused
        self.assertEqual(self.run_rr("videos", "--audio").returncode, 70)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_probe_reads_only_its_stdin_file(self):
        p = self.media(self.d, "dl.part", b"MEDIA-BYTES-HERE")
        with open(p, "rb") as f:
            r = self.run_rr("probe", stdin=f)
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("ids 10000 10000 10000\n", rep)
        self.assertIn("args --probe-fd 0\n", rep)
        self.assertIn("stdin MEDIA-BYTES-HERE\n", rep)
        self.assertRegex(rep, r"\n0 1 2 (\d+ )?\n")                # no screen, no input, no media fds
        self.assertNotIn("RAPP_FB_FD", rep)
        # standard input must be a plain file (not a pipe, a device or a terminal)
        r = subprocess.run([self.exe, "probe"], input="x", capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 70, r.stderr)
        with open("/dev/null") as f:
            self.assertEqual(self.run_rr("probe", stdin=f).returncode, 70)

    @unittest.skipUnless(IS_ROOT and RVPLAY and os.access(RVPLAY, os.X_OK), "needs root and RVPLAY")
    def test_real_probe_as_the_app_user(self):
        shutil.copy(RVPLAY, self.root + "/bin/rvplay")
        os.chmod(self.root + "/bin/rvplay", 0o755)
        part = self.d + "/download.part"
        shutil.copy(CLIP, part)
        os.chmod(part, 0o600)                                    # root's file: read through fd 0 only
        with open(part, "rb") as f:
            r = self.run_rr("probe", stdin=f)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "ok format=matroska,webm ext=webm duration=2.0 video=vp9,320x180 "
                                           "audio=opus,48000Hz,2ch")
        with open(part, "wb") as f:
            f.write(b"<html>" + b"x" * 5000)
        with open(part, "rb") as f:
            r = self.run_rr("probe", stdin=f)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_mixer_apply_and_restore(self):
        with open(self.mixer, "w") as f:
            f.write("card=0\n")
        r = self.run_rr("mixer", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("ids 10000 10000 10000 1005\n", rep)       # the audio group, but no media
        self.assertIn(f"args --mixer-apply {self.mixer}\n", rep)
        self.assertRegex(rep, r"\n0 1 2 (\d+ )?\n")
        saved = self.media(self.d, "mixer.saved", b"int\tSpeaker Volume\t3,3\n")
        with open(saved, "rb") as f:
            r = self.run_rr("mixer", "--restore", stdin=f)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"args --mixer-restore {self.mixer}\n", slurp(self.report))
        # the saved values come from a plain file only
        r = subprocess.run([self.exe, "mixer", "--restore"], input="x", capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 70, r.stderr)

    @unittest.skipUnless(IS_ROOT, "needs root")
    def test_mixer_list_and_check(self):
        r = self.run_rr("mixer")
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = slurp(self.report)
        self.assertIn("ids 10000 10000 10000 1005\n", rep)
        self.assertIn("args --mixer-list\n", rep)
        self.assertRegex(rep, r"\n0 1 2 (\d+ )?\n")
        self.assertEqual(self.run_rr("mixer", "--check").returncode, 70)   # no mixer file
        with open(self.mixer, "w") as f:
            f.write("card=0\n")
        r = self.run_rr("mixer", "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"args --mixer-check {self.mixer}\n", slurp(self.report))


# ------------------------------------------------------------------ engine: app videos, video_get, videos_remove

RAPP_RUN_V = """#!/bin/sh
echo "rapp-run $*" >> "$REPORT.calls"
case "$1" in
  --reap) exit 0 ;;
  probe)
    [ $# = 1 ] || exit 64
    sha256sum | cut -c1-64 > "$REPORT.probe-stdin"
    [ -n "${PROBE_MSG:-}" ] && echo "$PROBE_MSG" >&2
    if [ -n "${PROBE_FLOOD:-}" ]; then
      yes "ok format=matroska,webm ext=webm duration=2.0 video=vp9,320x180" | head -c "$PROBE_FLOOD" || exit 141
    fi
    printf '%s\\n' "${PROBE_OUT:-ok format=matroska,webm ext=webm duration=2.0 video=vp9,320x180 audio=opus,48000Hz,2ch}"
    exit "${PROBE_RC:-0}" ;;
  mixer)
    case "${2:-}" in
      --check) echo "mixer check"; exit "${MIXER_RC:-3}" ;;
      --apply) ls -l "$INETREC_TMP/mixer.saved" > "$REPORT.saved-mode" 2>&1
               printf 'int\\tSpeaker Playback Volume\\t5,5\\nenum\\tSpeaker Route\\tOff\\n'; exit "${APPLY_RC:-0}" ;;
      --restore) cat > "$REPORT.restored"; exit 0 ;;
    esac
    printf '0\\tSpeaker Playback Volume\\n0\\tSpeaker Switch\\n'; exit 0 ;;
  videos|browser|fbprobe)
    echo "rapp-run $*" > "$REPORT"; exit "${STUB_RC:-0}" ;;
esac
exit 64
"""

# curl: the GitHub flow of the browser tests, and a direct-link mode for "-K <config>"
VIDEO_CURL = """#!/bin/sh
case " $* " in *" -K "*) ;; *) exec "$FAKE_DIR/curl-gh" "$@" ;; esac
echo "curl $*" >> "$FAKE_DIR/curl.log"
cfg=""; out=""; max=""; proto=""; predir=""
while [ $# -gt 0 ]; do
  case "$1" in
    -K) cfg=$2; shift ;;
    -o) out=$2; shift ;;
    --max-filesize) max=$2; shift ;;
    --proto) proto=$2; shift ;;
    --proto-redir) predir=$2; shift ;;
    --cacert|-A|--connect-timeout|--dns-servers|--dns-interface|--max-redirs|--speed-limit|--speed-time) shift ;;
    -k|--insecure) exit 99 ;;
    *) ;;
  esac
  shift
done
cat "$cfg" > "$FAKE_DIR/curl.cfg"
echo "curl: (6) Could not resolve host: $(sed -n 's|^url = "https://\\([^/"]*\\).*|\\1|p' "$cfg")" >&2
ls -l "$cfg" > "$FAKE_DIR/curl.cfg.mode"
[ "$proto" = "=https" ] || exit 98
case "${VMODE:-ok}" in
  ok) cp "$FAKE_DIR/video" "$out" ;;
  redirect_http) [ "$predir" = "=https" ] && exit 1; cp "$FAKE_DIR/video" "$out" ;;
  big_known) [ -n "$max" ] && exit 63; cp "$FAKE_DIR/video" "$out" ;;
  big_unknown) head -c "$VBIG" /dev/zero > "$out" ;;
  http404) exit 22 ;;
  empty) : > "$out" ;;
esac
exit 0
"""

FAKE_DF = """#!/bin/sh
# df -Pk <dir>: the microSD card or the RAM disk, from the test's numbers
case "$2" in *"/sd/"*) a=${FAKE_DF_SD:-50000000} ;; *) a=${FAKE_DF_TMP:-50000000} ;; esac
echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
echo "fake 99999999 0 $a 0% /x"
"""


class EngineBase(unittest.TestCase):
    """A fake phone for the engine: busybox, jq, fake curl/df, the bundle served as a release asset."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inetrec-videos-")
        t = self.tmp
        self.R, self.T, self.SD, self.F = (os.path.join(t, d) for d in ("root", "tmp", "sd", "fake"))
        self.RAPPS, self.RHOME = t + "/rapps", t + "/rapps-home"
        self.SND = t + "/snd"
        for d in (self.R + "/bin", self.R + "/etc", self.SD + "/InternetRecovery", self.F + "/assets", self.T,
                  t + "/sys/proc/asound", self.SND):
            os.makedirs(d)
        os.symlink(BUSYBOX, self.R + "/bin/busybox")
        os.symlink(JQ, self.R + "/bin/jq")
        for path, body in ((self.R + "/bin/curl", VIDEO_CURL), (self.F + "/curl-gh", apps_t.FAKE_CURL)):
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, 0o755)
        for name, body in (("cacert.pem", "x\n"), ("build-epoch", "0\n"), ("version", "test\n")):
            with open(self.R + "/etc/" + name, "w") as f:
                f.write(body)
        with open(self.T + "/iface", "w") as f:
            f.write("wlan0\n")
        with open(self.T + "/dns", "w") as f:
            f.write("192.0.2.53\n")
        self.meminfo(2100000)
        with open(t + "/sys/proc/asound/cards", "w") as f:
            f.write(" 0 [hi6555c        ]: test card\n")
        self.video = b"GOODVIDEO" * 1000
        with open(self.F + "/video", "wb") as f:
            f.write(self.video)
        self.run_engine("status")                          # makes $T/bbin
        p = os.path.join(self.T, "bbin", "df")
        os.remove(p)
        with open(p, "w") as f:
            f.write(FAKE_DF)
        os.chmod(p, 0o755)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def meminfo(self, avail_kb):
        with open(self.tmp + "/sys/proc/meminfo", "w") as f:
            f.write(f"MemTotal: 3800000 kB\nMemAvailable: {avail_kb} kB\n")

    def entries(self, player=True):
        e = [x for x in apps_t.good_entries() if x[0] != "root/bin/rapp-run"]
        e.append(("root/bin/rapp-run", "file", RAPP_RUN_V.encode(), 0o755))
        if player:
            e.append(("root/bin/rvplay", "file", b"\x7fELF fake player", 0o755))
        return e

    def publish(self, version=2, player=True):
        bundle = apps_t.make_bundle(self.entries(player))
        sha = hashlib.sha256(bundle).hexdigest()
        name = f"recovery-apps-v{version}-{sha[:12]}.tar.xz"
        with open(os.path.join(self.F, "assets", name), "wb") as f:
            f.write(bundle)
        with open(self.R + "/etc/apps.lock", "w") as f:
            f.write(f"format=1\nstatus=published\nversion={version}\nname={name}\n"
                    f"url={PREFIX}jkm-lx2-recovery-apps/{name}\nbytes={len(bundle)}\nsha256={sha}\nunpacked_bytes=1000000\n")

    def env(self, **extra):
        e = {"PATH": "/usr/bin:/bin", "INETREC_ROOT": self.R, "INETREC_TMP": self.T, "INETREC_SD": self.SD,
             "INETREC_NO_SETTIME": "1", "INETREC_NO_MOUNT": "1", "FAKE_DIR": self.F,
             "INETREC_RAPPS": self.RAPPS, "INETREC_RAPPS_HOME": self.RHOME, "INETREC_SND": self.SND,
             "INETREC_SYSROOT": self.tmp + "/sys", "REPORT": self.tmp + "/report", "HOME_DIR": self.RHOME}
        e.update(extra)
        return e

    def run_engine(self, *args, **extra):
        return subprocess.run([BUSYBOX, "sh", ENGINE] + list(args), env=self.env(**extra), capture_output=True,
                              text=True, timeout=120)

    def step(self, name, **extra):
        r = self.run_engine("run", name, **extra)
        return r, r.stdout + r.stderr

    def out(self, name):
        try:
            return slurp(f"{self.T}/vars/{name}.out").rstrip("\n")
        except FileNotFoundError:
            return None

    def ready(self, version=2, player=True):
        self.publish(version, player)
        r, ui = self.step("apps_get")
        self.assertEqual(r.returncode, 0, ui)
        for f in ("curl.log", "curl.cfg"):
            if os.path.exists(os.path.join(self.F, f)):
                os.remove(os.path.join(self.F, f))

    def get(self, url, **extra):
        os.makedirs(self.T + "/vars", exist_ok=True)
        with open(self.T + "/vars/tw_inetrec_vurl", "w") as f:
            f.write(url)
        return self.step("video_get", **extra)

    def media_files(self, where):
        d = self.SD + "/InternetRecovery/media" if where == "sd" else self.T + "/media"
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def calls(self):
        p = self.tmp + "/report.calls"
        return slurp(p).splitlines() if os.path.exists(p) else []



@unittest.skipUnless(BUSYBOX and JQ, "busybox and jq needed")
class EngineVideos(EngineBase):
    def test_states(self):
        self.publish(version=1)
        self.run_engine("boot")
        self.assertEqual(self.out("tw_inetrec_videos"), "noplayer")     # the v1 download has no player
        self.publish(version=2)
        self.run_engine("boot")
        self.assertEqual(self.out("tw_inetrec_videos"), "get")
        self.assertEqual(self.out("tw_inetrec_vwhere"), "sd")
        r, ui = self.step("apps_get")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_videos"), "ready")         # apps_get reports it too
        self.assertEqual(self.out("tw_inetrec_vram"), "")
        shutil.copy(pack.APPS_LOCK, self.R + "/etc/apps.lock")           # the committed (v1) pin
        self.run_engine("boot")
        lock = pack.parse_apps_lock(slurp(pack.APPS_LOCK))
        want = "unpublished" if lock["status"] == "unpublished" else ("noplayer" if int(lock["version"]) < 2 else "get")
        self.assertEqual(self.out("tw_inetrec_videos"), want)
        with open(self.R + "/etc/apps.lock", "w") as f:
            f.write("format=1\nstatus=published\nversion=2\nname=x\nurl=\nbytes=1\nsha256=\nunpacked_bytes=1\n")
        self.run_engine("boot")
        self.assertEqual(self.out("tw_inetrec_videos"), "bad")

    def test_a_bundle_without_the_player(self):
        # a v2 pin whose bundle lacks bin/rvplay, and the v1 bundle: the honest message, nothing run
        for version, player in ((2, False), (1, False)):
            self.ready(version, player)
            self.assertEqual(self.out("tw_inetrec_videos"), "noplayer")
            r = self.run_engine("app", "videos")
            self.assertEqual(r.returncode, 65, r.stdout + r.stderr)
            self.assertEqual(self.out("tw_inetrec_err"), NOPLAYER)
            r, ui = self.get("https://example.org/v.webm")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(NOPLAYER, ui)
            self.assertFalse(os.path.exists(self.F + "/curl.log"))
            self.assertNotIn("rapp-run videos", "\n".join(self.calls()))
        # not downloaded at all
        shutil.rmtree(self.RAPPS)
        os.remove(self.T + "/apps-ok")
        r = self.run_engine("app", "videos")
        self.assertEqual(r.returncode, 65)
        self.assertEqual(self.out("tw_inetrec_err"), "Download the video player first.")

    # -- play

    def test_app_videos_is_muted_without_a_mixer_file(self):
        self.ready()
        r = self.run_engine("app", "videos")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos --sd\n")
        self.assertIn("no mixer file: sound off", r.stdout)
        self.assertEqual(self.out("tw_inetrec_err"), "")
        st = os.stat(self.RHOME)
        self.assertEqual(st.st_mode & 0o7777, 0o700)
        # no microSD card: only the downloads in memory
        r = self.run_engine("app", "videos", INETREC_SD=self.tmp + "/no-card")
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos\n")
        # a mixer file, but no playback device: still muted, the check is not even run
        with open(self.R + "/etc/mixer-jkm.txt", "w") as f:
            f.write("card=0\nset Speaker Switch=1\n")
        r = self.run_engine("app", "videos")
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos --sd\n")
        self.assertNotIn("rapp-run mixer --check", self.calls())
        # a playback device, but the file does not match this phone (the player's check fails)
        open(self.SND + "/pcmC0D0p", "w").close()
        r = self.run_engine("app", "videos", MIXER_RC="3")
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos --sd\n")
        self.assertIn("rapp-run mixer --check", self.calls())
        self.assertIn("does not match this phone: sound off", r.stdout)
        # only when every name matches exactly: sound; the mixer is set by "rapp-run mixer
        # --apply" before the player (old values kept root-only) and set back after it
        r = self.run_engine("app", "videos", MIXER_RC="0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos --sd --audio\n")
        calls = self.calls()
        i = calls.index("rapp-run videos --sd --audio")
        self.assertIn("rapp-run mixer --apply", calls[:i])
        self.assertEqual(calls[i + 1], "rapp-run mixer --restore")
        self.assertTrue(slurp(self.tmp + "/report.saved-mode").startswith("-rw-------"))
        self.assertEqual(slurp(self.tmp + "/report.restored"),
                         "int\tSpeaker Playback Volume\t5,5\nenum\tSpeaker Route\tOff\n")
        self.assertFalse(os.path.exists(self.T + "/mixer.saved"))

    def test_the_mixer_is_set_back_however_the_player_ends(self):
        self.ready()
        with open(self.R + "/etc/mixer-jkm.txt", "w") as f:
            f.write("card=0\ndevice=0\nvolume_cap=50\nset Speaker Switch=1\n")
        open(self.SND + "/pcmC0D0p", "w").close()
        # the player crashed (or Power ended it): the values are set back all the same
        r = self.run_engine("app", "videos", MIXER_RC="0", STUB_RC="139")
        self.assertEqual(r.returncode, 139)
        self.assertEqual(self.calls()[-2:], ["rapp-run mixer --restore", "rapp-run --reap"])
        self.assertFalse(os.path.exists(self.T + "/mixer.saved"))
        # values left by an engine that did not get to set them back: restored before anything else
        os.remove(self.tmp + "/report.calls")
        with open(self.T + "/mixer.saved", "w") as f:
            f.write("int\tSpeaker Playback Volume\t1,1\n")
        r = self.run_engine("app", "videos", MIXER_RC="0")
        calls = self.calls()
        self.assertLess(calls.index("rapp-run mixer --restore"), calls.index("rapp-run mixer --apply"))
        # the mixer could not be set: muted, and whatever was saved is set back
        os.remove(self.tmp + "/report.calls")
        r = self.run_engine("app", "videos", MIXER_RC="0", APPLY_RC="3")
        self.assertEqual(slurp(self.tmp + "/report"), "rapp-run videos --sd\n")
        self.assertIn("the mixer could not be set: sound off", r.stdout)
        calls = self.calls()
        self.assertLess(calls.index("rapp-run mixer --restore"), calls.index("rapp-run videos --sd"))
        self.assertFalse(os.path.exists(self.T + "/mixer.saved"))

    def test_app_videos_messages(self):
        self.ready()
        for rc, words in ((72, "The video player could not open the screen."),
                          (74, "The video player could not drop its root rights"),
                          (139, "The video player was ended by signal 11.")):
            r = self.run_engine("app", "videos", STUB_RC=str(rc))
            self.assertEqual(r.returncode, rc)
            self.assertIn(words, self.out("tw_inetrec_err"))
            self.assertIn("/tmp/inetrec/app.log", self.out("tw_inetrec_err"))

    # -- download a link

    def test_download_to_the_card_with_probe(self):
        self.ready()
        url = "https://cdn.example.org/help/Recovery%20guide%20(v2)!.webm?token=SECRET123#t=5"
        r, ui = self.get(url)
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.media_files("sd"), ["Recovery guide (v2).webm"])
        self.assertEqual(slurp(self.SD + "/InternetRecovery/media/Recovery guide (v2).webm", "rb"), self.video)
        self.assertIn("Saved on the microSD card: InternetRecovery/media/Recovery guide (v2).webm", ui)
        # the link reached curl in a root-only config file, never on a command line
        log = slurp(self.F + "/curl.log")
        self.assertNotIn("cdn.example.org", log)
        self.assertNotIn("SECRET123", log)
        self.assertIn(" -K ", log)
        self.assertIn("--proto =https", log)
        self.assertIn("--proto-redir =https", log)
        self.assertNotIn("SECRET123", "\n".join(self.calls()))
        self.assertEqual(slurp(self.F + "/curl.cfg"), f'globoff\nurl = "{url}"\n')
        self.assertTrue(slurp(self.F + "/curl.cfg.mode").startswith("-rw-------"))
        # curl's messages (they name the host) never reach the log, which goes into diagnostics
        self.assertNotIn("cdn.example.org", slurp(self.T + "/inetrec.log"))
        self.assertFalse(os.path.exists(self.T + "/video.curl"))         # removed afterwards
        self.assertFalse(os.path.exists(self.T + "/vars/tw_inetrec_vurl"))
        # the probe ran through the launcher (uid 10000) on exactly the downloaded bytes
        self.assertIn("rapp-run probe", self.calls())
        self.assertEqual(slurp(self.tmp + "/report.probe-stdin").strip(), hashlib.sha256(self.video).hexdigest())
        self.assertLess(self.calls().index("rapp-run probe"), len(self.calls()) - 1)
        self.assertEqual(self.calls()[self.calls().index("rapp-run probe") + 1], "rapp-run --reap")
        # the same link again: a second name, the first file stays
        r, ui = self.get(url)
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.media_files("sd"), ["Recovery guide (v2)-2.webm", "Recovery guide (v2).webm"])

    def test_https_only(self):
        self.ready()
        bad = {
            "http://example.org/v.mp4": "Only https:// links are accepted",
            "HTTP://example.org/v.mp4": "Only https:// links are accepted",
            "ftp://example.org/v.mp4": "Only https:// links to a video file are accepted.",
            "file:///etc/passwd": "Only https:// links to a video file are accepted.",
            "javascript:alert(1)": "Only https:// links to a video file are accepted.",
            "example.org/v.mp4": "Only https:// links to a video file are accepted.",
            "https://user:pw@example.org/v.mp4": "not a valid https:// link",
            "https://example.org/a b.mp4": "not a valid https:// link",
            'https://example.org/a".mp4': "not a valid https:// link",
            "https://example.org/a\\.mp4": "not a valid https:// link",
            "https://example.org/`reboot`.mp4": "not a valid https:// link",
            "https://example.org/<x>.mp4": "not a valid https:// link",
            "https://-bad.example/v.mp4": "not a valid https:// link",
            "https://example.org/" + "a" * 2000: "The link is too long.",
            "": "Type or paste a link first.",
        }
        for url, words in bad.items():
            r, ui = self.get(url)
            self.assertNotEqual(r.returncode, 0, url)
            self.assertIn(words, ui, url)
            self.assertIn(words, self.out("tw_inetrec_err"), url)
        self.assertFalse(os.path.exists(self.F + "/curl.log"))
        self.assertEqual(self.media_files("sd") + self.media_files("ram"), [])
        # a second line never reaches curl's config
        r, ui = self.get('https://example.org/v.webm\nurl = "file:///etc/passwd"\n-o /etc/x')
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(slurp(self.F + "/curl.cfg"), 'globoff\nurl = "https://example.org/v.webm"\n')

    def test_brackets_are_characters_not_a_pattern(self):
        # without globoff, curl would turn "[1-99999]" into 99,999 downloads
        self.ready()
        url = "https://example.org/a[1-99999].mp4?x[]=1&y={a,b}"
        r, ui = self.get(url.replace("{a,b}", "1"))
        self.assertEqual(r.returncode, 0, ui)
        cfg = slurp(self.F + "/curl.cfg").splitlines()
        self.assertEqual(cfg[0], "globoff")
        self.assertEqual(cfg[1], 'url = "https://example.org/a[1-99999].mp4?x[]=1&y=1"')
        self.assertEqual(len(slurp(self.F + "/curl.log").splitlines()), 1)
        self.assertIn(" -K ", slurp(self.F + "/curl.log"))
        engine = slurp(ENGINE)
        self.assertIn("printf 'globoff\\nurl = \"%s\"\\n' \"$url\"", engine)

    def test_redirect_to_http_is_refused(self):
        self.ready()
        r, ui = self.get("https://example.org/v.webm", VMODE="redirect_http")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("redirected to a non-https address", ui)
        self.assertEqual(self.media_files("sd"), [])
        self.assertNotIn("rapp-run probe", self.calls())

    def test_failures_leave_nothing(self):
        self.ready()
        for mode, words in (("http404", "The server refused the link"), ("empty", "empty file")):
            r, ui = self.get("https://example.org/v.webm", VMODE=mode)
            self.assertNotEqual(r.returncode, 0, mode)
            self.assertIn(words, ui)
            self.assertEqual(os.listdir(self.SD + "/InternetRecovery/media"), [], mode)
        r, ui = self.get("https://example.org/v.webm", INETREC_TMP=self.T)
        self.assertEqual(r.returncode, 0, ui)
        os.remove(self.T + "/iface")
        r, ui = self.get("https://example.org/w.webm")
        self.assertIn("Not connected", ui)

    def test_probe_failure_deletes_the_file(self):
        self.ready()
        for out, rc, words in (("unsupported: no video or sound stream", "2", "Cannot play this file (no video or sound stream)"),
                               ("unsupported: picture size 3840x2160 not supported (largest 1920x1088)", "2",
                                "picture size 3840x2160 not supported"),
                               ("ok format=x ext=exe duration=1", "0", "Cannot play this file."),
                               ("ok format=x ext=webm;reboot duration=1", "0", "Cannot play this file."),
                               ("", "124", "Cannot play this file.")):
            r, ui = self.get("https://example.org/page.html", PROBE_OUT=out, PROBE_RC=rc)
            self.assertNotEqual(r.returncode, 0, out)
            self.assertIn(words, ui, out)
            self.assertIn("It was deleted. Direct links to video files only; video-site pages do not play.", ui)
            self.assertEqual(os.listdir(self.SD + "/InternetRecovery/media"), [], out)
        # the extension comes from the probe, not from the link
        r, ui = self.get("https://example.org/clip.webm",
                         PROBE_OUT="ok format=mov,mp4,m4a,3gp,3g2,mj2 ext=mp4 duration=20.0 video=h264,1280x720 audio=aac,48000Hz,2ch")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.media_files("sd"), ["clip.mp4"])

    def test_sound_only_files_are_refused_while_there_is_no_sound(self):
        self.ready()
        mp3 = "ok format=mp3 ext=mp3 duration=180.0 audio=mp3,44100Hz,2ch"
        r, ui = self.get("https://example.org/song.mp3", PROBE_OUT=mp3)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("This is a sound-only file, and there is no sound in recovery. It was deleted.", ui)
        self.assertEqual(os.listdir(self.SD + "/InternetRecovery/media"), [])
        # a video whose sound cannot be decoded here still plays (without sound): kept
        mkv = "ok format=matroska,webm ext=mkv duration=60.0 video=h264,1920x1080 audio=ac3,48000Hz,6ch,unsupported"
        r, ui = self.get("https://example.org/film.mkv", PROBE_OUT=mkv)
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.media_files("sd"), ["film.mkv"])
        # with working sound (a matching mixer file and a playback device), sound files are kept
        with open(self.R + "/etc/mixer-jkm.txt", "w") as f:
            f.write("card=0\ndevice=0\nvolume_cap=50\nset Speaker Switch=1\n")
        open(self.SND + "/pcmC0D0p", "w").close()
        r, ui = self.get("https://example.org/song.mp3", PROBE_OUT=mp3, MIXER_RC="0")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.media_files("sd"), ["film.mkv", "song.mp3"])

    def test_probe_output_is_limited_and_its_messages_logged(self):
        self.ready()
        # FFmpeg's messages before the result line: the result line counts
        r, ui = self.get("https://example.org/a.webm", PROBE_MSG="[matroska] Unknown entry 0x1234")
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("probe: [matroska] Unknown entry 0x1234", slurp(self.T + "/inetrec.log"))
        # a probe (uid 10000) that floods its output: at most 4 KiB reach root, the file is refused
        r, ui = self.get("https://example.org/b.webm", PROBE_FLOOD=str(20 << 20))
        self.assertNotEqual(r.returncode, 0, ui)
        self.assertIn("Cannot play this file", ui)
        self.assertEqual(self.media_files("sd"), ["a.webm"])
        self.assertLess(os.path.getsize(self.T + "/inetrec.log"), 200000)
        engine = slurp(ENGINE)
        self.assertIn('out=$(limited 4096 probe_part < "$part"); prc=$?', engine)

    def test_links_on_the_card_are_not_followed(self):
        # an ext4 card can hold symlinks: root never writes through one
        self.ready()
        outside = self.tmp + "/outside"
        os.makedirs(outside)
        os.symlink(outside, self.SD + "/InternetRecovery/media")
        r, ui = self.get("https://example.org/v.webm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is a link, not a folder", ui)
        self.assertEqual(os.listdir(outside), [])
        self.assertFalse(os.path.exists(self.F + "/curl.log"))
        os.remove(self.SD + "/InternetRecovery/media")
        shutil.rmtree(self.SD + "/InternetRecovery")
        os.symlink(outside, self.SD + "/InternetRecovery")
        r, ui = self.get("https://example.org/v.webm")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is a link, not a folder", ui)
        self.assertEqual(os.listdir(outside), [])
        # a name in the way that is a (dangling) link: another name is chosen
        os.remove(self.SD + "/InternetRecovery")
        os.makedirs(self.SD + "/InternetRecovery/media")
        os.symlink(outside + "/x", self.SD + "/InternetRecovery/media/v.webm")
        r, ui = self.get("https://example.org/v.webm")
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("v-2.webm", self.media_files("sd"))
        self.assertEqual(os.listdir(outside), [])

    def test_sizes_come_from_the_inode(self):
        # a 4 GiB download is measured every second: never by reading the whole file
        engine = slurp(ENGINE)
        fs = engine[engine.index("filesize() {"):engine.index("\n}\n", engine.index("filesize() {"))]
        self.assertIn("stat -L -c %s", fs)
        self.ready()
        big = self.tmp + "/sparse"
        with open(big, "wb") as f:
            f.truncate(3 << 30)
        lib = self.tmp + "/filesize.sh"
        with open(lib, "w") as f:
            f.write(fs + "\n}\n")
        r = subprocess.run([BUSYBOX, "sh", "-c", '. "$1"; t0=$(date +%s); filesize "$2"; echo "$(( $(date +%s) - t0 ))"',
                            "sh", lib, big], capture_output=True, text=True, timeout=60,
                           env={"PATH": self.T + "/bbin:/usr/bin:/bin"})
        size, secs = r.stdout.split()
        self.assertEqual(int(size), 3 << 30)
        self.assertLessEqual(int(secs), 1)

    def test_sanitised_names(self):
        self.ready()
        cases = {"https://h.example/a/b/..%2F..%2Fetc%2Fpasswd.webm": "etc_passwd.webm",
                 "https://h.example/$(reboot)%0A.webm": "(reboot).webm",
                 "https://h.example/.hidden.webm": "hidden.webm",
                 "https://h.example/-rf%20*.webm": "rf.webm",
                 "https://h.example/x;y,z+(1).webm": "x_y,z+(1).webm",
                 "https://h.example/" + "L" * 150 + ".webm": "L" * 80 + ".webm",
                 "https://h.example/watch?v=abc": "watch.webm"}
        for url, want in cases.items():
            r, ui = self.get(url)
            self.assertEqual(r.returncode, 0, ui)
            got = [n for n in self.media_files("sd")]
            name = want if want in got else None
            self.assertEqual(name, want, (url, got))
            os.remove(os.path.join(self.SD, "InternetRecovery", "media", want))
        r, ui = self.get("https://h.example/")
        self.assertRegex(self.media_files("sd")[0], r"^video-\d{8}-\d{6}\.webm$")
        for n in self.media_files("sd"):
            self.assertRegex(n, r"^[A-Za-z0-9][A-Za-z0-9 ._()+,-]{0,119}$")

    def test_size_caps(self):
        self.ready()
        # the card: at most 4 GiB - 1 (FAT32) and the free space less 128 MiB
        for free_kb, cap in ((50000000, 4294967295), (1000000, (1000000 - 131072) * 1024)):
            r, ui = self.get("https://example.org/v.webm", FAKE_DF_SD=str(free_kb))
            self.assertEqual(r.returncode, 0, ui)
            self.assertIn(f"--max-filesize {cap} ", slurp(self.F + "/curl.log").splitlines()[-1])
        r, ui = self.get("https://example.org/v.webm", FAKE_DF_SD="131072")
        self.assertIn("Not enough free space", ui)
        # RAM (no card): at most 1 GiB and MemAvailable less 768 MiB (and what /tmp holds)
        nocard = self.tmp + "/no-card"
        for avail_kb, tmp_kb, cap in ((2100000, 50000000, 1073741824), (900000, 50000000, (900000 - 786432) * 1024),
                                      (2100000, 200000, (200000 - 16384) * 1024)):
            self.meminfo(avail_kb)
            r, ui = self.get("https://example.org/v.webm", INETREC_SD=nocard, FAKE_DF_TMP=str(tmp_kb))
            self.assertEqual(r.returncode, 0, ui)
            self.assertIn(f"--max-filesize {cap} ", slurp(self.F + "/curl.log").splitlines()[-1])
            self.assertIn("No microSD card: saving in memory", ui)
        self.assertFalse(os.path.exists(nocard))
        self.assertEqual(len(self.media_files("ram")), 3)
        self.assertEqual(stat.S_IMODE(os.stat(self.T + "/media").st_mode), 0o700)
        self.meminfo(700000)
        r, ui = self.get("https://example.org/v.webm", INETREC_SD=nocard)
        self.assertIn("Not enough free space", ui)
        # a server that sends more than the cap: with a size (curl 63) or without one
        self.meminfo(786432 + 2048)                                   # cap 2 MiB
        for mode in ("big_known", "big_unknown"):
            r, ui = self.get("https://example.org/v.webm", INETREC_SD=nocard, VMODE=mode, VBIG=str(3 << 20))
            self.assertNotEqual(r.returncode, 0, mode)
            self.assertIn("larger than 2 MB", ui)
            self.assertFalse(os.path.exists(self.T + "/media/.download.part"))
        self.assertEqual(len(self.media_files("ram")), 3)

    def test_remove_frees_memory_and_keeps_the_card(self):
        self.ready()
        r, ui = self.get("https://example.org/card.webm")
        self.assertEqual(r.returncode, 0, ui)
        with open(self.F + "/video", "wb") as f:
            f.write(b"V" * (6 << 20))
        r, ui = self.get("https://example.org/mem.webm", INETREC_SD=self.tmp + "/no-card")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_vram"), "6 MB")
        r, ui = self.step("videos_remove")
        self.assertEqual(r.returncode, 0, ui)
        self.assertIn("Removed the downloaded videos from memory (6 MB freed).", ui)
        self.assertFalse(os.path.exists(self.T + "/media"))
        self.assertEqual(self.media_files("sd"), ["card.webm"])
        self.assertEqual(self.out("tw_inetrec_vram"), "")
        r, ui = self.step("videos_remove")
        self.assertIn("There were no downloaded videos in memory.", ui)

    def test_diagnostics_list_the_sound_devices(self):
        self.ready()
        open(self.SND + "/controlC0", "w").close()
        open(self.SND + "/pcmC0D0p", "w").close()
        r, ui = self.step("diag")
        diag = [n for n in os.listdir(self.SD + "/InternetRecovery") if n.startswith("diag-")]
        text = "".join(slurp(os.path.join(self.SD, "InternetRecovery", n)) for n in sorted(diag))
        self.assertIn("== sound (/proc/asound, /dev/snd)", text)
        self.assertIn("pcmC0D0p", text)
        self.assertIn("test card", text)
        self.assertIn("mixer file: none (videos play without sound)", text)
        # the hardware report holds the mixer control names, read as the app user
        self.assertIn("== mixer controls (card, name)", text)
        self.assertIn("Speaker Playback Volume", text)
        self.assertIn("rapp-run mixer", self.calls())

    def test_steps_registered(self):
        engine = slurp(ENGINE)
        for s in ("video_get", "videos_remove"):
            self.assertIn(s, pack.STEPS)
        self.assertIn("    video_get) cmd_video_get ;;", engine)
        self.assertIn("    videos_remove) cmd_videos_remove ;;", engine)
        self.assertIn('APPS_LIST="browser fbprobe videos"', engine)
        # root never parses media: the only reader of a downloaded file is the probe as uid 10000
        vg = engine[engine.index("cmd_video_get() {"):engine.index("cmd_videos_remove() {")]
        self.assertIn('probe_part() { timeout 120 "$RAPPS/root/bin/rapp-run" probe 2>&1; }', engine)
        self.assertIn('limited 4096 probe_part < "$part"', vg)
        self.assertNotRegex(vg, r"\b(unzip|tar|xzcat|ffprobe|file)\b[^\n]*\$part")
        call = vg[vg.index("https -fs -K"):vg.index("pid=$!")]
        self.assertNotIn("$url", call)
        self.assertEqual([x.strip() for x in vg.splitlines() if '"$url"' in x],
                         ['( umask 077; printf \'globoff\\nurl = "%s"\\n\' "$url" > "$cfg" ) || die "Cannot prepare the download."',
                          'base=$(video_name "$url"); name="$base.$ext"; n=2'])


@unittest.skipUnless(os.environ.get("RECOVERY_APPS_BUNDLE_V2") and BUSYBOX and JQ,
                     "set RECOVERY_APPS_BUNDLE_V2 to a recovery-apps-v2-*.tar.xz made by build-apps.sh")
class RealBundleV2(EngineBase):
    """The v2 bundle build-apps.sh makes: the engine accepts it, it has the player and its licences."""

    def test_real_bundle(self):
        path = os.environ["RECOVERY_APPS_BUNDLE_V2"]
        data = slurp(path, "rb")
        meta = json.loads(slurp(path[: -len(".tar.xz")] + ".json"))
        name = os.path.basename(path)
        with open(os.path.join(self.F, "assets", name), "wb") as f:
            f.write(data)
        with open(self.R + "/etc/apps.lock", "w") as f:
            f.write(f"format=1\nstatus=published\nversion=2\nname={name}\nurl={PREFIX}jkm-lx2-recovery-apps/{name}\n"
                    f"bytes={len(data)}\nsha256={hashlib.sha256(data).hexdigest()}\nunpacked_bytes={meta['unpacked_bytes']}\n")
        r, ui = self.step("apps_get")
        self.assertEqual(r.returncode, 0, ui)
        self.assertEqual(self.out("tw_inetrec_videos"), "ready")
        for f in ("bin/rvplay", "bin/rapp-run", "bin/netsurf-fb", "licenses/LGPL-2.1.txt", "licenses/ffmpeg-LICENSE.txt",
                  "licenses/ffmpeg-configure.txt", "licenses/tinyalsa-NOTICE.txt", "licenses/fbkit-rapp-run-MIT.txt"):
            self.assertTrue(os.path.isfile(os.path.join(self.RAPPS, "root", f)), f)
        readme = slurp(self.RAPPS + "/root/licenses/README.txt")
        self.assertIn("FFmpeg 7.1.1", readme)
        self.assertIn("LGPL-2.1-or-later", readme)
        self.assertIn("relink/RELINK.txt", readme)
        conf = slurp(self.RAPPS + "/root/licenses/ffmpeg-configure.txt")
        self.assertNotRegex(conf, r"--enable-(gpl|nonfree|version3)")
        self.assertEqual(meta["components"]["ffmpeg"], "7.1.1")
        self.assertLessEqual(len(data), 12582912)
        srcs = path[: -len(".tar.xz")] + "-sources.tar"
        if os.path.exists(srcs):
            with tarfile.open(srcs) as t:
                names = t.getnames()
            top = name[: -len(".tar.xz")] + "-sources/"
            for f in ("upstream/ffmpeg-7.1.1.tar.xz", "upstream/tinyalsa-2.0.0.tar.gz", "experience-ui-apps/relink/RELINK.txt",
                      "experience-ui-apps/relink/rvplay.o", "experience-ui-apps/relink/ffmpeg-configure.txt"):
                self.assertIn(top + f, names)


# ------------------------------------------------------------------ the player itself (native build)

def fb_pixel(raw, w, x, y):
    o = (y * w + x) * 4
    return tuple(raw[o:o + 3])


def colour(px):
    return "".join("H" if c > 200 else "L" if c < 50 else "?" for c in px)


@unittest.skipUnless(RVPLAY and os.access(RVPLAY, os.X_OK), "set RVPLAY to a native rvplay (build-rvplay.sh)")
class PlayerBinary(unittest.TestCase):
    W, H = 1080, 2340

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rvplay-")
        self.fb = self.d + "/fb.raw"
        open(self.fb, "wb").close()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def env(self, **extra):
        e = {"PATH": "/usr/bin:/bin", "FBKIT_FB": self.fb, "FBKIT_FAKE_GEOMETRY": f"{self.W}x{self.H}"}
        e.update(extra)
        return e

    def test_version_is_lgpl_and_offline(self):
        r = subprocess.run([RVPLAY, "--version"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertIn("licence LGPL version 2.1 or later", r.stdout)
        self.assertNotRegex(r.stdout, r"--enable-(gpl|nonfree|version3|network|protocol)")
        self.assertIn("--disable-network", r.stdout)
        # the build gate's checks of the lists (FFmpeg prints them quoted)
        src = slurp(BUILD_APPS)
        conf = r.stdout.replace("'", "")
        wants = re.findall(r"^(?:for want in|           ) '(--enable-[a-z]+=[^']+)'", src, re.M)
        self.assertEqual(len(wants), 3, wants)
        for want in wants:
            self.assertIn(want, conf)
        self.assertNotRegex(conf.lower(), r"hevc|h265")

    def test_selftest_draws_the_bars_letterboxed(self):
        r = subprocess.run([RVPLAY, "--selftest", CLIP, "--at", "1.0"], capture_output=True, text=True, timeout=60,
                           env=self.env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"^selftest ok: format=matroska,webm video_frames=20 audio_frames=\d+ "
                                   r"picture=1080x608\+0\+866 pts=1\.0")
        raw = slurp(self.fb, "rb")
        got = [colour(fb_pixel(raw, self.W, x, y)) for x, y in ((60, 1170), (400, 1170), (700, 1170), (1000, 1170),
                                                                 (540, 100), (540, 2300))]
        self.assertEqual(got, ["HLL", "LHL", "LLH", "HHH", "LLL", "LLL"])

    def test_every_clip_like_the_build_gate(self):
        # the same table build-apps.sh checks the bundle's rvplay with
        src = slurp(BUILD_APPS)
        table = src[src.index("<<'CLIPS'\n") + 10:src.index("\nCLIPS\n")].splitlines()
        for row in table:
            clip, probe, strc, stres, place = row.split("|")
            path = os.path.join(os.path.dirname(CLIP), clip)
            r = subprocess.run([RVPLAY, "--probe", path], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, (clip, r.stdout, r.stderr))
            self.assertTrue(fnmatch.fnmatchcase(r.stdout.strip(), probe), (clip, r.stdout))
            open(self.fb, "wb").close()
            r = subprocess.run([RVPLAY, "--selftest", path, "--at", "1.0"], capture_output=True, text=True, timeout=60,
                               env=self.env())
            self.assertEqual(r.returncode, int(strc), (clip, r.stdout, r.stderr))
            self.assertIn(stres, r.stdout, clip)
            if place != "-":
                self.assertIn(f" picture={place} ", r.stdout, clip)
                raw = slurp(self.fb, "rb")
                got = [colour(fb_pixel(raw, self.W, x, y)) for x, y in ((60, 1170), (400, 1170), (700, 1170),
                                                                         (1000, 1170), (540, 100), (540, 2300))]
                self.assertEqual(got, ["HLL", "LHL", "LLH", "HHH", "LLL", "LLL"], clip)

    def test_upright_full_hd_is_accepted_larger_is_not(self):
        r = subprocess.run([RVPLAY, "--probe", os.path.join(os.path.dirname(CLIP), "upright-1080x1920-h264.mp4")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" video=h264,1080x1920", r.stdout)
        src = slurp(os.path.join(RVDIR, "rvplay.c"))
        self.assertIn("FFMAX(p->width, p->height) > MAX_LONG", src)
        self.assertIn("FFMIN(p->width, p->height) > MAX_SHORT", src)
        self.assertRegex(src, r"#define MAX_LONG 1920\b")
        self.assertRegex(src, r"#define MAX_SHORT 1088\b")

    def test_a_video_with_sound_it_cannot_decode_plays_muted(self):
        fifo = self.d + "/touch"
        os.mkfifo(fifo)
        mkv = os.path.join(os.path.dirname(CLIP), "bars-vp8-flac.mkv")
        fds = [os.open(mkv, os.O_RDONLY)]
        env = self.env(FBKIT_INPUT=fifo, RAPP_MEDIA_FDS=str(fds[0]), RAPP_MEDIA_NAMES="m:Film.mkv",
                       RAPP_MEDIA_SKIPPED="0")
        p = subprocess.Popen([RVPLAY, "--player"], env=env, pass_fds=fds, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        os.close(fds[0])
        try:
            f = open(fifo, "wb", buffering=0)

            def ev(t, c, v):
                f.write(struct.pack("llHHi", 0, 0, t, c, v))
            time.sleep(1.0)
            for t, c, v in ((3, 0x39, 1), (3, 0x35, 540), (3, 0x36, 380), (0, 0, 0)):
                ev(t, c, v)
            time.sleep(0.05)
            ev(3, 0x39, -1)
            ev(0, 0, 0)
            time.sleep(2.0)                                     # the 1 s clip plays to its end
            for t, c, v in ((1, 116, 1), (0, 0, 0), (1, 116, 0), (0, 0, 0)):
                ev(t, c, v)
            f.close()
            out, _ = p.communicate(timeout=20)
        finally:
            if p.poll() is None:
                p.kill()
        self.assertEqual(p.returncode, 0, out)
        m = re.search(r"rvplay: Film\.mkv: shown (\d+), dropped (\d+), decoded (\d+)", out)
        self.assertIsNotNone(m, out)
        self.assertGreater(int(m.group(1)), 0, out)
        self.assertNotIn("Cannot play", out)

    def test_audio_needs_the_handed_over_device(self):
        # --audio with a mixer file but no RAPP_PCM_FD (rapp-run could not open the device): muted
        mixer = self.d + "/mixer.txt"
        with open(mixer, "w") as f:
            f.write("card=0\ndevice=0\nvolume_cap=50\nset Speaker Switch=1\n")
        fifo = self.d + "/touch"
        os.mkfifo(fifo)
        p = subprocess.Popen([RVPLAY, "--player", "--audio", mixer], env=self.env(FBKIT_INPUT=fifo),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        f = open(fifo, "wb", buffering=0)
        time.sleep(0.8)
        for t, c, v in ((1, 116, 1), (0, 0, 0), (1, 116, 0), (0, 0, 0)):
            f.write(struct.pack("llHHi", 0, 0, t, c, v))
        f.close()
        out, _ = p.communicate(timeout=20)
        self.assertIn("rvplay: no sound: no playback device was handed over", out)
        self.assertIn("sound off", out)
        # a handed-over character device (here /dev/null): tinyalsa's open() gets a copy of that
        # descriptor (it then fails at the first ALSA ioctl: a PC has no such card); the picture plays
        nul = os.open("/dev/null", os.O_RDWR | os.O_NONBLOCK)
        media = os.open(CLIP, os.O_RDONLY)
        env = self.env(FBKIT_INPUT=fifo, RAPP_PCM_FD=str(nul), RAPP_MEDIA_FDS=str(media),
                       RAPP_MEDIA_NAMES="m:Bars.webm", RAPP_MEDIA_SKIPPED="0")
        p = subprocess.Popen([RVPLAY, "--player", "--audio", mixer], env=env, pass_fds=[nul, media],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        os.close(nul)
        os.close(media)
        f = open(fifo, "wb", buffering=0)
        time.sleep(0.8)
        for t, c, v in ((3, 0x39, 1), (3, 0x35, 540), (3, 0x36, 380), (0, 0, 0)):
            f.write(struct.pack("llHHi", 0, 0, t, c, v))
        time.sleep(0.05)
        f.write(struct.pack("llHHi", 0, 0, 3, 0x39, -1) + struct.pack("llHHi", 0, 0, 0, 0, 0))
        time.sleep(1.2)
        for t, c, v in ((1, 116, 1), (0, 0, 0), (1, 116, 0), (0, 0, 0)):
            f.write(struct.pack("llHHi", 0, 0, t, c, v))
        f.close()
        out, _ = p.communicate(timeout=20)
        self.assertIn("rvplay: sound on (card 0 device 0, cap 50%)", out)
        self.assertIn("rvplay: no sound: cannot get info", out)     # the open itself worked
        self.assertNotIn("cannot open device", out)
        self.assertRegex(out, r"Bars\.webm: shown [1-9]")

    def test_mixer_restore_refuses_controls_the_file_does_not_name(self):
        # (no sound card on a PC: the mixer cannot open, nothing is set; the parser is checked)
        r = subprocess.run([RVPLAY, "--mixer-restore", self.d + "/missing.txt"], input="int\tX\t1\n",
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 3)
        au = slurp(os.path.join(RVDIR, "rvaudio.c"))
        self.assertIn("/* only the controls the image's file names, nothing else */", au)

    def test_probe(self):
        r = subprocess.run([RVPLAY, "--probe", CLIP], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "ok format=matroska,webm ext=webm duration=2.0 video=vp9,320x180 "
                                            "audio=opus,48000Hz,2ch")
        with open(CLIP, "rb") as f:
            r = subprocess.run([RVPLAY, "--probe-fd", "0"], stdin=f, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        junk = self.d + "/page.html"
        with open(junk, "w") as f:
            f.write("<!doctype html><html><body>a video-site page</body></html>\n" * 50)
        r = subprocess.run([RVPLAY, "--probe", junk], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(r.stdout.startswith("unsupported: "), r.stdout)
        r = subprocess.run([RVPLAY, "--probe", self.d + "/missing.webm"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 3)

    def test_player_list_from_launcher_fds_muted_and_power_quits(self):
        fifo = self.d + "/touch"
        os.mkfifo(fifo)
        bad = self.d + "/bad.webm"
        with open(bad, "wb") as f:
            f.write(b"not a video")
        fds = [os.open(CLIP, os.O_RDONLY), os.open(bad, os.O_RDONLY)]
        env = self.env(FBKIT_INPUT=fifo, RAPP_MEDIA_FDS=",".join(map(str, fds)),
                       RAPP_MEDIA_NAMES="m:Colour bars.webm/s:Broken.webm", RAPP_MEDIA_SKIPPED="1")
        p = subprocess.Popen([RVPLAY, "--player"], env=env, pass_fds=fds, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        for fd in fds:
            os.close(fd)
        try:
            f = open(fifo, "wb", buffering=0)
            time.sleep(1.5)
            raw = slurp(self.fb, "rb")
            self.assertGreater(len(set(raw[i:i + 3] for i in range(0, len(raw), 4 * 997))), 3)   # something drawn
            # Power: closes the player
            for t, c, v in ((1, 116, 1), (0, 0, 0), (1, 116, 0), (0, 0, 0)):
                f.write(struct.pack("llHHi", 0, 0, t, c, v))
            f.close()
            out, _ = p.communicate(timeout=20)
        finally:
            if p.poll() is None:
                p.kill()
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("2 file(s), 1 skipped, sound off", out)


# ------------------------------------------------------------------ theme

class ThemeVideos(unittest.TestCase):
    def setUp(self):
        self.xml = slurp(THEME, "rb")
        self.root = ET.fromstring(self.xml)
        self.pages = {p.get("name"): p for p in self.root.iter("page")}

    def acts(self, el):
        return [(a.get("function"), (a.text or "").strip()) for a in el.iter("action") if a.get("function")]

    def cond(self, el):
        return sorted((c.get("var1"), c.get("op", "="), c.get("var2")) for c in el.iter("condition"))

    def test_home_row_opens_the_videos_page(self):
        home = self.pages["main2"]
        btn = [b for b in home.iter("button") if ("page", "inetrec_videos") in self.acts(b)]
        self.assertEqual(len(btn), 1)
        a = self.acts(btn[0])
        self.assertEqual(a[-1], ("page", "inetrec_videos"))
        self.assertIn(("importvar", "tw_inetrec_videos"), a)
        texts = [t.findtext("text") for t in home.iter("text")]
        self.assertIn("Videos", texts)
        self.assertNotIn("Coming in the next update", texts)
        self.assertIn("videos", pack.APPS)

    def test_runapp_videos_only_from_the_play_button(self):
        self.assertEqual(pack.thread_check(self.xml), [])
        users = []
        for name, page in self.pages.items():
            for el in page.iter():
                if el.tag in ("button", "input") and ("runapp", "videos") in self.acts(el):
                    users.append((name, el))
        self.assertEqual([u[0] for u in users], ["inetrec_videos"])
        name, b = users[0]
        self.assertEqual(self.cond(b), [("tw_inetrec_videos", "=", "ready")])
        a = self.acts(b)
        self.assertEqual(a, [("mount", "/external_sd"), ("set", "tw_inetrec_app_rc="), ("runapp", "videos"),
                             ("importvar", "tw_inetrec_err"), ("page", "inetrec_app_done")])
        self.assertTrue(all(f in pack.CALLER_THREAD for f, _ in a))
        # no runapp of the engine-only launcher entries
        for bad in (b"runapp\">probe", b"runapp\">mixer"):
            self.assertNotIn(bad, self.xml)
        self.assertEqual(tv.INETREC_APP_PAGES, {"inetrec_web", "inetrec_web_go", "inetrec_videos", "inetrec_help_topic"})
        self.assertIn("inetrec_videos", tv.INETREC_PROMISED)

    def test_page_states_and_steps(self):
        v = self.pages["inetrec_videos"]
        btns = {}
        for b in v.findall("button"):
            c = [x for x in self.cond(b) if x[0] == "tw_inetrec_videos" and x[1] == "="]
            btns.setdefault(c[0][2] if c else None, []).append(self.acts(b))
        self.assertEqual(sorted(k for k in btns if k), ["get", "ready"])
        get = btns["get"][0]
        self.assertIn(("set", "tw_filename=/inetrec/engine/apps_get.zip"), get)
        self.assertIn(("set", "tw_inetrec_next=inetrec_videos"), get)
        self.assertEqual(get[-1], ("page", "inetrec_step"))
        ready = btns["ready"]
        self.assertEqual(len(ready), 3)
        self.assertEqual(ready[1], [("set", "tw_inetrec_vurl="), ("page", "inetrec_video_url")])
        self.assertIn(("set", "tw_filename=/inetrec/engine/videos_remove.zip"), ready[2])
        self.assertEqual(ready[2][-1], ("page", "inetrec_step"))
        texts = [t.findtext("text") for t in v.iter("text")]
        for label in ("Play videos", "Download a video link", "Remove downloaded videos"):
            self.assertIn(label, texts)
        # the honest note, word for word, in the ready state
        note = [t for t in v.iter("text") if self.cond(t) == [("tw_inetrec_videos", "=", "ready")]
                and t.find("font").get("resource") == "inetrec_sub" and float(t.find("placement").get("y")) >= 800]
        self.assertTrue(" ".join(t.findtext("text") for t in note[:3]) == NOTE, [t.findtext("text") for t in note])
        # no player in the pinned download: the update message, no buttons
        nop = [t.findtext("text") for t in v.iter("text") if self.cond(t) == [("tw_inetrec_videos", "=", "noplayer")]]
        self.assertEqual(" ".join(nop[:2]) + ".", NOPLAYER)
        self.assertTrue(any(t.get("key") == "back" for t in v.iter("touch")))

    def test_link_input_goes_through_exportvar_to_the_step(self):
        p = self.pages["inetrec_video_url"]
        inp = p.find("input")
        self.assertEqual(inp.find("data").get("name"), "tw_inetrec_vurl")
        a = self.acts(inp)
        self.assertEqual(a, [("mount", "/external_sd"), ("exportvar", "tw_inetrec_vurl"), ("set", "tw_inetrec_vurl="),
                             ("set", "tw_inetrec_running=Downloading the video..."),
                             ("set", "tw_inetrec_next=inetrec_videos"),
                             ("set", "tw_filename=/inetrec/engine/video_get.zip"), ("page", "inetrec_step")])
        self.assertTrue(any(t.get("key") == "back" for t in p.iter("touch")))
        # the step result page reads the new state
        run = self.pages["inetrec_run"]
        ok = [x for x in run.findall("action") if x.find("conditions") is not None][0]
        for var in ("tw_inetrec_videos", "tw_inetrec_vram", "tw_inetrec_vwhere"):
            self.assertIn(("importvar", var), self.acts(ok))

    def test_theme_validates(self):
        theme = tv.Theme({"ui.xml": b'<recovery><include><xmlfile name="inetrec.xml"/></include></recovery>',
                          "splash.xml": b"<recovery/>", "inetrec.xml": self.xml})
        self.assertTrue(theme is not None)
        self.assertEqual(pack.branding_problems(self.xml.decode()), [])
        for word in ("You" "Tube", "Chr" "ome", "Saf" "ari", "mac" "OS"):
            self.assertNotIn(word.encode(), self.xml)


if __name__ == "__main__":
    unittest.main()
