package com.experience.updater.logic

/**
 * The manual install steps (no root needed), for the JKM-LX2's stock-styled ExperienceTWRP,
 * whose main menu is: Reboot system now, Apply update from SD card, Apply update from ADB,
 * Factory data reset, Advanced options. Pure; unit-tested.
 */
object InstallSteps {
    fun manual(fileName: String, folder: String, offer: Offer): List<String> = buildList {
        if (offer.eraseData) {
            add("Back up everything you want to keep (photos, files, app data) to the microSD card or a computer. This erases the phone's internal storage, apps and accounts; the microSD card is not erased. The recovery can't back up the phone's data.")
        } else {
            add("Back up your files and app data first, to the microSD card or a computer. The recovery can't back up the phone's data.")
        }
        add("Charge the battery to at least 50%.")
        add("Turn the phone off.")
        add("Unplug the USB cable, then hold Power + Volume Up until the recovery opens.")
        add("Choose Apply update from SD card, open $folder, pick $fileName and confirm.")
        offer.build.extraFlash.forEach { add(it) }
        if (offer.eraseData) {
            if (!offer.build.selfErasing) {
                add("When the install has finished, go back to the main menu, choose Factory data reset and confirm. This erases the phone's internal storage, apps and accounts (not the microSD card).")
            } else if (offer.build.extraFlash.isEmpty()) {
                // Its own steps (extra_flash) already say what to do if it stops; else say it here.
                add("This zip erases the phone by itself (internal storage, apps and accounts; not the microSD card). Only if the recovery stops at its menu, choose Factory data reset and confirm.")
            }
        }
        add("Choose Reboot system now. The first start after an update takes several minutes.")
    }

    /** Shown before "Install automatically" (root): what the recovery will and won't do. */
    fun automaticNote(offer: Offer): String =
        "The updater writes an install command for the recovery (OpenRecoveryScript) and restarts into it. " +
            when {
                offer.eraseData && offer.build.selfErasing ->
                    "The recovery installs the zip, which then erases the phone by itself (see the steps; the updater itself never wipes anything)."
                offer.eraseData ->
                    "The recovery installs the zip and stays on its result screen. Then choose Factory data reset yourself (the updater never wipes anything), and Reboot system now."
                else -> "The recovery installs the zip and stays on its result screen. Then choose Reboot system now."
            }
}
