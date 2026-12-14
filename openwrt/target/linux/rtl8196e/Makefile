# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

ARCH:=mips
BOARD:=rtl8196e
BOARDNAME:=Realtek RTL8196E (Lexra RLX4181)
CPU_TYPE:=lx4380
FEATURES:=squashfs small_flash
SUBTARGETS:=generic
KERNEL_PATCHVER:=6.18
KERNELNAME:=vmlinux vmlinuz
IMAGES_DIR:=../../..

define Target/Description
	RTL8196E boards that keep the stock Realtek bootloader (one cs6c section at flash 0x60000: kernel and squashfs),
	on jnilo1's 6.18 port.
endef

include $(INCLUDE_DIR)/target.mk

DEFAULT_PACKAGES += n302r-parachute rpcd n302r-wifi-import
# 4 MiB flash (docs/openwrt.md, deviations): no on-device package manager (apk and
# the TLS stack it fetches with) and no PPPoE (the WAN is DHCP)
DEFAULT_PACKAGES += -ca-bundle -libustream-mbedtls -uclient-fetch -ppp -ppp-mod-pppoe -ustp

$(eval $(call BuildTarget))
