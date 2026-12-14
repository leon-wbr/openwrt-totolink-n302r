# SPDX-License-Identifier: GPL-2.0-only
# OpenWrt build host for the rtl8196e target (openwrt/build.sh): the toolchain image plus OpenWrt's host prerequisites.
# docker build -t totolink-openwrt-build openwrt/
FROM totolink-lexra-build
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends perl python3-setuptools python3-dev swig zstd libssl-dev \
    libelf-dev gettext time cpio \
 && rm -rf /var/lib/apt/lists/*
