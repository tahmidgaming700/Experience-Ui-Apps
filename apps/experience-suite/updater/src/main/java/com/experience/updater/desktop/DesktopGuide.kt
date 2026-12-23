package com.experience.updater.desktop

/**
 * Upgrade instructions for Experience Desktop OS and the Experience apps it ships. Pure; unit-tested.
 *
 * The steps describe the installer of the base (install.img /scripts/1-install, from
 * BlissOS/bootable_newinstaller at the commit pinned as installer_source_ref in desktop-os/base.lock),
 * which Experience Desktop OS ships with only its labels and boot loader choice changed:
 *  - format_fs: the file system menu starts with "Do not re-format"; any other choice formats the
 *    partition ("ALL DATA IN THIS PARTITION WILL BE LOST").
 *  - The system is installed into the folder android-<VER> (VER is the Desktop OS version, set in the
 *    initrd's 00-ver), so 1.0 lives in android-1.0 and 1.0.1 goes to android-1.0.1.
 *  - try_upgrade: when that folder does not exist yet, folders on the partition that hold a system
 *    are listed, and the installer asks "An older version ... is detected. Would you like to
 *    upgrade it?" (or lets the user pick one when there are several). On yes the old folder is
 *    renamed to the new one, so its data folder stays; dalvik-cache and the Wi-Fi supplicant
 *    folder are cleared.
 *  - The boot loader (GRUB, BIOS or UEFI) is written before try_upgrade, with "set kdir=/android-<VER>"
 *    in its grub.cfg. Its question can be skipped ("Skip"), but then the grub.cfg of the first install
 *    stays, pointing to the old folder that try_upgrade renamed: nothing boots. So the steps say to
 *    install it again.
 *  - Then every system* and *.img file in the folder is deleted before the new files are copied.
 *    On FAT32, exFAT and NTFS partitions the user data is the file data.img, so it is deleted too
 *    and the installer offers to create a new, empty one. On ext4 and f2fs the data is the folder
 *    "data", which is kept.
 */
object DesktopGuide {
    /** The steps of an upgrade with the ISO [isoName] (already downloaded and verified). */
    fun upgradeSteps(isoName: String, version: String): List<String> = listOf(
        "Back up everything you want to keep (files, photos, app data) to another drive first. The installer has no backup of its own, and a wrong choice in it erases the partition.",
        "Write $isoName to a USB stick of 4 GB or more: copy it onto a stick prepared with Ventoy, or write it with Rufus in DD image mode, or with dd on Linux. Writing it erases the stick. The ISO is in this PC's Downloads folder: copy it to the Ventoy stick with Files, or copy it to a USB drive and write the stick on another computer.",
        "Restart the PC and start it from the USB stick (the PC's boot menu key is often F12, F11, F9 or Esc).",
        "In the stick's menu choose \"Experience Desktop OS $version - Install to hard disk\".",
        "Choose the partition where Experience Desktop OS is installed now.",
        "When asked for a file system, choose \"Do not re-format\". Any other choice formats the partition and erases everything on it.",
        "When the installer says \"An older version android-... is detected. Would you like to upgrade it?\", choose Yes. The old folder becomes the new version's folder and its data folder is kept.",
        "Install the GRUB boot loader again, do not Skip it: on a UEFI PC choose \"Grub2 EFI Bootloader\", on an older (BIOS) PC answer Yes to installing Grub2. The upgrade renames the folder to android-$version, and the old boot menu still points to the old folder, so without a new boot loader the PC does not start Experience Desktop OS.",
        "Let the installer copy the files, then restart and remove the USB stick.",
    )

    /** What the installer's source does not do, said before the steps. */
    val caveats: List<String> = listOf(
        "Only on partitions formatted ext4 or f2fs is your data kept: there it is a folder next to the system. On FAT32, exFAT or NTFS the installer deletes the data image (data.img) and offers a new, empty one.",
        "If you chose a separate data partition when you installed, choose it again and \"Do not re-format\" it.",
        "This upgrade path comes from the installer's source code. It has not been tried on a real PC.",
    )

    /** Experience apps preinstalled in Experience Desktop OS: package and name (desktop-os/apps.txt). */
    val APPS: List<Pair<String, String>> = listOf(
        "com.experience.desktopos" to "Experience Desktop",
        "com.experience.updater" to "Experience Updater",
        "com.experience.files" to "Files",
        "com.experience.notes" to "Notes",
        "com.experience.calculator" to "Calculator",
        "com.experience.calendar" to "Calendar",
        "com.experience.clock" to "Clock",
        "com.experience.gallery" to "Gallery",
        "com.experience.converter" to "Converter",
    )
}
