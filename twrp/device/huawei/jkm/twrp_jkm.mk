#
# Copyright 2012 The Android Open Source Project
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
# (from Iceows/shrp_android_device_huawei_potter twrp_potter.mk, adapted to jkm)

# Inherit from the jkm device
$(call inherit-product, device/huawei/jkm/device.mk)

# Inherit from our custom product configuration
$(call inherit-product, vendor/twrp/config/common.mk)

PRODUCT_RELEASE_NAME := jkm
DEVICE_PATH := device/huawei/jkm

PRODUCT_DEVICE := jkm
PRODUCT_NAME := twrp_jkm
PRODUCT_BRAND := HUAWEI
PRODUCT_MODEL := Y9 2019 (JKM)
PRODUCT_MANUFACTURER := HUAWEI
