# Altura OS on phones: research and plan

Status: **research and planning only.** Nothing in this document has been
built or run on any phone. No Altura OS image for phones exists yet. Altura
OS 1.0 Desktop is an x86_64 PC system and does not run on phones at all.
Phones use arm64 chips and need a separate build.

Research date: 2026-12-23. Web pages change; re-check the sources before
acting on them. Where a fact comes only from a search-engine excerpt or a
community post, this document says so.

---

## 1. Short answer

* **No single image can boot "all phones".** Phones have no common firmware
  standard like the PC's UEFI/ACPI. Each phone needs its own kernel (or at
  least its own kernel build and device tree) and its own vendor drivers.
  Section 6 lists what is realistic.
* **Mainline Linux on the Huawei Y9 2019 (Kirin 710) is not realistic today.**
  The upstream kernel has no support for this chip, and nobody has published
  even a start on it.
* **The realistic route for this phone is the "Halium" route** (the way
  Ubuntu Touch and Droidian run on Android phones). It keeps Huawei's
  Android 9 vendor drivers and an Android-style 4.9 kernel built from
  source, and runs a normal Debian-based Linux system on top.
  **No working port exists for any Kirin 710 phone.** I found one unfinished
  community attempt (section 4.3).
* **Recommendation:** start with a build-only phase in GitHub Actions: a
  Halium-ready Kirin 710 kernel plus an arm64 Altura OS Mobile root
  filesystem based on Droidian's packages. Then do a careful, step-by-step
  test on the phone, flashing only the `kernel`, `system` and `userdata`
  partitions and keeping a full stock-firmware backup. Expect weeks of
  work to reach a first screen. Calls, mobile data, camera and fingerprint
  may never work. Details are in section 7.

---

## 2. The phone

| Item | Value | Source |
|---|---|---|
| Name | Huawei Y9 2019 | [Notebookcheck][nbc-y9] |
| Model code | JKM-LX2. "JKM" is the model family; the suffix gives the variant. `-LX` codes are international variants (LX1 and LX2 both got EMUI 9). `-AL00` is the Chinese one; the JKM family is also sold in China as "Enjoy 9 Plus". | [KernelSU on Huawei list][ksu-hw] ("Enjoy 9 Plus Series, JKM"), [PiunikaWeb][piunika] (LX1/LX2) |
| Chip (SoC) | HiSilicon Kirin 710, part number **Hi6260** (not hi6250; that is the older Kirin 650/655/658/659) | [NanoReview][nano710], [WikiChip][wikichip710] |
| CPU | 4x Cortex-A73 at 2.2 GHz + 4x Cortex-A53 at 1.7 GHz, 12 nm TSMC | [WikiChip][wikichip710], [GSMArena news][gsma710] |
| GPU | Arm Mali-G51 MP4 | [Notebookcheck][nbc-y9] |
| Launch software | Android 8.1 (EMUI 8.2). Updated to EMUI 9.0 and 9.1 (Android 9). Reports about EMUI 10 for this model conflict and may differ by region. | [PiunikaWeb][piunika], [Notebookcheck][nbc-y9-a10], [Huawei Central][hwc-emui10] |
| Kernel on EMUI 9 | Linux 4.9 (community Kirin 710 kernel images are tagged 4.9.148; one source mirror is tagged 4.9.111) | [gist on Huawei partitions][hw-gist], [SourceForge kirin-710][sf710], [GitHub search](#sources) |
| Treble | Yes, A-only arm64. The owner has already booted Android 13/14 GSIs on it. | owner's report |
| Bootloader | Owner reports it is unlocked | owner's report, not checked by us |

The phone is a "launched with Android 8.1, upgraded to Android 9" device.
For Halium and Droidian, what matters is the **vendor** partition. It must be
from Android 9 (EMUI 9.x), so the phone must be on EMUI 9.1 stock vendor
before porting.

---

## 3. Question 1: can a mainline kernel run on the Kirin 710?

**Short answer: not today, and not without very large work.**

What I checked:

* **Device trees in the mainline kernel.** I listed
  `arch/arm64/boot/dts/hisilicon/` on Linus Torvalds' `master` branch
  (through the [kernel.googlesource.com mirror][ksrc-dts], 2026-12-23). It
  holds only `hi3660` (Kirin 960, HiKey 960), `hi3670` (Kirin 970, HiKey
  970), `hi6220` (Kirin 620, HiKey), `hi3798cv200` (set-top box) and `hip0x`
  (servers). **There is no `hi6260` (Kirin 710) and no `hi6250` file.**
* **Community work.** The postmarketOS wiki has a page for the older
  [Hi6250 (Kirin 650-659)][pmos-hi6250] family. According to the search
  excerpt, a close-to-mainline kernel is in development and its status is
  "Boots, no drivers". The [Huawei P Smart (figo)][pmos-figo] page reports
  mainline booting with `simpledrm` (the display set up by the bootloader,
  without a real display driver). I found **no** postmarketOS page or mainline
  effort for the Kirin 710 / Hi6260. Note: on 2026-12-23 the postmarketOS
  wiki pages redirected to another host behind a bot check, so I could only
  read search-engine excerpts of them. Re-check before relying on them.

Hardware block by block (Kirin 710 phones):

| Block | Mainline status | Notes |
|---|---|---|
| CPU cores, timers, interrupt controller | Generic Arm parts, so likely easy | Still needs a new device tree written from Huawei's downstream tree. Huawei's `dts.img` cannot be rebuilt from source ([gist][hw-gist]). |
| Clocks, power domains, PMIC, pin control | **None** for Hi6260 | The largest job. HiKey 960/970 drivers are related but not the same chip. |
| Display | **None.** The mainline HiSilicon DRM driver covers only the Kirin 620 "ADE" display engine ([driver directory][ksrc-kirin-drm]). | `simpledrm` on the bootloader-made framebuffer is the usual first step (it worked on a Kirin 659 phone). This is unverified on Kirin 710. |
| GPU (Mali-G51) | **User-space side exists.** Mesa's Panfrost lists Mali-G51 (Bifrost v7) with OpenGL ES 3.1 and Vulkan 1.3 ([Mesa docs][mesa-panfrost]). | The kernel `panfrost` driver also needs the SoC's clocks, regulators and power domains, which do not exist upstream for Hi6260. |
| Modem (Balong, built into the SoC) | **None**, and no public documentation | Calls and mobile data on mainline: not realistic. |
| Wi-Fi / Bluetooth | **None found.** The phone has Wi-Fi ac and Bluetooth 5.0 ([Notebookcheck][nbc-y9]). I could not confirm the exact chip; it is a HiSilicon part with a downstream-only driver. | Not realistic on mainline without a large driver port. |
| Touchscreen | Panel-specific controller. Exact part not confirmed. | Driver exists only in Huawei's downstream kernel. |
| eMMC storage, USB | Probably reachable (related DesignWare blocks are upstream for HiKey boards) | Assumption, not checked. |

**Estimate:** reaching "boots to a shell over USB with display via simpledrm"
is months of expert work. A phone that can be used daily (Wi-Fi, touch,
GPU, battery, suspend) is person-years of work, and the modem is probably
never. This is not a sensible first target.

---

## 4. Question 2: the Halium / libhybris route

### 4.1 How it works

Halium-based systems (Ubuntu Touch, Droidian, Sailfish-style "hybris"
systems) keep three Android pieces: the Android-style **kernel** (rebuilt
with extra options), the phone's **vendor** partition (closed-source
drivers), and a small **Android system image** that runs in a container and
starts the vendor services. A normal Linux system runs next to them.
`libhybris` lets Linux programs use Android's graphics (EGL/GLES,
hwcomposer), and services such as ofono talk to the Android radio layer.
UBports describes a port as "the Ubuntu Touch rootfs, Halium (in the boot
and system images), and the vendor blobs" ([UBports porting intro][ubp-intro]).

### 4.2 Requirements, applied to this phone

| Requirement | Source | Y9 2019 status |
|---|---|---|
| Android 9 or newer **vendor**. Since 20.04, Ubuntu Touch ports "are normally based on Halium 9.0 or later". | [UBports porting intro][ubp-intro] | OK on EMUI 9.1 (Android 9 vendor). Use **Halium 9**. |
| Droidian: "If your device is launched with Android 9 or above it is possible to port Droidian to it". The image-creation page says the generic system image works for devices released with Android 8.1 or later. | [Droidian kernel guide][dro-kernel], [Droidian image creation][dro-image] | Launched with 8.1 and runs a 9 vendor. Probably fine, but this is a grey zone: test it. |
| Kernel source that builds **and boots Android** before any Halium change ("make sure your kernel sources can be built and can boot Android") | [Droidian kernel guide][dro-kernel] | Several community copies of Kirin 710 source exist (4.3). Not built by us. |
| Kernel config: Halium's `check-kernel-config` list. Key items: `SYSVIPC`, `NAMESPACES` (UTS/IPC/USER/PID/NET), `CGROUPS` (device, freezer, memory), `DEVTMPFS(_MOUNT)`, `VT`, `FHANDLE`, `AUDIT`, `SECURITY_APPARMOR` with `DEFAULT_SECURITY="apparmor"`, `SQUASHFS`, `VETH`, `BRIDGE`, netfilter matches, and **disabled** `ANDROID_PARANOID_NETWORK`, `FW_LOADER_USER_HELPER`, `CGROUP_SCHEDTUNE`. It also sets `ANDROID_BINDER_DEVICES="binder,hwbinder,vndbinder,anbox-binder,anbox-hwbinder,anbox-vndbinder"` (the anbox-* devices are what Waydroid uses). | [halium-boot check-kernel-config][halium-check] | Huawei's stock kernel does not meet these (AppArmor, VT, namespaces are normally off on Android). This is the main porting work. |
| Droidian: kernel config fragments in a `droidian/` directory, built into a `linux-bootimage-*` package. "The kernel image already embeds the Droidian initramfs." Append `droidian.lvm.prefer` to the kernel command line. | [Droidian kernel guide][dro-kernel] | Embedding the initramfs in the kernel fits Huawei's split layout well (only the `kernel` partition has to change). This is untested on Huawei. |
| Unlocked bootloader | all guides | Owner says unlocked. Check it with `fastboot oem lock-state info`. |

Kernel 4.9 is not a problem in itself. Halium 9 ports with 4.4/4.9/4.14
kernels are common. Kernel 4.9 has no `binderfs` (added in 5.0), so Waydroid
on such ports uses the extra `anbox-*` binder devices listed above.

### 4.3 Existing ports for Kirin 710 and related Huawei phones

Searched 2026-12-23:

* **UBports device list** ([devices.ubuntu-touch.io][ubp-devices]): 111
  devices listed. **None from Huawei or Honor.** (The only "kirin" match is
  the Sony Xperia 10, whose code name happens to be "kirin".)
* **Droidian device list** ([devices.droidian.org][dro-devices]): about 25
  devices (Pixel 3a, OnePlus 3/6, Xiaomi, Sony, Volla, and others). **None
  from Huawei.**
* **postmarketOS:** Kirin 650-659 phones have experimental pages (section
  3). There is nothing for Kirin 710.
* **XDA / forums:** no Ubuntu Touch, Droidian or Sailfish port for Y9 2019,
  P smart 2019, P30 lite, Honor 8X, Mate 20 lite or Nova 3i was found. A
  2022 user reply on the UBports forum explains why Huawei is rarely ported:
  newer models "cannot be unlocked" ([UBports forum][ubp-forum-hw]; quoted
  from a search excerpt).
* **One unfinished community attempt:**
  [Exynos7880-Linux/Huawei-kirin710][gh-halium710] ("Halium tree for
  KIRIN710"). Its `Halium-11` branch has a `deviceinfo` for the **Nova 3i**
  (code name `kirin710`) using UBports' `halium-generic-adaptation-build-tools`
  and kernel source `kernel_huawei_miami` (branch `halium`), defconfig
  `merge_kirin710_defconfig`, Huawei boot-image offsets, and an
  `androidboot.selinux=permissive` command line. It has no releases, no
  status notes and 0 stars. **Whether it ever booted is unknown.** It is
  still the most useful starting reference. Note that it targets Halium 11
  while the phone's vendor is Android 9, so we would use Halium 9.
* **Kirin 710 kernel sources (community mirrors of Huawei's code):**
  * [Huawei-Dev/android_kernel_huawei_kirin710][gh-k710-huaweidev]:
    "Huawei Mate 20 Lite (Sydneym) - EMUI 9.1/10/HOS Kernel source code".
    Its Makefile says 4.9.337 (merged with later linux-stable updates).
  * [Iceows/android_kernel_huawei_kirin710-9][gh-k710-iceows]: "Huawei
    Kernel for kirin 710 GSI - permissive/enforcing version". Ships
    prebuilt `Kirin710_EMUI9.1-*.img` kernels.
  * `wutaijieing/Code_Opensource_kirin710` ("kernel_4.9.111_base_9.0.1.121"),
    several KernelSU forks, and `sankezhiyyds/android_kernel_huawei_jkm`
    (no description), all found by GitHub search.
  * KernelSU-patched Kirin 710 4.9.148 kernel images on
    [SourceForge][sf710], and the [KernelSU on Huawei][ksu-hw] guide lists
    the JKM series (EMUI 9.1) and flashes with `fastboot flash kernel`.

  Together these strongly suggest that Kirin 710 source can be built and
  booted on EMUI 9.1. **We have not built any of them, and none is confirmed
  for JKM specifically.** Kirin 710 phones share one kernel tree with
  per-board device trees inside `dts.img`, so a "kirin710" kernel is normally
  used across models. That is an assumption to confirm on the phone.
* **Huawei's official source portal** ([consumer.huawei.com/en/opensource][hw-oss]):
  the page is driven by scripts and I could not query it automatically.
  The owner should search it for "JKM" or "Y9 2019" by hand. If nothing is
  there, Huawei's portal says to email its open-source address with the
  subject "Open Source Codes Issue". Community mirrors (above) are the
  practical fallback.

### 4.4 Huawei-specific obstacles

From the community [gist on Huawei/HiSilicon partitions][hw-gist] (community
knowledge, not official), the [Magisk 23 docs, Huawei section][magisk-hw],
and TWRP guides:

* **Split boot images.** Since EMUI 8 there is no `boot` partition. Instead
  there are `kernel`, `ramdisk` (EMUI 8 and 10+), `recovery_ramdisk`,
  `erecovery_ramdisk`, `recovery_vendor` and `erecovery_vendor`. On EMUI 9
  Magisk patches `recovery_ramdisk` because the device "does NOT have boot
  ramdisk". So the Halium/Droidian initramfs must either be **built into
  the kernel image** (the Droidian way) or placed where Huawei's bootloader
  loads it. Which one works on JKM must be tested.
* **Kernel must match the EMUI version.** The bootloader rejects a
  `dts.img` from another EMUI version, and kernels do not swap across EMUI
  versions without matching blobs and device trees ([gist][hw-gist]). Use
  EMUI 9.1 source with an EMUI 9.1 vendor.
* **Device tree is not rebuildable.** "DTS.img cannot yet be reproduced from
  source", so we cannot freely change hardware descriptions.
* **Never touch these partitions:** `xloader`, `fastboot`, `dts` (a mismatch
  can hard-brick, and "only testpointing will save you"), `oeminfo` (model,
  region, IMEIs), `nvme` (serial, MACs, unlock state), `modemnvm_*` (IMEI and
  radio data). For Kirin 710 one commenter reports that testpoint reached
  only factory fastboot and "testpoint might not save you".
* **Bootloader unlock.** Huawei stopped giving unlock codes in 2018
  ([XDA][xda-hw-unlock]).
  PotatoNV lists Kirin 710/710A/710F as "100% incompatible"
  ([PotatoNV][potatonv]). A Kirin 710 bootrom exploit tested on the Honor 8X
  exists ([map220v/kirin710_bootrom_exploit][gh-bootrom]), but it requires
  erasing `xloader` or a testpoint. **We will not use or recommend it.** The
  owner's phone is reported to be unlocked already, so this is not needed.
* **Logs.** Only `pstore` keeps kernel logs across reboots on these phones
  ("Last_kmsg doesn't exist"); `/proc/balong/log` has bootloader logs
  ([gist][hw-gist]).
* **Encryption and TWRP.** Community TWRP builds for EMUI 9 often cannot
  decrypt data ([TWRP / recovery_ramdisk guides](#sources)). Plan to format
  `userdata`, which erases everything on the phone.
* **FRP / accounts.** I did not find a Huawei-specific FRP source. As a
  general precaution, the owner should know the Google and Huawei account
  passwords on the phone before restoring stock, because a factory reset can
  ask for them.

---

## 5. Question 3: a GSI-style Linux system on Treble phones

**It exists in general, but there is no report of it working on any Kirin
phone.**

* **UBports "Halium GSI".** UBports ships a generic arm64 Halium system image
  ("Halium GSI"). Porters build only a Halium kernel and install it "together
  with the Ubuntu Touch rootfs" ([UBports porting intro][ubp-intro],
  [build and boot][ubp-build]). Their `halium-generic-adaptation-build-tools`
  ([GitLab][ubp-hgabt]) has branches `halium-10`, `halium-11` and `main`, plus
  a `gsi-port-ci.yml` CI template, which is a good model for our own CI.
* **Community Ubuntu Touch GSI on XDA** ([thread][xda-utgsi], read through
  search excerpts only; the page returned 403 to us). It says the GSI is
  generic, that the only boot requirement is a Halium-patched kernel, and
  that it needs an Android 9 vendor (8.x experimental).
* **Droidian:** "on GSI-capable devices often only kernel changes are
  necessary" ([Droidian kernel guide][dro-kernel]).

So the GSI idea works for the **system image**, but **every phone still needs
its own Halium-ready kernel.** A plain Android GSI (like the Android 13/14
GSIs the owner already runs) only changes `system`. Linux userland needs
kernel features that stock Android kernels lack. The good news: since our
Android GSIs already boot on this phone, its Treble vendor interface works,
which is what the Halium GSI relies on.

### What "Altura OS Mobile" would need

```
  Altura OS Mobile shell (Experience UI glass, phone layout)
  Wayland compositor with a hwcomposer backend (phoc as used by Droidian)
  Debian trixie arm64 userland + Droidian adaptation packages
  libhybris (EGL/GLES via Android gralloc/hwcomposer), ofono, pulseaudio-droid
  Halium container (LXC) running the Halium GSI system image -> vendor HALs
  Halium-ready Kirin 710 kernel 4.9 (built by us, initramfs inside)
  Huawei EMUI 9.1 vendor + odm partitions (unchanged)
```

* **Graphics:** on Halium phones the GPU is driven by the closed Android
  Mali driver through libhybris, and output goes through Android's
  hwcomposer. A Phosh-style stack (phoc compositor with a hwcomposer
  backend, as Droidian does) is the most proven Debian-based option. Our
  desktop compositor (labwc) has no hwcomposer backend, so the desktop shell
  cannot be reused unchanged. Plan: first ship Droidian's phoc/phosh with
  Altura OS branding and the glass theme. Later, build an `altura-shell`
  phone mode that runs on the same compositor.
* **Android apps:** Waydroid on Halium kernels uses the extra `anbox-*`
  binder devices. It downloads its LineageOS-based images on first use. It is
  a container for Android apps; Altura OS Mobile itself is not Android.
* **Windows apps on a phone:** Wine on arm64 runs arm64 Windows programs. Most
  Windows programs are x86, which would need an x86 emulator layer under
  Wine. On a Kirin 710 that would be slow and is not a goal for a first
  release. We should not advertise Windows app support on phones.
* **Base:** Droidian is Debian-based, which matches our Debian trixie
  desktop base. Version alignment (trixie vs. Droidian's current base) must
  be checked when we start.

---

## 6. Question 4: "all phones", honestly

There is no PC-style "one ISO for everything" on phones. The realistic
tiers:

| Tier | Which phones | How Altura OS would run | Per-phone effort (rough) |
|---|---|---|---|
| A. Mainline phones | Phones with good upstream kernel support (for example several Qualcomm-based phones and Linux-first phones, as tracked by postmarketOS's main/community device categories) | One generic arm64 kernel + per-phone device tree + firmware files + per-phone boot packaging. Mesa GPU drivers, no Android parts. | Low once the platform works (days), but only a small number of phones qualify |
| B. Halium phones | Android 9+ vendor, kernel source available, **unlocked bootloader** (this includes the owner's Huawei) | Per-phone Halium kernel + generic Halium GSI + generic Altura rootfs + small adaptation package | Days to weeks for a good kernel source; months or never for hard ones (Huawei is a hard one) |
| C. Treble-only phones | Phones that boot Android GSIs but have no usable kernel source | Not possible as a Linux system. Only Android GSIs (which this project already builds) | n/a |
| D. Locked phones | Most Huawei phones after 2018, many carrier phones, all iPhones | Not possible. We will not use exploits or spoofing. | n/a |

Rough project-level effort:

* Shared base (arm64 rootfs, adaptation framework, phone shell, CI):
  about 2-4 months for one experienced developer.
* Each additional Halium phone: 1-6 weeks for first UI, more for calls, data,
  camera and power.
* Each mainline phone: depends on upstream status; usually small if already
  supported, very large if not.

---

## 7. Question 5: recommended next steps for the owner's Huawei phone

### 7.1 Before anything: backups and facts (needs the phone, no risk)

1. Write down the exact build number (Settings > About phone) and model
   (JKM-LX2). Do not share the IMEI or serial number publicly.
2. Confirm the unlock state: `fastboot oem lock-state info`.
3. Get the **full stock firmware for this exact model, region and build**.
   Extract `KERNEL.img`, `RAMDISK.img` (if present), `RECOVERY_RAMDIS.img`,
   `SYSTEM.img`, `VENDOR.img`, `ODM.img` from `UPDATE.APP` with an
   UPDATE.APP extractor ([Magisk 23 docs][magisk-hw] describe this). Keep
   copies off the phone.
4. Keep the images used for the current working Android 13/14 GSI setup.
5. Make sure the phone is on stock **EMUI 9.1 vendor/odm** (the base the
   GSIs already use).

### 7.2 Build phase in GitHub Actions (no phone needed)

These can all be done in CI on standard x86_64 runners:

* Fetch a Kirin 710 EMUI 9.1 kernel source (official Huawei release if
  found, otherwise a pinned community mirror commit with a recorded hash).
* Build it unchanged first (arm64 cross toolchain; Droidian notes clang for
  newer kernels and GCC 4.9 for legacy ones), so we know the build is sane.
* Build a second variant with Halium/Droidian config fragments. Run
  Halium's `check-kernel-config` in CI and fail the job on missing options.
  Embed the initramfs.
* Build an arm64 Debian trixie root filesystem with mmdebstrap (using
  qemu-user-static), plus Droidian adaptation packages and Altura OS
  branding. Package it as a `userdata` image or a flashable archive.
* Publish everything as CI artifacts with SHA-256 sums, a list of exactly
  which partitions each file is for, and a big "untested" note.

What CI **cannot** do: boot the phone, test hardware, or collect logs.
No emulator reproduces Kirin 710 hardware with Huawei's vendor drivers.

### 7.3 Phone test phase (needs the phone; owner decides)

Flash **only** `kernel`, `system`, `userdata` (and optionally
`recovery_ramdisk` for a recovery). **Never** flash or erase `xloader`,
`fastboot`, `dts`, `oeminfo`, `nvme`, `modemnvm_*`.

1. **Step 1, toolchain check (low risk).** Flash the *unchanged* self-built
   kernel to `kernel` and boot the current Android GSI. If Android boots,
   our kernel build is correct. Undo: `fastboot flash kernel KERNEL.img`
   (stock).
2. **Step 2, Halium kernel + Android (low to medium risk).** Flash the
   Halium-config kernel and check that Android still boots or at least
   reaches `adb`. Collect `pstore` logs.
3. **Step 3, Linux boot (medium risk, wipes data).** Flash the Halium GSI
   to `system` and the Altura rootfs to `userdata`. Expected first
   milestones: USB networking from the initramfs (Halium images usually
   offer telnet/ssh over USB for debugging), then systemd, then display
   through hwcomposer, then touch, then Wi-Fi. Return logs from `pstore`,
   `journalctl` and `dmesg`.
4. Report results honestly per component (works / partly / not working /
   not tested).

### 7.4 Risks and how to restore

* **Brick risk:** low for flashing only `kernel`/`system`/`userdata` while
  fastboot still works. High if any bootloader, device-tree or
  identity partition is touched; we will never do that.
* **Restore paths, easiest first:**
  1. `fastboot flash` the saved stock `kernel`, `system`, `vendor`, `odm`
     (and `recovery_ramdisk`) images, then factory reset from stock recovery.
  2. **eRecovery** (USB plugged in, hold Volume Up + Power): downloads
     firmware over Wi-Fi from Huawei. This only works if Huawei's servers
     still offer firmware for this model and region, so it may fail for a
     2019 phone.
  3. **SD-card "dload" update** (an `UPDATE.APP` in a `dload` folder on a
     microSD card, then a forced update), if the phone has a card slot.
     Guides for older Huawei models describe it ([Honor club tutorial][honor-dload]);
     the key combination differs by model.
  4. Testpoint / factory mode: last resort. For Kirin 710 one community
     report says it may not help ([gist][hw-gist]).
* **Data loss:** step 3 wipes `userdata`. Back up photos and files first.
* **Features that may never work in a Halium port of this phone:** voice
  calls and mobile data (Huawei's radio stack and IMS are proprietary),
  camera, fingerprint, GPS, battery-efficient suspend. Wi-Fi, display,
  touch, sound and GPU acceleration usually come first on Halium ports, but
  that is not guaranteed here.

### 7.5 Recommendation

1. **Now:** add a separate build-only "Altura OS Mobile (kirin710,
   experimental)" pipeline (kernel + Halium checks + arm64 rootfs). Mark
   all outputs untested. Do not merge it into the desktop 1.0 release.
2. **Next, with the owner's consent and the phone at hand:** run steps 1
   and 2 of 7.3. They are low risk and quickly tell us whether the kernel
   path works at all.
3. **Only if step 2 succeeds:** step 3 and an Altura OS Mobile shell on
   phoc. If the Huawei boot chain blocks the Halium initramfs, stop and
   tell the owner. The fallback is to keep improving the Android GSI
   experience on this phone and target Altura OS Mobile at a Tier A or a
   well-supported Tier B phone instead.

---

## Sources

All accessed 2026-12-23.

* Notebookcheck, Huawei Y9 2019 specs: <https://www.notebookcheck.net/Huawei-Y9-2019.415375.0.html>
* Notebookcheck, Y9 2019 and Android 10: <https://www.notebookcheck.net/Huawei-Y9-2019-owners-up-in-arms-after-Android-10-snub.451343.0.html>
* Huawei Central, EMUI 10 and Y9 2019: <https://www.huaweicentral.com/emui-10-rollout-chances-for-huawei-y9-2019-starts-fading-june-2020/amp/>
* PiunikaWeb, Y9 2019 EMUI 9 rollout: <https://piunikaweb.com/blog/huawei-y9-2019-emui-9-android-pie-update-rolls-out>
* NanoReview, Kirin 710 (Hi6260): <https://nanoreview.net/ru/soc/hisilicon-kirin-710>
* WikiChip, Kirin 710: <https://en.wikichip.org/wiki/Kirin_710>
* GSMArena, Kirin 710 announcement: <https://www.gsmarena.com/huawei_announces_the_kirin_710_midrange_soc_based_on_the_12nm_node-news-32292.php>
* Mainline HiSilicon device trees (mirror of torvalds/linux master): <https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/heads/master/arch/arm64/boot/dts/hisilicon/>
* Mainline HiSilicon Kirin DRM driver: <https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/heads/master/drivers/gpu/drm/hisilicon/kirin/>
* Mesa Panfrost supported GPUs: <https://docs.mesa3d.org/drivers/panfrost.html>
* postmarketOS wiki, Hi6250 (search excerpt only): <https://wiki.postmarketos.org/wiki/HiSilicon_Kirin_650/655/658/659_(Hi6250)>
* postmarketOS wiki, Huawei P Smart (figo) (search excerpt only): <https://wiki.postmarketos.org/wiki/Huawei_P_Smart_(huawei-figo)>
* UBports porting introduction: <https://docs.ubports.com/en/latest/porting/introduction/Intro.html>
* UBports building and booting: <https://docs.ubports.com/en/latest/porting/build_and_boot/index.html>
* UBports device list: <https://devices.ubuntu-touch.io/>
* UBports halium-generic-adaptation-build-tools: <https://gitlab.com/ubports/porting/community-ports/halium-generic-adaptation-build-tools>
* UBports forum, Honor P20 Pro thread (2022 user comment on Huawei porting): <https://forums.ubports.com/topic/7921/honor-p20-pro-256gb-8gb/2>
* XDA, Huawei stops bootloader unlocking: <https://www.xda-developers.com/xda-huawei-decision-stop-bootloader-unlocking/>
* Halium `check-kernel-config` (halium-9.0 branch): <https://raw.githubusercontent.com/Halium/halium-boot/halium-9.0/check-kernel-config>
* Droidian kernel compilation guide: <https://github.com/droidian/porting-guide/blob/master/kernel-compilation.md>
* Droidian image creation: <https://docs.droidian.org/porting-guide/image-creation/>
* Droidian device list: <https://devices.droidian.org/>
* XDA, Ubuntu Touch GSI thread (search excerpt only): <https://forum.xda-developers.com/t/gsi-arm64-a-ab-ubuntu-touch-ubports.4211859/>
* Kirin 710 Halium tree (Nova 3i): <https://github.com/Exynos7880-Linux/Huawei-kirin710>
* Kirin 710 kernel source (Mate 20 lite, EMUI 9.1/10): <https://github.com/Huawei-Dev/android_kernel_huawei_kirin710>
* Kirin 710 GSI kernel: <https://github.com/Iceows/android_kernel_huawei_kirin710-9>
* Kirin 710 KernelSU kernel images: <https://sourceforge.net/projects/kirin-710/files/KernelSU/>
* KernelSU on Huawei, device list and flashing: <https://xixiaobei-bei.github.io/KernelSU_on_Huawei/en/guide/how-to-use.html>
* Huawei/HiSilicon partitions gist (community notes): <https://gist.github.com/A2L5E0X1/1e6564ab4479a13e7e5362c7c9ddca5f>
* Magisk v23.0 install docs, Huawei section: <https://github.com/topjohnwu/Magisk/blob/v23.0/docs/install.md>
* TWRP on EMUI 9/10 `recovery_ramdisk` (XDA): <https://forum.xda-developers.com/t/recovery_ramdisk-emui-10-with-access-to-erecovery-with-twrp-installed-on-it.4357127/>
* PotatoNV (supported and incompatible Kirin chips): <https://github.com/mashed-potatoes/PotatoNV>
* Kirin 710 bootrom exploit (listed only as a risk; not recommended): <https://github.com/map220v/kirin710_bootrom_exploit>
* Huawei Open Source Release Center: <https://consumer.huawei.com/en/opensource>
* Honor club, dload tutorial: <https://www.honor.com/uk/club/topicdetail/tutorial-dload-%C2%A0install%C2%A0stock%C2%A0rom%C2%A0or%C2%A0ota%C2%A0updates%C2%A0using%C2%A0dload/topicid-16547/>
* GitHub repository search for "kirin710" / "hi6260" / "kernel huawei jkm" (run 2026-12-23 with the GitHub search API).

[nbc-y9]: https://www.notebookcheck.net/Huawei-Y9-2019.415375.0.html
[nbc-y9-a10]: https://www.notebookcheck.net/Huawei-Y9-2019-owners-up-in-arms-after-Android-10-snub.451343.0.html
[hwc-emui10]: https://www.huaweicentral.com/emui-10-rollout-chances-for-huawei-y9-2019-starts-fading-june-2020/amp/
[piunika]: https://piunikaweb.com/blog/huawei-y9-2019-emui-9-android-pie-update-rolls-out
[nano710]: https://nanoreview.net/ru/soc/hisilicon-kirin-710
[wikichip710]: https://en.wikichip.org/wiki/Kirin_710
[gsma710]: https://www.gsmarena.com/huawei_announces_the_kirin_710_midrange_soc_based_on_the_12nm_node-news-32292.php
[ksrc-dts]: https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/heads/master/arch/arm64/boot/dts/hisilicon/
[ksrc-kirin-drm]: https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/heads/master/drivers/gpu/drm/hisilicon/kirin/
[mesa-panfrost]: https://docs.mesa3d.org/drivers/panfrost.html
[pmos-hi6250]: https://wiki.postmarketos.org/wiki/HiSilicon_Kirin_650/655/658/659_(Hi6250)
[pmos-figo]: https://wiki.postmarketos.org/wiki/Huawei_P_Smart_(huawei-figo)
[ubp-intro]: https://docs.ubports.com/en/latest/porting/introduction/Intro.html
[ubp-build]: https://docs.ubports.com/en/latest/porting/build_and_boot/index.html
[ubp-devices]: https://devices.ubuntu-touch.io/
[ubp-hgabt]: https://gitlab.com/ubports/porting/community-ports/halium-generic-adaptation-build-tools
[ubp-forum-hw]: https://forums.ubports.com/topic/7921/honor-p20-pro-256gb-8gb/2
[xda-hw-unlock]: https://www.xda-developers.com/xda-huawei-decision-stop-bootloader-unlocking/
[halium-check]: https://raw.githubusercontent.com/Halium/halium-boot/halium-9.0/check-kernel-config
[dro-kernel]: https://github.com/droidian/porting-guide/blob/master/kernel-compilation.md
[dro-image]: https://docs.droidian.org/porting-guide/image-creation/
[dro-devices]: https://devices.droidian.org/
[xda-utgsi]: https://forum.xda-developers.com/t/gsi-arm64-a-ab-ubuntu-touch-ubports.4211859/
[gh-halium710]: https://github.com/Exynos7880-Linux/Huawei-kirin710
[gh-k710-huaweidev]: https://github.com/Huawei-Dev/android_kernel_huawei_kirin710
[gh-k710-iceows]: https://github.com/Iceows/android_kernel_huawei_kirin710-9
[sf710]: https://sourceforge.net/projects/kirin-710/files/KernelSU/
[ksu-hw]: https://xixiaobei-bei.github.io/KernelSU_on_Huawei/en/guide/how-to-use.html
[hw-gist]: https://gist.github.com/A2L5E0X1/1e6564ab4479a13e7e5362c7c9ddca5f
[magisk-hw]: https://github.com/topjohnwu/Magisk/blob/v23.0/docs/install.md
[potatonv]: https://github.com/mashed-potatoes/PotatoNV
[gh-bootrom]: https://github.com/map220v/kirin710_bootrom_exploit
[hw-oss]: https://consumer.huawei.com/en/opensource
[honor-dload]: https://www.honor.com/uk/club/topicdetail/tutorial-dload-%C2%A0install%C2%A0stock%C2%A0rom%C2%A0or%C2%A0ota%C2%A0updates%C2%A0using%C2%A0dload/topicid-16547/
