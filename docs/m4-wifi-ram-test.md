# M4 Wi-Fi: RAM test plan (phase-2 steps 4–7)

Everything here runs from RAM on a 6.18 kernel that totolink-5 has booted by UART (TFTP at the `<RealTek>` prompt) or kexec. Nothing is written to flash, and a power cycle undoes it all. The H601 hw-settings block at mtd0+0x6000 holds the radio's calibration: it is only ever read.

## Running it

`router/m4-wifi-ram.sh` runs steps 4–7 on the UART shell (`sh m4-wifi-ram.sh all`, or one step at a time). Each step ends on a `PASS step N` or `FAIL step N` line. The AP takes the stock unit's own settings, so the OpenWrt router comes up as the N302R did before:

- **On the Mac:** `python3 -I tools/m4_wifi.py mib > out/m4-wifi.mib` writes the `set_mib` lines, which go into the initramfs as `/etc/m4-wifi.mib`.
  - **Calibration:** read from H601 in the T3c backup (`backup/mtd0.bin`).
  - **AP settings:** SSID, band, channel, 20/40 MHz, hidden, WMM and WPA/WPA2-PSK ciphers, read from the decoded config backup by `tools/kc_from_config.py`.
  - **No password in the file.** On the unit that means the stock SSID, b/g/n mask 10 (g+n), auto channel (0), 20 MHz, WPA+WPA2 mixed with AES, ETSI.
- **The passphrase** exists only in the Keychain item `tt-n302r-wifi` (stored by `tools/kc_from_config.py`). `python3 -I tools/m4_wifi.py psk` copies `passphrase=…` to the clipboard without printing it. Step 6 asks for it with echo off and doesn't write it to any file.

The sections below say what each step checks and where it is likely to fail.

## What the RAM-booted system needs

- The kernel built by `toolchain/kernel/build.sh` (release `6.18.66-n302r`). The module's vermagic must match it exactly: check with `modinfo -F vermagic 8192cd.ko` on the Mac side (`mips-lexra-linux-musl-strings 8192cd.ko | grep vermagic`) against `uname -r` on the router.
- In the initramfs: `router/m4-wifi-ram.sh`, `out/m4-wifi.mib` as `/etc/m4-wifi.mib`, `8192cd.stripped.ko` as `/lib/modules/8192cd.ko` (from `/Volumes/totolink-build/wifi/build`), BusyBox with `insmod`, `ifconfig`, `ip`, `udhcpd`, `dmesg`, `devmem`, `hexdump` and `dd`, and a static `iwpriv` (wireless-tools, musl, Lexra toolchain). The driver needs no firmware files: the 8192E firmware and register tables are compiled in.
- A shell on the UART (38400 8N1). Each step below is a paste-able block, and each one ends on a pass line.

## Step 4: insmod, then a beacon the Mac can see

```sh
dmesg -n 8
devmem 0xb8b10000 32                     # step 1's gate again: expect 0x818b10ec
insmod /lib/modules/8192cd.ko
dmesg | tail -n 30                       # "Realtek WLAN driver - version 1.7", no oops
ip link show wlan0
iwpriv wlan0 set_mib ssid=STOCK-SSID
iwpriv wlan0 set_mib band=11             # b|g|n bit mask; 3 would be plain b/g
iwpriv wlan0 set_mib channel=6
iwpriv wlan0 set_mib opmode=16           # AP
iwpriv wlan0 set_mib encmode=0
ifconfig wlan0 up
cat /proc/wlan0/mib_rf /proc/wlan0/sta_info 2>/dev/null | head -n 40
```

On the Mac: `system_profiler SPAirPortDataType | grep -A3 STOCK-SSID`.

- **Pass:** the stock SSID is listed on channel 6.
- **Stop rule:** if insmod or `ifconfig up` hangs the bus twice (no UART echo, watchdog reset), stop and ship wired-only.
- **Likely failure points:**
  - **PCIe link reset:** `TYPE_PCI_DIRECT` touches `BSP_PCIE0_H_*` and `BSP_PCIE0_D_*` directly. Without the stock bootloader's PCIe PHY setup it can time out; the dmesg line says "PCIE reset" or "link down".
  - **Interrupts:** `request_irq` on `BSP_PCIE_IRQ` must map to the virq that jnilo1's irqchip gives the PCIe line. Check the line in `/proc/interrupts` after `ifconfig up`.
  - **DMA:** the driver uses uncached KSEG1 descriptors; see the build report's DMA notes.

## Step 5: calibration from H601

The stock firmware runs `flash set_mib wlan0`. That command reads `HW_SETTING` (H601 at mtd0+0x6000) and calls `iwpriv wlan0 set_mib` once per field, before `ifconfig up`.

1. Read the block on the router (`dd if=/dev/mtdblock0 bs=1 skip=$((0x6000)) count=4096 | hexdump -C`), or take it from the T3c backup on the Mac (`backup/mtd0.bin`).
2. `tools/m4_wifi.py` decodes it (tested against the unit's backup: hwaddr 5c:92:5e:xx:xx:b0, regdomain 3, xcap 45, ther 31) with `struct hw_wlan_setting` from the SDK's `apmib.h` (realtek-sdk-3.4.9.3 `users/*/apmib.h`, the `CONFIG_RTL8196B`/8196C branch: `macAddr`…`macAddr7`, `pwrlevelCCK_A/B[14]`, `pwrlevelHT40_1S_A/B[14]`, `pwrdiffHT40_2S[14]`, `pwrdiffHT20[14]`, `pwrdiffOFDM[14]`, `regDomain`, `rfType`, `ledType`, `xCap`, `TSSI1/2`, `Ther`). Check the result against the stock unit's `iwpriv wlan0 get_mib` values, read in a T-phase hop.
3. Apply on the router with `iwpriv wlan0 set_mib pwrlevelCCK_A=<28 hex digits>`, and the same for each array and for `xcap`, `ther`, `regdomain` and `hwaddr`. Do this while wlan0 is down, then run `ifconfig wlan0 up`.

- **Pass:** `cat /proc/wlan0/mib_rf` shows the H601 values. The Mac at about 1 m reads an RSSI within ±6 dB of the stock firmware's figure, taken in the same spot (`system_profiler` or `wdutil info`).

## Step 6: a WPA2 client gets DHCP (the M4 pass check)

```sh
ifconfig wlan0 down
iwpriv wlan0 set_mib authtype=0
iwpriv wlan0 set_mib psk_enable=2        # WPA2
iwpriv wlan0 set_mib encmode=4           # CCMP (an enum)
iwpriv wlan0 set_mib wpa2_cipher=8       # CCMP (a bit mask over the RSN suite number)
iwpriv wlan0 set_mib 802_1x=1
iwpriv wlan0 set_mib passphrase=<test passphrase>
ifconfig wlan0 192.168.77.1 netmask 255.255.255.0 up
printf 'start 192.168.77.100\nend 192.168.77.120\ninterface wlan0\nopt router 192.168.77.1\n' > /tmp/udhcpd.conf
touch /var/lib/misc/udhcpd.leases 2>/dev/null || mkdir -p /var/lib/misc
udhcpd -f /tmp/udhcpd.conf &
```

On the Mac, join the stock SSID with the passphrase, then run `ipconfig getifaddr en0` and `ping -c 5 192.168.77.1`.

The Mac has one Wi-Fi radio, so this is a hop. Run it as a `tt hop` with `queue/next.sh`, or by hand with the maintainer watching.

- **Pass:** the Mac gets an address in 192.168.77.100–120, `ping` loses 0 %, and `cat /proc/wlan0/sta_info` lists the Mac's MAC with `state: ... AUTH ... ASOC`.

## Step 7: /etc/config/wireless on OpenWrt

The OpenWrt side is the `wifi-rtl8192cd` package (docs/m4-wifi-openwrt.md): `/sbin/wifi` turns /etc/config/wireless into the same set_mib lines, with no netifd wireless handler, hostapd or iwinfo.

- **Pass:** on the OpenWrt RAM image, `wifi up` brings up the SSID from `/etc/config/wireless`, `wifi status` says `up:` and `iwconfig wlan0` shows the channel. Then step 6 passes again with the UCI-set key.
