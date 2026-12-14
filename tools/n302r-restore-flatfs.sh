#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# M5 -> stock, step 1 (docs/openwrt.md "Back to stock"): puts the stock flatfs (stock's settings store, flash
# 0x3e0000-0x3fffff) back from the unit's backup while M5 runs, then reboots armed into the bootloader's download mode
# for the stock recovery over TFTP. M5's free space and its flash log live there; stock's own TFTP recovery doesn't
# write it.
#   tools/n302r-restore-flatfs.sh [backup/mtd2.bin]      SSH="ssh -p 22 root@192.168.1.1" by default
set -eu
F=${1:-backup/mtd2.bin}
SSH=${SSH:-ssh root@192.168.1.1}
[ "$(wc -c <"$F" | tr -d ' ')" = 131072 ] || { echo "$F: not 128 KiB" >&2; exit 1; }
[ "$(shasum -a 256 <"$F" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$F.sha256")" ] || { echo "$F: not $F.sha256" >&2; exit 1; }
# firmware = mtd2, 0x60000-0x3fffff: flatfs at partition offset 0x380000. n302r-para stops first so no log line lands
# in the restored block; para arm makes the reboot land in download mode; the read-back must match before it reboots.
exec $SSH 'set -e; cat >/tmp/flatfs.bin; grep -q "^mtd2: 003a0000 .*\"firmware\"" /proc/mtd
/etc/init.d/n302r-para stop; para arm
mtd -p 0x380000 write /tmp/flatfs.bin firmware
dd if=/dev/mtd2 bs=64k skip=56 count=2 2>/dev/null | cmp - /tmp/flatfs.bin
echo "flatfs restored, armed: rebooting into download mode"; (sleep 2; reboot -f) >/dev/null 2>&1 </dev/null &' <"$F"
