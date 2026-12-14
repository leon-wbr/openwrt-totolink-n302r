# M4: Wi-Fi under OpenWrt

The RTL8192E runs on Realtek's rtl8192cd v1.7 (`drivers/rtl8192cd`, ported to 6.18 by wifi-port-1211). It is a wireless-extensions driver with its own WPA-PSK, so there is no cfg80211, no hostapd and no netifd wireless handler: OpenWrt main's `wifi-scripts` would need ucode-mod-nl80211, ucode-mod-rtnl and hostapd's scripts (about 90 KB of squashfs) to drive a driver that answers none of them. Instead, one feed directory, `openwrt/feed/rtl8192cd` (the `n302r` src-link feed), builds two packages:

- **kmod-rtl8192cd**: `8192cd.ko`, built by `$(KERNEL_MAKE) M=…` against the target's kernel, so the vermagic always matches. There is no AUTOLOAD: the module comes in only through `wifi`.
- **wifi-rtl8192cd** (`+kmod-rtl8192cd +wireless-tools`, conflicts with `wifi-scripts`):
  - `/sbin/wifi`: `up|reload`, `down`, `status`, `mibs` (the set_mib lines the config gives, without the key) and `calib [FILE]` (the H601 decode).
  - `/etc/init.d/wifi` (procd, START=99): at boot it waits `wireless.radio0.boot_delay` (30 s) and then runs `wifi up`, so a driver that hangs or fails can't keep the LAN and ssh from coming up first (U5's rule). It reruns on `uci commit wireless` and when the wifi-iface's network comes up.
  - `/etc/uci-defaults/50-wifi-rtl8192cd`: a disabled radio0 with SSID OpenWrt, open, unless the image ships its own `/etc/config/wireless`.

## /etc/config/wireless

The standard sections and names, a subset of them:

| Option | Values | set_mib |
|---|---|---|
| radio0 `channel` | `auto` or 1–13 | `channel` (0 is the driver's own auto channel, as on stock) |
| radio0 `htmode` | `NOHT`, `HT20`, `HT40`, `HT40+`, `HT40-` | `band` (b/g/n mask), `use40M`, `2ndchoffset` |
| radio0 `legacy_rates` | 0 (default), 1 | `band` bit 0 (802.11b) |
| radio0 `disabled`, `boot_delay` | | |
| radio0 `modparams` | insmod arguments | |
| radio0 `list mib` | raw `field=value` | written last, so they override anything above |
| wifi-iface `ssid`, `hidden`, `wmm`, `macaddr` | | `ssid`, `hiddenAP`, `qos_enable`; `macaddr` (else H601's wlan MAC) goes through `ip link set wlan0 address`: our 8192cd has no `hwaddr` MIB |
| wifi-iface `encryption` | `none`, `psk`, `psk2`, `psk-mixed`, each with `+ccmp`, `+tkip` or `+tkip+ccmp` | `psk_enable`, `encmode`, `802_1x`, `default_port`, `wpa_cipher`, `wpa2_cipher` |
| wifi-iface `key` | 8–63 characters or 64 hex digits | `passphrase` (never logged) |
| wifi-iface `network` | default `lan` | `ubus call network.interface.<net> add_device` puts wlan0 in its bridge |

Anything else (SAE, WEP, EAP, VHT, a second SSID, client mode) is refused, and the radio stays down. `python3 -I tools/m4_wifi.py uci OUT` writes this file from the unit's stock settings (the stock SSID, WPA+WPA2 AES, auto channel, 20 MHz, g+n) with the key from the Keychain item `tt-n302r-wifi`, mode 600, for the image's files; it prints only the path.

## What `wifi up` does

1. Checks the config and the key length.
2. Decodes the calibration from H601 at boot+0x6000, found by the "boot" label in /proc/mtd. The decoder is shell plus `hexdump` and `cut`, and gives exactly `tools/m4_wifi.py calib`'s lines.
3. `insmod 8192cd.ko` with `modparams`, if not loaded. The step is logged before the insmod, so a hang leaves `wifi: insmod 8192cd` as the parachute log's last line.
4. `ifconfig wlan0 down`; the calibration lines, then the config lines, then the passphrase, each through `iwpriv wlan0 set_mib`.
5. `ifconfig wlan0 up` and adds wlan0 to the network's bridge.

Then it waits up to 20 s for RUNNING and calls `n302r-para stage 4` (four CPU LED blinks). Every step goes to logger and to the parachute's flash log: through M3's `n302r-para log "wifi: …"`, which also filters every wireless key out of the flash copy, or else appended to /tmp/para.log followed by `para log`. Any failure takes wlan0 down, writes `failed: <step>` to /var/run/wifi.state (`wifi status`) and logs it the same way. The key never reaches a log.

## H601 is never written

- Every N302R DTS keeps 0x6000–0x6fff inside the read-only "boot" partition (0x0–0x10000), and no writable partition overlaps it. `CONFIG_MTD_PARTITIONED_MASTER` stays off, so there is no whole-chip mtd device. `tests/test_h601_readonly.py` checks both for every DTS and config file in the repo, M3's OpenWrt target included.
- On the 6.18 kernel (T-emu-6), a write to /dev/mtdblock0 is refused, and after the run the flash's first 64 KiB are byte-identical to the backup.
- Nothing in the Wi-Fi path opens the flash for writing. It reads /dev/mtdblockN with hexdump.

## Flash cost

Measured with mksquashfs xz on the files themselves:

| Part | Raw | In squashfs xz, 64 KiB blocks | 256 KiB blocks |
|---|---|---|---|
| 8192cd.ko (stripped) | 1,301,824 B | ≈ 352 KiB | ≈ 324 KiB |
| wifi, init script, uci-defaults | 6.5 KB | ≈ 3 KiB | ≈ 3 KiB |
| iwpriv | U5's static build is 166 KB (≈ 66 KiB); OpenWrt's wireless-tools is dynamic, a 20.7 KB ipk in 24.10 | | |

Under OpenWrt that totals about **0.34–0.37 MiB**. The plain xz of the module is 302 KiB, and squashfs blocks cost the difference. RAM: the module is 736 KB text, 203 KB data and 73 KB bss (about 1 MB resident once loaded), plus the driver's rings and buffers, which are unmeasured until the unit runs it.

## Where U5's findings go

U5 runs the same driver from its /init. Whatever it finds can be changed without a rebuild:

- `list mib` for MIB fields that must be set differently or added.
- `modparams` for module parameters.
- `boot_delay`, and `wifi up` by hand over ssh.
- `wifi calib` to check the decode on the unit against `tools/m4_wifi.py calib`.

Only a fix in the driver itself means a new kmod.

## Tests

- `python3 -I -m unittest discover -s . -p 'test_*wifi*.py'` (against fake uci, iwpriv and ubus) covers:
  - the UCI → set_mib mapping;
  - the stock config round trip: `m4_wifi.py uci` → `wifi mibs` → `m4_wifi.ap()`;
  - refusals;
  - only MIB names our 8192cd build has: the fake iwpriv refuses the rest, as the driver does (`hwaddr` and `disable_txpwrlmt` are `#ifdef`'d out; the unit refused `disable_txpwrlmt` on 14 Dec);
  - the order: calibration, then config, then key, then bridge;
  - fail-closed on a refused MIB, on no device and on a missing calibration;
  - the key kept out of logs;
  - the H601 decode on the unit's backup.
- `tests/emu/run.sh t6` (T-emu-6) runs on the 6.18 kernel in the emulator, whose PCIe slot is empty:
  - `wifi calib` on the device matches the Python decoder;
  - `wifi up` fails closed with `no wlan0 after insmod`, and the LAN stays up. The module loads even without a radio: `rtl8192cd_init_one` returns -19, but the module stays in, so `rmmod 8192cd` comes before a second probe;
  - the key stays out of the parachute log;
  - /dev/mtdblock0 refuses writes, and the boot partition is unchanged.
  - It uses the U5 image (EMU_T6_IMAGE) until M3's OpenWrt image boots; there it runs with the real uci and ubus.
