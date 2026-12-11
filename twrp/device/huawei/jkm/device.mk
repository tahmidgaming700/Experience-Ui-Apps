#
# Copyright 2019 The Android Open Source Project
# Copyright 2026 Iceows (Raphael Mounier) - kirin.mk from android_device_huawei_twrp-common
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# JKM (Huawei Y9 2019) adaptation of the potter device.mk + twrp-common kirin.mk.
# Removed for this build: EMUI9 FBE decryption (Huawei TEE/keymaster/gatekeeper blobs and the
# keymaster relink list). The only Huawei binary in the ramdisk is libc_secshared.so, which the
# CI copies unmodified from the official JKM firmware (see scripts/twrp/jkm_stock.py); it is
# needed by the stock touch daemon (aptouch_daemon) that the phone's own recovery_vendor
# partition provides.

LOCAL_PATH := device/huawei/jkm

TARGET_USES_HUAWEI_KIRIN_COMMON_TREE := true

# Inherit AOSP product makefiles
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)

# Kernel: empty placeholder, the image is ramdisk-only
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/dummykernel:kernel

# Open-source stand-ins for Huawei's logging libraries (needed by the stock libthp/libimonitor)
PRODUCT_PACKAGES += \
    libhwlog.recovery \
    libimonitor.recovery \
    libxcollie.recovery

# Blacklist
PRODUCT_SYSTEM_PROPERTY_BLACKLIST += \
    ro.bootimage.build.date.utc \
    ro.build.date.utc

# Usb
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += \
    persist.sys.usb.config=manufacture,adb,mtp \
    ro.sys.usb.storage.type=mtp,adb \
    sys.usb.configfs=1 \
    sys.usb.controller=ff100000.dwc3 \
    ro.secure=0 \
    ro.adb.secure=0 \
    ro.allow.mock.location=0 \
    service.adb.root=1 \
    ro.debuggable=1
