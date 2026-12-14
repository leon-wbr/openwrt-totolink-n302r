# SPDX-License-Identifier: GPL-2.0-only
"""M4: set_mib lines from the H601 calibration block and the stock wlan0 settings."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import m4_wifi  # noqa: E402

BACKUP = ROOT.parent.parent.parent / "backup/mtd0.bin"  # the main tree's T3c backup, seen from a worktree


def h601():
    wlan = bytes.fromhex("5c925e0000b0") + bytes(42) + bytes(range(0x20, 0x20 + 98)) + bytes([3, 10, 7, 0x2D, 0, 0, 0x1F])
    blk = b"H601\x04\x8e" + b"\x01" + bytes(12) + wlan
    return bytes(0x6000) + blk + bytes(0x1000 - len(blk))


class Calib(unittest.TestCase):
    def test_fields_land_on_the_hw_wlan_setting_offsets(self):
        lines = m4_wifi.calib(h601())
        self.assertEqual(lines[0], "hwaddr=5c925e0000b0")
        self.assertEqual(lines[1], "pwrlevelCCK_A=" + bytes(range(0x20, 0x2E)).hex())
        self.assertEqual(lines[7], "pwrdiffOFDM=" + bytes(range(0x74, 0x82)).hex())
        self.assertEqual(lines[8:], ["regdomain=3", "led_type=7", "xcap=45", "ther=31"])

    def test_refuses_a_block_without_the_magic(self):
        with self.assertRaises(ValueError):
            m4_wifi.calib(bytes(0x7000))

    @unittest.skipUnless(BACKUP.exists(), "no T3c backup")
    def test_the_units_own_block(self):
        lines = m4_wifi.calib(BACKUP.read_bytes())
        self.assertRegex(lines[0], r"^hwaddr=5c925e[0-9a-f]{6}$")   # Zioncom's OUI
        self.assertEqual(lines[8:], ["regdomain=3", "led_type=7", "xcap=45", "ther=31"])


class Ap(unittest.TestCase):
    STOCK = {"SSID": b"N302R" + bytes(11), "BAND": b"\x0a", "CHANNEL": b"\x00", "CHANNEL_BONDING": b"\x00",
             "HIDDEN_SSID": b"\x00", "WMM_ENABLED": b"\x01", "ENCRYPT": b"\x06", "WPA_AUTH": b"\x02",
             "WPA_CIPHER_SUITE": b"\x02", "WPA2_CIPHER_SUITE": b"\x02", "WPA_PSK": b"secret12" + bytes(8)}

    def test_wpa_wpa2_mixed_aes_and_no_password(self):
        lines = m4_wifi.ap(self.STOCK)
        self.assertEqual(lines, ["ssid=N302R", "band=10", "channel=0", "use40M=0", "hiddenAP=0", "qos_enable=1",
                                 "opmode=16", "authtype=0", "psk_enable=3", "encmode=4", "802_1x=1",
                                 "wpa_cipher=8", "wpa2_cipher=8"])
        self.assertNotIn("secret12", "\n".join(lines))

    def test_wpa2_only_leaves_wpa_off(self):
        lines = m4_wifi.ap({**self.STOCK, "ENCRYPT": b"\x04", "WPA_CIPHER_SUITE": b"\x01"})
        self.assertIn("psk_enable=2", lines)
        self.assertIn("wpa_cipher=0", lines)

    def test_refuses_wep_and_radius(self):
        for change in ({"ENCRYPT": b"\x01"}, {"WPA_AUTH": b"\x01"}):
            with self.assertRaises(ValueError):
                m4_wifi.ap({**self.STOCK, **change})


if __name__ == "__main__":
    unittest.main()
