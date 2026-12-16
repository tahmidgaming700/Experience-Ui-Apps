# twrp/inetrec: Internet Recovery for JKM-LX2 (erecovery_ramdisk)

User documentation: [docs/releases/jkm-lx2-internet-recovery.md](../../docs/releases/jkm-lx2-internet-recovery.md).
Unofficial, not tested on a phone.

## Layout

| Path | What |
|---|---|
| `patches/0003-gui-exportvar-importvar.patch` | TWRP GUI actions `exportvar`/`importvar`: copy a `tw_inetrec_*` variable to `/tmp/inetrec/vars/<name>` (0600) and read `<name>.out` back, so user input never reaches a shell command line or recovery.log |
| `theme/inetrec.xml` | The pages (home `main2`, Wi-Fi, build list, confirmations, updater screen). TWRP's own home page is renamed `twrp_main` ("Classic TWRP") |
| `ramdisk/inetrec/bin/inetrec` | The engine (POSIX sh, run by busybox): Wi-Fi/USB, DHCP, clock, manifests, download + verify, kernel repair, diagnostics |
| `ramdisk/inetrec/lib/builds.jq` | Manifest (schema 1 and 2) to build-list TSV; refuses anything it cannot check |
| `ramdisk/inetrec/etc/udhcpc.script` | DHCP hook (address, route, DNS into `/tmp/inetrec`) |
| `ramdisk/init.inetrec.rc` | Boot service: clears a `boot-erecovery` misc command only |
| `ramdisk/inetrec/licenses/` | Licence texts not already in `/licenses` |
| `branding/logo.png` | The updater-screen logo (Experience mark, `scripts/twrp/skin.py draw_mark`) |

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
- Public images use `branding/logo.png` (`pack_inetrec.py check --default-logo`). For a personal
  copy with another logo: `pack_inetrec.py relogo IN.img OUT.img --logo FILE`.

## Tests

`python3 -m unittest discover -s tests/twrp -p 'test_inetrec.py' -v` (needs `jq` and `busybox`
on the PC for the engine tests; they run the engine against fake files, never a network).
