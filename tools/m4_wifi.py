# SPDX-License-Identifier: GPL-2.0-only
"""M4: the rtl8192cd `iwpriv wlan0 set_mib` lines for the N302R, from what the stock firmware already has.

  python3 -I tools/m4_wifi.py mib [mtd0.bin] > out/m4-wifi.mib   calibration from H601 + the stock AP settings
  python3 -I tools/m4_wifi.py psk                                  the Wi-Fi password, from the Keychain, to the clipboard
  python3 -I tools/m4_wifi.py uci OUT                              /etc/config/wireless as stock, key from the Keychain

The .mib file holds no secret: the AP settings come from the decoded config backup (tools/kc_from_config.py), minus
the password. `psk` puts `passphrase=<key>` on the clipboard without printing it, for pasting at
router/m4-wifi-ram.sh's prompt on the UART; the key itself is only ever in the Keychain item tt-n302r-wifi.
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
H601 = 0x6000

# struct hw_wlan_setting (SDK apmib.h, the RTL8196C branch) right after H601's 6-byte header, boardVer and
# nic0Addr/nic1Addr; every field matches the stock driver's /proc/wlan0/mib_rf (runs/20261211-032853).
CALIB = [("hwaddr", 6), (None, 42), ("pwrlevelCCK_A", 14), ("pwrlevelCCK_B", 14), ("pwrlevelHT40_1S_A", 14),
         ("pwrlevelHT40_1S_B", 14), ("pwrdiffHT40_2S", 14), ("pwrdiffHT20", 14), ("pwrdiffOFDM", 14),
         ("regdomain", 1), (None, 1), ("led_type", 1), ("xcap", 1), (None, 2), ("ther", 1)]


def calib(mtd0):
    blk = mtd0[H601:H601 + 0x1000]
    if blk[:4] != b"H601":
        raise ValueError("no H601 block at mtd0+0x6000")
    out, off = [], 6 + 1 + 12
    for name, size in CALIB:
        field = blk[off:off + size]
        off += size
        if name:
            out.append(f"{name}={field.hex() if size > 1 else field[0]}")
    return out


def ap(row):
    """Stock wlan0 fields (raw bytes) -> set_mib lines; the password is left out on purpose."""
    def num(k, default=0):
        return int.from_bytes(row[k], "big") if k in row else default

    encrypt = num("ENCRYPT")  # apmib: 0 open, 2 WPA, 4 WPA2, 6 both; WEP (1) is not carried over
    if encrypt not in (0, 2, 4, 6):
        raise ValueError(f"stock ENCRYPT={encrypt} is not open or WPA/WPA2-PSK")
    if encrypt and num("WPA_AUTH") != 2:
        raise ValueError("stock WPA uses RADIUS, not a PSK")

    def mask(suite):  # apmib TKIP=1 AES=2 -> the driver's bit mask over the RSN suite number
        return (2 if suite & 1 else 0) | (8 if suite & 2 else 0)

    wpa = mask(num("WPA_CIPHER_SUITE")) if encrypt & 2 else 0
    wpa2 = mask(num("WPA2_CIPHER_SUITE")) if encrypt & 4 else 0
    ssid = row["SSID"].split(b"\0", 1)[0].decode()
    # stock's mib_rf also has disable_txpwrlmt=1, but our 8192cd is built without TXPWR_LMT, so it has no such MIB
    return [f"ssid={ssid}", f"band={num('BAND')}", f"channel={num('CHANNEL')}", f"use40M={num('CHANNEL_BONDING')}",
            f"hiddenAP={num('HIDDEN_SSID')}",
            f"qos_enable={num('WMM_ENABLED', 1)}", "opmode=16", "authtype=0",
            f"psk_enable={encrypt >> 1}", f"encmode={(4 if (wpa | wpa2) & 8 else 2) if encrypt else 0}",
            f"802_1x={1 if encrypt else 0}", f"wpa_cipher={wpa}", f"wpa2_cipher={wpa2}"]


def uci(row, key):
    """Stock wlan0 fields -> /etc/config/wireless for openwrt/feed/rtl8192cd's `wifi`, which gives back ap(row)."""
    ap(row)  # the same refusals
    def num(k, default=0):
        return int.from_bytes(row[k], "big") if k in row else default

    band, encrypt = num("BAND"), num("ENCRYPT")
    suite = num("WPA2_CIPHER_SUITE") if encrypt & 4 else num("WPA_CIPHER_SUITE")
    enc = {0: "none", 2: "psk", 4: "psk2", 6: "psk-mixed"}[encrypt]
    if encrypt:
        enc += {1: "+tkip", 2: "+ccmp", 3: "+tkip+ccmp"}[suite]
    radio = {"type": "rtl8192cd", "band": "2g", "channel": num("CHANNEL") or "auto",
             "htmode": ("HT40" if num("CHANNEL_BONDING") else "HT20") if band & 8 else "NOHT",
             "legacy_rates": band & 1}
    iface = {"device": "radio0", "network": "lan", "mode": "ap", "ssid": row["SSID"].split(b"\0", 1)[0].decode(),
             "encryption": enc, "hidden": num("HIDDEN_SSID"), "wmm": num("WMM_ENABLED", 1)}
    if encrypt:
        iface["key"] = key

    def section(kind, name, opts):
        return f"config {kind} '{name}'\n" + "".join(f"\toption {k} '{str(v).replace("'", "'\\''")}'\n" for k, v in opts.items()) + "\n"
    return section("wifi-device", "radio0", radio) + section("wifi-iface", "default_radio0", iface)


def keychain_psk():
    return subprocess.run(["security", "find-generic-password", "-s", kc().SERVICE, "-w"],
                          capture_output=True, text=True, check=True).stdout.rstrip("\n")


def kc():
    spec = importlib.util.spec_from_file_location("kc_from_config", ROOT / "tools/kc_from_config.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv):
    if argv[:1] == ["mib"]:
        mtd0 = Path(argv[1] if len(argv) > 1 else ROOT / "backup/mtd0.bin").read_bytes()
        print("\n".join(calib(mtd0) + ap(kc().wlan0_row())))
    elif argv[:1] == ["psk"]:
        key = keychain_psk()
        subprocess.run(["pbcopy"], input=f"passphrase={key}", text=True, check=True)
        print(f"passphrase ({len(key)} characters) is on the clipboard; paste it at the m4-wifi-ram.sh prompt")
    elif argv[:1] == ["uci"] and len(argv) == 2:
        out = Path(argv[1])
        out.touch(mode=0o600)
        out.write_text(uci(kc().wlan0_row(), keychain_psk()))
        print(f"wrote {out} (mode 600, holds the Wi-Fi key)")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
