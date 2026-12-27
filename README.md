# TWRP device tree for Tecno Spark Go 1 (KL4)

## Build it yourself?

```shell
mkdir twrp && cd twrp
repo init -u https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git -b twrp-12.1
repo sync
git clone --depth=1 https://github.com/KSN2redawew/android_device_tecno_kl4-twrp device/tecno/KL4
```

Apply patches (if needed):
- `git -C bootable/recovery apply ../../device/tecno/KL4/patch/graphics_drm.patch`
- `git -C bootable/recovery apply ../../device/tecno/KL4/patch/events_vibrator.patch`

```shell
source build/envsetup.sh
lunch twrp_KL4-eng
m vendorbootimage
```

If there is no error, vendor_boot.img will be found in `out/target/product/KL4/vendor_boot.img`

## Features

Works:

- [X] ADB
- [X] Display
- [X] Decryption
- [X] Fastbootd
- [X] Flashing
- [X] MTP
- [X] Sideload
- [X] Vibration
- [IDK] USB OTG
- [X] Touchscreen

## To use it:

```shell
fastboot flash vendor_boot_a vendor_boot.img
```
