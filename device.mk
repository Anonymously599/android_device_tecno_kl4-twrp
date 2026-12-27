LOCAL_PATH := device/tecno/KL4

AB_OTA_POSTINSTALL_CONFIG += \
    RUN_POSTINSTALL_system=true \
    POSTINSTALL_PATH_system=system/bin/otapreopt_script \
    FILESYSTEM_TYPE_system=erofs \
    POSTINSTALL_OPTIONAL_system=true

# Health HAL
PRODUCT_PACKAGES += \
    android.hardware.health@2.0-impl \
    android.hardware.health@2.1-impl \
    android.hardware.health@2.1-service

# Boot control HAL (built deps + prebuilt Unisoc service)
PRODUCT_PACKAGES += \
    android.hardware.boot@1.2-service \
    android.hardware.boot@1.2-impl \
    android.hardware.boot@1.2-impl.recovery \
    bootctrl.recovery \
    bootctrl.ums9230

# Gatekeeper runtime dep
PRODUCT_PACKAGES += \
    libgatekeeper

ENABLE_VIRTUAL_AB := true
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota/launch_with_vendor_ramdisk.mk)

PRODUCT_PACKAGES_DEBUG += \
    update_engine_client

PRODUCT_PACKAGES += \
    otapreopt_script \
    cppreopts.sh \
    update_engine \
    update_verifier \
    update_engine_sideload

PRODUCT_USE_DYNAMIC_PARTITIONS := true

PRODUCT_PACKAGES += \
    mkfs.erofs.recovery \
    dump.erofs.recovery \
    fsck.erofs.recovery

PRODUCT_TARGET_VNDK_VERSION := 32
PRODUCT_SHIPPING_API_LEVEL := 32

PRODUCT_PACKAGES += \
    android.hardware.fastboot@1.0-impl-mock \
    fastbootd

# Helpers
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/recovery/root/system/bin/create_splloader_dual_slot_byname_path.sh:recovery/root/system/bin/create_splloader_dual_slot_byname_path.sh \
    $(LOCAL_PATH)/recovery/root/system/bin/usb_udc_watch.sh:recovery/root/system/bin/usb_udc_watch.sh

# Prebuilt crypto/boot HALs, vendor libs, firmware, modules, VINTF manifests
PRODUCT_COPY_FILES += \
    $(call find-copy-subdir-files,*,$(LOCAL_PATH)/recovery/root/vendor,recovery/root/vendor) \
    $(call find-copy-subdir-files,*,$(LOCAL_PATH)/recovery/root/system/etc/vintf,recovery/root/system/etc/vintf) \
    $(call find-copy-subdir-files,*,$(LOCAL_PATH)/recovery/root/lib/modules,recovery/root/lib/modules)

# Ensure theme resources exist inside vendor_boot
PRODUCT_COPY_FILES += \
    $(call find-copy-subdir-files,*,bootable/recovery/gui/theme/common/fonts,recovery/root/twres/fonts) \
    $(call find-copy-subdir-files,*,bootable/recovery/gui/theme/common/languages,recovery/root/twres/languages) \
    bootable/recovery/gui/theme/common/portrait.xml:recovery/root/twres/portrait.xml \
    $(call find-copy-subdir-files,*,bootable/recovery/gui/theme/portrait_hdpi,recovery/root/twres)
