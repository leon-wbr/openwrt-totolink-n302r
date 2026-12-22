#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Fails if a concrete hardware address or a home-network detail is in the repository (the PR CI's leak guard).

  tools/leak_guard.py        the tracked files of the checkout in the current directory
  tools/leak_guard.py -      text on stdin, e.g. `git log -p --format= BASE..HEAD | tools/leak_guard.py -`

Prints path:line and what was found, never the value: CI logs of a public repository are public.
MACs are found with : or - between the bytes, or bare after a name such as hwaddr; elsewhere twelve bare hex digits are
mostly commit ids. Other spellings, such as a hexdump's, are not looked for.
"""
import os
import re
import subprocess
import sys

# the MACs to write in docs and tests: RFC 7042's documentation range and 02:11:22:33:44:…, then the Wi-Fi driver's
# built-in default, the docs' placeholder, broadcast and the vendor driver's usage example
EXAMPLE = re.compile(r"00005e0053|0211223344|(?:00e04c818686|aabbccddeeff|ffffffffffff|001122334455)$")
MAC = re.compile(r"(?<![0-9a-f])(?<!\b[0-9a-f]{2}[:-])((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})(?![0-9a-f]|[:-][0-9a-f]{2}\b)"
                 r"|(?:addr\d?|mac|bssid)\W{1,5}([0-9a-f]{12})(?![0-9a-f])", re.I)
RULES = [
    (re.compile(r"\b(?:[0-9a-f]{2}[:-]){3}(?:[0-9a-f]{2}[:-]){0,2}xx\b", re.I), "a partly masked MAC"),
    (re.compile(r"(?<![\d.])192\.168\.0\.(?!1(?![\d]))\d{1,3}(?![\d.])"), "an address on the home LAN"),
    (re.compile("/" r"Users/[^/\s]+/"), "a home directory path"),
    (re.compile(r"\benp\d+s\d+f\d+\b"), "a host's interface name"),
    (re.compile(r"V\d+(?:[._]\d+)+[\w%.-]*\.(?:web|bin|img|trx|zip|rar)\b", re.I), "a vendor firmware file name"),
    (re.compile(r"\bV?\d+\.\d+\.\d+[-_]B\d{8}"), "a vendor firmware build stamp"),
    (re.compile(r"https?://\S+\.(?:web|bin|img|trx)\b", re.I), "a firmware download link"),
]
FIRMWARE = re.compile(r"^drivers/rtl8192cd/WlanHAL/Data/8192E/[^/]+\.bin$")
NEVER = re.compile(r"(^|/)backup/|\.(bin|web|dat|img|pcap)$")


def findings(text):
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in MAC.finditer(line):
            if not EXAMPLE.match(re.sub(r"[:-]", "", m[1] or m[2]).lower()):
                out.append((n, "a concrete MAC"))
        out += [(n, what) for rx, what in RULES if rx.search(line)]
    return out


def forbidden(paths):
    return [p for p in paths if NEVER.search(p) and not FIRMWARE.match(p)]


def main(args):
    if args == ["-"]:
        hits = [f"stdin:{n}: {what}" for n, what in findings(sys.stdin.read())]
    else:
        paths = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")[:-1]
        hits = [f"{p}: must never be tracked" for p in forbidden(paths)]
        for p in paths:
            if os.path.isfile(p) and not os.path.islink(p) and not FIRMWARE.match(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    hits += [f"{p}:{n}: {what}" for n, what in findings(f.read())]
    print("\n".join(hits) or "leak guard: clean")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
