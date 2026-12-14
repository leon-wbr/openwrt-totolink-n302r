#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs inside the toolchain image (toolchain/indocker.sh payload/build-rootfs.sh), called by payload/rootfs.sh, which
# puts the inputs in out/rootfs-in/ first. U4's squashfs v4: /init (parachute, watchdog, LAN, Wi-Fi AP, dropbear),
# static BusyBox, dropbear, iwpriv and para, the trimmed kernel's modules and 8192cd.ko. Ends with the ISA gate on
# every ELF in the image and the kernel. Output: out/rootfs.squashfs. With `tools`: only BusyBox, iwpriv and para
# (into /w/payload-build/rootfs, which tests/qemu/para-malta.sh uses).
set -euo pipefail
X=mips-lexra-linux-musl
S=/w/home/src; B=/w/payload-build/rootfs; IN=/r/out/rootfs-in; R=/tmp/rootfs
mkdir -p $S $B
get() { [ -s $S/$1 ] || wget -q --tries=10 -O $S/$1 $2; }

get busybox-1.37.0.tar.bz2 https://busybox.net/downloads/busybox-1.37.0.tar.bz2
if [ ! -x $B/busybox ] || ! grep -qs '^CONFIG_FEATURE_SH_NOFORK=y' $B/busybox-1.37.0/.config; then  # U5's /init: $((…)), usleep, cheap devmem
  rm -rf $B/busybox-1.37.0 && tar -C $B -xf $S/busybox-1.37.0.tar.bz2 && cd $B/busybox-1.37.0
  make -s allnoconfig >/dev/null
  # /init polls the reset button with devmem every 200 ms: run it in the forked shell, without an exec
  sed -i 's|^//applet:IF_DEVMEM(APPLET(devmem, BB_DIR_SBIN, BB_SUID_DROP))$|//applet:IF_DEVMEM(APPLET_NOEXEC(devmem, devmem, BB_DIR_SBIN, BB_SUID_DROP, devmem))|' miscutils/devmem.c
  grep -q 'APPLET_NOEXEC(devmem' miscutils/devmem.c
  for o in STATIC LFS BUSYBOX FEATURE_INSTALLER SH_IS_ASH ASH ASH_ECHO ASH_PRINTF ASH_TEST ASH_JOB_CONTROL \
      ASH_ALIAS ASH_GETOPTS ASH_CMDCMD FEATURE_EDITING FEATURE_TAB_COMPLETION FEATURE_SH_STANDALONE \
      CAT CP DD DF ECHO ENV FALSE HEAD LN LS MKDIR MV PRINTF RM SLEEP USLEEP SYNC TAIL TEST TOUCH TRUE UNAME WC CHMOD \
      MD5SUM SHA256SUM HEXDUMP UPTIME DATE TEE CUT SORT GREP EGREP SED HOSTNAME DMESG FREE PS KILL KILLALL TOP \
      MOUNT UMOUNT FEATURE_MOUNT_FLAGS INSMOD RMMOD LSMOD FEATURE_CMDLINE_MODULE_OPTIONS WATCHDOG HALT REBOOT DEVMEM \
      IFCONFIG FEATURE_IFCONFIG_STATUS FEATURE_IFCONFIG_HW ROUTE BRCTL FEATURE_BRCTL_FANCY FEATURE_BRCTL_SHOW \
      PING NETSTAT UDHCPD NC WGET VI POWEROFF TR SEEDRNG FEATURE_SH_MATH FEATURE_SH_MATH_64 FEATURE_SH_NOFORK; do
    sed -i "s/^# CONFIG_$o is not set/CONFIG_$o=y/" .config
  done
  sed -i "s|^CONFIG_CROSS_COMPILER_PREFIX=.*|CONFIG_CROSS_COMPILER_PREFIX=\"$X-\"|" .config
  { yes "" || true; } | make -s oldconfig >/dev/null
  grep -q '^CONFIG_STATIC=y' .config && grep -q '^CONFIG_BRCTL=y' .config && grep -q '^CONFIG_UDHCPD=y' .config && grep -q '^CONFIG_FEATURE_CMDLINE_MODULE_OPTIONS=y' .config && grep -q '^CONFIG_SEEDRNG=y' .config && grep -q '^CONFIG_FEATURE_SH_MATH_64=y' .config && grep -q '^CONFIG_USLEEP=y' .config && grep -q '^CONFIG_FEATURE_SH_NOFORK=y' .config
  make -s -j2 && $X-strip busybox && cp busybox $B/busybox
  make -s busybox.links && cp busybox.links $B/busybox.links
fi

get wireless_tools.29.tar.gz https://hewlettpackard.github.io/wireless-tools/wireless_tools.29.tar.gz
if [ ! -x $B/iwpriv ]; then
  rm -rf $B/wireless_tools.29 && tar -C $B -xf $S/wireless_tools.29.tar.gz && cd $B/wireless_tools.29
  cp wireless.22.h wireless.h
  $X-gcc -static -Os -Wall -o $B/iwpriv iwpriv.c iwlib.c -lm
  $X-strip $B/iwpriv
fi

$X-gcc -static -Os -Wall -Wextra -o $B/para /r/payload/para.c && $X-strip $B/para
if [ ! -x $B/host-dropbearkey ]; then  # for the image's host key, made here instead of in the first ssh connection
  rm -rf /tmp/db && mkdir /tmp/db && tar -C /tmp/db --strip-components=1 -xf $S/dropbear-2025.88.tar.bz2 && cd /tmp/db
  ./configure -q --disable-zlib >/dev/null && make -s -j2 PROGRAMS=dropbearkey && cp dropbearkey $B/host-dropbearkey
fi
[ "${1:-}" = tools ] && { ls -l $B/busybox $B/iwpriv $B/para; exit 0; }

rm -rf $R && mkdir -p $R/{bin,sbin,usr/bin,usr/sbin,etc,proc,sys,dev,tmp,root/.ssh,lib/modules}
cp $B/busybox $R/bin/busybox
sed 's|^/||' $B/busybox.links | while read -r l; do [ -e "$R/$l" ] || ln -s /bin/busybox "$R/$l"; done
cp $B/iwpriv $B/para $R/sbin/
cp /w/payload-build/dropbear-2025.88-pw/dropbearmulti $R/usr/sbin/dropbearmulti  # with password auth (U5)
ln -s dropbearmulti $R/usr/sbin/dropbear && ln -s dropbearmulti $R/usr/sbin/dropbearkey
cp /r/out/kernel/modules/*.ko $IN/8192cd.ko $R/lib/modules/
cp /r/payload/rootfs-init.sh $R/init && chmod 755 $R/init
install -m 755 /r/payload/wifi-up.sh $R/sbin/wifi-up
ln -s /tmp $R/var && ln -s /tmp/dropbear $R/etc/dropbear
install -m 600 $IN/passwd $R/etc/passwd  # root (key only) and the web UI's user (uid 0, password too)
printf 'root:x:0:\n' > $R/etc/group
printf 'n302r\n' > $R/etc/hostname
cp $IN/authorized_keys $R/root/.ssh/authorized_keys
[ -s /r/out/hostkey ] || $B/host-dropbearkey -t ed25519 -f /r/out/hostkey >/dev/null
$B/host-dropbearkey -y -f /r/out/hostkey | grep '^ssh-ed25519' | sed 's/^/192.168.1.1 /' > /r/out/u4_known_hosts
install -m 600 /r/out/hostkey $R/etc/dropbear_hostkey
# the RLX4181 has no cycle counter, so the crng waits minutes for interrupt entropy and dropbear blocks in getrandom;
# /init credits this seed (new per build) with seedrng
mkdir -p $R/etc/seedrng && head -c 512 /dev/urandom > $R/etc/seedrng/seed.credit && chmod 600 $R/etc/seedrng/seed.credit
cp $IN/wifi.mib $R/etc/wifi.mib
install -m 600 $IN/wifi.psk $R/etc/wifi.psk
chmod 700 $R/root $R/root/.ssh && chmod 600 $R/root/.ssh/authorized_keys

isa() {  # Illegal instruction on the RLX4181
  ! $X-objdump -d "$1" | grep -qE '\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s' || { echo "ISA FAIL: $1"; exit 1; }
}
n=0
for f in $(find $R -type f) /w/kernel/linux-6.18.66-trim/vmlinux; do
  file "$f" | grep -q ELF || continue
  isa "$f"; n=$((n + 1))
done
echo "ISA gate: $n ELF files, no lwl/lwr/swl/swr/rdhwr/mul/teq/tne"

rm -f /r/out/rootfs.squashfs
mksquashfs $R /r/out/rootfs.squashfs -comp xz -b 65536 -all-root -noappend -quiet
find $R -type f -printf '%s\t%P\n' | sort -n | tail -n 12
echo "ROOTFS_OK $(stat -c %s /r/out/rootfs.squashfs) B squashfs"
