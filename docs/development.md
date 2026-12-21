# Development

How the image is built and tested, and where things are in this repository. For what the image is and how to install it, start with the [README](../README.md).

## Building

The portable recipe is the release workflow, `.github/workflows/release.yml`. It builds on a plain Ubuntu runner: the repository's two Docker images (`toolchain/Dockerfile` and `openwrt/Dockerfile`), then `openwrt/build.sh` inside the OpenWrt one, with the build directory at `/w` and the repository at `/r`. Every source is pinned: OpenWrt and its kernel parts in `openwrt/build.sh`, jnilo1's kernel port in `toolchain/jnilo1.pin`, and the web interface, packages and LuCI in `openwrt/kiln/pins`. [RELEASE.md](../RELEASE.md) describes a release run.

The local scripts are written for the maintainer's machine. They run each build in Docker through `reeve heavy`, a job queue that keeps heavy jobs from running at once, with the build directory on a case-sensitive volume at `/Volumes/totolink-build` (`VOL` in `toolchain/indocker.sh`; when it isn't mounted, the scripts attach the disk image named by `VOL_IMAGE`):

```sh
openwrt/image.sh           # the OpenWrt image: setup and world, output in out/openwrt/
openwrt/image.sh setup     # only assemble the OpenWrt tree
toolchain/build.sh         # the Lexra musl toolchain (crosstool-ng with jnilo1's config and our patches)
```

`openwrt/image.sh` puts the maintainer's ssh key into the image as root's `authorized_keys`. A release build (`RELEASE=1` in `openwrt/build.sh`) leaves out every key and seed, and the workflow checks that none is in the image.

[OpenWrt on the N302R](openwrt.md) has the build in detail: the patches, the kernel configuration, the deviations from stock OpenWrt and the flash layout.

## Testing

```sh
python3 -I -m unittest discover -s tests -t .   # host tests: image tools, Wi-Fi import and scripts, DTS checks
emu/build-qemu.sh                               # once: QEMU with the rtl8196e machine
tests/emu/run.sh t7                             # one emulator group, here T-emu-7 on the OpenWrt image (no argument: t1 to t3)
```

The host tests need Python 3 and nothing else. Some of them skip unless a flash backup of a real unit is present.

The emulator is QEMU with a Lexra CPU mode and an RTL8196E board (the patches in rtl8196e-linux's `tests/qemu/qemu/`, built by `emu/build-qemu.sh`). It boots a real unit's 4 MiB flash from the reset vector, through the stock bootloader. It needs that flash backup (`backup/mtd0.bin` and the other partitions, never committed). The tests write an image the way the bootloader's TFTP recovery does, boot it, log in, and check the parachute, the overlay, factory reset, the Wi-Fi scripts and the way back to stock. Every image has to pass them before it goes to the unit. [The rtl8196e emulator](emulator.md) describes each test.

## Repository layout

- `openwrt/`: the OpenWrt build. `target/linux/rtl8196e/` is the target and board, `feed/` holds the N302R packages (the parachute, the Wi-Fi driver and scripts, the Wi-Fi settings import, kernel modules), `patches/` the OpenWrt patches, `build.sh` and `image.sh` the build, and `kiln/pins` the web interface's pins.
- `drivers/rtl8192cd/`: Realtek's Wi-Fi driver with our port to Linux 6.18 ([provenance](provenance.md)).
- `toolchain/`: the Lexra GCC and musl patches, the Docker image for the toolchain, and `kernel/` with the board's device tree, kernel patches and trimmed configuration.
- `payload/`: the parachute (`para.c`) and the small image used before OpenWrt (U4 to U6 in the [history](history.md)).
- `tools/`: `webimg.py`, the checker and packer for Realtek's `.web` image format, and analysis helpers for the stock firmware and the Wi-Fi calibration.
- `emu/`: the QEMU patches and build script. `tests/emu/` holds the emulator tests, `tests/qemu/` a parachute test on QEMU's malta board, and `tests/` the host tests.
- `.github/workflows/release.yml`: the release build on a tag ([RELEASE.md](../RELEASE.md)).

## What never goes into the repository

Firmware images, flash dumps (`backup/`), `config.dat`, packet captures and anything with a key or password. `.gitignore` covers the usual paths. The Wi-Fi settings reach the image only at first boot, from the unit's own flash ([OpenWrt on the N302R](openwrt.md#wi-fi-after-the-flash)).
