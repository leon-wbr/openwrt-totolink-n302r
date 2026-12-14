# SPDX-License-Identifier: GPL-2.0-only
"""Store the N302R's Wi-Fi password from its decoded config backup in the Keychain item tt reads.

Run it yourself: N302R_STOCK=DIR N302R_ROOTFS=ROOT N302R_CONFIG=FILE N302R_SSID=SSID python3 -I tools/kc_from_config.py
DIR holds the stock firmware analysis (tools/config_to_html.py), ROOT the stock firmware's unpacked root filesystem, FILE is the unit's decoded
config backup, SSID the stock SSID. None of them is in this repository. It never prints the password.
"""
import functools
import os
import subprocess
import sys
from pathlib import Path

SERVICE = "tt-n302r-wifi"
SSID = os.environ.get("N302R_SSID", "")


@functools.cache
def ns():
    stock = Path(os.environ.get("N302R_STOCK") or sys.exit("set N302R_STOCK, N302R_CONFIG and N302R_SSID (see the docstring)"))
    names = {"__name__": "config_to_html"}
    exec((stock / "tools/config_to_html.py").read_text().rsplit("\nmain()", 1)[0], names)
    names["LIB"] = Path(os.environ.get("N302R_ROOTFS") or sys.exit("set N302R_ROOTFS (see the docstring)")) / "lib/libapmib.so"
    return names


def text(raw):
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def rows(entries):
    for e in entries:
        for row in e.get("rows", []):
            yield row
            yield from rows(row)


def wlan0_row():
    """The stock wlan0 settings: {field name: raw bytes} for the row whose SSID is the N302R's."""
    SSID or sys.exit("set N302R_SSID")
    n = ns()
    body = Path(os.environ.get("N302R_CONFIG") or sys.exit("set N302R_CONFIG")).read_bytes()
    for row in rows(n["parse"](body[8:], n["load_names"](n["LIB"].read_bytes()))):
        vals = {e["name"]: e["raw"] for e in row if "raw" in e}
        if any(k.endswith("SSID") and text(v) == SSID for k, v in vals.items()):
            return vals
    return {}


def main():
    psk = text(wlan0_row().get("WPA_PSK", b""))
    if not psk:
        sys.exit(f"no WPA password for {SSID} found in the config backup (open network or different layout)")
    subprocess.run(["security", "delete-generic-password", "-s", SERVICE], capture_output=True)
    subprocess.run(["security", "add-generic-password", "-s", SERVICE, "-a", SSID, "-w", psk], check=True)
    print(f"stored the {SSID} Wi-Fi password in Keychain item {SERVICE} ({len(psk)} characters)")


if __name__ == "__main__":
    main()
