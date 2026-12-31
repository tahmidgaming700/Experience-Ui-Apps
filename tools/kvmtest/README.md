# kvmtest

Tells whether an ARM64 phone can run a **32-bit** ARM guest through KVM. iOS 1 to 7 is 32-bit, so
`/dev/kvm` alone is not enough. It starts a virtual machine with one CPU, runs a counting loop in it and
compares the speed with the same loop outside. It changes nothing on the phone.

```sh
./build.sh                       # clang, lld, linux-libc-dev-arm64-cross
adb root                         # userdebug builds; /dev/kvm is closed to ordinary apps
adb push kvmtest /data/local/tmp/
adb shell "chmod 755 /data/local/tmp/kvmtest; /data/local/tmp/kvmtest"
```

The last line is `RESULT: YES` or `RESULT: NO - reason`. Checked on emulated ARM64 machines
(`qemu-system-aarch64 -M virt`, Alpine's 3.21 kernel): Cortex-A57 with KVM (YES), the same without
(no `/dev/kvm`), and Neoverse N1, whose KVM only takes 64-bit guests.
