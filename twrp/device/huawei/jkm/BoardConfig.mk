#
# Copyright (C) 2022 Team Win Recovery Project
# Copyright (C) 2026 Iceows (Raphael Mounier) - Kirin 710 EMUI 9.1 recovery tree (potter)
# Copyright (C) 2026 Experience UI project - JKM (Huawei Y9 2019) adaptation
#
# SPDX-License-Identifier: Apache-2.0
#
# Adapted from Iceows/shrp_android_device_huawei_potter (branch android-11, commit
# 9731b8e51df3b1ec9f2f55fe991063e9fe718397) and Iceows/android_device_huawei_twrp-common
# (branch android-11, commit 1d2887750c38f018ff6071f4dd09c918eebfbe2f, BoardConfigCommon.mk
# merged in below). Changes for JKM: device name, vanilla TWRP (SHRP_* removed), no FBE
# decryption (no Huawei TEE/keymaster blobs), no LZMA (the image is gzip like stock).
#

DEVICE_PATH := device/huawei/jkm
ALLOW_MISSING_DEPENDENCIES := true

# ---- from twrp-common BoardConfigCommon.mk ----
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_ABI2 :=
TARGET_CPU_VARIANT := generic
TARGET_CPU_SMP := true

TARGET_2ND_ARCH := arm
TARGET_2ND_ARCH_VARIANT := armv7-a-neon
TARGET_2ND_CPU_ABI := armeabi-v7a
TARGET_2ND_CPU_ABI2 := armeabi
TARGET_2ND_CPU_VARIANT := generic

BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true
# ------------------------------------------------

# Assert (Y9 2019 / Enjoy 9 Plus share one firmware for LX1/LX2/LX3)
TARGET_OTA_ASSERT_DEVICE := jkm,JKM-LX1,JKM-LX2,JKM-LX3,Jackman,kirin710

# All 64 bits
TARGET_IS_64_BIT := true
TARGET_USES_64_BIT_BINDER := true
TARGET_SUPPORTS_64_BIT_APPS := true

# Bootloader
TARGET_BOOTLOADER_BOARD_NAME := kirin710
TARGET_NO_BOOTLOADER := true

# Platform
TARGET_BOARD_PLATFORM := kirin710
TARGET_BOARD_PLATFORM_GPU := kirin
BUILD_BROKEN_DUP_RULES := true

# Kernel: ramdisk-only image for the recovery_ramdisk partition. The bootloader pairs it with
# the stock kernel from the separate "kernel" partition, so no kernel is built or shipped.
# Header layout taken from the stock JKM RECOVERY_RAMDISK (base 0x10000000, page 2048).
BOARD_KERNEL_BASE := 0x10000000
BOARD_KERNEL_PAGESIZE := 2048
BOARD_KERNEL_IMAGE_NAME := dummykernel
BOARD_CUSTOM_BOOTIMG_MK := $(DEVICE_PATH)/custombootimg.mk
BOARD_MKBOOTIMG_ARGS := --kernel_offset 0x8000 --ramdisk_offset 0x01000000 --tags_offset 0x0100

# Partitions (sizes from the JKM GPT in the 9.1.0.373 firmware)
BOARD_BOOTIMAGE_PARTITION_SIZE := 25165824
BOARD_CACHEIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_CACHEIMAGE_PARTITION_SIZE := 109051904
BOARD_FLASH_BLOCK_SIZE := 4096
BOARD_RECOVERYIMAGE_PARTITION_SIZE := 33554432
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs

BOARD_ROOT_EXTRA_FOLDERS := d hw_odm splash2 sec_storage modem_fw

# File systems
TARGET_EXFAT_DRIVER := exfat
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
TARGET_USERIMAGES_USE_EROFS := true
TARGET_USES_MKE2FS := true

# Workaround for copying vendor files into the recovery ramdisk
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := ext4
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4

# Recovery
BOARD_HAS_LARGE_FILESYSTEM := true
BOARD_HAS_NO_SELECT_BUTTON := true
TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/recovery/root/system/etc/recovery.fstab
TARGET_RECOVERY_DEVICE_DIRS += $(DEVICE_PATH)
TARGET_RECOVERY_PIXEL_FORMAT := BGRA_8888
RECOVERY_SDCARD_ON_DATA := true

# Treble
PRODUCT_FULL_TREBLE_OVERRIDE := true

# Crypto: deliberately OFF. EMUI 9.1 file-based encryption needs Huawei's TEE keymaster
# blobs in the ramdisk; this build ships none, so it cannot decrypt /data.
# (TW_INCLUDE_CRYPTO is left unset on purpose: TWRP tests it both for "true" and non-empty.)

# TWRP
# Harmony Recovery is this TWRP build re-skinned and re-branded (OrangeFox-style fork: a
# full TWRP underneath, same engine). The on-device version string reads "Harmony-unofficial";
# the released artifact file names stay ExperienceTWRP-* (OTA/release continuity, see CLAUDE.md
# "do not rename"). Display text only.
TW_THEME := portrait_hdpi
TW_DEVICE_VERSION := Harmony-unofficial
# OpenRecoveryScript is native TWRP and stays ON: TWRP reads /cache/recovery/openrecoveryscript
# and the boot-time /cache/recovery/command here. No TW_NO_* / disable flag is set for it, so the
# ORS + command queue the internet-recovery and OTA flows rely on is available by default.
TW_EXCLUDE_DEFAULT_USB_INIT := true
TW_EXTRA_LANGUAGES := true
TW_INCLUDE_NTFS_3G := true
TW_USE_TOOLBOX := true
TW_BRIGHTNESS_PATH := /sys/class/leds/lcd_backlight0/brightness
TW_MAX_BRIGHTNESS := 2048
TW_DEFAULT_BRIGHTNESS := 1200
TW_CUSTOM_BATTERY_PATH := /sys/class/power_supply/Battery
TW_NO_HAPTICS := true
TW_NO_SCREEN_BLANK := true
TW_INCLUDE_RESETPROP := true
TW_INTERNAL_STORAGE_PATH := "/data/media/0"
TW_INTERNAL_STORAGE_MOUNT_POINT := "data"
TW_EXTERNAL_STORAGE_PATH := "/external_sd"
TW_EXTERNAL_STORAGE_MOUNT_POINT := "external_sd"
TARGET_USE_CUSTOM_LUN_FILE_PATH := "/config/usb_gadget/g1/functions/mass_storage.gs6/lun.%d/file"
TWRP_INCLUDE_LOGCAT := true
TARGET_USES_LOGD := true
BOARD_SUPPRESS_SECURE_ERASE := true

# AVB (the image itself carries no footer: custombootimg.mk writes header + ramdisk only)
BOARD_AVB_ENABLE := true
BOARD_AVB_RECOVERY_ROLLBACK_INDEX := $(PLATFORM_SECURITY_PATCH_TIMESTAMP)
BOARD_AVB_RECOVERY_ALGORITHM := SHA256_RSA4096
BOARD_AVB_RECOVERY_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_RECOVERY_ROLLBACK_INDEX_LOCATION := 2
BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS += --set_hashtree_disabled_flag --flags 2

# Kept from the potter tree (prevents anti-rollback complaints)
PLATFORM_SECURITY_PATCH := 2099-12-31
VENDOR_SECURITY_PATCH := 2099-12-31
PLATFORM_VERSION := 16.1.0

# SELinux
SELINUX_IGNORE_NEVERALLOWS := true
BOARD_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy
