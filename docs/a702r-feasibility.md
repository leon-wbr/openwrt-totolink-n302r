# A702R V4: can it run our own Linux?

Offline analysis, 13 Dec 2026 (a702r-feasibility-1212). The A702R is the maintainer's internet gateway. Nothing was sent to it, and nothing from its firmware was run. Sources: the vendor's image for the A702R V4 as the ISP ships it, an older vendor image for the A702R (a702ui-1212), this repo, and the public RTL8197F OpenWrt ports. Offsets below are in `kernel.raw`, the LZMA-decompressed cr6c payload, unless a file is named.

## Verdict: FEASIBLE, with a spare unit

This is a far better platform than the N302R. The CPU is a little-endian MIPS 24Kc, so it is mainline-supported (no Lexra toolchain, no patched QEMU CPU). Community OpenWrt ports already run Linux 6.18 on the same SoC and Wi-Fi pair (RTL8197F(H)-VG with its internal "8197G" 2.4 GHz block, plus an RTL8812F on PCIe), and they install over the bootloader's TFTP download mode (reset held at power-on, 192.168.1.6) with no UART. The A702R-specific work is a board DTS, the internal 10/100 switch (those ports all use an external RTL8367), the flash layout (kernel at 0x50000, not 0x30000) and the ISP's WAN settings.

What keeps it from "easy": the A702R is the maintainer's only gateway, its bootloader has never been seen (it isn't in the .web image), and RAM size isn't in the image. **Do not experiment on the gateway unit.** Buy a second A702R V4 (or a used RX-23302 / TS-7022 lookalike) as the test unit, or buy an OpenWrt-supported router instead (see the alternative at the end).

## 1. SoC, CPU, flash, RAM

| Fact | Evidence |
|---|---|
| Kernel Linux 3.10.90, Realtek MSDK gcc 4.8.5, built 29 Jul 2021 | banner at 0x4fe08c |
| CPU MIPS32r2, **little-endian** (mipsel), 24Kc family | `3.10.90 mod_unload MIPS32_R2 32BIT` vermagic at 0x5030c8; pointers in `.data` are LE (e.g. the cmdline's `0x806ddfdc` at 0x6fef84); CPU name table `MIPS 24Kc`/`24KEc` at 0x5b920c |
| SoC: **RTL8197F family** (BSP machine name), with the integrated 2.4 GHz WLAN that Realtek's HAL calls **8197G** | `RTL8197F` system type at 0x5b8b98; 81 `8197g` HAL strings (`config_phydm_switch_channel_8197g` 0x530d58, `[%s][rtl8197Gfw]` 0x5f8200, `8197G DPK Start` 0x5f7214) vs 3 `8197f` ones. The RTL8197FH-VG boards (Rotek RX-23302, TS-7022) have exactly this pairing |
| Peripherals: Synopsys DW SPI (`spi-sheipa`, `dw_spi_mmio.1/2`), DW I²C, PCIe host, `rtl819x_btn` (reset, wps), `rtl819x_led` | 0x5b8e24–0x5b9034 |
| Flash: **8 MiB SPI NOR**, m25p80 via spi-sheipa | MTD table at 0x63da78: `boot+cfg+linux` size 0x300000 at 0, `rootfs` size 0x500000 at 0x300000 (struct mtd_partition, 64-bit size/offset) |
| Ethernet: Realtek rtl819x / rtl865x switch-core driver (the family of the N302R's RTL8196E switch) | `drivers/net/rtl819x/rtl865xc_swNic.c` at 0x5ca2f4; `_rtl8651_initAsicPara`, `rtl8198c_*` hw-NAT symbols |
| Switch: the SoC's own 10/100 switch, no external RTL8367 seen | no `rtl83xx` strings; `rgmii` once. The V4 is sold with 4 × LAN + 1 × WAN 10/100 |
| RAM: **not in the image**. Retail sheets say 64 MB | to confirm on the unit (`/proc/meminfo` over its own telnet, later) |
| Built-in cmdline | `console=ttyS0,38400 root=/dev/mtdblock1` at 0x6fef88 |

Image layout (`.web` headers, same section format as the N302R's):

| Section | Header (start / burn / length) | Flash |
|---|---|---|
| cr6c kernel | 0x80a00000 / **0x50000** / 0x238802 | 0x50000–0x2fffff (max 0x2b0000 = 2.69 MiB) |
| r6cr rootfs (squashfs 4 xz) | 0x2d0000 / **0x300000** / 0x35d002 | 0x300000–0x7fffff (5 MiB) |
| bootloader + HS/DS/CS settings + RF DPK block | not in the image | 0x0–0x4ffff |

There is no w6cg web section: the UI lives in the rootfs. `bin/flash` handles `COMPHS`/`COMPDS`/`COMPCS` compressed settings and a separate `RF_DPK_` block (`test-dpkconf`, `default-dpk`): the 8197G's DPK calibration lives in flash below 0x50000 next to the MACs and RF trims. Like the N302R's hardware settings, that region must never be written.

## 2. Wi-Fi

| Band | Chip | Stock driver | Upstream |
|---|---|---|---|
| 2.4 GHz, 2×2 n | the SoC's internal WMAC (HAL "8197G") | rtl8192cd built in (`rtl8192cd_init_one` 0x513d44, 8197G phydm/halrf) | **vendor-only.** No mac80211 driver. The OpenWrt ports carry Realtek's rtl8192cd (WEXT), as we do for the N302R |
| 5 GHz, 2×2 ac | **RTL8812F** on PCIe | the same rtl8192cd with the 88XX HAL/HalMac (`found 8812F !!!` 0x5d3b79, `PHY_REG_8812Fmp`, `[TRACE]8812F pwr seq ver`) | **not in mainline rtw88** (it has 8822B/C, 8821C, 8812A/AU, 8814A, not 8812F). The RX-23302/TS-7022 ports run it, apparently also through the vendor driver |

The kernel also carries 8822B, 8822C, 8192F and 8198F HAL code (60, 8, 5 and 14 strings); those are SDK leftovers.

## 3. Upstream support today

- **OpenWrt main and releases: no target** for RTL8197F/G. The realtek target is the RTL83xx/93xx switch family, which is a different chip line.
- **Mainline Linux:** the CPU is supported (24Kc, mipsel); the SoC platform code (interrupt controller, timer, PCIe glue, clocks), the rtl819x Ethernet and switch, and both Wi-Fi radios are not.
- **Out of tree, active:**
  - [Elengal/openwrt-rx23302](https://github.com/Elengal/openwrt-rx23302): Rotek RX-23302, RTL8197FH-VG + RTL8812FE + RTL8367D, Linux 6.18, `target/linux/rtl819x`, `tools/cvimg`, hardware NAT in test, both radios working. Install without opening the case: hold reset at power-on, TFTP `*-squashfs-tftp-factory.bin` to 192.168.1.6 (kernel burned at 0x30000, rootfs at 0x300000).
  - [rastral-null/openwrt-ts7022](https://github.com/rastral-null/openwrt-ts7022): a fork of the above for TS-7022 (RTL8197F-VG + RTL8812FE + RTL8367RB), Linux 6.18.41.
  - [ADCDS/openwrt-dlink-dir842-r1](https://github.com/ADCDS/openwrt-dlink-dir842-r1): D-Link DIR-842 R1, RTL8197F + RTL8822BE (rtw88) + RTL8367S, kernel 4.14 on [ggbruno/openwrt](https://github.com/ggbruno/openwrt) branch `Realtek` (Jan 2021). Installs from the stock web UI. Its loader also defaults to 192.168.1.6.
  - Realtek's own rtk_openwrt_sdk (Linux 3.10, [cgoder/openwrt_rtk](https://github.com/cgoder/openwrt_rtk)), where our rtl8192cd import comes from, has 8197F patches.
- **Missing for the A702R:** a DTS for this board, a driver path for the internal 5-port FE switch (the 6.18 ports drive only the CPU port and then an external RTL8367), image packing at the A702R's burn addresses, the GPIO map (reset, WPS and LED pins), and the WAN setup.

## 4. Recovery path

- **The bootloader is not in the .web image**, so nothing here proves its behaviour. Evidence by analogy: every RTL8197F SDK loader documented by the ports (`v3.4T-pre4.6` on RX-23302) starts a TFTP server at **192.168.1.6** when **reset is held at power-on** (about 10 s), accepts a signed two-section image and burns it. That is the N302R's download mode with a different signature set (RX-23302 checks KE32/RE32; the A702R's stock boa still checks cr6c/r6cr/w6cg/cs6c, the same as the N302R's).
- A **parachute** like U3b/U5 (flip the cr6c magic at 0x50000 to xr6c) should work if the A702R loader, like the N302R's, falls into download mode on a bad kernel header. That is an assumption until a dump of 0x0–0x4ffff is disassembled or a spare unit is tried.
- **Serial:** the kernel uses ttyS0 at 38400. The maintainer won't use a UART. Without it, recovery depends on (a) reset-at-power-on TFTP, which is the documented path on the sibling boards, and (b) the parachute. A failure in both on the gateway unit means no internet until a UART or a replacement, which is why the gateway unit is not the test unit.
- The stock UI has `bupload.htm` ("Batch Firmware Update", `/boafrm/formUploadFile`): do not use it. The image's `fwd` and boa also take the normal firmware upload (`/boafrm/formUpload`).

## 5. What carries over from the N302R work

| Piece | Carries over? |
|---|---|
| jnilo1 Lexra toolchain, gcc/musl Lexra patches, `toolchain/gates.sh` | **No.** A stock `mipsel_24kc` OpenWrt toolchain replaces it |
| 6.18 kernel tree and `trim.sh` | Partly. Same kernel line as the 6.18 RTL8197F ports, but their `target/linux/rtl819x` is the base, not jnilo1's rtl8196e tree. 2.69 MiB for the kernel instead of 1.15 MiB means no trimming |
| `drivers/rtl8192cd` (v1.7 import, WEXT) and `openwrt/feed/rtl8192cd` (`wifi`, uci → set_mib) | The feed's uci glue: yes. The driver needs the 8197F/8197G phydm and the 88XX HalMac for 8812F, both left out of our 8192E-only import, so re-import from the same SDK |
| `tools/webimg.py` (cr6c/r6cr packing, sum16, layout checks) | Yes, with new constants: kernel at 0x50000, rootfs at 0x300000, 8 MiB |
| boa/fwd upgrade path (U1, T-emu-4) | Likely: same section magics in boa (`cr6c`, `r6cr`, `w6cg`, `cs6c`). Needs its own emulator run with the A702R's boa/fwd (mipsel, so plain qemu-user or qemu-system-mipsel) |
| `payload/para.c`, U5 /init (arm, watchdog, deadline, ssh-disarm, flash log) | Yes, retargeted: the magic at 0x50000, the log in the kernel slot's last 32 KiB |
| LED/button handling (A5/A6, `/proc/rtl865x/memory` probing) | Method yes, pins no: new GPIO map from the unit or the DTS of a lookalike |
| M2 WAN/LAN VLAN split on the rtl865x switch | The idea yes (port 0 WAN, 1–4 LAN). Code depends on the switch driver chosen |
| Emulator (`emu/qemu` rtl8196e machine, Lexra CPU) | CPU no (QEMU's stock 24Kc mipsel works). SoC model: new peripherals (DW SPI, 8197F interrupt controller, PCIe) |
| `tt` hops, `cmdcheck`, `flashdump.py` (stock-era tools, not in this repository), `webui.py`, triage script | Yes, nearly as is. The A702R is wired to the Mac, so no Wi-Fi hops are needed |

## 6. Provider-specific bits (the ISP's build)

The ISP's build is the vendor's stock firmware with Ukrainian and Russian UI strings (`web/js/language_ua.js`, `language_ru.js`). Which mode a given line uses is not in the image. It is in the unit's config backup (27,316 B, Realtek `COMPCS` compressed current settings), which holds credentials and was not decoded here.

| Area | What the firmware offers (form fields in `web/tcpipwan.htm`, `8021q_vlan.htm`, `tr069config.htm`) | To replicate |
|---|---|---|
| WAN type | `wanType`: DHCP, static, **PPPoE** (`pppUserName`, `pppServiceName`, `pppMtuSize`, "dual access" `wan_pppoe_use_dynamic_carrier_radio` = PPPoE plus a DHCP/static underlay), PPTP, L2TP, DS-Lite, 3G | OpenWrt `network.wan` proto dhcp/pppoe; dual access is a pppoe on top of a dhcp WAN |
| MAC | `wan_macAddr`, `wan_macAddr_clone` | ISPs here often bind the WAN MAC: copy it (`macaddr`) |
| VLAN | `vlan_onoff`, `8021q_vlan.htm` with `triple_play` | an 802.1Q WAN device (`wan.<vid>`) if enabled |
| IPTV | `igmpproxyEnabled`, `igmpsnoopingEnabled`; `/bin/igmpproxy`, `mldproxy` | `igmpproxy` package if the maintainer uses IPTV |
| 802.1X on WAN | `WANDot1xEnabled`, EAP types | `wpad` supplicant on WAN, only if enabled |
| TR-069 | `cwmpClient`, `/etc/cwmp_default`, ACS URL, user, password, STUN fields. Factory defaults turn it off: `startup.sh` sets `CWMP_ENABLED 0` | nothing, unless the ISP manages the box (check `CWMP_ENABLED` in the backup) |
| Other | `ttl` increment (`incttl`), web access port, UPnP (`miniigd`) | optional |

Also in the image, not inspected: `etc/shadow`, `etc/privateKey.key`, `etc/client.pem`, `etc/certificate.crt`, `etc/cacert.pem`. A factory reset sets `TELNET_ENABLED 1` (`bin/startup.sh:32`), and `sysconf`/`timelycheck` start `telnetd`, so stock may well offer a root shell on the LAN. That is the read-only route to a flash dump later (not tried).

**Before any switch:** note from the stock UI's Status and WAN pages (or a value-free decode of the backup) the WAN type, VLAN on/off and ID, MAC clone, IGMP proxy and CWMP. Those few fields are all that has to be replicated.

## 7. Plan sketch (for a separate A702R port)

Rough effort: 4–7 working days of agent time to a daily-driver image on a spare unit, mostly the switch and the board bring-up, if the lookalike port boots. The switch-over of the gateway unit is then one evening with a fallback router at hand.

| id | Step | Depends on | Done when |
|---|---|---|---|
| A0 | Spare unit: buy a second A702R V4 (used or new), or an RX-23302 lookalike | — | it is on the desk, LAN cable to the Mac, its stock version noted |
| A1 | Recovery proof on the spare: hold reset at power-on, Mac at 192.168.1.10 | A0 | `tftp 192.168.1.6` answers (`tools/a702r-triage.sh` sees TFTP ERROR/DATA for a missing file); power-cycle returns stock |
| A2 | Read-only shell and backup on the spare: telnet (or the web UI's own route), BusyBox + xfer, dump all of mtd0/mtd1 | A0 | `backup/mtd0.bin`, `mtd1.bin` with matching double-read CRC32; `/proc/meminfo`, `/proc/cpuinfo`, `/proc/mtd` saved |
| A3 | Bootloader analysis from the dump (mipsel, ghidra/objdump): download-mode triggers, accepted signatures, burn table, bad-magic behaviour; settings offsets (HS/DS/CS/DPK) | A2 | doc lists the triggers with addresses; `webimg.py --a702r` refuses writes below 0x50000 (test) |
| A4 | Toolchain and tree: Elengal/openwrt-rx23302 at a pinned commit, builds its RX-23302 image | — | `reeve heavy` build produces `*-tftp-factory.bin`, sha256 recorded |
| A5 | Board port: A702R DTS (GPIOs from A2's stock kernel strings and the unit), MTD layout 0x50000/0x300000, image packing with cr6c/r6cr at the A702R's burn addresses | A3, A4 | webimg's layout check passes on the built image; DTS reviewed against `/proc` from A2 |
| A6 | Emulator: qemu-system-mipsel machine with the 8197F peripherals the loader and kernel touch, running the real bootloader from A2's dump | A2 | stock flash boots to the stock userland; a bad cr6c magic lands in download mode (both as tests) |
| A7 | Parachute (para.c retargeted), U5-style /init on the ramdisk | A5, A6 | the T-emu-5 equivalents pass: ssh-disarm, panic, hang, deadline, all ending in download mode |
| A8 | Internal FE switch: CPU port plus the 5 FE ports, WAN port 0 / LAN 1–4 split (M2's model) | A5 | `swconfig`/DSA shows 5 ports; emulator and spare pass traffic LAN↔WAN |
| A9 | Wi-Fi: rtl8192cd re-import with 8197G phydm + 8812F HalMac, the feed's uci glue | A5 | both radios beacon on the spare; a client gets DHCP on each band |
| A10 | First flash of the spare over TFTP (A1's path) | A7, A8, A9 | ssh over LAN, LuCI up, reboot survives; TFTP back to stock works |
| A11 | ISP WAN: the maintainer's fields (§6) as uci, tested on the spare behind the gateway | A10, the maintainer's WAN fields | WAN up with the same proto/VLAN/MAC; IPTV only if used |
| A12 | Switch-over of the gateway: spare to the wall, the old A702R kept as a stock fallback | A11 | a week with no regressions |

Risks: the A702R loader may reject anything but a TOTOLINK-signed image (RX-23302's checks only magics and sums, which we already produce); RAM may be 32 MB rather than 64; the internal switch needs a driver the 6.18 ports don't have (the Realtek SDK's rtl865x code is the reference; N302R M2 already drove the same register family); rtl8192cd on 6.18 for 8812F rests on the ports' unpublished-to-us patches. All of these are found on the spare, never on the gateway unit.

**Cheapest next proof (A1):** a spare A702R V4 and the reset-at-power-on TFTP check. If 192.168.1.6 answers without a UART, the whole N302R-style safety net exists and the rest is ordinary porting. If it doesn't, the project needs either a UART or the alternative below.

### Files for the new repo

Files in italics are from the stock-firmware phase and aren't in this repository; they stay in the private development history.

| Copy (and adapt) | Share as is (or vendor at a pinned commit) | Leave behind |
|---|---|---|
| `tools/webimg.py` (offsets, 8 MiB), `payload/para.c`, `payload/rootfs-init.sh`, `tools/n302r-triage.sh` → `a702r-triage.sh`, *`router/commands.json`* (the A702R's busybox), *`router/diag.sh`*, `tests/test_webimg.py`, `tests/qemu/para-malta.sh` (malta is mipsel-capable), *`status/build.py`*, *`plan/steps.json`* schema | *`tools/tt.py`* + `tt`, *`tools/cmdcheck.py`*, *`tools/flashdump.py`*, `tools/webui.py` (boa login quirks), `payload/xfer.c`, `payload/mk_upload.py`, `payload/build-dropbear.sh`, *`tests/fake_router.py`*, `openwrt/feed/rtl8192cd/files` (uci glue) | `toolchain/` (Lexra), `emu/qemu` rtl8196e patches, `toolchain/kernel/` (rtl8196e DTS and patches), `drivers/rtl8192cd` (8192E-only import), `payload/isa.c`, `payload/hello.c` |

### Alternative: a router OpenWrt already supports

| Router | SoC | Price (Dec 2026, approx.) | Note |
|---|---|---|---|
| Xiaomi AX3000T | MT7981B, Wi-Fi 6 | about €35–45 | OpenWrt 24.10; install via the stock UI exploit or U-Boot, well documented |
| Cudy WR3000 / TR3000 | MT7981B | about €45–60 | official OpenWrt firmware from Cudy's site, flashed from the stock UI |
| GL.iNet MT3000 (Beryl AX) | MT7981B | about €80 | ships with an OpenWrt-based firmware; vanilla OpenWrt supported |

Any of these replaces the A702R in an evening with mainline drivers, gigabit ports and Wi-Fi 6, which the A702R (10/100, Wi-Fi 5, vendor drivers) never gets. **Recommendation:** if the goal is a reliable home router, buy the Cudy or the Xiaomi. If the goal is the porting project itself, buy a spare A702R V4 and start with A1; the gateway unit stays stock until A11 passes.
