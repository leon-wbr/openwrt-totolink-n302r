# Web UI on the N302R

Proposal, 13 Dec 2026 (n302r-webui-1213).

**No LuCI.** The N302R gets its own small static UI on OpenWrt's unchanged backend: uhttpd + uhttpd-mod-ubus + rpcd + rpcd-mod-file + rpcd-mod-rpcsys + cgi-io, with UCI behind them. The pages are Status, Wi-Fi, Network (LAN/WAN, WAN MAC clone), System and Firmware. Working name for the firmware: LexWRT.

## Size

Measured as squashfs-xz with 256 KiB blocks (as M3), from OpenWrt 25.12.6 malta/be (mips_24kc) packages. Marginal cost on top of an M3-like base:

| Rootfs region (layout A, 0x181000–0x3dffff) | MiB |
|---|---|
| squashfs + jffs2 overlay | 2.37 |
| M3-like base userland (defaults minus TLS, apk, urngd, IPv6, PPP) | −1.53 |
| M4 Wi-Fi (plan) | −0.36 |
| left for the web UI and the settings overlay | 0.48 |

| Option | squashfs-xz | Verdict |
|---|---|---|
| full release LuCI (`luci` + `luci-ssl`) | 676 KiB | doesn't fit (0.18 MiB over) |
| minimal LuCI (status/network/system/firewall, bootstrap, no TLS) | 396 KiB | not next to Wi-Fi (0.09 MiB left for settings) |
| own UI: backend 56 KiB + pages ~12 KiB + ACL and plugin ~4 KiB | ~72 KiB | fits, 0.41 MiB left for settings |

LuCI's parts: client JS framework 72 KiB, icons 24, server ucode 24, ucode extras 32, rpcd-mod-luci/rrdns/uqr and JSON 24, iwinfo 28, core views ~120, theme 16–40, TLS 236. Translations add about 70 KiB per language.

## Backend calls

The browser talks only to `POST /ubus` (JSON-RPC) and `POST /cgi-bin/cgi-upload`. All of these calls were tested against the VM as a user restricted to the ACL below. In the same session, `file.read /etc/shadow` and `file.exec /bin/cat` were refused.

| Page | Calls |
|---|---|
| Login | `session.login`, `session.access` |
| Status | `system.board`, `system.info`, `network.interface.dump`, `file.read /tmp/dhcp.leases`, `n302r-wifi.status` (rpcd exec plugin for 8192cd, to write) |
| Wi-Fi | `uci.get/set wireless`, `uci.apply {rollback: true, timeout: 30}`, `uci.confirm` |
| Network | `uci.get/set network` (wan, wan_dev macaddr, lan) and `dhcp`, apply/confirm |
| System | `uci.get/set system`, `rpc-sys.password_set`, `system.reboot`, `rpc-sys.factory` |
| Firmware | cgi-upload to /tmp/firmware.bin, `system.validate_firmware_image`, `file.exec /sbin/sysupgrade [-n]` |

`/usr/share/rpcd/acl.d/lexwrt.json` defines the group `lexwrt-ui` (the copy is in the report directory). An `/etc/config/rpcd` login with `password '$p$<web user>'` gets that group as read and write.

## Open items

- M4's `/etc/init.d/wifi` needs a procd reload trigger on `wireless`, so that `uci.apply` restarts the radio.
- The `n302r-wifi` rpcd plugin (iwinfo's nl80211 doesn't cover 8192cd), and a read line for it in the ACL.
- sysupgrade support in the rtl8196e target (`platform_check_image` / `platform_do_upgrade` for layout A).

## Rejected

- **LuCI compatibility shim:** a sample of 14 luci-apps all use `form.*` and hand-built DOM, 12 use `ui.*`, and 4 use `network.js`. The shim would turn into LuCI's own framework, which is only 72 KiB on flash.
- **Frontend hosted off the router:** blocked by mixed content and Local Network Access. A service worker needs a secure context, and there is no UI while the WAN is down. Hosted JS would hold a root session. It would save only about 12 KiB.

## Next step

Once M3 has a rootfs: add the six backend packages to `openwrt/n302r.config` and measure. Then add a feed package `lexwrt-ui` (pages, ACL, rpcd login, plugin) and test it with Playwright on T-emu-7's image.
