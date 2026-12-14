#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/build.sh --musl): rebuild only musl, with jnilo1's patches and ours in
# ct-ng's order (by file name), into the existing sysroot on /w. A minute or two instead of a full ct-ng build.
set -euo pipefail
X=mips-lexra-linux-musl
T=/w/x-tools/$X
SYSROOT=$T/$X/sysroot
TAR=$(ls /b/home/src/musl-1.2.6.tar.gz /w/home/src/musl-1.2.6.tar.gz 2>/dev/null | head -n 1 || true)
B=/b/musl
rm -rf $B && mkdir -p $B && tar -C $B --strip-components=1 -xf "$TAR"
cd $B
for p in $( (ls /w/src/rtl8196e-gateway/1-Build-Environment/10-lexra-toolchain/patches/musl/1.2.6/*.patch;
             ls /w/scripts/patches/musl/1.2.6/*.patch) | awk -F/ '{print $NF" "$0}' | sort | cut -d' ' -f2); do
  echo "patch $(basename "$p")"; patch -s -p1 < "$p"
done
chmod -R u+w $T
CROSS_COMPILE=$T/bin/$X- CC=$T/bin/$X-gcc ./configure --target=$X --prefix=/usr --disable-gcc-wrapper >/dev/null
make -s -j6
make -s DESTDIR=$SYSROOT install
bash /w/scripts/gates.sh
