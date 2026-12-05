## Test record for this build (EXP1.0.1.202612041906)

Run on GitHub Actions against the exact file the updater offers (968,418,104 bytes, SHA-256 `158b0cbb38a809dbdfcc8ff3427c646d77257eef3d92f732c17d552e1382922a`).

| Check | Result |
|---|---|
| Static image verification | 71 of 71 checks passed |
| Apps on an Android 11 emulator (the published APKs) | all 15 launch and keep running; launcher drawer, Desktop preview and System updates against the live manifest work |
| OTA manifest (own format) vs this release's file | size and SHA-256 match |
| LineageOS Updater format | a document *derived* from the manifest validates against a schema reconstructed from the lineage-18.1 Updater parser. The published manifest is Experience UI's own format and is not a LineageOS document. The LineageOS Updater is not shipped and cannot install a raw `.img.xz` |
| Treble compatibility with an Android 11 arm64 vendor (Google emulator image), static | compatible (5 of 5 rules) |
| Treble compatibility with the LineageOS 24.0 UTM VM vendor (Android 17), static | **incompatible**, as Treble requires: a GSI may be newer than its vendor, never older |

**Boot attempts under QEMU (software emulation, SELinux permissive) — none reached a booted system.**

- On the LineageOS 24.0 UTM VM (its kernel and vendor, GSI attached as `/system`): kernel panic in the VM's own first-stage init after 10 s, before any code from this image ran. The unmodified VM itself was still starting when its 15-minute limit ended.
- On Google's Android 11 emulator kernel and vendor: this image's init ran, loaded its SELinux policy and started services up to zygote, which then restarted in a loop; `system_server` never appeared. This needed two edits to the vendor test fixture; with the vendor untouched the run ended earlier.

**Still not covered: a boot on a physical device.** These results show how far early boot gets in two virtual machines, not that the image boots to a usable system.
