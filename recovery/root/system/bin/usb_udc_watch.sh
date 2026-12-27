#!/system/bin/sh
UDC=""
for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    for d in /sys/class/udc/*; do
        if [ -e "$d" ]; then
            UDC=$(basename "$d")
            break
        fi
    done
    [ -n "$UDC" ] && break
    sleep 1
done

[ -z "$UDC" ] && exit 0
setprop sys.usb.controller "$UDC"
setprop sys.usb.configfs 1

# Keep watching briefly to ensure gadget binds to the detected UDC
for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    sleep 1
    CUR=$(cat /config/usb_gadget/g1/UDC 2>/dev/null)
    if [ -n "$CUR" ] && [ "$CUR" != "none" ]; then
        exit 0
    fi
    CFG=$(getprop sys.usb.config)
    case "$CFG" in
        *mtp*) continue ;;
        *fastboot*)
            if [ "$(getprop sys.usb.ffs.ready)" = "1" ]; then
                echo "0x18d1" > /config/usb_gadget/g1/idVendor 2>/dev/null
                echo "0x4ee0" > /config/usb_gadget/g1/idProduct 2>/dev/null
                echo "fastboot" > /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration 2>/dev/null
                rm -f /config/usb_gadget/g1/configs/b.1/f1 /config/usb_gadget/g1/configs/b.1/f2 2>/dev/null
                ln -s /config/usb_gadget/g1/functions/ffs.fastboot /config/usb_gadget/g1/configs/b.1/f1 2>/dev/null
                echo "$UDC" > /config/usb_gadget/g1/UDC 2>/dev/null
                setprop sys.usb.state fastboot
                exit 0
            fi
            ;;
        *)
            if [ "$(getprop init.svc.adbd)" != "running" ]; then
                start adbd
            fi
            if [ "$(getprop sys.usb.ffs.ready)" = "1" ]; then
                echo "0x18d1" > /config/usb_gadget/g1/idVendor 2>/dev/null
                echo "0xd001" > /config/usb_gadget/g1/idProduct 2>/dev/null
                echo "adb" > /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration 2>/dev/null
                rm -f /config/usb_gadget/g1/configs/b.1/f1 /config/usb_gadget/g1/configs/b.1/f2 2>/dev/null
                ln -s /config/usb_gadget/g1/functions/ffs.adb /config/usb_gadget/g1/configs/b.1/f1 2>/dev/null
                echo "$UDC" > /config/usb_gadget/g1/UDC 2>/dev/null
                setprop sys.usb.state adb
                exit 0
            fi
            ;;
    esac
done
