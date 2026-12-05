### Test record for this build (EXP1.0.1.202612041906)

- Apps on an Android 11 emulator (the published APKs): all 15 launch and keep running; System updates reads the live manifest.
- OTA manifest vs this release's zip: size and SHA-256 match.
- LineageOS Updater format: a document *derived* from the manifest validates against a schema reconstructed from the lineage-18.1 Updater parser, and its entry meets that Updater's listing rules. The published manifest is Experience UI's own format; the LineageOS Updater app is not shipped, and no install through it was attempted.
- **Not covered: booting or installing on the tablet itself.** No virtual-machine boot was attempted for this device image.
