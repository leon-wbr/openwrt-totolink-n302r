# SPDX-License-Identifier: GPL-2.0-only
# The stock firmware's Wi-Fi settings (SSID, WPA/WPA2-PSK, key) into /etc/config/wireless at first boot, read from the
# boot partition's COMPCS (docs/openwrt.md "Wi-Fi after the flash"): no key in the image or the repo.
include $(TOPDIR)/rules.mk

PKG_NAME:=n302r-wifi-import
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/n302r-wifi-import
  SECTION:=net
  CATEGORY:=Network
  TITLE:=N302R: the stock Wi-Fi settings into /etc/config/wireless at first boot
  DEPENDS:=@TARGET_rtl8196e +wifi-rtl8192cd
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	cp ./src/wifi-import.c $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CFLAGS) $(TARGET_LDFLAGS) -Wall -Wextra -o $(PKG_BUILD_DIR)/wifi-import \
		$(PKG_BUILD_DIR)/wifi-import.c
endef

define Package/n302r-wifi-import/install
	$(INSTALL_DIR) $(1)/sbin $(1)/etc/uci-defaults
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/wifi-import $(1)/sbin/
	$(INSTALL_DATA) ./files/uci-defaults $(1)/etc/uci-defaults/40-n302r-wifi-import
endef

$(eval $(call BuildPackage,n302r-wifi-import))
