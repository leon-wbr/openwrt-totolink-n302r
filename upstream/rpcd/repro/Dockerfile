# SPDX-License-Identifier: GPL-2.0-only
# rpcd from openwrt/rpcd master, built with AddressSanitizer against current libubox, ubus and uci.
# Build context is upstream/rpcd/, so the stored patch is applied as it is:
# docker build -t rpcd-repro -f repro/Dockerfile .                                                     (unpatched)
# docker build -t rpcd-fixed -f repro/Dockerfile --build-arg PATCH=0001-exec-unregister-exec-pipe-descriptors-before-closing.patch .
# docker run --rm rpcd-repro [seconds] [clients]
FROM debian:bookworm
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git ca-certificates pkg-config libjson-c-dev procps && rm -rf /var/lib/apt/lists/*
ENV CFLAGS="-g -O1 -fsanitize=address -fno-omit-frame-pointer" LDFLAGS="-fsanitize=address"
WORKDIR /src
ARG LIBUBOX=master UBUS=master UCI=master RPCD=master
RUN for r in libubox:$LIBUBOX ubus:$UBUS uci:$UCI; do n=${r%%:*}; \
	git clone -q https://git.openwrt.org/project/$n.git && git -C $n checkout -q ${r#*:} \
	&& cmake -S $n -B b/$n -DBUILD_LUA=OFF -DBUILD_EXAMPLES=OFF -DCMAKE_INSTALL_PREFIX=/usr && make -C b/$n -j8 install || exit 1; done
RUN git clone -q https://git.openwrt.org/project/rpcd.git && git -C rpcd checkout -q $RPCD
COPY . /p
ARG PATCH=
RUN if [ -n "$PATCH" ]; then git -C rpcd apply -v "/p/$PATCH"; fi \
 && cmake -S rpcd -B b/rpcd -DFILE_SUPPORT=OFF -DIWINFO_SUPPORT=OFF -DRPCSYS_SUPPORT=OFF -DUCODE_SUPPORT=OFF -DCMAKE_INSTALL_PREFIX=/usr \
 && make -C b/rpcd -j8 && cp b/rpcd/rpcd /usr/sbin/rpcd && git -C rpcd log -1 --format='rpcd %h %s' && git -C rpcd diff --stat
ENTRYPOINT ["/p/repro/repro.sh"]
