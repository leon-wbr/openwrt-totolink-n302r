# SPDX-License-Identifier: GPL-2.0-only
"""openwrt/feed/n302r-wifi-import: the stock Wi-Fi settings from the COMPCS block at flash 0xc000 into
/etc/config/wireless at first boot, built and run on the Mac against synthetic flash images (fake key)."""
import os
import re
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "openwrt/feed/n302r-wifi-import/src/wifi-import.c"
FAKE_KEY = "fake-key-for-tests-0123"
FAKE_ADMIN = "fake-admin-pw-42"


def lzss_literal(data):
    """Realtek's LZSS (N 4096, F 18) with every byte a literal: a flag byte 0xff before each 8."""
    out = bytearray()
    for i in range(0, len(data), 8):
        out.append(0xFF)
        out += data[i:i + 8]
    return bytes(out)


def lzss(data):
    """Realtek's LZSS, greedy: a (12-bit ring position, length 3-18) pair wherever the last 4078 bytes repeat."""
    toks, heads, i = [], {}, 0
    while i < len(data):
        best, at = 0, 0
        for p in reversed(heads.get(data[i:i + 3], [])):
            if i - p > 4078:
                break
            n = 0
            while n < 18 and i + n < len(data) and data[p + n] == data[i + n]:
                n += 1
            if n > best:
                best, at = n, p
        if best >= 3:
            pos = (at + 4078) & 4095
            toks.append(bytes([pos & 0xFF, (pos >> 4) & 0xF0 | (best - 3)]))
        else:
            best = 1
            toks.append(data[i:i + 1])
        for j in range(i, i + best):
            heads.setdefault(data[j:j + 3], []).append(j)
        i += best
    out = bytearray()
    for g in range(0, len(toks), 8):
        out.append(sum(1 << k for k, t in enumerate(toks[g:g + 8]) if len(t) == 1))
        out += b"".join(toks[g:g + 8])
    return bytes(out)


def tlv(ident, val):
    return struct.pack(">HH", ident, len(val)) + val


def wlan_row(ssid=b"N302R", encrypt=6, auth=2, wpa=2, wpa2=2, key=FAKE_KEY.encode(), fmt=0, channel=0, band=10,
             hidden=0, disabled=0, wmm=1, bonding=0):
    return b"".join([
        tlv(0x0001, ssid.ljust(33, b"\0")), tlv(0x0002, bytes([channel])), tlv(0x0015, bytes([hidden])),
        tlv(0x0016, bytes([disabled])), tlv(0x004a, bytes([band])), tlv(0x0019, bytes([encrypt])),
        tlv(0x001c, bytes([auth])), tlv(0x001d, bytes([wpa])), tlv(0x001e, key.ljust(65, b"\0")),
        tlv(0x0024, bytes([fmt])), tlv(0x0026, bytes([wpa2])), tlv(0x0059, bytes([wmm])), tlv(0x011c, bytes([bonding])),
    ])


# every password, PSK, WEP key, PIN and account name apmib keeps (ids from libapmib's table)
SECRETS = {0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x0b, 0x1e, 0x22, 0x2a, 0x47, 0x49, 0x6a, 0x6b, 0x94, 0x95, 0xb6,
           0xb7, 0xbe, 0xbf, 0x115, 0x14e, 0x14f, 0x1e7, 0x1e9, 0x231, 0x2bf, 0x2c0, 0x2c4, 0x2c5, 0x2c7, 0x2d5, 0x578,
           0x579, 0x57a, 0x5b0, 0x5b5, 0x5dc, 0x5dd, 0x5de, 0x5df, 0x5e0, 0x5e1, 0x83e, 0x840, 0x841, 0x842, 0x843,
           0xbba, 0xc83}


def lzss_decode(comp):
    ring, r, out, pos, flags = bytearray(b" " * 4096), 4078, bytearray(), 0, 0
    while True:
        flags >>= 1
        if not flags & 256:
            if pos >= len(comp):
                return bytes(out)
            flags, pos = comp[pos] | 0xFF00, pos + 1
        if flags & 1:
            if pos >= len(comp):
                return bytes(out)
            c, pos = comp[pos], pos + 1
            out.append(c)
            ring[r], r = c, (r + 1) & 4095
        else:
            if pos + 1 >= len(comp):
                return bytes(out)
            i, j, pos = comp[pos] | (comp[pos + 1] & 0xF0) << 4, (comp[pos + 1] & 0x0F) + 2, pos + 2
            for k in range(j + 1):
                c = ring[(i + k) & 4095]
                out.append(c)
                ring[r], r = c, (r + 1) & 4095


def scrub(boot, key=FAKE_KEY.encode(), admin=b""):
    """The unit's own COMPCS with every secret zeroed, wlan0's PSK set to KEY and the web admin password to ADMIN, the
    checksum redone and packed back into the same 0xc000 slot (what follows it in the block stays as it was)."""
    n, = struct.unpack(">I", boot[0xc008:0xc00c])
    body = bytearray(lzss_decode(boot[0xc00c:0xc00c + n]))
    first = [True]

    def walk(lo, hi):
        while lo + 4 <= hi:
            ident, ln = struct.unpack(">HH", body[lo:lo + 4])
            if ident & 0x8000:
                walk(lo + 4, lo + 4 + ln)
            elif ident in SECRETS:
                val = key if ident == 0x1e and first[0] else admin if ident == 0xb7 else b""
                first[0] = first[0] and ident != 0x1e
                body[lo + 4:lo + 4 + ln] = val.ljust(ln, b"\0")[:ln]
            lo += 4 + ln
    walk(8, len(body) - 1)
    body[-1] = -sum(body[8:-1]) & 0xFF
    comp = lzss(bytes(body))
    assert len(comp) <= n, f"scrubbed COMPCS packs to {len(comp)} B, the slot has {n}"
    out = bytearray(boot)
    out[0xc000:0xc00c + n] = boot[0xc000:0xc008] + struct.pack(">I", len(comp)) + comp.ljust(n, b"\xff")
    return bytes(out)


def flash(rows=None, magic=b"COMPCS", body_head=b"6g03", admin=FAKE_ADMIN.encode()):
    rows = [wlan_row()] if rows is None else rows
    top = b"" if admin is None else tlv(0x00b6, b"admin".ljust(31, b"\0")) + tlv(0x00b7, admin.ljust(31, b"\0"))
    body = tlv(0x0123, b"\x01\x02") + top + tlv(0x8065, b"".join(rows)) + tlv(0x0124, b"\x00")
    body = body_head + struct.pack(">I", len(body) + 1) + body + bytes([-sum(body) & 0xFF])
    comp = lzss_literal(body)
    img = bytearray(b"\xff" * 0x10000)
    img[0xc000:0xc00c] = magic + b"\x00\x06" + struct.pack(">I", len(comp))
    img[0xc00c:0xc00c + len(comp)] = comp
    return bytes(img)


class WifiImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.bin = Path(cls.tmp.name) / "wifi-import"
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-o", str(cls.bin), str(SRC)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def password(self, img):
        """wifi-import -p BOOT: stock's admin password on stdout, for the first boot's `passwd root`."""
        d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        (d / "boot").write_bytes(img)
        return subprocess.run([str(self.bin), "-p", str(d / "boot")], capture_output=True, text=True)

    def run_on(self, img):
        d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        (d / "boot").write_bytes(img)
        r = subprocess.run([str(self.bin), str(d / "boot"), str(d / "wireless")], capture_output=True, text=True)
        out = d / "wireless"
        return r, (out.read_text() if out.exists() else None), out

    def test_stock_wpa_wpa2_becomes_the_m4_config(self):
        r, cfg, out = self.run_on(flash())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(oct(out.stat().st_mode & 0o777), "0o600")
        self.assertIn("config wifi-device 'radio0'\n\toption type 'rtl8192cd'\n", cfg)
        self.assertIn("\toption channel 'auto'\n", cfg)
        self.assertIn("\toption htmode 'HT20'\n", cfg)
        self.assertIn("config wifi-iface 'default_radio0'\n", cfg)
        for want in ("device 'radio0'", "network 'lan'", "mode 'ap'", "ssid 'N302R'", "encryption 'psk-mixed+ccmp'",
                     "hidden '0'", "wmm '1'", f"key '{FAKE_KEY}'"):
            self.assertIn(f"\toption {want}\n", cfg)
        self.assertNotIn(FAKE_KEY, r.stdout + r.stderr)

    def test_ciphers_and_channel(self):
        _, cfg, _ = self.run_on(flash([wlan_row(encrypt=4, wpa=0, wpa2=3, channel=6, bonding=1)]))
        self.assertIn("encryption 'psk2+tkip+ccmp'", cfg)
        self.assertIn("channel '6'", cfg)
        self.assertIn("htmode 'HT40'", cfg)
        _, cfg, _ = self.run_on(flash([wlan_row(encrypt=2, wpa=1, wpa2=0, band=1)]))
        self.assertIn("encryption 'psk+tkip'", cfg)
        self.assertIn("htmode 'NOHT'", cfg)
        _, cfg, _ = self.run_on(flash([wlan_row(encrypt=6, wpa2=3)]))
        self.assertIn("encryption 'psk-mixed+tkip+ccmp'\n", cfg)

    def test_only_the_first_row_is_wlan0(self):
        _, cfg, _ = self.run_on(flash([wlan_row(), wlan_row(ssid=b"N302R1", key=b"other-key-for-row-2")]))
        self.assertIn("ssid 'N302R'\n", cfg)
        self.assertNotIn("other-key", cfg)

    def test_quotes_are_escaped(self):
        _, cfg, _ = self.run_on(flash([wlan_row(ssid=b"it's", key=b"pa'ss-word-1")]))
        self.assertIn("ssid 'it'\\''s'", cfg)
        self.assertIn("key 'pa'\\''ss-word-1'", cfg)

    def test_disabled_stock_wlan_stays_disabled(self):
        _, cfg, _ = self.run_on(flash([wlan_row(disabled=1)]))
        self.assertIn("\toption disabled '1'\n", cfg)

    def test_refusals_write_nothing_and_never_print_the_key(self):
        cases = {
            "open": flash([wlan_row(encrypt=0)]),
            "WEP": flash([wlan_row(encrypt=1)]),
            "RADIUS": flash([wlan_row(auth=1)]),
            "short key": flash([wlan_row(key=b"short")]),
            "no COMPCS": flash(magic=b"COMPDS"),
            "not a CS body": flash(body_head=b"6G03"),
            "no wlan table": flash(rows=[]),
            "erased": b"\xff" * 0x10000,
            "truncated": flash()[:0xc010],
        }
        for what, img in cases.items():
            with self.subTest(what):
                r, cfg, _ = self.run_on(img)
                self.assertNotEqual(r.returncode, 0)
                self.assertIsNone(cfg)
                self.assertTrue(r.stderr.startswith("wifi-import: "), r.stderr)
                self.assertNotIn(FAKE_KEY, r.stdout + r.stderr)

    def test_admin_password_for_root(self):
        r = self.password(flash())
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, FAKE_ADMIN + "\n", ""))
        r = self.password(flash([wlan_row(encrypt=0)]))   # an open AP doesn't matter here
        self.assertEqual(r.stdout, FAKE_ADMIN + "\n")

    def test_admin_password_refusals_print_nothing_on_stdout(self):
        cases = {
            "empty": flash(admin=b""),
            "missing": flash(admin=None),
            "control character": flash(admin=b"pass\nword"),
            "erased": b"\xff" * 0x10000,
        }
        for what, img in cases.items():
            with self.subTest(what):
                r = self.password(img)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(r.stdout, "")
                self.assertTrue(r.stderr.startswith("wifi-import: "), r.stderr)

    def test_hex_psk(self):
        hexkey = "ab" * 32
        _, cfg, _ = self.run_on(flash([wlan_row(key=hexkey.encode(), fmt=1)]))
        self.assertIn(f"key '{hexkey}'", cfg)
        r, cfg, _ = self.run_on(flash([wlan_row(key=b"not-hex-but-format-1", fmt=1)]))
        self.assertNotEqual(r.returncode, 0)

    def backup(self):
        main = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True).stdout.strip()
        b = Path(os.environ.get("N302R_BACKUP", Path(main).parent / "backup")) / "mtd0.bin"
        if not b.exists():
            self.skipTest(f"{b} missing")
        return b.read_bytes()[:0x10000]

    def test_scrub_keeps_the_units_settings_and_drops_every_secret(self):
        """T-emu-7's flash: the unit's own COMPCS, so stock still boots on it, with a fake key and no real secret."""
        orig = self.backup()
        fake = scrub(orig)
        n, = struct.unpack(">I", orig[0xc008:0xc00c])
        self.assertEqual(fake[:0xc000], orig[:0xc000])
        self.assertEqual(fake[0xc00c + n:], orig[0xc00c + n:])
        old = lzss_decode(orig[0xc00c:0xc00c + n])
        m, = struct.unpack(">I", fake[0xc008:0xc00c])
        new = lzss_decode(fake[0xc00c:0xc00c + m])
        self.assertEqual(len(new), len(old))
        self.assertEqual(sum(new[8:]) & 0xFF, 0, "checksum")
        self.assertEqual(sum(a != b for a, b in zip(old, new)) > 0, True)
        secrets, pos = [], 8

        def walk(buf, lo, hi):
            while lo + 4 <= hi:
                ident, ln = struct.unpack(">HH", buf[lo:lo + 4])
                if ident & 0x8000:
                    walk(buf, lo + 4, lo + 4 + ln)
                elif ident in SECRETS and buf[lo + 4:lo + 4 + ln].strip(b"\0"):
                    secrets.append(bytes(buf[lo + 4:lo + 4 + ln]).split(b"\0")[0])
                lo += 4 + ln
        walk(old, pos, len(old) - 1)
        self.assertTrue(secrets, "the backup should have secrets to drop")
        left = sum(1 for v in secrets if len(v) >= 4 and v in new)
        self.assertEqual(left, 0, f"{left} of the unit's secrets survive the scrub")   # count only, never the value
        r, cfg, _ = self.run_on(fake)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(re.search(r"\toption ssid '[^']+'\n", cfg), "no ssid")   # the unit's own SSID
        self.assertIn(f"\toption key '{FAKE_KEY}'\n", cfg)

    def test_bad_checksum_is_refused(self):
        img = bytearray(flash())
        body = bytearray(lzss_decode(img[0xc00c:0xc00c + struct.unpack(">I", img[0xc008:0xc00c])[0]]))
        body[-1] ^= 1
        comp = lzss_literal(bytes(body))
        img[0xc008:0xc00c] = struct.pack(">I", len(comp))
        img[0xc00c:0xc00c + len(comp)] = comp
        r, cfg, _ = self.run_on(bytes(img))
        self.assertNotEqual(r.returncode, 0)
        self.assertIsNone(cfg)
        self.assertIn("checksum", r.stderr)

    def test_the_units_backup_decodes_without_printing_the_key(self):
        r, cfg, _ = self.run_on(self.backup())   # cfg holds the real key: no assert may print it
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(re.search(r"\toption ssid '[^']+'\n", cfg), "no ssid")
        self.assertTrue("\toption encryption 'psk-mixed+ccmp'\n" in cfg, "not psk-mixed+ccmp")
        self.assertTrue("\toption key '" in cfg, "no key")
        self.assertEqual(r.stdout + r.stderr, "")

    def test_the_units_backup_has_an_admin_password(self):
        r = self.password(self.backup())   # stdout is the real password: no assert may print it
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(len(r.stdout) > 1 and r.stdout.endswith("\n"), "no password line")


if __name__ == "__main__":
    unittest.main()
