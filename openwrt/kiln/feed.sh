#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Image 3's feed (docs/openwrt.md, "M5 + kiln") in out/kiln-feed: kiln built with n302r-m5.json and its feed script
# (kiln, its packs, cgi-io, watchcat), plus miniupnpd and libcap-ng from the packages feed's openwrt-25.12 branch, which
# M5's tree doesn't have, and rpcd-mod-luci from LuCI's openwrt-25.12 (kiln vendors 24.10's, which 25.12's CMake refuses),
# plus the Wi-Fi rpcd objects below.
#   openwrt/kiln/feed.sh KILN_CHECKOUT PACKAGES_CHECKOUT LUCI_25_12_CHECKOUT
set -eu
R=$(cd "$(dirname "$0")/../.." && pwd)
K=$1 P=$2 L=$3
(cd "$K" && node packages/cli/src/main.ts build --profile "$R/openwrt/kiln/n302r-m5.json" --luci vendor/luci \
  --po vendor/luci-master --out out/n302r-m5 | grep -E '^package|UI on flash')
"$K/scripts/openwrt-feed.sh" "$K/out/n302r-m5" "$R/out/kiln-feed" >/dev/null
rm -rf "$R/out/kiln-feed/rpcd-mod-luci"
cp -R "$P/net/miniupnpd" "$P/libs/libcap-ng" "$L/libs/rpcd-mod-luci" "$R/out/kiln-feed/"
# Wi-Fi on kiln's pages: kiln's ucode iwinfo for rtl8192cd (/proc/wlan0, as kiln's BusyBox route ships it) instead of
# rpcd-mod-iwinfo + libiwinfo, which find no wext/nl80211 device; and network.wireless, which netifd registers only
# with a wireless handler, which /sbin/wifi replaces. Without comment lines and indentation, as kiln strips ucode.
k=$R/out/kiln-feed/kiln
for f in "$K/backend/rpcd/iwinfo" "$R/openwrt/kiln/network.wireless"; do
  awk 'NR == 1 || (sub(/^[ \t]+/, "") || 1) && $0 != "" && !/^\/\//' "$f" >"$k/files/kiln/usr/libexec/rpcd/${f##*/}"
  chmod 755 "$k/files/kiln/usr/libexec/rpcd/${f##*/}"
done
sed 's/ +libiwinfo//; s/ +rpcd-mod-iwinfo/ +ucode-mod-fs +ucode-mod-uci/' "$k/Makefile" >"$k/Makefile.new"
mv "$k/Makefile.new" "$k/Makefile"
echo "out/kiln-feed: kiln $(git -C "$K" rev-parse --short HEAD), packages $(git -C "$P" rev-parse --short HEAD), luci $(git -C "$L" rev-parse --short HEAD): $(ls "$R/out/kiln-feed" | tr '\n' ' ')"
