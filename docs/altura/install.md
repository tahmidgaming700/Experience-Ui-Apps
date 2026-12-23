# Installing Altura OS 1.0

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
| Firmware | UEFI or legacy BIOS. The maker-logo boot animation needs UEFI. |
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
3. Save and exit.

If the PC has BitLocker or another disk encryption, write down its recovery key before you change
firmware settings: Windows may ask for it at the next start.

## 3. Download and check

From the release `altura-os-1.0` on GitHub, download `AlturaOS-1.0-x86_64.iso` and `SHA256SUMS`.

If the ISO is split into parts (`AlturaOS-1.0-x86_64.iso.part00`, `.part01`, …), download every part
and join them:

- Windows (Command Prompt, in the download folder):
  `copy /b AlturaOS-1.0-x86_64.iso.part00 + AlturaOS-1.0-x86_64.iso.part01 AlturaOS-1.0-x86_64.iso`
  (every part, in order, with `+` between them);
- Linux: `cat AlturaOS-1.0-x86_64.iso.part* > AlturaOS-1.0-x86_64.iso`.

Check the download:

- Linux: `sha256sum -c SHA256SUMS --ignore-missing`
- Windows (PowerShell): `Get-FileHash AlturaOS-1.0-x86_64.iso -Algorithm SHA256`, then compare with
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
  `sudo dd if=AlturaOS-1.0-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync`.
  Writing to the wrong device destroys its data.

## 5. Start it live

1. Plug in the stick and switch on the PC. Open the boot menu (often F12, F11, F9, F8 or Esc) and pick
   the USB stick (on UEFI PCs, the entry that starts with "UEFI").
2. Choose **"Altura OS 1.0 (Live)"** in the menu.
3. The boot animation appears (with your PC maker's logo on most UEFI PCs, or the Altura OS mark), and
   then the desktop. The live session logs in by itself as the user `altura`.

Nothing you do in the live session is kept after a restart. Use it to check Wi-Fi, sound, graphics,
the touchpad and sleep on your PC before you install.

### In a virtual machine instead

Give the VM 4 GB of RAM (8 GB is better), 2 or more CPUs, a 32 GB disk, and the ISO as a CD/DVD. QEMU/KVM,
GNOME Boxes, virt-manager, VirtualBox and VMware are all fine; only QEMU was tested. With UEFI
firmware in the VM, the boot animation shows the VM firmware's logo; with BIOS firmware it shows the
Altura OS mark.

## 6. Install to a disk

1. **Back up** everything on the PC. If another system (for example Windows) is on the disk you pick,
   it will be erased with all its files.
2. In the live session, open the Altura OS installer from the desktop or the Start menu.
3. Choose language, time zone and keyboard.
4. Choose the disk. **The whole disk you choose is erased.** Choose carefully if the PC has more than
   one disk.
5. Create your user name and password.
6. Start the installation. When it finishes, restart and remove the USB stick.

The installer sets up the GRUB boot loader (UEFI or BIOS, matching how you started the live system).

## 7. After installing

- Settings → Apps shows whether Wine, Waydroid and Flathub are ready; see [apps.md](apps.md).
- Debian's updates for the programs underneath can be installed with `sudo apt update && sudo apt upgrade`.
  Altura OS's own parts and the kernel change only with a new Altura OS release.
- If something does not work on your PC, note the PC model and what fails, and open an issue in the
  repository. Logs: `journalctl -b` and `/run/altura/brand.json` (what the boot splash read).

## Troubleshooting

| Problem | Try |
|---|---|
| The PC does not list the USB stick | Rewrite the stick (Rufus: DD Image mode); try another USB port; turn off "Fast Boot" in the firmware. |
| "Secure Boot violation" or "invalid signature" | Secure Boot is still on; turn it off (step 2). |
| Black screen after the boot menu | Wait a minute; the graphics driver may take over late. If it stays black, restart and choose **"Altura OS 1.0 (Live, safe graphics)"** in the boot menu: it starts without the graphics card's own driver (`nomodeset`; slower, fixed resolution). Also try the other graphics output; hardware support is untested. |
| The boot animation shows the Altura OS mark instead of the maker's logo | Normal on BIOS boot, on PCs whose firmware gives no logo, and in VMs with BIOS firmware. |
| Text instead of the boot animation | Remove any `console=ttyS0` from the kernel command line, or add `plymouth.ignore-serial-consoles`. |
| No Wi-Fi | Some Wi-Fi chips need firmware Debian ships separately; check the release's package list. Untested on real hardware. |
