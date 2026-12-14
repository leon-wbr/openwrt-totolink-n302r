#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# /init of the U3b QEMU test's initramfs (malta, Debian 4.19 4kc-malta): mtdram stands in for the kernel partition
# (flash 0x60000-0x17ffff of the image under test), then either a kill test here or the image's real /init.
export PATH=/sbin:/usr/sbin:/bin:/usr/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
M=/lib/modules/test
insmod $M/mtd.ko && insmod $M/mtdram.ko total_size=1152 erase_size=$ERASE
cat /proc/mtd
insmod $M/mii.ko && insmod $M/pcnet32.ko
cat /flash-kernel.bin >/dev/mtd0
echo "ORIG $(dd if=/dev/mtd0 bs=4096 count=280 2>/dev/null | md5sum) $(dd if=/dev/mtd0 bs=1024 count=$ERASE 2>/dev/null | md5sum)"
left() { echo "non-0xff bytes in the first erase block: $(dd if=/dev/mtd0 bs=1024 count=$ERASE 2>/dev/null | tr -d '\377' | wc -c)"; }
case "$TEST" in
kill-arm)
	PARA_TEST_KILL_AFTER_ERASE=1 para arm /dev/mtd0; echo "arm rc=$?"
	para status /dev/mtd0; echo "status rc=$?"; left
	para disarm /dev/mtd0; echo "disarm after kill rc=$?"
	poweroff -f ;;
kill-disarm)
	para arm /dev/mtd0; echo "arm rc=$?"
	PARA_TEST_KILL_AFTER_ERASE=1 para disarm /dev/mtd0; echo "disarm rc=$?"
	para status /dev/mtd0; echo "status rc=$?"; left
	poweroff -f ;;
*)
	(while sleep 2; do [ -f /tmp/para.log ] && cat /tmp/para.log >/dev/console && : >/tmp/para.log; para status /dev/mtd0 >/dev/console; done) &
	exec /init.real ;;
esac
