# Provenance

Imported on 2026-12-10 from the totolink-openwrt-1210 run:

| Here | From | Changes |
| --- | --- | --- |
| router/diag.sh (since removed, with the stock-firmware tools) | scripts/diag.sh | LAN address → ROUTER_IP placeholder |
| payload/mk_upload.py | scripts/mk_upload.py | bzip2 + CRC check, lines under ash's 1024-char limit, tests |
| toolchain/ct-build.sh | scripts/ct-build-in-container.sh | apt and crosstool-ng moved into toolchain/Dockerfile |
| toolchain/build.sh | scripts/build_toolchain_docker.sh | pinned jnilo1 checkout; `--express 0` (see below) |
| tools/parse_web.py, tools/kernel_strings.py | scripts/ | none |

Upstream: [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux) at the commit and tag in `toolchain/jnilo1.pin` (main at 158f607, after v1.2.0, for the emulator patches; until Dec 2026 it was jnilo1/rtl8196e-gateway). The crosstool-ng config and patches are read from that checkout on the build volume; they are not vendored. How long it counts as our upstream, and what we carry on top: [upstream.md, section 7](upstream.md#7-the-kernel-base-jnilo1rtl8196e-linux).

The hardware and firmware findings, the firmware, the decoded image and the FCC photos are kept outside this repository.

Toolchain note: reeve put the first two builds in an "express" slot, meant for runs expected to take under 3 minutes, because earlier runs with a similar label had been short. Both were SIGTERMed after 1–2.5 minutes. `--express 0` makes the build wait for a normal slot.

## drivers/rtl8192cd (M4, imported 2026-12-11)

Realtek's `rtl8192cd` Wi-Fi driver v1.7 (`DRV_RELDATE "2015-10-30"`) from Realtek's rtk_openwrt_sdk (Linux 3.10), as mirrored at [cgoder/openwrt_rtk](https://github.com/cgoder/openwrt_rtk) commit `d237e45ee480ee7e75c80a4c61e1a335a0a77755`, path `rtk_openwrt_sdk/target/linux/realtek/files/drivers/net/wireless/rtl8192cd`. The stock N302R kernel carries v1.6 of the same driver with the same WlanHAL 8192EE back end (n302r-wifi-1211). Licence: see [licensing](licensing.md#the-realtek-driver). Realtek ships the driver in its GPL SDK with `MODULE_LICENSE("GPL")`, but only about two in five of the source files carry a GPL version 2 header; for many of the others, Realtek's other releases carry it ([licence evidence](#licence-evidence)).

The import commit copies the upstream files byte for byte, but only those an RTL8192E-only build can use. Left out: the phydm and WlanHAL code and data of every other chip (88E, 8188F, 8197F, 8703B, 8723B/D, 8812A, 8814A, 8821A/C, 8822B, 8881A, 92C/92D), HalMac88XX, the 8192ES (SDIO) HAL, the Windows and CE phydm variants, mesh, 802.11k, P2P, cfg80211/net80211 and hostapd glue, the eCos and RTL8672 ports, and `change.txt`. Later commits change the imported files; `git log -- drivers/rtl8192cd` lists them.

A second import commit adds, also unchanged, the HalMac88XX register and descriptor headers that the 88XX HAL includes (no HalMac code, no 8821C/8822B headers). From the same mirror's kernel tree, it adds `arch/rlx/soc-rtl8196e/bspchip.h` and `include/net/rtl/rtl_types.h`, as `drivers/rtl8192cd/include/bsp/bspchip.h` and `include/net/rtl/rtl_types.h`.

### Licence evidence

Checked 14 Dec 2026 for the 224 files without a licence statement. Each was compared with Realtek's other public releases of the same code. "Shared" is the share of the file's comment-stripped lines, and of its identifiers of eight or more characters, found in the other copy; for register tables, the share of address and value pairs found in an array. The header text of every copy below is Realtek's own "under the terms of version 2 of the GNU General Public License", except where noted.

| Files | Now | Copy with a licence | Shared |
| --- | --- | --- | --- |
| 42 of `WlanHAL/HalMac88XX/` | GPL-2.0-only | Realtek's halmac 13348M in Linux, [staging r8822be 938a0447f094](https://git.kernel.org/torvalds/c/938a0447f094) (2017), and in Realtek's rtl8822bu ([ulli-kroll/rtl8822bu 9445a8da3386](https://github.com/ulli-kroll/rtl8822bu/tree/9445a8da338604ff6c09f10039998d01f55910fe/hal/halmac)), rtl8821ce ([tomaspinho/rtl8821ce 2c1684a8839d](https://github.com/tomaspinho/rtl8821ce/tree/2c1684a8839df13b70d13f609528218eef95c28e/hal/halmac)) and rtl88x2bu drivers | 85–100 % of lines, 90–100 % of identifiers |
| 21 of `WlanHAL/HalMac88XX/` (the 8197F, 8821C and 8822B config and power headers, a few descriptors) | GPL-2.0-only | Identical in Realtek's halmac 11974M, shipped without headers in its rtl8822bu ([brandon-bailey/rtl8822bu 0a7aa0f69f4f](https://github.com/brandon-bailey/rtl8822bu/tree/0a7aa0f69f4fec5c5fc369732675a6e8c1339e5f/hal/halmac)) and rtl8822be drivers; Realtek's later halmac revisions carry the GPL version 2 header. Rockchip's kernel ships the identical files with `SPDX-License-Identifier: GPL-2.0`, added by Rockchip ([rockchip-linux/kernel f9eefeeaa7d2](https://github.com/rockchip-linux/kernel/commit/f9eefeeaa7d2), "add SPDX license identifier to files with no license"), which supports but doesn't prove it | 95–100 % with 11974M |
| 18 of `phydm/` (ccx, adc_sampling, beamforming, txbf, `halhwimg.h`, `hal8192ereg.h`, `version_rtl8192e.h`) | GPL-2.0-only | The other 66 phydm files here carry the header; Realtek's phydm in Linux, [staging r8822be 9ce99b04b5b8](https://git.kernel.org/torvalds/c/9ce99b04b5b8), and its NIC drivers; `hal8192ereg.h` and `version_rtl8192e.h` in Realtek's rtl8192eu ([Mange/rtl8192eu-linux-driver c629cc972a0d](https://github.com/Mange/rtl8192eu-linux-driver/tree/c629cc972a0d878c930d19c4a9309c27c1e61f92/hal/phydm/rtl8192e)) | 14 files identical to 11974M's phydm (Rockchip's copies tagged as above); `phydm_hal_txbf_api.c` 95 % of lines with Rockchip's copy, 58 % with Realtek's; `halhwimg.h` 100 %, `hal8192ereg.h` 83 % of lines |
| `WlanHAL/HalHeader/HalComReg.h`, `HalComBit.h`, `WlanHAL/Include/StatusCode.h` | GPL-2.0-only | halmac's `halmac_reg2.h` and `halmac_bit2.h` under another name, and the status codes in phydm's `phydm.h` | 86–97 % of lines |
| `HalPwrSeqCmd.h`, `WlanHAL/RTL88XX/Hal88XXPwrSeqCmd.h`, `WlanHAL/RTL88XX/RTL8192E/Hal8192EPwrSeqCmd.c`, `.h` | GPL-2.0-only | Other revisions of the same power sequences: `HalPwrSeqCmd.h` in Linux's staging rtl8723bs (Realtek's, now SPDX GPL-2.0) and `Hal8192EPwrSeq.c`/`.h` in Realtek's rtl8192eu | 88–95 % of identifiers, 42–80 % of lines |
| 23 of `WlanHAL/Data/8192E/*.txt` (AGC, MAC, PHY and radio tables) | GPL-2.0-only | The arrays in `phydm/rtl8192e/halhwimg8192e_*.c` here (GPL version 2 header) and Linux's `rtlwifi/rtl8192ee/table.c` | 88–99 % of pairs |
| 110 files: the WlanHAL core (`WlanHAL/*.c`, `RTL88XX/`, `Config/`, `Output/`), the driver's own type, register and log headers, the Perl helpers, `include/`, 5 halmac platform and test headers, the other power sequence code, and 34 tables | LicenseRef-Realtek-unspecified | None close enough: every public WlanHAL copy found (about 50, in router SDKs) carries the same "All rights reserved" line; the AGC, MAC, PHY and radio tables left are other revisions, and the DM, power-by-rate, power-limit and tracking tables have no counterpart | WlanHAL core at most 40 % of identifiers; `8723b_reg.h` 71 %, the power sequence engines 64–68 %, `halmac_hw_cfg.h` 81 %; tables 56–84 % of pairs |
| `WlanHAL/Data/8192E/*.bin` and the arrays in `halhwimg8192e_fw.c` | LicenseRef-Realtek-firmware | None: versions 0.0, 25.0, 29.0 and 31.0, where linux-firmware has 35.7 and 18.0; no sha256 matches | at most 8 % |

The driver also declares `MODULE_LICENSE("GPL")` and uses the kernel's GPL-only symbols. That supports GPL for all its code but doesn't prove it for a file on its own, so it moved no file by itself.
