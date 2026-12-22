# Upstreaming and maintenance

What of the N302R work could go to OpenWrt, LuCI or the kernel, what can't and why, what the overlay approach costs to keep alive, how that cost could shrink, and how a public release would look. State as of 13 Dec 2026; the kernel patches in section 1 and the I-MEM policy as of 17 Dec 2026. Apart from those patches, nothing here has been sent anywhere: every contribution needs the maintainer's go-ahead and their `Signed-off-by`. The prepared patches, PR texts, test scripts and send steps are in [upstream/](../upstream/).

Some of the files named below are in the separate kiln repository, and are marked so. Claims about upstream projects that this repository can't confirm by itself are marked "not checked here".

## 1. Realistic upstream candidates

| What | Where it is | State | Next step |
|---|---|---|---|
| rpcd exec crash fix | kiln: `backend/patches/rpcd/0002-exec-unregister-exec-pipe-descriptors-before-closing.patch` (on kiln's main), with a QEMU repro in `backend/patches/rpcd/repro/` | Ready as a patch. It carries the maintainer's `From:` but no `Signed-off-by` yet. Image 3 (KILN=1) applies kiln's copy: `openwrt/kiln/feed.sh` takes it from the kiln checkout and `openwrt/build.sh` puts it into `package/system/rpcd/patches/` | Ready to send from [upstream/rpcd/](../upstream/rpcd/), tested in QEMU on 25.12.6; ask for the backport to `package/system/rpcd` in 24.10 and 25.12 |
| Image tool for the Realtek `.web` format (`cr6c`/`r6cr`/`w6cg` sections) and the single-section `cs6c` image | `tools/webimg.py` (check, `--build` and `--build-cs6c`) and the image recipe in `openwrt/target/linux/rtl8196e/image/Makefile`; the section table is also read by `tools/parse_web.py` | Works for this unit: T-emu-4 showed the stock boa/fwd writing its output byte for byte, and the unit runs U6 from it. It is Python with the N302R's model string and partition sizes as constants | The C rewrite for OpenWrt's `firmware-utils`, `mkrtkweb`, is in [upstream/firmware-utils/](../upstream/firmware-utils/), held until it can go upstream with A702R support (an RTL8197F target and its image recipe). Other routers with Realtek's RTL819x SDK bootloader use the same magics: `docs/a702r-feasibility.md` found `cr6c`/`r6cr`/`w6cg`/`cs6c` in the A702R's boa too |
| kiln's fixes for LuCI and OpenWrt | kiln: `docs/upstream.md`, on kiln's main (ecc90b7) | That list has the rpcd patch above, two LuCI menu/feature-detection fixes and Georgian strings for Weblate | Follow that document; it belongs to the kiln repository |
| RTL8196E kernel fixes: PCIe IRQ route, DMA cache exports, carrier on every member port, the WAN interface (`interface@1`) | upstream now | Merged into [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux) as #1–#4 on 16–17 Dec 2026 and released in v1.2.0; `toolchain/jnilo1.pin` pins its main after that (158f607, below); our copies of the patches are gone. The WAN interface is behind `CONFIG_RTL8196E_ETH_MULTI_IFACE`, set in `openwrt/kernel.config`. v1.2.0 also stopped filling I-MEM by itself, so the build applies a policy of ours ("I-MEM policy" below) | Bench the v1.2.0 image on the unit against the v1.0.1 one, then profile our own policy |
| The RTL8196E QEMU machine (Lexra CPU mode, board, direct boot) and its Ethernet tests, plus taking a loader-passed devicetree in `plat_mem_setup()` | upstream now | Merged into [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux) as #5 on 18 Dec 2026 (`tests/qemu/`, the six patches as `tests/qemu/qemu/0001`–`0006`; setup.c in 5607bb0), on its main after v1.2.0. `toolchain/jnilo1.pin` pins that main (158f607) and `emu/build-qemu.sh` applies the patches from it; our copies in `emu/qemu/` are gone | Back to a tag once jnilo1 releases one with them |
| Generic OpenWrt or kernel fixes found on the way | none open today | The candidates so far are N302R-specific (see section 2) | Note each one here when found, with a reproduction outside the N302R |

Two things that look generic but are not ready: `mtdsplit_cs6c` (`openwrt/target/linux/rtl8196e/files-6.18/drivers/mtd/mtdsplit/mtdsplit_cs6c.c`) only makes sense together with a target that uses it, and the factory reset quirk (`docs/openwrt.md`, "Factory reset") has no root cause yet.

### I-MEM policy

The RTL8196E runs code from a 16 KiB on-chip I-MEM at zero wait state. Since v1.2.0 rtl8196e-linux places nothing there by itself: each firmware ships a policy, one `object<TAB>section` line per function, for one exact kernel release and configuration (upstream `kernel/imem/README.md`). On jnilo1's gateway the placement is worth about 4.5 Mbit/s of TCP.

- Ours is `openwrt/target/linux/rtl8196e/imem/<kernel version>.tsv`, now `6.18.68.tsv` (the 6.18.67 selection, carried over unchanged when OWRT_MAIN moved to 6.18.68; the gate checks every entry again): the gateway's 6.18.66 policy carried over as upstream suggests for a first pass, minus seven of its 89 entries. Six are out-of-line copies (`local_bh_disable`, `local_bh_enable`, `do_raw_write_seqcount_begin`/`_end`) that our kernel inlines, and `count_partial` in `mm/slub.o` doesn't exist with `CONFIG_SLUB_TINY`, so the gate refused the unchanged policy. It was profiled on the gateway's workload, not on the N302R's.
- `target/linux/rtl8196e/Makefile` follows upstream's build contract through `imem/imem.sh` and upstream's tools (copied in by `openwrt/build.sh`): the first link leaves the window empty, `apply_local_holes.py` moves the policy's sections into it and leaves holes of the same size behind, vmlinux is relinked, `verify_policy.py` checks the window against the policy and `scan_dynamic_code.py --gate-window` refuses runtime-patch sites in it. Any failure, or no policy for the kernel version, stops the build. `openwrt/build.sh` prints the gate again at the end: `linked .iram   : N/15872 bytes`.
- The gateway's policy fills 15868 of 15872 bytes on the gateway; ours links to 14908 of 15872 on our kernel (82 sections). The spare 964 bytes stay empty until a profile of our own says what belongs there.
- On a 6.18 point release, copy the policy to the new version's name and let the gate decide. If it fails (a section gone or grown past the budget), drop entries until it passes or take the gateway's newer policy.
- A policy of our own needs the unit: a profiling build (`IMEM_PROFILE=1`), `/proc/profile` captures under TCP TX and RX, `select_profile.py` and `write_policy.py`, then a paired bench against the current image (upstream's "Method").

## 2. Not realistic upstream, and why

These parts carry most of the maintenance, and they stay in this repository.

| Part | Where | Why it stays here |
|---|---|---|
| The `rtl8196e` target | `openwrt/target/linux/rtl8196e/`, the board in `toolchain/kernel/dts/rtl8196e-totolink-n302r-plus.dts` and `toolchain/kernel/patches/` | A device with 4 MB flash and 32 MB RAM. OpenWrt stopped building images for 4/32 devices from 22.03 on (not checked here), so a new target for one would not be accepted |
| Lexra toolchain support | `toolchain/patches/gcc/15.2.0/980-lexra-no-lwl-lwr.patch`, `toolchain/patches/musl/1.2.6/910-lexra-lx4380-no-rdhwr.patch`, `openwrt/patches/0001-lexra-lx4380-cpu-type.patch`, plus jnilo1's binutils/gcc/musl patches (`docs/provenance.md`) | Lexra cores lack the unaligned load/store instructions (`lwl`/`lwr`/`swl`/`swr`) and need their own CPU type. Mainline GCC has never had Lexra support (not checked here), and a patent-era MIPS variant with one hobby user base is not something GCC or binutils would take now |
| Lexra and RTL8196E in the mainline kernel | jnilo1's `patches-6.18` and `files-6.18` at `toolchain/jnilo1.pin`, plus `toolchain/kernel/patches/` | Not in mainline (not checked here beyond the fact that we need jnilo1's patches to boot). Mainline MIPS is shrinking, not taking new old cores |
| Realtek's `rtl8192cd` Wi-Fi driver | `drivers/rtl8192cd/`, `openwrt/feed/rtl8192cd/` | Vendor code (v1.7 from Realtek's SDK, `docs/provenance.md`) on wireless extensions with its own WPA, no cfg80211/mac80211 (`docs/m4-wifi-openwrt.md`). The kernel would not take it in this form; the way out is a mainline driver (section 4) |

## 3. Maintenance load of the overlay approach

The overlay is: a pinned OpenWrt release, plus our target directory, toolchain patches, kernel patches, the Wi-Fi driver and our own flash and recovery path, applied by `openwrt/build.sh`.

| Part | What it is | Risk on updates |
|---|---|---|
| Device data | DTS, `base-files` (MACs, network, rootfs_data), `n302r-wifi-import` | Low. Breaks only when OpenWrt changes board.d or preinit conventions |
| Target patches | jnilo1's 6.18 patches (pinned), `toolchain/kernel/patches/`, `patches-6.18/951`–`954`, the I-MEM policy | Medium. Each 6.18 point release can make a hunk fail or the policy stop verifying; jnilo1 may move on to another kernel |
| Toolchain | the Lexra patches above, and removing OpenWrt's `300-mips_Os_cpu_rtx_cost_model.patch` | Medium to high. Every OpenWrt major release moves gcc, binutils or musl; the musl patch already had to be rebased once for 25.12's 1.2.5 (`docs/openwrt.md`) |
| Wi-Fi driver | `drivers/rtl8192cd/` with our 6.18 port (`rtl_compat.c`, the private ioctls from U6) | High. Wireless extensions and old DMA/PCI APIs are what the kernel removes first |
| Own flash and recovery path | `tools/webimg.py`, the parachute (`payload/para.c`, `openwrt/feed/n302r-parachute/`), the emulator (`emu/build-qemu.sh` with rtl8196e-linux's `tests/qemu/qemu/` patches, `tests/emu/`) | Low to medium. Stable as long as the bootloader stays stock; the emulator is what makes changes safe, and it needs QEMU patch rebases too |

Rough cost, as estimates from the M3 and M5 work, not measured:

- **OpenWrt point release** (25.12.x): rebuild, run the emulator tests, a day on the unit. Half a day of work when nothing breaks.
- **6.18 point release**: update the kernel version, refresh patches, carry the I-MEM policy over, rebuild, emulator tests. Half a day to a day; more when jnilo1's patches or the Wi-Fi port need a hunk rewritten.
- **Yearly OpenWrt major release**: rebase the toolchain patches on new gcc/binutils/musl, check the size budget again, rerun the whole emulator suite and the unit checks. One to two weeks.

**The 25.12 + 6.18 hybrid.** M5 takes openwrt-25.12 v25.12.7 (9b2171e9) with the 6.18 kernel parts from main (e8dd3e1e), Linux 6.18.68 (`docs/openwrt.md`, "Base"). OpenWrt doesn't ship that combination, so nobody else tests it, and every 25.12 point release means carrying main's kernel parts forward by hand. 6.18 is the current long-term kernel (not checked here), so it is the right kernel to stay on; the hybrid should end as soon as an OpenWrt release ships 6.18 itself, and then the overlay pins that release unchanged.

**Long-term risks.**

- The Wi-Fi driver against kernel APIs: wireless extensions, private ioctls and the old PCI/DMA helpers can be removed in any new long-term kernel. Staying on 6.18 buys time until 6.18 reaches its end of life.
- Upstream dropping old MIPS: OpenWrt or the kernel removing pieces the target relies on (32-bit MIPS big-endian, soft float, small-flash options), or OpenWrt's toolchain moving past what the Lexra patches can follow.
- Flash growth: M3 left 87,092 B before the stock flatfs, and M5 freed more with the space work. Each OpenWrt release grows a little; 4 MB will run out, and then features have to go.

## 4. Levers to reduce the load

- **A mainline Wi-Fi driver.** The radio is an RTL8192E(R) on PCIe, ID `10ec:818b` (`docs/m4-wifi-ram-test.md`, `docs/hardware-versions.md`). Mainline's rtlwifi family has an `rtl8192ee` driver for a PCIe RTL8192EE (not checked here). A time-boxed feasibility check first: is that the same chip and PCI ID, does rtlwifi work on a big-endian, non-coherent Lexra system, does its AP mode work with hostapd, and does mac80211 + cfg80211 + hostapd fit the flash (`docs/m4-wifi-openwrt.md` already counts about 90 KB of squashfs for OpenWrt's wireless scripts alone). If it works, the biggest maintenance item disappears; if it doesn't fit, it is a clear answer.
- **Sharing maintenance with RTL819x community projects.** The kernel side already depends on [jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux) (`toolchain/jnilo1.pin`), so feeding our kernel fixes back there was the obvious first step; four are merged (section 1). Which other RTL819x projects are active needs research; `docs/a702r-feasibility.md` lists ports for the newer RTL8197F, not for the RTL8196E.
- **Scripting the release path.** One command from a pinned OpenWrt commit to the release files (images, sha256sums, manifest, source archive), with the emulator tests as the gate, so a point release is mostly machine time.

## 5. Release approach

- An overlay repository on a pinned OpenWrt release, released on GitHub Releases with versions like `25.12.0-n302r.1`.
- Each release carries: a factory image for a box on stock firmware, the TFTP recovery image, a sysupgrade image, `sha256sums`, the manifest, and the GPL sources (the pinned OpenWrt commit and all our patches and packages); ideally an ImageBuilder too.
- Caveats from the current images. M5's single `cs6c` image can only be installed over TFTP: the stock web upgrade refuses `cs6c`, so the "factory image in TOTOLINK format" means either the M3-style `.web` or documented TFTP install from download mode. There is no sysupgrade yet: `sysupgrade` on these images stops with "Firmware upgrade is not implemented for this platform" (`docs/openwrt.md`), so the target's upgrade support has to be written before it can be tested.
- Images ship defaults only. No Wi-Fi key and no personal settings: M5 imports the Wi-Fi settings from the stock flash at first boot (`n302r-wifi-import`), but the U6 test image has the maintainer's Wi-Fi key built in (`docs/u6.md`) and must never be published. The OpenWrt images also put the maintainer's ssh key into root's `authorized_keys` (`openwrt/image.sh`), and the parachute sends the box to download mode if nobody logs in within 900 s. A public image needs its own first-login path and a parachute default that a stranger can't trip.
- Licences: `rtl8192cd` is GPL-2.0 (`docs/provenance.md`), but the firmware blobs in `drivers/rtl8192cd/WlanHAL/Data/8192E/` carry no licence statement in this repository; that needs an answer before they go into a public image.
- A "maintained until" statement, for example security updates until the end of 6.18's long-term support.
- Recommendation: the first public release only after image 3 has run on the maintainer's unit for a few days and sysupgrade is written and tested.

## 6. Recommendation and next steps

1. Finish the images (M3, M5, M5 + kiln) on the unit first.
2. Then send the rpcd patch with the maintainer's sign-off ([upstream/rpcd/](../upstream/rpcd/)); `mkrtkweb` ([upstream/firmware-utils/](../upstream/firmware-utils/)) goes to `firmware-utils` together with A702R support.
3. Later, two investigation workers: the Wi-Fi chip against mainline drivers (section 4, time-boxed), and which RTL819x community projects are active and would share the target and toolchain work.

## 7. The kernel base: jnilo1/rtl8196e-linux

[jnilo1/rtl8196e-linux](https://github.com/jnilo1/rtl8196e-linux) (`kernel/` and `toolchain/`, pinned in `toolchain/jnilo1.pin`; the port lived in jnilo1/rtl8196e-gateway until v4.8.2) is our maintained upstream for the Lexra and RTL8196E kernel port **until it goes 6 months without a commit**. Past that, we fork it or carry the base in this repository. (Policy of 15 Dec 2026.)

Check the date of the last commit on its default branch:

```sh
gh api repos/jnilo1/rtl8196e-linux/commits/HEAD --jq .commit.committer.date
```

What we carry on top of it (the PCIe IRQ route, DMA cache exports, carrier on every member port and the WAN interface went upstream in v1.2.0, see section 1):

| Patch | What it does | Upstream? |
|---|---|---|
| `toolchain/kernel/patches/n302r-board.patch` | the N302R's DTB in Kconfig and the dts Makefile | no, N302R only |
| `toolchain/kernel/patches/rtl8196e-eth-wan-mac-change.patch` | eth1 takes a new MAC or MTU while it is down, as netifd sets a cloned WAN MAC, and programs the switch with it when it opens; the broadcast entries move to L2 ways of their own, because a MAC whose bytes XOR to 0 shares their row. Upstream refuses with `-EBUSY` while eth0 is up, so that only eth0's open and the reset worker write the switch tables; ours has a lock against the worker | to be offered |
| `toolchain/kernel/patches/net-wireless-Kconfig-n302r-wext.patch` | wireless extensions for the vendor Wi-Fi driver | no, only for `rtl8192cd` |
| `openwrt/target/linux/rtl8196e/patches-6.18/951-lzma-build-as-modules.patch` | LZMA for JFFS2 as a module | no, OpenWrt and our flash size |
| `openwrt/target/linux/rtl8196e/patches-6.18/952-mtdsplit-cs6c.patch` | the `cs6c` firmware splitter | no, see section 1 |
| `openwrt/target/linux/rtl8196e/patches-6.18/953-rtl8192cd-in-tree.patch` | the vendor Wi-Fi driver in the kernel tree | no, see section 2 |
| `openwrt/target/linux/rtl8196e/patches-6.18/954-lzma-dict.patch` | a larger LZMA dictionary for the kernel image | no, a size trade-off for our slot |
