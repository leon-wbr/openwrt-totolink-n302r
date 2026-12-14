# Limits

What the N302R image needs from the router (the host) and from the browser that opens its web interface (the client), and what the router can carry.

Each number is marked **measured** or **estimate**. Most come from Kiln's budget document (`docs/BUDGETS.md` in the Kiln repository, 14 Dec 2026), where `pnpm budgets` measures and enforces them. The rest are from [Web interface](webui.md) and [OpenWrt on the N302R](openwrt.md).

## Host: the router

The N302R has 4 MB of flash and 32 MB of RAM. Stock firmware leaves about 25 MB usable ([History](history.md)).

### Flash

Compressed size on flash (squashfs-xz), **measured**:

| Part | Size |
|---|---|
| Kiln base package: 34 pages, English | 229.7 KiB (budget: 250 KB) |
| Georgian pack | 31.3 KiB |
| German pack | 28.7 KiB |
| Server route (uhttpd, uhttpd-mod-ubus, cgi-io, rpcd plugins), if the image lacks it | 85.8 KiB |
| Space the 25.12 image leaves for all of the above | about 410 KiB |
| Full LuCI, for comparison, without translations | 676 KiB |

### RAM

Peak RAM Kiln's backend adds while one browser has it open, **estimate** (not yet measured on the unit):

- uhttpd about 1.0 MiB, rpcd about 0.3 MiB more, about 0.6 MiB per call in flight.
- About 5 MiB at peak, with the browser's 6 calls in flight.
- Kiln's own limit for 4/32 routers is 4 MiB, so by this estimate the full build misses it. It needs measuring on the unit.

### CPU

- Starting a process is expensive here: the parachute's old loops, at 31 forks a second, kept the CPU 71 % busy in the kernel (**measured**, [OpenWrt on the N302R](openwrt.md)).
- Each Kiln backend call forks a shell, about 10 ms in the QEMU emulator. Polled calls must stay under 100 ms there, and pages poll every 5 seconds by default (**measured** in QEMU, not on the unit).
- During the first crawl of every page on the unit, the load reached about 3 and some pages didn't load within 8 seconds (**measured**, 14 Dec 2026).

### Rules

- Kiln's flash, RAM and CPU limits only go down within a major version.
- A feature that doesn't fit becomes optional on this router; no page disappears silently.
- Kiln supports an OpenWrt series as long as OpenWrt does.

## Client: the browser

From Kiln's client promise, checked by `pnpm budgets` on every build (**measured**):

| Browser | Minimum |
|---|---|
| Safari (macOS, iOS) | 16.4 |
| Chrome, Edge | 111 |
| Firefox | 128 |

- JavaScript is required, as in LuCI.
- Screens from 360 px wide.
- First load before the login form: about 90 KiB compressed, under a second at 1 Mbit/s.
- At most 30 MiB of memory in the browser tab (**estimate** today: 10 to 20 MiB).
- The minimum browsers only move in a major release, and never to a version less than 3 years old.

## What the router can carry

How many devices and connections the image handles is **not measured yet**:

- Wi-Fi stations and DHCP leases at once.
- Connection-tracking entries (`nf_conntrack_max`) on 32 MB of RAM.
- NAT throughput: the goal is at least the stock firmware's ([Progress](../README.md#progress)).
