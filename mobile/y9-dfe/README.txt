Turning off Android's data encryption on the Huawei Y9 2019 (JKM-LX2)
=======================================================================

Short version: there is no TWRP zip for this, on purpose.

What you asked for
  A zip that turns off Android's data encryption, so that Altura OS Mobile (Linux) can read
  Android's files (photos, downloads and so on).

Why there is no zip
  - The setting that turns encryption on is in a file on the phone's "vendor" partition. That
    partition uses a read-only file system and is checked by the phone at every start. Changing
    it could stop the phone from starting, so we never write it.
  - The usual trick is to put a replacement for that file on the system partition. But both of
    our Android builds (PixelOS 14 and Pixel Experience 13) put a read-only system image on the
    phone. TWRP cannot add a file to it.
  - So a zip could only refuse, every time. We did not ship one.

What could work later
  A special PixelOS 14 build with the replacement file built into the system image. The pieces
  for it are prepared in this folder (system-overlay/), but no such build exists and it has not
  been tested on a phone. If you want it, ask for it. Using it would go like this:
    1. BACK UP FIRST. Copy everything you want to keep (photos, files, the /data/altura folder
       and its kernel backups) to a PC or the microSD card.
    2. Install that build's zip in TWRP.
    3. In TWRP: Wipe > Format Data > type yes. This ERASES EVERYTHING on the phone's internal
       storage. The zip never does this for you; you do it yourself, once.
    4. Start Android and set it up again.
  To undo it: install the normal build, then Format Data again (this erases everything again).

  Security warning: without encryption, anyone holding the phone can read every file on it,
  even if the screen is locked with a PIN. If the phone is lost, the files are readable.

What to do today (safe, nothing to erase)
  Use the microSD card. In Android, save or copy photos and files to the card (Files app).
  Altura OS Mobile can read the card. Android's internal storage stays encrypted and private.

Details and evidence: docs/y9-dfe/README.md in the repository.
