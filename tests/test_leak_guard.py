# SPDX-License-Identifier: GPL-2.0-only
"""tools/leak_guard.py: CI's guard against the unit's and the home network's identifiers coming back."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import leak_guard  # noqa: E402


def found(text):
    return [what for _, what in leak_guard.findings(text)]


class Findings(unittest.TestCase):
    def test_masked_and_test_values_of_the_units_oui_pass(self):
        self.assertEqual(found("BSSID 5c:92:5e:xx:xx:b0, eth1 5C:92:5E:xx:xx:B1, hwaddr=5c925e0000b0, 5c925e[0-9a-f]{6}"), [])

    def test_a_concrete_mac_of_the_units_oui_fails_in_any_spelling(self):
        # every value here is split, so the guard passes its own tests
        for mac in ("5c:92:5e:" "12:34:56", "5C-92-5E-" "12-34-56", "hwaddr=5c925e" "123456"):
            self.assertEqual(found(mac), ["a concrete MAC with the unit's OUI"], mac)

    def test_a_listed_mac_fails_by_its_hash(self):
        with mock.patch.object(leak_guard, "KNOWN", {leak_guard.digest("0a0b0c0d0e0f")}):
            self.assertEqual(found("wan 0a:0b:0c:0d:0e:0f"), ["a listed MAC"])
            self.assertEqual(found("wan 0a:0b:0c:0d:0e:10"), [])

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
