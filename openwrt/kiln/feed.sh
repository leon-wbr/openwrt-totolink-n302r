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
# kiln's rpcd exec fix (backend/patches/rpcd): 0001 is upstream in 25.12's rpcd (d99f703), 0002 isn't
rm -rf "$R/out/kiln-rpcd" && mkdir -p "$R/out/kiln-rpcd"
cp "$K"/backend/patches/rpcd/0002-*.patch "$R/out/kiln-rpcd/"
cp -R "$P/net/miniupnpd" "$P/libs/libcap-ng" "$L/libs/rpcd-mod-luci" "$R/out/kiln-feed/"
# Wi-Fi on kiln's pages: kiln's ucode iwinfo for rtl8192cd (/proc/wlan0, as kiln's BusyBox route ships it) instead of
# rpcd-mod-iwinfo + libiwinfo, which find no wext/nl80211 device; and network.wireless, which netifd registers only
# with a wireless handler, which /sbin/wifi replaces. Without comment lines and indentation, as kiln strips ucode.
k=$R/out/kiln-feed/kiln
for f in "$K/backend/rpcd/iwinfo" "$R/openwrt/kiln/network.wireless"; do
  awk 'NR == 1 || (sub(/^[ \t]+/, "") || 1) && $0 != "" && !/^\/\//' "$f" >"$k/files/kiln/usr/libexec/rpcd/${f##*/}"
  chmod 755 "$k/files/kiln/usr/libexec/rpcd/${f##*/}"
done
# The Overview's firmware line: kiln's version, not the vendored LuCI branch's ("LuCI openwrt-24.10 branch …")
printf '{"revision":"%s","branch":"Kiln"}\n' "$(git -C "$K" rev-parse --short HEAD)" \
  >"$k/files/kiln/usr/share/kiln/rpcd/version.json"
sed 's/ +libiwinfo//; s/ +rpcd-mod-iwinfo/ +ucode-mod-fs +ucode-mod-uci/' "$k/Makefile" >"$k/Makefile.new"
mv "$k/Makefile.new" "$k/Makefile"
# watchcat (image 4): no default rule, since ping_reboot rebooted a router without WAN every 6 h (and before image 4
# each reboot re-armed the parachute); and every rule skips its checks while the WAN port has no carrier, so an
# unplugged cable never counts as a failure. Rules come from kiln's Watchcat page.
w=$R/out/kiln-feed/watchcat/files
printf '%s\n' "# No rule by default (N302R image 4): add one on kiln's Services > Watchcat page. While the WAN port" \
  "# has no carrier no rule counts a failure, so an unplugged cable never reboots the router." >"$w/watchcat.config"
awk '/^get_ping_size\(\) \{/ { print "wan_unplugged() {\n\tlocal d\n\td=\"$(uci -q get network.wan.device)\"\n\t[ \"$(cat \"/sys/class/net/${d:-eth1}/carrier\" 2>/dev/null)\" != 1 ]\n}\n" }
  { print }
  /^\t\ttime_lastcheck="\$time_now"$/ { print "\t\twan_unplugged && { time_lastcheck_withinternet=\"$time_now\"; continue; }" }' \
  "$w/watchcat.sh" >"$w/watchcat.sh.new"
[ "$(grep -c wan_unplugged "$w/watchcat.sh.new")" = 3 ] || { echo "feed.sh: watchcat.sh changed, the carrier check didn't apply" >&2; exit 1; }
mv "$w/watchcat.sh.new" "$w/watchcat.sh"
echo "out/kiln-feed: kiln $(git -C "$K" rev-parse --short HEAD), packages $(git -C "$P" rev-parse --short HEAD), luci $(git -C "$L" rev-parse --short HEAD): $(ls "$R/out/kiln-feed" | tr '\n' ' ')"
