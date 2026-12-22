# SPDX-License-Identifier: GPL-2.0-only
"""T-emu-1..3: the rtl8196e emulator against the unit's real flash (run with tests/emu/run.sh)."""
import hashlib
import json
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from tests import test_wifi_import, test_wifi_rtl8192cd
from tests.emu import emu

BOOT = r"Jump to image start=0x80500000"
ANY_BOOT = r"Jump to image start=0x8[0-9a-f]{7}"  # M5's zboot loads after the bigger kernel
KERNEL = r"Probing RTL8186 10/100 NIC"  # the stock 2.6.30 console is quiet: no "Linux version" line


def webui_mod():
    sys.path.insert(0, str(emu.ROOT / "tools"))
    import webui
    return webui


def needs_qemu(cls):
    return unittest.skipUnless(emu.QEMU.exists() and (emu.BACKUP / "mtd0.bin").exists(),
                               f"needs {emu.QEMU} and {emu.BACKUP}/mtd0.bin")(cls)


@needs_qemu
class T1_irq(unittest.TestCase):
    def test_pending_irq_after_sleep(self):
        """T-emu-1irq: take a pending interrupt when Status.IEc is restored."""
        flash = bytearray(emu.FLASH_SIZE)
        # Warm the translated block following mtc0, then repeat with IP0 pending.
        code = [
            0x3c0bb800, 0x356b2000,  # t3 = UART0
            0x3c080040, 0x35080100,  # t0 = BEV | IM0
            0x35090001,             # t1 = t0 | IEc
            0x340a0000,             # t2 = 0
            0x40896000,             # enable: mtc0 t1, Status
            0x40886000,             # mtc0 t0, Status (must not get here on second pass)
            0x15400005, 0x340a0100, # bnez t2, missed / t2 = IP0
            0x408a6800,             # mtc0 t2, Cause
            0x42000038,             # sleep with IEc clear
            0x1000fff9, 0,          # b enable / nop
        ]
        struct.pack_into(f">{len(code)}I", flash, 0, *code)
        # BEV exception vector. Only an interrupt at the instruction after
        # the enable counts. Reject a trap or a late interrupt.
        vector = [
            0x400d6800, 0x400e7000,  # mfc0 t5, Cause / mfc0 t6, EPC
            0x31ad007c,             # t5 = ExcCode bits
            0x3c0fbfc0, 0x35ef001c, # t7 = reset vector + 7 words
            0x15cf0007, 0,          # bne t6, t7, fail / nop
            0x15a00005, 0,          # bnez t5, fail / nop
        ]
        struct.pack_into(f">{len(vector)}I", flash, 0x180, *vector)
        passed = 0x180 + 4 * len(vector)
        for offset, marker in ((len(code) * 4, "F"), (passed, "P"), (passed + 16, "F")):
            struct.pack_into(">4I", flash, offset, 0x340c0000 | ord(marker), 0xa16c0000, 0x1000ffff, 0)
        e = emu.Emu(flash, emu.run_dir("t1irq"))
        try:
            self.assertEqual(e.expect("[FP]", 5)[0], b"P")
        finally:
            e.stop()


class T1_stock_boot(unittest.TestCase):
    """The stock flash boots through the stock bootloader and 2.6.30 to the stock userland."""

    def test_stock_flash_boots_to_userland(self):
        e = emu.Emu(emu.stock_flash(), emu.run_dir("t1"))
        try:
            e.expect(r"RealTek\(RTL8196E\).*v1\.4", 30)
            e.expect(BOOT, 60)
            e.expect(KERNEL, 60)
            e.expect(r"init started: BusyBox", 120)
            e.expect(r"boa: starting server", 120)
            self.assertIn(b"Server: Boa/", emu.http_get())   # the stock web UI over the LAN
        finally:
            e.stop()
            print("\n--- T-emu-1 console tail ---\n" + e.tail(30))


@needs_qemu
class T2_download_mode(unittest.TestCase):
    """A bad cr6c magic sends the bootloader to TFTP download mode; the recovery image restores it."""

    def test_corrupt_kernel_magic_recovers_over_tftp(self):
        stock = emu.stock_flash()
        flash = bytearray(stock)
        flash[emu.KERNEL_OFF:emu.KERNEL_OFF + 4] = b"xr6c"
        e = emu.Emu(flash, emu.run_dir("t2"), restrict=False)
        try:
            e.expect(r"RealTek\(RTL8196E\)", 30)
            e.expect(r"<RealTek>", 120)
            self.assertNotIn(b"Jump to image", e.buf)
            emu.tftp_put((emu.BACKUP / "recovery-cr6c-r6cr.bin").read_bytes(), timeout=300)
            e.expect(r"Success", 60)
            e.expect(r"Booting|RealTek\(RTL8196E\)", 600)
            e.expect(BOOT, 120)
            e.expect(KERNEL, 60)
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], b"cr6c")
            self.assertEqual(diff_ranges(e.flash_now()[:0x400000], stock), [],   # offsets only: the flash holds secrets
                             "the recovered flash differs from the backup")
        finally:
            e.stop()
            print("\n--- T-emu-2 console tail ---\n" + e.tail(30))


@needs_qemu
class T3_openwrt(unittest.TestCase):
    """An OpenWrt/6.18 .web image written the way boa writes it: hand-off, parachute ARM, ssh, DISARM, and the
    no-success path back into download mode."""

    image = Path(os.environ.get("EMU_T3_IMAGE", emu.MAIN / "out/n302r-openwrt.web"))
    ARMED, DISARMED = b"xr6c", b"cr6c"                            # the header at 0x60000 that para flips

    def setUp(self):
        if not self.image.exists():
            self.skipTest(f"blocked on totolink-5/6's image: {self.image} is missing (set EMU_T3_IMAGE)")
        self.flash = emu.web_upgrade(emu.stock_flash(), self.image.read_bytes())

    def boot_armed(self, name, at_handoff=None, **kw):
        e = emu.Emu(self.flash, emu.run_dir(name), **kw)
        try:
            e.expect(r"RealTek\(RTL8196E\)", 30)
            e.expect(BOOT, 120)                               # stock stage 2 accepted cr6c and the rootfs
            if at_handoff:
                at_handoff(e)
            e.expect(r"built-in shell", 180)                  # /init's console shell (6.18 boots quiet)
            self.wait_magic(e, self.ARMED, 60)                   # ARMED: the next reset goes to download mode
            e.send("\nuname -r\n")
            e.expect(r"\n6\.18\.", 30)
        except BaseException:
            e.stop()                                          # else qemu keeps the host ports for the next test
            raise
        return e

    def wait_magic(self, e, magic, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4] == magic:
                return
            time.sleep(1)
        self.fail(f"flash 0x60000 never read {magic!r}: {e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4]!r}\n"
                  + e.tail())

    def test_a_arms_answers_ssh_and_disarms_on_success(self):
        e = self.boot_armed("t3a")
        try:
            self.assertTrue(emu.ssh_banner().startswith(b"SSH-2.0-dropbear"))
            pinned = os.environ.get("EMU_T3_KNOWN_HOSTS")      # the image's build-time host key
            if pinned:
                want = {tuple(l.split()[1:3]) for l in Path(pinned).read_text().splitlines() if l.strip()}
                got = subprocess.run(["ssh-keyscan", "-T", "60", "-t", "ed25519", "-p", str(emu.SSH_PORT),
                                      "127.0.0.1"], capture_output=True, text=True).stdout
                self.assertTrue({tuple(l.split()[1:3]) for l in got.splitlines() if l.strip()} & want,
                                f"host key differs from {pinned}: {got!r}")
            e.send("\npara disarm && echo DIS''ARM-OK\n")         # what the success loop runs
            e.expect(r"DISARM-OK", 60)
            self.wait_magic(e, self.DISARMED, 10)
        finally:
            e.stop()
            print("\n--- T-emu-3a console tail ---\n" + e.tail(30))

    def test_b_without_success_the_watchdog_lands_in_download_mode(self):
        e = self.boot_armed("t3b", restrict=False)
        try:
            # no magic close, so /dev/watchdog stays armed (this BusyBox has no pidof)
            e.send("\nkill -9 $(ps | grep '[w]atchdog -T' | cut -c1-6)\n")
            e.expect(r"watchdog did not stop", 30)
            # The core feeds the hardware until the daemon's 30 s timeout lapses, then the 671 s hardware
            # window (OVSEL 9 at 25 kHz, drivers/watchdog/rtl819x_wdt.c) runs out.
            e.expect(r"Booting\.\.\.", 30 + 671 + 120)
            e.expect(r"<RealTek>", 60)
            self.assertNotIn(b"Jump to image", e.buf[e.mark:])
            emu.tftp_put((emu.BACKUP / "recovery-cr6c-r6cr.bin").read_bytes(), timeout=300)
            e.expect(BOOT, 600)
            e.expect(KERNEL, 60)
        finally:
            e.stop()
            print("\n--- T-emu-3b console tail ---\n" + e.tail(30))


def diff_ranges(a, b):
    """[(start, end)] of the byte runs where a and b differ, runs closer than 16 bytes merged."""
    out = []
    for i in (i for i in range(len(a)) if a[i] != b[i]):
        if out and i - out[-1][1] < 16:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [tuple(r) for r in out]


@needs_qemu
class T4_real_upgrade(unittest.TestCase):
    """The unit's own stock boa and /bin/fwd write the image (not our model of them): the flash must match
    emu.web_upgrade(), and the stock bootloader must boot it to /init's ARM."""

    image = T3_openwrt.image

    def setUp(self):
        if not self.image.exists():
            self.skipTest(f"{self.image} is missing (set EMU_T3_IMAGE)")
        self.webui = webui_mod()

    def test_stock_web_upgrade_writes_what_the_model_writes_and_arms(self):
        stock, data = emu.stock_flash(), self.image.read_bytes()
        d = emu.run_dir("t4")
        e = emu.Emu(stock, d)
        try:
            e.expect(r"boa: starting server", 180)
            self.assertIn(b"Server: Boa/", emu.http_get())
            self.webui.login("127.0.0.1", emu.WEB_PORT)
            code, body = self.webui.upload("127.0.0.1", emu.WEB_PORT, data, self.image.name)
            (d / "upgrade-reply.html").write_text(body)
            self.assertEqual(code, 302, body[:400])
            self.assertIn("countDownPage", body)
            code, _ = self.webui.request("127.0.0.1", emu.WEB_PORT, "GET", "/countDownPage.htm")
            self.assertEqual(code, 200)
            t0 = time.time()
            e.expect(r"RealTek\(RTL8196E\)", 600)             # fwd wrote and rebooted
            written = e.flash_now()                           # before /init can ARM
            (d / "flash-after-fwd.bin").write_bytes(written)
            print(f"\nfwd write to reboot: {time.time() - t0:.1f} s")
            model = bytes(emu.web_upgrade(stock, data))
            diffs = diff_ranges(written, model)
            (d / "diff.txt").write_text("".join(f"{a:#08x}-{b:#08x}\n" for a, b in diffs))
            self.assertEqual(diffs, [], f"real fwd differs from the model at {diffs[:20]}")
            e.expect(BOOT, 120)
            e.expect(r"built-in shell", 180)
            end = time.time() + 60
            while e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4] != b"xr6c":
                self.assertLess(time.time(), end, "never ARMed\n" + e.tail())
                time.sleep(1)
        finally:
            e.stop()
            print("\n--- T-emu-4 console tail ---\n" + e.tail(40))


def lan_client_udp(port, dst=("10.0.2.2", 0), me="192.168.1.33", gw="192.168.1.1", payload=b"n302r-nat", timeout=60):
    """A LAN host on a QEMU socket cable (length-prefixed Ethernet frames on 127.0.0.1:port): it answers ARP, resolves
    the router and sends one UDP datagram to dst through it. Returns the reply's payload (None on timeout)."""
    import socket as so
    mac, ip, gwip, dip = b"\x02\0\0\0\0\x33", so.inet_aton(me), so.inet_aton(gw), so.inet_aton(dst[0])

    def csum(b):
        b += b"\0" * (len(b) % 2)
        t = sum(struct.unpack(f">{len(b) // 2}H", b))
        t = (t >> 16) + (t & 0xffff)
        return ~(t + (t >> 16)) & 0xffff

    def arp(op, tmac, tip):
        return struct.pack(">HHBBH", 1, 0x800, 6, 4, op) + mac + ip + tmac + tip

    end = time.time() + timeout
    while True:
        try:
            c = so.create_connection(("127.0.0.1", port), timeout=5)
            break
        except OSError:
            if time.time() > end:
                raise
            time.sleep(1)
    send = lambda dmac, typ, body: c.sendall(struct.pack(">I", 14 + len(body)) + dmac + mac + struct.pack(">H", typ) + body)
    buf, gwmac, sent = b"", None, 0
    c.settimeout(1)
    while time.time() < end:
        if gwmac is None:
            send(b"\xff" * 6, 0x806, arp(1, b"\0" * 6, gwip))
        elif time.time() - sent > 3:
            udp = struct.pack(">HHHH", 40000, dst[1], 8 + len(payload), 0) + payload
            ph = ip + dip + struct.pack(">BBH", 0, 17, len(udp))
            udp = udp[:6] + struct.pack(">H", csum(ph + udp) or 0xffff) + udp[8:]
            hdr = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 1, 0, 64, 17, 0, ip, dip)
            send(gwmac, 0x800, hdr[:10] + struct.pack(">H", csum(hdr)) + hdr[12:] + udp)
            sent = time.time()
        try:
            buf += c.recv(4096)
        except so.timeout:
            continue
        while len(buf) >= 4 and len(buf) >= 4 + struct.unpack(">I", buf[:4])[0]:
            n = struct.unpack(">I", buf[:4])[0]
            f, buf = buf[4:4 + n], buf[4 + n:]
            typ, body = struct.unpack(">H", f[12:14])[0], f[14:]
            if typ == 0x806 and body[24:28] == ip:
                if struct.unpack(">H", body[6:8])[0] == 2 and body[14:18] == gwip:
                    gwmac = body[8:14]
                elif struct.unpack(">H", body[6:8])[0] == 1:
                    send(body[8:14], 0x806, arp(2, body[8:14], body[14:18]))
            elif typ == 0x800 and body[16:20] == ip and body[9] == 17 and body[12:16] == dip:
                c.close()
                udp = body[(body[0] & 15) * 4:]
                return udp[8:struct.unpack(">H", udp[4:6])[0]]   # not the Ethernet minimum-frame padding
    c.close()
    return None



LOG_OFF = 0x178000  # para log's area: the kernel partition's last 32 KiB (in the 64 KiB block 0x170000 on the unit)


def led_runs(led, t0, t1):
    """[(lit, seconds)] of the LED between host times t0 and t1, from Emu.led(); the first and last runs are cut."""
    out = []
    for (t, lit), nxt in zip(led, led[1:] + [(float("inf"), None)]):
        a, b = max(t, t0), min(nxt[0], t1)
        if b > a:
            out.append((lit, b - a))
    return out


def flash_groups(runs, invert=False):
    """Blink counts: short flashes (< 1 s) grouped by dark pauses of 1.5 s and more; invert counts dark gaps in a lit
    LED (the logged-in pattern). The first and last groups may be cut, so they are dropped."""
    groups, n = [], 0
    for lit, d in runs:
        if lit != invert and d < 1.0:
            n += 1
        elif lit == invert and d >= 1.5:
            groups.append(n)
            n = 0
    return groups[1:]


class T5_u5(T3_openwrt):
    """U5 (docs/u5.md): T-emu-3a/3b plus the three ends the maintainer wants. A pubkey login disarms and the box stays on .1
    though Wi-Fi failed (the emulator has no radio); no login means the deadline reboot into download mode; a kernel
    panic also ends in download mode. The flash log must survive the TFTP recovery and be readable from stock."""

    image = Path(os.environ.get("EMU_T5_IMAGE", emu.ROOT / "out/n302r-openwrt.web"))
    key = Path.home() / ".ssh/tt-n302r"

    def ssh(self, cmd, timeout=120):
        def run():
            return subprocess.run(["ssh", "-i", str(self.key), "-p", str(emu.SSH_PORT), "-o", "BatchMode=yes",
                                   "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                                   "-o", "ConnectTimeout=60", "root@127.0.0.1", cmd],
                                  capture_output=True, text=True, timeout=timeout)
        r = run()
        if r.returncode == 255 and "kex_exchange_identification" in r.stderr:   # slirp took it, dropbear isn't up yet
            emu.ssh_banner()
            r = run()
        return r

    def flash_log(self, e):
        return e.flash_now()[LOG_OFF:LOG_OFF + 0x8000]

    def recover(self, e, within):
        e.expect(r"Booting\.\.\.", within)
        e.expect(r"<RealTek>", 60)
        self.assertNotIn(b"Jump to image", e.buf[e.mark:])
        emu.tftp_put((emu.BACKUP / "recovery-cr6c-r6cr.bin").read_bytes(), timeout=300)
        e.expect(BOOT, 600)
        e.expect(KERNEL, 60)

    def test_c_login_disarms_and_failed_wifi_keeps_the_lan(self):
        e = self.boot_armed("t5c")
        try:
            r = self.ssh("sleep 6; para status; cat /tmp/para.log; ifconfig br0; cat /proc/net/if_inet6 /proc/net/tcp6; devmem 0x18003508")
            print(r.stdout, r.stderr)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(r.stdout, r"(?m)^fe80\w+ .* br0$")    # reachable by link-local without IPv4
            self.assertRegex(r.stdout, r":0016 0+:0000 0A ")         # dropbear listens on IPv6 too
            self.assertTrue(int(r.stdout.split()[-1], 16) & 0x40)   # CPU LED pin (GPIO A6) is an output
            self.wait_magic(e, self.DISARMED, 30)                         # the login alone disarmed
            end = time.time() + 120                                 # WIFI_DELAY 30 + insmod + 20 s
            while b"not RUNNING" not in self.flash_log(e):
                self.assertLess(time.time(), end, self.flash_log(e).decode("latin-1"))
                time.sleep(2)
            log = self.flash_log(e)
            self.assertTrue(log.startswith(b"N5LG 1/8"), log[:32])
            self.assertIn("(erase block 65536)", r.stdout)           # the unit's EN25Q32A on 6.18
            self.assertEqual(e.flash_now()[0x170000:LOG_OFF], self.flash[0x170000:LOG_OFF])   # the kernel's tail
            for want in (b"stage 1: armed", b"stage 2: br0 up", b"stage 3: dropbear up", b"DISARMED",
                         b"wifi: insmod 8192cd", b"wifi: wlan0 not RUNNING"):
                self.assertIn(want, log)
            self.assertIn("192.168.1.1", self.ssh("ifconfig br0").stdout)   # still up on .1 for diagnosis
        finally:
            e.stop()
            print("\n--- T-emu-5c console tail ---\n" + e.tail(30))

    def password_ssh(self, askpass, cmd):
        """Password-only login as the stock web UI's user; askpass prints the password, so it never sits in argv."""
        user, _ = webui_mod().credentials()
        return subprocess.run(["ssh", "-p", str(emu.SSH_PORT), "-o", "PubkeyAuthentication=no",
                               "-o", "PreferredAuthentications=password,keyboard-interactive",
                               "-o", "NumberOfPasswordPrompts=1", "-o", "StrictHostKeyChecking=no",
                               "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=60", f"{user}@127.0.0.1", cmd],
                              capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                              env={**os.environ, "SSH_ASKPASS": str(askpass), "SSH_ASKPASS_REQUIRE": "force",
                                   "DISPLAY": ":0"})

    def test_f_web_user_and_password_log_in_and_disarm(self):
        e = self.boot_armed("t5f")
        try:
            wrong, right = e.dir / "askpass-wrong", e.dir / "askpass"
            wrong.write_text("#!/bin/sh\necho not-the-password\n")
            right.write_text(f"#!/bin/sh\nexec security find-generic-password -s {webui_mod().KC_WEB} -w\n")
            for f in (wrong, right):
                f.chmod(0o700)
            self.assertNotEqual(self.password_ssh(wrong, "id").returncode, 0)
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)   # a failed try doesn't disarm
            r = self.password_ssh(right, "grep ^Uid: /proc/self/status")   # no id applet
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(r.stdout, r"^Uid:\s+0\s")
            self.wait_magic(e, self.DISARMED, 30)                         # the password login disarmed
        finally:
            e.stop()
            print("\n--- T-emu-5f console tail ---\n" + e.tail(20))

    def test_d_no_login_deadline_reboots_to_download_mode_and_the_log_survives(self):
        e = self.boot_armed("t5d", restrict=False)
        try:
            self.recover(e, 900 + 120)                              # the deadline's reboot -f
            e.expect(r"boa: starting server", 180)
            log = self.flash_log(e)
            self.assertIn(b"deadline: no ssh login, reboot", log)
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], b"cr6c")
            webui = webui_mod()
            emu.http_get()
            webui.login("127.0.0.1", emu.WEB_PORT)
            out = webui.syscmd("127.0.0.1", emu.WEB_PORT,
                               "tail -c 32768 /dev/mtdblock0 | grep -c 'deadline: no ssh'")   # stock has no dd
            self.assertEqual(out.strip(), "1", out)                 # the stock firmware reads it back
        finally:
            e.stop()
            print("\n--- T-emu-5d console tail ---\n" + e.tail(30))

    def loop_cost(self, seconds=30):
        """System-wide busy share with /init's button and LED loop running, minus the same with it stopped
        (kill -STOP); /proc/stat, so short-lived devmem children count too."""
        r = self.ssh(f"p=$(cat /tmp/ui.pid); head -n 1 /proc/stat; sleep {seconds}; head -n 1 /proc/stat; kill -STOP $p; "
                     f"head -n 1 /proc/stat; sleep {seconds}; head -n 1 /proc/stat; kill -CONT $p", timeout=4 * seconds)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = [list(map(int, l.split()[1:])) for l in r.stdout.splitlines()]

        def busy(a, b):
            d = [y - x for x, y in zip(a, b)]
            return 1 - (d[3] + d[4]) / sum(d)                        # idle + iowait
        return busy(*rows[:2]), busy(*rows[2:])

    def test_g_led_shows_each_phase_and_the_login(self):
        e = self.boot_armed("t5g")
        try:
            emu.ssh_banner()
            time.sleep(10)
            t_login = time.time()
            self.assertEqual(self.ssh("true").returncode, 0)        # this login disarms
            self.wait_magic(e, self.DISARMED, 30)
            self.wifi_tried(e)                                      # insmod 8192cd stalls the box: measure after it
            t_ab = time.time()
            on, off = self.loop_cost()                              # the loop runs for 30 s, then stops for 30
            print(f"\nsystem busy: {on:.2%} with the button+LED loop, {off:.2%} without: it costs {on - off:.2%}"
                  " of the emulated CPU")
            self.assertLess(on - off, 0.025)
            self.assertEqual(self.ssh("echo 4 >/tmp/stage.new && mv /tmp/stage.new /tmp/stage && rm /tmp/disarmed && "
                                      "kill -USR1 $(cat /tmp/ui.pid)")
                             .returncode, 0)                        # what wlan0 RUNNING before a login shows
            t4 = time.time()
            time.sleep(16)
            led, bar = e.led(), e.bar()
            (e.dir / "led.txt").write_text("".join(f"{t:.3f} {int(lit)}\n" for t, lit in led))
            (e.dir / "bar.txt").write_text("".join(f"{t:.3f} {n}\n" for t, n in bar))
            boot_bar = [n for t, n in bar if t < t_login and n is not None]   # None: the switch's, before /init
            print("port LEDs lit before the login:", boot_bar)
            self.assertEqual(boot_bar[-1], 3)                       # dropbear up: three port LEDs
            self.assertTrue(set(boot_bar) <= {0, 1, 2, 3} and boot_bar == sorted(boot_bar), boot_bar)
            self.assertIsNone(self.bar_at(bar, t_ab))               # logged in: the ports show link again
            self.assertEqual(self.bar_at(bar, time.time()), 4)      # Wi-Fi up (forced), not logged in
            print(self.ssh("cat /tmp/para.log").stdout)
            boot = flash_groups(led_runs(led, 0, t_login))
            print("groups before the login:", boot)
            self.assertTrue(set(boot) <= {1, 2, 3} and boot[-1] == 3, boot)   # a phase change cuts a group short
            self.assertEqual(set(flash_groups(led_runs(led, t_ab + 1, t_ab + 29), invert=True)), {3})
            self.assertEqual(set(flash_groups(led_runs(led, t4 + 1, time.time()))), {4})
        finally:
            e.stop()
            print("\n--- T-emu-5g console tail ---\n" + e.tail(20))

    @staticmethod
    def bar_at(bar, t):
        return [n for tn, n in bar if tn <= t][-1]

    def wifi_tried(self, e):
        """Wait out /init's Wi-Fi attempt: insmod 8192cd stalls the whole box for seconds, LEDs included."""
        end = time.time() + 150
        while b"not RUNNING" not in self.flash_log(e):
            self.assertLess(time.time(), end, "no Wi-Fi result in the flash log")
            time.sleep(2)

    def hold(self, e, seconds=None):
        """Press the button (after the Wi-Fi attempt); release after `seconds`, or (None) once the flash log says it
        fired."""
        self.wifi_tried(e)
        t_press = e.button(True)
        if seconds is not None:
            time.sleep(seconds)
            return t_press, e.button(False)
        end = time.time() + 30
        while b"button: held 5 s" not in self.flash_log(e):
            self.assertLess(time.time(), end, "the 5 s hold never fired\n" + e.tail())
            time.sleep(0.2)
        return t_press, e.button(False)

    def assert_countdown(self, e, t_press, t_fired):
        runs = led_runs(e.led(), t_press + 0.5, t_fired - 0.5)
        print(f"\nfired {t_fired - t_press:.1f} s after the press; countdown runs {[round(d, 2) for _, d in runs]}")
        self.assertGreaterEqual(t_fired - t_press, 5)
        self.assertLess(t_fired - t_press, 8)
        self.assertGreaterEqual(len(runs), 8)
        d = sorted(d for _, d in runs)                              # fast flicker (0.2 s), not the phase pattern (0.4/0.6
        self.assertTrue(d[len(d) // 2] < 0.3 and d[-1] < 1, runs)  # and 2 s); a flash write (persist) can stall one step
        fill = [n for t, n in e.bar() if t_press <= t <= t_fired]
        print("port LEDs during the hold:", fill)
        steps = [n for i, n in enumerate(fill) if i == 0 or fill[i - 1] != n]
        self.assertEqual(steps[-6:], [1, 2, 3, 4, 5, 0], steps)    # one more per second, then all dark: rebooting

    def test_h_hold_5s_lands_in_download_mode_and_recovers(self):
        e = self.boot_armed("t5h", restrict=False)
        try:
            emu.ssh_banner()
            t_press, t_fired = self.hold(e)
            self.assert_countdown(e, t_press, t_fired)
            self.recover(e, 120)
            e.expect(r"boa: starting server", 180)
            self.assertIn(b"button: held 5 s", self.flash_log(e))    # the log survives the recovery
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], b"cr6c")
        finally:
            e.stop()
            print("\n--- T-emu-5h console tail ---\n" + e.tail(30))

    def test_i_short_press_does_nothing(self):
        e = self.boot_armed("t5i")
        try:
            emu.ssh_banner()
            _, t_release = self.hold(e, 1)
            time.sleep(15)
            self.assertNotIn(b"Booting...", e.buf[e.mark:])
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)
            e.send("\ncat /tmp/para.log\n")
            e.expect(r"button: released after \d+ cs", 30)
            self.assertNotIn(b"button: held", e.buf)
            self.assertEqual(set(flash_groups(led_runs(e.led(), t_release + 2, time.time()))), {3})
            self.assertEqual(self.bar_at(e.bar(), time.time()), 3)
        finally:
            e.stop()
            print("\n--- T-emu-5i console tail ---\n" + e.tail(20))

    def test_j_held_from_the_kernel_hand_off_waits_for_a_release(self):
        e = self.boot_armed("t5j", at_handoff=lambda e: e.button(True))   # a stuck or misread pin
        try:
            emu.ssh_banner()
            time.sleep(15)                                          # well past 5 s of /init with the pin down
            self.assertNotIn(b"Booting...", e.buf[e.mark:])
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)
            self.assertNotIn(b"button: held", self.flash_log(e))
            e.button(False)
            time.sleep(2)
            t_press, t_fired = self.hold(e)
            self.assert_countdown(e, t_press, t_fired)
            e.expect(r"<RealTek>", 120)
            self.assertNotIn(b"Jump to image", e.buf[e.mark:])
            e.send("\n")
            self.assertIn(b"down at boot, ignored until released", self.flash_log(e))
        finally:
            e.stop()
            print("\n--- T-emu-5j console tail ---\n" + e.tail(20))

    def test_l_held_at_power_on_the_bootloader_stays_in_download_mode(self):
        """Not /init's: the stock bootloader v1.4 reads A5 itself and escapes to download mode."""
        e = emu.Emu(self.flash, emu.run_dir("t5l"), pressed=True)
        try:
            e.expect(r"Escape booting by user", 60)
            e.expect(r"<RealTek>", 60)
            self.assertNotIn(b"Jump to image", e.buf)
        finally:
            e.stop()
            print("\n--- T-emu-5l console tail ---\n" + e.tail(12))

    def test_k_hold_after_the_login_lands_in_download_mode(self):
        e = self.boot_armed("t5k")
        try:
            self.assertEqual(self.ssh("true").returncode, 0)
            self.wait_magic(e, self.DISARMED, 30)                         # disarmed by the login
            time.sleep(1)
            self.assertIsNone(self.bar_at(e.bar(), time.time()))    # the ports show link until the press
            t_press, t_fired = self.hold(e)
            self.assert_countdown(e, t_press, t_fired)
            e.expect(r"<RealTek>", 120)
            self.assertNotIn(b"Jump to image", e.buf[e.mark:])
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)
        finally:
            e.stop()
            print("\n--- T-emu-5k console tail ---\n" + e.tail(20))

    def test_e_kernel_panic_reboots_to_download_mode(self):
        smap = Path(os.environ.get("EMU_T5_SYSTEM_MAP", "/Volumes/totolink-build/kernel/linux-6.18.66-trim/System.map"))
        addr = next(int(l.split()[0], 16) for l in smap.read_text().splitlines() if l.endswith(" ksys_sync"))
        e = self.boot_armed("t5e", restrict=False)
        try:
            e.send(f"\ndevmem {addr & 0x1fffffff:#x} 32 0x0000000d; sync\n")   # a break at ksys_sync
            e.expect(r"Kernel panic", 60)
            self.recover(e, 10 + 30 + 671 + 120)                    # panic=10's restart, else the hardware watchdog
        finally:
            e.stop()
            print("\n--- T-emu-5e console tail ---\n" + e.tail(30))

    def macs(self):
        r = self.ssh("cat /sys/class/net/eth0/address /sys/class/net/br0/address /sys/class/net/br0/addr_assign_type")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def reachable(self, e, mac, probe):
        """br0 set to mac on the console, then a ping to slirp's address probe (one the guest hasn't resolved yet), whose
        ARP request tells slirp the new MAC; then can the Mac ssh in?"""
        e.send(f"\nifconfig br0 hw ether {mac}; ping {probe} >/dev/null; echo M''AC-SET\n")
        e.expect(r"MAC-SET", 30)
        try:
            return self.ssh("true", timeout=40).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    def test_m_eth0_mac_is_h601s_on_every_boot_and_br0_keeps_it(self):
        """U5 on the unit: eth0 had a random MAC per boot, br0 took wlan0's lower MAC when it joined, and the switch,
        which passes only the MAC in its toCPU L2 entry (eth0's) to the CPU, blacked out the LAN (docs/u6.md)."""
        h601 = emu.stock_flash()[0x6007:0x600d].hex(":")
        e = self.boot_armed("t5m")
        try:
            first = self.macs()
            self.assertEqual(first, [h601, h601, "3"])              # 3 = NET_ADDR_SET: the bridge keeps it
            self.wait_magic(e, self.DISARMED, 30)                         # that login disarmed: reboot into U6 again
            e.send("\nreboot -f\n")
            e.expect(BOOT, 120)
            e.expect(r"built-in shell", 180)
            self.wait_magic(e, self.ARMED, 60)
            self.assertEqual(self.macs(), first)                    # the same on the second boot
            prev = self.ssh("grep -c 'stage 3: dropbear up' /tmp/flashlog.prev").stdout.strip()
            self.assertEqual(prev, "1")                             # the first boot's flash log, kept for ssh
            self.assertFalse(self.reachable(e, "00:e0:4c:81:86:86", "192.168.1.2"))   # what U5's br0 took: unicast never arrives
            self.assertIn(b"no toCPU L2 entry", (e.dir / "qemu.log").read_bytes())
            self.assertTrue(self.reachable(e, h601, "192.168.1.3"))                # back on eth0's MAC
        finally:
            e.stop()
            print("\n--- T-emu-5m console tail ---\n" + e.tail(20))

    def test_n_iwpriv_set_and_get_mib_through_the_6_18_kernel(self):
        """The emulator has no radio, so 8192cd never makes wlan0. wextfake.ko (tests/emu/wextfake) makes wlanf with
        the same wiring as the patched driver; the image's iwpriv must list and run set_mib/get_mib through it.
        tests/test_8192cd_ko.py checks that the real module carries that wiring."""
        ko = Path(os.environ.get("EMU_WEXTFAKE", emu.ROOT / "out/wextfake.ko"))
        if not ko.exists():
            self.skipTest(f"{ko} missing: toolchain/indocker.sh tests/emu/wextfake/build.sh")
        e = self.boot_armed("t5n")
        try:
            r = subprocess.run(["ssh", "-i", str(self.key), "-p", str(emu.SSH_PORT), "-o", "BatchMode=yes",
                                "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1",
                                "cat > /tmp/wextfake.ko && insmod /tmp/wextfake.ko && iwpriv wlanf; "
                                "iwpriv wlanf set_mib ssid=N302R; echo rc=$?; iwpriv wlanf get_mib ssid"],
                               input=ko.read_bytes(), capture_output=True, timeout=120)
            out = r.stdout.decode("latin-1")
            print(out, r.stderr.decode("latin-1"))
            self.assertNotIn("no private ioctls", out)
            self.assertRegex(out, r"set_mib\s+\(89F1\) : set 450 char")    # SIOCGIWPRIV through wireless_handlers
            self.assertIn("rc=0", out)                                      # SIOCDEVPRIVATE+1 through ndo_siocdevprivate
            self.assertRegex(out, r"wlanf\s+get_mib:78  51  48  50  82  0  \n")   # +2, and the length copied out
        finally:
            e.stop()
            print("\n--- T-emu-5n console tail ---\n" + e.tail(20))

    def test_o_a_cut_during_the_log_rewrite_lands_in_download_mode(self):
        """64 KiB erase blocks: para log rewrites the block 0x170000 that also holds the kernel's tail. A power cut
        after its erase leaves 0xff there; the stock bootloader must refuse that kernel even though it reads cr6c."""
        flash = bytearray(self.flash)
        self.assertEqual(flash[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], b"cr6c")      # disarmed: the worst case
        flash[0x170000:0x180000] = b"\xff" * 0x10000
        e = emu.Emu(flash, emu.run_dir("t5o"))
        try:
            e.expect(r"RealTek\(RTL8196E\)", 30)
            e.expect(r"<RealTek>", 120)
            self.assertNotIn(b"Jump to image", e.buf)
        finally:
            e.stop()
            print("\n--- T-emu-5o console tail ---\n" + e.tail(10))



@needs_qemu
class T6_m4(unittest.TestCase):
    """M4 Wi-Fi on the real 6.18 kernel: openwrt/feed/rtl8192cd's `wifi` decodes H601 on the device exactly as
    tools/m4_wifi.py does, fails closed when 8192cd finds no radio (the emulator's PCIe slot is empty), keeps the key out
    of the parachute log, and nothing can write the boot partition: H601 is byte-identical to the backup afterwards."""

    image = Path(os.environ.get("EMU_T6_IMAGE", T5_u5.image))
    key = T5_u5.key
    setUp, boot_armed, wait_magic, ssh = T3_openwrt.setUp, T3_openwrt.boot_armed, T3_openwrt.wait_magic, T5_u5.ssh
    wifi = emu.ROOT / "openwrt/feed/rtl8192cd/files/sbin/wifi"
    uci = 'k=$3; v=$(grep -F "$k=" /tmp/fk/conf | head -n 1); [ -n "$v" ] || exit 1; echo "${v#*=}"'
    conf = {"radio0.channel": "auto", "radio0.htmode": "HT20", "@wifi-iface[0].ssid": "N302R",
            "@wifi-iface[0].encryption": "psk-mixed+ccmp", "@wifi-iface[0].key": "emu-test-passphrase",
            "@wifi-iface[0].network": "lan"}

    def push(self, path, text):
        r = subprocess.run(["ssh", "-i", str(self.key), "-p", str(emu.SSH_PORT), "-o", "BatchMode=yes",
                            "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1",
                            f"mkdir -p /tmp/fk; cat > {path}; chmod 755 {path}"], input=text, capture_output=True,
                           text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_wifi_script_calibration_fail_closed_and_h601_read_only(self):
        sys.path.insert(0, str(emu.ROOT / "tools"))
        import m4_wifi
        mtd0 = (emu.BACKUP / "mtd0.bin").read_bytes()
        e = self.boot_armed("t6")
        try:
            self.push("/tmp/wifi", self.wifi.read_text())
            self.push("/tmp/fk/uci", "#!/bin/sh\n" + self.uci + "\n")       # this image has no uci; M3's has
            self.push("/tmp/fk/logger", "#!/bin/sh\n")
            self.push("/tmp/fk/conf", "".join(f"wireless.{k}={v}\n" for k, v in self.conf.items()))
            end = time.time() + 120                                 # /init's own Wi-Fi try ends first
            while "not RUNNING" not in self.ssh("cat /tmp/para.log").stdout:
                self.assertLess(time.time(), end)
                time.sleep(2)
            env = "PATH=/tmp/fk:$PATH KO=/lib/modules/8192cd.ko STATE=/tmp/wifi.state"   # U5 has no /var/run
            r = self.ssh(f"{env} sh /tmp/wifi calib")
            self.assertEqual(r.stdout.split(), m4_wifi.calib(mtd0), r.stderr)
            r = self.ssh(f"{env} sh /tmp/wifi mibs")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("psk_enable=3", r.stdout.split())
            r = self.ssh(f"{env} sh /tmp/wifi up; echo rc=$?; cat /tmp/wifi.state; tail -n 2 /tmp/para.log; "
                         "dmesg | grep -E '8192cd|Oops|Unhandled'; ifconfig wlan0; ifconfig br0")
            print(r.stdout, r.stderr)
            self.assertIn("rc=1", r.stdout)
            # 8192cd loads even without a radio (init_one -19, the module stays), so wlan0 is the test
            self.assertIn("\nfailed: no wlan0 after insmod", r.stdout)
            self.assertIn("\nwifi: failed: no wlan0 after insmod", r.stdout)
            self.assertIn("EXIT rtl8192cd_init_one (-19)", r.stdout)
            self.assertNotRegex(r.stdout, "Oops|Unhandled")
            self.assertIn("192.168.1.1", r.stdout)                  # the LAN stays up
            self.assertNotIn("emu-test-passphrase", r.stdout + r.stderr + self.ssh("cat /tmp/para.log").stdout)
            open_ap = {**self.conf, "@wifi-iface[0].encryption": "none"}
            self.push("/tmp/fk/conf", "".join(f"wireless.{k}={v}\n" for k, v in open_ap.items()))
            r = self.ssh(f"{env} sh /tmp/wifi up; echo rc=$?; cat /tmp/wifi.state")
            self.assertIn("rc=1", r.stdout)
            self.assertIn("failed: encryption none: no open AP", r.stdout)   # U6: fails closed, never an open AP
            r = self.ssh("grep boot /proc/mtd; dd if=/dev/zero of=/dev/mtdblock0 bs=4096 seek=6 count=1; echo rc=$?")
            print(r.stdout, r.stderr)
            self.assertRegex(r.stdout, r'mtd0: 00010000 000[01]0000 "boot"')
            self.assertNotIn("rc=0", r.stdout)
            self.assertRegex(r.stderr, "Read-only|Permission denied|Operation not permitted")
            self.assertEqual(e.flash_now()[:0x10000], mtd0[:0x10000], "the boot partition (H601) changed")
        finally:
            e.stop()
            print("\n--- T-emu-6 console tail ---\n" + e.tail(20))


def pcap_frames(path):
    """Ethernet frames of a libpcap file (filter-dump writes the classic little-endian format)."""
    data, off, out = Path(path).read_bytes(), 24, []
    while off + 16 <= len(data):
        n = int.from_bytes(data[off + 8:off + 12], "little")
        out.append(data[off + 16:off + 16 + n])
        off += 16 + n
    return out


def ipv4_addrs(frame):
    """The IPv4 addresses an IPv4 or ARP frame carries, as dotted strings."""
    dot = lambda b: ".".join(map(str, b))
    if frame[12:14] == b"\x08\x00":
        return {dot(frame[26:30]), dot(frame[30:34])}
    if frame[12:14] == b"\x08\x06":
        return {dot(frame[28:32]), dot(frame[38:42])}
    return set()


@needs_qemu
class T8_m2(unittest.TestCase):
    """M2: eth0 is LAN ports 1-4 and eth1 is WAN port 0, on their own VLANs (1 and 2) and FIDs. U5's rootfs with the
    M2 kernel (EMU_T8_KERNEL, out/kernel-m2 of toolchain/kernel/trim.sh with KOUT). Each LAN jack carries ssh and a
    ping to the Mac, eth1 has no carrier without a WAN cable; with one in port 0, eth1 pings the WAN's gateway, and
    neither cable sees the other side's frames."""

    kernel = Path(os.environ.get("EMU_T8_KERNEL", emu.ROOT / "out/kernel-m2"))
    donor = Path(os.environ.get("EMU_T8_ROOTFS_FROM", "/Volumes/totolink-build/emu/images/n302r-openwrt-u5-1c615af1.web"))
    key = T5_u5.key
    ssh = T5_u5.ssh
    boot_armed = T3_openwrt.boot_armed
    wait_magic = T3_openwrt.wait_magic
    ARMED, DISARMED = T3_openwrt.ARMED, T3_openwrt.DISARMED

    def setUp(self):
        if not (self.kernel / "vmlinuz.bin").exists() or not self.donor.exists():
            self.skipTest(f"needs {self.kernel}/vmlinuz.bin and {self.donor}")
        sys.path.insert(0, str(emu.ROOT / "tools"))
        import webimg
        r6cr = next(s for s in webimg.check(self.donor.read_bytes()) if s.magic == "r6cr")
        web = webimg.build((self.kernel / "vmlinuz.bin").read_bytes(), int((self.kernel / "entry").read_text(), 16),
                           r6cr.payload[0x1000:])
        self.flash = emu.web_upgrade(emu.stock_flash(), web)

    def test_a_every_lan_jack_reaches_the_mac(self):
        for port in (1, 2, 3, 4):
            with self.subTest(lanport=port):
                e = self.boot_armed(f"t8a-p{port}", lanport=port)
                try:
                    r = self.ssh("ping 192.168.1.2; ifconfig eth1 up; sleep 2; cat /sys/class/net/eth0/carrier "
                                 "/sys/class/net/eth1/carrier; dmesg | grep -E 'rtl8196e.*(ports|vid)'")
                    print(r.stdout, r.stderr)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertIn("192.168.1.2 is alive!", r.stdout)       # BusyBox ping without FANCY_PING
                    self.assertRegex(r.stdout, r"\n1\n0\n")                 # eth0 up, eth1 without a cable down
                    self.assertIn("eth0: ports 0x1e vid 1, eth1: ports 0x1 vid 2", r.stdout)
                finally:
                    e.stop()

    def test_b_the_wan_jack_is_eth1_and_stays_apart(self):
        e = self.boot_armed("t8b", wan=True)
        try:
            r = self.ssh("ifconfig eth1 10.0.2.15 netmask 255.255.255.0 up; sleep 2; ping 10.0.2.2; "
                         "cat /sys/class/net/eth1/carrier /sys/class/net/eth0/address /sys/class/net/eth1/address; "
                         "devmem 0x1b804a08; devmem 0x1b804a0c; devmem 0x1b804a10; ping 192.168.1.2")
            print(r.stdout, r.stderr)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("10.0.2.2 is alive!", r.stdout)
            self.assertIn("192.168.1.2 is alive!", r.stdout)
            lines = r.stdout.split("\n")
            i = lines.index("1")                                         # eth1 carrier
            lan_mac, wan_mac = (bytes.fromhex(m.replace(":", "")) for m in lines[i + 1:i + 3])
            self.assertEqual([int(v, 16) for v in lines[i + 3:i + 6]],    # PVIDs: port 0 VLAN 2, ports 1-4 and
                             [0x00010002, 0x00010001, 0x00010001])  # the CPU port 5 VLAN 1
        finally:
            e.stop()
        wan = pcap_frames(e.dir / "wan.pcap")
        lan = pcap_frames(e.dir / "lan.pcap")
        self.assertTrue(any(f[6:12] == wan_mac for f in wan), "eth1 sent nothing on the WAN cable")
        self.assertFalse([f[:14].hex() for f in wan if f[6:12] == lan_mac], "eth0 frames on the WAN cable")
        self.assertFalse([a for f in wan for a in ipv4_addrs(f) if a.startswith("192.168.1.")], "LAN addresses on WAN")
        self.assertFalse([f[:14].hex() for f in lan if f[6:12] == wan_mac], "eth1 frames on the LAN cable")
        self.assertFalse([a for f in lan for a in ipv4_addrs(f) if a.startswith("10.0.2.")], "WAN addresses on LAN")


class T7_openwrt(T5_u5):
    """M5: the OpenWrt image (openwrt/image.sh, docs/openwrt.md), one cs6c section written as the bootloader's TFTP
    writes it and booted through the stock bootloader. preinit arms, procd/netifd/fw4/dnsmasq/dropbear come up, the ssh
    login disarms and stages 1-3 reach the flash log (0x3f8000); with no login the deadline ends in download mode."""

    image = Path(os.environ.get("EMU_T7_IMAGE", emu.ROOT / "out/openwrt/openwrt-rtl8196e-generic-totolink_n302r-plus-squashfs-cs6c.bin"))
    ARMED, DISARMED = b"xs6c", b"cs6c"
    LOG = 0x3f8000                                                  # the last 32 KiB of flash, over the stock flatfs

    @staticmethod
    def fake_wifi(flash):
        """The unit's backup holds the real Wi-Fi key at 0xc000 (stock's COMPCS): every T7 boot gets the same block with
        every secret zeroed and a fake key (test_wifi_import.scrub), which the first-boot wifi-import reads."""
        flash[:0x10000] = test_wifi_import.scrub(bytes(flash[:0x10000]))
        return flash

    def setUp(self):
        if not self.image.exists():
            self.skipTest(f"{self.image} is missing (set EMU_T7_IMAGE)")
        self.flash = self.fake_wifi(emu.tftp_burn(emu.stock_flash(), self.image.read_bytes()))

    def flash_log(self, e):
        return e.flash_now()[self.LOG:self.LOG + 0x8000]

    def section_end(self):
        return emu.KERNEL_OFF + 16 + struct.unpack(">I", self.flash[emu.KERNEL_OFF + 12:emu.KERNEL_OFF + 16])[0]

    def test_o_a_cut_during_the_log_rewrite_lands_in_download_mode(self):
        """para log rewrites the 64 KiB block 0x3f0000. A power cut after its erase leaves 0xff there: with the image
        ending before that block only the log is gone and OpenWrt boots; reaching into it, the section's checksum fails
        and the bootloader stays in download mode."""
        flash = bytearray(self.flash)
        flash[0x3f0000:0x400000] = b"\xff" * 0x10000
        e = emu.Emu(flash, emu.run_dir("t7o"))
        try:
            e.expect(r"RealTek\(RTL8196E\)", 30)
            if self.section_end() <= 0x3f0000:
                e.expect(ANY_BOOT, 120)
                self.wait_magic(e, self.ARMED, 120)
            else:
                e.expect(r"<RealTek>", 120)
                self.assertNotIn(b"Jump to image", e.buf)
        finally:
            e.stop()
            print(f"\n--- T-emu-7o (section ends {self.section_end():#x}) console tail ---\n" + e.tail(10))

    def test_w_stock_wifi_settings_imported_and_the_key_never_shows(self):
        """First boot: wifi-import puts the boot partition's COMPCS (here synthetic) into /etc/config/wireless; M4's wifi
        takes it (and fails only at the missing radio; with the radio faked, every MIB is one 8192cd has and wlan0 comes
        up on H601's MAC). The key appears in no log, console or flash log."""
        key = test_wifi_import.FAKE_KEY
        e = self.boot_armed("t7w")
        try:
            r = self.ssh("uci -q show wireless | grep -v '\\.key='; uci get wireless.default_radio0.key | md5sum; "
                         "ls -l /etc/config/wireless")
            print(r.stdout, r.stderr)
            self.assertRegex(r.stdout, r"wireless\.default_radio0\.ssid='[^']+'")   # the unit's own SSID
            for want in ("wireless.default_radio0.encryption='psk-mixed+ccmp'",
                         "wireless.radio0.type='rtl8192cd'", "-rw-------"):
                self.assertIn(want, r.stdout)
            self.assertNotIn("wireless.radio0.disabled", r.stdout)
            self.assertIn(hashlib.md5((key + "\n").encode()).hexdigest(), r.stdout)
            self.wifi_tried(e)
            log = self.flash_log(e)
            self.assertIn(b"wifi: import: stock SSID and WPA key imported", log)
            self.assertRegex(log, rb"wifi: failed: no wlan0")              # past the config, at the missing radio
            self.fake_radio_up()
            r = self.ssh("cat /tmp/para.log; logread; dmesg")
            for where, text in (("para.log, syslog, dmesg", r.stdout), ("flash log", log.decode(errors="replace")),
                                ("console", e.buf.decode(errors="replace"))):
                self.assertNotIn(key, text, f"the key shows in the {where}")
        finally:
            e.stop()
            print("\n--- T-emu-7w console tail ---\n" + e.tail(20))

    def test_y_lan_events_leave_wifi_up(self):
        """Image 4 on the unit restarted Wi-Fi after the first login: every LAN interface event reloaded the wifi
        service (driver down and up again). With wlan0 up, a LAN update starts nothing (a reload here would run the real
        /sbin/wifi, which logs `start 8192cd`), and an ifup of the LAN, which rebuilds br-lan, gets wlan0 back."""
        e = self.boot_armed("t7y")
        try:
            self.wifi_tried(e)
            self.fake_radio_up()
            starts = "grep -c 'wifi: start 8192cd' /tmp/para.log; ls /sys/class/net/br-lan/brif"
            before = self.ssh(starts).stdout.split()
            self.assertIn("wlan0", before)
            self.ssh("ubus call network.interface.lan set_data '{\"probe\": 1}'; sleep 15")
            self.ssh("ifup lan; sleep 30")
            after = self.ssh(starts).stdout.split()
            print("starts and br-lan ports, before and after:", before, after)
            self.assertEqual(after[0], before[0])
            self.assertIn("wlan0", after)
        finally:
            e.stop()
            print("\n--- T-emu-7y console tail ---\n" + e.tail(20))

    def boot_armed(self, name, at_handoff=None, **kw):
        e = emu.Emu(self.flash, emu.run_dir(name), **kw)
        try:
            e.expect(r"RealTek\(RTL8196E\)", 30)
            e.expect(ANY_BOOT, 120)
            if at_handoff:
                at_handoff(e)
            self.wait_magic(e, self.ARMED, 300)                       # preinit's para arm; slow on a loaded host
            e.expect(r"Please press Enter to activate this console", 300)
        except BaseException:
            e.stop()
            raise
        return e

    @staticmethod
    def again(run):
        """insmod 8192cd stalls the box for seconds (T5's wifi_tried), and the console's prompt comes while first boot's
        S10boot still runs, a minute or more before dropbear listens: retry a connection that never got to the shell."""
        end = time.time() + 180
        while True:
            r = run()
            if r.returncode != 255 or not re.search(r"banner exchange|kex_exchange_identification|Connection (refused|"
                                                    r"timed out|reset)", r.stderr) or time.time() > end:
                return r
            time.sleep(10)

    def ssh(self, cmd, timeout=120):
        return self.again(lambda: super(T7_openwrt, self).ssh(cmd, timeout))

    def password_ssh(self, askpass, cmd):
        return self.again(lambda: super(T7_openwrt, self).password_ssh(askpass, cmd))

    def wifi_tried(self, e):
        """M4's /sbin/wifi logs its result (`wifi: failed: …`, or the MIB read-back) through n302r-para to the flash."""
        end = time.time() + 300
        while not re.search(rb"wifi: (failed|.*read back)", self.flash_log(e)):
            self.assertLess(time.time(), end, "no Wi-Fi result in the flash log")
            time.sleep(2)

    def fake_radio_up(self):
        """After the boot's Wi-Fi try: with no radio, the driver's side is faked (wlan0 a VLAN on eth0, and an iwpriv
        that refuses the MIB names our 8192cd lacks, as the real one did on the unit: `failed: set_mib
        disable_txpwrlmt`), and `wifi up` must bring wlan0 up on H601's MAC."""
        hw = test_wifi_rtl8192cd.m4_wifi.calib(bytes(self.flash))[0].split("=")[1]
        r = self.ssh("mkdir -p /tmp/fk && touch /tmp/fk/start && cat > /tmp/fk/iwpriv <<'EOF' && chmod 755 /tmp/fk/iwpriv\n"
                     f"#!/bin/sh\n{test_wifi_rtl8192cd.FAKES['iwpriv']}\nEOF\n"
                     "insmod 8021q 2>/dev/null; ip link add link eth0 name wlan0 type vlan id 3 && "
                     "T=/tmp/fk START=/tmp/fk/start PATH=/tmp/fk:$PATH wifi up; echo rc=$?; "
                     "cat /var/run/wifi.state /sys/class/net/wlan0/address")
        print(r.stdout, r.stderr)
        self.assertRegex(r.stdout, r"rc=0\nup: \S+ on lan\n" + ":".join(re.findall("..", hw)))

    def root_password_ssh(self, e, password, cmd="true"):
        """Password-only root login; askpass prints the password, so it never sits in argv."""
        ask = e.dir / f"askpass-{len(password)}"
        ask.write_text(f"#!/bin/sh\nprintf '%s\\n' '{password}'\n")
        ask.chmod(0o700)
        return self.again(lambda: subprocess.run(
            ["ssh", "-p", str(emu.SSH_PORT), "-o", "PubkeyAuthentication=no",
             "-o", "PreferredAuthentications=password,keyboard-interactive", "-o", "NumberOfPasswordPrompts=1",
             "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=60",
             "root@127.0.0.1", cmd], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
            env={**os.environ, "SSH_ASKPASS": str(ask), "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": ":0"}))

    def test_a_services_up_login_disarms(self):
        """Root is key-only as shipped ('*', no empty password). After `passwd` (an owner may set one after the first login)
        a password login works too and disarms like a key login; an empty password is still refused."""
        password = secrets.token_hex(8)                             # throwaway, this emulator run only
        e = self.boot_armed("t7a")
        try:
            self.assertTrue(emu.ssh_banner().startswith(b"SSH-2.0-dropbear"))
            r = self.again(lambda: subprocess.run(
                ["ssh", "-p", str(emu.SSH_PORT), "-o", "PubkeyAuthentication=no", "-o", "BatchMode=yes",
                 "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=60",
                 "root@127.0.0.1", "true"], capture_output=True, text=True, timeout=120))
            self.assertIn("Permission denied", r.stderr)                    # as shipped: key only, no blank password
            self.assertNotEqual(self.root_password_ssh(e, "").returncode, 0)
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)   # failed tries don't disarm
            e.send("\n")
            e.expect(r"built-in shell", 30)
            e.send(f"printf '%s\\n%s\\n' {password} {password} | passwd root >/dev/null 2>&1; echo PW-\"\"RC=$?\n")
            e.expect(r"PW-RC=0", 30)
            self.assertNotEqual(self.root_password_ssh(e, "").returncode, 0)          # empty: still refused
            self.assertNotEqual(self.root_password_ssh(e, password[::-1]).returncode, 0)
            r = self.root_password_ssh(e, password, "grep ^Uid: /proc/self/status")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(r.stdout, r"^Uid:\s+0\s")
            self.wait_magic(e, self.DISARMED, 30)                         # the password login disarmed
            r = self.ssh("sleep 6; para status; cat /tmp/para.log; ubus list; ifstatus lan; nft list tables; "
                         "pidof procd netifd dnsmasq dropbear logd; mount; df -k /overlay; free")   # the key still works
            print(r.stdout, r.stderr)
            self.assertEqual(r.returncode, 0, r.stderr)
            for want in ("network.interface.lan", '"up": true', "table inet fw4", "192.168.1.1"):
                self.assertIn(want, r.stdout)
            log = self.flash_log(e)
            for want in (b"stage 1: preinit", b"stage 2: lan up", b"stage 3: dropbear up", b"DISARMED"):
                self.assertIn(want, log)
        finally:
            e.stop()
            print("\n--- T-emu-7a console tail ---\n" + e.tail(30))

    def test_g_overlay_on_jffs2_survives_reboot_and_firstboot_resets_it(self):
        """The overlay is jffs2 on rootfs_data, the stock web pages' region 0x10000-0x60000 (M5: JFFS2, overlayfs, IPv6
        and the bridge are built in, no modules). It mounts at preinit, a uci change survives a reboot, firstboot wipes
        it, br-lan has IPv6, the boot block stays read-only, and none of it writes a byte outside 0x10000-0x60000 but
        para's (the magic at 0x60000 and the log at 0x3f8000)."""
        def outside(flash):
            f = bytes(flash)
            return f[:0x10000] + f[0x60004:self.LOG]

        def ssh_reboot(cmd):
            """dropbear in the emulator sometimes times out in the banner exchange: retry until the bootloader shows."""
            for _ in range(3):
                try:
                    r = self.ssh(cmd, timeout=60)
                    why = f"rc {r.returncode}, {r.stderr[-200:]}"
                except subprocess.TimeoutExpired:          # firstboot's -r reboots from the kernel: the TCP session
                    why = "ssh timed out"                    # never closes, so ssh waits; the boot below decides
                try:
                    e.expect(ANY_BOOT, 120)
                    return
                except AssertionError:
                    print(f"no reboot after {cmd!r}: {why}")
            self.fail(f"{cmd!r} never rebooted")

        def settled(e):
            """para rewrites the log's whole 64 KiB block, the kernel's tail with it (U6): read once it's idle."""
            end, last = time.time() + 60, e.flash_now()
            while True:
                time.sleep(3)
                now = e.flash_now()
                if now == last or time.time() > end:
                    return now
                last = now

        installed = bytes(self.flash)
        e = self.boot_armed("t7g")
        try:
            def until(cmd, want, secs):
                end = time.time() + secs
                while True:
                    r = self.ssh(cmd)
                    if want in r.stdout or time.time() > end:
                        return r
                    time.sleep(5)
            r = until("mount; cat /proc/mtd", "/overlay type jffs2", 300)   # first boot: jffs2 after `done`
            print(r.stdout, r.stderr)
            self.assertIn("overlayfs:/overlay on / type overlay", r.stdout)
            self.assertRegex(r.stdout, r"/dev/mtdblock1 on /overlay type jffs2")
            self.assertRegex(r.stdout, r'mtd1: 00050000 00010000 "rootfs_data"')
            r = self.ssh("echo modules: $(wc -l < /proc/modules); grep -o 'jffs2\\|overlay' /proc/filesystems; "
                         "ls -d /sys/class/net/br-lan/bridge; cat /proc/mtd; "
                         "ip -6 addr show br-lan; df -k /overlay; cat /sys/class/mtd/mtd0/flags")
            print(r.stdout, r.stderr)
            for want in ("modules: 0", "jffs2", "overlay", "/sys/class/net/br-lan/bridge", "inet6 fe80::",
                         '"firmware"', '"kernel"', '"rootfs"'):
                self.assertIn(want, r.stdout)
            self.assertFalse(int(r.stdout.split()[-1], 16) & 0x400, "boot partition (mtd0) is writeable")
            self.wait_magic(e, self.DISARMED, 30)                         # disarmed, so a reboot boots again
            first = settled(e)
            self.assertEqual(outside(first), outside(installed), "first boot wrote outside rootfs_data")
            ssh_reboot("uci set system.@system[0].hostname=t7g && uci commit system && sync && reboot")
            e.expect(r"Please press Enter to activate this console", 300)
            r = until("uci get system.@system[0].hostname; cat /proc/sys/kernel/hostname", "t7g", 300)
            self.assertEqual(r.stdout.split(), ["t7g", "t7g"], r.stderr)
            self.wait_magic(e, self.DISARMED, 30)
            self.assertEqual(outside(settled(e)), outside(installed), "the reboot wrote outside rootfs_data")
            ssh_reboot("firstboot -y && sync && reboot")   # the stock idiom; our firstboot adds -r (docs/openwrt.md)
            e.expect(r"Please press Enter to activate this console", 300)
            r = until("uci get system.@system[0].hostname; mount", "/overlay type jffs2", 300)
            print(r.stdout, r.stderr)
            self.assertEqual(r.stdout.split()[0], "n302r")              # image 4's default (95_n302r_defaults)
            self.wait_magic(e, self.DISARMED, 30)
            self.assertEqual(outside(settled(e)), outside(installed), "firstboot wrote outside rootfs_data")
        finally:
            e.stop()
            print("\n--- T-emu-7g console tail ---\n" + e.tail(30))

    def assert_countdown(self, e, t_press, t_fired):
        """OpenWrt's para has no port-LED countdown (the ports stay the switch's, docs/openwrt.md): it fires at 5 s."""
        print(f"\nfired {t_fired - t_press:.1f} s after the press")
        self.assertGreaterEqual(t_fired - t_press, 5)
        self.assertLess(t_fired - t_press, 8)

    def test_g_led_shows_each_phase_and_the_login(self):
        """The CPU LED blinks the stage (1 preinit, 2 lan, 3 dropbear) and stays on once logged in. Then n302r-para
        only watches the button: the unit ran ~31 forks/s with its loops, so under 15 in 10 s (the measurement's own
        two included). The LED is the kernel's (gpio-leds, /sys/class/leds/cpu) and n302r-para writes it there, so
        sysfs agrees with the pin, and the timer trigger blinks A6."""
        e = self.boot_armed("t7led")
        try:
            emu.ssh_banner()
            time.sleep(10)
            t_login = time.time()
            self.assertEqual(self.ssh("true").returncode, 0)        # this login disarms
            self.wait_magic(e, self.DISARMED, 30)
            self.wifi_tried(e)                                      # insmod 8192cd stalls the box: measure after it
            t_ab = time.time()
            time.sleep(25)
            led = e.led()
            (e.dir / "led.txt").write_text("".join(f"{t:.3f} {int(lit)}\n" for t, lit in led))
            boot = flash_groups(led_runs(led, 0, t_login))
            print("groups before the login:", boot)
            self.assertLessEqual(boot.count(0), 1, boot)            # first boot formats jffs2: one stretched flash
            boot = [g for g in boot if g]
            cut = [i for i, g in enumerate(boot) if i and g < max(boot[:i])]   # image 4's Wi-Fi (S21) insmods during
            self.assertLessEqual(len(cut), 1, boot)                             # stage 3: its stall cuts one group
            boot = [g for i, g in enumerate(boot) if i not in cut]
            self.assertTrue(set(boot) <= {1, 2, 3} and boot[-1] == 3 and boot == sorted(boot), boot)
            self.assertEqual([(t, lit) for t, lit in led if t > t_ab + 1], [])
            self.assertTrue(led[-1][1], "the LED is off after the login")
            r = self.ssh("p() { while read -r k v; do [ $k = processes ] && echo $v; done </proc/stat; }; "
                         "a=$(p); sleep 10; echo $(( $(p) - a ))")
            print("forks in 10 s after the login:", r.stdout)
            self.assertLess(int(r.stdout), 15)
            L = "/sys/class/leds/cpu"
            r = self.ssh(f"cat {L}/brightness {L}/trigger")
            print("LED class:", r.stdout, r.stderr)
            self.assertEqual(r.stdout.split()[0], "1")                  # lit, as the pin
            for t in ("timer", "heartbeat", "default-on", "netdev", "activity"):
                self.assertIn(t, r.stdout)
            t_timer = time.time()
            self.assertEqual(self.ssh(f"echo timer > {L}/trigger && sleep 6 && echo none > {L}/trigger").returncode, 0)
            self.assertGreater(len([t for t, _ in e.led() if t > t_timer]), 6)
        finally:
            e.stop()
            print("\n--- T-emu-7led console tail ---\n" + e.tail(20))

    def test_i_short_press_does_nothing(self):
        e = self.boot_armed("t7i")
        try:
            emu.ssh_banner()
            _, t_release = self.hold(e, 3)                          # n302r-para reads the button every 2 s
            time.sleep(15)
            self.assertNotIn(b"Booting...", e.buf[e.mark:])
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.ARMED)
            e.send("\n")                                           # OpenWrt's console starts on Enter
            e.expect(r"built-in shell", 30)
            e.send("cat /tmp/para.log\n")
            e.expect(r"button: released after \d+ s", 30)
            self.assertNotIn(b"button: held", e.buf)
            self.assertEqual(set(flash_groups(led_runs(e.led(), t_release + 2, time.time()))), {3})
        finally:
            e.stop()
            print("\n--- T-emu-7i console tail ---\n" + e.tail(20))

    def test_m_eth0_mac_is_h601s_on_every_boot_and_br0_keeps_it(self):
        """U6's MAC fix on OpenWrt: eth0 gets H601's nic0Addr in preinit, br-lan the same from board.d, on every boot;
        with U5's wrong bridge MAC the switch drops the unicast (docs/u6.md)."""
        h601 = emu.stock_flash()[0x6007:0x600d].hex(":")
        def macs():
            r = self.ssh("cat /sys/class/net/eth0/address /sys/class/net/br-lan/address "
                         "/sys/class/net/br-lan/addr_assign_type")
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.split()
        def reachable(mac, probe):
            e.send(f"ifconfig br-lan hw ether {mac}; ping -c 1 -W 2 {probe} >/dev/null; echo M''AC-SET\n")
            e.expect(r"MAC-SET", 30)
            try:
                return super(T7_openwrt, self).ssh("true", timeout=40).returncode == 0
            except subprocess.TimeoutExpired:
                return False
        e = self.boot_armed("t7m")
        try:
            first = macs()
            self.assertEqual(first, [h601, h601, "3"])              # 3 = NET_ADDR_SET
            self.wait_magic(e, self.DISARMED, 30)                         # that login disarmed
            self.ssh("reboot")
            e.expect(ANY_BOOT, 180)
            e.expect(r"Please press Enter to activate this console", 300)
            self.assertEqual(macs(), first)                         # the same on the second boot
            e.send("\n")
            e.expect(r"built-in shell", 30)
            self.assertFalse(reachable("00:e0:4c:81:86:86", "192.168.1.2"))   # what U5's br0 took
            self.assertIn(b"no toCPU L2 entry", (e.dir / "qemu.log").read_bytes())
            self.assertTrue(reachable(h601, "192.168.1.3"))
        finally:
            e.stop()
            print("\n--- T-emu-7m console tail ---\n" + e.tail(20))

    def test_p_a_plain_factoryreset_costs_one_power_cycle(self):
        """factoryreset without -r (not firstboot, which adds it) mostly leaves /etc ESTALE, so nothing execs, reboot
        included (docs/openwrt.md "Factory reset"); not always. The worst case is one power cycle: it boots clean, with
        defaults."""
        e = self.boot_armed("t7p")
        try:
            r = self.ssh("uci set system.@system[0].hostname=t7p && uci commit system && sync && uci get system.@system[0].hostname")
            self.assertEqual(r.stdout.split(), ["t7p"], r.stderr)
            self.wait_magic(e, self.DISARMED, 30)
            r = self.ssh("factoryreset -y; reboot; echo rc=$?", timeout=60)
            print(r.stdout, r.stderr)
            try:                                                            # some runs (a slower host): it reboots
                e.expect(ANY_BOOT, 120)
            except AssertionError:                                          # most: stuck, as documented, whether or
                e.hmp("system_reset")                                       # not `reboot` said ESTALE; the power cycle
                e.expect(ANY_BOOT, 180)
            e.expect(r"Please press Enter to activate this console", 300)
            r = self.ssh("uci get system.@system[0].hostname; mount")
            print(r.stdout, r.stderr)
            self.assertEqual(r.stdout.split()[0], "n302r", r.stderr)
            self.assertRegex(r.stdout, r"/dev/mtdblock1 on /overlay type jffs2")
            self.wait_magic(e, self.DISARMED, 30)                                 # the login after it disarmed
        finally:
            e.stop()
            print("\n--- T-emu-7p console tail ---\n" + e.tail(30))

    def test_q_an_accepted_image_boots_unarmed_and_a_new_one_arms(self):
        """Decided 14 Dec: arm only on the first boot after a flash, until the first login. The login writes the accept
        record (the log's last 64 bytes: the header's addresses, length and the section's checksum); later boots of
        that image stay cs6c, with no deadline. A record for another image (a new flash) arms again."""
        rec = slice(self.LOG + 0x8000 - 64, self.LOG + 0x8000)
        e = self.boot_armed("t7q")
        try:
            self.assertEqual(self.ssh("true").returncode, 0)
            self.wait_magic(e, self.DISARMED, 30)
            end = time.time() + 30
            while not e.flash_now()[rec].startswith(b"N5AC "):
                self.assertLess(time.time(), end, "no accept record after the login")
                time.sleep(2)
            self.ssh("reboot")
            e.expect(ANY_BOOT, 180)
            e.expect(r"Please press Enter to activate this console", 300)
            emu.ssh_banner()
            r = self.ssh("cat /tmp/para.log; para status; para accepted")
            print(r.stdout, r.stderr)
            self.assertIn("not armed: image accepted", r.stdout)
            self.assertNotRegex(r.stdout, r"n302r-para: deadline|deadline: no")
            self.assertRegex(r.stdout, r"image [0-9a-f]{28} accepted")
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], self.DISARMED)
            self.assertNotIn(b"written and read back", r.stdout.encode())   # no arm, no disarm on this boot
            flash = bytearray(e.flash_now())
        finally:
            e.stop()
            print("\n--- T-emu-7q console tail ---\n" + e.tail(20))
        flash[rec] = b"N5AC " + b"0" * 28 + b"\n" + bytes(64 - 34)     # another image's record
        self.flash = flash
        e = self.boot_armed("t7q-new")                                  # preinit armed again
        e.stop()

    def test_d_no_login_deadline_reboots_to_download_mode_and_the_log_survives(self):
        """After OpenWrt, stock written back over TFTP may hang right after its switch setup on the warm boot (watchdog
        loop; a fresh QEMU on the same flash boots it: state from OpenWrt survives a warm reset, cause open). The
        recovery path says power-cycle then (docs/openwrt.md "Install", the way back): so does this test."""
        e = self.boot_armed("t7d", restrict=False)
        try:
            self.recover(e, 900 + 120)
            self.assertIn(b"deadline: no ssh login, reboot", self.flash_log(e))
            try:
                e.expect(r"boa: starting server", 180)
                print("\nstock came up on the warm boot")
            except AssertionError:
                print("\nstock hung on the warm boot: power cycle")
                flash = e.flash_now()
                e.stop()
                e = emu.Emu(flash, emu.run_dir("t7d-power-cycled"), restrict=False)
                e.expect(r"boa: starting server", 300)
            self.assertEqual(e.flash_now()[emu.KERNEL_OFF:emu.KERNEL_OFF + 4], b"cr6c")
        finally:
            e.stop()
            print("\n--- T-emu-7d console tail ---\n" + e.tail(30))

    def test_b_without_success_the_watchdog_lands_in_download_mode(self):
        e = self.boot_armed("t7b", restrict=False)
        try:
            e.send("\n")                                           # the console, not ssh: a login would disarm
            e.expect(r"built-in shell", 30)
            e.send("ubus call system watchdog '{\"stop\": true}'\n")   # procd stops feeding, no magic close
            self.recover(e, 30 + 671 + 120)
        finally:
            e.stop()
            print("\n--- T-emu-7b console tail ---\n" + e.tail(30))

    def test_e_lan_client_reaches_wan_through_nat(self):
        """M2's WAN cable (p0, slirp 10.0.2.0/24) and a second LAN cable (p3) with a raw-Ethernet host at .33. Its UDP
        to slirp's 10.0.2.2 reaches a host socket, the reply comes back, and the WAN side only ever shows 10.0.2.15."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))
        srv.settimeout(1)
        port = srv.getsockname()[1]
        cable = emu._BASE + 33
        e = self.boot_armed("t7e", cables={0: "user,net=10.0.2.0/24,restrict=off",   # UDP to the host via 10.0.2.2
                                            3: f"socket,listen=127.0.0.1:{cable}"})
        try:
            r = self.ssh("sleep 20; ifstatus wan; nft list chain inet fw4 srcnat_wan")
            print(r.stdout, r.stderr)
            self.assertIn('"address": "10.0.2.15"', r.stdout)
            got = []
            def echo():
                end = time.time() + 120
                while time.time() < end and not got:
                    try:
                        data, peer = srv.recvfrom(2048)
                    except socket.timeout:
                        continue
                    got.append(data)
                    srv.sendto(b"pong:" + data, peer)
            threading.Thread(target=echo, daemon=True).start()
            reply = lan_client_udp(cable, ("10.0.2.2", port), timeout=120)
            self.assertEqual(got[:1], [b"n302r-nat"])
            self.assertEqual(reply, b"pong:n302r-nat")
            wan = (e.dir / "wan.pcap").read_bytes()
            self.assertIn(b"n302r-nat", wan)
            self.assertIn(socket.inet_aton("10.0.2.15"), wan)
            self.assertNotIn(socket.inet_aton("192.168.1.33"), wan)   # masqueraded
        finally:
            srv.close()
            e.stop()
            print("\n--- T-emu-7e console tail ---\n" + e.tail(30))

    def wan_has(self, e, mac, mtu, since=0):
        """eth1 has mac and mtu, so do the switch's NETIF entry 1 and L2 toCPU entry (FID 1, way 1), DHCP gave mac a lease
        after the first `since` frames on the WAN cable, and the gateway answers."""
        m = bytes.fromhex(mac.replace(":", ""))
        n, row = int.from_bytes(m, "big"), 0x0f
        for b in m:
            row ^= b
        l2 = 0x1b000000 + ((row << 2 | 1) << 5)
        want = [mac, str(mtu), (n & 0x7ffff) << 13 | 2 << 1 | 1, n >> 19, (mtu & 7) << 29, mtu >> 3,
                int.from_bytes(m[1:5], "big"), 1 << 23 | 1 << 22 | 1 << 18 | 1 << 17 | m[0]]
        end = None
        while True:
            r = self.ssh("cat /sys/class/net/eth1/address /sys/class/net/eth1/mtu; for a in "
                         f"{' '.join(hex(a) for a in (*range(0x1b040020, 0x1b040030, 4), l2, l2 + 4))}; do devmem $a; done; "
                         "ping -c 1 -W 2 10.0.2.2")
            got = r.stdout.split("\n")[:8]
            if re.fullmatch(r"(0x[0-9A-Fa-f]{8} ?){6}", " ".join(got[2:])):   # else a cut ssh: retry
                got[2:] = [int(v, 16) for v in got[2:]]
                got[7] &= 3 << 23 | 1 << 22 | 1 << 18 | 1 << 17 | 0xff  # as the driver's own check: not auth, ageing, ports
            acks = [f for f in pcap_frames(e.dir / "wan.pcap")[since:] if f[12:14] == b"\x08\0" and f[23] == 17 and
                    f[34:36] == b"\0\x43" and f[70:76] == m and b"\x35\x01\x05" in f[282:]]
            end = end or time.time() + 400                          # from the first ssh: dropbear may take a while
            if got == want and acks and "1 packets received" in r.stdout or time.time() > end:
                break
            time.sleep(5)
        print(r.stdout, r.stderr, f"{len(acks)} DHCP ACKs to {mac}")
        self.assertEqual(got, want)
        self.assertTrue(acks, f"no DHCP lease for {mac}")
        self.assertIn("1 packets received", r.stdout)

    def test_c_wan_mac_clone_live_and_after_a_reboot(self):
        """docs/openwrt.md's "WAN MAC" command with the LAN up: eth1 takes the MAC at once and again on the next boot, where
        netifd brings eth0 up first, and DHCP gives that MAC the lease. Unset, eth1 has a MAC of its own again; an MTU
        applies the same way."""
        clone = "02:11:22:33:44:55"
        cmd = re.search(r"^uci set network\.wan_dev\.macaddr=AA:BB:CC:DD:EE:FF .*", (emu.ROOT / "docs/openwrt.md").read_text(),
                        re.M)[0].replace("AA:BB:CC:DD:EE:FF", clone)
        e = self.boot_armed("t7c", wan=True)
        sent = lambda: len(pcap_frames(e.dir / "wan.pcap"))
        try:
            emu.ssh_banner(timeout=850)                             # a loaded host: 11 minutes seen; para gives up at 15
            r = self.ssh("until mount | grep -q 'overlay type jffs2'; do sleep 2; done; cat /sys/class/net/eth1/address",
                         timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr)
            own = r.stdout.strip()
            self.wait_magic(e, self.DISARMED, 300)
            self.wan_has(e, own, 1500)
            print(cmd)
            n = sent()
            self.assertEqual(self.ssh(cmd, timeout=400).returncode, 0)
            with self.subTest("live"):
                self.wan_has(e, clone, 1500, n)
            self.ssh("sync; reboot")
            e.expect(ANY_BOOT, 180)
            n = sent()
            e.expect(r"Please press Enter to activate this console", 300)
            emu.ssh_banner(timeout=850)
            with self.subTest("after a reboot"):
                self.wan_has(e, clone, 1500, n)
            with self.subTest("a MAC whose bytes XOR to 0"):         # shares the broadcast's L2 row: no trap fallback (FFCR bit 1)
                r = self.ssh("ip link set eth1 down && ip link set eth1 address 02:11:22:33:44:46 && "
                             "ip link set eth1 up && cat /sys/class/net/eth1/address && devmem 0x1b804428")
                print(r.stdout, r.stderr)
                self.assertEqual(r.stdout.split()[:1], ["02:11:22:33:44:46"], r.stderr)
                self.assertFalse(int(r.stdout.split()[1], 16) & 2)
            n = sent()
            self.ssh("uci delete network.wan_dev.macaddr; uci set network.wan_dev.mtu=1400; uci commit network; ifup wan",
                     timeout=400)
            # random per boot (eth0's at probe, plus one), so not the first boot's
            own = self.ssh("cd /sys/class/net/eth1; while grep -q 02:11:22:33:44 address; do sleep 1; done; cat address").stdout.strip()
            self.assertRegex(own, r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
            self.wan_has(e, own, 1400, n)
        finally:
            e.stop()
            print("\n--- T-emu-7c console tail ---\n" + e.tail(20))

    def test_f_install_from_download_mode_over_tftp(self):
        """The install path from U6 (`para arm && reboot -f`, or the reset button held 5 s) or from stock (reset held at
        power-on): the bootloader's TFTP AUTOBURN takes the cs6c file at 0x60000 and OpenWrt boots."""
        flash = self.fake_wifi(emu.stock_flash())
        flash[emu.KERNEL_OFF:emu.KERNEL_OFF + 4] = b"xr6c"
        self.flash = flash
        e = emu.Emu(flash, emu.run_dir("t7f"), restrict=False)
        try:
            e.expect(r"<RealTek>", 120)
            emu.tftp_put(self.image.read_bytes(), timeout=300)
            e.expect(r"Success", 120)
            e.expect(ANY_BOOT, 600)
            self.wait_magic(e, self.ARMED, 180)                       # OpenWrt's preinit armed
            e.expect(r"Please press Enter to activate this console", 300)
            self.assertTrue(emu.ssh_banner().startswith(b"SSH-2.0-dropbear"))
            want = emu.tftp_burn(self.fake_wifi(emu.stock_flash()), self.image.read_bytes())
            got = e.flash_now()
            for lo, hi in ((emu.KERNEL_OFF + 4, self.LOG), (0, 0x10000)):    # the boot block with H601 untouched
                self.assertEqual(diff_ranges(got[lo:hi], want[lo:hi]), [], f"differs from the .web install, from {lo:#x}")
        finally:
            e.stop()
            print("\n--- T-emu-7f console tail ---\n" + e.tail(30))

    def stock_up(self, e, name):
        """Stock after a TFTP recovery: boa, after one power cycle if the warm boot hangs (T-emu-7d)."""
        try:
            e.expect(r"boa: starting server", 180)
            return e
        except AssertionError:
            flash = e.flash_now()
            e.stop()
            e = emu.Emu(flash, emu.run_dir(name + "-power-cycled"), restrict=False)
            e.expect(r"boa: starting server", 300)
            return e

    def test_r_flatfs_restore_then_stock(self):
        """The way back (docs/openwrt.md): tools/n302r-restore-flatfs.sh writes backup/mtd2.bin over 0x3e0000-0x3fffff
        from the running M5 and reboots armed; the stock recovery over TFTP; stock boots with its own flatfs, byte for
        byte (offsets only: it holds stock's settings)."""
        flatfs = (emu.BACKUP / "mtd2.bin").read_bytes()
        e = self.boot_armed("t7r", restrict=False)
        try:
            self.assertEqual(self.ssh("true").returncode, 0)
            self.wait_magic(e, self.DISARMED, 30)
            r = subprocess.run([str(emu.ROOT / "tools/n302r-restore-flatfs.sh"), str(emu.BACKUP / "mtd2.bin")],
                               capture_output=True, text=True, timeout=180,
                               env={**os.environ, "SSH": f"ssh -i {self.key} -p {emu.SSH_PORT} -o BatchMode=yes "
                                    "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1"})
            print(r.stdout, r.stderr[-300:])
            self.assertIn("flatfs restored", r.stdout)
            self.assertEqual(diff_ranges(e.flash_now()[0x3e0000:], flatfs), [])
            self.recover(e, 120)
            e = self.stock_up(e, "t7r")
            self.assertEqual(diff_ranges(e.flash_now()[0x3e0000:], flatfs), [], "stock rewrote its flatfs")
        finally:
            e.stop()
            print("\n--- T-emu-7r console tail ---\n" + e.tail(20))

    def test_s_stock_on_a_blank_flatfs(self):
        """What stock does when the flatfs is all 0xff (an image ran over it and nobody restored it): boa answers; the
        test records whether stock wrote a fresh flatfs."""
        flash = emu.stock_flash()
        flash[0x3e0000:] = b"\xff" * 0x20000
        e = emu.Emu(flash, emu.run_dir("t7s"))
        try:
            e = self.stock_up(e, "t7s")
            self.assertTrue(emu.http_get().startswith(b"HTTP/1."))
            time.sleep(10)
            used = [o for o in range(0x3e0000, 0x400000, 0x1000) if e.flash_now()[o:o + 0x1000] != b"\xff" * 0x1000]
            print(f"\nflatfs after stock's boot on a blank one: {len(used)} non-blank 4 KiB sectors {[hex(o) for o in used]}")
        finally:
            e.stop()
            print("\n--- T-emu-7s console tail ---\n" + e.tail(20))

    test_a_arms_answers_ssh_and_disarms_on_success = None
    test_f_web_user_and_password_log_in_and_disarm = None   # no web user: root, key or passwd (7a)
    test_c_login_disarms_and_failed_wifi_keeps_the_lan = None
    test_e_kernel_panic_reboots_to_download_mode = None  # 7e is NAT; the panic path is the kernel's, as in U5



class T9_kiln(T7_openwrt):
    """Image 3 (docs/openwrt.md, "M5 + kiln"): M5 plus kiln with ka/de, uhttpd, miniupnpd and watchcat. The T7 tests
    run on it as on M5; this adds the web UI's path: uhttpd serves kiln on port 80, and with a root password (set
    over ssh, as an owner would) a ubus session login through /ubus reaches rpcd and kiln's backend."""

    image = Path(os.environ.get("EMU_T9_IMAGE", emu.ROOT / "out/openwrt-kiln/openwrt-rtl8196e-generic-totolink_n302r-plus-squashfs-cs6c.bin"))

    @staticmethod
    def ubus(*params, sid="00000000000000000000000000000000"):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "call", "params": [sid, *params]}).encode()
        with socket.create_connection(("127.0.0.1", emu.HTTP_PORT), timeout=30) as c:
            c.sendall(b"POST /ubus HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
            r = b""
            while chunk := c.recv(65536):
                r += chunk
        return json.loads(r.split(b"\r\n\r\n", 1)[1])

    def test_u_kiln_on_port_80_and_a_ubus_login_reaches_rpcd(self):
        e = self.boot_armed("t9u")
        try:
            r = self.ssh("printf 'kiln-emu\\nkiln-emu\\n' | passwd root >/dev/null 2>&1; "
                         "ls /usr/sbin/miniupnpd /etc/init.d/watchcat /www/kiln/m-*/iapp.js; free; df -k /overlay")
            print(r.stdout, r.stderr)
            self.assertEqual(r.returncode, 0, r.stderr)
            page = emu.http_get("/", port=emu.HTTP_PORT)
            self.assertIn(b"200 OK", page.split(b"\r\n")[0])
            entry = re.search(rb'src="(/kiln/m-[\w-]+/iapp\.js)"', page)     # kiln's versioned module directory (46)
            self.assertTrue(entry, page)
            app = emu.http_get(entry[1].decode(), port=emu.HTTP_PORT)
            self.assertIn(b"200 OK", app.split(b"\r\n")[0])
            login = self.ubus("session", "login", {"username": "root", "password": "kiln-emu"})
            sid = login["result"][1]["ubus_rpc_session"]
            board = self.ubus("system", "board", {}, sid=sid)
            print(login["result"][0], board)
            self.assertEqual(board["result"][0], 0)
            self.assertIn("model", board["result"][1])
            self.assertEqual(self.ubus("session", "login", {"username": "root", "password": "wrong"})["result"][0], 6)
            # The Overview's cards: LuCI lists them with fs.list over /ubus, but kiln bundles them, so rpcd finds no
            # such directory and kiln's fs.list (ecc90b7) answers from the entry module's registry instead.
            inc = "/www/luci-static/resources/view/status/include"
            listing = self.ubus("file", "list", {"path": inc}, sid=sid)
            cards = sorted(set(re.findall(rb"view\.status\.include\.(\w+)", app)))
            print("file list", inc, listing["result"], "iapp.js cards:", b" ".join(cards).decode())
            self.assertEqual(listing["result"][0], 4)
            self.assertRegex(app, rb"/\^\\/www(\.\*)?\\/luci-static\\/resources\\/\(\.\+\?\)\\/\?\$/\.exec")
            self.assertEqual(cards, [b"10_system", b"20_memory", b"25_storage", b"29_ports", b"30_network",
                                     b"40_dhcp", b"60_wifi", b"80_upnp"])
        finally:
            e.stop()
            print("\n--- T-emu-9u console tail ---\n" + e.tail(20))

    def test_stall_diagnostics(self):
        e = self.boot_armed("t9diag")
        try:
            def get(path):
                response = emu.http_get(path, port=emu.HTTP_PORT)
                headers, body = response.split(b"\r\n\r\n", 1)
                self.assertIn(b"200 OK", headers)
                self.assertLessEqual(len(body), 1024)
                print(path, "200 OK", len(body), "bytes")
                return body

            emu.ssh_banner()
            slot = int(get("/ring/latest"))
            sample = get(f"/ring/{slot}")
            print(sample.decode())
            self.assertIn(b"memsample:", sample)
            count = int(get("/snapshot/count"))
            snapshot = b"".join(get(f"/snapshot/{i}") for i in range(count))
            addresses = [0x1b806100, *range(0x1b806110, 0x1b806180, 4)]
            for addr in addresses:
                self.assertRegex(snapshot, rb"(?m)^%#x 0x[0-9a-fA-F]{8}$" % addr)
            self.assertIn(b"MemTotal:", snapshot)
            self.assertIn(b"eth0:", snapshot)
            print("29 register reads, meminfo and net/dev OK")
            time.sleep(6)
            self.assertNotEqual(slot, int(get("/ring/latest")))
        finally:
            e.stop()

    def test_x_stock_admin_password_logs_in_to_kiln_and_disarms(self):
        """Image 4: root's password at first boot is stock's web admin password (here a fake in the synthetic COMPCS),
        so a kiln login alone works, disarms and accepts the image (no ssh at all); the password shows in no log."""
        pw = test_wifi_import.FAKE_ADMIN
        self.flash = bytearray(self.flash)
        stock = bytes(emu.stock_flash()[:0x10000])                       # not self.flash: setUp's scrub shrank the slot
        self.flash[:0x10000] = test_wifi_import.scrub(stock, admin=pw.encode())
        e = self.boot_armed("t9w")
        try:
            emu.ssh_banner()
            login = None
            for _ in range(30):                                              # uhttpd comes up after dropbear
                try:
                    login = self.ubus("session", "login", {"username": "root", "password": pw})
                    break
                except OSError:
                    time.sleep(5)
            print(login)
            self.assertEqual(login["result"][0], 0)
            self.wait_magic(e, self.DISARMED, 30)
            end = time.time() + 30
            while not self.flash_log(e)[-64:].startswith(b"N5AC "):
                self.assertLess(time.time(), end, "no accept record after the web login")
                time.sleep(2)
            self.assertEqual(self.root_password_ssh(e, pw, "true").returncode, 0)   # ssh takes it too
            r = self.root_password_ssh(e, pw, "cat /tmp/para.log; logread")
            self.assertEqual(r.returncode, 0, r.stderr)
            log = self.flash_log(e).decode(errors="replace")
            self.assertIn("root password: stock's admin password", log)
            for where, text in (("para.log, syslog", r.stdout), ("flash log", log),
                                ("console", e.buf.decode(errors="replace"))):
                self.assertNotIn(pw, text, f"the password shows in the {where}")
        finally:
            e.stop()
            print("\n--- T-emu-9w console tail ---\n" + e.tail(20))

    def test_v_kilns_wifi_calls_answer_for_wlan0(self):
        """Kiln's Wi-Fi pages over /ubus: network.wireless (ours, since /sbin/wifi replaces netifd's handler) has radio0
        with wlan0 once `wifi up` ran, and kiln's ucode iwinfo answers instead of rpcd-mod-iwinfo + libiwinfo. The
        emulator has no /proc/wlan0, so the installed iwinfo also runs on kiln's fixtures (a stock N302R's /proc/wlan0
        with two stations, EMU_KILN's scripts/parity/iwinfo-fixtures) against kiln's expected replies."""
        fx = Path(os.environ.get("EMU_KILN", emu.MAIN.parent / "kiln")) / "scripts/parity/iwinfo-fixtures"
        e = self.boot_armed("t9v")
        try:
            self.ssh("printf 'kiln-emu\\nkiln-emu\\n' | passwd root >/dev/null 2>&1")
            self.wifi_tried(e)
            self.fake_radio_up()
            sid = self.ubus("session", "login", {"username": "root", "password": "kiln-emu"})["result"][1]["ubus_rpc_session"]
            wl = self.ubus("luci-rpc", "getWirelessDevices", {}, sid=sid)
            print(wl)
            radio = wl["result"][1]["radio0"]
            self.assertTrue(radio["up"])
            self.assertEqual(radio["interfaces"][0]["ifname"], "wlan0")
            self.assertTrue(radio["interfaces"][0]["config"]["ssid"])
            # the port's not-found: rpcd's exec plugins pass any JSON object through as status 0 (only kiln's BusyBox
            # bridge turns __ubus_status into the call's status)
            self.assertEqual(self.ubus("iwinfo", "assoclist", {"device": "wlan0"}, sid=sid)["result"],
                             [0, {"__ubus_status": 4}])
            r = self.ssh("ubus call iwinfo devices; ls /usr/lib/rpcd /usr/lib/libiwinfo*; "
                         "wc -c /usr/libexec/rpcd/iwinfo /usr/libexec/rpcd/network.wireless")
            print(r.stdout, r.stderr)
            self.assertRegex(r.stdout, r'"devices": \[\s*\]')               # no /proc/wlan0 in the emulator
            self.assertNotIn("iwinfo.so", r.stdout)
            if not fx.exists():
                self.skipTest(f"{fx} missing: the fixture replies aren't checked")
            for n in ("mib_all", "mib_auth", "stats", "sta_info"):              # one each: dropbear takes 9000 B
                r = self.ssh(f"mkdir -p /tmp/fx/proc/wlan0 && cat > /tmp/fx/proc/wlan0/{n} <<'EOF'\n"
                             f"{(fx / n).read_text().rstrip(chr(10))}\nEOF\n")
                self.assertEqual(r.returncode, 0, r.stderr)
            self.ssh("sed 's#/proc/#/tmp/fx/proc/#' /usr/libexec/rpcd/iwinfo >/tmp/fx/iwinfo && chmod 755 /tmp/fx/iwinfo")
            want = json.loads((fx / "expected.json").read_text())
            for label in ('assoclist {"device":"wlan0"}', 'info {"device":"wlan0"}'):
                method, args = label.split(" ", 1)
                r = self.ssh(f"echo '{args}' | /tmp/fx/iwinfo call {method}")
                print(label, r.stdout, r.stderr)
                self.assertEqual(json.loads(r.stdout), want[label], label)
        finally:
            e.stop()
            print("\n--- T-emu-9v console tail ---\n" + e.tail(20))


if __name__ == "__main__":
    unittest.main()
