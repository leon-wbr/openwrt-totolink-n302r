#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/indocker.sh tests/emu/wextfake/build.sh): wextfake.ko against the image's
# trimmed 6.18 tree, to out/wextfake.ko for T-emu-5n. Not part of the image.
set -euo pipefail
K=/w/kernel/linux-6.18.66-trim B=/w/wifi/wextfake X=mips-lexra-linux-musl-
rm -rf $B && mkdir -p $B && cp /r/tests/emu/wextfake/{Kbuild,wextfake.c} $B/
make -s -C $K M=$B ARCH=mips CROSS_COMPILE=$X modules
! ${X}objdump -d $B/wextfake.ko | grep -qE '\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s' || { echo "ISA FAIL"; exit 1; }
mkdir -p /r/out && cp $B/wextfake.ko /r/out/wextfake.ko && echo "WEXTFAKE_OK $(stat -c %s /r/out/wextfake.ko) B"
