#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/indocker.sh toolchain/kernel/trim.sh [measure|final]): the N302R kernel,
# trimmed for the cr6c slot, in its own copy of the shared tree (/w/kernel/linux-6.18.66-trim), so wifi-port's
# /w/kernel/linux-6.18.66 and its .config stay as they are. 8192cd.ko is built against this copy for the image.
#   measure [FROM]  each "# stage:" of trim.config cumulatively; sizes to /r/out/kernel/stages.tsv (from stage FROM on); then as final (the last
#            stage is the whole trim.config)
#   final    the whole trim.config; /r/out/kernel/{vmlinuz.bin,entry,config,Module.symvers,modules/}
# KTREE and KOUT (env) build in another copy of the tree and write elsewhere, so a lane can build without touching this one.
set -euo pipefail
J=/w/src/rtl8196e-gateway/3-Main-SoC-Realtek-RTL8196E/32-Kernel
T=/r/toolchain/kernel
S=/w/kernel/linux-6.18.66
K=${KTREE:-$S-trim}
O=${KOUT:-/r/out/kernel}
LIMIT=$((0x120000 - 0x8000))
export ARCH=mips CROSS_COMPILE=mips-lexra-linux-musl- LOCALVERSION=-n302r LZMA=/usr/bin/lzma
export KBUILD_BUILD_USER=n302r KBUILD_BUILD_HOST=build KBUILD_BUILD_TIMESTAMP="2026-12-11"
mkdir -p "$O"

if [ ! -f "$K/Makefile" ]; then
  rm -rf "$K.tmp"
  rsync -a --exclude '*.o' --exclude '*.a' --exclude '.*.cmd' --exclude '*.ko' --exclude '/vmlinux*' "$S"/ "$K.tmp"/
  make -s -C "$K.tmp" mrproper
  for p in n302r-board drivers-irqchip-rtl819x-pcie-irq rtl8196e-eth-all-member-ports rtl8196e-eth-wan-port; do  # the last two patch jnilo1's overlay, not in the shared tree
    patch -d "$K.tmp" -p1 -f --no-backup-if-mismatch < "$T/patches/$p.patch"
  done
  mv "$K.tmp" "$K"
fi
cp "$T/dts/rtl8196e-totolink-n302r-plus.dts" "$K/arch/mips/boot/dts/realtek/"
cd "$K"

configure() {  # $1: how many trim.config stages
  awk -v n="$1" '/^# stage:/{s++} s<=n' "$T/trim.config" > /tmp/trim.frag
  cat "$J/config-6.18-realtek.txt" "$T/modules.config" > .config
  ! grep -q '^CONFIG_DTB_' /tmp/trim.frag || sed -i -E 's/^(CONFIG_DTB_RTL8196E_[A-Z0-9_]+)=y$/# \1 is not set/' .config
  cat /tmp/trim.frag >> .config
  make -s olddefconfig
  grep -E '^(CONFIG_|# CONFIG_.* is not set)' /tmp/trim.frag "$T/modules.config" -h | while read -r l; do
    case "$l" in
      "# "*) ! grep -q "^${l:2:-11}=" .config || { echo "config kept: $l"; exit 1; } ;;
      *) grep -qx "$l" .config || { echo "config lost: $l"; exit 1; } ;;
    esac
  done
}

build() {  # $1: label
  make -j2 vmlinux modules vmlinuz 2>&1 | grep -E "error|Error [0-9]" -B2 || true
  test -s vmlinuz
  entry=$(${CROSS_COMPILE}readelf -h vmlinuz | awk '/Entry point/{print $NF}')
  ${CROSS_COMPILE}objcopy -O binary -R .reginfo -R .note -R .comment -R .mdebug -S vmlinuz vmlinuz.bin
  z=$(stat -c %s vmlinuz.bin)
  sec=$((16 + (z + 1) / 2 * 2 + 2))
  read -r text data bss _ < <(${CROSS_COMPILE}size vmlinux | tail -1)
  printf '%s\t%d\t%d\t%d\t%d\t%d\t%s\n' "$1" "$text" "$data" "$z" "$sec" $((LIMIT - sec)) "$entry" | tee -a "$O/stages.tsv"
}

case "${1:-final}" in
  measure)
    from=${2:-0}
    [ "$from" -gt 0 ] || printf 'stage\ttext\tdata\tvmlinuz.bin\tcr6c section\tunder limit (%d)\tentry\n' $LIMIT > "$O/stages.tsv"
    n=$(grep -c '^# stage:' "$T/trim.config")
    for i in $(seq "$from" "$n"); do
      configure "$i"
      lbl=$(awk -v n="$i" '/^# stage:/{s++; if (s==n) print $3}' "$T/trim.config")
      build "${lbl:-base}"
    done ;&
  final)
    [ "${1:-final}" = measure ] || { configure 999; build final; }
    rm -rf "$O/modules" && mkdir -p "$O/modules"
    find . -name '*.ko' | while read -r m; do ${CROSS_COMPILE}strip --strip-debug -o "$O/modules/$(basename "$m")" "$m"; done
    cp vmlinuz.bin Module.symvers "$O/" && cp .config "$O/config"
    echo "$entry" > "$O/entry"
    echo "KERNEL_OK $(make -s kernelrelease) section $sec B, limit $LIMIT B, tree $K" ;;
esac
