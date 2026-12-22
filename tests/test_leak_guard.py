# SPDX-License-Identifier: GPL-2.0-only
"""tools/leak_guard.py: CI's guard against concrete hardware addresses and home-network details."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import leak_guard  # noqa: E402


def found(text):
    return [what for _, what in leak_guard.findings(text)]


class Findings(unittest.TestCase):
    def test_example_macs_pass(self):
        self.assertEqual(found("BSSID 00:00:5e:00:53:01, hwaddr=00005e005301, 00-00-5E-00-53-FF, clone 02:11:22:33:44:55, "
                               "macaddr=AA:BB:CC:DD:EE:FF, 00:e0:4c:81:86:86, xx:xx:xx:xx:xx:xx, hwaddr=[0-9a-f]{12}"), [])

    def test_any_other_mac_fails_in_any_spelling(self):
        # every value here is split, so the guard passes its own tests
        for mac in ("00:11:22:" "12:34:56", "00-11-22-" "12-34-56", "hwaddr=001122" "123456", "BSSID: 001122" "ABCDEF",
                    "00:00:5e:" "00:54:01", "9a:0b:0c:" "0d:0e:0f", "02:0b:0c:" "0d:0e:0f", "BSSID:00:11:22:" "12:34:56",
                    "00:11:22:" "12:34:56: up", '"mac": "001122' '123456"', "macAddr7=001122" "123456"):
            self.assertEqual(found(mac), ["a concrete MAC"], mac)

    def test_a_vendor_prefix_with_the_rest_masked_fails(self):
        for mac in ("00:11:22:" "xx:xx:56", "00-11-22-" "XX-XX-XX"):
            self.assertEqual(found(mac), ["a partly masked MAC"], mac)

    def test_commit_ids_of_twelve_digits_pass(self):
        self.assertEqual(found("we pin 5c385de1c688 (v25.12.6), kernel f9eefeeaa7d2"), [])

    def test_home_lan_addresses_fail_except_the_gateway_default(self):
        self.assertEqual(found("192.168.0.1 and 192.168.1.100/24"), [])
        self.assertEqual(found("the Mac at 192.168.0." "57"), ["an address on the home LAN"])

    def test_home_directories_and_host_interface_names_fail(self):
        self.assertEqual(found("file:///" "Users/someone/work/x"), ["a home directory path"])
        self.assertEqual(found("dev enp3s0" "f1 nud permanent"), ["a host's interface name"])

    def test_vendor_firmware_file_names_and_build_stamps_fail(self):
        for name in ("Model-X-V9.8" ".7-B20990101.1200.web", "Model%20Y_V9.8" ".7_20990101.zip", "Z-V9.8" ".7.rar"):
            self.assertIn("a vendor firmware file name", found(name))
        self.assertEqual(found("running V9.8" ".7-B20990101"), ["a vendor firmware build stamp"])
        self.assertEqual(found("https://example.com/download/" "fw.web"), ["a firmware download link"])

    def test_our_own_images_and_generic_names_pass(self):
        self.assertEqual(found("put openwrt-…-cs6c.bin, out/openwrt/*web.bin, n302r-openwrt-u6-791249b4.web, rtl8192Efw.bin, "
                               "firmware 3.x, the stock firmware, linux 2.6.30.9"), [])

    def test_findings_name_the_line_not_the_value(self):
        self.assertEqual(leak_guard.findings("a\nb 192.168.0." "57\n"), [(2, "an address on the home LAN")])


class Paths(unittest.TestCase):
    def test_only_the_driver_firmware_may_be_a_binary(self):
        paths = ["backup/mtd0.bin", "drivers/rtl8192cd/WlanHAL/Data/8192E/rtl8192Efw.bin", "out/x.web", "a.pcap", "README.md"]
        self.assertEqual(leak_guard.forbidden(paths), ["backup/mtd0.bin", "out/x.web", "a.pcap"])


if __name__ == "__main__":
    unittest.main()
