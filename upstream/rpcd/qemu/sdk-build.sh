#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Builds rpcd with the patch in the OpenWrt 25.12.6 armsr-armv8 SDK. Runs inside a linux/amd64 Debian container:
# /dl = the SDK download (ro), /src = upstream/rpcd (ro), /out = the built packages (rw).
set -euxo pipefail
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq build-essential libncurses-dev gawk git python3 python3-setuptools unzip file wget zstd rsync xz-utils bzip2 ca-certificates gettext libssl-dev swig >/dev/null
useradd -m -s /bin/bash b
su b -s /bin/bash -c 'set -euxo pipefail
cd ~
tar --zstd -xf /dl/openwrt-sdk-25.12.6-armsr-armv8_gcc-14.3.0_musl.Linux-x86_64.tar.zst
cd openwrt-sdk-*
./scripts/feeds update base
./scripts/feeds install rpcd
grep -E "PKG_(VERSION|RELEASE|SOURCE_DATE|SOURCE_VERSION)" package/feeds/base/rpcd/Makefile
mkdir -p package/feeds/base/rpcd/patches
cp /src/0001-exec-unregister-exec-pipe-descriptors-before-closing.patch package/feeds/base/rpcd/patches/
make defconfig
make package/rpcd/compile V=s -j$(nproc)
find bin -name "rpcd*" -exec cp {} /out/ \;
find build_dir -path "*rpcd-*/exec.c" -exec grep -n -A1 "uloop_fd_delete(&c->opipe" {} \;
'
ls -la /out
