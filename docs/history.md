# History

How the port got from a stock router to OpenWrt, phase by phase. The plan with every step, its checks and its evidence was a JSON file with a status page rendered from it; both stay in the private development history.

## The stock unit

The unit is a TOTOLINK N302R Plus V3 running the stock firmware: Linux 2.6.30.9 on the RTL8196E, about 25 MB of usable RAM with about 6 MB free, and three flash partitions (mtd0 "boot+cfg+linux" 0x180000, mtd1 "root fs" 0x260000, mtd2 "flatfs" 0x20000). Its BusyBox has telnetd and ash's built-in printf, but no wget, nc, tftp, dd, chmod or checksum tools. `/bin/od` is not an octal dump: it is a Realtek wrapper that writes Wi-Fi chip registers, one of a dozen register and flash tools in `/bin`. The web interface listens on port 49491, and its System Command page can start telnetd. [Hardware versions](hardware-versions.md) has the hardware, and [the stock web interface](webui.md) its pages.

## Phases

- **G, getting started.** Identify the hardware, analyse the stock firmware, get a telnet root shell through the web interface, and write read-only scripts for it.
- **T, tests in RAM.** Everything ran in RAM through the stock firmware's telnet shell, so a power cycle undid it. A Lexra musl toolchain (T0), a static hello and an instruction-set probe (T1), a small downloader, BusyBox and dropbear (T2), and a full flash backup read over telnet (T3c).
- **U, own images through the stock upgrade.** The stock web upgrade's checks were read offline (U1, U2), a round trip with stock firmware proved the way back (U3), and a software parachute was added (U3b): the image marks its own kernel as invalid at boot and only restores it after a successful login, so any failure lands in the bootloader's download mode. U5 and U6 were small Linux 6.18 images with Wi-Fi that ran on the unit ([U5](u5.md), [U6](u6.md)).
- **M, OpenWrt.** An OpenWrt image that fits 4 MB (M3, [OpenWrt on the N302R](openwrt.md)), Realtek's Wi-Fi driver on 6.18 (M4, [the RAM test](m4-wifi-ram-test.md) and [on OpenWrt](m4-wifi-openwrt.md)), and the emulator that boots images through the real bootloader ([the rtl8196e emulator](emulator.md)).
- **O, the OpenWrt images on the unit.** Image 1 is M3 (OpenWrt main). Image 2 is M5 (OpenWrt 25.12, a single-section image and the space savings). Image 3 adds the kiln web interface. A later step compares NAT throughput with stock.

## Tools from the stock era

The stock-era work was driven from a Mac by `tt`, a step runner that joined the router's Wi-Fi, ran allow-listed commands over telnet, uploaded files in printf chunks and took the flash backup. It has left this repository. The tag `archive/stock-era` keeps it, with the router scripts, the command allow-list, the flash backup over the web UI, the plan and its status page, and the README that described them. Its generic part, a Wi-Fi hop that always rejoins home and wakes the agents that stalled while the Mac was offline, is moving into reeve.

## Other documents

- [Upstreaming and maintenance](upstream.md): what could go upstream, what can't, and the maintenance cost.
- [Provenance](provenance.md): where imported code came from.
- [A702R feasibility](a702r-feasibility.md): whether the same approach works for the TOTOLINK A702R. That work continues in its own repository.
