# Fixtures for tests/y9os/test_rootfs.py

- `fstab.synthetic`: SYNTHETIC vendor fstab (design 5.3). Not a real device file: lines from the
  stock JKM recovery.fstab and a Kirin 710 vendor fstab sample, chosen so that lxc-android's own
  mounter WOULD mount modem NV, modem log, TEE storage, cache, cust and splash2 from it.
- `units/`: copies of the hwcomposer unit files as shipped in Droidian snapshot 101.20261023
  (halium-wrappers: `android-service@.service`, `10-hwcomposer.conf`; phosh-config-hwcomposer:
  `20-phosh.conf`), used to test the offline "effective unit" parser. The test adds the
  `/etc` mask itself.
- `sysblock-jkm.json`: a fake `/sys/block` layout (eMMC with JKM partition names, boot and rpmb
  nodes, a microSD card, a UFS-style disk, a removable USB disk, loop/zram/dm devices). The test
  builds the tree from it.
