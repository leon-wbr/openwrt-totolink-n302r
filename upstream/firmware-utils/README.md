# firmware-utils: mkrtkweb

A packer and checker for the `.web` upgrade images of Realtek's RTL819x SDK, in C: the packing and checking half of [tools/webimg.py](../../tools/webimg.py), with the model string and the addresses as options. The N302R-only parts stay in `webimg.py`: partition limits, the v3 stub, the bootloader layout check and the backup repack.

- **Target:** [openwrt/firmware-utils](https://github.com/openwrt/firmware-utils), branch `master`, as a GitHub PR (recent tool additions came in that way, e.g. #78).
- **Base:** `7a2951da0167da4b41859678dc58bb640583ce0c` ("mkzyxelzldfw: do not assume st_mtime is a time_t"); `git am --3way` applies the patch cleanly.
- **Title:** `mkrtkweb: add tool for Realtek RTL819x SDK web upgrade images`
- **Patch:** [0001-mkrtkweb-add-tool-for-Realtek-RTL819x-SDK-web-upgrad.patch](0001-mkrtkweb-add-tool-for-Realtek-RTL819x-SDK-web-upgrad.patch). **PR text:** [pr-body.md](pr-body.md).
- **Status:** held. firmware-utils takes tools that an in-tree image recipe calls, and OpenWrt has no RTL819x target (`target/linux/realtek` is the RTL83xx/RTL93xx switch family). It goes upstream with A702R support: an RTL8197F target (or subtarget) and the A702R image recipe that calls it for the first install from stock firmware ([docs/a702r-feasibility.md](../../docs/a702r-feasibility.md)). The name and the interface (`-m`, `-s magic:start:burn:file`, `-c`) can still change before then.

## Send (when A702R support goes upstream)

The generic steps are in [../README.md](../README.md#sending). From a clone of openwrt/firmware-utils, as part of that series or right after it:

```sh
git switch -c mkrtkweb origin/master
git am --3way /path/to/upstream/firmware-utils/0001-mkrtkweb-add-tool-for-Realtek-RTL819x-SDK-web-upgrad.patch
git commit --amend -s --reset-author --no-edit   # with your own user.email set
gh repo fork openwrt/firmware-utils --remote --remote-name fork
git push fork mkrtkweb
gh pr create --repo openwrt/firmware-utils --base master --head <you>:mkrtkweb \
  --title "mkrtkweb: add tool for Realtek RTL819x SDK web upgrade images" \
  --body-file /path/to/upstream/firmware-utils/pr-body.md
```

Update the "Who uses it" paragraph of `pr-body.md` to name the A702R recipe when it exists.

## Tested

Built with firmware-utils' CMake (Debian bookworm, gcc 12, `-Wall`): no warnings. [crosscheck.py](crosscheck.py) packs random payloads with `tools/webimg.py` and with mkrtkweb, for 4 section layouts (one to three sections; payloads of 0, 1, odd, even and 3 MiB sizes) and 2 model strings, and compares them: 8 of 8 byte-identical. `-c` accepts each image, and rejects each with one flipped byte. `webimg.py` in turn was checked against the stock web server of an RTL8196E board accepting and writing such files.

```
case 0 model TOTOLINK-N302R-Plus-V3.0.0: 15083 B, byte-identical, check ok, corrupted copy rejected
case 0 model TEST-BOARD-V1.0.0: 15074 B, byte-identical, check ok, corrupted copy rejected
case 1 model TOTOLINK-N302R-Plus-V3.0.0: 3145793 B, byte-identical, check ok, corrupted copy rejected
case 1 model TEST-BOARD-V1.0.0: 3145784 B, byte-identical, check ok, corrupted copy rejected
case 2 model TOTOLINK-N302R-Plus-V3.0.0: 47 B, byte-identical, check ok, corrupted copy rejected
case 2 model TEST-BOARD-V1.0.0: 38 B, byte-identical, check ok, corrupted copy rejected
case 3 model TOTOLINK-N302R-Plus-V3.0.0: 64 B, byte-identical, check ok, corrupted copy rejected
case 3 model TEST-BOARD-V1.0.0: 55 B, byte-identical, check ok, corrupted copy rejected
8/8 identical and checked
```

## Reproduce

From a firmware-utils checkout with the patch applied:

```sh
cmake -B build && make -C build mkrtkweb
python3 -I /path/to/this/repository/upstream/firmware-utils/crosscheck.py build/mkrtkweb
```
