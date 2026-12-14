#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/indocker.sh drivers/rtl8192cd/build.sh): builds 8192cd.ko in a copy at
# /w/wifi/build against the shared 6.18 tree (toolchain/kernel/build.sh) or the tree given as $1, then the M4 gates: no errors, modpost clean,
# the ISA gate (toolchain/gates.sh: the RLX4181 traps on rdhwr, mul, teq, tne, tge), stripped size raw and xz.
set -uo pipefail
KDIR=${1:-/w/kernel/linux-6.18.66}
B=/w/wifi/build-$(basename $KDIR)
X=mips-lexra-linux-musl-
mkdir -p $B && rsync -a --delete --exclude='*.o' --exclude='.*.cmd' --exclude='data_*.c' --exclude='*.ko' --exclude='*.mod*' /r/drivers/rtl8192cd/ $B/
cd $B
make -k -j2 KDIR=$KDIR ARCH=mips CROSS_COMPILE=$X > make.log 2>&1; rc=$?
grep -E 'error:|ERROR' make.log | sort | uniq -c | sort -rn > errors.txt
grep -E 'warning:' make.log | sed -E 's/^[^ ]+ warning: //' | sort | uniq -c | sort -rn > warnings.txt
echo "make exit $rc; $(grep -c 'error:' make.log) error lines in $(grep 'error:' make.log | cut -d: -f1 | sort -u | wc -l) files; $(grep -c 'warning:' make.log) warnings"
tail -n 15 make.log
[ $rc -eq 0 ] && [ -f 8192cd.ko ] || exit 1
echo "== modpost"; grep -E 'modpost' make.log || echo "modpost: no unresolved symbols"
${X}nm -u 8192cd.ko | awk '{print $2}' | sort > ksyms.txt
echo "== imports: $(wc -l < ksyms.txt) kernel symbols in $B/ksyms.txt (for CONFIG_TRIM_UNUSED_KSYMS)"
echo "== vermagic: $(${X}strings 8192cd.ko | grep '^vermagic=')"
echo "== ISA gate"
if ${X}objdump -d 8192cd.ko | grep -E '\s(rdhwr|mul|teq|tne|tge)\s'; then echo ISA_FAIL; exit 1; fi
echo ISA_OK
${X}strip --strip-unneeded -o 8192cd.stripped.ko 8192cd.ko
xz -9e -k -c 8192cd.stripped.ko > 8192cd.stripped.ko.xz
echo "== size: raw $(stat -c %s 8192cd.ko) B, stripped $(stat -c %s 8192cd.stripped.ko) B, stripped xz $(stat -c %s 8192cd.stripped.ko.xz) B"
${X}size 8192cd.ko
