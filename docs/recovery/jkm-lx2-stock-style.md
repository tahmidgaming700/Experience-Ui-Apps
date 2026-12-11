# Stock-Android-style recovery skin for the Huawei Y9 2019 (JKM-LX2)

A different look for the same **unofficial Experience build of TWRP 3.7.0_11**
([jkm-lx2.md](jkm-lx2.md)). It looks like the plain AOSP recovery that Android
phones ship with. It is not an official TWRP (TeamWin) release and has nothing to do with Huawei
or Google.

> **Not boot-tested and not tried on a phone.** Nobody who made this image has run it on a JKM
> device or in an emulator. Every check below is static: the XML parses, every reference
> resolves, only the theme changed, the image fits the partition, and the previews were drawn
> by a script on a PC. None of this shows that the image boots, that touch works, or that
> the pages look the same on the phone as in the previews. Everything that applies to the
> plain image (unlocked bootloader, backups, the way back to stock) applies here too.

## What it is

It is a **theme-only** change to the released `ExperienceTWRP-jkm-lx2.img`. Only three files in
the ramdisk are rewritten: `twres/ui.xml`, `twres/portrait.xml` and `twres/splash.xml`. 51 PNGs
are added: `twres/images/stock_dots001-048.png`, `stock_progress_empty/fill.png` and
`stock_pad.png`. Everything else is byte-for-byte the same as the released image: the TWRP
binaries, init, sepolicy, the fstab, the kernel-less v0 boot header layout and the licences.
`stock_style.py compare` proves this for every build. The source is the same GPL TWRP; this
skin only adds XML and generated images.

Nothing is spoofed. The header shows the real TWRP version (`TWRP %tw_version%`, so
`TWRP 3.7.0_11-Experience-unofficial`). The About page credits TWRP/TeamWin and says the image
is untested. No Google or Huawei logo is drawn anywhere. The busy animation is four plain
coloured dots in blue #4285F4, red #EA4335, yellow #FBBC05 and green #34A853. It is not the
"G" logo or any other trademark.

## What it looks like

The design is AOSP stock recovery: a black background with left-aligned text in AOSP's
colours (yellow `#F9C200` info lines, blue `#006A9D` menu rows, white on blue when pressed,
red `#F70006` for warnings). The Experience logo and the TWRP top bar are gone from the new
pages. The splash screen is plain black with a small grey `TWRP <version>` line.

Header on every new page:

    Android Recovery
    Huawei Y9 2019 (JKM)
    TWRP 3.7.0_11-Experience-unofficial
    Tap an option to select it.
    ------------------------------------

Main list (this replaces TWRP's home page, `main2`):

| Row | Does |
|---|---|
| Reboot system now | TWRP's normal reboot to system (sets `tw_reboot_param=system`, so a value left by an Advanced reboot row is never reused; still shows TWRP's "no OS installed" warning if it applies) |
| Apply update from SD card | mounts `/external_sd`, opens a picker that shows `.zip` files only, then a confirm page with "No" at the top and "Yes - install" low on the screen, then the Installing page |
| Apply update from ADB | AOSP sideload text ("Now send the package you want to apply to the device with `adb sideload <filename>`...") plus a Cancel row, then the Installing page |
| Factory data reset | confirm page: "This erases internal storage, apps and accounts. The microSD card is kept." with "No" at the top and "Yes - erase all data" low on the screen. It runs TWRP **Format Data** (`wipe DATAMEDIA`, the same as Wipe > Format Data), then wipes `/cache`. It does not use TWRP's "wipe data" (which keeps internal storage). |
| Advanced options | see below |

**Advanced options** gives a way into every original TWRP page: Install (TWRP), Wipe, Backup,
Restore, Mount, File manager, Terminal, Settings, Advanced (TWRP), View recovery logs, Reboot
to bootloader (fastboot), Reboot recovery, Power off and About. It also has More reboot
options, "Classic TWRP menu" (TWRP's original home page, kept unchanged as `twrp_main`) and
Back. The original TWRP pages keep the Experience theme. The Home key and TWRP's back
navigation return to the new main list.

**Installing page.** This is the four-dot animation (48 frames, looping) with
"Installing system update..." or "Erasing..." under it, and a thin progress bar. The result
page says "Update complete." or "Installation failed." (and "Data wipe complete." / "Data wipe
failed." for a reset), with the rows Reboot system now, Reboot recovery, View recovery logs and
Back.

**No confirmation by double tap.** TWRP picks a list row when the finger lifts and does not
ignore taps right after a page change. So the "Yes - erase all data" and "Yes - install" rows
are in their own list at theme y 1560, below every touch row of the page that opens them (the
main list ends at about y 880; the SD card picker is y 400-1300 and its Back row y 1320-1450).
`twres_validate.py` fails the build if a "Yes" row lies under a touch area of its opening page.

The same screen covers **OpenRecoveryScript** runs, such as the personal update zip from
the updater app. These are drawn as an overlay on TWRP's `action_page` while
`tw_action=openrecoveryscript`:

- A script with an `install` command (TWRP sets "Installing Zip") or `sideload` shows
  "Installing system update...".
- A script with no text (for example `format data` / `wipe cache`) shows "Erasing...".
- Any other step shows "Please wait..." (for example the personal update's erase check, a `cmd`
  line, for which TWRP sets "Running Command", and the `wipe cache` after it).

When the script succeeds, TWRP reboots to system by itself, as it always does. When it fails,
TWRP returns to the main list, and the main list shows a red "Installation failed." line with
"See Advanced options > View recovery logs.". Non-script actions started from the TWRP pages
still finish on TWRP's own completion page.

Previews: running `python3 scripts/twrp/stock_style_preview.py <stock.img> <dir>`
(needs Pillow) draws 21 pages at 1080x2340 plus `installing.gif`. The renderer only
approximates TWRP. It uses the same fonts and the same 1080x1920 to 1080x2340 scaling, but
does not wrap console lines and is not pixel-exact.

## Build it

    bash scripts/twrp/make-stock-style.sh ExperienceTWRP-jkm-lx2.img ExperienceTWRP-jkm-lx2-stock.img

- **Input:** only the released image. Check it against the `twrp-jkm-lx2` release's
  `SHA256SUMS` first. The skin was validated against sha256
  `d5784d562e001e79dd484a0a3d5f783d1ecbdd940d2eb0839fd2e38538d7967b` (16238592 bytes).
  With `STOCK_STYLE_STRICT=1` the script refuses any other input. Without it, it warns and
  continues as long as every theme anchor matches, and it always refuses a recovery binary
  that is not TWRP 3.7.0_11.
- **Downloads:** none. The animation frames, the progress bar and the pad image are generated
  by `scripts/twrp/stock_style.py` using only the Python 3 standard library. The output is
  deterministic for a given input and zlib version.
- **Checks:** the script exits 0 only if all of these pass:
  - `stock_style.py compare`: only the 3 theme files changed, only `stock_*.png` were added
    (0644 root:root), and the header fields are unchanged.
  - `twres_validate.py` (`--base` = the input):
    - XML parses; every page, template, style, font, image and animation is defined.
    - Animation frames are contiguous and the same size; actions are known.
    - The stock rows are as specified; no "wipe data"; the reset is DATAMEDIA + /cache.
    - Every original page is unchanged except `main2` (renamed `twrp_main`, verbatim) and
      `action_page` (one completion action split, plus the overlay).
    - No page is lost from reachability.
  - `bootimg_v0.py info` on both images.
  - The size against `recovery_ramdisk` (33554432 bytes).
- **Optional:** with `JKM_STOCK_JSON=<stock.json from jkm_stock.py fetch>`, the device checks
  from `jkm_stock.py check` also run (header vs stock, fstab names, ramdisk contents).
  `STOCK_STYLE_REPORT_DIR=<dir>` keeps the JSON reports.

Tests: `python3 -m unittest discover -s tests/twrp -v`. These build a synthetic image. Set
`STOCK_STYLE_IMG=<released img>` to also build and validate the real one.

## Flash it

You need the same things as for the plain image (see [jkm-lx2.md](jkm-lx2.md)): an
**unlocked** bootloader, EMUI 9.1, and a backup. Power off, hold Volume Down and plug in USB
to reach Huawei fastboot mode, then:

    fastboot flash recovery_ramdisk ExperienceTWRP-jkm-lx2-stock.img

To go back, flash the plain `ExperienceTWRP-jkm-lx2.img` or the stock `RECOVERY_RAMDISK.img`
the same way.

## Known limits (static analysis only, see the warning at the top)

- **Not boot-tested, not tried on a phone.** Touch positions, font sizes and spacing come from
  TWRP's theme scaling and the previews, not from the screen.
- **Progress bar.** TWRP's bar only moves if the zip's updater sends `set_progress`/`progress`
  (the personal update zip's `update-binary-pe-pure` does). For a zip whose updater sends
  neither, the bar stays empty and the animation is the only sign of activity, and on ADB
  sideload the waiting text and Cancel row stay until a zip reports progress; the install itself
  still runs and ends on the result page.
- **"Erasing..." is a heuristic.** It is chosen because TWRP leaves the ORS step text empty
  for non-install commands, so a script that does something else with no text also says
  "Erasing...".
- **ORS on an encrypted /data.** TWRP only runs OpenRecoveryScript when `/data` is not
  flagged encrypted. This build has no decryption support, so the flag is expected to stay off,
  but this has not been checked on a phone.
- **TWRP's own prompts still appear.** These include the "Keep System Read only?" page on first
  boot and the reboot "no OS installed" check. They use the original TWRP style.
- A failed ORS script lands on the main list with a red banner, not on a result page.
