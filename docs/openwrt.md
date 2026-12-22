# OpenWrt on the N302R (M3, M5)

OpenWrt main (6fb4399f, kernel 6.18.66, the same point release as jnilo1's port) with a new target, `rtl8196e`, and no LuCI. It keeps the stock bootloader and U4/U5's flash layout, and U5's parachute.

```sh
openwrt/image.sh                     # setup + world in the OpenWrt build image (reeve heavy), out/openwrt/*.web.bin
openwrt/image.sh setup               # only assemble the tree at /Volumes/totolink-build/openwrt
EMU_T7_IMAGE=… tests/emu/run.sh t7   # T-emu-7 on the image
```

## M5: the space work

M5 is M3's image on a new base plus every measured space gain of the space plan (branch space-plan) that is neither zero nor lossy: the OpenWrt core stays complete (IPv6, nftables/fw4, dnsmasq, odhcpd, dropbear, rpcd, Wi-Fi, the parachute). `openwrt/image.sh` builds it by default; M3 is `BASE=main` on the m3 branch.

### Base

openwrt-25.12 at v25.12.7 (9b2171e9) with the parts the 6.18 kernel forces from main at e8dd3e1e: `target/linux/generic` (kernel-6.18, config-6.18, backport/pending/hack-6.18, files), `package/kernel/linux` and `include/netfilter.mk` (6.18's module names and dependencies: 25.12's kmod-nf-flow lacks the nf_tables dependency 6.18 has). Linux 6.18.68. Everything else is 25.12's: gcc 15.2, binutils 2.45, musl 1.2.5 (jnilo1's Lexra patch for 1.2.6 with the crtn.s hunk rebased onto 1.2.5's `j $ra`), userland. `CONFIG_SIGN_FIRMWARE` doesn't exist in 25.12, so the config check skips symbols a base doesn't know. Same packages as M3 but `ucode-mod-digest` (not in 25.12). It's a hybrid OpenWrt doesn't ship.

### Layout

One cs6c section holds the kernel and the squashfs back to back; `mtdsplit_cs6c` finds the squashfs (4 KiB steps) and splits `firmware` into `kernel` and `rootfs`. The bootloader skips its rootfs check for cs6c, so there's no v3 stub and no kernel size limit (emulator proof: TFTP AUTOBURN writes it, the stock stage 2 boots it, `xs6c` lands in download mode).

| Flash | Partition | What |
|---|---|---|
| 0x000000–0x00ffff | boot (mtd0, ro) | bootloader, hw settings with the RF calibration at 0x6000, COMPCS at 0xc000 |
| 0x010000–0x05ffff | rootfs_data (mtd1) | the jffs2 overlay, as on M3 |
| 0x060000–0x3fffff | firmware (mtd2) | cs6c header (para's magic) at 0x60000, then the kernel; split into kernel (mtd3) and rootfs (mtd4, squashfs at the next 4 KiB step) |
| up to 0x3f7fff | (in firmware) | free space for the image to grow |
| 0x3f8000–0x3fffff | (in firmware) | the flash log (32 KiB, para) |

The stock flatfs (0x3e0000–0x3fffff, stock's settings) is part of the free space and the log; see "Back to stock" for putting it back.

**rootfs_data stays at 0x10000–0x5ffff.** No install writes it (TFTP writes from 0x60000), so the overlay survives image updates; it doesn't move with the image size; and every byte the space work frees goes to the image. Moving it behind the squashfs (mtdsplit's usual place) would make every image size change a factory reset, and the stock web pages' region would be wasted.

### What M5 changes

Saved bytes are flash, against M3 as flashed (122e0de3: kernel section 1,124,770 B, squashfs 2,402,444 B, 83,828 B left before its flatfs). Squashfs steps are measured by taking each step back out of M5's rootfs and recompressing (`measure.sh`); kernel steps by compressing with and without.

| Step | What | Saved vs M3 (B) |
|---|---|---|
| 0 | the 25.12 base (above), against M3's build of 12 Dec (squashfs 2,399,180 B): kernel +3,584, squashfs −76,780 | 73,196 |
| 1 | cs6c layout (no v3 stub, no kernel slot): the slot's 54,878 B slack with M3's log, the 4,096 B stub, less 3,645 B of header and squashfs alignment | 55,329 |
| 2 | every kmod built in: JFFS2, overlayfs, IPv6, bridge, 8021q, netfilter/nftables, rtl8192cd (in the kernel tree, `patches-6.18/953`); `0002-rtl8196e-ipv6-as-module` dropped: squashfs −741,812, kernel +533,859 (the kernel's growth less steps 4 and 5) | 207,953 |
| 3 | musl at -Os (`openwrt/patches/0003`) | 41,708 |
| 4 | rtl8192cd without MP_TEST (factory test mode, `iwpriv mp_*`), the driver's sections LZMA'd with and without | 8,806 |
| 5 | kernel LZMA `-d23 -lc3 -lp2 -pb2 -fb273 -mc1000` (`patches-6.18/954`) | 26,815 |
| 6 | LTO + gc-sections on odhcpd, odhcp6c, rpcd, ubus, netifd (`openwrt/patches/0004`) | 1,484 |
| 7 | BusyBox without brctl, mkswap, swapon/off, switch_root, fsync, resize, chroot | 4,152 |
| 8 | the stock flatfs joins the free space; the 32 KiB flash log moves to 0x3f8000 | 98,304 |
| | the rest: M3's later changes (in both images: wifi-import, para's button-at-boot log), and steps 2, 3, 6 and 7 saving 176 B less together than one by one | 2,356 |
| | **total** | **520,103** |

M5 (image 2): kernel 1,626,688 B, squashfs 1,534,152 B, image 3,164,389 B, **603,931 B (589.8 KiB) free** before the log, against M3's 83,828 B. rootfs_data (320 KiB) comes on top, as on M3. What fits in it:

| | Flash | Left |
|---|---|---|
| uhttpd + kiln (n302r profile, ka and de), UPnP and watchcat: image 3, built and tested (below) | 419,764 B | 184,167 B |
| the same without miniupnpd and watchcat (measured on the kiln 0b6a010 build) | 351,652 B | 252,279 B |
| minimal LuCI (status/network/system/firewall, no TLS; docs/webui.md, not built) | ~396 KiB | ~194 KiB |
| full LuCI without TLS (~440 KiB, not built) | | ~150 KiB |
| full LuCI with TLS (676 KiB) | | doesn't fit (86 KiB over) |

Skipped: the plan's zero items (squashfs BCJ, XZ kernel, squashfs tuning, nftables/ucode/locale) and its lossy ones (8 MiB chip, smaller log, BusyBox diagnostics, client modes, urngd, dnsmasq features). `hwclock` stays, as `/etc/init.d/system` runs it. `CONFIG_MODULES` stays on.

### M5 + kiln (image 3)

M5 plus the kiln web UI on uhttpd (port 80), with the ka and de language packs, UPnP (miniupnpd-nftables) and watchcat with their kiln pages. No package manager. Built from kiln 8b87946 (main, with #53: ubus batching, `kiln snapshot`, the login memory gate and uhttpd limits for 64 MiB and less), packages-25.12 68f46d5 and luci-25.12 f868ae9 on OpenWrt v25.12.7 with Linux 6.18.68, with rtl8196e-linux main 158f607 and its I-MEM policy (21 Dec): sha256 6a7145ec…, kernel 1,614,272 B, squashfs 1,949,816 B, image 3,567,765 B, 200,555 B free before the flash log. (On rtl8196e-linux v1.2.0: sha256 9295b49b…, kernel 1,614,032 B, image 3,567,745 B. On 6.18.67: sha256 ac4bbefe…, kernel 1,612,912 B, image 3,563,665 B. On 25.12.6+ with packages 40286ea and luci a82301f: sha256 3161842c…, image 3,562,105 B. On v1.0.1: sha256 66c641e5…, kernel 1,611,664 B, image 3,562,097 B. Before: kiln ecc90b7, 14 Dec, sha256 39ed9f40…, image 3,584,153 B.)

```sh
openwrt/kiln/feed.sh KILN PACKAGES_25_12 LUCI_25_12   # out/kiln-feed: kiln with openwrt/kiln/n302r-m5.json, LuCI 25.12's rpcd-mod-luci, miniupnpd and libcap-ng from packages 25.12
DOCKER_ARGS='-e KILN=1' openwrt/image.sh              # out/openwrt-kiln/*cs6c.bin
```

- The profile (`openwrt/kiln/n302r-m5.json`) is based on Kiln's Standard tier (41718a3), with LED support and the DSL card omitted via `omitModules` without luci-app-package-manager: there is no opkg/apk on the image, so the page would have nothing to drive.
- kiln ecc90b7 or later is needed: older kilns list the Overview's cards and the LED triggers through rpcd's `file list`, which finds nothing on the image (kiln bundles those modules), so those pages stay empty.
- rpcd carries kiln's exec fix: `feed.sh` copies `backend/patches/rpcd/0002-…` from the kiln checkout to `out/kiln-rpcd/`, and `build.sh` puts it in `package/system/rpcd/patches/` for KILN=1 builds only. 25.12's rpcd (d99f703) already has kiln's 0001 (upstream 26dba52). Without 0002, an exec plugin call whose child leaves a process behind can crash rpcd (kiln's docs/rpcd-backend.md).
- rpcd-mod-luci comes from LuCI 25.12: kiln's copy is 24.10's, whose CMake minimum fails 25.12's CMake 4.
- Wi-Fi on kiln's pages (Overview's Wireless and Associated Stations, Dashboard, Wireless, Clients): libiwinfo sees no device on rtl8192cd (no nl80211, and its wext backend doesn't match it), and netifd registers `network.wireless` only with a wireless handler, which `/sbin/wifi` replaces. So `feed.sh` puts two ucode rpcd plugins into the kiln package and drops rpcd-mod-iwinfo and libiwinfo: kiln's own `iwinfo` for rtl8192cd (`backend/rpcd/iwinfo`, the one kiln's BusyBox route ships: `info`, `assoclist` from `/proc/wlan0/{mib_all,mib_auth,stats,sta_info}`, `scan` and `freqlist` from `iwlist`) and `openwrt/kiln/network.wireless` (`status` in netifd's shape from /etc/config/wireless, radio0's first wifi-iface as `wlan0` while it is up). Both only read files when called: no daemon, no polling. LuCI's ACLs in the kiln package already grant these iwinfo calls; rpcd calls `network.wireless` itself.
- uhttpd builds against ustream-ssl, whose mbedtls variant needs libmbedtls; both are selected `=m` (built, not installed), so the image has no TLS and the build has no race.
- Nothing of the N302R hardware had to go: with UPnP and watchcat, 184,167 B stay free. Dropping rpcd-mod-iwinfo and libiwinfo for the two ucode plugins (2,696 and 736 B xz'd) is most of the 22,696 B gained over 224d5edd.

What UPnP and watchcat cost in image 3 (kiln 0b6a010 build; their packages' files taken out of the rootfs, recompressed): miniupnpd-nftables with libcap-ng and libuuid 81,444 B, watchcat 3,844 B, both 85,468 B; their kiln pages 5,580 B. Without them image 3 would have 252,279 B free.

T-emu-9 (`T9_kiln`, image `EMU_T9_IMAGE`) runs T-emu-7's tests on image 3 and adds 9u: kiln's page and app.js from uhttpd on port 80, and with a root password set over ssh a ubus session login through `/ubus` reaches rpcd (`system board`), a wrong password doesn't; rpcd's `file list` of the Overview's include directory answers not found while the served app.js carries the eight cards and kiln's own listing for them. 9v brings wlan0 up as T-emu-7w does, then over `/ubus` `luci-rpc getWirelessDevices` has radio0 up with wlan0 and the imported SSID, and `iwinfo assoclist` answers (the port's not-found, as the emulator has no /proc/wlan0; under rpcd that comes back as status 0 with `{"__ubus_status": 4}`, since rpcd's exec plugins can't set a status: only kiln's BusyBox bridge maps it; `devices`, which LuCI's ACLs don't grant, lists none over ssh); the installed iwinfo also runs on kiln's fixtures, a stock N302R's /proc/wlan0 with two stations, and must give kiln's expected `info` and `assoclist`.

### Image 3 on the unit (13–14 Dec, sha256 224d5edd…)

- Boot times from power-on: LAN up (stage 2) after about 208 s, dropbear (stage 3) 216 s, Wi-Fi start 360 s. Plan logins and the 900 s deadline around that: about 11 minutes are left for the first ssh login once dropbear answers.
- Wi-Fi failed closed with `wifi: failed: set_mib disable_txpwrlmt` (this 8192cd has no such MIB, fixed in /sbin/wifi). Without that line wlan0 came up RUNNING, WPA2 (encmode 4, psk_enable 3, wpa2_cipher 8) with H601's wlan MAC as its BSSID.
- n302r-para's loops forked ~31 times a second (CPU 71 % sys, 0 % idle) long after the disarm; now it idles after the disarm (see the parachute section).
- **watchcat reboots the router every 6 h when the WAN is down.** Its default config (watchcat's own, kept as shipped) is `ping_reboot` to 8.8.8.8 with a 6 h period (`watchcat.sh ping_reboot 21600 30 8.8.8.8`): with no WAN cable, or no route to 8.8.8.8, it reboots at about 6 h of uptime, every 6 h. Each reboot arms the parachute again, so without an ssh login within 900 s the router lands in download mode. Leave the WAN connected, or change or remove the watchcat section (System › Watchcat in kiln, or `uci delete watchcat.@watchcat[0]; uci commit watchcat; /etc/init.d/watchcat restart`).

### Image 4 (image 3, polished)

sha256 40e071ea…, 207,919 B free. Image 3 with what the unit showed, built the same way (`DOCKER_ARGS='-e KILN=1' openwrt/image.sh`) from kiln 03d0567 (main, #1–#7), packages-25.12 40286ea and luci-25.12 a82301f. Items marked *provisional* wait for the maintainer's confirmation.

- **Parachute:** arms only on the first boot of a new image, until its first login (decided 14 Dec; "The parachute" below). A kiln login disarms too.
- **First login** (*provisional*): root's password is stock's web admin password, imported at first boot ("Root login"); a RELEASE=1 image without a key and without that password leaves root empty, as stock OpenWrt does.
- **watchcat** (*provisional*): no default rule, and while the WAN port has no carrier no rule counts a failure, so an unplugged cable never reboots the router (`openwrt/kiln/feed.sh` patches watchcat.sh).
- **Defaults** (*provisional*, `95_n302r_defaults`): hostname `n302r`, time zone Asia/Tbilisi; uhttpd without its HTTPS settings (the image has no TLS); no gpio_switch, no packet steering.
- **Boot** (*provisional*): Wi-Fi starts at S21 instead of S99 (its 30 s delay stays), the kernel logs at loglevel 4, and `/etc/openwrt_release` says 25.12-n302r.4. The image file keeps its old name.
- **kiln:** the image map has fw3 and no LEDs (the N302R exposes none), so the LED pages are gone; the login page links "Recovery and factory reset" below; kiln's version shows the kiln commit.
- **Pruned:** urandom-seed (urngd seeds the crng; the image has no cycle counter), dnsmasq without TFTP, dumpfile and loop detection (`openwrt/patches/0005`, *provisional*), BusyBox less, seq, nc and time (*provisional*; cmp stays, the flatfs restore runs it), IPv6 multicast routing and mtdsplit's EROFS root in the kernel.

| | image 3 (39ed9f40) | image 4 | change |
|---|---:|---:|---:|
| kernel | 1,626,544 | 1,617,744 | −8,800 (IPV6_MROUTE, MTD_SPLIT_EROFS_ROOT) |
| squashfs | 1,953,916 | 1,942,452 | −11,464 |
| image | 3,584,153 | 3,560,401 | −23,752 |
| free before the flash log | 184,167 | 207,919 | +23,752 |

**Open: kiln's crawl can stall the box.** kiln's `scripts/dev-crawl.ts` (every page, 6 s each) against image 4 in the emulator, three runs: one completed (`32/33 menu entries reachable and error-free`; the one is Status › nftables, whose iptables-save/ip6tables-save 404s LuCI expects on fw4), one got connection resets from port 80 and a page that never loaded while ssh still answered, and one left the box answering no TCP at all, ssh included, until the end of the run. No OOM, no reboot, no segfault in dmesg or syslog; MemAvailable stayed about 9 MB and the load under 1, but syslog shows the box silent for minutes at a time. The real unit did the same on image 3 (no TCP for 26 minutes after one crawl). The cause is still open; a user clicking through pages is far slower than the crawl.

Tests added for image 4: T-emu-7q (and 9q on kiln): after the login the accept record is in flash, a reboot comes up unarmed with no deadline, and a record for another image arms again. 9x: with a fake admin password in the synthetic COMPCS, a `/ubus` session login with it works without any ssh, disarms and writes the record; ssh takes it too, and it is in no log or console.

The squashfs change by item, each file group xz'd on its own (so roughly): dnsmasq −5,172, BusyBox's four applets about −4,300 (five −4,804; cmp came back, +500 squashfs), kiln 03d0567 (smaller i18n, no LED pages) −2,212, urandom-seed −1,872, LuCI 25.12's rpcd-mod-luci about −1,000; the new scripts (parachute record, password import, defaults, watchcat's carrier check) add about 2 KB.

### LEDs and extras (on image 4)

- **CPU LED:** a `gpio-leds` node for A6 (active low) in the board DTS gives `/sys/class/leds/cpu`, with the timer, heartbeat, default-on, netdev and activity triggers built in. GPIOLIB and gpio-rtl819x were already in. kiln's image map has `/sys/class/leds` again, so its LED page is back, and `/etc/init.d/led` (base-files) applies its `system` led sections.
- **The parachute** drives the LED through `/sys/class/leds/cpu/brightness` (devmem on kernels without it) and, after the disarm, hands it to `/etc/init.d/led` when a led section exists. So only one writer drives the pin: gpio-mmio keeps its own copy of the data register, and a devmem write behind its back was undone on its next write. devmem still sets the pin mux and reads the reset button.
- **Kernel:** `CONFIG_PRINTK_TIME` (dmesg timestamps).
- **BusyBox:** `nc` and `less` are back.

| | image 4 | + LEDs and extras | change |
|---|---:|---:|---:|
| kernel | 1,617,744 | 1,625,024 | +7,280 |
| squashfs | 1,942,452 | 1,948,288 | +5,836 |
| image | 3,560,401 | 3,574,429 | +14,028 |
| free before the flash log | 207,919 | 193,891 | −14,028 |

With the Wi-Fi fix below (`hotplug.d/iface/30-wifi`), the image as built (sha256 fe35b113…) has 193,751 B free: squashfs 1,948,428 B, kernel 1,625,072 B.

**Wi-Fi restarted once after the first login** on image 4 (unit, 14 Dec: `263.94 DISARMED`, then `272.21 wifi: start 8192cd` while wlan0 had been RUNNING since 232.94, and wlan0's link down for about 17 s). `/etc/init.d/wifi` reloaded, driver down and up, on every interface event of the LAN. procd runs its trigger scripts one at a time and runs a queued one again if another event arrives meanwhile, so the boot's LAN events gave a second restart once the slow queue got to it; the login only came at the same time. The same reload also cut the 30 s boot delay short. Now only a change to /etc/config/wireless restarts Wi-Fi, and `hotplug.d/iface/30-wifi` puts wlan0 back into a bridge an ifup rebuilt. In the emulator, with wlan0 up: two LAN updates (`ubus call network.interface.lan set_data`) and an `ifup lan` started the driver 3 times before the fix and 0 times after, with wlan0 back in br-lan (T-emu-7y).

Each item on its own, built on image 4 (KILN=1). The kernel grows in 4 KiB steps, since the squashfs starts on the next 4 KiB boundary after it:

| Item | kernel xz | squashfs | free |
|---|---:|---:|---:|
| LED class, gpio-leds and the five triggers | +7,264 | +172 | −8,364 |
| kiln's LED page | | +2,840 | −2,840 |
| `PRINTK_TIME` | +224 | | −4,296 alone, 0 with the LEDs (same 4 KiB step) |
| BusyBox `nc` and `less` | | +3,008 | −3,008 |

### Install (TFTP)

The image is `out/openwrt/openwrt-rtl8196e-generic-totolink_n302r-plus-squashfs-cs6c.bin`; `python3 -I tools/webimg.py IMAGE backup/mtd0.bin backup/mtd1.bin backup/mtd2.bin` checks the layout. The stock web upgrade can't take cs6c (it only writes cr6c/r6cr), so every install is TFTP:

1. Download mode: from M3/M5/U6 `para arm && reboot -f` (or the reset button held 5 s); from stock, reset held at power-on.
2. From the Mac, static 192.168.1.x on a LAN jack: `tftp 192.168.1.6`, `binary`, `put IMAGE`. AUTOBURN writes the section at 0x60000 and reboots (T-emu-7f).
3. As on M3: login with the key (image 4: or root's password, by ssh or kiln) within 900 s, or the deadline sends it back to download mode. From image 4 only the first boot of a new image is armed.

### Back to stock

Stock's recovery (`backup/recovery-cr6c-r6cr.bin`) writes 0x60000–0x370002 and leaves the flatfs region alone, where M5 kept its log (and its image, if it grew past 0x3e0000). So first put the flatfs back, from the running M5:

```sh
tools/n302r-restore-flatfs.sh backup/mtd2.bin     # checks size and sha256, writes 0x3e0000-0x3fffff, reads it back, reboots armed
tftp 192.168.1.6  # binary, put backup/recovery-cr6c-r6cr.bin
```

The script stops n302r-para (no log line lands in the restored block), arms, writes the backup at the firmware partition's offset 0x380000 with `mtd -p`, compares the read-back and reboots into download mode. T-emu-7r runs exactly that and boots stock with its flatfs byte for byte. If M5 doesn't boot any more: TFTP the recovery file, then write `backup/mtd2.bin` to 0x3e0000 from any system that can write that region (untested). Stock on a blank flatfs: see T-emu-7s.

## Layout (M3)

The layout is (A), the one U4 and U5 use: the stock web upgrade takes the `.web.bin` as is (tools/webimg.py checks it), and the unit's own boa/fwd wrote that layout byte for byte in T-emu-4.

| Flash | Partition | What |
|---|---|---|
| 0x000000–0x00ffff | boot (ro) | bootloader, hw settings with the RF calibration at 0x6000 |
| 0x010000–0x05ffff | rootfs_data (mtd1) | the jffs2 overlay (5 × 64 KiB), where stock keeps its web pages (see below) |
| 0x060000–0x17ffff | kernel (mtd2) | cr6c + zboot kernel, at most 0x118000; para's magic at 0x60000, the flash log at 0x178000 |
| 0x180000–0x180fff | (none) | the v3 stub that the bootloader's rootfs check wants |
| 0x181000–0x3dffff | rootfs (mtd3, ro) | squashfs v4 |
| 0x3e0000–0x3fffff | (none) | stock flatfs, untouched |

Layout (B), our cr6c at 0x180000 behind a w6cg section at 0x60000, also boots: the stock stage 2 found and started it in the emulator (plan M3, 12 Dec). It isn't a way out of the kernel limit though: the kernel and the squashfs together don't fit from 0x180000 to flatfs, and a recovery would rewrite the flash log. A kernel section past 0x180000 is out too, since boa writes cr6c to mtdblock0.

## The overlay and the stock web pages

The kernel and the squashfs leave about 82 KiB before the stock flatfs, at most one whole 64 KiB block, so the jffs2 overlay takes the region where stock keeps its web pages (the w6cg section, 0x10000–0x60000). Neither the stock web upgrade nor the bootloader's TFTP writes it, so after an install it still holds stock's pages: `/lib/preinit/79_n302r_rootfs_data` replaces them with the jffs2 marker on the first boot, fstools formats the overlay at the end of that boot, and until then the overlay is tmpfs.

What that costs: a TFTP restore of stock firmware boots stock without its web UI. Installing OpenWrt or U6 again over TFTP, the parachute, the flash log and download mode don't use the pages. To put them back from the unit's backup (from OpenWrt, U6, or any system with `mtd`):

```sh
dd if=backup/mtd0.bin bs=64k skip=1 count=5 > web.bin                  # on the Mac: 0x10000-0x5ffff of the backup
scp web.bin root@192.168.1.1:/tmp/ && ssh root@192.168.1.1 'mtd write /tmp/web.bin rootfs_data && reboot'
```

That also ends the overlay (OpenWrt's settings); the next OpenWrt boot sees the pages and starts a fresh one.

## Build

- `openwrt/build.sh` runs in `totolink-openwrt-build` (openwrt/Dockerfile) with the build volume at /w and the repo at /r. It clones OpenWrt into /w/openwrt and applies `openwrt/patches/` (the `lx4380` CPU type: `-march=lx4380`, and gcc configured `--with-arch=lx4380`). Then it assembles `target/linux/rtl8196e` from `openwrt/target/linux/rtl8196e`, jnilo1's patches-6.18 and files-6.18 (jnilo1.pin) and `toolchain/kernel/patches`.
- The toolchain is OpenWrt's own (binutils 2.45.1, gcc 15.3, musl 1.2.6) with jnilo1's Lexra patches and ours (toolchain/patches: no lwl/lwr/swl/swr, no rdhwr) dropped in, and gcc configured `--with-arch=lx4380`.
- Kernel config: jnilo1's config, `toolchain/kernel/modules.config`, `toolchain/kernel/trim.config`, then `openwrt/kernel.config`. OpenWrt's generic config and its kmods override them. TRIM_UNUSED_KSYMS stays on, with `toolchain/kernel/ksyms-8192cd.txt` as the whitelist for M4's out-of-tree driver.
- The DTS is U5's board file included as a .dtsi, with OpenWrt's command line (procd as init).
- The image's own files come from `openwrt/image.sh`: root's ssh key, nothing else. No build step reads the Keychain, and nothing secret is in the image or the repo (the maintainer's decision, 13 Dec): no login password (U5's stock web UI user is gone) and no Wi-Fi key. The Wi-Fi settings come from the unit's own flash at first boot, see "Wi-Fi after the flash". The dropbear host key is kept in out/openwrt/hostkey across builds (known_hosts next to it), and each build gets a fresh seedrng seed.
- Packages: OpenWrt's defaults for a router (procd, netifd, fw4/nftables, dnsmasq, odhcpd, odhcp6c, uci, ubus, dropbear, urngd, …) without ppp and apk (Deviations), plus rpcd, n302r-parachute and M4's Wi-Fi. No web UI: kiln doesn't fit (the maintainer's decision, 13 Dec), and the stock web pages' region is the overlay.

## Deviations from stock OpenWrt

Everything else is as upstream ships it.

| What | Why |
|---|---|
| OpenWrt 25.12 userland with main's kernel parts (`target/linux/generic`, `package/kernel/linux`, `include/netfilter.mk`) | the 6.18 kernel needs them ("Base", M5 step 0) |
| gcc without OpenWrt's `300-mips_Os_cpu_rtx_cost_model.patch` | With it, `-Os` uses the Lexra tuning costs: +28 % code (tcp_input.o 62 KB vs 48 KB), and the kernel was 1.41 MB for a 1.12 MB slot |
| musl at `-Os` (`openwrt/patches/0003`); LTO and gc-sections on odhcpd, odhcp6c, rpcd, ubus and netifd (`openwrt/patches/0004`) | flash: 41,708 and 1,484 B (M5 steps 3 and 6) |
| kernel LZMA `-d23 -lc3 -lp2 -pb2 -fb273 -mc1000` (`patches-6.18/954`); `CONFIG_ZBOOT_LOAD_ADDRESS=0x0` (auto) | 26,815 B (M5 step 5); the bigger kernel overlaps trim.config's fixed 0x80500000 |
| no kmods at all, `/proc/modules` empty: IPv6, the bridge, 802.1Q, JFFS2 (with LZMA), overlayfs, netfilter/nftables and rtl8192cd are built in; M3's kmod-n302r-ipv6/-bridge/-jffs2/-overlay and `openwrt/patches/0002` are gone | 207,953 B (M5 step 2: no relocations, symbol tables or strings per module); new drivers mean a new image (there's no package manager on it anyway) |
| rtl8192cd built in, started by `/sbin/wifi` through `/sys/module/8192cd/parameters/start`, without its factory test mode (`MP_TEST`) | built in it would otherwise probe at boot, before the LAN and ssh; MP_TEST 8,806 B (M5 step 4) |
| dropbear with Ed25519 (`CONFIG_DROPBEAR_ED25519`) | SMALL_FLASH targets build it RSA-only; root's key and the host key are Ed25519, as on U5. A few KB |
| `/dev/mem` on (`CONFIG_KERNEL_DEVMEM`; stock has it off) | n302r-para reads the reset button and sets the CPU LED's pin mux through BusyBox devmem, as U5/U6 did; without it the 5 s hold silently doesn't run |
| the CPU LED is the kernel's (`gpio-leds`, `/sys/class/leds/cpu`), with the timer, heartbeat, default-on, netdev and activity triggers built in, no ledtrigger packages | no kmods ("LEDs and extras"); 8,364 B |
| no `GPIO_SYSFS`, no `GPIO_CDEV` (no `/sys/class/gpio`, no gpiochip device) | nothing uses them (trim.config); not measured on their own |
| no input layer, gpio-keys or gpio-button-hotplug | the parachute reads the reset button ("Factory reset"); not measured on their own |
| `CONFIG_INOTIFY_USER` on | procd watches /etc/hotplug.d; jnilo1's config had it off |
| `CONFIG_VLAN_8021Q=y` with `BRIDGE_VLAN_FILTERING` | netifd creates br-lan with IFLA_BR_VLAN_FILTERING, which a kernel without it refuses; jnilo1's config had VLAN off |
| eth0's MAC is set in preinit (`06_n302r_eth0_mac`), not by netifd | preinit brings eth0 up for failsafe first, and rtl8196e-eth refuses a MAC change while it's up (U6) |
| `KERNEL_DEBUG_FS`, `KERNEL_MAGIC_SYSRQ`, `KERNEL_SECCOMP`/`USE_SECCOMP` off | debug helpers, and procd's seccomp jails; MAGIC_SYSRQ alone would cost a 4 KiB step, 4,300 B |
| no IPv6 multicast routing (`KERNEL_IPV6_MROUTE`), no mtdsplit EROFS root | no routing daemon on the image, and the root is squashfs; 8,800 B of kernel together (image 4) |
| rootfs_data is a fixed partition over the stock web pages (0x10000–0x60000), not mtdsplit's | after the kernel and the squashfs (2,402,444 B on 13 Dec) about 82 KiB is left before flatfs, one 64 KiB block at best: too small for an overlay |
| n302r-parachute | the one intended addition: arm in preinit, disarm on login, deadline, reset button, flash log |
| n302r-wifi-import | the stock Wi-Fi settings from the boot partition at first boot, so no key is in the image or the repo; an 8 KB helper and a uci-defaults script |
| no ppp, ppp-mod-pppoe (and their kmods) | the maintainer's ISP is DHCP with a MAC binding; pppd + kmods ~380 KB unpacked |
| no on-device package manager (apk-mbedtls, ca-bundle, libustream-mbedtls, uclient-fetch, so no mbedTLS), nor its database (/lib/apk, removed before mksquashfs) and usign (`SIGNED_PACKAGES` off) | ~1.2 MB unpacked, the database and usign another 37 KiB; packages come in by rebuilding the image (`openwrt/image.sh`, or ImageBuilder) |
| no TLS: uhttpd serves HTTP only, without its HTTPS settings (`95_n302r_defaults`) | the smallest working mbedTLS would cost 126,252 B; HTTPS waits for a memory analysis |
| no wpad/hostapd | the rtl8192cd driver does WPA2-PSK itself (`iwpriv set_mib`); M4's wifi-rtl8192cd replaces wifi-scripts |
| no urandom-seed | the parachute's seedrng (preinit 85) seeds and credits the crng; 1,872 B (image 4) |
| dnsmasq without its TFTP server, `--dumpfile` and loop detection (`openwrt/patches/0005`) | the N302R's config uses none of them; 5,172 B (image 4) |
| BusyBox without brctl, mkswap, swapon/off, switch_root, fsync, resize and chroot | no script calls them: no swap, no initramfs, netifd makes bridges over netlink; 4,152 B (M5 step 7) |
| BusyBox without seq and time | no script or kiln page calls them; with less and nc (back since "LEDs and extras", 3,008 B) the four cost about 4,300 B, so these two about 1,300 B |
| no sysupgrade image | the stock bootloader can't boot OpenWrt's layout; upgrades go through TFTP (cs6c) |

## The parachute (openwrt/feed/n302r-parachute)

- `/lib/preinit/05_n302r_para`: first thing in preinit, stage 1. **From image 4 it arms only an image nobody has logged in to yet** (decided 14 Dec): `para accepted` compares the accept record, the flash log's last 64 bytes (`N5AC` and the cs6c header's start, burn address and length plus the section's checksum), with the running image. No match (the first boot after a flash, until the first login) arms; a match boots unarmed, with no deadline, so an unattended reboot (power cut, watchdog, a watchcat rule) comes back up on its own. Flashing the same image again counts as accepted. The manual ways into download mode stay: the reset button held 5 s while running, and reset held at power-on. Images 1–3 arm on every boot.
- `/lib/preinit/85_n302r_seedrng`: seedrng credits the build's seed (later boots: the one it saved on the overlay), so dropbear doesn't wait minutes for the crng.
- procd's own watchdog (30 s, fed every 5 s) replaces U5's BusyBox watchdog: a hung procd ends in download mode.
- `n302r-para` (procd service, START=11): stages 2 (lan up) and 3 (dropbear listening), the disarm on the first login, and the 900 s deadline while armed. A login is dropbear's `auth succeeded` in syslog, any case (`Pubkey auth succeeded`, `Password auth succeeded`, and on a RELEASE=1 image with root's empty password `Auth succeeded with blank password`; with root's `*` that one can't happen), or from image 4 a root session in rpcd (`ubus call session list`: a kiln login), so a web-only first login disarms too. The disarm also writes the accept record (`para accept`). Each step goes to /tmp/para.log and, with the dmesg and syslog tails and every Wi-Fi key filtered out, to the flash log at 0x178000.
- The CPU LED (A6) blinks the stage until the login, then stays on (solid from the start if ARM failed). The reset button (A5) held 5 s re-arms and reboots into download mode; it is read every 2 s (every 0.2 s while held), so a press under 2 s may go unseen. After the disarm (or the deadline) n302r-para only watches the button: its loops sleep on a FIFO read instead of forking `sleep`, since every busybox fork costs this CPU dearly (the unit ran ~31 forks/s and 71 % sys with the old loops; T-emu-7g allows under 15 forks in 10 s).
- M4's Wi-Fi calls `n302r-para log "wifi: …"` and `n302r-para stage 4 …`.

### Root login

**From image 4, root's password at first boot is stock's web admin password** (provisional): `/etc/uci-defaults/40-n302r-wifi-import` runs `wifi-import -p`, which reads apmib's `USER_PASSWORD` (0xb7) from the same COMPCS block as the Wi-Fi settings and pipes it into `passwd root`, while root has no password yet. So the owner logs in to kiln (and ssh) with the router password they already know, the image and the repo hold no secret, and the password reaches no log (T-emu-9w). The unit's backup has one (tests/test_wifi_import.py checks that without printing it). Without one (empty, missing or with a control character) root stays as below, and the reason is in the flash log as `wifi: import: root password: …`.

Without an imported password, root is key-only on an image with root's key (the tt-n302r key; /etc/shadow has `*`, so OpenWrt's dropbear, which otherwise lets root in with an empty password, refuses it), and empty, as in stock OpenWrt, on a RELEASE=1 image without a key, so someone can log in at all (LAN and Wi-Fi only: the firewall closes WAN; kiln should then insist on a new password, which is kiln's side). **Set a root password with `passwd` after the first login** if a password login is wanted: from then on dropbear takes the password or the key (RootPasswordAuth on), an empty password is still refused, and a password login disarms the parachute like a key login (T-emu-7a).

### Wi-Fi after the flash

Neither the image nor the repo holds a Wi-Fi key. At first boot `/etc/uci-defaults/40-n302r-wifi-import` runs `wifi-import` (openwrt/feed/n302r-wifi-import), which reads stock's current settings from the read-only boot partition (`COMPCS` at 0xc000: Realtek LZSS, then apmib TLVs; table 0x8065's first row is wlan0) and writes /etc/config/wireless (mode 600) with the stock SSID, WPA/WPA2 mode, cipher, channel and key. M4's `wifi` then brings the AP up WPA2 with the stock key, after reading every setting back from the driver. The key goes only into that file: never to the console, syslog or the flash log (n302r-para filters every uci wireless key out of the flash log too).

It writes nothing and Wi-Fi stays off (wifi-rtl8192cd's default: radio0 disabled) when the stock AP is open, WEP or RADIUS, the key isn't 8-63 characters (or 64 hex digits), or the block doesn't decode; the reason is in /tmp/para.log and the flash log as `wifi: import: …`. Then, after the first login, set it by hand (the key typed, not echoed):

```sh
uci set wireless.default_radio0.ssid=STOCK-SSID && uci set wireless.default_radio0.encryption=psk2+ccmp
read -rs k && uci set wireless.default_radio0.key="$k" && unset k
uci delete wireless.radio0.disabled; uci commit wireless && wifi
```

Tests: tests/test_wifi_import.py (the helper on the Mac: synthetic blocks with a fake key, every refusal, and the unit's backup decoding without printing anything); T-emu-7w (a synthetic COMPCS in the emulated flash; then, with wlan0 a VLAN on eth0 and tests/test_wifi_rtl8192cd.py's iwpriv, which refuses the MIB names our 8192cd lacks, `wifi up` must reach `up` with H601's MAC).

### Recovery and factory reset

kiln's login page links here (the profile's `recovery`). The N302R has no failsafe mode; it recovers through its bootloader:

- **Settings only:** log in and run `firstboot -y` (below). The image stays; root's password and Wi-Fi come from the stock settings again.
- **Download mode (any image):** hold reset for 5 s while it runs (tested on the unit), or hold reset while powering on (the bootloader's own path, works in the emulator, not yet checked on the unit: morning checklist 6). The bootloader answers TFTP on 192.168.1.6; put an image there as in "Install (TFTP)": this one again, another OpenWrt image or stock's recovery file ("Back to stock").
- **A new image** is armed until its first login: without a login (ssh or kiln) within 900 s it returns to download mode by itself.

### Factory reset

`firstboot -y` (or `firstboot -y && reboot`, the stock idiom): the image's `/sbin/firstboot` is base-files' with `-r` added, so fstools' factoryreset erases the overlay's files and reboots by itself (T-emu-7g).

Why: after the reset erases the files, every path under /etc returns ESTALE until the next boot, so musl's loader can't read `/etc/ld-musl-mips-sf.path`, falls back to an empty library path, and nothing that needs libgcc_s starts (busybox included, so `reboot`, the parachute's button and its deadline too). **Root cause open**: stock OpenWrt's own reset button runs `factoryreset -y && reboot &`, so stock presumably doesn't go stale; JFFS2 xattrs as in stock didn't change it. Called directly, `factoryreset -y` or `jffs2reset -y` without `-r` usually still leaves the box in that state (every emulator run until 13 Dec afternoon; one slower run rebooted fine, so it's timing-dependent): one power cycle boots it clean with defaults (T-emu-7p accepts either), so it's never a brick.

The other reset paths:

| Path | On this image |
|---|---|
| reset button | no factory reset. The kernel has no input layer (no gpio-keys, no button-hotplug), so OpenWrt's /etc/rc.button/reset never runs; only the parachute reads A5: held 5 s at any time after the kernel's hand-off re-arms and reboots into download mode, held at power-on keeps the bootloader in download mode. Para wins at every hold time |
| `sysupgrade -n` | does nothing: sysupgrade stops with "Firmware upgrade is not implemented for this platform" before touching the flash (installs go through the `.web`, see Install) |
| `firstboot -y` | resets and reboots (above) |
| `factoryreset -y` / `jffs2reset -y` without `-r` | resets, then one power cycle (T-emu-7p) |

## Install (from U6, no UART)

Flash only with the maintainer's go via main. The image is `out/openwrt/openwrt-rtl8196e-generic-totolink_n302r-plus-squashfs-web.bin` (sha256 in the build log and the report); `python3 -I tools/webimg.py IMAGE backup/mtd0.bin backup/mtd1.bin` prints `bootloader layout OK`. Before the first install keep `backup/mtd0.bin` at hand: it holds the stock web pages that rootfs_data replaces (see above).

1. Over ssh on U6: `para arm && reboot -f`. The bootloader lands in download mode on 192.168.1.6 (or: reset held 5 s on U6, or reset held at power-on on any system).
2. From the Mac on a LAN jack, static 192.168.1.x: `tftp 192.168.1.6`, `binary`, `put IMAGE`. AUTOBURN writes cr6c at 0x60000 and the squashfs at 0x180000 and reboots (T-emu-7f). The flatfs at 0x3e0000 and the boot block stay.
3. First boot: preinit arms (CPU LED blinks stage 1), turns the web pages' region into deadc0de, and fstools formats the jffs2 overlay. ssh `root@192.168.1.1` with the tt-n302r key within 900 s, or the deadline sends it back to download mode on .6 and step 2 repeats with whatever image is wanted (U6, stock recovery or OpenWrt).
4. A laptop: drop any permanent neighbour entry for .1 first, as for U6.

The way back: `para arm && reboot -f` (or the reset button held 5 s) from OpenWrt, then the U6 `.web` or `backup/recovery-cr6c-r6cr.bin` over TFTP, then the pages from `backup/mtd0.bin` as above. If stock doesn't answer within two minutes of the TFTP write (CPU LED and switch LEDs cycle every ~20 s: its watchdog resetting it), pull the power for 10 s: in the emulator, stock written back after OpenWrt hung after its switch setup on every warm boot in one of two runs and came up at once from a cold start (T-emu-7d; cause open, state from OpenWrt surviving a warm reset).

### Morning checklist (on the unit, after the login)

| # | Check | Command | Expect |
|---|---|---|---|
| 1 | disarmed | `para status; cat /tmp/para.log` | `cr6c`, stages 1-3, `DISARMED` |
| 2 | overlay | `mount \| grep overlay; df -k /overlay` | `/dev/mtdblock1 on /overlay type jffs2`, about 96 KiB free |
| 3 | MACs | `cat /sys/class/net/eth0/address /sys/class/net/br-lan/address` | H601's nic0Addr twice, e.g. `00:00:5e:00:53:02` |
| 4 | Wi-Fi fails closed or comes up encrypted | `grep wifi: /tmp/para.log`; a phone scan | `wifi: import: stock SSID and WPA key imported …` (or the reason it refused), then either the MIB read-back line and **WPA2 Personal**, BSSID H601's wlan MAC, or `wifi: failed …` and no AP at all. Never an open AP. A `Can't kmalloc for rtl8192cd_hw` in dmesg (seen once in the emulator) means the 105 KB block wasn't there: Wi-Fi stays off |
| 5 | NAT | from the Mac on LAN: `ping 1.1.1.1`, `curl -sI https://example.com` | answers through eth1 (WAN by DHCP; the ISP's MAC clone below only when switching the line) |
| 6 | reset held at power-on | power off, hold reset, power on, keep holding 5 s, release; `ping 192.168.1.6` | **.6 answers** (the bootloader's download mode, independent of OpenWrt). Power-cycle without the button to boot OpenWrt again |
| 7 | reset held 5 s while running | hold reset 5 s | reboot into download mode, .6 answers |
| 8 | the flash log | `tail -c 32768 /dev/mtdblock2 \| strings \| head -n 3` | `N5LG 1/8` and the stage lines |

## WAN MAC (ISPs that bind the line to a MAC)

Some ISPs bind the line to one MAC: its DHCP answers only the registered address. The WAN jack is eth1, with its own device section `network.wan_dev`, and `macaddr` is unset by default (eth1's own MAC). To switch the line over from another router, clone the MAC registered with the ISP:

```sh
uci set network.wan_dev.macaddr=AA:BB:CC:DD:EE:FF && uci commit network && ifup wan
```

Only one device may use that MAC on the line at a time, so take the old router (or a computer's spoofed MAC) off the line first.
