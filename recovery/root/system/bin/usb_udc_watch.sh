#!/system/bin/sh
for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    for d in /sys/class/udc/*; do
        if [ -e "$d" ]; then
            UDC=$(basename "$d")
            setprop sys.usb.controller "$UDC"
            exit 0
        fi
    done
    sleep 1
done
