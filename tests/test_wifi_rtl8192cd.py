# SPDX-License-Identifier: GPL-2.0-only
"""M4: openwrt/feed/rtl8192cd/files/sbin/wifi, /etc/config/wireless -> iwpriv set_mib, against fake uci/iwpriv/ubus."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import m4_wifi  # noqa: E402
from tests.test_m4_wifi import BACKUP, h601  # noqa: E402
from tests import test_m4_wifi  # noqa: E402

WIFI = ROOT / "openwrt/feed/rtl8192cd/files/sbin/wifi"
# The MIBs the script may send that our 8192cd build has (in the strings of M3's 8192cd.ko and M5's vmlinux). The driver
# refuses any other name: hwaddr needs CONFIG_RTL_COMAPI_CFGFILE or SDIO_2_PORT, disable_txpwrlmt TXPWR_LMT.
MIBS = ("pwrlevelCCK_A pwrlevelCCK_B pwrlevelHT40_1S_A pwrlevelHT40_1S_B pwrdiffHT40_2S pwrdiffHT20 pwrdiffOFDM regdomain "
        "led_type xcap ther ssid band channel use40M 2ndchoffset hiddenAP qos_enable opmode authtype psk_enable encmode "
        "802_1x default_port wpa_cipher wpa2_cipher passphrase")
FAKES = {
    "uci": 'k=$3; v=$(grep -F "$k=" "$T/uci" | head -n 1); [ -n "$v" ] || exit 1; echo "${v#*=}"',
    # set_mib is logged and kept; get_mib answers from it the way the driver prints (decimal bytes, text NUL-ended)
    "iwpriv": f'case " {MIBS} " in *" ${{3%%=*}} "*) ;; *) echo "invalid mib name [$3]" >&2; exit 255 ;; esac; '
              'if [ "$2" = get_mib ]; then v=$(sed -n "s/^$3=//p" "$T/mib" | tail -n 1); case "$3" in '
              'ssid|passphrase) v="$(printf %s "$v" | hexdump -v -e \'/1 "%u "\') 0" ;; esac; echo "$1 get_mib:$v"; exit; fi; '
              'echo "iwpriv $*" >>"$T/log"; [ -z "$FAIL" ] || case "$3" in "$FAIL"*) exit 255 ;; esac; '
              'echo "$3" >>"$T/mib"',
    "ifconfig": '[ $# = 1 ] && { echo "UP BROADCAST RUNNING"; exit; }; echo "ifconfig $*" >>"$T/log"',
    "insmod": 'echo "insmod $*" >>"$T/log"; [ -z "$NODEV" ] || exit 19; touch "$T/loaded"',
    "lsmod": '[ -f "$T/loaded" ] && echo "8192cd 1 0"; true',
    "ip": '[ -f "$T/loaded" ]',
    "ubus": 'echo "ubus $*" >>"$T/log"',
    "logger": 'echo "logger $*" >>"$T/log"',
    "uname": "echo 6.18.66",
}
CONFIG = {"radio0.channel": "auto", "radio0.htmode": "HT20", "@wifi-iface[0].ssid": "N302R",
          "@wifi-iface[0].encryption": "psk-mixed+ccmp", "@wifi-iface[0].key": "not-the-real-key",
          "@wifi-iface[0].network": "lan"}


class Wifi(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        (self.t / "bin").mkdir()
        for name, body in FAKES.items():
            f = self.t / "bin" / name
            f.write_text(f"#!/bin/sh\n{body}\n")
            f.chmod(0o755)
        (self.t / "boot").write_bytes(h601()[:0x10000] + bytes(0x10000 - 0x7000))

    def run_wifi(self, *args, config=CONFIG, **env):
        (self.t / "uci").write_text("".join(f"wireless.{k}={v}\n" for k, v in config.items()))
        env = {"PATH": f"{self.t}/bin:/usr/bin:/bin", "T": str(self.t), "STATE": str(self.t / "state"),
               "BOOT": str(self.t / "boot"), "PARA_LOG": str(self.t / "para.log"), **env}
        return subprocess.run(["/bin/sh", str(WIFI), *args], env=env, capture_output=True, text=True)

    def log(self):
        p = self.t / "log"
        return p.read_text().splitlines() if p.exists() else []

    def test_mibs_match_the_stock_settings(self):
        r = self.run_wifi("mibs")
        self.assertEqual(r.returncode, 0, r.stderr)
        stock = m4_wifi.ap(test_m4_wifi.Ap.STOCK)
        lines = r.stdout.split()
        self.assertEqual([x for x in lines if not x.startswith(("2ndchoffset", "default_port"))], stock)
        self.assertNotIn("not-the-real-key", r.stdout)

    def test_the_stock_uci_file_gives_the_stock_mibs(self):
        for change in ({}, {"ENCRYPT": b"\x04"}, {"CHANNEL": b"\x06", "CHANNEL_BONDING": b"\x01", "BAND": b"\x0b"}):
            row = {**test_m4_wifi.Ap.STOCK, **change}
            config, section = {}, None
            for line in m4_wifi.uci(row, "it's-a-key").splitlines():
                if line.startswith("config "):
                    section = "radio0" if "wifi-device" in line else "@wifi-iface[0]"
                elif line.strip():
                    k, v = line.split(None, 2)[1:]
                    config[f"{section}.{k}"] = v[1:-1].replace("'\\''", "'")
            self.assertEqual(config["@wifi-iface[0].key"], "it's-a-key")
            r = self.run_wifi("mibs", config=config)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = [x for x in r.stdout.split() if not x.startswith(("2ndchoffset", "default_port"))]
            self.assertEqual(got, m4_wifi.ap(row), change)

    def test_encryption_and_htmode_variants(self):
        for enc, htmode, want in [
            ("psk2", "HT40+", ["band=10", "use40M=1", "2ndchoffset=2", "psk_enable=2", "encmode=4", "wpa_cipher=0", "wpa2_cipher=8"]),
            ("psk+tkip", "NOHT", ["band=2", "psk_enable=1", "encmode=2", "wpa_cipher=2", "wpa2_cipher=0"]),
            ("psk-mixed+tkip+ccmp", "HT20", ["psk_enable=3", "wpa_cipher=10", "wpa2_cipher=10"]),
            ("none", "HT20", ["psk_enable=0", "encmode=0", "802_1x=0", "default_port=1", "wpa2_cipher=0"]),
        ]:
            r = self.run_wifi("mibs", config={**CONFIG, "@wifi-iface[0].encryption": enc, "radio0.htmode": htmode})
            self.assertEqual(r.returncode, 0, r.stderr)
            for w in want:
                self.assertIn(w, r.stdout.split(), (enc, htmode))

    def test_refuses_what_the_driver_cannot_do(self):
        for change in ({"@wifi-iface[0].encryption": "sae"}, {"@wifi-iface[0].encryption": "wep-open"},
                       {"radio0.htmode": "VHT80"}, {"@wifi-iface[0].ssid": "x" * 33}):
            r = self.run_wifi("mibs", config={**CONFIG, **change})
            self.assertNotEqual(r.returncode, 0, change)

    def test_calib_matches_the_python_decoder(self):
        r = self.run_wifi("calib", str(self.t / "boot"))
        self.assertEqual(r.stdout.split(), m4_wifi.calib(h601()))

    @unittest.skipUnless(BACKUP.exists(), "no T3c backup")
    def test_calib_of_the_units_own_flash(self):
        r = self.run_wifi("calib", str(BACKUP))
        self.assertEqual(r.stdout.split(), m4_wifi.calib(BACKUP.read_bytes()))

    def test_up_writes_calibration_then_config_then_key_then_bridges(self):
        r = self.run_wifi("up")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log()
        sets = [x.split(" ", 3)[3] for x in log if x.startswith("iwpriv")]
        calib = [c for c in m4_wifi.calib(h601()) if not c.startswith("hwaddr=")]   # no hwaddr MIB (U6)
        self.assertEqual(sets[:len(calib)], calib)
        self.assertEqual(sets[-1], "passphrase=not-the-real-key")
        self.assertLess(log.index("ifconfig wlan0 down"), log.index(f"iwpriv wlan0 set_mib {sets[0]}"))
        self.assertEqual(log[-3:], ["ifconfig wlan0 up", 'ubus call network.interface.lan add_device {"name":"wlan0"}',
                                    "logger -t wifi wlan0 RUNNING"])
        self.assertTrue(log[0].startswith("logger -t wifi insmod 8192cd"))
        self.assertIn("insmod /lib/modules/6.18.66/8192cd.ko", log)
        self.assertEqual((self.t / "state").read_text(), "up: N302R on lan\n")
        self.assertNotIn("not-the-real-key", "\n".join(x for x in log if not x.startswith("iwpriv")) + r.stdout + r.stderr)

    def test_a_refused_mib_leaves_wlan0_down(self):
        r = self.run_wifi("up", FAIL="channel")
        self.assertNotEqual(r.returncode, 0)
        log = self.log()
        self.assertEqual(log[-2], "ifconfig wlan0 down")
        self.assertNotIn("ifconfig wlan0 up", log)
        self.assertFalse(any(x.startswith("ubus") for x in log))
        self.assertEqual((self.t / "state").read_text(), "failed: set_mib channel\n")

    def test_no_device_fails_closed_and_logs_to_the_parachute(self):
        (self.t / "para.log").write_text("stage 3\n")
        r = self.run_wifi("up", NODEV="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.t / "para.log").read_text(), "stage 3\nwifi: insmod 8192cd\nwifi: failed: insmod 8192cd\n")
        self.assertFalse(any(x.startswith("iwpriv") for x in self.log()))

    def test_n302r_para_gets_the_steps_and_stage_4(self):
        f = self.t / "bin/n302r-para"
        f.write_text('#!/bin/sh\necho "n302r-para $*" >>"$T/log"\n')
        f.chmod(0o755)
        r = self.run_wifi("up")
        self.assertEqual(r.returncode, 0, r.stderr)
        para = [x for x in self.log() if x.startswith("n302r-para")]
        self.assertEqual(para, ["n302r-para log wifi: insmod 8192cd", "n302r-para log wifi: wlan0 RUNNING",
                                "n302r-para stage 4 wlan0 RUNNING"])

    def test_built_in_driver_is_started_through_its_parameter(self):
        """M5: 8192cd is in the kernel; /sys/module/8192cd/parameters/start probes it, no insmod."""
        start = self.t / "start"
        start.write_text("")
        (self.t / "bin/ip").write_text('#!/bin/sh\n[ -s "$T/start" ]\n')
        r = self.run_wifi("up", START=str(start))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(start.read_text(), "1\n")
        self.assertTrue(self.log()[0].startswith("logger -t wifi start 8192cd"))
        self.assertFalse(any(x.startswith("insmod") for x in self.log()))

    def test_short_key_and_missing_calibration_refuse_before_insmod(self):
        for kw in ({"config": {**CONFIG, "@wifi-iface[0].key": "short"}}, {"BOOT": "/dev/null"}):
            r = self.run_wifi("up", **kw)
            self.assertNotEqual(r.returncode, 0, kw)
            self.assertFalse(any(x.startswith("insmod") for x in self.log()), kw)

    def test_disabled_radio_stays_down(self):
        r = self.run_wifi("up", config={**CONFIG, "radio0.disabled": "1"})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.log(), ["ifconfig wlan0 down"])


if __name__ == "__main__":
    unittest.main()
