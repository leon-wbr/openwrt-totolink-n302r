# The rtl8196e emulator

A QEMU machine that boots the N302R Plus V3's real 4 MiB flash ([hardware versions](hardware-versions.md)) from the reset vector, through the stock bootloader, so that failure modes of the one-shot OpenWrt flash can be caught on the Mac first. It is QEMU 11.1.4 with the patches in [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux)'s `tests/qemu/qemu/` at `toolchain/jnilo1.pin`, which `emu/build-qemu.sh` takes from that checkout (0001 the CPU and board, 0002 a cable per port, 0003 U6's L2 toCPU filter and EN25Q32A, 0004 and 0005 interrupts that are pending when the Lexra CPU sets IEc, 0006 [direct boot](#direct-boot)). They were ours, in `emu/qemu/`, until jnilo1 merged them with the tests below (rtl8196e-linux #5, 18 Dec 2026): a Lexra CPU mode in `target/mips` and a board in `hw/mips/rtl8196e*.c`.

```sh
reeve heavy --priority low -- emu/build-qemu.sh   # clone, patch, build on the build volume (/Volumes/totolink-build/emu)
tests/emu/run.sh                                  # T-emu-1..3; tests/emu/run.sh t2 runs one
python3 -I tests/emu/emu.py boot [FLASH]          # interactive console; Ctrl-A x quits
```

Runs land in `/Volumes/totolink-build/emu/runs/<ts>-<test>/`: `console.log`, `qemu.log` (`-d unimp,guest_errors`: every access to an unmodelled register), `flash.bin` (the chip after the run) and `cmd.txt`. The guest LAN is slirp at 192.168.1.0/24, with the host at 192.168.1.2. These host ports are forwarded: UDP 127.0.0.1:10069 to the bootloader's TFTP server at 192.168.1.6:69, TCP 10022 to 192.168.1.1:22, and TCP 10080 to the stock web UI at 192.168.1.1:49491.

## Tests (`tests/emu/run.sh`)

- **T-emu-1irq, interrupt after sleep.** A synthetic reset ROM warms a translated block, sets software interrupt IP0 and sleeps with IEc clear. On wake it enables interrupts for one instruction. The exception vector checks Cause and EPC and prints P only for an interrupt at the expected PC. Run with `python3 -m unittest tests.emu.emu_tests.T1_irq`. In the old model, Lexra mtc0 Status used DISAS_STOP, which can chain to the next cached block and disable interrupts again before QEMU checks them. Linux then kept returning to realtek_wait even with the timer and NIC pending. Patch 0004 returns to the CPU loop on a Status write, as the generic MIPS translator does.
- **T-emu-1, stock boot.** The flash is backup mtd0 + mtd1 + mtd2. The stock bootloader v1.4 decompresses stage 2, checks the cr6c kernel and jumps to 0x80500000. Then the 2.6.30 kernel probes the switch, BusyBox init starts, the stock rc scripts run and boa starts on port 49491. The test passes when boa answers `GET /` over the emulated LAN (`Server: Boa/0.94.14rc21`). It takes about 40 s.
- **T-emu-2, download mode and recovery.** It writes `xr6c` over the cr6c magic at 0x60000. The bootloader skips the kernel and prints `<RealTek>` in TFTP download mode on 192.168.1.6. The test uploads `backup/recovery-cr6c-r6cr.bin` over TFTP. AUTOBURN checks and burns cr6c to 0x60000 and r6cr to 0x180000, then reboots, and the stock kernel boots. The flash afterwards must be byte-identical to the backup.
- **T-emu-3, OpenWrt.** `EMU_T3_IMAGE` (default `out/n302r-openwrt.web` in the main checkout) is checked and written as boa would write it (`tools/webimg.py`).
  - 3a: the stock stage 2 must hand off and 6.18 must boot. The parachute must ARM: the flash file reads `xr6c` at 0x60000. Dropbear must answer on 192.168.1.1:22. Then `para disarm` on the console (the command the image's success loop runs) must write `cr6c` back.
  - 3b: with no success, the test kills the watchdog daemon without the magic close. The 6.18 driver keeps the hardware fed until the daemon's 30 s timeout lapses, and then the 671 s hardware window expires. So the reset comes after up to about 12 minutes. The test then expects download mode, a TFTP recovery, and the stock kernel.
  - The test skips while the image is missing.
  - With `EMU_T3_KNOWN_HOSTS` set, 3a also checks the served ed25519 host key against that known_hosts file (via `ssh-keyscan`).
  - The cable is in switch port 4 (a stock LAN jack) unless `EMU_LANPORT` says otherwise.
  - Image bugs T-emu-3 caught on 20261211, all fixed before the flash:
    - rtl8196e-eth took carrier from port 0 only, the stock WAN jack, so a LAN-jack cable gave no LAN (image 64a6418f).
    - dropbear stalled about 3+ minutes on crng init: there is no cycle counter, so jitter entropy gives up and the crng waits for interrupt entropy, and only a pubkey login disarms. A build-time host key and a seedrng seed fix it (ca19d79c → cdfbf59a).
    - `pidof` is absent in that BusyBox (test-side only).
  - First green image: cdfbf59a.
  - Host ports are `EMU_PORT_BASE` + 69/22/80 (default 10000), so two runs can share the machine; + 81 forwards the guest's port 80 (uhttpd).

- **T-emu-4, the unit's own upgrade path.** The stock firmware boots, the test logs in to boa with the Keychain item `tt-n302r-web` and POSTs `EMU_T3_IMAGE` to `/boafrm/formUpload` exactly as `tt upgrade` does, then GETs the countdown page. The unit's own boa and `/bin/fwd` write the flash and reboot. The flash at the next bootloader banner must equal `emu.web_upgrade()` over all 4 MiB, and the bootloader must boot it to /init's ARM. On cdfbf59a (20261212): byte-identical, 14.7 s from the countdown GET to the reboot, then ARMed. `fwd` prints `success upgrade: 0`, `success upgrade: 1` and then `Open mtd device:  error, reboot.` on every run; the flash is right regardless.
- **T-emu-5, U5** (docs/u5.md; `EMU_T5_IMAGE`, default `out/n302r-openwrt.web` in this tree). It reruns 3a and 3b on the U5 image, then: (c) a pubkey ssh login alone disarms, and the box stays on .1 with Wi-Fi failed; (d) with no login, the 900 s deadline lands in download mode, and after the TFTP recovery stock reads the flash log back through System Command (`tail -c 32768 /dev/mtdblock0`: stock has no dd); (e) a kernel panic, made by planting a `break` over `ksys_sync` with devmem, lands in download mode. (f) a password-only login as the web UI user (Keychain `tt-n302r-web`, through `SSH_ASKPASS`) gets uid 0 and disarms, and a wrong password neither logs in nor disarms. The front LEDs and the reset button (`Emu.button()`, `Emu.led()`, `Emu.bar()` over the HMP monitor socket `mon.sock` and `gpio.trace`):
  - (g) the phase on the CPU LED and the LAN/WAN bar through a normal boot, the login and a forced stage 4, plus the loop's CPU cost (/proc/stat with the loop running against stopped);
  - (h) a 5 s hold: the countdown, download mode, the TFTP recovery, stock, and the `button: held 5 s` line still in the flash log;
  - (i) a 1 s press changes nothing;
  - (j) the pin held from the kernel hand-off: no reboot until it is released and pressed again;
  - (k) a hold after the login disarmed: download mode;
  - (l) held at power-on: the stock bootloader itself escapes to download mode (`Escape booting by user`).
  - U6 (docs/u6.md): (m) eth0 has H601's MAC on two boots, br0 is pinned to it, and br0 on another MAC blacks out ssh; (n) the image's iwpriv drives set_mib/get_mib through 6.18 on `wlanf` from `tests/emu/wextfake` (`EMU_WEXTFAKE`, default `out/wextfake.ko`); (o) a power cut in the middle of `para log`'s 64 KiB rewrite (0x170000 erased, header cr6c) lands in download mode. (c) also checks the 64 KiB erase blocks and that the kernel's tail in the log's block is unchanged.
- **T-emu-8, M2: LAN and WAN apart** (`EMU_T8_KERNEL`, default `out/kernel-m2`: `KTREE=… KOUT=/r/out/kernel-m2 toolchain/kernel/trim.sh final`; U5's rootfs from `EMU_T8_ROOTFS_FROM`). (a) With the cable in each LAN jack (ports 1–4) in turn, ssh over it works, the guest pings the Mac (192.168.1.2), eth0 has carrier and eth1, with no WAN cable, has none. (b) With a second cable in port 0, eth1 at 10.0.2.15 pings slirp's 10.0.2.2, the PVIDs read back as 2 for port 0 and 1 for ports 1–4, and the two captures never carry the other side's MAC or addresses.
- **T-emu-7, M3/M5 on OpenWrt** (docs/openwrt.md; `EMU_T7_IMAGE`). T-emu-5's tests on the OpenWrt image, plus M5's: (f) TFTP writes the cs6c image as the bootloader's AUTOBURN does, (g) the jffs2 overlay survives a reboot and firstboot resets it, (r) `tools/n302r-restore-flatfs.sh` puts the flatfs back and stock boots, (s) what stock writes on a blank flatfs, (c) the documented WAN MAC clone reaches eth1, the switch's NETIF and L2 tables and the DHCP lease, live and after a reboot, (y) with wlan0 up, a LAN interface update doesn't restart Wi-Fi and an `ifup lan` puts wlan0 back into br-lan. g_led also checks the kernel's LED: `/sys/class/leds/cpu` reads lit after the login, as the pin does, and its timer trigger blinks A6. (n) skips: wextfake doesn't link against the OpenWrt kernel (TRIM_UNUSED_KSYMS).
- **T-emu-9, M5 + kiln** (`EMU_T9_IMAGE`): T-emu-7 on image 3, and (u) kiln from uhttpd on port 80 and a ubus login through rpcd.
- Shards: `LOGS=DIR tests/emu/shards.sh "a b d" "e f" …` runs each quoted group in its own QEMU on ports 12000 + 100·i and reruns failures alone; QEMUs are CPU-bound, so keep to 4 at once.

Timing is not the unit's. TCG runs the guest about 12× faster than the real RLX4181: 6.18 calibrates 4820 BogoMIPS here against 398.95 on the unit. Timers and the watchdog run on the host clock at the programmed rates, but CPU-bound work is much quicker in emulation. Any check that races CPU work against a wall-clock deadline needs scaling before it says anything about the unit. One example: dropbear `-R` host-key generation takes about 3 minutes here.

Known cosmetic difference: the bootloader's MHz figure (`[16bit](2923MHz)`) comes from a timing loop against the host's speed, so it is meaningless.

## Direct boot

`-kernel` boots a kernel ELF without the flash and the bootloader:

```sh
qemu-system-mips -M rtl8196e,lanport=4 -m 32 -display none -serial stdio \
  -kernel vmlinux -dtb board.dtb -initrd initramfs.cpio -append "console=ttyS0,38400 rdinit=/init" -nic user
```

The CPU starts at the ELF entry with the UHI convention: `a0 = -2` and `a1` = the devicetree's KSEG0 address with `-dtb`, `a0 = 0` without. `-append` replaces `/chosen/bootargs` and `-initrd` sets `/chosen/linux,initrd-start` and `-end`, so both need `-dtb`. The devicetree and the initrd sit below the last 1 MiB of RAM. `flash=` is optional here: without it the chip is blank (erased) and not backed by a file. A watchdog reset starts the kernel again. The stock-flash path is unchanged.

jnilo1's kernel takes a devicetree passed this way over its built-in one since 5607bb0 (`plat_mem_setup()` in `arch/mips/realtek/setup.c`), merged with the tests.

T-emu-8's checks run on this path as [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux)'s `tests/qemu/`, upstream since #5. They need no flash backup. It builds the platform kernel twice with the reference configuration and `CONFIG_BLK_DEV_INITRD`, once with `CONFIG_RTL8196E_ETH_MULTI_IFACE` and once without, plus a static BusyBox initramfs. The kernel with the option boots with this board's devicetree (`toolchain/kernel/dts/`, carried in the kit until the board is upstream) and gets these checks:

- With the cable in each LAN jack in turn: carrier on eth0 and none on eth1, a ping to the host, and the host reaches the guest's TCP port 23.
- With a second cable in port 0: eth1 pings slirp's 10.0.2.2, the PVIDs read back as 2 and 1, and neither capture carries the other side's MAC or addresses.

The kernel without the option boots with the Lidl gateway's devicetree (eth0 = port 4) and gets the LAN checks on port 4 with no eth1. On this machine:

```sh
SRC=/Volumes/totolink-build/emu/qemu-src-direct reeve heavy --priority low -- emu/build-qemu.sh
# in the toolchain image, from the kit's checkout K on the build volume:
#   OUT=/w/emu/direct-out BUILD_ROOT=/w/emu/direct-kbuild bash K/tests/qemu/build.sh
python3 -I K/tests/qemu/run_tests.py --qemu /Volumes/totolink-build/emu/qemu-src-direct/build/qemu-system-mips \
  --out /Volumes/totolink-build/emu/direct-out
```

## Fidelity

### CPU: `-cpu rlx4181` (QEMU patch, not a plugin)

| | Real RLX4181 | Emulator |
|---|---|---|
| ISA | MIPS-I plus Lexra additions, MIPS16 | MIPS32 decoder with a Lexra filter (`decode_lexra()` in `target/mips/tcg/translate.c`) |
| lwl/lwr/swl/swr, ll/sc, movn/movz, sync | run (unit probe T1b, `toolchain/gates.sh`) | run |
| mul, tge/teq/…, rdhwr | SIGILL (T1b) | Reserved Instruction |
| clz/clo, branch-likely, pref, SPECIAL3, eret, wait | not in the Lexra opcode table (jnilo1 binutils patch) | Reserved Instruction |
| mad/madu/msub/msubu, mflxc0/mtlxc0, CP3 moves | Lexra opcodes | run |
| sleep | halts until an unmasked interrupt is pending, even with IEc clear (6.18 idles with interrupts off) | same (Config7.WII); a sleep in a branch delay slot (GAS puts it after `jr ra`) halts at the branch target. An `mtc0 Status` or `rfe` that sets IEc while an interrupt is pending leaves the TB loop, so the interrupt is taken (0004). Without that the idle loop livelocked: it woke, enabled interrupts and slept again for minutes, and all guest TCP stopped |
| Exceptions | R3000: KUo/IEo/KUp/IEp/KUc/IEc stack, `rfe`, UTLB vector 0x80000000, general 0x80000080 (BEV: 0xbfc00100/0x180) | same (`lexra_helper.c`); CP0_Status keeps an R4000 mirror so QEMU's generic code is unchanged |
| TLB | 32 R3000 entries (EntryHi VPN/ASID<<6, EntryLo PFN/N/D/V/G), Random 31..8 | same |
| Vectored interrupts | ESTATUS/ECAUSE IP8..15, jump to INTVEC + 8·n | same; IP15 wins |
| CCTL ($20), IMEM/DMEM (CP3) | cache ops; on-chip SRAM windows | stored only: no cache, IMEM/DMEM read and write through to DRAM (logged) |
| CP0 Count/Compare | absent | absent (no QEMU CP0 timer) |
| PRId | 0xcd00 (jnilo1 POST-MORTEM) | 0xcd00 |

### SoC peripherals (`hw/mips/rtl8196e.c`)

| Block | Address | Model |
|---|---|---|
| DRAM | 0x00000000, 32 MiB | RAM. No size-probe aliasing. |
| SPI NOR | controller 0x18001200, read windows 0x1d000000 and 0x1fc00000 | SFCR/SFCR2/SFCSR/SFDR shift register with 1–4 byte beats and the RBO/WBO lane order, CS on SFCSR bit 31. Chip: RDID (JEDEC 0x1c3016, EN25Q32A, which 6.18 erases in 64 KiB blocks as on the unit; docs/u6.md says why that part. `-M rtl8196e,jedec=0xc22016` gives the old MX25L3205D with 4 KiB sectors), RDSR, WREN/WRDI, READ/FAST READ, PP, SE/BE32/BE64/CE. Writes go straight into the backing file. No timing: WIP never shows busy. |
| UART0 | 0x18002000 | 16550 on stdio. Registers in byte 0 of each word; word writes carry the byte in bits 31:24. UART1 is not modelled. |
| Interrupt controller | 0x18003000 | GIMR, GISR (level), IRR0..3 routing nibbles: 2–7 go to CPU IP2..7, 8–15 to Lexra IP8..15. |
| Timers | 0x18003100 | TC0/TC1 with 28-bit counts in bits 31:4, timer (periodic) or counter mode, TCIR W1C. CDBR DivFactor sets the tick at 200 MHz / DivFactor. A DATA write restarts the count. |
| Watchdog | WDTCNR 0x1800311c | Enabled unless WDTE = 0xA5; expiry after 2^(15+OVSEL) ticks resets the machine. RAM and flash survive, WDIND is set after the reset. |
| GPIO | 0x18003500 | Register file. PABCD_DAT reads the output latch on DIR=1 pins and the `gpio-in` levels on inputs (default all 1: the reset button A5 released). `-M rtl8196e,gpio-in=0xffffffdf` holds it from power-on; `(qemu) qom-set /machine gpio-in 0xffffffdf` presses it at run time. `gpio-trace=FILE` logs every change of a GPIO register or PIN_MUX_SEL/PIN_MUX_SEL_2 as `<host ns> <address> <value>`. |
| System/memory controller | 0x18000000 / 0x18001000 | Register files; chip id 0x8196e000, HW strap 0x400. |
| Ethernet | CPU interface 0x18010000, switch 0x1b800000, tables 0x1b000000 | See below. |
| Wi-Fi (PCIe RTL8192ER) | 0x18b00000.. | **Empty slot.** Reads as 0 through the unimplemented-device catch-all; the drivers see no link. |
| Everything else in 0x00000000–0x1fffffff | | Reads 0, logged under `-d unimp`. |

### Ethernet (`hw/mips/rtl8196e_nic.c`)

The model has the CPU side of the Realtek 865x switch. It uses the pkthdr and mbuf descriptor rings: RX into ring 0 with the OWN/WRAP bits, TX from ring 0 on CPUICR.TXFD, CPUIIMR and CPUIISR on intc source 15, run-out status, and a ring reset on TRXRDY or a ring base write. One QEMU network backend is the cable in one switch port: `-M rtl8196e,lanport=N`, default 4, a LAN port in the stock map. More cables are optional: `pN=ID` puts the `-netdev` with that id into switch port N; port 0 is the stock WAN jack (`emu.Emu(…, wan=True)`: slirp 10.0.2.0/24 in port 0, `wan.pcap`; `cables={3: "socket,…"}` for others, `p3.pcap`). Cabled ports show link at 100/full in PSRP and on their PHYs; the other ports report link down.

Which frames reach the CPU is modelled (U6): broadcast and multicast, and unicast only to a MAC in a valid NETIF table entry (0x1b040000, the gateway MACs; stock 2.6.30 relies on this alone) or with a toCPU entry in the L2 table at 0x1b000000 (4-way rows hashed by the MAC's XOR and the FID), unless FFCR (0x1b804428) bit 1 traps unknown unicast. 6.18's rtl8196e-eth writes both for eth0's MAC only, so a bridge MAC that isn't eth0's is deaf to unicast, as on the unit; each such drop goes to qemu.log as `no toCPU L2 entry`.

Faked:
- There is no L2 or VLAN switching between the ports. A frame the CPU transmits reaches every cable whose port its ph_portlist includes; an ASIC lookup (PKTHDR_HWLOOKUP, which the stock driver uses with portlist 7 for bridged unicast) reaches the lanport cable only. So the VLAN and L2 tables the driver writes are stored, not obeyed: T-emu-8 checks the 6.18 driver's port choice and its PVIDs, not the ASIC's forwarding between the LAN jacks. Every received frame arrives with ph_portlist = the port of its cable and that port's PVID (from PVCR).
- The checksum-OK bits (CSUM_IP_OK|CSUM_TCPUDP_OK) are always set on RX: the stock driver drops frames without them, and the real ASIC sets them after checking.
- MDIO answers at once, from five generic MII PHYs.
- SWTACR copies TCR0..7 into the table memory and reports success. TLU ready follows TLU start.
- The CRC is never checked. The 4-byte CRC slot is zero. ph_len counts it unless CPUICR.EXCLUDE_CRC (bit 16) is set: the stock driver leaves the bit clear, 6.18's rtl8196e-eth sets it.

### Network as the tests use it

slirp, restricted (no route out), 192.168.1.0/24 with the host at 192.168.1.2. Every run writes `lan.pcap`. The stock bootloader's download mode listens on 192.168.1.6 (TFTP); the stock firmware and OpenWrt on 192.168.1.1.

### Stock console

The stock `/etc/inittab` has every console shell commented out, so on the unit and in the emulator the stock userland prints its boot log and then takes no input. T-emu-1 therefore checks the userland over the LAN (boa's `Server:` header) rather than on the console.
