# Installing Altura OS 1.1

> **Not tested on any real PC.** These steps follow the image's design and were only checked in QEMU
> virtual machines. Installing **erases the disk you choose**. Back up everything first, and try
> Altura OS live before you install it.

## 1. Check the PC

| | Needed |
|---|---|
| Processor | 64-bit (x86_64) Intel or AMD |
| Memory | 4 GB RAM minimum, 8 GB recommended |
| Disk | 32 GB or more for the installation |
| USB stick | 4 GB or more, for the live system (it is erased) |
| Firmware | UEFI (recommended) or legacy BIOS. The firmware's own logo in the boot animation needs UEFI boot; with BIOS boot the animation shows the maker's name instead. |
| Secure Boot | **Must be off** (see below) |

Phones and tablets with ARM chips cannot run this ISO. See [mobile-plan.md](mobile-plan.md).

## 2. Turn off Secure Boot

Our kernel is compiled by our own build from kernel.org's source. It is not signed with a key that
PC firmware trusts, so with Secure Boot on the firmware (or the boot loader) refuses to start it.

1. Open the firmware settings: press the setup key right after switching on (often F2, Del, F10 or
   Esc; the PC usually shows which one), or on Windows use *Settings → Recovery → Advanced startup →
   UEFI Firmware Settings*.
2. Find **Secure Boot** (often under *Boot* or *Security*) and set it to **Disabled**. Some PCs ask you
   to set a supervisor password first.
3. **Keep the boot mode on UEFI.** On many laptops the menu that turns Secure Boot off also offers
   a "Boot Mode" of *UEFI* or *Legacy*/*CSM*. Altura OS needs only Secure Boot off; leave the boot
   mode on UEFI. In Legacy mode the PC still starts Altura OS, but the firmware hands no logo to the
   operating system, so the boot animation shows the maker's name instead of the logo.
4. Save and exit.

If the PC has BitLocker or another disk encryption, write down its recovery key before you change
firmware settings: Windows may ask for it at the next start.

## 3. Download and check

From the release `altura-os-1.1` on GitHub, download `AlturaOS-1.1-x86_64.iso` and `SHA256SUMS`.

If the ISO is split into parts (`AlturaOS-1.1-x86_64.iso.part00`, `.part01`, …), download every part
and join them:

- Windows (Command Prompt, in the download folder):
  `copy /b AlturaOS-1.1-x86_64.iso.part00 + AlturaOS-1.1-x86_64.iso.part01 AlturaOS-1.1-x86_64.iso`
  (every part, in order, with `+` between them);
- Linux: `cat AlturaOS-1.1-x86_64.iso.part* > AlturaOS-1.1-x86_64.iso`.

Check the download:

- Linux: `sha256sum -c SHA256SUMS --ignore-missing`
- Windows (PowerShell): `Get-FileHash AlturaOS-1.1-x86_64.iso -Algorithm SHA256`, then compare with
  the line in `SHA256SUMS`.

Do not use a file whose checksum does not match.

## 4. Make a live USB stick

Writing the stick **erases everything on it**. Use one of these:

- **Ventoy** (Windows or Linux): install Ventoy on the stick once, then copy the ISO file onto it. You
  can keep several ISOs on one Ventoy stick.
- **Rufus** (Windows): select the stick and the ISO, press *Start*, and when Rufus asks, choose
  **"Write in DD Image mode"** (ISO mode can break the boot).
- **balenaEtcher** (Windows, Linux): *Flash from file* → the ISO → the stick → *Flash*.
- **dd** (Linux): `lsblk` to find the stick (for example `/dev/sdb`), then
  `sudo dd if=AlturaOS-1.1-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync`.
  Writing to the wrong device destroys its data.

## 5. Start it live

1. Plug in the stick and switch on the PC. Open the boot menu (often F12, F11, F9, F8 or Esc) and pick
   the USB stick (on UEFI PCs, the entry that starts with "UEFI").
2. Choose **"Altura OS 1.1 (Live)"** in the menu.
3. The boot animation appears (with your PC maker's logo on most UEFI PCs; otherwise the maker's name
   as text, or the Altura OS mark), and then the desktop. The live session logs in by itself as the
   user `altura`.

Nothing you do in the live session is kept after a restart. Use it to check Wi-Fi, sound, graphics,
the touchpad and sleep on your PC before you install: open quick settings (the network, volume and
battery icons at the right of the taskbar), press the arrow next to **Wi-Fi**, pick your network and
type its password.

### In a virtual machine instead

Give the VM 4 GB of RAM (8 GB is better), 2 or more CPUs, a 32 GB disk, and the ISO as a CD/DVD. QEMU/KVM,
GNOME Boxes, virt-manager, VirtualBox and VMware are all fine; only QEMU was tested. With UEFI
firmware in the VM, the boot animation shows the VM firmware's logo; with BIOS firmware it shows the
maker name the VM reports (or the Altura OS mark if it reports none).

## 6. Install to a disk

Altura OS 1.1 has its own installer, **Install Altura OS**, which replaces the one of 1.0. Start it from the
icon on the live desktop, from the Start menu, or with **"Install Altura OS 1.1"** in the boot menu.

1. **Back up** everything on the PC.
2. **Welcome**: the installer checks the PC first (disk of 29 GiB or more is required; less than
   4 GB of RAM, running on battery and Secure Boot being on are shown as warnings). Pick your
   language.
3. **Keyboard** and **Time zone**.
4. **Disk**. Every disk is drawn as a bar with its partitions and the systems on it. The USB stick
   you started from is never offered. Choose one of:
   - **Install alongside** the systems already on the disk, in free space of 29 GiB or more. Windows
     and its partitions are kept and appear in the boot menu. If there is no such free space, the
     installer explains how to make some with *Shrink Volume* in Windows *Disk Management* first.
   - **Erase the disk and install**: the whole disk is erased. The installer lists every partition
     and system that will be lost, in red.
   - **Replace a partition**: only the chosen partition is erased (the EFI system partition is never
     offered).
5. **Your account**: your name, a user name, the computer's name and a password; optionally sign
   in automatically.
6. **Summary**: check what will happen. For erase and replace, the installer asks once more.
7. The installation copies the system, sets up your account, language and keyboard, and installs
   the GRUB boot loader (UEFI or BIOS, matching how you started the live system). In our virtual
   machine tests without hardware acceleration it took about 13–15 minutes; on a real PC it should be
   quicker, but that has not been measured. When it finishes, choose **Restart now** and remove the
   USB stick.

If something fails, the last page shows the error, says whether the disk was already changed, and
offers **Show log** (the full log is also in `/var/log/altura-installer.log`).

**The boot menu.** An installed Altura OS always shows the GRUB menu for 5 seconds before it starts
(also when it is the only system), with Windows and other systems on the disk listed. If your PC
goes straight into Altura OS without a menu, see Troubleshooting below.

## 7. After installing

- **Settings** has Network & internet (Wi-Fi, saved networks, airplane mode), Bluetooth, Display,
  Sound, Power & battery, Devices (mouse, touchpad, keyboard layouts, printers), Personalization
  (including the boot picture), Apps, Accounts, Time & language, Accessibility, Update & security
  and About.
- Settings → Apps shows whether Wine, Waydroid and Flathub are ready; see [apps.md](apps.md).
- Debian's updates for the programs underneath can be installed in Settings → Update & security, or
  with `sudo apt update && sudo apt upgrade`.
  Altura OS's own parts and the kernel change only with a new Altura OS release.
- If something does not work on your PC, note the PC model and what fails, and open an issue in the
  repository. Logs: `journalctl -b` and `/run/altura/brand.json` (what the boot splash read).

## Troubleshooting

| Problem | Try |
|---|---|
| The PC does not list the USB stick | Rewrite the stick (Rufus: DD Image mode); try another USB port; turn off "Fast Boot" in the firmware. |
| "Secure Boot violation" or "invalid signature" | Secure Boot is still on; turn it off (step 2). |
| Black screen after the boot menu | Wait a minute; the graphics driver may take over late. If it stays black, restart and choose **"Altura OS 1.1 (Live, safe graphics)"** in the boot menu: it starts without the graphics card's own driver (`nomodeset`; slower, fixed resolution). Also try the other graphics output; hardware support is untested. |
| The boot animation shows the maker's name (or the Altura OS mark) instead of the maker's logo | The firmware gave Altura OS no logo. Most often the PC was started in Legacy/CSM mode: set the boot mode back to UEFI (keep Secure Boot off). Some firmware gives no logo at all, or one Linux cannot use; Settings → Personalization → Boot animation says which, and **Use a picture…** lets you choose your own picture for the boot animation. |
| Text instead of the boot animation | Remove any `console=ttyS0` from the kernel command line, or add `plymouth.ignore-serial-consoles`. |
| No boot menu: the installed system starts Altura OS directly | Altura OS's installer always sets a 5 s visible menu. Check that the PC really starts the disk's "altura" entry (firmware boot order) and not another boot loader. Hold **Shift** (BIOS) or press **Esc** (UEFI) right after the firmware logo to force the menu. On a system installed with 1.0, run `sudo update-grub` after setting `GRUB_TIMEOUT=5` and `GRUB_TIMEOUT_STYLE=menu` in `/etc/default/grub`. |
| No Wi-Fi networks listed | Open Settings → Network & internet → *Wi-Fi hardware*. It says whether a Wi-Fi card was found, which driver it uses, and whether it is blocked. "Turned off by a hardware switch or key": press the laptop's Wi-Fi key (often Fn plus a key with an antenna symbol) or switch. On some laptops the firmware's own driver wrongly reports a hardware block; `/run/altura/rfkill-note` then names the driver (Settings and quick settings show this note), and the kernel argument `altura.rfkill_quirk=unload` tests the fix for one boot. Broadcom chips without a free driver use the included `wl` driver automatically. Untested on real hardware. |
| Bluetooth device asks for a PIN | Not supported by Settings yet: use `bluetoothctl` in a terminal. |
