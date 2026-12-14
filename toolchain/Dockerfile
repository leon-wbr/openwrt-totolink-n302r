# SPDX-License-Identifier: GPL-2.0-only
# Build host for jnilo1's Lexra crosstool-ng toolchain (mips-lexra-linux-musl).
# The toolchain itself is built into the mounted /w volume (case-sensitive), not into this image.
FROM debian:stable-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN echo 'Acquire::Retries "10";' > /etc/apt/apt.conf.d/80retries \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends build-essential bison flex gawk bc help2man texinfo \
    libtool-bin libncurses-dev unzip wget curl ca-certificates bzip2 xz-utils zlib1g-dev git patch rsync \
    file python3 autoconf automake \
 && rm -rf /var/lib/apt/lists/*
ARG CT_NG=crosstool-ng-1.28.0
RUN cd /tmp && wget -q --tries=10 http://crosstool-ng.org/download/crosstool-ng/$CT_NG.tar.bz2 \
 && tar xf $CT_NG.tar.bz2 && cd $CT_NG && ./configure --prefix=/opt/ct-ng >/dev/null \
 && make -j4 >/dev/null && make install >/dev/null && rm -rf /tmp/$CT_NG*
ENV PATH=/opt/ct-ng/bin:$PATH
# U4 rootfs (payload/build-rootfs.sh): mksquashfs, xz-compressed for the kernel's SQUASHFS_XZ
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends squashfs-tools && rm -rf /var/lib/apt/lists/*
