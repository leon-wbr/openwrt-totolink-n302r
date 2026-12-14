Adds `mkrtkweb`, a packer and checker for the `.web` upgrade images of Realtek's RTL819x SDK (RTL8196C/RTL8196E and relatives): up to three sections (`cr6c` kernel, `r6cr` rootfs, `w6cg` web pages), each a 16-byte big-endian header and a payload with a checksum fix, followed by the board's model string. The stock web upgrade and the bootloader's TFTP recovery take this format; no tool in firmware-utils writes it.

```sh
mkrtkweb -m <model> -o factory.web \
	-s cr6c:0x80500000:0x60000:kernel.bin \
	-s r6cr:0x2d0000:0x180000:rootfs.bin
mkrtkweb -m <model> -c factory.web
```

**Tested:** built with this repository's CMake (Debian bookworm, gcc 12, no warnings). Its output is byte-identical to an independent Python implementation, which was checked against a stock web server accepting and writing such files on an RTL8196E board, for 4 section layouts (one to three sections; payloads of 0, 1, odd, even and 3 MiB sizes) and 2 model strings: 8/8 identical. `-c` accepts all 8 and rejects each with one flipped byte.

**Who uses it:** nothing in openwrt.git yet. OpenWrt has no RTL819x target (`target/realtek` is the RTL83xx/RTL93xx switch SoCs). It is for out-of-tree RTL819x ports, which need a file the stock web upgrade accepts as the first install, and for an RTL819x target should one be proposed. Happy to hold this until then if you prefer tools with an in-tree user.

The tool, the commit message and this description were drafted with an LLM. I reviewed all three, and the cross-check above is mine.
