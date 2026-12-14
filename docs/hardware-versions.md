# N302R Plus hardware versions

This repo targets the **TOTOLINK N302R Plus hardware V3** only. The same product name covers three unrelated platforms, and our image cannot run on V1 or V2.

Findings of n302r-variants-1213 (13 Dec 2026), from static analysis of the official firmware: nothing from V1 or V2 was run, and no router was touched. The images and quick install guides were downloaded outside the repository. **Unverified** marks claims without a primary source.

## Versions

There is no separate "plain N302R". TOTOLINK's download center lists only the N302R Plus, which is also sold as "N302R+" and shortened to "N302R".

| HW | SoC | Wi-Fi | RAM / flash | Firmware line | Sources |
|---|---|---|---|---|---|
| V1 (2013–14) | Ralink RT3052, MIPS 24KEc, little-endian | inside the SoC (RT2860 AP driver) | 16 MB / 2 MB, **unverified** (search snippet) | 8.xx: U-Boot uImage named `zn302rp`, Linux 2.6.21 | the vendor's V1 image (kernel string `RT3052D0 Chipset`); [RouterChart](https://routerchart.com/totolink/totolink-n302r-plus-n302rp-331) for RAM/flash |
| V2 (2014–17) | Broadcom BCM5357, BMIPS, little-endian | inside the SoC, 2.4 GHz 2×2 | RAM **unverified** / 4 MB, inferred from the image layout | 9.xx to 10.xx: CFE + TRX + cramfs, Linux 2.4.20 | the vendor's V2 images (builder `bcm5357@ski`) |
| **V3** (2015–18), the maintainer's unit | Realtek RTL8196E, Lexra RLX4181, big-endian, BSP "RTL819xD" | RTL8192ER on PCIe, 2T2R, separate module | 32 MB (Winbond W9825G6JH) / 4 MB SPI | 3.x: Realtek cvimg (`w6cg`/`cr6c`/`r6cr`), Linux 2.6.30.9 | the vendor's V3 images, [V3 datasheet](https://totolink.bg/download/N302R%20plus_datasheet_V3.pdf), [FCC X7D-IP04213](https://fccid.io/X7D-IP04213); T-1 on the unit ([history](history.md)) |

All three have 1 WAN + 4 LAN 10/100 ports on the SoC's built-in switch (inferred for V1 and V2) and three fixed antennas (unverified for V1). The vendor's images are not in this repository, and it does not link them.

## Verdict

- **V3 (firmware 3.x.x): our image should run.** Every V3 build of the stock firmware uses the same bootloader contract as the maintainer's unit: the `cr6c` kernel at 0x60000, the `r6cr` rootfs at 0x180000, the RTL819xD BSP and the RTL8192E over PCIe. That is the layout `tools/webimg.py` checks.
- **V1 and V2 (firmware 8.xx, 9.xx, 10.xx): different hardware under the same name.** The SoC, endianness (little-endian MIPS, not big-endian Lexra), bootloader (U-Boot or CFE, not Realtek's) and image format (uImage or TRX, not cvimg) all differ. V1 also has only about 2 MB of flash. The stock upgrade page would most likely reject our `.web` file, and if it were forced on, the unit would not boot.

## Telling the versions apart without opening the case

The maintainer's V3 unit has **no version marking** on the case or the label, so "look for V3 on the label" is not reliable. These are the signs, from strongest to weakest:

| Sign | V3 | V1 / V2 | On the maintainer's unit |
|---|---|---|---|
| Firmware version (web UI status page, or `/etc/version`) | `V3.x.x` | `8.xx` (V1), `9.xx` or `10.xxx` (V2) | **verified**: a V3.x.x (T-1, 10 Dec) |
| Web server and login page | Boa/0.94.14rc21, Realtek SDK pages (`login.htm`, `util_gw.js`, `boafrm/…` forms) | different (Broadcom or Ralink SDK web servers), **unverified** | **verified**: Boa/0.94.14rc21 serving `login.htm` |
| Web UI port | 80 after a factory reset (**unverified**) | **unverified** | **verified**: 49491. The port is not in the stock firmware's files, so it was most likely set by the installers; it doesn't identify the version |
| Default LAN IP | 192.168.1.1, `admin`/`admin` | 192.168.1.1, `admin`/`admin` | **verified**: 192.168.1.1. Every QIG (ver 1.0, 1.1, 3.0) gives the same address, so it doesn't tell them apart |
| MAC OUI | Zioncom `5C:92:5E` on the maintainer's unit | **unverified**. Zioncom builds all TOTOLINK routers, so V1 and V2 likely carry a Zioncom OUI too; the V2 image's NVRAM `et0macaddr=00:90:4c:…` is Broadcom's placeholder, not a production MAC | **verified**: eth1 `5C:92:5E:xx:xx:B1` (T3, 10 Dec); `5C925E` is Zioncom Electronics (Shenzhen) in nmap's OUI list. Weak sign |
| FCC ID or barcode on the label | X7D-IP04213 (Zioncom, granted 2014-11-27, PCB `04213B`) fits V3: the internal photos show a separate Wi-Fi module, which V2 lacks. **Unverified** | **unverified** | not checked. The FCC ID alone can't tell versions apart if one filing covers them all |
| TFTP download mode | the Realtek bootloader answers on **192.168.1.6** | U-Boot (V1) or CFE (V2), with their own recovery, **unverified** | **seen on 12 Dec** after U4 ([u5.md](u5.md)). Caveat: on V3 it starts only when no valid kernel is in flash or Esc is pressed on the UART; the bootloader has no reset-button path (U3b). So it shows up on a broken unit, not on a healthy one |

In practice: log in to the web UI and read the firmware version. 3.x means V3, and our image applies.

## Open points (unverified)

- Which hardware FCC filing X7D-IP04213 shows. Its photos fit V3, but fccid.io and fcc.report refuse automated fetches.
- V1 RAM and flash, and V2 RAM: from a search snippet or inferred from the images. The V1.5 datasheet PDF has no text layer.
- NVD's CPE for "totolink n302r" names a CVE "through 3.4.0", a build no download page shows ([NVD CPE](https://nvd.nist.gov/products/cpe/detail/884835)).
- No second V3 board has been compared with the maintainer's. A later batch could have a different SPI flash or SDRAM part; the kernel's SPI-NOR probe usually covers that.
- The V1 and V2 web servers, ports and recovery modes: not read from their images.
