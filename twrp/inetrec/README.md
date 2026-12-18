# twrp/inetrec: Internet Recovery for JKM-LX2 (erecovery_ramdisk)

User documentation: [docs/releases/jkm-lx2-internet-recovery.md](../../docs/releases/jkm-lx2-internet-recovery.md).
Unofficial, not tested on a phone.

## Layout

| Path | What |
|---|---|
| `patches/0003-gui-exportvar-importvar.patch` | TWRP GUI actions `exportvar`/`importvar`: copy a `tw_inetrec_*` variable to `/tmp/inetrec/vars/<name>` (0600) and read `<name>.out` back, so user input never reaches a shell command line or recovery.log |
| `theme/inetrec.xml` | The pages: the "Recovery Utilities" home `main2` (top bar with title, Startup menu, network, battery and clock; one card of rows), Disk tools, Restore from backup, Network, Repair and diagnostics, Wi-Fi, build list, confirmations, updater screen. Templates `inetrec_frame` (wallpaper + top bar + navbar) and `inetrec_window` (the card). TWRP's own home page is renamed `twrp_main` ("Classic TWRP") |
| `theme/images/`, `theme/fonts/`, `theme/assets.json` | Generated wallpaper, card, icons and the Inter subset (committed). `assets.json` lists every file with size and sha256 and the generator's Pillow/fontTools versions; `pack_inetrec.py` refuses files that do not match it, and the total is capped at 400 KiB |
| `ramdisk/inetrec/bin/inetrec` | The engine (POSIX sh, run by busybox): Wi-Fi/USB, DHCP, clock, manifests, download + verify, kernel repair, diagnostics (network + hardware report), read-only partition info (`disk_info`), disconnect (`net_down`) |
| `ramdisk/inetrec/lib/builds.jq` | Manifest (schema 1 and 2) to build-list TSV; refuses anything it cannot check |
| `ramdisk/inetrec/etc/udhcpc.script` | DHCP hook (address, route, DNS into `/tmp/inetrec`) |
| `ramdisk/init.inetrec.rc` | Boot service: clears a `boot-erecovery` misc command only |
| `ramdisk/inetrec/licenses/` | Licence texts not already in `/licenses` (including `Inter-OFL-1.1.txt`) |
| `branding/logo.png` | The updater-screen logo (Experience mark, `scripts/twrp/skin.py draw_mark`) |

Look: `scripts/inetrec/ui_assets.py build --inter DIR` redraws `theme/images` and
`theme/fonts` (Pillow; palette from `scripts/twrp/skin.py`; icons are simple shapes drawn in
code). The font is Inter 4.0 from Debian `fonts-inter` (OTF files pinned by sha256), cut to
Latin-1 and punctuation and converted to TrueType outlines with fontTools (TWRP's FreeType build
reads TrueType). `ui_assets.py check` compares the committed files with `assets.json` and,
when the recorded Pillow/fontTools versions are installed, regenerates them and compares the
bytes. The build workflow installs exactly those versions (hash-pinned,
`scripts/inetrec/ui-assets-requirements.txt`) and `fonts-inter` in a venv and runs
`ui_assets.py check --strict --inter /usr/share/fonts/opentype/inter`, where any skipped
comparison is a failure, so every committed picture and font is proven to come from the generator.
`scripts/inetrec/preview_inetrec.py TWRES OUTDIR` draws PC sketches of the pages (layout only;
not screenshots of a phone). The "Web browser" and "Videos" rows are shown disabled with
"Coming in the next update" and have no action.

Tools (`curl`, `wpa_supplicant`, `wpa_cli`, `wpa_passphrase`, `jq`, `busybox`, CA bundle) are
built by `scripts/inetrec/build-tools.sh` (static arm64, Alpine 3.20, pinned sources) and added
by `scripts/inetrec/pack_inetrec.py`, which also generates the step zips
`/inetrec/engine/<step>.zip` (their update-binary runs `inetrec zip <step>`, so long steps get
TWRP's console and progress bar through the normal `flash` action).

## Rules the code keeps

- An OS zip is installed only after its size and SHA-256 equal the manifest's, checked after the
  download and again as the first zip of the install batch (`verify` step). A mismatch deletes
  the file.
- Downloads (manifests and zips) come only from this repository's release URLs; GitHub's
  redirect is followed by hand (`--max-redirs 0`) and only to GitHub's download hosts.
- The details page always shows the manifest's `boot_tested`, the data rule and, when the
  kernel partition is not the stock kernel, a Repair kernel warning for Android 12/13 builds.
- Erasing needs the typed word `ERASE`. The theme passes what was typed to the engine through
  `exportvar`, and the download step checks the word again before it starts.
- Threaded TWRP actions (`flash`, `wipe`, `cmd`) start only from a tap or Enter; actions that
  run at the end of an operation only change page (TWRP runs one threaded batch at a time).
  `pack_inetrec.py` checks this (`thread_check`).
- The list selections (`tw_inetrec_buildsel`, `tw_inetrec_netsel`) are emptied before their
  list page opens, so tapping the same entry again always opens it.
- A WPA3 password is the only secret written as plain text (`/tmp/inetrec/wpa.conf`, RAM,
  0600), and only until the connection attempt ends.
- The home page leads to every TWRP page it promises (Restore, Backup, Wipe, Advanced Wipe,
  Format Data, Mount, Terminal, Copy log, Reboot, Classic TWRP) and restarts only through
  TWRP's `rebootcheck` page (as TWRP's Reboot list: it restarts at once when an installed
  system is found and asks for a swipe only when none is found); no page of its own calls `reboot`, `wipe` or `flash`
  outside the step/install pages, and every one has a Back key. `scripts/twrp/twres_validate.py`
  checks this (`inetrec_contract`). The Startup menu rows close the overlay before opening a page.
  Back on TWRP's own pages follows TWRP's page tree (Advanced Wipe/Format Data -> Wipe,
  Terminal/Copy log -> Advanced); Home and the title bar return to Recovery Utilities.
- `disk_info` only reads (`/proc/partitions`, `/proc/mounts`, by-name links, `df`); `net_down`
  stops only the `wpa_supplicant` and the address/route this engine set up.
- `pack_inetrec.py check` refuses an image with less than 2 MiB spare in `erecovery_ramdisk`, a
  theme asset that differs from the repository, a missing Inter licence, or third-party product
  names in the theme or engine text (`branding_problems`: a short denylist of other vendors' OS,
  app and font names, whole words; the disclaimer sentence of the user documentation and the
  standard `META-INF/com/google/android` zip paths are allowed).
- Public images use `branding/logo.png` (`pack_inetrec.py check --default-logo`). For a personal
  copy with another logo: `pack_inetrec.py relogo IN.img OUT.img --logo FILE`.

## Wi-Fi start-up

Read from the stock JKM 9.1.0.373 firmware (`scripts/twrp/jkm_stock.py fetch`/`erecovery`; files
only parsed, never run): `erecovery_vendor` (= `recovery_vendor`) carries the Hi1102 firmware
(`/vendor/firmware/wifi_cfg`, `bfgx_and_wifi_cfg`, `bfgx_cfg` and the `cr4_asic.bin`,
`CPU_RAM_SCHED.bin`, `CPU_RAM_WBS.bin` they name) and `init.recovery.hi1102.rc`, but no
`cfg_jkm_*` board config; the stock kernel has the Hi110x driver built in (it creates `wlan0` at
boot; `wal_netdev_open` -> `wlan_pm_open` -> `firmware_download` runs when `wlan0` goes up). Huawei's
eRecovery (`/sbin/recovery`, from its strings) has a close-SELinux step, sets `wlan0` up with
`netcfg`, then starts `wpa_supplicant_hisi` with `nl80211` and `-ddd`, its control socket under
`/tmp/eRecovery/wifi`.

The engine (`wifi_start`): copies missing firmware/board-config files from the vendor partition
into the RAM `/vendor`, clears an rfkill soft block, stops an earlier wpa_supplicant of its own
that does not answer and removes its stale control socket, sets `wlan0` up itself (3 tries, error
kept; errors that waiting does not change, such as "No such device", are not retried), starts
`wpa_supplicant -B -d` (its exit code and stderr are kept; TWRP's update-binary pipe is closed for
the daemon so the step can end), and retries once (when SELinux was Enforcing, it first tries to
set it to Permissive; if the retry fails too, SELinux is set back to Enforcing). A failure names
the cause on the error page and prints a short report (chip, SELinux, `wlan0` result,
wpa_supplicant's own error, kernel lines) on the console; the Diagnostics file
(`InternetRecovery/diag-*-wpa.txt` on the microSD card) adds `ip link`, rfkill, `/proc/modules`,
SELinux denials, `/sys/hisys`, firmware listings and the wpa_supplicant output.

Safety: nothing is copied while Vendor is mounted in TWRP (then `/vendor` is a partition); the
vendor partition is mounted read-only (ext4 with `noload`, so no journal replay); an ini path
with `..` is ignored. wpa_supplicant prints a rejected config value in its parse errors at every
log level, so everything taken from its output for the screen, `inetrec.log` or the Diagnostics
file goes through `redact()` (quoted values of `Line N:` errors and any `psk=`/`password=`/
`passphrase=` line removed), and passwords with control characters are refused before
wpa_supplicant sees them.

## Tests

`python3 -m unittest discover -s tests/twrp -p 'test_inetrec.py' -v` (needs `jq` and `busybox`
on the PC for the engine tests; they run the engine against fake files, never a network).
They also check the home page rows and the Startup menu, the theme assets against
`assets.json` (both ways: nothing the theme loads is missing, nothing generated is unused), the
validator contract, the size gate, the branding denylist and a repository-wide check that the
desktop OS whose recovery inspired the layout is not named; a regeneration test of the images
runs only with the Pillow version recorded in `assets.json` (CI's `check --strict` always runs it).
