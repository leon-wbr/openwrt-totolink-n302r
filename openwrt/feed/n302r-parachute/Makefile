# SPDX-License-Identifier: GPL-2.0-only
# U5's parachute on OpenWrt (docs/openwrt.md): para (payload/para.c) arms in preinit, n302r-para (a procd service)
# disarms on the first ssh login, reboots into download mode at the deadline, keeps the flash log at 0x178000 and
# shows the stage on the CPU LED; the reset button held 5 s re-arms and reboots into download mode.
include $(TOPDIR)/rules.mk

PKG_NAME:=n302r-parachute
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/n302r-parachute
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=N302R parachute: every failure ends in the bootloader's download mode
  DEPENDS:=@TARGET_rtl8196e
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	cp -L ./src/para.c $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CFLAGS) $(TARGET_LDFLAGS) -Wall -Wextra -o $(PKG_BUILD_DIR)/para $(PKG_BUILD_DIR)/para.c
endef

define Package/n302r-parachute/install
	$(INSTALL_DIR) $(1)/sbin $(1)/usr/sbin $(1)/lib/preinit $(1)/etc/init.d $(1)/etc/uci-defaults
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/para $(1)/sbin/
	$(INSTALL_BIN) ./files/n302r-para $(1)/usr/sbin/
	$(INSTALL_DATA) ./files/preinit $(1)/lib/preinit/05_n302r_para
	$(INSTALL_DATA) ./files/preinit-seedrng $(1)/lib/preinit/85_n302r_seedrng
	$(INSTALL_BIN) ./files/init $(1)/etc/init.d/n302r-para
	$(INSTALL_BIN) ./files/uci-defaults $(1)/etc/uci-defaults/90-n302r
endef

$(eval $(call BuildPackage,n302r-parachute))
