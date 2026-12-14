#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Agent runs on the Mac (through `reeve heavy`), after T0: static BusyBox (T2b) for the
# Lexra target, stripped, into out/ (tt uploads them bzip2'd as printf lines; the router has ~6 MB free RAM).
#   reeve heavy --label totolink-tools -- bash payload/build-tools.sh
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
VOL=${VOL:-/Volumes/totolink-build}
mkdir -p "$REPO/out"
docker run --rm -v "$VOL":/w -v "$REPO":/r totolink-lexra-build bash -c '
  set -euo pipefail
  X=mips-lexra-linux-musl; export PATH=/w/x-tools/$X/bin:$PATH
  S=/w/home/src; B=/w/payload-build; mkdir -p $S $B
  get() { [ -s $S/$1 ] || wget -q --tries=10 -O $S/$1 $2; tar -C $B -xf $S/$1; }
  get busybox-1.37.0.tar.bz2 https://busybox.net/downloads/busybox-1.37.0.tar.bz2

  # BusyBox: only the applets the stock one lacks, so it stays small in RAM
  cd $B/busybox-1.37.0 && make -s allnoconfig >/dev/null
  # allnoconfig writes "# CONFIG_X is not set"; appended CONFIG_X=y lines are ignored, so flip them in place
  for o in STATIC LFS BUSYBOX WGET FEATURE_WGET_TIMEOUT NC NC_SERVER NC_EXTRA DD DMESG MD5SUM SHA256SUM HEXDUMP \
      TEE CHMOD OD DESKTOP TOP; do sed -i "s/^# CONFIG_$o is not set/CONFIG_$o=y/" .config; done
  sed -i "s|^CONFIG_CROSS_COMPILER_PREFIX=.*|CONFIG_CROSS_COMPILER_PREFIX=\"$X-\"|" .config
  { yes "" || true; } | make -s oldconfig >/dev/null
  grep -q "^CONFIG_STATIC=y" .config && grep -q "^CONFIG_CROSS_COMPILER_PREFIX=\"$X-\"" .config
  make -s -j4
  cp busybox /r/out/busybox
  cd /r/out && $X-strip busybox && file busybox
  ! $X-objdump -d busybox | grep -qE "\s(lwl|lwr|swl|swr|rdhwr|mul|teq|tne)\s" || { echo "busybox has lwl/lwr/swl/swr"; exit 1; }
  ls -l busybox'
