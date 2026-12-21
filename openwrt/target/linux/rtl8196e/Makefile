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

# I-MEM (imem/imem.sh): the first link leaves the window empty, then the policy's sections move into it and vmlinux is
# relinked and gated
IMEM:=$(PLATFORM_DIR)/imem/imem.sh
IMEM_POLICY:=$(PLATFORM_DIR)/imem/$(LINUX_VERSION).tsv

define Kernel/CompileModules
	$(IMEM) reset $(LINUX_DIR) $(IMEM_POLICY)
	$(call Kernel/CompileModules/Default)
endef

define Kernel/CompileImage
	$(IMEM) apply $(LINUX_DIR) $(IMEM_POLICY)
	+$(KERNEL_MAKE) $(KERNEL_MAKEOPTS_IMAGE) KBUILD_LDFLAGS="`$(IMEM) ldflags $(LINUX_DIR) $(IMEM_POLICY)`" $(KERNELNAME)
	$(IMEM) verify $(LINUX_DIR) $(IMEM_POLICY) $(KERNEL_CROSS)
	$(call Kernel/CopyImage)
endef

$(eval $(call BuildTarget))
