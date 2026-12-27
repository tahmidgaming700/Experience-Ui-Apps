Huawei Y9 2019: Chinese firmware conversion kit (JKM-AL20, all/cn, 9.1.0.231)

Read docs/y9-cn-convert/README.md first. Not tested on a phone. The conversion erases everything
on the phone and replaces TWRP, eRecovery (Internet Recovery), the bootloaders and the partition table.

  y9-cn-backup.sh     read-only check (oeminfo, battery) and backup of the firmware partitions it
                      overwrites (not system/vendor/userdata)
  get-cn-firmware.sh  downloads the three official packages from Huawei and checks them
  firmware.lock       the pinned packages (URL, name, MD5, size)

No firmware is stored here: it is Huawei's and is downloaded from Huawei's update server.
