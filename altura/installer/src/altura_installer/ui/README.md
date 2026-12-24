# "Install Altura OS" window (altura_installer.ui)

Our own installer UI (Altura OS 1.1; replaces Calamares). GTK 4 + libadwaita, Experience UI glass
look (dark, translucent cards on the Altura wallpaper). It runs as the live user; only the disk
work runs as root, in `/usr/libexec/altura/altura-install-helper` started through `pkexec`
(polkit action `org.altura.installer.install`).

Started by `/usr/bin/altura-installer` (desktop entry "Install Altura OS",
`/usr/share/applications/altura-installer.desktop`).

## Pages

1. **Welcome**: "Try Altura OS first" note; checks: a disk of at least 29 GiB (read from
   `/sys/block`, the live USB stick is left out), memory (warning below 3.5 GiB), battery
   (warning when on battery, from `/sys/class/power_supply`), Secure Boot (warning when the
   `SecureBoot-8be4df61-...` EFI variable is 1: the kernel is unsigned, Secure Boot must be off),
   internet (not needed). Searchable language list.
2. **Keyboard**: layouts and variants from `/usr/share/X11/xkb/rules/evdev.lst` (built-in short
   list if missing), test field.
3. **Time zone**: searchable list from `/usr/share/zoneinfo/zone.tab` grouped by region, local
   time preview. Default: the live session's zone (`timedatectl`), else the language's country
   (bn_BD -> Asia/Dhaka), else UTC.
4. **Disk**: runs `pkexec altura-install-helper --probe` once when the page is first shown
   (spinner; "Refresh" button to look again). Every disk except the live medium gets a
   proportional bar of its partitions (OS names, labels) and free space. Options: erase the disk
   (red warning listing every partition that will be deleted), install alongside (largest free
   region of at least 29 GiB; otherwise it explains how to shrink Windows in Disk Management),
   replace a partition (advanced; never the EFI system partition; a partition with an operating
   system is never preselected). The bar recolours for the choice: red = erased, green = where
   Altura OS goes.
5. **Your account**: name, user name (suggested from the name), password twice (warning under 8
   characters, strength hint; any non-empty password is accepted), computer name, automatic
   login. Checks come from `altura_installer.plan`.
6. **Summary**: everything in plain words; the destructive action in bold in a red card. The
   button says "Erase and install" and asks again in a dialog for "erase" and "partition".
7. **Progress**: writes the plan (mode 0600, `plan.write_plan_file`), runs
   `pkexec altura-install-helper --install PLAN --confirm-stdin` and reads its JSON lines
   asynchronously. Step list, progress bar, feature slides, "Show details" log. The helper re-checks
   the disks, then asks `confirm` and waits. The window answers `go` on the helper's stdin, or
   `cancel` if Cancel was clicked. Once `go` is sent the disk may be changing, so Cancel is disabled
   from then on. The window cannot be closed while installing.
8. **Finished**: "Restart now" (`systemctl reboot`) / "Keep trying Altura OS"; on error the
   message, "Show log" and "Copy log" (`/var/log/altura-installer.log`, or the collected output
   if that file cannot be read).

Back/Next are in the bottom bar (48 px touch targets); Alt+Left / Alt+Right also work. Content
is clamped to 860 px and scrolls, so it fits 1024x768 and 1366x768.

## Code

| File | What | GTK? |
| --- | --- | --- |
| `logic.py` | sizes, checks, disk bar layout, install options, plan building, summary text, progress parser | no |
| `lists.py` | languages, keyboard layouts, time zones | no |
| `sysinfo.py` | battery, Secure Boot, memory, disk sizes, live medium | no |
| `fake.py` | sample probe + fake helper for `ALTURA_INSTALLER_FAKE` | no |
| `style.py` | CSS | no |
| `app.py` | the window | yes |

The progress fraction from the helper is treated as the overall fraction (0..1) and never moves
backwards; steps never move back either.

Unit tests: `tests/altura/test_installer_ui.py`.

## Development

    ALTURA_INSTALLER_LIB=altura/installer/src altura/installer/bin/altura-installer   # real helper
    ALTURA_INSTALLER_FAKE=1 ...      sample disks (Windows dual-boot SSD, blank HDD, the USB stick),
                                     fake helper: nothing is read as root or changed
    ALTURA_INSTALLER_FAKE=error      the fake helper fails at the boot loader step
    ALTURA_INSTALLER_FAKE=hold       the fake helper stops in the middle of copying
    ALTURA_INSTALLER_PAGE=disk|user|summary|progress   (fake mode) start there with sample answers
    ALTURA_INSTALLER_MODE=erase|free_space|partition, ALTURA_INSTALLER_DISK=/dev/sdb  (fake mode)
    ALTURA_INSTALLER_CONFIRM=1, ALTURA_INSTALLER_SHOWLOG=1, ALTURA_INSTALLER_FAKE_CHECKS=battery,secureboot,lowram
    ALTURA_INSTALLER_MAXIMIZE=0      do not maximise the window
    ALTURA_INSTALL_HELPER=/path      another helper (still run through pkexec)

**Not verified:** the window has only been run headless under labwc with the fake helper (GTK
4.14 / libadwaita 1.5 on the build host). It has not been run on Debian trixie (GTK 4.18 /
libadwaita 1.7), with the real helper, or on a real PC.
