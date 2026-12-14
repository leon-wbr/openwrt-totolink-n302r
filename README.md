# openwrt-totolink-n302r

> **AI disclaimer.** This project used agentic coding (AI agents writing, building and testing code under a human's direction) to get through its initial proof-of-concept phase. Every finding is now being verified by humans.

OpenWrt 25.12 for the **TOTOLINK N302R Plus V3**: a small 2.4 GHz router with a Realtek RTL8196E (Lexra) CPU, 4 MB of flash and 32 MB of RAM.

- Linux 6.18, with Realtek's Wi-Fi driver ported to it.
- [Kiln](#web-interface-kiln-not-luci), a web interface built for this router, in English, Georgian and German.
- It installs through the router's own bootloader, so the case stays closed.

**Only V3 is supported.** V1 and V2 are different hardware sold under the same name. [Hardware versions](docs/hardware-versions.md) shows how to tell them apart without opening the case.

This is an independent project. It is not affiliated with or endorsed by TOTOLINK, Realtek, Magti or the OpenWrt project.

## The goal

Magti, the Georgian ISP, hands this router to its customers. **Any Magti customer should be able to put OpenWrt on their own N302R.** Most of them aren't technical, but they care about speed and security. So:

- **Support at least as good as the ISP's.** Installing, recovering and updating must be possible from a browser, in Georgian.
- **As close to an OpenWrt release as possible.** The image is OpenWrt 25.12 with a short list of changes, each one forced by the hardware ([Close to OpenWrt](#close-to-openwrt)). Security fixes then come from OpenWrt itself.

The [Progress](#progress) goals measure the project against this.

## Contents

- [Install](#install)
- [Progress](#progress)
- [Close to OpenWrt](#close-to-openwrt)
- [Web interface: Kiln, not LuCI](#web-interface-kiln-not-luci)
- [Limits](#limits)
- [Support & Upstream](#support--upstream)
- [Further documentation](#further-documentation)
- [Licence](#licence)

## Install

There is no release yet. Releases will be on GitHub Releases, named like `25.12.0-n302r.1`, with `sha256sums`, the package manifest and `sources.txt`. Images ship with defaults only: no Wi-Fi key, no password and no ssh key.

Today the image goes in over TFTP from the bootloader's download mode. The stock web upgrade refuses it.

1. **Back up the flash if you can.** Going all the way back to stock needs the unit's own flash contents. There is no simple way yet to take that backup from the stock firmware.
2. **Enter download mode.** Power off, hold the reset button, power on, and keep holding for about 5 seconds. The bootloader answers on 192.168.1.6. This path comes from the bootloader's code and the emulator. It hasn't been tried on the unit yet.
3. **Send the image.** From a computer on a LAN port with a static address in 192.168.1.x, run `tftp 192.168.1.6`, then `binary`, then `put openwrt-…-cs6c.bin`. The bootloader writes the image and reboots.
4. **Log in within 15 minutes.** OpenWrt comes up on 192.168.1.1 and imports the stock Wi-Fi settings at first boot. If nobody logs in within 15 minutes, the recovery "parachute" sends the router back to download mode, and you can repeat step 3.

### The way back

- From OpenWrt, run `para arm && reboot -f`, or hold the reset button for 5 seconds. Either one lands in download mode.
- From there, send any image over TFTP: another release, or a stock image rebuilt from your backup.
- [OpenWrt on the N302R](docs/openwrt.md) has the flash layout, the parachute, factory reset and the full way back to stock.

## Progress

### Goals

Each goal serves [the goal](#the-goal) and is done when its check passes.

| Goal | Done when | Today |
|---|---|---|
| **Install with a browser** | A non-technical tester installs it from the stock firmware with this README, a browser and a network cable. | TFTP from download mode, which needs a TFTP client and a static address. |
| **Recovery** | Any failed install or bad setting ends in a working router, using only the reset button and the install steps. | The parachute and the reset button work on the unit. Going back to stock needs a flash backup nobody can take yet. |
| **First login in the browser** | A new owner opens 192.168.1.1, sets a password and has Wi-Fi and internet, without ssh. | Release images have no password and no ssh key, so nobody can log in. This blocks the first release. |
| **As fast as stock** | NAT throughput, both directions, is at least the stock firmware's on the same line (the maintainer's is 70 Mbit/s). | Not measured. |
| **Security updates** | A new image within 14 days of each OpenWrt 25.12 point release, and a move to the next series before 25.12's end of life. Verified by [`release-freshness`](https://github.com/leon-wbr/openwrt-totolink-n302r/actions/workflows/release-freshness.yml), whose runs show the days late per point release ([RELEASE.md](RELEASE.md#reading-the-metrics)). | No release yet. The pin contains v25.12.6, the newest point release, so `release-freshness` is green; the shipped column waits for the first tag. |
| **Close to OpenWrt** | Built from a tagged 25.12 release, and every difference is in [Close to OpenWrt](#close-to-openwrt). | Built from a commit on the 25.12 branch, with the kernel from OpenWrt main. |
| **Georgian** | Every page of the web interface works in Georgian on the unit. | Kiln is translated. The Georgian pass on the unit hasn't run. |

### Checklist

Every ticked item runs on real hardware: one unit, the maintainer's.

- [x] OpenWrt 25.12 with Kiln (image 3) is flashed and running.
- [x] Wi-Fi (WPA2), with a fix to the Wi-Fi script.
- [x] The parachute: a login deadline, the reset button and a flash log.
- [ ] Image 4: the parachute's CPU cost and fallback, Kiln's fixes from the router test, the Wi-Fi station list.
- [ ] Download mode by the reset button at power-on, tried on the unit.
- [ ] A flash backup a new owner can take before installing.
- [ ] The first-login path.
- [ ] Sysupgrade, so updates don't need TFTP.
- [ ] Install from the stock web upgrade.
- [ ] NAT throughput measured against stock.
- [ ] Find the root cause of the factory-reset quirk.
- [ ] Settle the licence of the Wi-Fi firmware files.
- [ ] The first public release, cut with the release workflow ([RELEASE.md](RELEASE.md)).

## Close to OpenWrt

The image is OpenWrt 25.12 as upstream ships it, except for these changes. [The full table](docs/openwrt.md#deviations-from-stock-openwrt) has the numbers.

- **Kernel 6.18 from OpenWrt main**, not 25.12's own. The RTL8196E port ([jnilo1/rtl8196e-gateway ↗](https://github.com/jnilo1/rtl8196e-gateway)) exists for 6.18.
- **GCC 15 with Lexra patches,** since the CPU lacks some MIPS instructions. OpenWrt's size-tuning patch is left out: with it, the code grew 28 % and the kernel didn't fit.
- **IPv6, the bridge, JFFS2 and overlayfs as modules.** The bootloader loads at most 1.12 MB of kernel. They load at boot, so they work as usual.
- **A few kernel options on, a few debug options off:** `/dev/mem` for the LED and the reset button, inotify for procd, VLAN filtering for br-lan; the debug options make room.
- **No package manager.** It costs about 1.2 MB. New packages come with a new image.
- **No PPP.** About 380 KB. The maintainer's line uses DHCP.
- **No hostapd.** Realtek's driver does WPA2 itself.
- **No sysupgrade image** yet. The bootloader can't boot OpenWrt's usual layout.
- **Three additions:** the parachute (recovery), the Wi-Fi import (the stock Wi-Fi settings at first boot) and Kiln in place of LuCI.

## Web interface: Kiln, not LuCI

LuCI, OpenWrt's usual web interface, doesn't fit this router. Measured, as compressed on flash ([Web interface](docs/webui.md)):

- **Flash:** full LuCI is 676 KiB, and each language adds about 70 KiB. The 25.12 image leaves about 410 KiB for the web interface and its server. A minimal LuCI without the Wi-Fi pages is already 396 KiB.
- **Runtime:** LuCI's server side runs on ucode, which with rpcd's ucode plugin costs another 93 KiB.
- **CPU:** this CPU is slow at starting processes. The parachute's old shell loops, at 31 forks a second, kept it 71 % busy in the kernel. LuCI's own CPU cost wasn't measured on the unit.

Kiln was built for exactly this router. It is a drop-in web interface on the same rpcd and ubus backend that LuCI uses, and it runs LuCI's page code unchanged in the browser.

- All 34 pages in English take 230 KiB, under a 250 KB budget. Georgian adds 31 KiB, German 29 KiB.
- It needs no ucode on the router.
- The router serves files and answers ubus calls. The browser does the rest.

Kiln's source isn't public yet; it is available on request. Without it, the build makes the same image without a web interface (the default: `KILN` unset, [Development](docs/development.md#building)). The release images with Kiln are built by the maintainer.

On the unit (image 3, 14 Dec 2026), 24 of 39 pages work, 12 are broken and 3 weren't checked. Kiln's side of the broken ones is fixed. The rest need the image: Wi-Fi status and stations through iwinfo, LED support, and a default config. Image 4 takes those.

## Limits

What the router and the browser need, and what the router can carry. [Limits](docs/limits.md) has the numbers and their sources.

- **Router (host):** Kiln has budgets for flash, RAM and CPU, and they only go down within a major version. Every build measures flash. RAM and CPU are still estimates.
- **Browser (client):** Safari 16.4, Chrome or Edge 111, Firefox 128, JavaScript on, from 360 px wide.
- **Clients and connections:** how many devices and connections the router handles on 32 MB of RAM isn't measured yet.

## Support & Upstream

### Support

- ✅ Install, recovery and the way back are documented, and the parachute catches a failed boot.
- ✅ Issues and pull requests are welcome. Please give the hardware version, the image and the parachute's log (`/tmp/para.log`).
- ⏳ Support equal to the ISP's is the goal, tracked in [Progress](#progress).
- ⚠️ There is no warranty. A failed install that the parachute doesn't catch may need a serial console.
- ⚠️ Tested on one unit. Yours may behave differently.
- ➡️ Next router: the TOTOLINK A702R is being prepared.

### Why OpenWrt won't take this router

The router stays in this repository. Each reason alone would be enough:

- **Too little flash and RAM.** OpenWrt dropped 4/32 devices after 19.07 ([commit 55e2d5e ↗](https://github.com/openwrt/openwrt/commit/55e2d5eb3b)) and treats 8 MB and 64 MB as the minimum ([8/64 warning ↗](https://openwrt.org/supported_devices/864_warning)).
- **A CPU no target supports.** Lexra needs a patched toolchain and its own CPU type. OpenWrt's `realtek` target covers switch chips, not this family ([target/linux/realtek ↗](https://github.com/openwrt/openwrt/tree/main/target/linux/realtek)).
- **An out-of-tree Wi-Fi driver,** without cfg80211 or mac80211 ([Wi-Fi on OpenWrt](docs/m4-wifi-openwrt.md)).
- **The bootloader's fixed layout,** which rules out OpenWrt's usual image and sysupgrade.

### What can go upstream

Nothing has been sent yet ([Upstreaming and maintenance](docs/upstream.md)).

- [ ] An rpcd crash fix, with a QEMU reproduction. Ready to send.
- [ ] `tools/webimg.py`, for Realtek's `.web` image format, as a C tool for OpenWrt's `firmware-utils`.
- [ ] LuCI fixes and Georgian translations from Kiln.
- [ ] Kernel fixes, to [jnilo1/rtl8196e-gateway ↗](https://github.com/jnilo1/rtl8196e-gateway).

## Further documentation

- [Development](docs/development.md): building, testing, the emulator and the repository layout.
- [History](docs/history.md): how the port got here, phase by phase.
- [Provenance](docs/provenance.md): where the Wi-Fi driver came from.
- [Releases](RELEASE.md): how a release is cut and checked.

## Licence

The GNU General Public License version 2 only, like OpenWrt: see [COPYING](COPYING), with the licence texts in [LICENSES/](LICENSES/). Every source says which licence covers it in its SPDX header, the Realtek driver's files are listed in [LICENSING](drivers/rtl8192cd/LICENSING), and `tools/spdx_check.py` checks that none is missing ([rules](docs/licensing.md)). Patches carry the licence of the project they patch.

- `drivers/rtl8192cd/` is Realtek's driver, from Realtek's GPL SDK, and it declares itself GPL to the kernel. About a third of its files carry a GPL version 2 header. Another third carry none, but Realtek publishes the same files with that header elsewhere (its halmac and phydm libraries, power sequences and register tables), so they are GPL version 2 too ([evidence](docs/provenance.md#licence-evidence)). The rest, among them the WlanHAL core, carry only a Realtek copyright line or nothing, and no licensed copy was found. These are marked as [unspecified](LICENSES/LicenseRef-Realtek-unspecified), not GPL. If Realtek objected, this directory is the part that would come out.
- The Wi-Fi firmware files in `drivers/rtl8192cd/WlanHAL/Data/8192E/` are redistributed as shipped in Realtek's SDK, without a licence statement of their own. They are not the firmware in linux-firmware ([note](drivers/rtl8192cd/WlanHAL/Data/8192E/FIRMWARE.md), [marking](LICENSES/LicenseRef-Realtek-firmware)).
