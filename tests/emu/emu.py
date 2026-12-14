# SPDX-License-Identifier: GPL-2.0-only
"""Drive the rtl8196e QEMU machine: flash images, console expects, TFTP to the bootloader.

Used by tests/emu/run.sh; also importable for ad-hoc runs:
    python3 -I tests/emu/emu.py boot [FLASH]     # interactive console on the stock flash
"""
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QEMU = Path(os.environ.get("EMU_QEMU", "/Volumes/totolink-build/emu/qemu-src/build/qemu-system-mips"))
MAIN = Path(subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True).stdout.strip()).parent
BACKUP = Path(os.environ.get("EMU_BACKUP", MAIN / "backup"))
WORK = Path(os.environ.get("EMU_WORK", "/Volumes/totolink-build/emu/runs"))

FLASH_SIZE = 4 << 20
KERNEL_OFF, ROOTFS_OFF = 0x60000, 0x180000
_BASE = int(os.environ.get("EMU_PORT_BASE", 10000))  # host ports: base+69 TFTP, +22 ssh, +80 web
TFTP_PORT, SSH_PORT, WEB_PORT, HTTP_PORT = _BASE + 69, _BASE + 22, _BASE + 80, _BASE + 81  # HTTP: port 80 (uhttpd)
LANPORT = int(os.environ.get("EMU_LANPORT", 4))  # switch port of the host cable (0 is WAN)
GPIO_RELEASED, GPIO_PRESSED = 0xffffffff, 0xffffffdf  # PABCD input levels; the reset button is A5, active low


def stock_flash():
    """mtd0 + mtd1 + mtd2 from the unit's backup: the whole 4 MiB chip."""
    img = b"".join((BACKUP / f"mtd{i}.bin").read_bytes() for i in range(3))
    assert len(img) == FLASH_SIZE, len(img)
    return bytearray(img)


def web_upgrade(flash, web: bytes):
    """The flash after boa's upgrade of a .web image: its checks (tools/webimg.py), then /bin/fwd's writes."""
    sys.path.insert(0, str(ROOT / "tools"))
    import webimg
    flash = bytearray(flash)
    base = {"/dev/mtdblock0": 0, "/dev/mtdblock1": ROOTFS_OFF}
    for dev, off, data in webimg.writes(webimg.check(web)):
        at = base[dev] + off
        assert at + len(data) <= FLASH_SIZE, (dev, hex(off), len(data))
        flash[at:at + len(data)] = data
    return flash


def tftp_burn(flash, image: bytes):
    """The flash after the bootloader's TFTP AUTOBURN of this file: each section at its own burn address, kernel types
    (cr6c, cs6c) with their header, r6cr without (T-emu-2's recovery and M5's cs6c install, T-emu-7f, agree)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import webimg
    flash = bytearray(flash)
    for s in webimg.check(image, tftp=True):
        data = s.payload if s.magic == "r6cr" else webimg.writes([s])[0][2]
        flash[s.burn:s.burn + len(data)] = data
    return flash


def run_dir(name):
    d = WORK / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    d.mkdir(parents=True)
    return d


class Emu:
    """One QEMU run with the console on a pipe. The guest's LAN is slirp at 192.168.1.0/24."""

    def __init__(self, flash: bytes, workdir: Path, extra=(), restrict=True, lanport=LANPORT, wan=False, cables=None,
                 pressed=False):
        """restrict=False lets guest-initiated UDP reach the host, which TFTP needs: the bootloader
        answers a WRQ from a fresh port (2098) that no hostfwd covers. wan=True puts a second cable in switch
        port 0 (the stock WAN jack): slirp 10.0.2.0/24 with its gateway at 10.0.2.2, captured to wan.pcap.
        cables={port: "-netdev spec without id"} adds more, each captured to p<port>.pcap. pressed: the reset button
        is held from power-on. The HMP monitor is on workdir/mon.sock; GPIO register changes go to workdir/gpio.trace."""
        self.dir = workdir
        self.flash = workdir / "flash.bin"
        self.flash.write_bytes(bytes(flash))
        self.log = open(workdir / "console.log", "wb")
        self.buf = b""
        self.mark = 0
        self.lock = threading.Lock()
        nic = (f"user,id=lan,net=192.168.1.0/24,host=192.168.1.2,dhcpstart=192.168.1.100,restrict={'on' if restrict else 'off'},"
               f"hostfwd=udp:127.0.0.1:{TFTP_PORT}-192.168.1.6:69,"
               f"hostfwd=tcp:127.0.0.1:{SSH_PORT}-192.168.1.1:22,"
               f"hostfwd=tcp:127.0.0.1:{WEB_PORT}-192.168.1.1:49491,"
               f"hostfwd=tcp:127.0.0.1:{HTTP_PORT}-192.168.1.1:80")
        cables = {**({0: "user,net=10.0.2.0/24,restrict=on"} if wan else {}), **(cables or {})}
        cable_args = [a for p, spec in cables.items() for a in (
            "-netdev", f"{spec},id=p{p}",
            "-object", f"filter-dump,id=p{p}pcap,netdev=p{p},file={workdir / ('wan.pcap' if p == 0 else f'p{p}.pcap')}")]
        self.mon, self.trace = workdir / "mon.sock", workdir / "gpio.trace"
        gpio = f",gpio-in={GPIO_PRESSED if pressed else GPIO_RELEASED:#x},gpio-trace={self.trace}"
        cmd = [str(QEMU), "-M", f"rtl8196e,flash={self.flash},lanport={lanport}" + "".join(f",p{p}=p{p}" for p in cables)
               + gpio, "-m", "32", "-nographic", *cable_args,
               *([] if "-monitor" in extra else ["-monitor", f"unix:{self.mon},server=on,wait=off"]),
               "-serial", "stdio", "-nic", nic,
               "-object", f"filter-dump,id=pcap,netdev=lan,file={workdir / 'lan.pcap'}",
               "-d", "unimp,guest_errors", "-D", str(workdir / "qemu.log"), *extra]
        (workdir / "cmd.txt").write_text(" ".join(cmd) + "\n")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            b = self.p.stdout.read1(4096)
            if not b:
                break
            self.log.write(b)
            self.log.flush()
            with self.lock:
                self.buf += b

    def expect(self, pattern, timeout):
        """Wait for a regex in the console output after the previous match; return the match."""
        rx = re.compile(pattern.encode() if isinstance(pattern, str) else pattern)
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                m = rx.search(self.buf, self.mark)
            if m:
                self.mark = m.end()
                return m
            if self.p.poll() is not None:
                raise AssertionError(f"qemu exited ({self.p.returncode}) waiting for {pattern!r}\n{self.tail()}")
            time.sleep(0.1)
        raise AssertionError(f"timeout {timeout}s waiting for {pattern!r}\n{self.tail()}")

    def send(self, text, delay=0.02):
        for ch in text.encode():
            self.p.stdin.write(bytes([ch]))
            self.p.stdin.flush()
            time.sleep(delay)

    def tail(self, n=25):
        with self.lock:
            lines = self.buf.decode("latin-1").replace("\r", "").splitlines()
        return "\n".join(lines[-n:])

    def stop(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()
        self.log.close()

    def flash_now(self):
        return self.flash.read_bytes()

    def hmp(self, cmd, timeout=10):
        """One QEMU monitor command; returns its output."""
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(self.mon))
            out = b""
            for send in (None, cmd):
                if send:
                    s.sendall(send.encode() + b"\n")
                    out = b""
                while not out.rstrip().endswith(b"(qemu)"):
                    out += s.recv(4096)
        return out.decode("latin-1").replace("\r", "")

    def button(self, pressed):
        """Press or release the reset button (GPIO A5); returns the host time of the change."""
        self.hmp(f"qom-set /machine gpio-in {GPIO_PRESSED if pressed else GPIO_RELEASED:#x}")
        return time.time()

    def leds(self, state):
        """[(host time, state(regs))] from gpio.trace, one entry per change; regs maps GPIO and pin-mux addresses
        to values. Only up to the next machine reset: a reset restores the registers without a trace line."""
        regs, out = {0x18003508: 0, 0x1800350c: 0xffffffff, 0x18000044: 0}, []
        for line in self.trace.read_text().splitlines():
            ns, pa, val = line.split()
            regs[int(pa, 16)] = int(val, 16)
            now = state(regs)
            if not out or out[-1][1] != now:
                out.append((int(ns) / 1e9, now))
        return out

    def led(self):
        """The CPU LED (A6, active low): [(host time, lit)]."""
        return self.leds(lambda r: bool(r[0x18003508] & 0x40) and not r[0x1800350c] & 0x40)

    def bar(self):
        """How many LAN/WAN LEDs are lit by GPIO (pads B2..B6 = ports 0..4 = WAN, LAN4..LAN1, active low,
        PIN_MUX_SEL_2 field 11), as a bar from LAN1 (port 4) towards WAN; the lit ports as a tuple if they aren't one;
        None while PIN_MUX_SEL_2 leaves all five to the switch: [(host time, n or a tuple or None)]."""
        def n(r):
            gpio = [i for i in range(5) if (r[0x18000044] >> 3 * i) & 3 == 3]
            lit = [i for i in gpio if r[0x18003508] & 0x400 << i and not r[0x1800350c] & 0x400 << i]
            if not gpio:
                return None
            return len(lit) if lit == list(range(5 - len(lit), 5)) else tuple(lit)
        return self.leds(n)

def http_get(path="/", port=WEB_PORT, timeout=90):
    """The guest web server's answer, read to the close, through the slirp forward, retried until it comes."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
                s.sendall(f"GET {path} HTTP/1.0\r\n\r\n".encode())
                r = b""
                while chunk := s.recv(65536):   # uhttpd sends the headers in a packet of their own
                    r += chunk
                if r:
                    return r
        except OSError:
            pass
        time.sleep(3)
    raise AssertionError(f"no HTTP answer on 127.0.0.1:{port} in {timeout}s")


def ssh_banner(port=SSH_PORT, timeout=300, keygen=180):
    """The guest sshd's version line through the slirp forward. One connection waits up to `keygen` s:
    dropbear -R makes its host key in the child of the first connection and loses it if we hang up."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=keygen) as s:
                r = s.recv(256)
                if r:
                    return r
        except OSError:
            pass
        time.sleep(3)
    raise AssertionError(f"no ssh banner on 127.0.0.1:{port} in {timeout}s")


def tftp_put(data: bytes, host="127.0.0.1", port=TFTP_PORT, name="image.bin", timeout=120):
    """RFC 1350 write request, octet mode, 512-byte blocks; the server may answer from a new port."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        return _tftp_put(s, data, host, port, name, timeout)


def _tftp_put(s, data, host, port, name, timeout):
    s.settimeout(2)
    server = None
    deadline = time.time() + timeout
    req = struct.pack(">H", 2) + name.encode() + b"\0octet\0"
    peer = (host, port)
    pkt, want = req, 0
    blocks = (len(data) // 512) + 1
    while time.time() < deadline:
        s.sendto(pkt, peer if want == 0 else server)
        try:
            msg, addr = s.recvfrom(1024)
        except socket.timeout:
            continue
        op, blk = struct.unpack(">HH", msg[:4])
        if op == 5:
            raise AssertionError(f"tftp error {blk}: {msg[4:-1]!r}")
        if op != 4 or blk != want & 0xffff:
            continue
        server = addr
        if want == blocks:
            return True
        want += 1
        pkt = struct.pack(">HH", 3, want & 0xffff) + data[(want - 1) * 512:want * 512]
    raise AssertionError(f"tftp put timed out at block {want}/{blocks}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "boot":
        flash = Path(sys.argv[2]).read_bytes() if len(sys.argv) > 2 else stock_flash()
        d = run_dir("manual")
        Path(d / "flash.bin").write_bytes(flash)
        os.execv(str(QEMU), [str(QEMU), "-M", f"rtl8196e,flash={d / 'flash.bin'}", "-nographic",
                             "-nic", f"user,net=192.168.1.0/24,host=192.168.1.2,"
                             f"hostfwd=udp:127.0.0.1:{TFTP_PORT}-192.168.1.6:69,"
                             f"hostfwd=tcp:127.0.0.1:{SSH_PORT}-192.168.1.1:22",
                             "-d", "unimp,guest_errors", "-D", str(d / "qemu.log")])
    print(__doc__)
