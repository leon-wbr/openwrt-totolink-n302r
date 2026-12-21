#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the OpenWrt build image (IMG=totolink-openwrt-build TIMEOUT=300m toolchain/indocker.sh openwrt/build.sh
# [STEP…]): OpenWrt main (MANIFEST.tsv's openwrt-main commit) at /w/openwrt with our rtl8196e target and Lexra toolchain.
#   setup       clone, apply openwrt/patches, assemble target/linux/rtl8196e (ours + jnilo1's 6.18 patches and overlay at
#               jnilo1.pin + its I-MEM tools + toolchain/kernel/patches + the board DTS), the Lexra binutils/gcc/musl patches, feeds, .config
#   STEP…       make targets after setup, e.g. toolchain/install target/linux/compile world; default: world
# BASE=25.12 (M5's default; BASE=main for M3's): openwrt-25.12 at /w/openwrt-25.12 instead, with main's target/linux/generic (kernel-6.18, config-6.18,
# backport/pending/hack-6.18, files), package/kernel/linux and include/netfilter.mk at OWRT_MAIN: a hybrid OpenWrt
# doesn't ship (docs/openwrt.md, "M5 base").
# Output: $O/bin/targets/rtl8196e/generic/, sizes and the ISA gate at the end.
set -euo pipefail
BASE=${BASE:-25.12}
O=/w/openwrt SRC=/w/src/openwrt-main
OWRT=6fb4399f592adfbb439931188b78d090f381d21f
if [ "$BASE" = 25.12 ]; then
  O=/w/openwrt-25.12 SRC=/w/src/openwrt-upstream
  OWRT=5c385de1c68856c5b1f9c489421ffc237ada7bbd OWRT_MAIN=fec9a568eac4a5725dc6da9ba241026e6aecbce3
fi
bash /r/toolchain/platform.sh /w
J=/w/src/rtl8196e-linux/kernel
L=/w/src/rtl8196e-linux/toolchain/patches
T=$O/target/linux/rtl8196e
export FORCE_UNSAFE_CONFIGURE=1
# ours only: gnulib's maint.mk (autoconf's GNUmakefile) takes an exported RELEASE=1 as version 1, and libtool rejects it
export -n RELEASE

[ -d $O/.git ] || git clone -q --no-checkout $SRC $O
cd $O
if [ "$(git rev-parse HEAD)" != $OWRT ] || [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git checkout -q -f $OWRT
fi
if [ "$BASE" = 25.12 ]; then
  # what the 6.18 kernel forces: main's generic kernel support and its kmod definitions (6.18 module names and
  # dependencies, e.g. nf_flow_table needs nf_tables), nothing of main's userland
  rm -rf target/linux/generic package/kernel/linux
  git -C $SRC archive $OWRT_MAIN target/linux/generic package/kernel/linux include/netfilter.mk | tar -x
  M=1.2.5
else
  M=1.2.6
fi
for p in /r/openwrt/patches/*.patch; do git apply "$p"; done

rm -rf $T && rsync -a /r/openwrt/target/linux/rtl8196e/ $T/ && cp -p /r/tools/webimg.py $T/image/
cp -p "$J"/imem/{apply_local_holes,verify_policy,scan_dynamic_code}.py $T/imem/
mkdir -p $T/patches-6.18 $T/files-6.18 $T/base-files/www
for name in ring snapshot; do ln -s /tmp/stall/$name "$T/base-files/www/$name"; done
for p in "$J"/patches-6.18/*.patch; do cp -p "$p" "$T/patches-6.18/0$(basename "$p")"; done
for p in /r/toolchain/kernel/patches/*.patch; do cp -p "$p" "$T/patches-6.18/9$(basename "$p")"; done
rsync -a "$J"/files-6.18/ $T/files-6.18/
# M5: the Wi-Fi driver in the kernel tree (patches-6.18/953), started by /sbin/wifi through its parameter
rsync -a --exclude='*.o' --exclude='*.ko' --exclude='.*' --exclude='*.mod*' --exclude='data_*.c' --exclude=build.sh \
  /r/drivers/rtl8192cd/ $T/files-6.18/drivers/net/rtl8192cd/
D=$T/files-6.18/arch/mips/boot/dts/realtek
cp -p /r/toolchain/kernel/dts/rtl8196e-totolink-n302r-plus.dts $D/rtl8196e-totolink-n302r-plus-u5.dtsi
mv $T/dts/*.dts $D/ && rmdir $T/dts
sed -E 's/^(CONFIG_DTB_RTL8196E_[A-Z0-9_]+)=y$/# \1 is not set/' "$J"/configs/reference-6.18.config |
  cat - /r/toolchain/kernel/modules.config /r/toolchain/kernel/trim.config /r/openwrt/kernel.config > $T/config-6.18
cp -p "$L"/binutils/2.45.1/600-Lexra.patch "$(ls -d toolchain/binutils/patches/2.45*)"/990-Lexra.patch
cp -p "$L"/gcc/15.2.0/970-Lexra.patch toolchain/gcc/patches-15.x/990-Lexra.patch
# musl 1.2.5 spells the two returns in crtn.s "j $ra". Adapt only those context lines.
musl=toolchain/musl/patches/990-Lexra.patch
cp -p "$L"/musl/1.2.6/900-Lexra.patch "$musl"
if [ "$M" = 1.2.5 ]; then
  sed -i '/^--- a\/crt\/mips\/crtn\.s/,/^diff /s/^ \tjr \$ra$/ \tj $ra/' "$musl"
fi
cp -p /r/toolchain/patches/gcc/15.2.0/980-lexra-no-lwl-lwr.patch toolchain/gcc/patches-15.x/991-lexra-no-lwl-lwr.patch
# OpenWrt's -Os takes mips_tune's rtx costs instead of the size costs; with the Lexra cost table that grows code by
# ~28 % (tcp_input.o 48 -> 62 KB), so the kernel would not fit the bootloader's 0x118000 slot. Plain gcc behaviour.
rm toolchain/gcc/patches-15.x/300-mips_Os_cpu_rtx_cost_model.patch
cp -p /r/toolchain/patches/musl/1.2.6/910-lexra-lx4380-no-rdhwr.patch toolchain/musl/patches/991-lexra-lx4380-no-rdhwr.patch

echo 'src-link n302r /r/openwrt/feed' > feeds.conf  # everything else (fw4, nftables, ucode, dnsmasq) is in the base tree
# KILN=1: image 3 with out/kiln-feed from openwrt/kiln/feed.sh (docs/openwrt.md, "M5 + kiln"); KILN=0 or unset: no web interface
[ "${KILN:-0}" != 0 ] || KILN=
[ -z "${KILN:-}" ] || echo 'src-link kiln /r/out/kiln-feed' >> feeds.conf
rm -rf package/system/rpcd/patches
[ -z "${KILN:-}" ] || { mkdir -p package/system/rpcd/patches && cp /r/out/kiln-rpcd/*.patch package/system/rpcd/patches/; }
mkdir -p /r/openwrt/feed
./scripts/feeds update -a >/dev/null && ./scripts/feeds install -a >/dev/null
for d in /r/openwrt/feed/*/; do  # a package the scan missed would just be left out of the image
  [ -e package/feeds/n302r/$(basename $d) ] || { echo "feed package $(basename $d) not installed" >&2; exit 1; }
done
# the image's own files: out/openwrt-in/files from openwrt/image.sh, a host key kept across builds (its public half in
# out/openwrt/known_hosts for the tests) and a fresh seed for seedrng
OUT=/r/out/openwrt${KILN:+-kiln}
rm -rf files && mkdir -p files/etc/dropbear files/etc/seedrng $OUT /r/out/openwrt
[ ! -d /r/out/openwrt-in/files ] || cp -a /r/out/openwrt-in/files/. files/
# RELEASE=1 (the release workflow): defaults only, so no root key, host key or seed that every unit would share
if [ -z "${RELEASE:-}" ]; then
K=/r/out/openwrt/hostkey DK=/w/payload-build/rootfs/host-dropbearkey
[ -s $K ] || $DK -t ed25519 -f $K >/dev/null
$DK -y -f $K | grep '^ssh-ed25519' | sed 's/^/192.168.1.1 /' > /r/out/openwrt/known_hosts
install -m 600 $K files/etc/dropbear/dropbear_ed25519_host_key
head -c 512 /dev/urandom > files/etc/seedrng/seed.credit
chmod 700 files/etc/dropbear files/etc/seedrng && chmod 600 files/etc/seedrng/seed.credit
[ ! -f files/etc/dropbear/authorized_keys ] || chmod 600 files/etc/dropbear/authorized_keys
fi

cp /r/openwrt/n302r.config .config
[ "$BASE" = main ] || echo CONFIG_GCC_USE_VERSION_15=y >> .config  # 25.12's default is 14; the Lexra patches are 15.2
KP="kiln kiln-i18n-ka kiln-i18n-de miniupnpd-nftables watchcat"
# built only (=m, not in the image): uhttpd builds against ustream-ssl, whose mbedtls variant links libmbedtls; as a
# package of its own the variant gets libmbedtls built first
[ -z "${KILN:-}" ] || { for p in $KP; do echo "CONFIG_PACKAGE_$p=y"; done; echo CONFIG_PACKAGE_libmbedtls=m; echo CONFIG_PACKAGE_libustream-mbedtls=m; } >> .config
make defconfig >/dev/null
for l in $(grep -E '^(CONFIG_[A-Za-z0-9_]+=|# CONFIG_[A-Za-z0-9_]+ is not set)' /r/openwrt/n302r.config | tr ' ' '~'); do
  s=$(echo "$l" | grep -oE 'CONFIG_[A-Za-z0-9_]+')
  grep -qw "$s" .config || { echo "config: $s unknown to this base, skipped"; continue; }
  grep -qx "${l//\~/ }" .config || { echo "config lost: ${l//\~/ }"; exit 1; }
done

for p in ${KILN:+$KP}; do grep -qx "CONFIG_PACKAGE_$p=y" .config || { echo "config lost: $p"; exit 1; }; done
make package/libs/toolchain/clean >/dev/null  # libc and libgcc are copied from the toolchain: a rebuilt musl (-Os) alone doesn't repackage them
[ $# -gt 0 ] || set -- world
[ "$1" = setup ] && exit 0
rm -f bin/targets/rtl8196e/generic/*cs6c.bin  # an earlier build's image (another name) would be copied out below too
for step in "$@"; do
  make -j${JOBS:-3} "$step" || { make -j1 V=s "$step" 2>&1 | tail -n 80; exit 1; }
done

B=bin/targets/rtl8196e/generic
rm -f $OUT/*.bin && cp $B/*cs6c.bin $B/*.manifest $OUT/
W=$(ls $OUT/*cs6c.bin)
K=$(ls -d build_dir/target-*/linux-rtl8196e_generic)
python3 /r/tools/webimg.py "$W"
printf 'kernel (zboot) %d B, squashfs %d B, image %d B: %d B free before the flash log at 0x3f8000\n' \
  $(stat -c %s $K/totolink_n302r-plus-kernel.bin) \
  $(stat -c %s $K/root.squashfs) $(stat -c %s "$W") $(( 0x3f8000 - 0x60000 - $(stat -c %s "$W") ))
sha256sum "$W"
X=$(ls -d staging_dir/toolchain-*/bin)/mips-openwrt-linux-musl-
R=build_dir/target-*/root-rtl8196e
n=0
for f in $(find $R -type f) $(ls -d build_dir/target-*/linux-rtl8196e_generic/linux-6.18.*)/vmlinux; do
  file "$f" | grep -q ELF || continue
  ! ${X}objdump -d "$f" | grep -qE '\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s' || { echo "ISA FAIL: $f"; exit 1; }
  n=$((n + 1))
done
echo "ISA gate: $n ELF files, no lwl/lwr/swl/swr/rdhwr/mul/teq/tne"
# the kernel build already ran this gate (target/linux/rtl8196e/Makefile); again here for the log
LK=$(ls -d $K/linux-6.18.*)
sh $T/imem/imem.sh verify $LK $T/imem/${LK##*/linux-}.tsv $X
echo "OPENWRT_OK"
