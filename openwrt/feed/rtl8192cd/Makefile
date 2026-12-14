# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=rtl8192cd
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

# M5: the driver is built into the kernel (drivers/rtl8192cd, copied into the tree by openwrt/build.sh); /sbin/wifi
# starts it after the LAN and ssh are up, through /sys/module/8192cd/parameters/start
define Package/wifi-rtl8192cd
  SECTION:=net
  CATEGORY:=Network
  TITLE:=/etc/config/wireless for rtl8192cd through iwpriv set_mib
  DEPENDS:=@TARGET_rtl8196e +wireless-tools
  CONFLICTS:=wifi-scripts
  PKGARCH:=all
endef

define Package/wifi-rtl8192cd/conffiles
/etc/config/wireless
endef

define Build/Compile
endef

define Package/wifi-rtl8192cd/install
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,wifi-rtl8192cd))
