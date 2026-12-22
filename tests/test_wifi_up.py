# SPDX-License-Identifier: GPL-2.0-only
"""U6: payload/wifi-up.sh brings wlan0 up only when get_mib reads back the ssid, WPA/WPA2-PSK and the key (fake iwpriv
with 8192cd's get_mib types and iwpriv's decimal-byte output; on the unit, 6.18 had no private ioctls at all)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIFI_UP = ROOT / "payload/wifi-up.sh"
PSK = "not-the-real-key-123"
MIB = ("hwaddr=00005e005301\nregdomain=3\nssid=N302R\nchannel=0\nauthtype=0\npsk_enable=3\nencmode=4\n802_1x=1\n"
       "wpa_cipher=8\nwpa2_cipher=8\n")
# 8192cd's get_mib: SSID_STRING_T/STRING_T up to a NUL in a fixed buffer, BYTE_T one byte, INT_T four big-endian bytes
IWPRIV = r'''#!PYTHON -I
import os, sys
from pathlib import Path
t = Path(os.environ["T"]); store = t / "mib"; store.mkdir(exist_ok=True)
if os.environ.get("NOPRIV"):
    print("wlan0     no private ioctls."); sys.exit(255)
_, dev, cmd, arg = sys.argv
if cmd == "set_mib":
    k, v = arg.split("=", 1)
    if k in os.environ.get("FAIL", "").split(): sys.exit(255)
    (store / k).write_text(v); sys.exit(0)
v = (store / arg).read_text() if (store / arg).exists() else os.environ.get("DEFAULT_" + arg, "0")
ints = {"psk_enable": 4, "wpa_cipher": 4, "wpa2_cipher": 4, "authtype": 4, "encmode": 1}
if arg in ints:
    b = int(v).to_bytes(ints[arg], "big")
elif arg == "hwaddr":
    b = bytes.fromhex(v)
else:
    b = (v.encode() + bytes(65))[:65 if arg == "passphrase" else 33]
print(f"{dev:<8.16}  get_mib:" + "".join(f"{x if x < 128 else x - 256}  " for x in b))
'''.replace("PYTHON", sys.executable)
FAKES = {
    "insmod": 'echo "insmod $*" >>"$T/log"',
    "ifconfig": 'echo "ifconfig $*" >>"$T/log"; [ -z "$NODEV" ]',
    "brctl": 'echo "brctl $*" >>"$T/log"',
}


class WifiUp(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        (self.t / "bin").mkdir()
        for name, body in {**FAKES, "iwpriv": None}.items():
            f = self.t / "bin" / name
            f.write_text(IWPRIV if body is None else f"#!/bin/sh\n{body}\n")
            f.chmod(0o755)
        (self.t / "psk").write_text(PSK)

    def run_up(self, mib=MIB, **env):
        (self.t / "mib.txt").write_text(mib)
        env = {"PATH": f"{self.t}/bin:/usr/bin:/bin", "T": str(self.t), "LOG": str(self.t / "para.log"),
               "MIB": str(self.t / "mib.txt"), "PSK": str(self.t / "psk"), "KO": "/lib/modules/8192cd.ko", **env}
        r = subprocess.run(["/bin/sh", str(WIFI_UP), "br0"], env=env, capture_output=True, text=True)
        log = (self.t / "para.log").read_text() if (self.t / "para.log").exists() else ""
        calls = (self.t / "log").read_text().splitlines() if (self.t / "log").exists() else []
        self.assertNotIn(PSK, r.stdout + r.stderr + log)
        return r, log, calls

    def assert_down(self, r, calls):
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("ifconfig wlan0 0.0.0.0 up", calls)
        self.assertFalse([c for c in calls if c.startswith("brctl addif")])
        self.assertEqual(calls[-1], "ifconfig wlan0 down")

    def test_read_back_brings_wlan0_into_br0(self):
        r, log, calls = self.run_up()
        self.assertEqual(r.returncode, 0, log)
        self.assertEqual(calls[-2:], ["ifconfig wlan0 0.0.0.0 up", "brctl addif br0 wlan0"])
        self.assertIn("wifi: ssid, WPA/WPA2-PSK and key read back; wlan0 up", log)
        self.assertEqual((self.t / "mib/hwaddr").read_text(), "00005e005301")   # the stock MAC through set_mib

    def test_no_private_ioctls_stays_down(self):   # what the unit's 6.18 did with U5
        r, log, calls = self.run_up(NOPRIV="1")
        self.assert_down(r, calls)
        self.assertIn("wifi: set_mib passphrase failed, wlan0 stays down", log)

    def test_a_dropped_security_mib_stays_down(self):
        for name, want in (("encmode", "encmode reads back '0', not 4"), ("wpa2_cipher", "wpa2_cipher reads back"),
                           ("ssid", "ssid not read back")):
            with self.subTest(name):
                self.setUp()
                r, log, calls = self.run_up(FAIL=name, DEFAULT_ssid="RTL8186-default")
                self.assert_down(r, calls)
                self.assertIn(want, log)

    def test_a_wrong_key_stays_down_without_printing_it(self):
        (self.t / "bin" / "iwpriv").write_text(IWPRIV.replace('(store / k).write_text(v)',
                                                              '(store / k).write_text(v[:-1] if k == "passphrase" else v)'))
        r, log, calls = self.run_up()
        self.assert_down(r, calls)
        self.assertIn("passphrase not read back", log)

    def test_an_open_mib_is_refused(self):
        r, log, calls = self.run_up(MIB.replace("psk_enable=3", "psk_enable=0").replace("encmode=4", "encmode=0"))
        self.assert_down(r, calls)
        self.assertIn("asks for an open AP", log)

    def test_no_wlan0_after_insmod(self):   # the emulator: 8192cd loads, finds no radio
        r, log, calls = self.run_up(NODEV="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("wifi: no wlan0 after insmod, wlan0 stays down", log)


if __name__ == "__main__":
    unittest.main()
