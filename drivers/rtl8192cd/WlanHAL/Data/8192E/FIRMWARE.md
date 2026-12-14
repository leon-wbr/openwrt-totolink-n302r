# RTL8192E firmware

`rtl8192Efw.bin`, `rtl8192EfwMP.bin` and `rtl8192ESfwMP.bin` (and the same firmware as C arrays in `phydm/rtl8192e/halhwimg8192e_fw.c`) are Realtek's, redistributed as shipped in Realtek's SDK with this driver. They carry no licence statement of their own, and the repository's GPL-2.0 doesn't cover them.

They are not the firmware in linux-firmware, whose `rtlwifi/rtl8192eefw.bin` links to `rtl8192eu_nic.bin` (version 35.7, covered by `LICENCE.rtlwifi_firmware.txt`). Checked 14 Dec 2026: none of the sha256 sums match, and the headers carry other versions.

| File | Bytes | sha256 |
|---|---|---|
| `rtl8192Efw.bin` | 17,900 | `604cf464a83635cd625be3b48979133780712c3bfc9dbaafaf5442539f997e6c` |
| `rtl8192EfwMP.bin` | 24,400 | `f3d0ada053858b22d8263356b82ad83909949ef18e17c5cb46aa1b9bb4489133` |
| `rtl8192ESfwMP.bin` | 23,284 | `6dae02fa9c74537bc754ca2712c50940e0295f9043069212efb13c4190a95a3c` |
