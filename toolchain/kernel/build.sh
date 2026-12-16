#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/indocker.sh toolchain/kernel/build.sh [clean]): the one 6.18 tree that M3's
# image and M4's out-of-tree modules share, at /w/kernel/linux-$V. jnilo1's patches-6.18 and files-6.18 overlay
# (jnilo1.pin), then ours from toolchain/kernel/patches; jnilo1's configs/reference-6.18.config plus modules.config.
# Builds vmlinux and Module.symvers with make -j2; packaging the image is M3's (see jnilo1 build_kernel.sh).
set -euo pipefail
bash /r/toolchain/platform.sh /w
J=/w/src/rtl8196e-linux/kernel
V=$(awk '$1=="6.18"{print $2}' "$J/lines.tsv")
T=/r/toolchain/kernel
K=/w/kernel/linux-$V
export ARCH=mips CROSS_COMPILE=mips-lexra-linux-musl- LOCALVERSION=-n302r
[ "${1:-}" = clean ] && rm -rf "$K"
if ! cmp -s "$T/../jnilo1.pin" "$K/.jnilo1.pin"; then
  TAR=/w/home/src/linux-$V.tar.xz
  curl -fsS --retry 10 -o /tmp/sums https://cdn.kernel.org/pub/linux/kernel/v6.x/sha256sums.asc
  want=$(awk -v f="linux-$V.tar.xz" '$2==f{print $1}' /tmp/sums)
  [ "$(sha256sum "$TAR" 2>/dev/null | cut -d' ' -f1)" = "$want" ] ||
    curl -fS -C - --retry 30 --retry-all-errors -o "$TAR" "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$V.tar.xz"
  [ "$(sha256sum "$TAR" | cut -d' ' -f1)" = "$want" ] || { rm -f "$TAR"; echo "sha256 mismatch"; exit 1; }
  rm -rf "$K.tmp" && mkdir -p "$K.tmp" && tar -C "$K.tmp" --strip-components=1 -xf "$TAR"
  apply() {
    local p=$1 out
    out=$(patch -d "$K.tmp" -p1 -f --no-backup-if-mismatch < "$p" 2>&1) || { echo "$out"; exit 1; }
    ! grep -Eiq 'fuzz|offset|reject|FAILED' <<<"$out" || { echo "$out"; echo "not clean: $p"; exit 1; }
  }
  for p in "$J"/patches-6.18/*.patch; do apply "$p"; done
  rsync -a "$J"/files-6.18/ "$K.tmp"/
  for p in "$T"/patches/*.patch; do apply "$p"; done
  cp "$T/../jnilo1.pin" "$K.tmp/.jnilo1.pin"
  rm -rf "$K" && mv "$K.tmp" "$K"
fi
cd "$K"
cat "$J/configs/reference-6.18.config" "$T/modules.config" > .config
make -s olddefconfig
grep -v '^#' "$T/modules.config" | while read -r l; do grep -qx "$l" .config || { echo "config lost: $l"; exit 1; }; done
make -j2 vmlinux modules 2>&1 | grep -Ev '^\s+(CC|AS|LD|AR|GEN|HOSTCC|HOSTLD|UPD|SYNC|CALL|WRAP|SYSHDR|SYSTBL|MKELF|CHK|KSYMS|MODPOST|OBJCOPY|LDS|SORTTAB|COPY|POLICY|NM|TABLE)\b' || true
test -s vmlinux && test -f Module.symvers
echo "KERNEL_OK $(make -s kernelrelease) vmlinux $(stat -c %s vmlinux) B, Module.symvers $(wc -l < Module.symvers) exports"
